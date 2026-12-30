"""Keychain, login item, favorite server, profile, privacy and other records.

Each runs on a Mac in memory.
"""

from __future__ import annotations

import json
import plistlib
import struct
from datetime import datetime

import pytest

from inframac.engine.plan import Status
from inframac.inventory import Account
from inframac.ops import favorite_servers
from inframac.ops.defaults import PGREP, same_value
from inframac.ops.keychain import digest
from inframac.ops.login_items import READ_SCRIPT
from inframac.ops.privacy import QUERY
from inframac.ops.profiles import installed_profiles
from inframac.secrets import SecretReference

from .fake_mac import FakeFile, FakeMac
from .test_engine import apply, machine, plan

HOME = "/Users/alice"


KEYCHAIN = """
[[keychain]]
service = "org.example.weather"
password = "keychain:weather-api"
roles = ["owner"]
"""


@pytest.fixture
def secret(monkeypatch):
    value = 'sun "and" \\\\ rain'
    monkeypatch.setattr(SecretReference, "reveal", lambda self: value)
    return value


def test_a_keychain_item_goes_through_stdin_and_never_shows(secret):
    mac = FakeMac()
    outcomes = plan(mac, KEYCHAIN)
    assert (outcomes[0].status, outcomes[0].current) == (Status.CHANGE, "absent")
    step = outcomes[0].steps[0]
    assert secret not in " ".join(step.argv)
    assert step.secrets == (secret,)
    assert [outcome.status for outcome in apply(mac, KEYCHAIN)] == [Status.APPLIED]
    assert mac.keychain == {("org.example.weather", "alice"): secret}
    assert [outcome.status for outcome in plan(mac, KEYCHAIN)] == [Status.OK]


def test_a_keychain_item_with_another_password_changes(secret):
    mac = FakeMac(keychain={("org.example.weather", "alice"): "old"})
    outcomes = plan(mac, KEYCHAIN)
    assert (outcomes[0].status, outcomes[0].current) == (Status.CHANGE, "differs")


def test_a_locked_keychain_is_an_error_and_not_a_missing_item(secret):
    mac = FakeMac(
        keychain={("org.example.weather", "alice"): secret}, keychain_locked=True
    )
    outcomes = plan(mac, KEYCHAIN)
    assert outcomes[0].status == Status.ERROR
    assert outcomes[0].note.startswith("The login keychain of alice is locked")
    assert not outcomes[0].steps


def test_a_password_with_a_newline_is_an_error_and_writes_nothing(monkeypatch):
    monkeypatch.setattr(SecretReference, "reveal", lambda self: "sun\nrain")
    outcomes = plan(FakeMac(), KEYCHAIN)
    assert outcomes[0].status == Status.ERROR
    assert outcomes[0].note == (
        "keychain:weather-api holds a newline, where `security -i` cuts it."
    )
    assert not outcomes[0].steps


@pytest.mark.parametrize(
    ("password", "printed_digest"),
    [
        (
            "deadbeef",
            "f22136124cd3e1d65a48487cecf310771b2fd1e83dc032e3d19724160ac0ff71",
        ),
        ("café", "7b49b9e063bd91a4f9252b413261f5557b9c570aa61516989499f64a62dbcdd6"),
        (
            "tab\there",
            "848a61fe59b8a98a825cddeb9ae567e6ce85e5285fa9de000fc7460f1be12297",
        ),
    ],
)
def test_the_digest_of_a_password_is_the_one_of_the_mac(password, printed_digest):
    """The digests that `DIGEST_SCRIPT` printed on macOS 27.3.1, where
    `security find-generic-password -g` printed the last two in hex."""
    assert digest(password) == printed_digest


def test_a_keychain_item_that_holds_the_hex_of_its_password_changes(monkeypatch):
    # inframac 0.3.0 read a password with an accent in hex, then stored the hex.
    monkeypatch.setattr(SecretReference, "reveal", lambda self: "café")
    mac = FakeMac(keychain={("org.example.weather", "alice"): "636166c3a9"})
    (outcome,) = plan(mac, KEYCHAIN)
    assert (outcome.status, outcome.current) == (Status.CHANGE, "differs")


LOGIN_ITEM = """
[[login-item]]
app = "/Applications/Weather.app"
roles = ["owner"]
"""


def test_a_login_item_is_added_once():
    mac = FakeMac(folders={"/Applications/Weather.app"})
    assert [outcome.status for outcome in apply(mac, LOGIN_ITEM)] == [Status.APPLIED]
    assert mac.login_items == ["/Applications/Weather.app"]
    assert [outcome.status for outcome in plan(mac, LOGIN_ITEM)] == [Status.OK]


def test_a_login_item_with_no_path_does_not_open_the_app():
    mac = FakeMac(
        folders={"/Applications/Weather.app"}, pathless_login_items=["Weather"]
    )
    assert [outcome.status for outcome in apply(mac, LOGIN_ITEM)] == [Status.APPLIED]
    assert mac.login_items == ["/Applications/Weather.app"]


def test_the_login_items_of_another_account_go_through_its_session():
    mac = FakeMac(folders={"/Applications/Weather.app"})
    two = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    outcomes = apply(mac, LOGIN_ITEM, target_machine=two)
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}
    listings = [call for call in mac.calls if READ_SCRIPT in call.argv]
    assert [call.argv[0] for call in listings if "bob" in call.argv] == [
        "/bin/launchctl",
        "/bin/launchctl",
    ]


@pytest.mark.parametrize(
    ("console", "status"), [("bob", Status.BLOCKED), ("alice", Status.ERROR)]
)
def test_a_login_item_without_a_session_is_blocked(console, status):
    read = ("/usr/bin/osascript", "-l", "JavaScript", "-e", READ_SCRIPT)
    refusal = "execution error: Error: Error: Parameter is missing. (-1701)"
    mac = FakeMac(
        console=console,
        folders={"/Applications/Weather.app"},
        outputs={read: (1, refusal)},
    )
    (outcome,) = plan(mac, LOGIN_ITEM)
    assert outcome.status is status


@pytest.mark.parametrize(
    "error",
    [
        "Not authorized to send Apple events to System Events. (-1743)",
        "execution error: Error: Error: AppleEvent timed out. (-1712)",
    ],
)
def test_a_login_item_waits_for_the_automation_permission(error):
    read = ("/usr/bin/osascript", "-l", "JavaScript", "-e", READ_SCRIPT)
    mac = FakeMac(folders={"/Applications/Weather.app"}, outputs={read: (1, error)})
    (outcome,) = plan(mac, LOGIN_ITEM)
    assert outcome.status is Status.BLOCKED
    assert "Automation" in outcome.note


ABSENT_LOGIN_ITEM = """
[[login-item]]
app = "/Applications/Weather.app"
absent = true
roles = ["owner"]
"""


@pytest.mark.parametrize(
    "mac",
    [
        pytest.param(FakeMac(login_items=["/Applications/Weather.app"]), id="by-path"),
        pytest.param(FakeMac(pathless_login_items=["Weather"]), id="app-gone"),
    ],
)
def test_an_absent_login_item_is_removed_without_its_app(mac):
    assert [o.status for o in apply(mac, ABSENT_LOGIN_ITEM)] == [Status.APPLIED]
    assert (mac.login_items, mac.pathless_login_items) == ([], [])
    assert [o.status for o in plan(mac, ABSENT_LOGIN_ITEM)] == [Status.OK]


def test_an_absent_login_item_leaves_the_others():
    mac = FakeMac(
        login_items=["/Applications/Stats.app"], pathless_login_items=["Radar"]
    )
    assert [o.status for o in plan(mac, ABSENT_LOGIN_ITEM)] == [Status.OK]


@pytest.mark.parametrize(
    ("mac", "note"),
    [
        (FakeMac(), "is not installed"),
        (
            FakeMac(folders={"/Applications/Weather.app"}, automation=False),
            "Privacy & Security > Automation",
        ),
        (
            FakeMac(folders={"/Applications/Weather.app"}, automation=False),
            (
                "open 'x-apple.systempreferences:com.apple.preference.security"
                "?Privacy_Automation' shows it."
            ),
        ),
    ],
)
def test_a_login_item_waits_for_its_app_and_the_permission(mac, note):
    outcomes = plan(mac, LOGIN_ITEM)
    assert outcomes[0].status is Status.BLOCKED
    assert note in outcomes[0].note


FAVORITE_SERVER = """
[[favorite-server]]
url = "smb://alice@orchard-nas.local"
roles = ["owner"]
"""


def test_a_favorite_server_is_added_once():
    mac = FakeMac(command_line_tools=True)
    (outcome,) = plan(mac, FAVORITE_SERVER)
    # sharedfilelistd writes its archive after the insert: the read-back waits.
    assert outcome.steps[1].argv[2] == favorite_servers.WAIT_SCRIPT
    assert outcome.steps[1].argv[-1] == "smb://alice@orchard-nas.local"
    assert [outcome.status for outcome in apply(mac, FAVORITE_SERVER)] == [
        Status.APPLIED
    ]
    assert mac.favorite_servers == ["smb://alice@orchard-nas.local"]
    assert [outcome.status for outcome in plan(mac, FAVORITE_SERVER)] == [Status.OK]


def test_favorite_servers_read_the_list_once():
    text = FAVORITE_SERVER + FAVORITE_SERVER.replace("orchard-nas", "pantry-nas")
    mac = FakeMac(
        command_line_tools=True, favorite_servers=["smb://alice@pantry-nas.local/"]
    )
    outcomes = plan(mac, text)
    assert [outcome.status for outcome in outcomes] == [Status.CHANGE, Status.OK]
    reads = [call for call in mac.calls if call.argv[0] == "/usr/bin/plutil"]
    assert len(reads) == 1


def test_a_listed_favorite_server_needs_no_session():
    mac = FakeMac(console="root", favorite_servers=["smb://alice@orchard-nas.local"])
    assert [outcome.status for outcome in plan(mac, FAVORITE_SERVER)] == [Status.OK]


@pytest.mark.parametrize(
    ("mac", "note"),
    [
        (FakeMac(command_line_tools=False), "xcode-select --install"),
        (FakeMac(command_line_tools=True, console="root"), "at the screen"),
    ],
)
def test_a_favorite_server_waits_for_the_tools_and_the_session(mac, note):
    outcomes = plan(mac, FAVORITE_SERVER)
    assert outcomes[0].status is Status.BLOCKED
    assert note in outcomes[0].note


SAFARI_BOOKMARK = """
[[safari-bookmark]]
title = "Orchard status"
url = "http://127.0.0.1:8080/status"
roles = ["owner"]
"""

BOOKMARKS = "/Users/alice/Library/Safari/Bookmarks.plist"


def bookmarks_file(
    favorites: tuple[str, ...] = (), menu: tuple[str, ...] = ()
) -> FakeFile:
    """A bookmarks file of Safari, with these URLs in its Favorites and its menu."""

    def leaf(url: str) -> dict[str, object]:
        return {
            "URIDictionary": {"title": url},
            "URLString": url,
            "WebBookmarkType": "WebBookmarkTypeLeaf",
            "WebBookmarkUUID": "6B9A4F3E-2C1D-4E8B-9A7F-1D2C3B4A5E6F",
        }

    root = {
        "Children": [
            {"Title": "History", "WebBookmarkType": "WebBookmarkTypeProxy"},
            {
                "Children": [leaf(url) for url in favorites],
                "Title": "BookmarksBar",
                "WebBookmarkType": "WebBookmarkTypeList",
            },
            {
                "Children": [leaf(url) for url in menu],
                "Title": "BookmarksMenu",
                "WebBookmarkType": "WebBookmarkTypeList",
            },
        ],
        "Title": "",
        "WebBookmarkFileVersion": 1,
        "WebBookmarkType": "WebBookmarkTypeList",
    }
    content = plistlib.dumps(root).decode("UTF-8")
    return FakeFile(content=content, owner="alice", group="staff")


def favorites_of(mac: FakeMac) -> list[tuple[str, str]]:
    """The titles and URLs of the Favorites in the bookmarks file of the fake Mac."""
    content = mac.files[BOOKMARKS].content
    assert content is not None
    root = plistlib.loads(content.encode("UTF-8"))
    (bar,) = [child for child in root["Children"] if child["Title"] == "BookmarksBar"]
    return [
        (leaf["URIDictionary"]["title"], leaf["URLString"]) for leaf in bar["Children"]
    ]


def test_a_safari_bookmark_is_added_once():
    mac = FakeMac(files={BOOKMARKS: bookmarks_file(("https://example.org/",))})
    assert [outcome.status for outcome in plan(mac, SAFARI_BOOKMARK)] == [Status.CHANGE]
    assert [outcome.status for outcome in apply(mac, SAFARI_BOOKMARK)] == [
        Status.APPLIED
    ]
    assert favorites_of(mac) == [
        ("https://example.org/", "https://example.org/"),
        ("Orchard status", "http://127.0.0.1:8080/status"),
    ]
    assert [outcome.status for outcome in plan(mac, SAFARI_BOOKMARK)] == [Status.OK]


def test_two_safari_bookmarks_are_both_added():
    text = SAFARI_BOOKMARK + SAFARI_BOOKMARK.replace("Orchard", "Pantry").replace(
        "8080", "8090"
    )
    mac = FakeMac(files={BOOKMARKS: bookmarks_file()})
    assert [outcome.status for outcome in apply(mac, text)] == [
        Status.APPLIED,
        Status.APPLIED,
    ]
    assert favorites_of(mac) == [
        ("Orchard status", "http://127.0.0.1:8080/status"),
        ("Pantry status", "http://127.0.0.1:8090/status"),
    ]


def test_a_bookmarked_url_counts_in_any_folder_while_safari_runs():
    # The owner moved the bookmark to the menu, and Safari adds a trailing slash.
    mac = FakeMac(
        files={BOOKMARKS: bookmarks_file(menu=("http://127.0.0.1:8080/status/",))},
        running_as={"alice": {"Safari"}},
    )
    assert [outcome.status for outcome in plan(mac, SAFARI_BOOKMARK)] == [Status.OK]


@pytest.mark.parametrize(
    ("mac", "note"),
    [
        (
            FakeMac(
                files={BOOKMARKS: bookmarks_file()}, running_as={"alice": {"Safari"}}
            ),
            "Quit Safari",
        ),
        (FakeMac(), "Open Safari once"),
    ],
)
def test_a_safari_bookmark_waits_for_safari(mac, note):
    outcomes = plan(mac, SAFARI_BOOKMARK)
    assert outcomes[0].status is Status.BLOCKED
    assert note in outcomes[0].note


@pytest.mark.parametrize(
    ("code", "output", "reason"),
    [
        (3, "pgrep: Cannot get process list\n", "pgrep: Cannot get process list"),
        (3, "", "exit code 3"),
        (None, "", "timed out"),
    ],
)
def test_a_safari_bookmark_is_an_error_when_pgrep_cannot_tell(code, output, reason):
    # In a sandbox that hides the process list, `pgrep` exits with 3 whether
    # Safari runs or not. A write then would be lost when Safari quits.
    mac = FakeMac(
        files={BOOKMARKS: bookmarks_file()},
        outputs={(PGREP, "-x", "-u", "alice", "Safari"): (code, output)},
    )
    outcomes = plan(mac, SAFARI_BOOKMARK)
    assert outcomes[0].status is Status.ERROR
    assert f"cannot tell whether Safari runs: {reason}" in outcomes[0].note


PROFILE = """
[[profile]]
identifier = "org.example.orchard"
uuid = "5D3A6F1C-2B47-4E8A-9C0D-7E1F2A3B4C5D"
path = "/Library/Application Support/Orchard.mobileconfig"
roles = ["desktop"]
"""


@pytest.mark.parametrize(
    ("installed", "status", "current"),
    [
        ({}, Status.BLOCKED, "absent"),
        (
            {"org.example.orchard": "0E8B2C4D-6F1A-4B3C-8D5E-9A7B1C2D3E4F"},
            Status.BLOCKED,
            "another version",
        ),
        (
            {"org.example.orchard": "5D3A6F1C-2B47-4E8A-9C0D-7E1F2A3B4C5D"},
            Status.OK,
            "installed",
        ),
    ],
)
def test_a_profile_waits_to_be_installed_at_the_screen(installed, status, current):
    mac = FakeMac(profiles=installed)
    (outcome,) = plan(mac, PROFILE)
    assert (outcome.status, outcome.current, outcome.steps) == (status, current, ())
    if status is Status.BLOCKED:
        assert "/Library/Application Support/Orchard.mobileconfig" in outcome.note


def test_profiles_are_read_once_as_root():
    text = PROFILE + PROFILE.replace("orchard", "pantry")
    mac = FakeMac(
        profiles={"org.example.pantry": "5D3A6F1C-2B47-4E8A-9C0D-7E1F2A3B4C5D"}
    )
    outcomes = plan(mac, text)
    assert [outcome.status for outcome in outcomes] == [Status.BLOCKED, Status.OK]
    reads = [call.root for call in mac.calls if call.argv[0] == "/usr/bin/profiles"]
    assert reads == [True]


@pytest.mark.parametrize(
    ("installed", "state", "status", "named"),
    [
        ({}, "1", Status.BLOCKED, True),
        ({}, "0", Status.BLOCKED, False),
        (
            {"org.example.orchard": "5D3A6F1C-2B47-4E8A-9C0D-7E1F2A3B4C5D"},
            "1",
            Status.OK,
            False,
        ),
    ],
)
def test_a_missing_profile_names_lockdown_mode(installed, state, status, named):
    mac = FakeMac(
        profiles=installed, sysctls={"security.mac.lockdown_mode_state": state}
    )
    (outcome,) = plan(mac, PROFILE)
    assert outcome.status is status
    assert ("Lockdown Mode" in (outcome.note or "")) is named


def test_a_listing_that_is_no_property_list_holds_no_profile():
    sentence = "There are no configuration profiles installed in the system domain\n"
    assert installed_profiles(sentence) == {}


PRIVACY = """
[[privacy]]
service = "ScreenCapture"
client = "/usr/local/bin/weather-cam"
roles = ["desktop"]
"""


@pytest.mark.parametrize(
    ("rows", "status", "current"),
    [
        ("", Status.BLOCKED, "absent"),
        (
            "kTCCServiceScreenCapture|/usr/local/bin/weather-cam|0\n",
            Status.BLOCKED,
            "not allowed",
        ),
        (
            "kTCCServiceAccessibility|/usr/local/bin/weather-cam|2\n",
            Status.BLOCKED,
            "absent",
        ),
        (
            "kTCCServiceScreenCapture|/usr/local/bin/weather-cam|2\n",
            Status.OK,
            "allowed",
        ),
    ],
)
def test_a_privacy_access_waits_to_be_granted_at_the_screen(rows, status, current):
    mac = FakeMac(outputs={QUERY: (0, rows)})
    (outcome,) = plan(mac, PRIVACY)
    assert (outcome.status, outcome.current, outcome.steps) == (status, current, ())
    if status is Status.BLOCKED:
        assert "Privacy & Security > Screen & System Audio Recording" in outcome.note


@pytest.mark.parametrize(
    ("service", "pane", "url"),
    [
        (
            "Accessibility",
            "Privacy & Security > System & App Protection Override,",
            (
                "open 'x-apple.systempreferences:com.apple.preference.security"
                "?Privacy_Accessibility' shows it."
            ),
        ),
        (
            "SystemPolicyAllFiles",
            "Privacy & Security > Full Disk Access,",
            (
                "open 'x-apple.systempreferences:com.apple.preference.security"
                "?Privacy_AllFiles' shows it."
            ),
        ),
        ("Camera", "Privacy & Security > the list of Camera,", None),
    ],
)
def test_a_blocked_privacy_access_names_its_list_and_the_url_of_it(service, pane, url):
    mac = FakeMac(outputs={QUERY: (0, "")})
    (outcome,) = plan(mac, PRIVACY.replace("ScreenCapture", service))
    assert pane in outcome.note
    if url:
        assert outcome.note.endswith(url)
    else:
        assert "open" not in outcome.note


DEVELOPER_TOOL = """
[[privacy]]
service = "DeveloperTool"
client = "com.apple.Terminal"
roles = ["desktop"]
"""


def test_terminal_enters_the_list_of_developer_tools_then_waits_for_its_switch():
    mac = FakeMac(grants={})
    (outcome,) = apply(mac, DEVELOPER_TOOL)
    assert (outcome.status, outcome.current) == (Status.BLOCKED, "not allowed")
    assert outcome.note.startswith(
        "The change ran. At the screen, turn on com.apple.Terminal under"
    )
    adds = [call.root for call in mac.calls if call.argv[0] == "/usr/sbin/spctl"]
    assert adds == [False]
    (outcome,) = plan(mac, DEVELOPER_TOOL)
    assert (outcome.status, outcome.steps) == (Status.BLOCKED, ())
    mac.grants = {("kTCCServiceDeveloperTool", "com.apple.Terminal"): "2"}
    assert [outcome.status for outcome in plan(mac, DEVELOPER_TOOL)] == [Status.OK]


def test_another_developer_tool_waits_to_be_added_at_the_screen():
    mac = FakeMac(grants={})
    text = DEVELOPER_TOOL.replace("com.apple.Terminal", "org.example.weather")
    (outcome,) = plan(mac, text)
    assert (outcome.status, outcome.steps) == (Status.BLOCKED, ())
    assert outcome.note.startswith("At the screen, add org.example.weather under")


def test_the_tcc_database_is_read_once_as_root():
    text = PRIVACY + PRIVACY.replace("weather-cam", "tide-cam")
    rows = "kTCCServiceScreenCapture|/usr/local/bin/tide-cam|2\n"
    mac = FakeMac(outputs={QUERY: (0, rows)})
    outcomes = plan(mac, text)
    assert [outcome.status for outcome in outcomes] == [Status.BLOCKED, Status.OK]
    reads = [call.root for call in mac.calls if call.argv == QUERY]
    assert reads == [True]


RETYPED = """
[[defaults]]
domain = "org.example.weather"
key = "Alerts"
value = {value}
merge = {merge}
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("held", "merge", "value", "wanted"),
    [
        (
            {"Rain": 1, "Snow": "yes"},
            "true",
            "{ Rain = true }",
            {"Rain": True, "Snow": "yes"},
        ),
        ({"Wind": 52}, "false", "{ Wind = 52.0 }", {"Wind": 52.0}),
        ([1, 0], "false", "[true, false]", [True, False]),
    ],
)
def test_an_equal_number_in_a_table_or_an_array_takes_the_type_of_the_record(
    held, merge, value, wanted
):
    """`defaults write` keeps a value of the domain that equals the new one, at
    each depth, so the change deletes the key, then writes the whole value."""
    text = RETYPED.format(value=value, merge=merge)
    mac = FakeMac(domains={"org.example.weather": {"Alerts": held}})
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert same_value(mac.domains["org.example.weather"]["Alerts"], wanted)


JSON = """
[[json]]
path = "{home}/.weather.json"
closed = ["Weather"]
roles = ["owner"]

[json.values]
unit = "celsius"
alerts = { rain = true }
"""


def test_json_keys_merge_and_keep_the_others():
    path = f"{HOME}/.weather.json"
    content = json.dumps({"city": "Lisbon", "alerts": {"wind": False}})
    mac = FakeMac(files={path: FakeFile(content=content, mode="600")})
    assert [outcome.status for outcome in apply(mac, JSON)] == [Status.APPLIED]
    assert json.loads(mac.files[path].content or "") == {
        "city": "Lisbon",
        "alerts": {"wind": False, "rain": True},
        "unit": "celsius",
    }
    assert mac.files[path].mode == "600"
    assert [outcome.status for outcome in plan(mac, JSON)] == [Status.OK]


def test_a_json_record_sets_the_mode_of_the_file():
    """A file that every account shares, created as `600`, becomes readable."""
    path = f"{HOME}/.weather.json"
    shared = JSON.replace('roles = ["owner"]', 'mode = "644"\nroles = ["owner"]')
    held = {"unit": "celsius", "alerts": {"rain": True}}
    mac = FakeMac(files={path: FakeFile(content=json.dumps(held), mode="600")})
    (outcome,) = apply(mac, shared)
    assert outcome.status is Status.APPLIED
    assert mac.files[path].mode == "644"
    assert json.loads(mac.files[path].content or "") == held
    assert [outcome.status for outcome in plan(mac, shared)] == [Status.OK]


def test_two_json_records_of_one_file_keep_the_mode_of_the_first():
    path = f"{HOME}/.weather.json"
    first = RAIN.replace('roles = ["owner"]', 'mode = "644"\nroles = ["owner"]')
    second = RAIN.replace("rain = true", "hail = true")
    mac = FakeMac()
    assert [outcome.status for outcome in apply(mac, first + second)] == [
        Status.APPLIED,
        Status.APPLIED,
    ]
    assert mac.files[path].mode == "644"


def test_two_accounts_write_a_shared_json_file_once():
    """The first account that the plan changes writes the file, and the next one
    finds it in sync: only its owner could write it again."""
    shared = """
[[json]]
path = "/Users/Shared/weather.json"
mode = "644"
roles = ["owner"]

[json.values]
unit = "celsius"
"""
    owners = machine(Account("alice", ("owner",)), Account("bob", ("owner",)))
    mac = FakeMac(users={"alice": True, "bob": False})
    outcomes = apply(mac, shared, owners)
    assert [(outcome.account, outcome.status) for outcome in outcomes] == [
        ("alice", Status.APPLIED),
        ("bob", Status.OK),
    ]
    assert mac.files["/Users/Shared/weather.json"].mode == "644"


def test_json_keys_wait_for_the_app_that_writes_the_file():
    outcomes = plan(FakeMac(running={"Weather"}), JSON)
    assert outcomes[0].status is Status.BLOCKED
    assert "Quit Weather" in outcomes[0].note


def test_json_keys_read_a_file_through_a_link_and_never_replace_the_link():
    """A file of a dotfiles checkout, linked into the home folder, keeps its link:
    the rename of a write would replace it with a copy."""
    path = f"{HOME}/.weather.json"
    target = f"{HOME}/dotfiles/.weather.json"
    held = {"unit": "celsius", "alerts": {"rain": True}}
    mac = FakeMac(
        files={target: FakeFile(content=json.dumps(held))}, links={path: target}
    )
    assert [outcome.status for outcome in plan(mac, JSON)] == [Status.OK]
    mac.files[target].content = json.dumps({"unit": "fahrenheit"})
    (outcome,) = apply(mac, JSON)
    assert outcome.status is Status.ERROR
    assert outcome.note == f"{path} is a symbolic link: no write goes through it."
    assert mac.links == {path: target}
    assert path not in mac.files


RAIN = """
[[json]]
path = "{home}/.weather.json"
roles = ["owner"]

[json.values.alerts]
rain = true
"""


def test_two_json_records_set_other_keys_of_one_object():
    """A machine file adds a key next to the keys of a record of the package."""
    path = f"{HOME}/.weather.json"
    hail = RAIN.replace("rain = true", "hail = true")
    mac = FakeMac(files={path: FakeFile(content="{}", mode="600")})
    assert [outcome.status for outcome in apply(mac, RAIN + hail)] == [
        Status.APPLIED,
        Status.APPLIED,
    ]
    assert json.loads(mac.files[path].content or "") == {
        "alerts": {"rain": True, "hail": True}
    }
    (outcome,) = plan(mac, RAIN)
    assert outcome.status is Status.OK
    assert "hail" not in outcome.current
    clash = RAIN.replace("rain = true", "rain = false")
    outcomes = plan(FakeMac(), RAIN + clash)
    assert [outcome.status for outcome in outcomes] == [Status.ERROR, Status.ERROR]
    assert "Conflicts with" in outcomes[0].note


NO_ACL = """
[[no-acl]]
path = "{home}/Weather"
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("acls", "current"), [(1, "1 ACL entry"), (2, "2 ACL entries")]
)
def test_a_folder_restored_with_acls_gets_cleared(acls, current):
    folder = f"{HOME}/Weather"
    mac = FakeMac(folders={folder}, acls={folder: acls})
    outcomes = plan(mac, NO_ACL)
    assert (outcomes[0].status, outcomes[0].current) == (Status.CHANGE, current)
    assert [outcome.status for outcome in apply(mac, NO_ACL)] == [Status.APPLIED]
    assert [outcome.status for outcome in plan(mac, NO_ACL)] == [Status.OK]


CHECKOUT = """
[[checkout]]
path = "{home}/code/recipes"
roles = ["owner"]

[[line]]
path = "{home}/code/recipes/.zshrc"
line = "source ~/.zinit"
roles = ["owner"]
"""


def test_a_run_that_changes_a_checkout_fails_its_record():
    checkout = f"{HOME}/code/recipes"
    mac = FakeMac(
        command_line_tools=True,
        files={f"{checkout}/.zshrc": FakeFile(content="")},
        git_status={checkout: [" M notes.md"]},
    )

    def status_after_append(argv, root, account, input):
        if argv[:2] == ("/bin/sh", "-c") and "printf" in argv[2]:
            mac.git_status[checkout].append(" M .zshrc")
        return original(argv, root, account, input)

    original = mac._answer
    mac._answer = status_after_append
    outcomes = apply(mac, CHECKOUT)
    by_kind = {outcome.record.kind: outcome for outcome in outcomes}
    assert by_kind["line"].status is Status.APPLIED
    assert by_kind["checkout"].status is Status.FAILED
    assert by_kind["checkout"].note == "The run changed .zshrc in {home}/code/recipes."


def test_a_checkout_needs_the_command_line_tools():
    outcomes = plan(FakeMac(), CHECKOUT)
    assert outcomes[-1].status is Status.SKIPPED


SCREEN_SHARING = """
[[screen-sharing-connection]]
address = "orchard-mac.local"
name = "Orchard Mac"
username = "alice"
roles = ["owner"]
"""

PANTRY_ID = "6F2B1D0E-0C4A-4C3B-9E1A-5B7D2E8F1A3C"


def screen_sharing_domain(
    address: str, name: str, username: str, groups: dict | None = None
) -> dict:
    """The domain of Screen Sharing 7.1 with one connection and its session."""
    store = {
        "connectionDetails": {
            PANTRY_ID: {
                "connectionParameters": {
                    "networkAddress": {
                        "_0": {
                            "address": address,
                            "displayConfiguration": {
                                "displayType": {"compatibilityMode": {}}
                            },
                            "displayName": name,
                            "port": 5900,
                            "username": username,
                        }
                    }
                },
                "createdFromMigration": False,
                "id": PANTRY_ID,
                "isManaged": False,
            }
        },
        "connectionGroups": groups or {},
        "connectionsMigrated": True,
        "sessionMetadatas": {
            PANTRY_ID: {"lastConnectedDate": datetime(2026, 6, 1, 8, 30)}
        },
    }
    return {
        "com.apple.ScreenSharing": {
            "connectionsStore": plistlib.dumps(store, fmt=plistlib.FMT_BINARY),
            "lastRunMigrationVersion": 1,
        }
    }


def stored_connections(mac: FakeMac) -> dict:
    """The decoded value of the connections of Screen Sharing on `mac`."""
    return plistlib.loads(mac.domains["com.apple.ScreenSharing"]["connectionsStore"])


def test_a_screen_sharing_connection_is_added_once_beside_the_others():
    mac = FakeMac(domains=screen_sharing_domain("pantry-mac.local", "Pantry", "bob"))
    (outcome,) = plan(mac, SCREEN_SHARING)
    assert (outcome.status, outcome.current) == (Status.CHANGE, "absent")
    assert [outcome.status for outcome in apply(mac, SCREEN_SHARING)] == [
        Status.APPLIED
    ]
    store = stored_connections(mac)
    addresses = {
        entry["connectionParameters"]["networkAddress"]["_0"]["address"]: entry
        for entry in store["connectionDetails"].values()
    }
    assert set(addresses) == {"pantry-mac.local", "orchard-mac.local"}
    added = addresses["orchard-mac.local"]
    assert store["connectionDetails"][added["id"]] is not None
    assert added["connectionParameters"]["networkAddress"]["_0"]["username"] == "alice"
    # The data of the past sessions and the other keys of the domain stay.
    assert store["sessionMetadatas"][PANTRY_ID]["lastConnectedDate"] == datetime(
        2026, 6, 1, 8, 30
    )
    assert mac.domains["com.apple.ScreenSharing"]["lastRunMigrationVersion"] == 1
    assert [outcome.status for outcome in plan(mac, SCREEN_SHARING)] == [Status.OK]


def test_a_listed_screen_sharing_connection_takes_the_name_of_its_record():
    mac = FakeMac(
        domains=screen_sharing_domain("ORCHARD-MAC.local", "kde-MBP-M1", "bob")
    )
    (outcome,) = plan(mac, SCREEN_SHARING)
    assert (outcome.status, outcome.current) == (Status.CHANGE, "kde-MBP-M1, bob")
    apply(mac, SCREEN_SHARING)
    connections = stored_connections(mac)["connectionDetails"]
    assert list(connections) == [PANTRY_ID]
    address = connections[PANTRY_ID]["connectionParameters"]["networkAddress"]["_0"]
    assert (address["displayName"], address["username"]) == ("Orchard Mac", "alice")


def test_two_screen_sharing_connections_go_in_together():
    text = SCREEN_SHARING + SCREEN_SHARING.replace("orchard-mac", "cellar-mac")
    mac = FakeMac(domains=screen_sharing_domain("pantry-mac.local", "Pantry", "bob"))
    assert [outcome.status for outcome in apply(mac, text)] == [
        Status.APPLIED,
        Status.APPLIED,
    ]
    assert len(stored_connections(mac)["connectionDetails"]) == 3


DISTANT_PAST = -63114076800.0
"""The `distantPast` date of Foundation, in seconds since 2001-01-01."""


def date_bytes(seconds: float) -> bytes:
    """A date of a binary property list: its marker, then its seconds."""
    return b"\x33" + struct.pack(">d", seconds)


def test_a_screen_sharing_connection_goes_in_beside_a_date_before_the_year_1():
    domain = screen_sharing_domain("pantry-mac.local", "Pantry", "bob")
    session = (datetime(2026, 6, 1, 8, 30) - datetime(2001, 1, 1)).total_seconds()
    store = domain["com.apple.ScreenSharing"]["connectionsStore"]
    assert store.count(date_bytes(session)) == 1
    domain["com.apple.ScreenSharing"]["connectionsStore"] = store.replace(
        date_bytes(session), date_bytes(DISTANT_PAST)
    )
    mac = FakeMac(domains=domain)
    (outcome,) = plan(mac, SCREEN_SHARING)
    assert (outcome.status, outcome.current) == (Status.CHANGE, "absent")
    assert [outcome.status for outcome in apply(mac, SCREEN_SHARING)] == [
        Status.APPLIED
    ]
    written = mac.domains["com.apple.ScreenSharing"]["connectionsStore"]
    assert written.count(date_bytes(DISTANT_PAST)) == 1
    assert [outcome.status for outcome in plan(mac, SCREEN_SHARING)] == [Status.OK]


SCREEN_SHARING_IN_ORCHARD = SCREEN_SHARING.replace("roles", 'group = "orchard"\nroles')


def group(name: str, identifier: str, *members: str) -> dict:
    """A group of the sidebar of Screen Sharing 7.1."""
    return {
        "groupName": name,
        "id": identifier,
        "isManaged": False,
        "members": list(members),
    }


def groups_named(mac: FakeMac, name: str) -> list[dict]:
    """The stored groups of Screen Sharing on `mac` that take `name`."""
    groups = stored_connections(mac)["connectionGroups"]
    assert all(key == value["id"] for key, value in groups.items())
    return [value for value in groups.values() if value["groupName"] == name]


@pytest.mark.parametrize(
    ("groups", "members"),
    [
        ({}, []),
        ({"A1": group("orchard", "A1", PANTRY_ID)}, [PANTRY_ID]),
    ],
)
def test_a_new_screen_sharing_connection_joins_its_group(groups, members):
    mac = FakeMac(
        domains=screen_sharing_domain("pantry-mac.local", "Pantry", "bob", groups)
    )
    (outcome,) = plan(mac, SCREEN_SHARING_IN_ORCHARD)
    assert outcome.desired == "Orchard Mac, alice, in orchard"
    apply(mac, SCREEN_SHARING_IN_ORCHARD)
    (added,) = set(stored_connections(mac)["connectionDetails"]) - {PANTRY_ID}
    (orchard,) = groups_named(mac, "orchard")
    assert orchard == group("orchard", orchard["id"], *members, added)
    assert [outcome.status for outcome in plan(mac, SCREEN_SHARING_IN_ORCHARD)] == [
        Status.OK
    ]


def test_a_listed_screen_sharing_connection_joins_its_group_and_stays_in_others():
    cellar = group("cellar", "C1", PANTRY_ID)
    mac = FakeMac(
        domains=screen_sharing_domain(
            "orchard-mac.local", "Orchard Mac", "alice", {"C1": cellar}
        )
    )
    assert [outcome.status for outcome in plan(mac, SCREEN_SHARING)] == [Status.OK]
    (outcome,) = plan(mac, SCREEN_SHARING_IN_ORCHARD)
    assert (outcome.status, outcome.current) == (Status.CHANGE, "Orchard Mac, alice")
    apply(mac, SCREEN_SHARING_IN_ORCHARD)
    assert groups_named(mac, "cellar") == [cellar]
    (orchard,) = groups_named(mac, "orchard")
    assert orchard["members"] == [PANTRY_ID]
    (outcome,) = plan(mac, SCREEN_SHARING_IN_ORCHARD)
    assert (outcome.status, outcome.current) == (
        Status.OK,
        "Orchard Mac, alice, in orchard",
    )


@pytest.mark.parametrize(
    ("mac", "note"),
    [
        (FakeMac(), "Open Screen Sharing once"),
        (
            FakeMac(
                domains=screen_sharing_domain("pantry-mac.local", "Pantry", "bob"),
                running={"Screen Sharing"},
            ),
            "Quit Screen Sharing",
        ),
    ],
)
def test_a_screen_sharing_connection_waits_for_the_app(mac, note):
    (outcome,) = plan(mac, SCREEN_SHARING)
    assert outcome.status is Status.BLOCKED
    assert note in outcome.note
