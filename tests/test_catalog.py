"""The catalog of the services of macOS, and the launchd survey that feeds it."""

from __future__ import annotations

import plistlib
import re
from pathlib import Path

import pytest

from inframac.catalog import (
    OTHER,
    Catalog,
    CatalogError,
    Entry,
    Family,
    default_folder,
    dump_family,
    load_catalog,
    merge,
    parse_family,
    running,
    turned_by,
)
from inframac.engine.run import bundled_records
from inframac.ops.launchd import (
    KINDS,
    SURVEY_SCRIPT,
    Plist,
    Process,
    Survey,
    dump_scan,
    load_scan,
    parse_plist,
    parse_services,
    parse_survey,
    service_is_running,
    starts_of,
)
from inframac.transport.base import CommandResult


def test_every_service_record_names_a_service_of_the_catalog():
    """A record of machine roles acts on a daemon, one of account roles on an agent."""
    catalog = load_catalog()
    records = bundled_records()
    missing = [
        key
        for enabled in (False, True)
        for key in turned_by(records, enabled=enabled)
        if catalog.find(*key) is None
    ]
    assert missing == []


def test_each_file_of_the_catalog_is_in_its_written_form():
    """`--update` rewrites the files: a hand edit must not differ from that form."""
    for path in sorted(default_folder().glob("*.toml")):
        if path.name == "scans.toml":
            continue
        text = path.read_text(encoding="UTF-8")
        assert dump_family(parse_family(path.stem, text)) == text, path.name


def test_a_service_in_two_families_is_refused(tmp_path):
    for name in ("orchard", "harvest"):
        (tmp_path / f"{name}.toml").write_text(
            f'name = "{name}"\ndoes = "x"\ncost = "y"\n\n'
            '[daemon."org.example.weatherd"]\nadded = "27.2.1"\n',
            encoding="UTF-8",
        )
    with pytest.raises(CatalogError, match=r"org\.example\.weatherd is in"):
        load_catalog(tmp_path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('name = "x"\ndoes = "x"\ncost = "x"\ncolor = "red"\n', "unknown keys color"),
        ('name = "x"\ndoes = "x"\n', "needs cost"),
        (
            'name = "x"\ndoes = "x"\ncost = "x"\n[agent."a"]\nadded = "soon"\n',
            "must be a version",
        ),
        (
            'name = "x"\ndoes = "x"\ncost = "x"\n[agent."a"]\ndisabled = "yes"\n',
            "must be true or false",
        ),
    ],
)
def test_bad_catalog_files(text, message):
    with pytest.raises(CatalogError, match=message):
        parse_family("orchard", text)


NOTES_FAMILY = (
    'name = "Weather"\ndoes = "Forecasts."\ncost = "No forecast."\n'
    "\n"
    '[daemon."org.example.weatherd"]\n'
    "# Reads the barometer of the roof.\n"
    "#\n"
    "# ```{warning}\n"
    "#   Never stays off.\n"
    "# ```\n"
    'program = "/usr/libexec/weatherd"\n'
    'added = "27.2"\n'
)


def test_the_notes_of_a_service_survive_a_write():
    family = parse_family("weather", NOTES_FAMILY)
    assert family.entries["daemon", "org.example.weatherd"].notes == (
        "Reads the barometer of the roof.\n\n```{warning}\n  Never stays off.\n```"
    )
    assert dump_family(family) == NOTES_FAMILY


DISABLED_FAMILY = (
    'name = "Weather"\ndoes = "Forecasts."\ncost = "No forecast."\n'
    "\n"
    '[daemon."org.example.hail"]\n'
    "disabled = true\n"
    'added = "27.2"\n'
    "\n"
    '[daemon."org.example.rain"]\n'
    'disabled-flags = ["Weather/Rain", "Weather/Hail"]\n'
    'added = "27.2"\n'
)


def test_the_disabled_keys_of_a_service_survive_a_write():
    family = parse_family("weather", DISABLED_FAMILY)
    hail = family.entries["daemon", "org.example.hail"]
    rain = family.entries["daemon", "org.example.rain"]
    assert (hail.disabled, hail.disabled_flags) == (True, ())
    assert (rain.disabled, rain.disabled_flags) == (
        False,
        ("Weather/Rain", "Weather/Hail"),
    )
    assert dump_family(family) == DISABLED_FAMILY


ORCHARD_TABLE = 'name = "x"\ndoes = "x"\ncost = "x"\n\n[agent."a"]\n'
"""A file of the catalog up to the header of its one table, on line 5."""


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('# Forecasts.\nname = "x"\ndoes = "x"\ncost = "x"\n', 1),
        (f'{ORCHARD_TABLE}added = "27.2"\n# Below a key.\n', 7),
        (f'{ORCHARD_TABLE}\n# After a blank line.\nadded = "27.2"\n', 7),
    ],
)
def test_a_comment_outside_the_notes_of_a_service_is_refused(text, line):
    """The written form drops such a comment, so `--update` would lose it."""
    with pytest.raises(CatalogError, match=rf"orchard\.toml, line {line}: a comment"):
        parse_family("orchard", text)


NOTES_LINK_RE = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")
"""The target of a relative link to a page, in Markdown."""


def test_each_link_of_the_notes_names_a_page():
    """A relative link of the notes starts from the folder of the page of a service."""
    catalog = load_catalog()
    labels = {
        label for family in catalog.families.values() for _, label in family.entries
    }
    pages = Path(__file__).parents[1] / "docs" / "services"
    broken = [
        (label, target)
        for family in catalog.families.values()
        for (_, label), entry in family.entries.items()
        for target in NOTES_LINK_RE.findall(entry.notes)
        if target.removesuffix(".md") not in labels
        and not (pages / target).resolve().is_file()
    ]
    assert broken == []


PLIST_WEATHER = Plist(
    "daemon", "org.example.weatherd", "/usr/libexec/weatherd", ("on demand",)
)
PLIST_RADAR = Plist("agent", "org.example.radar", "/usr/libexec/radar", ("at load",))


def weather_catalog() -> Catalog:
    family = Family("weather", "Weather", "Forecasts.", "No forecast.")
    family.entries["daemon", "org.example.weatherd"] = Entry(
        "daemon",
        "org.example.weatherd",
        "/usr/libexec/weatherd",
        ("on demand",),
        added="27.2",
    )
    family.entries["agent", "org.example.tides"] = Entry(
        "agent", "org.example.tides", "/usr/libexec/tides", ("on demand",), added="27.2"
    )
    return Catalog({"weather": family}, ["27.2"])


def entry_of(catalog: Catalog, kind: str, label: str) -> Entry:
    """The entry of a service, which the catalog must hold."""
    found = catalog.find(kind, label)
    assert found is not None
    return found[1]


def test_merge_adds_new_services_to_other_and_marks_the_ones_gone():
    scan = Survey("27.3", "26D50", [PLIST_WEATHER, PLIST_RADAR])
    catalog, changes = merge(weather_catalog(), scan)
    assert [change[:3] for change in changes] == [
        ["new", "agent", "org.example.radar"],
        ["removed", "agent", "org.example.tides"],
    ]
    assert catalog.families[OTHER].entries["agent", "org.example.radar"].added == "27.3"
    assert entry_of(catalog, "agent", "org.example.tides").removed == "27.3"
    assert catalog.scans == ["27.2", "27.3"]


def test_an_older_scan_moves_added_back_and_keeps_the_newer_program():
    older = Plist("daemon", "org.example.weatherd", "/usr/sbin/weatherd", ("at load",))
    catalog, changes = merge(weather_catalog(), Survey("26.4", "25E100", [older]))
    entry = entry_of(catalog, "daemon", "org.example.weatherd")
    assert (entry.added, entry.program) == ("26.4", "/usr/libexec/weatherd")
    assert ["added", "daemon", "org.example.weatherd", "27.2 -> 26.4"] in changes
    # An older version lacked the tides: that says nothing of when they left.
    assert entry_of(catalog, "agent", "org.example.tides").removed is None


def test_an_older_scan_marks_its_new_services_gone_from_the_newer_scans():
    catalog, changes = merge(weather_catalog(), Survey("26.4", "25E100", [PLIST_RADAR]))
    entry = entry_of(catalog, "agent", "org.example.radar")
    assert (entry.added, entry.removed) == ("26.4", "27.2")
    detail = "shipped by 26.4, gone from 27.2"
    assert ["new", "agent", "org.example.radar", detail] in changes
    # A version between the two ships it too: it left at 27.2 all the same.
    catalog, _ = merge(catalog, Survey("26.9", "25H1", [PLIST_RADAR]))
    assert entry_of(catalog, "agent", "org.example.radar").removed == "27.2"


def test_a_newer_scan_sets_the_disabled_keys_and_an_older_one_keeps_them():
    off = Plist(
        "daemon",
        "org.example.weatherd",
        "/usr/libexec/weatherd",
        ("on demand",),
        disabled=True,
    )
    hail = Plist(
        "agent",
        "org.example.hail",
        "/usr/libexec/hail",
        ("at load",),
        disabled_flags=("Weather/Hail",),
    )
    catalog, changes = merge(weather_catalog(), Survey("27.3", "26D50", [off, hail]))
    assert entry_of(catalog, "daemon", "org.example.weatherd").disabled
    assert ["changed", "daemon", "org.example.weatherd", "as of 27.3"] in changes
    new = entry_of(catalog, "agent", "org.example.hail")
    assert new.disabled_flags == ("Weather/Hail",)
    catalog, _ = merge(catalog, Survey("26.4", "25E100", [PLIST_WEATHER]))
    assert entry_of(catalog, "daemon", "org.example.weatherd").disabled


def test_a_saved_scan_keeps_the_disabled_keys():
    scan = Survey(
        "27.3",
        "26D50",
        [
            Plist(
                "daemon",
                "org.example.hail",
                "/usr/libexec/hail",
                ("on demand",),
                disabled=True,
            ),
            Plist(
                "agent",
                "org.example.rain",
                "/usr/libexec/rain",
                ("at load",),
                disabled_flags=("Weather/Rain",),
            ),
        ],
    )
    assert load_scan(dump_scan(scan)).plists == scan.plists


def test_a_survey_of_what_runs_sets_first_seen():
    scan = Survey(
        "27.2",
        "26C1",
        [PLIST_WEATHER],
        domains={"system": {88: "org.example.weatherd"}},
    )
    catalog, changes = merge(weather_catalog(), scan)
    assert entry_of(catalog, "daemon", "org.example.weatherd").first_seen == "27.2"
    assert ["seen", "daemon", "org.example.weatherd", "runs on 27.2"] in changes


def test_running_merges_the_instances_of_an_app_and_counts_each_process_once():
    scan = Survey(
        "27.2",
        "26C1",
        domains={
            "system": {88: "org.example.weatherd"},
            "gui/501": {
                90: "application.org.example.Atlas.1234.5678",
                91: "application.org.example.Atlas.1234.9999",
            },
            "user/501": {90: "application.org.example.Atlas.1234.5678"},
        },
        processes=[
            Process(88, 0, 2048, "w"),
            Process(90, 501, 1024, "a"),
            Process(91, 501, 1024, "a"),
        ],
        accounts={501: "alice"},
    )
    rows = {item.label: item for item in running(weather_catalog(), scan)}
    assert rows["org.example.weatherd"].family == "Weather"
    atlas = rows["application.org.example.Atlas"]
    assert (atlas.family, atlas.runs_for, atlas.rss_kb) == ("Apps", {"alice"}, 2048)


def test_starts_of_reads_each_trigger():
    plist = {
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "StartInterval": 60,
    }
    assert starts_of(plist) == ("at load", "kept alive", "every 60 s")
    assert starts_of({"MachServices": {"org.example.weather": True}}) == ("on demand",)
    assert starts_of({}) == ("on request",)


@pytest.mark.parametrize(
    ("plist", "starts"),
    [
        (
            {"RunAtLoad": {"#IfFeatureFlagEnabled": "Weather/Rain", "#Then": False}},
            ("on request",),
        ),
        (
            {
                "RunAtLoad": {
                    "#IfFeatureFlagEnabled": "Weather/Rain",
                    "#Then": False,
                    "#Else": True,
                }
            },
            ("at load",),
        ),
        (
            {"StartInterval": {"#IfFeatureFlagDisabled": "Weather/Rain", "#Then": 60}},
            ("every 60 s",),
        ),
    ],
)
def test_starts_of_reads_each_case_of_a_feature_flag(plist, starts):
    assert starts_of(plist) == starts


@pytest.mark.parametrize(
    ("value", "sessions"),
    [
        ("Aqua", ("Aqua",)),
        (["Aqua", "Background"], ("Aqua", "Background")),
        ({"#IfFeatureFlagEnabled": "Weather/Rain", "#Then": "System"}, ("System",)),
        (
            {
                "#IfFeatureFlagDisabled": "Weather/Rain",
                "#Then": ["Aqua", "Background"],
                "#Else": {"#IfFeatureFlagEnabled": "Weather/Hail", "#Then": "Aqua"},
            },
            ("Aqua", "Background"),
        ),
    ],
)
def test_parse_plist_reads_the_sessions_of_each_case_of_a_feature_flag(value, sessions):
    text = plistlib.dumps({
        "Label": "org.example.weatherd",
        "Program": "/usr/libexec/weatherd",
        "LimitLoadToSessionType": value,
    }).decode("UTF-8")
    plist = parse_plist(
        "/System/Library/LaunchDaemons/org.example.weatherd.plist", text
    )
    assert plist is not None
    assert plist.sessions == sessions


@pytest.mark.parametrize(
    ("value", "disabled", "flags"),
    [
        (None, False, ()),
        (False, False, ()),
        (True, True, ()),
        (
            {"#IfFeatureFlagDisabled": "Weather/Rain", "#Then": True},
            False,
            ("Weather/Rain",),
        ),
        (
            {
                "#IfFeatureFlagEnabled": "Weather/Rain",
                "#Then": {"#IfFeatureFlagDisabled": "Weather/Hail", "#Then": True},
                "#Else": {"#IfFeatureFlagEnabled": "Weather/Rain", "#Then": False},
            },
            False,
            ("Weather/Rain", "Weather/Hail"),
        ),
    ],
)
def test_parse_plist_reads_what_keeps_a_service_off(value, disabled, flags):
    data = {"Label": "org.example.weatherd", "Program": "/usr/libexec/weatherd"}
    if value is not None:
        data["Disabled"] = value
    plist = parse_plist(
        "/System/Library/LaunchDaemons/org.example.weatherd.plist",
        plistlib.dumps(data).decode("UTF-8"),
    )
    assert plist is not None
    assert (plist.disabled, plist.disabled_flags) == (disabled, flags)


def test_no_entry_of_the_catalog_holds_a_condition_of_a_feature_flag():
    """A scan reads the cases of a condition, never the keys that open it."""
    catalog = load_catalog()
    found = [
        f"{kind} {label}"
        for family in catalog.families.values()
        for (kind, label), entry in family.entries.items()
        if any(value.startswith("#") for value in (*entry.sessions, *entry.starts))
    ]
    assert found == []


def test_parse_services_reads_the_padded_rows_of_launchctl_print():
    text = (
        "system = {\n\tservices = {\n"
        "\t\t     375      -     \torg.example.weatherd\n"
        "\t\t       0      -     \torg.example.tides\n"
        "\t}\n}\n"
    )
    assert parse_services(text) == {375: "org.example.weatherd"}


@pytest.mark.parametrize(
    ("output", "returncode", "expected"),
    [
        ("gui/501/org.example = {\n\tstate = running\n\tpid = 42\n}\n", 0, True),
        (
            (
                "gui/501/org.example = {\n\tstate = not running\n"
                "\tresource = {\n\t\tstate = active\n\t}\n}\n"
            ),
            0,
            False,
        ),
        ("gui/501/org.example = {\n\tstate = waiting\n}\n", 0, False),
        ("", 0, False),
        ("gui/501/org.example = {\n\tstate = running\n}\n", 1, False),
    ],
)
def test_service_is_running_reads_only_the_top_level_state(
    output, returncode, expected
):
    result = CommandResult(
        ("/bin/launchctl", "print", "system/org.example"), returncode, output, ""
    )
    assert service_is_running(result) is expected


def test_each_folder_of_the_scan_has_a_kind():
    """The scan would list the services of a folder with no kind as daemons."""
    folders = re.findall(r"/(?:Library/Apple/)?System/Library/Launch\w+", SURVEY_SCRIPT)
    assert sorted(folders) == sorted(KINDS)


def test_parse_survey_splits_the_parts_of_the_script():
    marker = "@@inframac-test"
    output = (
        f"{marker} version\n27.2.1\n26B131\n"
        f"{marker} plist /System/Library/LaunchAgents/org.example.radar.plist\n"
        '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>'
        "<key>Label</key><string>org.example.radar</string>"
        "<key>Program</key><string>/usr/libexec/radar</string>"
        "<key>RunAtLoad</key><true/></dict></plist>\n"
        f"{marker} accounts\nalice 501\n_www 70\n"
        f"{marker} processes\n  12   501  2048 /usr/libexec/radar\n"
    )
    scan = parse_survey(output, marker)
    assert (scan.version, scan.build, scan.accounts) == (
        "27.2.1",
        "26B131",
        {501: "alice", 70: "_www"},
    )
    assert scan.plists == [PLIST_RADAR]
    assert scan.processes == [Process(12, 501, 2048, "/usr/libexec/radar")]
    assert load_scan(dump_scan(scan)).plists == [PLIST_RADAR]
