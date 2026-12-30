"""The plan-then-apply engine, against a Mac in memory."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from inframac.engine import lint as lint_module
from inframac.engine.facts import Facts
from inframac.engine.plan import (
    NEEDS_ROOT,
    Outcome,
    Roles,
    Status,
    plan_machine,
    select,
)
from inframac.engine.records import RecordError, load_records
from inframac.engine.report import (
    HEADERS,
    PAGE_PATH,
    PAGE_WIDTHS,
    REPORT_ORDER,
    STATUS_EMOJIS,
    SYSTEM_MARK,
    render_page,
    summary,
    table_rows,
)
from inframac.engine.run import (
    RECORD_KINDS,
    RunOptions,
    bundled_roles,
    machine_records,
    run_machine,
    run_machines,
)
from inframac.inventory import Account, Machine, StatusPage
from inframac.ops.defaults import KEEP_MODE_SCRIPT, DefaultsRecord
from inframac.ops.packages import BREW, package_file, release_key
from inframac.pages import DOCS_URL
from inframac.transport.base import ACTIVATE_SETTINGS, CommandResult

from .fake_mac import FakeMac, parse_typed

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


PAGE = f"/Users/alice/{PAGE_PATH}"
"""The status page of the fake machine, in the home folder of its account."""


@pytest.mark.parametrize(
    ("options", "written"),
    [
        (RunOptions(apply=True, page=True), True),
        (RunOptions(apply=False, page=True), True),
        (RunOptions(apply=True, page=True, skip=("container:*",)), True),
        (RunOptions(apply=True), False),
        (RunOptions(apply=True, page=True, only=("defaults:*",)), False),
        (RunOptions(apply=True, page=True, roles=("owner",)), False),
    ],
)
def test_a_run_of_every_record_writes_the_status_page(options, written):
    mac = FakeMac()
    run_machine(machine(), mac, records(), bundled_roles(), options)
    assert (PAGE in mac.files) is written
    if written:
        assert mac.files[PAGE].mode == "600"
        assert "<h1>lab</h1>" in (mac.files[PAGE].content or "")


def test_the_status_page_escapes_each_value():
    outcome = Outcome(None, "lab", None, Status.ERROR, note="<b>rain & wind</b>")
    when = datetime(2026, 12, 20, 14, 5, tzinfo=UTC)
    page = render_page("lab", "check", [outcome], when=when, skip=("defaults:a*",))
    assert "&lt;b&gt;rain &amp; wind&lt;/b&gt;" in page
    assert '<tr class="error">' in page
    assert "<p>Left out: <code>defaults:a*</code></p>" in page
    assert "<p>check at 2026-12-20 14:05 +0000, inframac " in page


def test_the_status_page_marks_each_status_and_links_the_records_of_the_package():
    package = records()
    unit = next(record for record in package if record.id.endswith(":Unit"))
    # A machine file named like the file of the package: same source, other value.
    local = replace(unit, value="fahrenheit")
    outcomes = [
        Outcome(unit, "lab", "alice", Status.OK),
        Outcome(local, "lab", "alice", Status.CHANGE),
        Outcome(None, "lab", None, Status.ERROR),
    ]
    when = datetime(2026, 12, 20, 14, 5, tzinfo=UTC)
    page = render_page("lab", "check", outcomes, when=when, documented=package)
    url = f"{DOCS_URL}/records/test#defaults-org-example-weather-unit"
    assert (
        f'<td><a href="{url}">defaults:org.example.weather:Unit</a></td><td>✅ ok</td>'
    ) in page
    assert "<td>defaults:org.example.weather:Unit</td><td>🔄 change</td>" in page
    assert "<td></td><td>❗ error</td>" in page
    # Without the records of the package, no record links to the docs.
    assert "<a " not in render_page("lab", "check", outcomes, when=when)


def test_the_status_page_lists_the_records_to_act_on_first():
    outcomes = [
        Outcome(None, "lab", "alice", Status.OK),
        Outcome(None, "lab", "alice", Status.SKIPPED),
        Outcome(None, "lab", "alice", Status.CHANGE),
        Outcome(None, "lab", None, Status.ERROR),
    ]
    when = datetime(2026, 12, 20, 14, 5, tzinfo=UTC)
    page = render_page("lab", "check", outcomes, when=when)
    rows = re.findall(r'<tr class="([a-z]+)">', page)
    assert rows == ["error", "change", "ok", "skipped"]
    # The title names the machine, which no column repeats.
    assert "<td>lab</td>" not in page


def test_the_status_page_shows_the_steps_of_the_machine_first():
    outcomes = [Outcome(None, "lab", "alice", Status.OK)]
    when = datetime(2026, 12, 20, 14, 5, tzinfo=UTC)
    page = render_page(
        "lab",
        "check",
        outcomes,
        when=when,
        guide_title="Reach this Mac",
        guide_steps=("Accept the invite in Tailscale.", "Connect to `lab` as <bob>."),
    )
    assert (
        "<h1>lab</h1>\n<h2>Reach this Mac</h2>\n<ol>\n"
        "<li>Accept the invite in Tailscale.</li>\n"
        "<li>Connect to <code>lab</code> as &lt;bob&gt;.</li>\n</ol>\n<p>check at"
    ) in page
    # Without a title, the page holds no section of steps.
    assert "<h2>" not in render_page("lab", "check", outcomes, when=when)


def test_a_run_writes_the_steps_of_the_machine_file_on_its_status_page():
    mac = FakeMac()
    guide = StatusPage("Reach this Mac", ("Connect to `lab`.",))
    target = replace(machine(), status_page=guide)
    run_machine(target, mac, records(), bundled_roles(), RunOptions(page=True))
    assert "<li>Connect to <code>lab</code>.</li>" in (mac.files[PAGE].content or "")


def test_the_columns_of_the_status_page_fill_the_window() -> None:
    assert set(PAGE_WIDTHS) <= {column.id for column in HEADERS}
    assert sum(PAGE_WIDTHS.values()) == 100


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


def test_a_merged_table_is_written_key_by_key():
    """The write names no key the record does not, so it cannot drop one.

    The read of a domain can lag its file, where an agent writes it back, so
    the dictionary is never written back whole.
    """
    mac = FakeMac(
        domains={"org.example.weather": {"Forecast": {"Days": 3, "Theme": "sunny"}}}
    )
    (outcome,) = plan(mac, MERGE)
    (step,) = outcome.steps
    assert step.argv == (
        "/usr/bin/defaults",
        "write",
        "org.example.weather",
        "Forecast",
        "-dict-add",
        "Days",
        "-int",
        "5",
    )


MERGE_ONCE = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
merge = true
once = true
roles = ["owner"]

[defaults.value]
Days = 5
Wind = 12
"""


def test_a_merged_table_with_once_writes_only_the_keys_that_hold_none():
    mac = FakeMac(
        domains={"org.example.weather": {"Forecast": {"Days": 3, "Theme": "sunny"}}}
    )
    (outcome,) = plan(mac, MERGE_ONCE)
    (step,) = outcome.steps
    assert step.argv == (
        "/usr/bin/defaults",
        "write",
        "org.example.weather",
        "Forecast",
        "-dict-add",
        "Wind",
        "-int",
        "12",
    )
    assert [o.status for o in apply(mac, MERGE_ONCE)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Days": 3,
        "Theme": "sunny",
        "Wind": 12,
    }
    assert statuses(plan(mac, MERGE_ONCE)) == [
        ("defaults:org.example.weather:Forecast", Status.OK)
    ]


def test_a_merged_table_with_once_seeds_every_key_where_the_domain_holds_none():
    mac = FakeMac()
    (outcome,) = plan(mac, MERGE_ONCE)
    (step,) = outcome.steps
    assert step.argv == (
        "/usr/bin/defaults",
        "write",
        "org.example.weather",
        "Forecast",
        "-dict-add",
        "Days",
        "-int",
        "5",
        "Wind",
        "-int",
        "12",
    )


SEEDED = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
merge = true
roles = ["owner"]

[defaults.value]
Alerts = { Storm = true }

[defaults.seed]
Alerts = { Issued = 2026-12-01T12:00:00 }
Station = "Harbor"
"""


def test_a_seed_goes_in_with_a_new_key_and_never_compares_its_values():
    mac = FakeMac()
    assert [outcome.status for outcome in apply(mac, SEEDED)] == [Status.APPLIED]
    forecast = mac.domains["org.example.weather"]["Forecast"]
    assert forecast == {
        "Alerts": {"Issued": datetime(2026, 12, 1, 12), "Storm": True},
        "Station": "Harbor",
    }
    forecast["Alerts"]["Issued"] = datetime(2026, 12, 24, 8)
    forecast["Station"] = "Lighthouse"
    assert statuses(plan(mac, SEEDED)) == [
        ("defaults:org.example.weather:Forecast", Status.OK)
    ]


@pytest.mark.parametrize(
    ("lost", "issued", "note"),
    [
        (
            ("Station",),
            datetime(2026, 12, 24, 8),
            "The seed adds Station, which Forecast lacks.",
        ),
        (
            ("Alerts", "Issued"),
            datetime(2026, 12, 1, 12),
            "The seed adds Alerts.Issued, which Forecast lacks.",
        ),
    ],
)
def test_a_seed_key_that_the_domain_lacks_is_a_change(lost, issued, note):
    mac = FakeMac()
    apply(mac, SEEDED)
    forecast = mac.domains["org.example.weather"]["Forecast"]
    forecast["Alerts"]["Issued"] = datetime(2026, 12, 24, 8)
    *parents, name = lost
    table = forecast
    for parent in parents:
        table = table[parent]
    del table[name]
    (outcome,) = plan(mac, SEEDED)
    assert (outcome.status, outcome.note) == (Status.CHANGE, note)
    assert [outcome.status for outcome in apply(mac, SEEDED)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Alerts": {"Issued": issued, "Storm": True},
        "Station": "Harbor",
    }


ONCE_SEEDED = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
merge = true
once = true
value = { Days = 5 }
seed = { Station = "Harbor" }
roles = ["owner"]
"""


def test_a_merged_table_with_once_adds_a_seed_key_that_the_domain_lacks():
    mac = FakeMac(domains={"org.example.weather": {"Forecast": {"Days": 3}}})
    (outcome,) = plan(mac, ONCE_SEEDED)
    assert (outcome.status, outcome.note) == (
        Status.CHANGE,
        "The seed adds Station, which Forecast lacks.",
    )
    assert [outcome.status for outcome in apply(mac, ONCE_SEEDED)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Days": 3,
        "Station": "Harbor",
    }


def test_a_seed_fills_only_the_keys_that_the_domain_lacks():
    issued = datetime(2026, 12, 24, 8)
    mac = FakeMac(
        domains={
            "org.example.weather": {
                "Forecast": {"Alerts": {"Issued": issued, "Storm": False}}
            }
        }
    )
    assert [outcome.status for outcome in apply(mac, SEEDED)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Alerts": {"Issued": issued, "Storm": True},
        "Station": "Harbor",
    }


RADAR_VIEW = """
[[defaults]]
domain = "org.example.weather"
key = "Views"
merge = true
value = { Radar = { zoom = 3 } }
seed = { Radar = { units = "metric" } }
roles = ["owner"]
"""

FORECAST_VIEW = """
[[defaults]]
domain = "org.example.weather"
key = "Views"
merge = true
value = { Forecast = { days = 7 } }
seed = { Forecast = { hourly = true } }
roles = ["owner"]
"""


@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize(
    "text", [RADAR_VIEW + FORECAST_VIEW, FORECAST_VIEW + RADAR_VIEW]
)
def test_two_merged_records_of_one_key_each_seed_their_own_table(text, held):
    mac = FakeMac()
    if held:
        # The values of the records alone, as an earlier write left them.
        mac.domains["org.example.weather"] = {
            "Views": {"Forecast": {"days": 7}, "Radar": {"zoom": 3}}
        }
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED] * 2
    assert mac.domains["org.example.weather"]["Views"] == {
        "Forecast": {"days": 7, "hourly": True},
        "Radar": {"units": "metric", "zoom": 3},
    }


NESTED = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
merge = true
roles = ["owner"]

[defaults.value]
Alerts = { Storm = true }
"""


def test_a_merged_table_sets_a_nested_table_and_keeps_the_keys_beside():
    mac = FakeMac(
        domains={
            "org.example.weather": {
                "Forecast": {
                    "Alerts": {"Storm": False, "Rain": True},
                    "Theme": "sunny",
                }
            }
        }
    )
    (outcome,) = plan(mac, NESTED)
    (step,) = outcome.steps
    assert step.argv[4:6] == ("-dict-add", "Alerts")
    assert parse_typed([step.argv[6]]) == {"Storm": True, "Rain": True}
    assert [o.status for o in apply(mac, NESTED)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {
        "Alerts": {"Storm": True, "Rain": True},
        "Theme": "sunny",
    }


def test_a_merge_replaces_a_value_that_is_no_table():
    mac = FakeMac(domains={"org.example.weather": {"Forecast": "daily"}})
    (outcome,) = plan(mac, MERGE)
    (step,) = outcome.steps
    assert "-dict-add" not in step.argv
    assert [o.status for o in apply(mac, MERGE)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == {"Days": 5}


TILES = """
[[defaults]]
domain = "org.example.dock"
key = "tiles"
value = [{ kind = "app", data = { url = "file:///Applications/Recipes.app/" } }]
merge = true
roles = ["owner"]
"""


def test_a_merged_array_keeps_the_keys_that_the_app_adds_to_its_tables():
    mac = FakeMac(domains={"org.example.dock": {"tiles": []}})
    assert [outcome.status for outcome in apply(mac, TILES)] == [Status.APPLIED]
    tiles = mac.domains["org.example.dock"]["tiles"]
    assert tiles == [
        {"kind": "app", "data": {"url": "file:///Applications/Recipes.app/"}}
    ]
    # The app adds an ID and a label to the tile it loads.
    tiles[0]["id"] = 42
    tiles[0]["data"]["label"] = "Recipes"
    assert [outcome.status for outcome in plan(mac, TILES)] == [Status.OK]
    # A second tile makes the array longer: the record sets it again.
    tiles.append({"kind": "app"})
    assert [outcome.status for outcome in plan(mac, TILES)] == [Status.CHANGE]


SHELF = """
[[defaults]]
domain = "org.example.pantry"
key = "Shelves"
item = { name = "Spices" }
value = { full = false }
roles = ["owner"]
"""


def test_an_item_merges_the_value_into_the_table_that_it_picks():
    shelves = [
        {"name": "Flour", "full": True},
        {"name": "Spices", "full": True, "jars": 12},
    ]
    mac = FakeMac(domains={"org.example.pantry": {"Shelves": shelves}})
    (outcome,) = plan(mac, SHELF)
    assert (outcome.record.id, outcome.status, outcome.current, outcome.desired) == (
        "defaults:org.example.pantry:Shelves[name=Spices]",
        Status.CHANGE,
        '{"full": true}',
        '{"full": false}',
    )
    assert [outcome.status for outcome in apply(mac, SHELF)] == [Status.APPLIED]
    assert mac.domains["org.example.pantry"]["Shelves"] == [
        {"name": "Flour", "full": True},
        {"name": "Spices", "full": False, "jars": 12},
    ]
    assert [outcome.status for outcome in plan(mac, SHELF)] == [Status.OK]


@pytest.mark.parametrize(
    "domain", [{}, {"Shelves": [{"name": "Flour"}]}, {"Shelves": "Flour"}]
)
def test_an_item_that_no_table_matches_is_in_sync(domain):
    mac = FakeMac(domains={"org.example.pantry": domain})
    (outcome,) = plan(mac, SHELF)
    assert (outcome.status, outcome.current) == (Status.OK, "(absent)")


VERSION_KEY = """
[[defaults]]
domain = "org.example.weather"
key = "LastSeenVersion"
value = "{macos-version}"
once = true
roles = ["owner"]
"""


def test_a_value_can_name_the_version_of_macos():
    mac = FakeMac(version="27.2.1")
    assert [outcome.status for outcome in apply(mac, VERSION_KEY)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"] == {"LastSeenVersion": "27.2.1"}


def test_a_value_that_names_an_unknown_version_of_macos_fails():
    (outcome,) = plan(FakeMac(version=""), VERSION_KEY)
    assert outcome.status is Status.ERROR
    assert "sw_vers" in outcome.note


BANNER_KEY = """
[[defaults]]
domain = "org.example.browser"
key = "BannerDismissed"
value = "{safari-major-version}"
roles = ["owner"]
"""


def test_a_value_can_name_the_major_version_of_safari():
    mac = FakeMac(safari="22626.1.20")
    assert [outcome.status for outcome in apply(mac, BANNER_KEY)] == [Status.APPLIED]
    assert mac.domains["org.example.browser"] == {"BannerDismissed": "22626"}
    (outcome,) = plan(FakeMac(safari=""), BANNER_KEY)
    assert outcome.status is Status.ERROR
    assert "CFBundleVersion" in outcome.note


GUEST_PAGE_KEY = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
value = "{guest-page}"
roles = ["owner"]
when = ["guest-page"]
"""


def test_a_value_can_name_the_guest_page_of_the_machine():
    page = "http://orchard-mac.tail1234.ts.net:8080/"
    mac = FakeMac()
    outcomes = apply(mac, GUEST_PAGE_KEY, replace(machine(), guest_page=page))
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.domains["org.example.weather"] == {"Forecast": page}
    (skipped,) = plan(FakeMac(), GUEST_PAGE_KEY)
    assert skipped.status is Status.SKIPPED


TILES_KEY = """
[[defaults]]
domain = "org.example.pantry"
key = "Shelves"
value = [
  { File = "file:///Applications/Pear%20Jar.app/" },
  { File = "file:///Applications/Plum.app/" },
  { Label = "Spacer" },
]
merge = true
once = true
existing-only = true
roles = ["owner"]
"""


def test_existing_only_leaves_out_the_items_of_missing_files():
    mac = FakeMac(folders={"/Applications/Pear Jar.app"})
    assert [outcome.status for outcome in apply(mac, TILES_KEY)] == [Status.APPLIED]
    assert mac.domains["org.example.pantry"]["Shelves"] == [
        {"File": "file:///Applications/Pear%20Jar.app/"},
        {"Label": "Spacer"},
    ]
    assert [outcome.status for outcome in apply(mac, TILES_KEY)] == [Status.OK]


def test_once_sets_only_what_the_domain_lacks():
    text = """
[[defaults]]
domain = "org.example.weather"
key = "Positions"
merge = true
once = true
roles = ["owner"]

[defaults.value]
Lisbon = 1.5
Oslo = 2.5

[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
once = true
roles = ["owner"]
"""
    mac = FakeMac(
        domains={
            "org.example.weather": {"Positions": {"Lisbon": 9.0}, "Unit": "kelvin"}
        }
    )
    assert [outcome.status for outcome in apply(mac, text)] == [
        Status.APPLIED,
        Status.OK,
    ]
    assert mac.domains["org.example.weather"] == {
        "Positions": {"Lisbon": 9.0, "Oslo": 2.5},
        "Unit": "kelvin",
    }


ENCODED = """
[[defaults]]
domain = "org.example.weather"
key = "Forecast"
encoding = "json"
roles = ["owner"]

[defaults.value]
Days = 5
"""


def test_an_encoded_value_compares_by_its_content():
    mac = FakeMac(domains={"org.example.weather": {"Forecast": b'{ "Days": 5 }'}})
    assert statuses(plan(mac, ENCODED)) == [
        ("defaults:org.example.weather:Forecast", Status.OK)
    ]
    mac.domains["org.example.weather"]["Forecast"] = b'{"Days": 3}'
    outcomes = plan(mac, ENCODED)
    assert (outcomes[0].status, outcomes[0].current) == (Status.CHANGE, '{"Days": 3}')
    assert outcomes[0].steps[0].argv[-2:] == ("-data", b'{"Days":5}'.hex())
    assert [outcome.status for outcome in apply(mac, ENCODED)] == [Status.APPLIED]
    assert mac.domains["org.example.weather"]["Forecast"] == b'{"Days":5}'


SUFFIXED = """
[[defaults]]
domain = "org.example.weather"
key = "Alerts_"
suffix-of = ["Unit", "Radar"]
value = false
roles = ["owner"]
"""


def test_suffix_of_sets_the_key_of_each_account():
    mac = FakeMac(
        domains={
            "org.example.weather": {
                "Unitbob": "celsius",
                "Radarbob": True,
                "Unitcarol": "kelvin",
                "Radarcarol": False,
                "UnitsShown": 3,
            }
        }
    )
    outcomes = apply(mac, SUFFIXED)
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("defaults:org.example.weather:Alerts_{suffix}", Status.APPLIED)
    ]
    domain = mac.domains["org.example.weather"]
    assert (domain["Alerts_bob"], domain["Alerts_carol"]) == (False, False)
    assert "Alerts_sShown" not in domain


def test_suffix_of_blocks_until_the_app_holds_an_account():
    outcomes = plan(
        FakeMac(domains={"org.example.weather": {"Unitbob": "x"}}), SUFFIXED
    )
    assert outcomes[0].status is Status.BLOCKED
    assert "sign in to the app" in outcomes[0].note


def test_a_domain_can_be_a_path_in_the_home_folder():
    text = """
[[defaults]]
domain = "{home}/Library/Group Containers/org.example.Weather/Weather"
key = "Unit"
value = "celsius"
roles = ["owner"]
"""
    mac = FakeMac()
    apply(mac, text)
    assert mac.domains == {
        "/Users/alice/Library/Group Containers/org.example.Weather/Weather": {
            "Unit": "celsius"
        }
    }


HIDDEN = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("held", "status", "current", "kept"),
    [
        ({"Unit": "fahrenheit"}, Status.CHANGE, "fahrenheit", {}),
        ({"Unit": "celsius"}, Status.OK, "celsius", {"Unit": "celsius"}),
        ({}, Status.OK, "celsius", {}),
    ],
)
def test_a_key_of_the_current_host_with_another_value_is_deleted(
    held, status, current, kept
):
    """Apps search the domain of the current host first, so its key hides the
    key of the domain of any host."""
    mac = FakeMac(
        domains={"org.example.weather": {"Unit": "celsius"}},
        host_domains={"org.example.weather": dict(held)},
    )
    [outcome] = plan(mac, HIDDEN)
    assert (outcome.status, outcome.current) == (status, current)
    assert ("current host" in outcome.note) is (status is Status.CHANGE)
    apply(mac, HIDDEN)
    assert mac.host_domains["org.example.weather"] == kept
    assert mac.domains["org.example.weather"] == {"Unit": "celsius"}
    assert statuses(plan(mac, HIDDEN)) == [
        ("defaults:org.example.weather:Unit", Status.OK)
    ]


def test_a_record_that_deletes_a_key_deletes_it_from_the_current_host_too():
    mac = FakeMac(host_domains={"org.example.weather": {"Unit": "fahrenheit"}})
    apply(mac, HIDDEN.replace('value = "celsius"', "absent = true"))
    assert mac.host_domains["org.example.weather"] == {}


@pytest.mark.parametrize(
    ("held", "value"),
    [(52, "52.0"), (52.0, "52"), (1, "true"), (True, "1"), (0, "false")],
)
def test_a_value_of_another_type_replaces_an_equal_number(held, value):
    """`defaults write` keeps the type of an equal number, so the change deletes
    the key first."""
    text = HIDDEN.replace('"Unit"', '"Days"').replace('"celsius"', value)
    mac = FakeMac(domains={"org.example.weather": {"Days": held}})
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert statuses(plan(mac, text)) == [
        ("defaults:org.example.weather:Days", Status.OK)
    ]


def test_records_of_one_key_in_both_domains_settle_in_one_run():
    text = HIDDEN + HIDDEN.replace("key =", "current-host = true\nkey =")
    mac = FakeMac(host_domains={"org.example.weather": {"Unit": "fahrenheit"}})
    apply(mac, text)
    assert mac.host_domains["org.example.weather"] == {"Unit": "celsius"}
    assert {outcome.status for outcome in plan(mac, text)} == {Status.OK}


AFTER = """
[[defaults]]
domain = "org.example.weather"
key = "Default"
value = "Lisbon"
after = ["defaults:org.example.weather:Cities"]
roles = ["owner"]

[[defaults]]
domain = "org.example.weather"
key = "Cities"
value = ["Lisbon", "Oslo"]
roles = ["owner"]
"""


def test_after_runs_a_record_after_the_ones_it_names():
    assert [record.id for record in records(AFTER)] == [
        "defaults:org.example.weather:Cities",
        "defaults:org.example.weather:Default",
    ]


def test_after_refuses_an_unknown_record():
    with pytest.raises(RecordError, match="names no record"):
        records(AFTER.replace("weather:Cities", "weather:Towns", 1))


def test_after_refuses_a_cycle():
    text = AFTER + 'after = ["defaults:org.example.weather:Default"]\n'
    with pytest.raises(RecordError, match="cycle"):
        records(text)


def test_after_refuses_a_record_of_another_kind():
    text = (
        AFTER.replace(
            'after = ["defaults:org.example.weather:Cities"]',
            'after = ["container:*"]',
        )
        + '\n[[container]]\napp = "org.example.Recipes"\nprocess = "Recipes"\n'
        + 'roles = ["owner"]\n'
    )
    with pytest.raises(RecordError, match="of another kind"):
        records(text)


def test_a_value_file_holds_a_value_toml_cannot():
    text = """
[[defaults]]
domain = "com.apple.Terminal"
key = "Window Settings"
merge = true
once = true
value-file = "terminal-monokai-soda.plist"
roles = ["owner"]
"""
    mac = FakeMac(domains={"com.apple.Terminal": {"Window Settings": {"Basic": {}}}})
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    profiles = mac.domains["com.apple.Terminal"]["Window Settings"]
    assert sorted(profiles) == ["Basic", "Monokai Soda"]
    assert isinstance(profiles["Monokai Soda"]["Font"], bytes)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ('value-file = "../roles.toml"', "must name a .plist file"),
        ('value-file = "missing.plist"', "cannot load the value file"),
        ('value-file = "terminal-monokai-soda.plist"\nvalue = 1', "replaces value"),
    ],
)
def test_bad_value_files(value, message):
    text = f'[[defaults]]\ndomain = "a"\nkey = "b"\n{value}\nroles = ["owner"]\n'
    with pytest.raises(RecordError, match=message):
        records(text)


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


def test_a_virtual_session_counts_as_a_session():
    mac = FakeMac(console="bob", virtual_sessions={"alice"})
    two = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    outcomes = apply(mac, target_machine=two)
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}


KEY_REPEAT = """
[[defaults]]
domain = "NSGlobalDomain"
key = "KeyRepeat"
value = 2
roles = ["owner"]
"""


def activations(mac: FakeMac) -> list[str | None]:
    """The account of each run of `activateSettings`, `None` for the connection."""
    return [call.account for call in mac.calls if call.argv[0] == ACTIVATE_SETTINGS]


@pytest.mark.parametrize(
    ("console", "accounts"),
    [("alice", [None]), ("bob", ["bob"]), ("carol", []), ("root", [])],
    ids=["connection", "another account", "no record", "login window"],
)
def test_an_input_setting_applies_to_the_account_at_the_screen(console, accounts):
    """The drivers belong to the Mac, so a run for the account of a virtual
    session would change the keyboard of the person at the screen."""
    mac = FakeMac(console=console, virtual_sessions={"alice", "bob"} - {console})
    two = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    outcomes = apply(mac, KEY_REPEAT, two)
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}
    assert activations(mac) == accounts


def test_only_a_change_of_an_input_setting_reaches_the_drivers():
    mac = FakeMac()
    apply(mac)
    assert activations(mac) == []
    apply(mac, KEY_REPEAT)
    apply(mac, KEY_REPEAT)
    assert activations(mac) == [None]


def test_a_failed_activation_keeps_the_change(caplog):
    mac = FakeMac()
    mac.outputs[ACTIVATE_SETTINGS, "-u"] = (1, "")
    assert statuses(apply(mac, KEY_REPEAT)) == [
        ("defaults:NSGlobalDomain:KeyRepeat", Status.APPLIED)
    ]
    assert "the input settings of alice apply at its next login" in caplog.text


@pytest.mark.parametrize(
    ("domain", "key", "flag", "expected"),
    [
        ("NSGlobalDomain", "KeyRepeat", "", True),
        ("NSGlobalDomain", "KeyRepeat", "current-host = true", False),
        ("NSGlobalDomain", "AppleLocale", "", False),
        (
            "NSGlobalDomain",
            "com.apple.keyboard.modifiermapping.1-2-0",
            "current-host = true",
            True,
        ),
        ("com.apple.AppleMultitouchTrackpad", "Clicking", "", True),
        (
            "/var/root/Library/Preferences/.GlobalPreferences",
            "KeyRepeat",
            "root = true",
            False,
        ),
    ],
)
def test_the_drivers_take_the_input_settings_of_an_account(domain, key, flag, expected):
    text = KEY_REPEAT.replace("NSGlobalDomain", domain).replace("KeyRepeat", key)
    (record,) = records(f"{text}{flag}\n")
    assert record.is_input is expected


def test_a_container_without_launch_needs_no_session():
    """It creates the preferences folder, then its keys go in."""
    mac = FakeMac(console="root")
    text = RECORDS.replace(
        'process = "Recipes"\n', 'process = "Recipes"\nlaunch = false\n'
    )
    outcomes = apply(mac, text)
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}
    assert f"{CONTAINER}/Library/Preferences" in mac.folders


def test_a_container_opens_its_app_in_the_session_of_its_account():
    """The launch script runs as root in the session of the account at the
    screen, not in the session of the connection."""
    mac = FakeMac(console="bob")
    two = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    outcomes = apply(mac, target_machine=two)
    containers = {
        outcome.account: outcome.status
        for outcome in outcomes
        if outcome.record.kind == "container"
    }
    assert containers == {"alice": Status.BLOCKED, "bob": Status.APPLIED}
    assert (
        "/Users/bob/Library/Containers/org.example.Recipes/Data/Library/Preferences"
        in mac.folders
    )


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
    ("second", "expected"),
    [
        ("merge = true\nvalue = { Forecast = { days = 7 } }", Status.CHANGE),
        ("merge = true\nvalue = { Radar = { zoom = 5 } }", Status.ERROR),
        ("value = { Forecast = { days = 7 } }", Status.ERROR),
    ],
)
def test_two_merged_records_conflict_only_on_a_key_that_both_write(second, expected):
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
roles = ["desktop", "owner"]
"""
    outcomes = plan(FakeMac(), text)
    assert [outcome.status for outcome in outcomes] == [expected, expected]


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


ORCHARD_ROLES = """
[farm]
axis = "machine"

[orchard]
axis = "machine"
includes = ["farm"]

[greenhouse]
axis = "machine"
includes = ["farm"]

[gardener]
axis = "account"

[visitor]
axis = "account"
"""

ORCHARD_RECORDS = """
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["farm"]

[[defaults]]
domain = "org.example.weather"
key = "Radar"
value = true
roles = ["orchard"]

[[defaults]]
domain = "org.example.recipes"
key = "Servings"
value = 4
roles = ["gardener"]

[[defaults]]
domain = "org.example.recipes"
key = "Pie"
value = "apple"
roles = ["orchard", "gardener"]
"""


def test_the_roles_that_apply_a_record_count_the_roles_that_include_another():
    """A record of machine and account roles acts on the accounts alone."""
    roles = Roles.load(ORCHARD_ROLES)
    assert [roles.applying(record) for record in records(ORCHARD_RECORDS)] == [
        ["farm", "orchard", "greenhouse"],
        ["orchard"],
        ["gardener"],
        ["gardener"],
    ]


def test_the_roles_page_names_each_role_by_its_emoji():
    """The headings and the diagram of the roles page agree with `roles.toml`."""
    roles = bundled_roles()
    assert set(roles.emojis) == set(roles.axes)
    page = (Path(__file__).parents[1] / "docs" / "roles.md").read_text(encoding="UTF-8")
    missing = [
        role
        for role, emoji in roles.emojis.items()
        if f"\n### {emoji} `{role}`\n" not in page
        or f'{role}["{emoji} <b>{role}</b>' not in page
    ]
    assert missing == []


def test_an_emoji_that_is_not_a_string_is_refused():
    with pytest.raises(RecordError, match="emoji of role 'farm' must be a string"):
        Roles.load('[farm]\naxis = "machine"\nemoji = 7\n')


def test_a_machine_leaves_out_the_records_of_the_package_it_skips():
    kept = machine_records(replace(machine(), skip=("machine-name:*",)))
    assert kept
    assert [record for record in kept if record.kind == "machine-name"] == []


def test_the_report_says_what_the_tests_found_of_a_revived_record():
    text = (
        '[[defaults]]\ndomain = "org.example.weather"\nkey = "Hail"\nvalue = true\n'
        'roles = ["owner"]\nretired = "0.4.0"\n'
        'tested = { "27.2.1" = "ignored", "26.7.2" = "works" }\n'
    )
    kept = load_records([("test.toml", text)], RECORD_KINDS, revive=["defaults:*:Hail"])
    mac = FakeMac()
    (outcome,) = plan_machine(machine(), mac, Facts(mac), kept, bundled_roles())
    assert outcome.status is Status.CHANGE
    assert outcome.note == (
        "Retired in 0.4.0: works on macOS 26.7.2, ignored on macOS 27.2.1."
    )


def test_a_run_notes_a_key_that_no_scanned_binary_of_its_macos_carries(monkeypatch):
    """The note comes after the note of the status, and a skipped record gets none."""
    history = {
        "ShowRadarOverlay": {"27.2.1": False},
        "ShowSnowfallOverlay": {"27.2.1": False},
    }
    monkeypatch.setattr(lint_module, "bundled_key_history", lambda: history)
    text = (
        '[[defaults]]\ndomain = "com.apple.weather"\nkey = "ShowRadarOverlay"\n'
        'value = true\nroles = ["owner"]\n\n'
        '[[defaults]]\ndomain = "com.apple.weather"\nkey = "ShowSnowfallOverlay"\n'
        'value = true\nroles = ["owner"]\nmacos = ">=28.0"\n'
    )
    mac = FakeMac()
    outcomes = run_machine(machine(), mac, records(text), bundled_roles(), RunOptions())
    by_key = {
        outcome.record.key: outcome
        for outcome in outcomes
        if isinstance(outcome.record, DefaultsRecord)
    }
    assert by_key["ShowRadarOverlay"].status is Status.CHANGE
    assert by_key["ShowRadarOverlay"].note == (
        "No scanned binary of macOS 27.2.1 carries this key."
    )
    assert by_key["ShowSnowfallOverlay"].status is Status.SKIPPED
    assert by_key["ShowSnowfallOverlay"].note == "macOS 27.2.1 is not >=28.0."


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
    sync, step = outcome.steps
    assert sync.argv[3:] == ("inframac", "brew")
    assert step.input == '[brew]\n"jq" = "1.8.2"\n"meta-package-manager" = "8.4.0"\n'
    assert step.argv[-2:] == ("1 week", "best-effort")
    (applied,) = apply(mac, text)
    assert applied.status is Status.APPLIED


BASE_PACKAGES = """
[[packages]]
file = "base.toml"
roles = ["base"]
"""


def base_mac(**versions) -> FakeMac:
    """A Mac with every package of `base.toml`, at `versions` where given."""
    return FakeMac(
        installed={"brew": ["git", "htop", "jq", "meta-package-manager"]},
        **versions,
    )


def test_packages_upgrade_a_package_older_than_its_file():
    mac = base_mac(
        package_versions={"brew": {"git": "2.56.1", "jq": "1.7.1"}},
        offered={"brew": {"jq": "1.8.2"}},
    )
    (outcome,) = plan(mac, BASE_PACKAGES)
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.CHANGE,
        "4 installed, jq (brew) at 1.7.1",
        "upgrade jq (brew) to 1.8.2",
    )
    sync, upgrade = outcome.steps
    assert sync.argv[3:] == ("inframac", "brew")
    assert upgrade.argv[3:] == ("inframac", "1 week", "best-effort", "brew", "jq")
    (applied,) = apply(mac, BASE_PACKAGES)
    assert applied.status is Status.APPLIED


@pytest.mark.parametrize(
    "cached",
    [{}, {"meta-package-manager": "8.3.1"}],
    ids=["current-catalog", "old-catalog"],
)
def test_packages_upgrade_a_package_that_a_formula_record_installs(cached):
    # No mpm yet: the plan cannot read the version that the formula installs from
    # the catalog of Homebrew, which is old on a runner with no auto-update.
    text = '[[formula]]\nname = "meta-package-manager"\nroles = ["base"]\n'
    mac = FakeMac(
        executables={BREW},
        cached={"brew": cached},
        offered={"brew": package_file("base.toml")["brew"]},
    )
    formula, packages = apply(mac, text + BASE_PACKAGES)
    assert formula.status is Status.APPLIED
    assert packages.status is Status.APPLIED, packages.note


def test_packages_upgrade_mpm_from_inside_mpm():
    # Homebrew deletes the mpm that runs the upgrade when its cleanup is on. The
    # fake fails the upgrade, as the runner did, when the script spares nothing.
    mac = base_mac(
        package_versions={"brew": {"meta-package-manager": "8.3.1"}},
        offered={"brew": {"meta-package-manager": "8.4.0"}},
    )
    (outcome,) = plan(mac, BASE_PACKAGES)
    sync, upgrade = outcome.steps
    assert sync.argv[3:] == ("inframac", "brew")
    assert upgrade.argv[-1] == "meta-package-manager"
    assert "HOMEBREW_NO_CLEANUP_FORMULAE=meta-package-manager" in upgrade.argv[2]
    (applied,) = apply(mac, BASE_PACKAGES)
    assert applied.status is Status.APPLIED, applied.note
    assert mac.package_versions["brew"]["meta-package-manager"] == "8.4.0"


def test_packages_sync_a_manager_before_they_install_from_it():
    # The catalog that mpm reads is older than the one Homebrew publishes, like
    # on a Mac that has not synced for a week.
    mac = FakeMac(
        installed={"brew": ["git", "htop"]},
        cached={"brew": {"jq": "1.7.1"}},
        offered={"brew": {"jq": "1.8.2"}},
    )
    (applied,) = apply(mac, BASE_PACKAGES)
    assert applied.status is Status.APPLIED


def test_packages_sync_no_manager_that_has_no_sync():
    # mpm exits 2 on a sync of `mas`, which would stop the upgrade.
    text = """
[[packages]]
file = "workstation.toml"
roles = ["base"]
"""
    wanted = package_file("workstation.toml")
    mac = FakeMac(
        installed={manager: list(packages) for manager, packages in wanted.items()},
        package_versions={"mas": {"408981434": "10.0"}},
        offered={"mas": {"408981434": wanted["mas"]["408981434"]}},
    )
    (outcome,) = plan(mac, text)
    (step,) = outcome.steps
    assert " sync" not in step.argv[2]
    assert step.argv[-2:] == ("mas", "408981434")


def test_packages_keep_a_package_newer_than_its_file():
    mac = base_mac(package_versions={"brew": {"jq": "1.10.0"}})
    (outcome,) = plan(mac, BASE_PACKAGES)
    assert outcome.status is Status.OK


DESKTOP_PACKAGES = """
[[packages]]
file = "desktop.toml"
roles = ["base"]
"""

HELIUM_APP = "/Applications/Helium.app"

HELIUM_INFO = f"{HELIUM_APP}/Contents/Info.plist"


@pytest.mark.parametrize(
    "folders",
    [
        # Homebrew 7.0.24 still lists a cask whose app a person moved to the Trash.
        pytest.param(set(), id="no app"),
        # `test -e` passes on the empty folder of an app.
        pytest.param({HELIUM_APP}, id="empty folder"),
    ],
)
def test_packages_reinstall_a_cask_whose_app_is_gone(folders):
    mac = FakeMac(
        installed={"cask": ["helium-browser"]},
        cask_apps={"helium-browser": HELIUM_APP},
        folders=folders,
    )
    (outcome,) = plan(mac, DESKTOP_PACKAGES)
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.CHANGE,
        "0 installed, helium-browser (cask) with no app",
        "reinstall helium-browser (cask)",
    )
    sync, reinstall = outcome.steps
    assert sync.argv[3:] == ("inframac", "cask")
    assert reinstall.argv[-3:] == ("reinstall", "--cask", "helium-browser")
    (applied,) = apply(mac, DESKTOP_PACKAGES)
    assert applied.status is Status.APPLIED, applied.note


def test_packages_keep_a_cask_whose_app_is_there():
    mac = FakeMac(
        installed={"cask": ["helium-browser"]},
        cask_apps={"helium-browser": HELIUM_APP},
        folders={HELIUM_APP, HELIUM_INFO},
    )
    (outcome,) = plan(mac, DESKTOP_PACKAGES)
    assert outcome.status is Status.OK


def test_packages_adopt_the_app_of_a_cask_installed_by_hand():
    # mpm 8.4.0 stops with `It seems there is already an App at` on such an app.
    mac = FakeMac(
        cask_apps={"helium-browser": HELIUM_APP}, folders={HELIUM_APP, HELIUM_INFO}
    )
    (outcome,) = plan(mac, DESKTOP_PACKAGES)
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.CHANGE,
        "0 installed, helium-browser (cask) installed by hand",
        "adopt helium-browser (cask)",
    )
    sync, adopt = outcome.steps
    assert sync.argv[3:] == ("inframac", "cask")
    assert adopt.argv[-4:] == ("install", "--cask", "--adopt", "helium-browser")
    (applied,) = apply(mac, DESKTOP_PACKAGES)
    assert applied.status is Status.APPLIED, applied.note


def test_packages_restore_a_cask_with_no_app():
    mac = FakeMac(cask_apps={"helium-browser": HELIUM_APP})
    (outcome,) = plan(mac, DESKTOP_PACKAGES)
    assert outcome.desired == "install helium-browser (cask)"


def test_packages_report_an_upgrade_that_stays_older():
    # The manager offers a release older than the file, like a stale tap.
    mac = base_mac(
        package_versions={"brew": {"jq": "1.7.1"}}, offered={"brew": {"jq": "1.8.0"}}
    )
    (applied,) = apply(mac, BASE_PACKAGES)
    assert applied.status is Status.FAILED
    assert applied.note.startswith("Read back 4 installed, jq (brew) at 1.8.0,")


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        ("0.23.1.1", "0.23.4.1"),
        ("1.2", "1.2.1"),
        ("9.9", "10.0"),
        ("157.0.8103.78-1.1", "157.0.8103.78-1.2"),
        ("2026-11-30", "2026-12-03"),
    ],
)
def test_release_key_orders_versions(older, newer):
    assert release_key(older) < release_key(newer)


def test_packages_wait_for_mpm():
    text = """
[[packages]]
file = "base.toml"
roles = ["base"]
"""
    (outcome,) = plan(FakeMac(executables=set()), text)
    assert outcome.status is Status.BLOCKED
    assert outcome.note.startswith("mpm: Install mpm")


MACHINE_RECORD = {
    "defaults": [
        {
            "domain": "org.example.weather",
            "key": "Unit",
            "value": "fahrenheit",
            "roles": ["owner"],
        }
    ]
}


def test_the_records_of_a_machine_file_apply_to_that_machine():
    mac = FakeMac()
    lab = replace(machine(), records=MACHINE_RECORD)
    outcomes = run_machines_on(mac, lab)
    assert [outcome.record.source for outcome in outcomes if outcome.record] == [
        "lab.toml#defaults1"
    ]
    assert mac.domains["org.example.weather"]["Unit"] == "fahrenheit"


def test_a_record_of_a_machine_file_conflicts_with_a_bundled_one(monkeypatch):
    monkeypatch.setattr(
        "inframac.engine.run.bundled_files", lambda: [("test.toml", RECORDS)]
    )
    records_of_lab = machine_records(replace(machine(), records=MACHINE_RECORD))
    outcomes = plan_machine(
        machine(), FakeMac(), Facts(FakeMac()), records_of_lab, bundled_roles()
    )
    notes = {
        outcome.record.source: outcome.note
        for outcome in outcomes
        if outcome.record is not None
    }
    assert notes["lab.toml#defaults1"] == "Conflicts with test.toml#defaults1."


def test_a_machine_file_with_a_bad_record_fails_that_machine_alone():
    lab = replace(
        machine(), records={"defaults": [{"domain": "x", "roles": ["owner"]}]}
    )
    (outcome,) = run_machines([lab], RunOptions(only=("defaults:*",)))
    assert outcome.status is Status.ERROR
    assert outcome.note == "lab.toml#defaults1: missing keys key."


def run_machines_on(mac: FakeMac, target_machine: Machine):
    """Apply the records of the machine file of `target_machine` alone."""
    records_of_machine = [
        record
        for record in machine_records(target_machine)
        if record.source.startswith(f"{target_machine.name}.toml")
    ]
    return run_machine(
        target_machine, mac, records_of_machine, bundled_roles(), RunOptions(apply=True)
    )


ROOT_RECORD = """
[[defaults]]
domain = "/Library/Preferences/org.example.weather"
key = "Unit"
value = "celsius"
root = true
roles = ["base"]
"""


@pytest.mark.parametrize(
    ("problem", "errors"),
    [(None, []), ("Permission denied (publickey).", ["Permission denied"])],
)
def test_a_root_change_tests_a_new_connection(problem, errors):
    mac = FakeMac(remote=True)
    mac.reconnect_problem = lambda: problem
    outcomes = apply(mac, ROOT_RECORD)
    notes = [
        outcome.note
        for outcome in outcomes
        if outcome.record is None and outcome.status is Status.ERROR
    ]
    assert [note for note in notes if any(error in note for error in errors)] == notes
    assert len(notes) == len(errors)


REFUSED_SIGNATURE = """\
+---[ECDSA 256]---+
|      .o=+.      |
+----[SHA256]-----+
sign_and_send_pubkey: signing failed for ECDSA "alice@orchard-mac" from agent: agent refused operation
Permission denied (publickey).
"""
"""What `ssh` prints when the key agent of the controller signs nothing."""


def test_a_refused_signature_leaves_the_new_connection_untested():
    mac = FakeMac(remote=True)
    mac.reconnect_problem = lambda: REFUSED_SIGNATURE
    outcomes = apply(mac, ROOT_RECORD)
    (untested,) = [outcome for outcome in outcomes if outcome.record is None]
    assert untested.status is Status.BLOCKED
    assert "did not test one: sign_and_send_pubkey:" in untested.note
    assert "agent refused operation. Check by hand that `ssh lab true`" in untested.note


def test_a_root_write_keeps_the_mode_of_its_file():
    mac = FakeMac()
    (outcome,) = apply(mac, ROOT_RECORD)
    assert outcome.status is Status.APPLIED
    (write,) = [call for call in mac.calls if call.argv[:2] == ("/bin/sh", "-c")]
    assert write.root
    assert write.argv[2:] == (
        KEEP_MODE_SCRIPT,
        "inframac",
        "/Library/Preferences/org.example.weather.plist",
        "/usr/bin/defaults",
        "write",
        "/Library/Preferences/org.example.weather",
        "Unit",
        "-string",
        "celsius",
    )


def test_a_root_record_reads_its_domain_as_root():
    mac = FakeMac()
    apply(mac, ROOT_RECORD.replace("/Library/", "/var/root/Library/"))
    reads = [
        call.root
        for call in mac.calls
        if call.argv[:2] == ("/usr/bin/defaults", "export")
    ]
    assert reads
    assert all(reads)


@pytest.mark.parametrize(
    ("apply_changes", "status"), [(True, Status.APPLIED), (False, Status.CHANGE)]
)
def test_no_sudo_skips_a_root_record_without_reading_it(apply_changes, status):
    mac = FakeMac()
    outcomes = run_machine(
        machine(),
        mac,
        records(ROOT_RECORD + RECORDS),
        bundled_roles(),
        RunOptions(apply=apply_changes, sudo=False),
    )
    by_id = {
        outcome.record.id: outcome for outcome in outcomes if outcome.record is not None
    }
    root = by_id.pop("defaults:/Library/Preferences/org.example.weather:Unit")
    assert (root.status, root.note) == (Status.SKIPPED, NEEDS_ROOT)
    assert {outcome.status for outcome in by_id.values()} == {status}
    root_reads = [
        call
        for call in mac.calls
        if call.root and call.argv[:2] == ("/usr/bin/defaults", "export")
    ]
    assert root_reads == []


def test_a_root_read_that_sudo_refuses_says_why():
    mac = FakeMac()
    answer = mac.run_batch

    def refuse(commands, *, root=False, account=None, timeout=None):
        if not root:
            return answer(commands, account=account, timeout=timeout)
        refusal = "sudo: a password is required\n"
        return [CommandResult(tuple(argv), None, "", refusal) for argv in commands]

    mac.run_batch = refuse
    (outcome,) = plan(mac, ROOT_RECORD)
    assert outcome.status is Status.ERROR
    assert outcome.note.endswith(" failed: sudo: a password is required")


def test_a_root_record_names_the_path_of_its_file():
    with pytest.raises(RecordError, match="root = true needs the path"):
        records(ROOT_RECORD.replace("/Library/Preferences/", ""))


def test_report_lists_each_record_with_the_ones_to_act_on_last() -> None:
    """Within a status, the rows follow the machine, the account and the record
    ID, regardless of case, and not the order of the run."""
    outcomes = [
        Outcome(None, "lisbon", None, Status.ERROR),
        Outcome(None, "rome", None, Status.OK),
        Outcome(None, "porto", None, Status.CHANGE),
        Outcome(None, "quito", None, Status.SKIPPED),
        Outcome(None, "oslo", "bob", Status.OK),
        Outcome(None, "oslo", "Alice", Status.OK),
    ]
    rows = [(row[0], row[1], row[3]) for row in table_rows(outcomes)]
    assert rows == [
        ("quito", "", "skipped"),
        ("oslo", "Alice", "ok"),
        ("oslo", "bob", "ok"),
        ("rome", "", "ok"),
        ("porto", "", "change"),
        ("lisbon", "", "error"),
    ]
    statuses = [row[3] for row in table_rows(outcomes, plain=False)]
    assert statuses[0] == "➖ skipped"
    assert statuses[-1] == "❗ error"


def test_a_record_of_the_whole_machine_shows_system_as_its_account() -> None:
    """In the table and on the status page, a record of the whole machine shows
    `SYSTEM_MARK` as its account. The formats that scripts read leave it empty,
    and a failure of the whole machine shows no account in either."""
    record = records()[0]
    outcomes = [
        Outcome(record, "oslo", "alice", Status.OK),
        Outcome(record, "oslo", None, Status.BLOCKED),
        Outcome(None, "oslo", None, Status.ERROR),
    ]
    shown = [row[1] for row in table_rows(outcomes, plain=False)]
    assert shown == ["alice", SYSTEM_MARK, ""]
    assert [row[1] for row in table_rows(outcomes)] == ["alice", "", ""]
    when = datetime(2026, 12, 20, 14, 5, tzinfo=UTC)
    page = render_page("oslo", "check", outcomes, when=when)
    assert page.count(f"<td>{SYSTEM_MARK}</td>") == 1


def test_report_order_holds_each_status_once() -> None:
    assert sorted(REPORT_ORDER) == sorted(Status)


def test_each_status_has_an_emoji_of_its_own() -> None:
    assert sorted(STATUS_EMOJIS) == sorted(Status)
    assert len(set(STATUS_EMOJIS.values())) == len(Status)


def test_the_summary_counts_each_status_after_its_emoji() -> None:
    outcomes = [
        Outcome(None, "lab", None, Status.BLOCKED),
        Outcome(None, "lab", None, Status.OK),
        Outcome(None, "lab", None, Status.OK),
    ]
    assert summary(outcomes) == "✅ 2 ok, ✋ 1 blocked"
    assert summary([]) == "No record applies."


ORCHARD = """\
[[defaults]]
domain = "org.example.orchard"
key = "Apples"
value = 3
roles = ["owner"]

[[defaults]]
domain = "org.example.orchard"
key = "Pears"
value = 5
roles = ["owner"]

[[defaults]]
domain = "org.example.orchard"
container = "org.example.barn"
key = "Hay"
value = 8
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("only", "skip", "kept"),
    [
        ((), (), ["Apples", "Pears", "Hay"]),
        ((), ("defaults:org.example.barn/*",), ["Apples", "Pears"]),
        (("*:Apples", "*:Hay"), ("defaults:org.example.barn/*",), ["Apples"]),
        ((), ("*:Pears", "*:Hay"), ["Apples"]),
    ],
)
def test_skip_leaves_out_records_after_only(only, skip, kept):
    records = load_records([("orchard.toml", ORCHARD)], RECORD_KINDS)
    selected = select(records, only=only, skip=skip)
    assert [record.id.rpartition(":")[2] for record in selected] == kept
