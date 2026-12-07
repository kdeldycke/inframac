"""The catalog of the services of macOS, and the launchd survey that feeds it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from inframatic.catalog import (
    OFF_MARK,
    ON_MARK,
    OTHER,
    SIP_CAUTION,
    Catalog,
    CatalogError,
    Entry,
    Family,
    default_folder,
    dump_family,
    load_catalog,
    merge,
    off_for,
    parse_family,
    render_page,
    running,
    service_pages,
    write_pages,
)
from inframatic.engine.run import bundled_records, bundled_roles
from inframatic.ops.launchd import (
    Plist,
    Process,
    Survey,
    dump_scan,
    load_scan,
    parse_services,
    parse_survey,
    starts_of,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from inframatic.engine.records import Record


def test_every_service_record_names_a_service_of_the_catalog():
    """A record of machine roles acts on a daemon, one of account roles on an agent."""
    catalog = load_catalog()
    missing = [key for key in off_for(bundled_records()) if catalog.find(*key) is None]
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


def test_merge_adds_new_services_to_other_and_marks_the_ones_gone():
    scan = Survey("27.3", "26D50", [PLIST_WEATHER, PLIST_RADAR])
    catalog, changes = merge(weather_catalog(), scan)
    assert [change[:3] for change in changes] == [
        ["new", "agent", "org.example.radar"],
        ["removed", "agent", "org.example.tides"],
    ]
    assert catalog.families[OTHER].entries["agent", "org.example.radar"].added == "27.3"
    assert catalog.find("agent", "org.example.tides")[1].removed == "27.3"
    assert catalog.scans == ["27.2", "27.3"]


def test_an_older_scan_moves_added_back_and_keeps_the_newer_program():
    older = Plist("daemon", "org.example.weatherd", "/usr/sbin/weatherd", ("at load",))
    catalog, changes = merge(weather_catalog(), Survey("26.4", "25E100", [older]))
    entry = catalog.find("daemon", "org.example.weatherd")[1]
    assert (entry.added, entry.program) == ("26.4", "/usr/libexec/weatherd")
    assert ["added", "daemon", "org.example.weatherd", "27.2 -> 26.4"] in changes
    # An older version lacked the tides: that says nothing of when they left.
    assert catalog.find("agent", "org.example.tides")[1].removed is None


def test_an_older_scan_marks_its_new_services_gone_from_the_newer_scans():
    catalog, changes = merge(weather_catalog(), Survey("26.4", "25E100", [PLIST_RADAR]))
    entry = catalog.find("agent", "org.example.radar")[1]
    assert (entry.added, entry.removed) == ("26.4", "27.2")
    detail = "shipped by 26.4, gone from 27.2"
    assert ["new", "agent", "org.example.radar", detail] in changes
    # A version between the two ships it too: it left at 27.2 all the same.
    catalog, _ = merge(catalog, Survey("26.9", "25H1", [PLIST_RADAR]))
    assert catalog.find("agent", "org.example.radar")[1].removed == "27.2"


def test_a_survey_of_what_runs_sets_first_seen():
    scan = Survey(
        "27.2",
        "26C1",
        [PLIST_WEATHER],
        domains={"system": {88: "org.example.weatherd"}},
    )
    catalog, changes = merge(weather_catalog(), scan)
    assert catalog.find("daemon", "org.example.weatherd")[1].first_seen == "27.2"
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


def service_records(*tables: tuple[str, bool, str]) -> list[Record]:
    """A `service` record per label, `enabled` value and role."""
    from inframatic.engine.records import load_records  # noqa: PLC0415
    from inframatic.engine.run import RECORD_KINDS  # noqa: PLC0415

    text = "".join(
        f'[[service]]\nlabel = "{label}"\nenabled = {str(enabled).lower()}\n'
        f'roles = ["{role}"]\n\n'
        for label, enabled, role in tables
    )
    return load_records([("test.toml", text)], RECORD_KINDS)


def server_records(label: str) -> list[Record]:
    """A record that turns the service of `label` off on servers."""
    return service_records((label, False, "server"))


def test_render_page_marks_the_roles_that_turn_a_service_on_or_off():
    records = service_records(
        ("org.example.weatherd", False, "server"), ("org.example.tides", True, "admin")
    )
    page = render_page(weather_catalog(), records)
    assert "(services-weather)=\n## Weather\n" in page
    assert f"| Service | [{bundled_roles().emojis['base']}](roles.md#base) |" in page
    # The columns follow roles.toml: base, desktop, server, ci, owner, admin and
    # guest. `ci` includes `server`, so it gets the mark of its record too.
    off = f"|  |  | {OFF_MARK} | {OFF_MARK} |  |  |  |"
    assert f"| [`org.example.weatherd`](services/org.example.weatherd.md) {off}" in page
    on = f"|  |  |  |  |  | {ON_MARK} |  |"
    assert f"| [`org.example.tides`](services/org.example.tides.md) {on}" in page


def test_the_page_of_a_service_merges_its_kinds_and_ends_on_its_notes():
    catalog = weather_catalog()
    family = catalog.families["weather"]
    family.entries["daemon", "com.apple.weatherd"] = Entry(
        "daemon",
        "com.apple.weatherd",
        "/usr/libexec/weatherd",
        ("on demand",),
        added="27.2",
        role="Forecasts of the city.",
        notes="Reads the barometer of the roof.",
    )
    family.entries["agent", "com.apple.weatherd"] = Entry(
        "agent", "com.apple.weatherd", "/usr/libexec/weatherd", ("at load",)
    )
    pages = service_pages(catalog, server_records("com.apple.weatherd"))
    assert sorted(pages) == [
        "com.apple.weatherd",
        "org.example.tides",
        "org.example.weatherd",
    ]
    page = pages["com.apple.weatherd"]
    assert page.startswith(
        "---\norphan: true\nedit-path: inframatic/data/services/weather.toml\n---\n\n"
        "# {octicon}`server` com.apple.weatherd\n\nForecasts of the city.\n\n"
        f"{SIP_CAUTION}\n\n```{{container}} service-facts\nKind\n: daemon and agent\n"
    )
    # A fact that both kinds share takes one definition, the others one per kind.
    assert "\n\nFamily\n: {ref}`Weather <services-weather>`\n\n" in page
    assert "\n\nStarts\n: daemon: on demand\n: agent: at load\n\n" in page
    assert "\n\nOff for\n: daemon: `server`\n: agent: No role\n```\n\n" in page
    assert page.endswith("\n\nReads the barometer of the roof.\n")
    # SIP protects the services of macOS alone.
    assert SIP_CAUTION not in pages["org.example.weatherd"]


def test_write_pages_deletes_the_page_of_a_service_gone(tmp_path):
    folder = tmp_path / "services"
    pages = {"org.example.weatherd": "Sun.\n", "org.example.tides": "Moon.\n"}
    assert write_pages(pages, folder) == [
        folder / "org.example.tides.md",
        folder / "org.example.weatherd.md",
    ]
    assert write_pages({"org.example.weatherd": "Sun.\n"}, folder) == [
        folder / "org.example.tides.md"
    ]
    assert [path.name for path in folder.iterdir()] == ["org.example.weatherd.md"]


def test_starts_of_reads_each_trigger():
    plist = {
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "StartInterval": 60,
    }
    assert starts_of(plist) == ("at load", "kept alive", "every 60 s")
    assert starts_of({"MachServices": {"org.example.weather": True}}) == ("on demand",)
    assert starts_of({}) == ("on request",)


def test_parse_services_reads_the_padded_rows_of_launchctl_print():
    text = (
        "system = {\n\tservices = {\n"
        "\t\t     375      -     \torg.example.weatherd\n"
        "\t\t       0      -     \torg.example.tides\n"
        "\t}\n}\n"
    )
    assert parse_services(text) == {375: "org.example.weatherd"}


def test_parse_survey_splits_the_parts_of_the_script():
    marker = "@@inframatic-test"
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
