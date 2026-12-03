"""The plan-then-apply engine, against a Mac in memory."""

from __future__ import annotations

import pytest

from inframatic.engine.facts import Facts
from inframatic.engine.plan import Status, plan_machine
from inframatic.engine.records import load_records
from inframatic.engine.run import RECORD_KINDS, RunOptions, bundled_roles, run_machine
from inframatic.inventory import Account, Machine

from .fake_mac import FakeMac

CONTAINER = "/Users/alice/Library/Containers/org.example.Recipes/Data"

RECORDS = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]

[[defaults]]
domain = "org.example.weather"
key = "Cities"
value = ["Lisbon", "Oslo"]
roles = ["owner"]

[[container]]
app = "org.example.Recipes"
process = "Recipes"
roles = ["owner"]

[[defaults]]
domain = "org.example.Recipes"
container = "org.example.Recipes"
key = "Servings"
value = 4
roles = ["owner"]
"""


def records(text: str = RECORDS):
    return load_records([("test.toml", text)], RECORD_KINDS)


def machine(*accounts: Account) -> Machine:
    return Machine(
        name="lab",
        roles=("desktop",),
        transport="ssh",
        host="lab",
        accounts=accounts or (Account("alice", ("owner",)),),
    )


def plan(mac: FakeMac, text: str = RECORDS, target_machine: Machine | None = None):
    return plan_machine(
        target_machine or machine(), mac, Facts(mac), records(text), bundled_roles()
    )


def statuses(outcomes) -> list[tuple[str, Status]]:
    return [(outcome.record.id, outcome.status) for outcome in outcomes]


def apply(mac: FakeMac, text: str = RECORDS, target_machine: Machine | None = None):
    return run_machine(
        target_machine or machine(),
        mac,
        records(text),
        bundled_roles(),
        RunOptions(apply=True),
    )


def test_apply_then_a_second_run_reports_no_change():
    mac = FakeMac()
    outcomes = apply(mac)
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}
    assert mac.domains["org.example.weather"] == {
        "Unit": "celsius",
        "Cities": ["Lisbon", "Oslo"],
    }
    assert mac.domains[f"{CONTAINER}/Library/Preferences/org.example.Recipes"] == {
        "Servings": 4
    }
    assert {outcome.status for outcome in plan(mac)} == {Status.OK}


def test_a_value_changed_by_hand_shows_as_a_change():
    mac = FakeMac()
    apply(mac)
    mac.domains["org.example.weather"]["Unit"] = "fahrenheit"
    outcomes = plan(mac)
    assert [
        (outcome.record.id, outcome.current, outcome.desired)
        for outcome in outcomes
        if outcome.status is Status.CHANGE
    ] == [("defaults:org.example.weather:Unit", "fahrenheit", "celsius")]


MERGE = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
merge = true
roles = ["owner"]

[defaults.value]
Days = 5
"""


def test_a_merge_keeps_the_keys_that_the_record_does_not_name():
    mac = FakeMac(
        domains={"org.example.weather": {"Forecast": {"Days": 3, "Theme": "sunny"}}}
    )
    assert [
        (outcome.status, outcome.current, outcome.desired)
        for outcome in plan(mac, MERGE)
    ] == [(Status.CHANGE, '{"Days": 3}', '{"Days": 5}')]
    assert [outcome.status for outcome in apply(mac, MERGE)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Days": 5,
        "Theme": "sunny",
    }
    mac.domains["org.example.weather"]["Forecast"]["Theme"] = "cloudy"
    assert statuses(plan(mac, MERGE)) == [
        ("defaults:org.example.weather:Forecast", Status.OK)
    ]


def test_records_run_kind_by_kind():
    """Containers come before the keys they hold, whatever the file order."""
    assert [record.kind for record in records()] == [
        "container",
        "defaults",
        "defaults",
        "defaults",
    ]


def test_the_dry_run_chains_a_container_and_its_keys():
    """A key in a container that a planned change creates is a change.

    It is no block: the plan sees the container that the record before it
    creates.
    """
    outcomes = plan(FakeMac())
    assert statuses(outcomes) == [
        ("container:org.example.Recipes", Status.CHANGE),
        ("defaults:org.example.weather:Unit", Status.CHANGE),
        ("defaults:org.example.weather:Cities", Status.CHANGE),
        ("defaults:org.example.Recipes/org.example.Recipes:Servings", Status.CHANGE),
    ]
    assert outcomes[3].current == "(absent)"


def test_no_session_blocks_the_container_and_its_keys():
    outcomes = plan(FakeMac(console="root"))
    assert [outcome.status for outcome in outcomes] == [
        Status.BLOCKED,
        Status.CHANGE,
        Status.CHANGE,
        Status.BLOCKED,
    ]
    assert "gui-session" in outcomes[0].note


def test_a_write_that_does_nothing_fails_on_read_back():
    outcomes = apply(FakeMac(ignore_writes=True))
    failed = [outcome for outcome in outcomes if outcome.record.kind == "defaults"]
    assert {outcome.status for outcome in failed} == {Status.FAILED}
    assert failed[0].note.startswith("Read back (absent), not celsius.")


def test_two_records_that_set_the_same_key_conflict():
    text = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]

[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "kelvin"
roles = ["desktop", "owner"]
"""
    outcomes = plan(FakeMac(), text)
    assert [outcome.status for outcome in outcomes] == [Status.ERROR, Status.ERROR]
    assert outcomes[0].note == "Conflicts with test.toml#defaults2."


@pytest.mark.parametrize(
    ("version", "expected"),
    [("27.2.1", Status.CHANGE), ("27.2", Status.SKIPPED), ("26.4", Status.SKIPPED)],
)
def test_a_macos_range_skips_other_versions(version, expected):
    text = """
[[defaults]]
domain = "org.example.weather"
key = "Radar"
value = true
roles = ["owner"]
macos = ">=27.2.1"
"""
    (outcome,) = plan(FakeMac(version=version), text)
    assert outcome.status is expected


def test_records_of_another_account_run_as_that_account():
    mac = FakeMac()
    two = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    outcomes = plan(mac, target_machine=two)
    steps = {
        (outcome.account, step.account)
        for outcome in outcomes
        for step in outcome.steps
    }
    assert steps == {("alice", None), ("bob", "bob")}


def test_a_record_of_another_machine_role_does_not_apply():
    text = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["server", "owner"]
"""
    assert plan(FakeMac(), text) == []


def test_a_plan_reads_the_machine_in_few_round_trips():
    """The basic facts, the domains and the containers each take one round trip."""
    mac = FakeMac()
    plan(mac)
    assert mac.round_trips == 3


def test_packages_install_only_what_the_machine_lacks():
    text = """
[[packages]]
file = "base.toml"
roles = ["base"]
"""
    mac = FakeMac(installed={"brew": ["git", "htop"]})
    (outcome,) = plan(mac, text)
    assert outcome.status is Status.CHANGE
    assert outcome.desired == "install jq (brew), meta-package-manager (brew)"
    (step,) = outcome.steps
    assert step.input == '[brew]\n"jq" = "1.8.2"\n"meta-package-manager" = "8.3.1"\n'
    assert step.argv[-2:] == ("1 week", "best-effort")
    (applied,) = apply(mac, text)
    assert applied.status is Status.APPLIED


def test_packages_wait_for_mpm():
    text = """
[[packages]]
file = "base.toml"
roles = ["base"]
"""
    (outcome,) = plan(FakeMac(executables=set()), text)
    assert outcome.status is Status.BLOCKED
    assert outcome.note.startswith("mpm: Install mpm")
