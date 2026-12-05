"""The record tools: capture, learn and lint-records."""

from __future__ import annotations

import os
import tomllib
from datetime import UTC, datetime

import pytest

from inframatic.engine.lint import collect_binaries, lint
from inframatic.engine.run import RECORD_KINDS, bundled_roles
from inframatic.ops import survey
from inframatic.ops.defaults import ABSENT

from .fake_mac import FakeMac
from .test_engine import machine, records

WEATHER = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]

[[defaults]]
domain = "org.example.weather"
key = "Days"
value = 5
roles = ["owner"]
"""


def test_capture_lists_the_keys_no_record_names_and_the_values_that_differ():
    mac = FakeMac(
        domains={"org.example.weather": {"Unit": "kelvin", "Days": 5, "Theme": "sunny"}}
    )
    rows = survey.capture(machine(), mac, records(WEATHER), bundled_roles())
    assert rows == [
        ["alice", "org.example.weather", "Unit", "kelvin", "celsius"],
        ["alice", "org.example.weather", "Theme", "sunny", survey.NO_RECORD],
    ]


def test_capture_keeps_the_domains_of_its_patterns():
    mac = FakeMac(domains={"org.example.weather": {"Theme": "sunny"}})
    rows = survey.capture(
        machine(), mac, records(WEATHER), bundled_roles(), ["org.example.recipes"]
    )
    assert rows == []


def test_changes_lists_added_changed_and_deleted_keys():
    before = {"org.example.weather": {"Unit": "celsius", "Days": 5, "Radar": True}}
    after = {"org.example.weather": {"Unit": "kelvin", "Days": 5, "Theme": "sunny"}}
    assert survey.changes(before, after) == [
        ("org.example.weather", "Radar", ABSENT),
        ("org.example.weather", "Theme", "sunny"),
        ("org.example.weather", "Unit", "kelvin"),
    ]


def test_learned_records_load_back():
    found = [
        ("org.example.weather", "Radar", ABSENT),
        ("org.example.weather", "Cities", ["Lisbon", "Oslo"]),
        ("org.example.weather", "Forecast", b'{"Days":5}'),
        ("org.example.weather", "Last Sync", datetime(2026, 1, 2, tzinfo=UTC)),
        ("org.example.weather", "Map", {"Zoom": 2, "Pin": "Lisbon"}),
    ]
    text = survey.as_records(found, current_host=False)
    tomllib.loads(text)
    loaded = records(text)
    assert [record.id for record in loaded] == [
        f"defaults:org.example.weather:{key}"
        for key in ("Radar", "Cities", "Forecast", "Last Sync", "Map")
    ]
    assert loaded[2].encoding == "json"


def test_learn_explains_a_data_value_it_cannot_decode():
    text = survey.as_records(
        [("org.example.weather", "Blob", b"\x00\x01")], current_host=False
    )
    assert text.startswith("# org.example.weather Blob: a data value")


def test_export_reads_each_domain_in_one_round_trip():
    mac = FakeMac(domains={"org.example.weather": {"Unit": "celsius"}})
    exported = survey.export(mac, ["org.example.weather", "org.example.recipes"])
    assert exported == {
        "org.example.weather": {"Unit": "celsius"},
        "org.example.recipes": {},
    }
    assert mac.round_trips == 1


def test_lint_reports_case_conflicts_and_dead_keys():
    text = """
[[defaults]]
domain = "com.apple.Weather"
key = "TemperatureUnitPreference"
value = "celsius"
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "TemperatureUnitPreference"
value = "celsius"
roles = ["owner"]
"""
    findings = lint(
        records(text),
        scan=lambda keys: keys - {"TemperatureUnitPreference"},
        bundle_ids={"com.apple.Weather"},
        containers=set(),
    )
    key = "TemperatureUnitPreference"
    assert sorted((finding.record, finding.problem) for finding in findings) == [
        (f"defaults:com.apple.Weather:{key}", "No scanned binary carries this key."),
        (f"defaults:com.apple.weather:{key}", "Conflicts with test.toml#defaults1."),
        (f"defaults:com.apple.weather:{key}", "No scanned binary carries this key."),
        (
            f"defaults:com.apple.weather:{key}",
            (
                "The installed app names its domain com.apple.Weather, not"
                " com.apple.weather."
            ),
        ),
    ]


def test_lint_leaves_out_built_keys_deletions_and_missing_apps():
    text = """
[[defaults]]
domain = "com.apple.finder"
key = "NSToolbar Configuration Browser"
value = 1
roles = ["owner"]

[[defaults]]
domain = "com.apple.finder"
key = "Gone"
absent = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.Keynote"
key = "ShowStartingPointsForNewDocument"
value = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.finder"
key = "ShowStatusBar"
value = true
roles = ["owner"]
"""
    asked: list[set[str]] = []

    def scan(keys: set[str]) -> set[str]:
        asked.append(keys)
        return set()

    assert lint(records(text), scan=scan, bundle_ids=set(), containers=set()) == []
    assert asked == [set()]


@pytest.mark.parametrize(
    ("first", "second", "conflict"),
    [
        (["owner"], ["owner"], True),
        (["desktop", "owner"], ["server", "owner"], False),
        (["server", "owner"], ["ci", "owner"], True),
        (["server", "owner"], ["server", "admin"], False),
        (["desktop"], ["owner"], True),
        (["base"], ["server", "admin"], True),
    ],
)
def test_lint_conflicts_only_where_one_account_holds_both(first, second, conflict):
    text = "".join(
        f"""
[[defaults]]
domain = "com.apple.screensaver"
current-host = true
key = "idleTime"
value = {value}
roles = {roles}
"""
        for value, roles in ((600, first), (0, second))
    ).replace("'", '"')
    findings = lint(records(text), bundle_ids=set(), containers=set())
    assert bool(findings) is conflict


def test_lint_asks_the_domains_of_sandboxed_apps_for_the_gate():
    text = """
[[defaults]]
domain = "org.example.orchard"
key = "Apples"
value = 3
roles = ["owner"]

[[defaults]]
domain = "org.example.orchard"
key = "Pears"
value = 5
gates = ["full-disk-access"]
roles = ["owner"]

[[defaults]]
domain = "{home}/Library/Group Containers/org.example.barn/hay"
key = "Hay"
value = 8
roles = ["owner"]

[[defaults]]
domain = "org.example.meadow"
key = "Grass"
value = 1
roles = ["owner"]
"""
    findings = lint(records(text), bundle_ids=set(), containers={"org.example.orchard"})
    assert [finding.record for finding in findings] == [
        "defaults:org.example.orchard:Apples",
        "defaults:{home}/Library/Group Containers/org.example.barn/hay:Hay",
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="Root reads every file.")
def test_collect_binaries_leaves_out_a_file_it_cannot_read(tmp_path):
    """A folder without the search permission lists its files, but nobody reads them."""
    for folder in ("open", "locked"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "orchard").write_bytes(b"apples")
    locked = tmp_path / "locked"
    locked.chmod(0o600)
    try:
        binaries = collect_binaries([str(tmp_path / "*" / "*")])
    finally:
        locked.chmod(0o700)
    assert binaries == [tmp_path / "open" / "orchard"]


def test_every_kind_has_a_record_class():
    assert all(kind == cls.kind for kind, cls in RECORD_KINDS.items())
