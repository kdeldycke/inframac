"""The record tools: capture, learn and lint-records."""

from __future__ import annotations

import os
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from inframac.catalog import version_key
from inframac.cli.main import inframac
from inframac.engine import lint as lint_module
from inframac.engine.lint import (
    KEYS_HEADER,
    KeyScan,
    collect_binaries,
    default_keys_file,
    dump_key_history,
    dump_key_scan,
    key_note,
    key_scan,
    keys_in_binary,
    lint,
    load_key_history,
    load_key_scan,
    macos_build,
    merge_keys,
    scan_keys,
    scanned_keys,
)
from inframac.engine.run import RECORD_KINDS, bundled_records, bundled_roles
from inframac.ops import survey
from inframac.ops.defaults import ABSENT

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


def test_capture_names_the_domain_that_it_cannot_read(caplog):
    text = (
        '[[defaults]]\ndomain = "/Library/Preferences/org.example.weather"\n'
        'key = "Unit"\nvalue = "celsius"\nroot = true\nroles = ["owner"]\n'
    )
    mac = FakeMac(refuse_sudo=True)
    assert survey.capture(machine(), mac, records(text), bundled_roles()) == []
    assert "Skipped /Library/Preferences/org.example.weather" in caplog.text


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


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (datetime(2026, 1, 2), datetime(2026, 1, 3), True),
        (ABSENT, datetime(2026, 1, 3), True),
        ({"Lisbon": datetime(2026, 1, 2)}, {"Lisbon": datetime(2026, 1, 3)}, True),
        ([datetime(2026, 1, 2), "Oslo"], [datetime(2026, 1, 3), "Oslo"], True),
        ({"Lisbon": datetime(2026, 1, 2)}, {"Oslo": datetime(2026, 1, 3)}, False),
        ({"Days": 5}, {"Days": 7}, False),
        (datetime(2026, 1, 2), "daily", False),
        ("Oslo", "Lisbon", False),
    ],
)
def test_only_dates(old, new, expected):
    assert survey.only_dates(old, new) is expected


def test_changed_by_hand_leaves_out_what_macos_writes():
    first = {
        "org.example.weather": {"Unit": "celsius", "Gust": 1},
        "com.apple.dock": {"mod-count": 2, "tilesize": 48},
    }
    before = {
        "org.example.weather": {"Unit": "celsius", "Gust": 2},
        "com.apple.dock": {"mod-count": 2, "tilesize": 48},
    }
    after = {
        "org.example.weather": {
            "Unit": "kelvin",
            "Gust": 3,
            "Last Sync": datetime(2026, 1, 2),
        },
        "com.apple.dock": {"mod-count": 3, "tilesize": 64},
    }
    assert survey.changed_by_hand(first, before, after) == (
        [
            ("com.apple.dock", "tilesize", 64),
            ("org.example.weather", "Unit", "kelvin"),
        ],
        3,
    )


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
key = "Fig"
value = true
roles = ["owner"]
"""
    asked: list[set[str]] = []

    def scan(keys: set[str]) -> set[str]:
        asked.append(keys)
        return set()

    assert lint(records(text), scan=scan, bundle_ids=set(), containers=set()) == []
    assert asked == [set()]


def test_lint_checks_a_key_of_4_bytes():
    """A key of 4 bytes counts: `strings` and the read of the code can find it."""
    text = """
[[defaults]]
domain = "com.apple.finder"
key = "Pear"
value = true
roles = ["owner"]
"""
    findings = lint(
        records(text), scan=lambda keys: set(), bundle_ids=set(), containers=set()
    )
    assert [(finding.record, finding.problem) for finding in findings] == [
        ("defaults:com.apple.finder:Pear", "No scanned binary carries this key.")
    ]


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


@pytest.mark.parametrize(
    ("second", "conflict"),
    [
        ("merge = true\nvalue = { Forecast = { days = 7 } }", False),
        ("merge = true\nvalue = { Radar = { zoom = 5 } }", True),
        ("value = { Forecast = { days = 7 } }", True),
    ],
)
def test_lint_conflicts_on_a_key_of_a_table_that_both_records_write(second, conflict):
    text = f"""
[[defaults]]
domain = "org.example.weather"
key = "Views"
merge = true
value = {{ Radar = {{ zoom = 3 }} }}
roles = ["owner"]

[[defaults]]
domain = "org.example.weather"
key = "Views"
{second}
roles = ["owner"]
"""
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
        binaries = collect_binaries([str(tmp_path / "*" / "*")], ())
    finally:
        locked.chmod(0o700)
    assert binaries == [tmp_path / "open" / "orchard"]


@pytest.mark.skipif(sys.platform != "darwin", reason="Reads the binaries of macOS.")
def test_the_key_scan_reads_the_panes_of_system_settings():
    """On macOS 27.3.1, the Keyboard pane alone carries this key."""
    pane = Path(
        "/System/Library/ExtensionKit/Extensions/KeyboardSettings.appex/Contents/MacOS"
        "/KeyboardSettings"
    )
    key = "InitialKeyRepeat_Level_Saved"
    assert pane in collect_binaries()
    assert keys_in_binary(pane, {key}) == {key}


@pytest.mark.skipif(sys.platform != "darwin", reason="Reads the binaries of macOS.")
@pytest.mark.parametrize(
    ("binary", "key"),
    [
        (
            (
                "/System/Library/CoreServices/WallpaperAgent.app/Contents/MacOS"
                "/WallpaperAgent"
            ),
            "UserFolderPaths",
        ),
        ("/System/Library/CoreServices/Dock.app/Contents/MacOS/Dock", "mru-spaces"),
        ("/usr/sbin/screencapture", "disable-shadow"),
    ],
)
def test_the_key_scan_reads_the_small_strings_of_swift(binary, key):
    """On macOS 27.3, the code of these binaries builds the key, which `strings`
    misses."""
    version, _ = macos_build()
    if version_key(version)[:2] != (27, 3):
        pytest.skip("These binaries of macOS 27.3 hold the key as a small string.")
    path = Path(binary)
    assert not keys_in_binary(path, {key})
    assert scan_keys({key}, [path]) == {key}


def test_collect_binaries_reads_only_the_mach_o_files_of_resources(tmp_path):
    """A resource counts when it is a Mach-O file, and not a Metal library."""
    resources = tmp_path / "Orchard.framework" / "Resources"
    resources.mkdir(parents=True)
    (resources / "pickerd").write_bytes(b"\xcf\xfa\xed\xfe" + bytes(12))
    (resources / "apples.plist").write_bytes(b"<plist/>")
    (resources / "harvest.metallib").write_bytes(b"\xcf\xfa\xed\xfe" + bytes(12))
    pattern = str(tmp_path / "*.framework" / "Resources" / "*")
    assert collect_binaries((), [pattern]) == [resources / "pickerd"]


@pytest.mark.skipif(sys.platform != "darwin", reason="Reads the binaries of macOS.")
def test_the_key_scan_reads_the_executables_of_frameworks_and_plugins():
    """A daemon of a framework, in `Support` or `Resources`, and a plugin bundle."""
    binaries = collect_binaries()
    library = Path("/System/Library")
    services = library / "Frameworks/CoreServices.framework/Frameworks"
    skylight = library / "PrivateFrameworks/SkyLight.framework"
    plugin = library / "CoreServices/SecurityAgentPlugins/loginwindow.bundle"
    assert services / "Metadata.framework" / "Support" / "mds" in binaries
    assert skylight / "Resources" / "WindowServer" in binaries
    assert plugin / "Contents" / "MacOS" / "loginwindow" in binaries


KEY_SCAN_RECORDS = """
[[defaults]]
domain = "com.apple.weather"
key = "TemperatureUnitPreference"
value = "celsius"
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "ShowRadarOverlay"
value = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "Days"
value = 5
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "Humidity"
value = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "Fog"
value = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "LegacyForecastSource"
absent = true
roles = ["owner"]

[[defaults]]
domain = "com.apple.Weather"
key = "PrecipitationAlerts"
value = false
roles = ["owner"]

[[defaults]]
domain = "com.apple.weather"
key = "NSWindow Frame Main"
value = "0 0 800 600"
roles = ["owner"]

[[defaults]]
domain = "org.example.orchard"
key = "ApplesPerBasket"
value = 12
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("bundle_ids", "alerts"), [(set(), None), ({"com.apple.Weather"}, False)]
)
def test_a_key_scan_tells_carried_missing_and_unknown_keys(bundle_ids, alerts):
    """A key of an app that is not installed is unknown when missing, and so is a
    key under 4 bytes.

    A key that AppKit builds, and a domain of another vendor, are left out.
    """
    asked: list[set[str]] = []

    def scan(keys: set[str]) -> set[str]:
        asked.append(keys)
        return keys & {"TemperatureUnitPreference", "Days"}

    found = key_scan(records(KEY_SCAN_RECORDS), scan, bundle_ids)
    assert found == {
        "Days": True,
        "Fog": None,
        "Humidity": False,
        "LegacyForecastSource": False,
        "PrecipitationAlerts": alerts,
        "ShowRadarOverlay": False,
        "TemperatureUnitPreference": True,
    }
    assert asked == [set(found)]
    assert scanned_keys(records(KEY_SCAN_RECORDS)) == set(found)


def test_a_key_scan_round_trips_through_json():
    scan = KeyScan("27.2.1", "26C91", {"Days": None, "ShowRadarOverlay": False})
    assert load_key_scan(dump_key_scan(scan)) == scan


@pytest.mark.parametrize(
    "text",
    [
        "Sunny",
        "[]",
        '{"version": "27.2.1"}',
        '{"version": "Tahoe", "keys": {}}',
        '{"version": "27.2.1", "keys": {"Days": "yes"}}',
        '{"version": "27.2.1", "build": 5, "keys": {}}',
    ],
)
def test_a_key_scan_that_does_not_load(text):
    with pytest.raises(ValueError):
        load_key_scan(text)


def test_merge_keys_rows_each_result_that_differs_from_the_nearest_version():
    history = {
        "Days": {"26.7.2": False},
        "ShowRadarOverlay": {"26.7.2": True},
        "TemperatureUnitPreference": {"26.7.2": True},
    }
    known = {*history, "LegacyForecastSource", "PrecipitationAlerts"}
    scan = KeyScan(
        "27.2.1",
        "26C91",
        {
            "LegacyForecastSource": False,
            "PrecipitationAlerts": None,
            "ShowRadarOverlay": False,
            "TemperatureUnitPreference": True,
            "Thunder": False,
        },
    )
    merged, rows = merge_keys(history, scan, known)
    assert rows == [
        ["LegacyForecastSource", "missing"],
        ["ShowRadarOverlay", "missing, carried on 26.7.2"],
    ]
    assert merged == {
        "Days": {"26.7.2": False},
        "LegacyForecastSource": {"27.2.1": False},
        "ShowRadarOverlay": {"26.7.2": True, "27.2.1": False},
        "TemperatureUnitPreference": {"26.7.2": True, "27.2.1": True},
    }
    assert history["ShowRadarOverlay"] == {"26.7.2": True}
    assert merge_keys(merged, scan, known)[1] == []

    older = KeyScan("15.8.2", "", {"LegacyForecastSource": True, "Days": False})
    assert merge_keys(merged, older, known)[1] == [
        ["LegacyForecastSource", "carried, missing on 27.2.1"]
    ]


def test_the_history_of_the_keys_round_trips_through_toml(tmp_path):
    history = {
        "ShowRadarOverlay": {"27.2.1": False, "15.8.2": True, "26.7.2": True},
        "Days": {"27.2.1": True},
    }
    text = dump_key_history(history)
    assert text == KEYS_HEADER + (
        '"Days" = { carried = ["27.2.1"] }\n'
        '"ShowRadarOverlay" = { carried = ["15.8.2", "26.7.2"],'
        ' missing = ["27.2.1"] }\n'
    )
    path = tmp_path / "keys.toml"
    path.write_text(text, encoding="UTF-8")
    assert load_key_history(path) == history
    assert load_key_history(tmp_path / "none.toml") == {}


@pytest.mark.parametrize(
    "text",
    [
        "Days = 5",
        'Days = { found = ["27.2.1"] }',
        'Days = { carried = "27.2.1" }',
        'Days = { carried = ["latest"] }',
        "Days = {",
    ],
)
def test_a_history_of_the_keys_that_does_not_load(tmp_path, text):
    path = tmp_path / "keys.toml"
    path.write_text(text, encoding="UTF-8")
    with pytest.raises(ValueError):
        load_key_history(path)


RADAR = '[[defaults]]\ndomain = "{}"\nkey = "ShowRadarOverlay"\nvalue = true\nroles = ["owner"]\n'
"""A record of the key of {data}`RADAR_HISTORY`, in the domain that it formats."""

RADAR_HISTORY = {"ShowRadarOverlay": {"26.7.2": True, "27.3.1": False}}
"""A key that the binaries of macOS 26.7.2 carry, and those of 27.3.1 lack."""


@pytest.mark.parametrize(
    ("domain", "version", "note"),
    [
        ("com.apple.weather", "27.3.1", "27.3.1"),
        ("com.apple.weather", "27.4", "27.3.1"),
        ("com.apple.weather", "27.2.1", None),
        ("com.apple.weather", "26.7.2", None),
        ("com.apple.weather", "15.8.2", None),
        ("com.apple.weather", "Tahoe", None),
        ("org.example.weather", "27.3.1", None),
    ],
)
def test_key_note_names_the_nearest_scan_that_lacks_the_key(domain, version, note):
    (record,) = records(RADAR.format(domain))
    expected = f"No scanned binary of macOS {note} carries this key." if note else ""
    assert key_note(record, version, RADAR_HISTORY) == expected


def test_macos_build_needs_a_version(monkeypatch):
    """The Python interpreter refuses the flags of `sw_vers`, and prints nothing."""
    monkeypatch.setattr(lint_module, "SW_VERS", sys.executable)
    with pytest.raises(ValueError, match="printed no version of macOS"):
        macos_build()


def test_lint_records_merges_key_scans_into_the_file_of_keys(invoke, tmp_path):
    """The scans merge in version order, and a key that no record names drops out."""
    key = "AutomaticallyInstallAppUpdates"
    keys_file = tmp_path / "keys.toml"
    loads = []
    for version, found in (("27.2.1", False), ("15.8.2", True)):
        scan = tmp_path / f"keys-{version}.json"
        scan.write_text(
            dump_key_scan(KeyScan(version, "", {key: found, "Thunder": False})),
            encoding="UTF-8",
        )
        loads.extend(("--load", str(scan)))
    args = ("lint-records", *loads, "--keys", str(keys_file), "--update")

    result = invoke(inframac, *args)
    assert result.exit_code == 0
    assert "missing, carried on 15.8.2" in result.stdout
    assert "Thunder" not in result.stdout
    assert "1 changes." in result.stderr
    assert "1 files written." in result.stderr
    assert keys_file.read_text(encoding="UTF-8") == KEYS_HEADER + (
        f'"{key}" = {{ carried = ["15.8.2"], missing = ["27.2.1"] }}\n'
    )

    again = invoke(inframac, *args)
    assert again.exit_code == 0
    assert "0 changes." in again.stderr
    assert "0 files written." in again.stderr


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--save", "scan.json", "--load", "other.json"), "which --load replaces"),
        (("--no-scan", "--update"), "--no-scan leaves no scan of this Mac"),
    ],
)
def test_lint_records_refuses_options_that_contradict(invoke, args, message):
    result = invoke(inframac, "lint-records", *args)
    assert result.exit_code == 2
    assert message in result.stderr


def test_the_file_of_keys_holds_the_keys_of_the_records_as_update_writes_them():
    """Delete the line of a key that no record names any more."""
    path = default_keys_file()
    history = load_key_history(path)
    assert dump_key_history(history) == path.read_text(encoding="UTF-8")
    assert set(history) <= scanned_keys(bundled_records(retired=True))


def test_every_kind_has_a_record_class():
    assert all(kind == cls.kind for kind, cls in RECORD_KINDS.items())
