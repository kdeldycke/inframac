"""The records of the system: files, remote access and power settings."""

from __future__ import annotations

import stat
import subprocess
import sys
from importlib.resources import files

import pytest

from inframac.catalog import load_catalog
from inframac.engine.facts import MPM
from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.inventory import Account, Machine
from inframac.ops.defaults import KEEP_MODE_SCRIPT, parse_export
from inframac.ops.files import WRITE_SCRIPT
from inframac.ops.nvram import NVRAM, parse_value
from inframac.ops.packages import BREW, HOMEBREW_SCRIPT
from inframac.ops.privacy import QUERY as PRIVACY_QUERY
from inframac.ops.remote_access import pinned_host_key
from inframac.ops.spotlight import parse_status
from inframac.ops.system import CHARGING_READ_SCRIPT, parse_custom
from inframac.ops.time_machine import AFP_REMOVED
from inframac.secrets import SecretReference

from .fake_mac import FakeFile, FakeMac
from .test_engine import apply, plan, records

RULE = """
[[file]]
path = "/etc/sudoers.d/agent"
content = "{account} ALL=(ALL) NOPASSWD: ALL\\n"
mode = "440"
owner = "root"
group = "wheel"
validate = ["/usr/sbin/visudo", "-c", "-q", "-f", "{path}"]
root = true
roles = ["server"]
"""

SERVICES = """
[[remote-access]]
service = "remote-login"
enabled = {enabled}
roles = ["server"]

[[remote-access]]
service = "screen-sharing"
enabled = true
roles = ["server"]
"""

SERVICE = """
[[service]]
label = "org.example.weather"
enabled = {enabled}
roles = {roles}
"""

ADMIN = Account("alice", ("admin",))
"""The account of the connection to the fake machine, as an admin."""

SYSCTL = """
[[sysctl]]
name = "kern.orchard"
value = 12
roles = ["server"]
"""

DAEMON = "/Library/LaunchDaemons/inframac.sysctl.kern.orchard.plist"
"""The LaunchDaemon that sets `kern.orchard` at each startup."""

NVRAM_RECORD = """
[[nvram]]
name = "StartupMute"
value = "%01"
roles = ["server"]
"""

SPOTLIGHT = """
[[spotlight]]
indexing = {indexing}
roles = ["server"]
"""

POWER = """
[[power]]
supply = "ac"
setting = "sleep"
value = 0
roles = ["server"]

[[power]]
supply = "battery"
setting = "sleep"
value = 0
roles = ["server"]
"""


def server(*accounts: Account) -> Machine:
    return Machine(
        name="lab",
        roles=("server",),
        transport="ssh",
        host="lab",
        accounts=accounts or (Account("alice", ("admin",)),),
    )


@pytest.mark.parametrize(
    ("refuse_sudo", "status", "shown"),
    [
        (False, Status.CHANGE, "absent"),
        (True, Status.ERROR, "sudo: a password is required"),
    ],
)
def test_a_file_record_tells_a_missing_file_from_a_refused_read(
    refuse_sudo, status, shown
):
    (outcome,) = plan(FakeMac(refuse_sudo=refuse_sudo), RULE, server())
    assert outcome.status is status
    assert shown in (outcome.current if status is Status.CHANGE else outcome.note)


def test_a_file_record_writes_then_reads_back():
    mac = FakeMac()
    outcomes = apply(mac, RULE, server())
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.files["/etc/sudoers.d/agent"] == FakeFile(
        "alice ALL=(ALL) NOPASSWD: ALL\n", "440", "root", "wheel"
    )
    assert [outcome.status for outcome in plan(mac, RULE, server())] == [Status.OK]


def test_a_file_goes_through_a_checked_temporary_file():
    mac = FakeMac()
    apply(mac, RULE, server())
    write = next(call for call in mac.calls if call.argv[:2] == ("/bin/sh", "-c"))
    temporary = write.argv[4]
    assert temporary.startswith("/etc/sudoers.d/.agent.inframac-")
    assert write.argv[-1] == temporary
    assert write.root
    assert write.input == "alice ALL=(ALL) NOPASSWD: ALL\n"


def test_a_file_that_fails_its_check_stays_as_it_was():
    mac = FakeMac(refuse_validation=True)
    mac.files["/etc/sudoers.d/agent"] = FakeFile("bob ALL=(ALL) ALL\n", "440")
    outcomes = apply(mac, RULE, server())
    assert [outcome.status for outcome in outcomes] == [Status.FAILED]
    assert mac.files["/etc/sudoers.d/agent"].content == "bob ALL=(ALL) ALL\n"


SEED = """
[[file]]
path = "{home}/Library/Weather/cities.plist"
content = "<plist>Lisbon</plist>\\n"
once = true
closed = ["Weather"]
roles = ["server", "admin"]
"""


def test_a_file_written_once_stays_as_the_app_rewrote_it():
    path = "/Users/alice/Library/Weather/cities.plist"
    mac = FakeMac()
    assert [outcome.status for outcome in apply(mac, SEED, server())] == [
        Status.APPLIED
    ]
    assert mac.files[path].content == "<plist>Lisbon</plist>\n"
    mac.files[path] = FakeFile("<plist>Lisbon, Porto</plist>\n", "600")
    assert [outcome.status for outcome in plan(mac, SEED, server())] == [Status.OK]


def test_a_file_waits_for_the_app_that_writes_it():
    outcomes = plan(FakeMac(running={"Weather"}), SEED, server())
    assert [outcome.status for outcome in outcomes] == [Status.BLOCKED]
    assert "Quit Weather" in outcomes[0].note


def test_a_file_written_once_needs_a_content():
    text = (
        '[[file]]\npath = "/etc/weather"\nmode = "644"\n'
        'once = true\nroles = ["server"]\n'
    )
    with pytest.raises(RecordError, match="once = true needs a content"):
        records(text)


def test_a_mode_alone_changes_with_chmod():
    text = """
[[file]]
path = "{home}"
mode = "700"
root = true
roles = ["server", "guest"]
"""
    mac = FakeMac()
    mac.files["/Users/carol"] = FakeFile(None, "755", "carol", "staff", "Directory")
    outcomes = apply(mac, text, server(Account("carol", ("guest",))))
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.files["/Users/carol"] == FakeFile(
        None, "700", "carol", "staff", "Directory"
    )
    assert not any(call.argv[:2] == ("/bin/sh", "-c") for call in mac.calls)


def test_no_write_goes_through_a_symbolic_link():
    mac = FakeMac()
    mac.files["/etc/sudoers.d/agent"] = FakeFile(None, "755", kind="Symbolic Link")
    outcomes = plan(mac, RULE, server())
    assert [outcome.status for outcome in outcomes] == [Status.ERROR]
    assert "symbolic link" in outcomes[0].note


@pytest.mark.parametrize(
    "path", ["relative/file", "/etc/../etc/hosts", "/", "{home}/../x"]
)
def test_a_file_record_refuses_unsafe_paths(path):
    text = f'[[file]]\npath = "{path}"\nmode = "644"\nroles = ["server"]\n'
    with pytest.raises(RecordError, match="refuses the path"):
        records(text)


def test_services_turn_on_with_launchctl():
    mac = FakeMac(disabled={"com.openssh.sshd": False}, loaded={"com.openssh.sshd"})
    text = SERVICES.format(enabled="true")
    outcomes = apply(mac, text, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("remote-access:remote-login", Status.OK),
        ("remote-access:screen-sharing", Status.APPLIED),
    ]
    assert "com.apple.screensharing" in mac.loaded
    assert mac.disabled["com.apple.screensharing"] is False


SCREEN_SHARING_GRANTS = (
    "kTCCServiceScreenCapture|com.apple.screensharing.agent|2\n"
    "kTCCServicePostEvent|com.apple.screensharing.agent|2\n"
)
"""What the TCC query prints on a Mac whose Screen Sharing switch was turned on."""


@pytest.mark.parametrize("loaded", [set(), {"com.apple.screensharing"}])
@pytest.mark.parametrize(
    ("code", "rows", "status"),
    [
        (0, SCREEN_SHARING_GRANTS, None),
        (0, SCREEN_SHARING_GRANTS.replace("|2\n", "|0\n", 1), Status.BLOCKED),
        (0, SCREEN_SHARING_GRANTS.splitlines(keepends=True)[0], Status.BLOCKED),
        (0, "", Status.BLOCKED),
        # A database that `sqlite3` cannot read tells nothing.
        (1, "", None),
    ],
)
def test_screen_sharing_waits_for_the_permissions_of_its_agent(
    loaded, code, rows, status
):
    mac = FakeMac(
        disabled={"com.apple.screensharing": False},
        loaded=loaded,
        outputs={PRIVACY_QUERY: (code, rows)},
    )
    text = '[[remote-access]]\nservice = "screen-sharing"\nenabled = true\nroles = ["server"]\n'
    (outcome,) = plan(mac, text, server())
    if status is None:
        status = Status.OK if loaded else Status.CHANGE
    assert outcome.status is status
    if status is Status.BLOCKED:
        assert outcome.note.startswith("Turn Screen Sharing off, then on")


IDLE_LISTENER = (
    "system/{label} = {{\n"
    "\tactive count = 0\n"
    "\ttype = LaunchDaemon\n"
    "\tstate = not running\n"
    "\tsockets = {{\n"
    '\t\t"Listeners" = {{\n'
    "\t\t\ttype = stream\n"
    "\t\t}}\n"
    "\t}}\n"
    "}}\n"
)
"""What `launchctl print` shows of a loaded service that launchd starts at each
connection, between two connections."""


@pytest.mark.parametrize(
    ("enabled", "statuses"),
    [
        ("true", [Status.OK, Status.OK]),
        ("false", [Status.CHANGE, Status.OK]),
    ],
)
def test_remote_access_reads_an_idle_listener_as_on(enabled, statuses):
    labels = ("com.openssh.sshd", "com.apple.screensharing")
    mac = FakeMac(
        disabled=dict.fromkeys(labels, False),
        outputs={
            ("/bin/launchctl", "print", f"system/{label}"): (
                0,
                IDLE_LISTENER.format(label=label),
            )
            for label in labels
        },
    )
    outcomes = plan(mac, SERVICES.format(enabled=enabled), server())
    assert [outcome.status for outcome in outcomes] == statuses
    assert [outcome.current for outcome in outcomes] == ["on", "on"]


def test_remote_login_stays_on_over_a_connection_it_carries():
    mac = FakeMac(
        disabled={"com.openssh.sshd": False}, loaded={"com.openssh.sshd"}, remote=True
    )
    outcomes = plan(mac, SERVICES.format(enabled="false"), server())
    assert outcomes[0].status is Status.BLOCKED
    assert "at the machine" in outcomes[0].note


ACCESS = """
[[remote-access-account]]
service = "{service}"
account = "{account}"
allowed = {allowed}
roles = {roles}
"""

SCREEN_SHARING_LIST = "com.apple.access_screensharing"


def access(account="bob", allowed="true", service="screen-sharing", roles='["server"]'):
    """A `remote-access-account` record."""
    return ACCESS.format(service=service, account=account, allowed=allowed, roles=roles)


MARKED_HOST_KEYS = (
    "# Host lab found: line 1 REVOKED\n"
    "lab ED25519 SHA256:pearRevoked\n"
    "# Host lab found: line 2 CA\n"
    "lab ED25519 SHA256:pearAuthority\n"
    "# Host lab found: line 3 \n"
    "lab ED25519 SHA256:plumED25519 root@orchard the fruit server\n"
)
"""What `ssh-keygen -F lab -l` prints, with OpenSSH 10.6, for a revoked key, the
key of an authority and a key with a comment."""


def test_the_pinned_host_key_may_carry_a_comment(tmp_path):
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text("", encoding="UTF-8")

    def run(argv, input, env, secrets):
        return subprocess.CompletedProcess(argv, 0, MARKED_HOST_KEYS, "")

    settings = f"hostname lab\nuserknownhostsfile {known_hosts}\n"
    assert pinned_host_key(settings, run) == ("ED25519", "SHA256:plumED25519")


def test_an_account_enters_the_access_list_of_screen_sharing():
    mac = FakeMac(users={"alice": True, "bob": False})
    outcomes = apply(mac, access(), server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("remote-access-account:screen-sharing:bob", Status.APPLIED)
    ]
    assert mac.access_lists[SCREEN_SHARING_LIST] == {"bob"}
    (edit,) = [call for call in mac.calls if call.argv[0] == "/usr/sbin/dseditgroup"]
    assert edit.root
    assert edit.argv[3:] == ("-a", "bob", "-t", "user", SCREEN_SHARING_LIST)


def test_an_account_leaves_the_access_list_of_screen_sharing():
    mac = FakeMac(users={"alice": True, "bob": False})
    mac.access_lists[SCREEN_SHARING_LIST].add("bob")
    outcomes = apply(mac, access(allowed="false"), server())
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.access_lists[SCREEN_SHARING_LIST] == set()


@pytest.mark.parametrize(
    ("account", "allowed", "lists", "status", "note"),
    [
        ("alice", "true", None, Status.OK, ""),
        ("alice", "false", None, Status.BLOCKED, "through a group of the access"),
        ("bob", "false", None, Status.OK, ""),
        ("bob", "true", {}, Status.OK, "lets in every account"),
        ("bob", "false", {}, Status.BLOCKED, "choose Only these users"),
        ("carol", "true", None, Status.BLOCKED, "has no account carol"),
    ],
)
def test_the_access_of_an_account_reads_the_list_and_its_nested_groups(
    account, allowed, lists, status, note
):
    mac = FakeMac(users={"alice": True, "bob": False})
    if lists is not None:
        mac.access_lists = lists
    (outcome,) = plan(mac, access(account=account, allowed=allowed), server())
    assert outcome.status is status
    assert note in outcome.note
    assert not any(call.argv[0] == "/usr/sbin/dseditgroup" for call in mac.calls)


def test_remote_login_keeps_the_account_of_the_connection_over_ssh():
    mac = FakeMac(users={"alice": False}, remote=True)
    mac.access_lists["com.apple.access_ssh"].add("alice")
    text = access(account="alice", allowed="false", service="remote-login")
    (outcome,) = plan(mac, text, server())
    assert outcome.status is Status.BLOCKED
    assert "account of the connection" in outcome.note


def test_the_access_of_two_accounts_reads_in_one_round_trip():
    mac = FakeMac(users={"alice": True, "bob": False})
    text = access() + access(account="alice")
    outcomes = plan(mac, text, server())
    assert [outcome.status for outcome in outcomes] == [Status.CHANGE, Status.OK]
    reads = [call for call in mac.calls if call.argv[:2] == ("/usr/bin/dscl", "-plist")]
    assert len(reads) == 1


def test_a_remote_access_account_record_names_no_account_role():
    mac = FakeMac(users={"alice": True, "bob": False})
    text = access(roles='["server", "guest"]')
    (outcome,) = plan(mac, text, server(Account("bob", ("guest",))))
    assert outcome.status is Status.ERROR
    assert "machine roles only" in outcome.note


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (access(service="file-sharing"), "is not one of remote-login"),
        (access(account="bob apple"), "is not the short name"),
        (access(account="../bob"), "is not the short name"),
        (access(account=""), "is not the short name"),
    ],
)
def test_a_remote_access_account_record_refuses_bad_values(text, message):
    with pytest.raises(RecordError, match=message):
        records(text)


def test_a_service_of_an_account_turns_off_in_its_session():
    mac = FakeMac(loaded={"gui/501/org.example.weather"})
    text = SERVICE.format(enabled="false", roles='["server", "admin"]')
    outcomes = apply(mac, text, server(ADMIN))
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("service:org.example.weather", Status.APPLIED)
    ]
    assert mac.disabled["user/501/org.example.weather"] is True
    assert "gui/501/org.example.weather" not in mac.loaded


def test_a_background_service_of_an_account_stops_in_its_user_domain():
    mac = FakeMac(loaded={"user/501/org.example.weather"})
    text = SERVICE.format(enabled="false", roles='["server", "admin"]')
    assert [outcome.status for outcome in apply(mac, text, server(ADMIN))] == [
        Status.APPLIED
    ]
    assert "user/501/org.example.weather" not in mac.loaded
    bootouts = [call.argv[-1] for call in mac.calls if "bootout" in call.argv]
    assert bootouts == ["user/501/org.example.weather"]


@pytest.mark.parametrize(
    ("disabled", "status", "bootouts"),
    [
        # Already off: a loaded service that does not run needs no change.
        (True, Status.OK, []),
        # Turned off: a client can start a loaded service on demand, so the run
        # boots it out of both domains.
        (
            False,
            Status.APPLIED,
            ["gui/501/org.example.weather", "user/501/org.example.weather"],
        ),
    ],
)
def test_a_registered_service_that_is_not_running(disabled, status, bootouts):
    report = (
        "user/501/org.example.weather = {\n"
        "\tstate = not running\n"
        "\tresource = {\n"
        "\t\tstate = active\n"
        "\t}\n"
        "}\n"
    )
    mac = FakeMac(
        disabled={"user/501/org.example.weather": disabled},
        outputs={
            ("/bin/launchctl", "print", "gui/501/org.example.weather"): (0, report),
            ("/bin/launchctl", "print", "user/501/org.example.weather"): (0, report),
        },
    )
    text = SERVICE.format(enabled="false", roles='["server", "admin"]')
    (outcome,) = apply(mac, text, server(ADMIN))
    assert outcome.status is status
    assert [call.argv[-1] for call in mac.calls if "bootout" in call.argv] == bootouts


def test_a_service_of_an_account_without_a_session_turns_off_its_override():
    mac = FakeMac()
    text = SERVICE.format(enabled="false", roles='["server", "admin"]')
    outcomes = apply(mac, text, server(ADMIN))
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.disabled["user/501/org.example.weather"] is True
    assert [call.argv for call in mac.calls if "bootout" in call.argv] == []


MACOS_SERVICE = SERVICE.replace("org.example.weather", "com.apple.orchard").format(
    enabled="false", roles='["server", "admin"]'
)
"""A service of macOS, which SIP protects, to turn off."""


def test_sip_blocks_a_service_of_macos_that_still_loads():
    mac = FakeMac(
        sip=True,
        removable_services={"com.apple.smbd"},
        disabled={"user/501/com.apple.orchard": True},
        loaded={"gui/501/com.apple.orchard"},
    )
    (outcome,) = plan(mac, MACOS_SERVICE, server(ADMIN))
    assert (outcome.status, outcome.current) == (Status.BLOCKED, "disabled, loaded")
    assert "csrutil disable" in outcome.note


@pytest.mark.parametrize(
    ("roles", "account", "target"),
    [
        ('["server"]', False, "com.apple.orchard"),
        ('["server", "admin"]', True, "gui/501/com.apple.orchard"),
    ],
)
def test_sip_lets_a_removable_service_of_macos_stop(roles, account, target):
    """launchd stops the services of its `RemovableServices` while SIP is on."""
    text = SERVICE.replace("org.example.weather", "com.apple.orchard").format(
        enabled="false", roles=roles
    )
    mac = FakeMac(sip=True, removable_services={"com.apple.orchard"}, loaded={target})
    machine = server(ADMIN) if account else server()
    assert [outcome.status for outcome in apply(mac, text, machine)] == [Status.APPLIED]
    assert target not in mac.loaded


def test_a_service_of_macos_stops_with_sip_off():
    target = "gui/501/com.apple.orchard"
    mac = FakeMac(sip=False, loaded={target})
    outcomes = apply(mac, MACOS_SERVICE, server(ADMIN))
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert target not in mac.loaded


def test_a_service_of_the_system_turns_on_as_root():
    mac = FakeMac(disabled={"org.example.weather": True})
    text = SERVICE.format(enabled="true", roles='["server"]')
    assert [outcome.status for outcome in apply(mac, text, server())] == [
        Status.APPLIED
    ]
    assert mac.disabled["org.example.weather"] is False
    assert [call.root for call in mac.calls if "enable" in call.argv] == [True]


def test_a_disabled_service_is_in_sync():
    mac = FakeMac(disabled={"user/501/org.example.weather": True})
    text = SERVICE.format(enabled="false", roles='["server", "admin"]')
    assert plan(mac, text, server(ADMIN))[0].status is Status.OK


def test_a_sysctl_record_sets_the_value_now_and_at_startup():
    mac = FakeMac(sysctls={"kern.orchard": "4"})
    assert [outcome.status for outcome in apply(mac, SYSCTL, server())] == [
        Status.APPLIED
    ]
    assert mac.sysctls["kern.orchard"] == "12"
    assert "<string>kern.orchard=12</string>" in (mac.files[DAEMON].content or "")
    assert (mac.files[DAEMON].owner, mac.files[DAEMON].mode) == ("root", "644")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/:\n\tIndexing enabled. \n", True),
        ("/:\n\tIndexing and searching disabled.\n", False),
        ("/:\n\tIndexing disabled.\n", False),
        ("Spotlight server is disabled.\n", False),
        ("/:\n\tError: unexpected indexing state.\n", None),
    ],
)
def test_parse_status_reads_each_answer_of_mdutil(text, expected):
    assert parse_status(text) is expected


def test_a_spotlight_record_stops_the_indexing_of_every_volume():
    mac = FakeMac()
    outcomes = apply(mac, SPOTLIGHT.format(indexing="false"), server())
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.spotlight is False
    assert [call.root for call in mac.calls if "-d" in call.argv] == [True]


def test_a_stopped_spotlight_server_counts_as_no_index():
    mac = FakeMac(spotlight=None)
    (outcome,) = plan(mac, SPOTLIGHT.format(indexing="false"), server())
    assert outcome.status is Status.OK


def test_turning_spotlight_back_on_rebuilds_the_index():
    mac = FakeMac(spotlight=False)
    (outcome,) = plan(mac, SPOTLIGHT.format(indexing="true"), server())
    assert outcome.status is Status.CHANGE
    assert [step.argv for step in outcome.steps] == [
        ("/usr/bin/mdutil", "-a", "-i", "on"),
        ("/usr/bin/mdutil", "-a", "-E"),
    ]


@pytest.mark.parametrize(
    ("indexing", "status"), [("true", Status.OK), ("false", Status.CHANGE)]
)
def test_a_rebuilding_index_counts_as_on(indexing, status):
    """A rebuild runs `-E` no second time: that would erase the index again."""
    mac = FakeMac(spotlight=True, spotlight_rebuilding=True)
    (outcome,) = plan(mac, SPOTLIGHT.format(indexing=indexing), server())
    assert outcome.status is status
    assert ("/usr/bin/mdutil", "-a", "-E") not in [step.argv for step in outcome.steps]


def test_a_sysctl_set_by_hand_still_needs_its_daemon():
    mac = FakeMac(sysctls={"kern.orchard": "12"})
    (outcome,) = plan(mac, SYSCTL, server())
    assert outcome.status is Status.CHANGE
    assert [step.argv[:2] for step in outcome.steps] == [("/bin/sh", "-c")]


def test_an_nvram_record_sets_a_variable_that_is_not_set():
    mac = FakeMac()
    assert [outcome.status for outcome in apply(mac, NVRAM_RECORD, server())] == [
        Status.APPLIED
    ]
    assert mac.nvram == {"StartupMute": "%01"}
    assert [call.root for call in mac.calls if call.argv[:1] == (NVRAM,)] == [
        False,
        True,
        False,
    ]


@pytest.mark.parametrize(
    ("value", "status"), [("%01", Status.OK), ("%00", Status.CHANGE)]
)
def test_an_nvram_record_compares_the_value_that_nvram_prints(value, status):
    mac = FakeMac(nvram={"StartupMute": value})
    (outcome,) = plan(mac, NVRAM_RECORD, server())
    assert outcome.status is status
    assert [step.argv for step in outcome.steps] == (
        [] if status is Status.OK else [(NVRAM, "StartupMute=%01")]
    )


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("StartupMute\t%01\n", "%01"),
        ("StartupMute\t\n", ""),
        ("boot-volume\t%01\n", None),
        ("", None),
    ],
)
def test_parse_value_reads_the_value_after_the_name(output, expected):
    assert parse_value("StartupMute", output) == expected


@pytest.mark.parametrize("name", ["-c", "boot-args=-v", ""])
def test_an_nvram_record_refuses_a_name_that_nvram_reads_as_a_command(name):
    with pytest.raises(RecordError, match="not a variable of NVRAM"):
        records(NVRAM_RECORD.replace('"StartupMute"', f'"{name}"'))


def test_power_settings_skip_a_missing_battery():
    mac = FakeMac()
    outcomes = apply(mac, POWER, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("power:ac:sleep", Status.APPLIED),
        ("power:battery:sleep", Status.SKIPPED),
    ]
    assert mac.power["AC Power"]["sleep"] == "0"


def test_power_settings_skip_a_setting_the_machine_lacks():
    """A virtual machine lists no wake for network access, and keeps none."""
    womp = POWER.replace('"sleep"', '"womp"').replace("value = 0", "value = 1")
    mac = FakeMac(power={"AC Power": {"sleep": "1"}})
    outcomes = apply(mac, womp, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("power:ac:womp", Status.SKIPPED),
        ("power:battery:womp", Status.SKIPPED),
    ]
    assert "No womp setting" in outcomes[0].note
    assert mac.power == {"AC Power": {"sleep": "1"}}


LAPTOP = {"AC Power": {"sleep": "0"}, "Battery Power": {"sleep": "5"}}
"""The `pmset -g custom` sections of a Mac with a battery."""

CHARGING = """
[[charging]]
setting = "limit"
value = 80
roles = ["base"]

[[charging]]
setting = "optimized"
value = true
roles = ["base"]
"""


def charging_reads(mac: FakeMac) -> int:
    """The number of times the client of PowerUIAgent read the settings."""
    return sum(CHARGING_READ_SCRIPT in call.argv for call in mac.calls)


def test_charging_records_set_the_limit_and_optimized_charging():
    mac = FakeMac(power=LAPTOP, charge_limit=100, optimized_charging=False)
    outcomes = apply(mac, CHARGING, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("charging:limit", Status.APPLIED),
        ("charging:optimized", Status.APPLIED),
    ]
    assert (mac.charge_limit, mac.optimized_charging) == (80, True)
    assert [outcome.status for outcome in plan(mac, CHARGING, server())] == [
        Status.OK,
        Status.OK,
    ]


def test_charging_records_run_the_client_as_the_connection():
    """PowerUIAgent takes the settings from any account, with no root."""
    mac = FakeMac(power=LAPTOP, charge_limit=95, optimized_charging=True)
    limit, optimized = plan(mac, CHARGING, server())
    assert (limit.current, limit.desired) == ("95%", "80%")
    (step,) = limit.steps
    assert step.argv[-2:] == ("limit", "80")
    assert (step.root, step.account) == (False, None)
    assert optimized.status is Status.OK
    assert charging_reads(mac) == 1


def test_a_charge_limit_that_is_off_reads_as_100():
    """PowerUIAgent keeps the last limit of a limit that is off: it does not count."""
    mac = FakeMac(power=LAPTOP, charge_limit=100, optimized_charging=True)
    (outcome,) = plan(mac, CHARGING.replace("value = 80", "value = 100"), server())[:1]
    assert (outcome.status, outcome.current) == (Status.OK, "100%")


def test_charging_records_skip_a_mac_without_a_battery():
    mac = FakeMac(charge_limit=80, optimized_charging=True)
    outcomes = plan(mac, CHARGING, server())
    assert {(outcome.status, outcome.note) for outcome in outcomes} == {
        (Status.SKIPPED, "No battery on this machine.")
    }
    assert charging_reads(mac) == 0


@pytest.mark.parametrize(
    ("fields", "statuses", "note"),
    [
        (
            {"charge_limit": None, "optimized_charging": True},
            [Status.SKIPPED, Status.OK],
            "No charge limit on this machine.",
        ),
        (
            {"charging_client": False},
            [Status.SKIPPED, Status.SKIPPED],
            "This macOS has no client for the charge limit.",
        ),
        (
            {"charge_limit": None, "optimized_charging": None},
            [Status.ERROR, Status.ERROR],
            "PowerUIAgent did not answer",
        ),
    ],
)
def test_charging_records_tell_a_missing_feature_from_a_silent_agent(
    fields, statuses, note
):
    """An agent out of reach answers no support at all, which a battery belies."""
    mac = FakeMac(power=LAPTOP, **fields)
    outcomes = plan(mac, CHARGING, server())
    assert [outcome.status for outcome in outcomes] == statuses
    assert outcomes[0].note.startswith(note)


@pytest.mark.parametrize(
    ("code", "output", "note"),
    [
        (139, "", "The client of PowerUIAgent exited with 139"),
        (0, "{}", "Cannot read the answer of PowerUIAgent"),
        (0, '{"limit": {"supported": true}, "optimized": {}}', "Cannot read"),
    ],
)
def test_charging_records_report_a_client_that_fails(code, output, note):
    """The getters of the client crash `osascript` when PowerUIAgent is out of reach."""
    read = ("/usr/bin/osascript", "-l", "JavaScript", "-e", CHARGING_READ_SCRIPT)
    mac = FakeMac(power=LAPTOP, outputs={read: (code, output)})
    outcomes = plan(mac, CHARGING, server())
    assert [outcome.status for outcome in outcomes] == [Status.ERROR, Status.ERROR]
    assert outcomes[0].note.startswith(note)
    assert charging_reads(mac) == 1


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('setting = "colour"\nvalue = 80', "is not one of limit, optimized"),
        ('setting = "limit"\nvalue = 79', "not a percentage from 80 to 100"),
        ('setting = "limit"\nvalue = 101', "not a percentage from 80 to 100"),
        ('setting = "limit"\nvalue = 80.0', "not a percentage from 80 to 100"),
        ('setting = "limit"\nvalue = true', "not a percentage from 80 to 100"),
        ('setting = "optimized"\nvalue = 1', "takes true or false"),
    ],
)
def test_a_charging_record_refuses_bad_tables(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[charging]]\n{table}\nroles = ["base"]\n')


HIGH_POWER_LAPTOP = {
    "AC Power": {"powermode": "1"},
    "Battery Power": {"powermode": "2"},
}
"""The energy modes of a laptop with High Power Mode: Low Power on the charger,
High Power on battery."""

LOW_POWER_LAPTOP = {
    "AC Power": {"lowpowermode": "1"},
    "Battery Power": {"lowpowermode": "1"},
}
"""The energy modes of a laptop without High Power Mode, both in Low Power."""

DESKTOP = Machine("lab", ("desktop",), "ssh", host="lab")


@pytest.mark.parametrize("target", [server(), DESKTOP])
@pytest.mark.parametrize(
    ("power", "steps"),
    [
        (
            HIGH_POWER_LAPTOP,
            [
                ("/usr/bin/pmset", "-c", "powermode", "2"),
                ("/usr/bin/pmset", "-b", "powermode", "0"),
            ],
        ),
        (LOW_POWER_LAPTOP, [("/usr/bin/pmset", "-a", "lowpowermode", "0")]),
    ],
)
def test_the_bundled_energy_modes_of_a_laptop(target, power, steps):
    """High Power on the charger and Automatic on battery, on every Mac.

    A Mac without High Power Mode lists `lowpowermode`, which every Mac keeps
    at 0.
    """
    mac = FakeMac(power=power, charge_limit=80, optimized_charging=True)
    text = (files("inframac") / "data" / "records" / "battery.toml").read_text(
        encoding="UTF-8"
    )
    outcomes = plan(mac, text, target)
    assert [step.argv for outcome in outcomes for step in outcome.steps] == steps
    assert {
        outcome.status for outcome in outcomes if outcome.record.kind == "charging"
    } == {Status.OK}


def test_powermode_records_skip_a_mac_without_high_power_mode():
    """`pmset` lists the energy mode of such a Mac as `lowpowermode`."""
    mac = FakeMac(power={"AC Power": {"lowpowermode": "0"}})
    text = """
[[power]]
supply = "ac"
setting = "powermode"
value = 2
roles = ["server"]
"""
    (outcome,) = plan(mac, text, server())
    assert outcome.status is Status.SKIPPED
    assert "No powermode setting" in outcome.note


def test_parse_custom_keeps_names_with_spaces():
    output = "AC Power:\n Sleep On Power Button 1\n sleep                0\n"
    assert parse_custom(output) == {
        "AC Power": {"Sleep On Power Button": "1", "sleep": "0"}
    }


def test_parse_export_reads_past_control_characters():
    """macOS prints some strings with control characters, which XML forbids."""
    output = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>'
        "<key>City</key><string>\x1at\x10</string>"
        "<key>Clock</key><true/></dict></plist>\n"
    )
    assert parse_export(output) == {
        "City": "\N{REPLACEMENT CHARACTER}t\N{REPLACEMENT CHARACTER}",
        "Clock": True,
    }


def _write(tmp_path, *check: str, content: str = "Lisbon\n", folder=None):
    """Run the write script of the file records in a real shell."""
    target = (folder or tmp_path) / "cities.txt"
    temporary = (folder or tmp_path) / ".cities.txt.inframac-test"
    return (
        target,
        temporary,
        subprocess.run(
            [
                "/bin/sh",
                "-c",
                WRITE_SCRIPT,
                "inframac",
                str(temporary),
                str(target),
                "600",
                "",
                *check,
            ],
            input=content,
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=False,
        ),
    )


def test_the_write_script_replaces_the_file(tmp_path):
    target, temporary, result = _write(tmp_path)
    assert result.returncode == 0, result.stderr
    assert target.read_text(encoding="UTF-8") == "Lisbon\n"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert not temporary.exists()


def test_the_write_script_creates_a_missing_folder(tmp_path):
    """A new account has no `~/.local/bin` yet."""
    target, temporary, result = _write(tmp_path, folder=tmp_path / "atlas" / "maps")
    assert result.returncode == 0, result.stderr
    assert target.read_text(encoding="UTF-8") == "Lisbon\n"
    assert not temporary.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Runs the stat of macOS.")
def test_the_keep_mode_script_gives_a_rewritten_file_its_mode_back(tmp_path):
    """`defaults` rewrites the file of a path as 600 when it writes as root."""
    rewrite = 'umask 077; /bin/cp "$1" "$1.new"; /bin/mv -f "$1.new" "$1"'
    modes = []
    for wrapper in ((), ("/bin/sh", "-c", KEEP_MODE_SCRIPT, "inframac")):
        history = tmp_path / f"History-{len(wrapper)}.plist"
        history.write_text("<plist/>\n", encoding="UTF-8")
        history.chmod(0o664)
        prefix = (*wrapper, str(history)) if wrapper else ()
        result = subprocess.run(
            [*prefix, "/bin/sh", "-c", rewrite, "inframac", str(history)],
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=False,
        )
        assert result.returncode == 0, result.stderr
        modes.append(stat.S_IMODE(history.stat().st_mode))
    # Without the script, the rewrite leaves 600: the control.
    assert modes == [0o600, 0o664]


def test_the_write_script_keeps_the_file_on_a_failed_check(tmp_path):
    (tmp_path / "cities.txt").write_text("Oslo\n", encoding="UTF-8")
    target, temporary, result = _write(tmp_path, "/usr/bin/false")
    assert result.returncode != 0
    assert target.read_text(encoding="UTF-8") == "Oslo\n"
    assert not temporary.exists()


TOOLS = """
[[command-line-tools]]
roles = ["server"]

[[homebrew]]
version = "7.0.16"
sha256 = "577808c0d0102681ff2aa196d4b27ce64d6a07e32b44cfbad2a2a490c85a4e37"
roles = ["server"]

[[formula]]
name = "meta-package-manager"
roles = ["server"]
"""


def test_each_tool_unblocks_the_next_in_one_run():
    """The dry run counts the tools that the records before install."""
    mac = FakeMac(executables=set())
    outcomes = plan(mac, TOOLS, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("command-line-tools", Status.CHANGE),
        ("homebrew", Status.CHANGE),
        ("formula:meta-package-manager", Status.CHANGE),
    ]


def test_tools_install_then_read_back():
    mac = FakeMac(executables=set())
    outcomes = apply(mac, TOOLS, server())
    assert {outcome.status for outcome in outcomes} == {Status.APPLIED}
    assert mac.homebrew_owner == "alice"
    assert "meta-package-manager" in mac.formulae
    assert {outcome.status for outcome in plan(mac, TOOLS, server())} == {Status.OK}


def test_homebrew_installs_the_pinned_release_as_root():
    mac = FakeMac(executables=set(), command_line_tools=True)
    apply(mac, TOOLS, server())
    install = next(call for call in mac.calls if call.argv[2:3] == (HOMEBREW_SCRIPT,))
    assert install.root
    assert install.argv[4:] == (
        "https://github.com/Homebrew/brew/releases/download/7.0.16/Homebrew.pkg",
        "577808c0d0102681ff2aa196d4b27ce64d6a07e32b44cfbad2a2a490c85a4e37",
        "alice",
    )


def test_a_formula_waits_for_homebrew():
    text = '[[formula]]\nname = "jq"\nroles = ["server"]\n'
    outcomes = plan(FakeMac(executables=set()), text, server())
    assert outcomes[0].status is Status.BLOCKED
    assert outcomes[0].note.startswith("homebrew:")


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("python", Status.OK),
        ("orchard/tap/cider", Status.OK),
        ("pear", Status.CHANGE),
    ],
)
def test_a_formula_named_by_an_alias_or_a_full_name_is_installed(name, status):
    """`brew list --formula -1` lists neither `python` nor `orchard/tap/cider`."""
    mac = FakeMac(
        executables={BREW},
        formulae={"cider", "python@3.15"},
        formula_aliases={"python": "python@3.15"},
    )
    text = f'[[formula]]\nname = "{name}"\nroles = ["server"]\n'
    (outcome,) = plan(mac, text, server())
    assert outcome.status is status
    assert bool(outcome.steps) is (status is Status.CHANGE)


TAP = """
[[homebrew-tap]]
name = "orchard/tap"
formulae = ["cider", "perry"]
roles = ["server"]
"""

CUSTOM_TAP = """
[[homebrew-tap]]
name = "orchard/cider-app"
url = "https://github.com/orchard/cider-app"
casks = ["cider"]
roles = ["server"]
"""


def homebrew_mac(**fields) -> FakeMac:
    """A Mac with Homebrew and mpm."""
    return FakeMac(executables={MPM, BREW}, **fields)


def test_a_tap_record_taps_then_trusts_its_packages():
    mac = homebrew_mac()
    (planned,) = plan(mac, TAP, server())
    assert [step.argv[-2:] for step in planned.steps] == [
        ("tap", "orchard/tap"),
        ("--formula", "orchard/tap/cider"),
        ("--formula", "orchard/tap/perry"),
    ]
    assert not any(step.root for step in planned.steps)
    (outcome,) = apply(mac, TAP, server())
    assert outcome.status is Status.APPLIED
    assert mac.taps == {"orchard/tap": None}
    assert mac.trusted["formulae"] == {"orchard/tap/cider", "orchard/tap/perry"}


def test_a_tap_with_a_url_of_its_own_reads_its_trust_under_that_url():
    mac = homebrew_mac()
    (outcome,) = apply(mac, CUSTOM_TAP, server())
    assert outcome.status is Status.APPLIED
    assert mac.trusted["casks"] == {"https://github.com/orchard/cider-app/cider"}
    (again,) = plan(mac, CUSTOM_TAP, server())
    assert again.status is Status.OK


def test_a_tap_record_trusts_only_what_is_missing():
    mac = homebrew_mac(
        taps={"orchard/tap": None},
        trusted={"formulae": {"orchard/tap/cider"}, "casks": set()},
    )
    (outcome,) = plan(mac, TAP, server())
    assert outcome.status is Status.CHANGE
    assert outcome.current == "untrusted: perry"
    assert [step.argv[1:] for step in outcome.steps] == [
        ("trust", "--formula", "orchard/tap/perry")
    ]


def test_a_tap_waits_for_homebrew():
    (outcome,) = plan(FakeMac(executables=set()), TAP, server())
    assert outcome.status is Status.BLOCKED
    assert outcome.note.startswith("homebrew:")


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ('name = "orchard"\nformulae = ["cider"]', "not a tap"),
        ('name = "orchard/tap"', "a formula or a cask"),
        ('name = "orchard/tap"\nformulae = ["Cider!"]', "not the name"),
        (
            'name = "orchard/tap"\nurl = "git@example.com:orchard/tap"\ncasks = ["cider"]',
            "https",
        ),
    ],
)
def test_a_tap_record_refuses_a_bad_field(fields, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[homebrew-tap]]\n{fields}\nroles = ["server"]\n')


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("version", "latest", "not a release number"),
        ("sha256", "577808", "64 lowercase hexadecimal digits"),
    ],
)
def test_the_homebrew_record_refuses_a_loose_pin(field, value, message):
    text = TOOLS.partition("[[formula]]")[0].replace(
        f'{field} = "', f'{field} = "{value}" # was "', 1
    )
    with pytest.raises(RecordError, match=message):
        records(text)


NAMES = """
[[machine-name]]
setting = "LocalHostName"
root = true
roles = ["base"]

[[machine-name]]
setting = "NetBIOSName"
root = true
roles = ["base"]
"""


def test_a_machine_takes_the_name_of_its_inventory_file():
    mac = FakeMac(names={"LocalHostName": "Alices-MacBook-Pro"})
    outcomes = plan(mac, NAMES)
    assert [(o.status, o.current, o.desired) for o in outcomes] == [
        (Status.CHANGE, "Alices-MacBook-Pro", "lab"),
        (Status.CHANGE, "not set", "lab"),
    ]
    assert [o.status for o in apply(mac, NAMES)] == [Status.APPLIED, Status.APPLIED]
    assert mac.names["LocalHostName"] == "lab"
    smb_server = "/Library/Preferences/SystemConfiguration/com.apple.smb.server"
    assert mac.domains[smb_server]["NetBIOSName"] == "lab"
    assert [o.status for o in plan(mac, NAMES)] == [Status.OK, Status.OK]


@pytest.mark.parametrize(
    ("setting", "value", "note"),
    [
        ("LocalHostName", "orchard mac", "letters, digits and inner hyphens"),
        ("NetBIOSName", "{machine}-and-the-orchard", "15 characters at most"),
    ],
)
def test_a_name_that_the_system_refuses_is_an_error(setting, value, note):
    text = f"""
[[machine-name]]
setting = "{setting}"
value = "{value}"
root = true
roles = ["base"]
"""
    (outcome,) = plan(FakeMac(), text)
    assert outcome.status is Status.ERROR
    assert note in outcome.note


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('setting = "Name"\nroot = true', "is not one of"),
        ('setting = "HostName"', "add root = true"),
    ],
)
def test_a_machine_name_record_refuses_bad_tables(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[machine-name]]\n{table}\nroles = ["base"]\n')


RIGHTS = """
[[authorization]]
right = "system.login.screensaver"
rule = "use-login-window-ui"
root = true
roles = ["base"]

[[authorization]]
right = "system.preferences"
root = true
roles = ["base"]

[authorization.values]
shared = false
group = "admin"
"""


def test_a_right_takes_its_rule_and_its_values_keep_the_others():
    mac = FakeMac(
        rights={
            "system.login.screensaver": {
                "class": "rule",
                "rule": ["authenticate-session-owner"],
            },
            "system.preferences": {
                "class": "user",
                "group": "admin",
                "shared": True,
                "comment": "The Settings panes.",
            },
        }
    )
    outcomes = plan(mac, RIGHTS)
    assert [(o.status, o.current, o.desired) for o in outcomes] == [
        (Status.CHANGE, "authenticate-session-owner", "use-login-window-ui"),
        (Status.CHANGE, "group=admin, shared=true", "group=admin, shared=false"),
    ]
    assert outcomes[1].steps[0].argv == (
        "/usr/bin/security",
        "authorizationdb",
        "write",
        "system.preferences",
    )
    assert [o.status for o in apply(mac, RIGHTS)] == [Status.APPLIED] * 2
    assert mac.rights["system.preferences"]["comment"] == "The Settings panes."
    assert [o.status for o in plan(mac, RIGHTS)] == [Status.OK] * 2


def test_a_right_the_database_lacks_is_an_error():
    outcomes = plan(FakeMac(), RIGHTS)
    assert [o.status for o in outcomes] == [Status.ERROR] * 2


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('right = "x"\nroot = true', "either a rule or values"),
        ('right = "x"\nrule = "y"\nvalues = { a = 1 }\nroot = true', "either a rule"),
        ('right = "x"\nrule = "y"', "add root = true"),
    ],
)
def test_an_authorization_record_refuses_bad_tables(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[authorization]]\n{table}\nroles = ["base"]\n')


BACKUPS = """
[[time-machine]]
enabled = true
root = true
roles = ["base"]

[[time-machine-destination]]
url = "smb://alice@nas.lan/orchard-backups"
root = true
roles = ["server"]

[[time-machine-exclusion]]
path = "/Users/Shared/Orchard/Cache"
root = true
roles = ["base"]
"""


def test_backups_run_on_their_own_and_skip_a_folder():
    mac = FakeMac()
    outcomes = plan(mac, BACKUPS, server())
    assert [(o.status, o.current) for o in outcomes] == [
        (Status.CHANGE, "off"),
        (Status.BLOCKED, "absent"),
        (Status.CHANGE, "included"),
    ]
    assert "System Settings" in outcomes[1].note
    applied = apply(mac, BACKUPS, server())
    assert [o.status for o in applied] == [
        Status.APPLIED,
        Status.BLOCKED,
        Status.APPLIED,
    ]
    mac.backup_urls.append("smb://alice@nas.lan/orchard-backups")
    assert [o.status for o in plan(mac, BACKUPS, server())] == [Status.OK] * 3


SHARE_PASSWORD = "pear tart"

BACKUPS_WITH_PASSWORD = BACKUPS.replace(
    'orchard-backups"\n', 'orchard-backups"\npassword = "keychain:orchard-backups"\n'
)


def test_a_destination_with_a_password_goes_in_with_the_password_on_stdin(
    monkeypatch,
):
    monkeypatch.setattr(SecretReference, "reveal", lambda self: SHARE_PASSWORD)
    mac = FakeMac()
    outcome = plan(mac, BACKUPS_WITH_PASSWORD, server())[1]
    assert (outcome.status, outcome.current) == (Status.CHANGE, "absent")
    (step,) = outcome.steps
    assert step.argv == (
        "/usr/bin/tmutil",
        "setdestination",
        "-a",
        "-p",
        "smb://alice@nas.lan/orchard-backups",
    )
    assert (step.root, step.input, step.secrets) == (
        True,
        f"{SHARE_PASSWORD}\n",
        (SHARE_PASSWORD,),
    )
    assert apply(mac, BACKUPS_WITH_PASSWORD, server())[1].status is Status.APPLIED
    assert mac.backup_urls == ["smb://alice@nas.lan/orchard-backups"]
    assert plan(mac, BACKUPS_WITH_PASSWORD, server())[1].status is Status.OK


def test_a_destination_whose_password_the_keychain_lacks_is_an_error(monkeypatch):
    def missing(self):
        msg = "The keychain holds no item orchard-backups."
        raise LookupError(msg)

    monkeypatch.setattr(SecretReference, "reveal", missing)
    outcome = plan(FakeMac(), BACKUPS_WITH_PASSWORD, server())[1]
    assert (outcome.status, outcome.note) == (
        Status.ERROR,
        "The keychain holds no item orchard-backups.",
    )


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ("[[time-machine]]\nenabled = true", "add root = true"),
        (
            '[[time-machine-destination]]\nurl = "http://nas"\nroot = true',
            "smb:// or afp://",
        ),
        (
            (
                '[[time-machine-destination]]\nurl = "smb://nas/a"\npassword = "a"'
                "\nroot = true"
            ),
            "keychain:SERVICE",
        ),
        ('[[time-machine-exclusion]]\npath = "Cache"\nroot = true', "absolute path"),
    ],
)
def test_time_machine_records_refuse_bad_tables(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'{table}\nroles = ["base"]\n')


AFP_BACKUPS = """
[[time-machine-destination]]
url = "afp://alice@nas.lan/orchard-backups"
root = true
roles = ["server"]
"""


@pytest.mark.parametrize(
    ("version", "status", "note"),
    [
        ("26.7.2", Status.BLOCKED, "System Settings"),
        ("27.0.1", Status.ERROR, "no AFP client"),
        ("27.2.1", Status.ERROR, "no AFP client"),
    ],
)
def test_an_afp_destination_needs_a_macos_with_an_afp_client(version, status, note):
    (outcome,) = plan(FakeMac(version=version), AFP_BACKUPS, server())
    assert outcome.status is status
    assert note in outcome.note


@pytest.mark.parametrize(
    "label", ["com.apple.afpfs_afpLoad", "com.apple.afpfs_checkafp"]
)
def test_the_afp_cutoff_is_where_the_catalog_removes_the_afp_daemons(label):
    found = load_catalog().find("daemon", label)
    assert found is not None
    assert found[1].removed == AFP_REMOVED
