"""Account records, against a Mac in memory."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.inventory import Account, Machine
from inframac.secrets import SecretReference, TypedSecret

from .fake_mac import FakeMac
from .test_engine import apply, plan

ACCOUNTS = """
[[account]]
admin = true
root = true
roles = ["owner", "admin"]

[[account]]
admin = false
root = true
roles = ["guest"]

[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["guest"]
"""

PASSWORD = SecretReference("orchard-mac-bob")


def orchard(password: SecretReference | TypedSecret | None = PASSWORD) -> Machine:
    return Machine(
        name="orchard-mac",
        roles=("server",),
        transport="ssh",
        host="orchard-mac",
        accounts=(
            Account("alice", ("admin",)),
            Account("bob", ("guest",), password, "Bob Apple"),
        ),
    )


@pytest.fixture
def keychain(monkeypatch):
    """The keychain of the controller holds the password of bob."""
    monkeypatch.setattr(SecretReference, "reveal", lambda _: "pear-tart-42")


def test_a_missing_account_is_created_then_set_up_in_the_same_run(keychain):
    mac = FakeMac(users={"alice": True})
    outcomes = apply(mac, ACCOUNTS, orchard())
    assert [(o.account, o.record.id, o.status) for o in outcomes] == [
        ("alice", "account:admin", Status.OK),
        ("bob", "account:standard", Status.APPLIED),
        ("bob", "defaults:org.example.weather:Unit", Status.APPLIED),
    ]
    assert mac.created == {"bob": ("Bob Apple", "pear-tart-42\n")}
    (create,) = [call for call in mac.calls if call.argv[0] == "/usr/sbin/sysadminctl"]
    assert create.root
    assert "pear-tart-42" not in create.argv


def test_check_shows_the_records_of_a_missing_account_waiting(keychain):
    outcomes = plan(FakeMac(users={"alice": True}), ACCOUNTS, orchard())
    assert [outcome.status for outcome in outcomes] == [
        Status.OK,
        Status.CHANGE,
        Status.BLOCKED,
    ]
    assert (
        outcomes[2].note == "Waits for the account bob, which this run creates first."
    )


def test_a_missing_account_needs_its_password_in_the_machine_file():
    outcomes = plan(FakeMac(users={"alice": True}), ACCOUNTS, orchard(password=None))
    assert (outcomes[1].status, outcomes[1].current) == (Status.BLOCKED, "absent")
    assert "Name the password of bob" in outcomes[1].note


def test_a_missing_account_takes_the_password_typed_at_the_prompt():
    mac = FakeMac(users={"alice": True})
    outcomes = apply(mac, ACCOUNTS, orchard(TypedSecret("bob", "plum-jam-7")))
    assert outcomes[1].status is Status.APPLIED
    assert mac.created == {"bob": ("Bob Apple", "plum-jam-7\n")}


def test_a_run_that_asked_for_no_password_blocks_a_missing_account():
    outcomes = plan(
        FakeMac(users={"alice": True}), ACCOUNTS, orchard(TypedSecret("bob"))
    )
    assert (outcomes[1].status, outcomes[1].note) == (
        Status.BLOCKED,
        "apply asks for the password of bob, then creates it.",
    )


def test_an_account_of_the_other_kind_is_blocked():
    outcomes = plan(FakeMac(users={"alice": True, "bob": True}), ACCOUNTS, orchard())
    assert (outcomes[1].status, outcomes[1].current) == (Status.BLOCKED, "admin")
    assert "Make bob a standard account" in outcomes[1].note
    assert outcomes[2].status is Status.CHANGE


def test_a_new_account_skips_the_user_ids_that_launchd_keeps_overrides_for(keychain):
    # A deleted account left its overrides to the user ID 502.
    mac = FakeMac(
        users={"alice": True},
        uids={"alice": 501},
        disabled={"user/502/com.apple.Siri.agent": True},
    )
    outcomes = apply(mac, ACCOUNTS, orchard())
    assert outcomes[1].status is Status.APPLIED
    assert mac.uids["bob"] == 503
    (create,) = [call for call in mac.calls if call.argv[0] == "/usr/sbin/sysadminctl"]
    assert create.argv[3:5] == ("-UID", "503")


def test_a_new_account_ends_the_launchd_domains_that_it_probes(keychain):
    # `launchctl print-disabled user/{uid}` creates the domain that it reads.
    mac = FakeMac(
        users={"alice": True},
        uids={"alice": 501},
        disabled={"user/502/com.apple.Siri.agent": True},
    )
    apply(mac, ACCOUNTS, orchard())
    expected = [
        ("/bin/launchctl", verb, f"user/{uid}")
        for verb in ("print-disabled", "bootout")
        for uid in range(502, 506)
    ]
    assert [call.argv for call in mac.calls if call.argv in expected] == expected


def test_two_new_accounts_of_one_run_take_two_user_ids(keychain):
    carol = Account("carol", ("guest",), PASSWORD, "Carol Apple")
    machine = orchard()
    machine = Machine(
        name=machine.name,
        roles=machine.roles,
        transport=machine.transport,
        host=machine.host,
        accounts=(*machine.accounts, carol),
    )
    mac = FakeMac(users={"alice": True}, uids={"alice": 501})
    apply(mac, ACCOUNTS, machine)
    assert (mac.uids["bob"], mac.uids["carol"]) == (502, 503)


@pytest.mark.parametrize(
    "password", [None, TypedSecret("bob")], ids=["no-password", "not-typed"]
)
def test_the_records_of_an_account_that_the_run_cannot_create_are_blocked(password):
    outcomes = plan(FakeMac(users={"alice": True}), ACCOUNTS, orchard(password))
    assert (outcomes[2].status, outcomes[2].note) == (
        Status.BLOCKED,
        "The machine has no account bob.",
    )


def test_a_plan_reads_a_missing_account_once():
    text = f"""{ACCOUNTS}
[[defaults]]
domain = "org.example.weather"
key = "Wind"
value = "knots"
roles = ["guest"]
"""
    mac = FakeMac(users={"alice": True})
    outcomes = plan(mac, text, orchard(password=None))
    assert [outcome.status for outcome in outcomes[2:]] == [Status.BLOCKED] * 2
    home = ("/usr/bin/dscl", ".", "-read", "/Users/bob", "NFSHomeDirectory")
    assert [call.argv for call in mac.calls].count(home) == 1
