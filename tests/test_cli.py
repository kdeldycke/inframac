"""The `inframac` command line."""

from __future__ import annotations

import getpass
import subprocess
import sys
from types import SimpleNamespace

import pytest
from click import formatting

from inframac.cli.main import inframac
from inframac.engine.lint import KeyScan
from inframac.engine.plan import Outcome, Status
from inframac.engine.records import load_records
from inframac.engine.run import RECORD_KINDS, RunOptions, bundled_roles, run_machine
from inframac.inventory import Account, Machine
from inframac.secrets import TypedSecret
from inframac.transport.local import LocalTarget

from .fake_mac import FakeMac


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    folder = tmp_path / "inventory"
    folder.mkdir()
    (folder / "desk.toml").write_text(
        'transport = "local"\nroles = ["server"]\n', encoding="UTF-8"
    )
    monkeypatch.setenv("INFRAMAC_INVENTORY", str(folder))
    return folder


@pytest.mark.once
def test_help_lists_the_commands(invoke):
    result = invoke(inframac, "--help")
    assert result.exit_code == 0
    for name in ("apply", "check", "facts", "reboot", "unlock"):
        assert name in result.stdout


@pytest.mark.parametrize("command", ["apply", "check"])
def test_a_machine_command_needs_an_inventory(invoke, monkeypatch, command):
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)
    result = invoke(inframac, command)
    assert result.exit_code == 2
    assert "No inventory" in result.stderr


@pytest.mark.once
@pytest.mark.parametrize(("args", "exit_code"), [(("--help",), 0), (("check",), 2)])
def test_the_cli_starts_without_the_modules_that_windows_lacks(
    monkeypatch, args, exit_code
):
    """The binary of the release matrix for Windows lacks these modules.

    Its `--help` loads every command module, so a module that imports one at its
    top stops the binary before any command runs. The child process makes each
    one unimportable, as on Windows, then runs the CLI.
    """
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)
    posix_only = ("fcntl", "grp", "pty", "pwd", "resource", "syslog", "termios", "tty")
    code = (
        "import sys\n"
        f"for name in {posix_only!r}:\n"
        "    sys.modules[name] = None\n"
        "from inframac.__main__ import main\n"
        "main()\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, *args],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=False,
    )
    assert result.returncode == exit_code, result.stderr


def test_an_unknown_host_is_a_usage_error(invoke, inventory):
    result = invoke(inframac, "check", "meadow")
    assert result.exit_code == 2
    assert "Unknown machines: meadow" in result.stderr


@pytest.mark.parametrize("command", [("apply", "--dry-run"), ("check",)])
def test_skip_leaves_out_every_record(invoke, inventory, command):
    result = invoke(inframac, *command, "--skip", "*")
    assert result.exit_code == 0
    assert "No record applies." in result.stderr


def test_check_with_no_record_selected(invoke, inventory):
    result = invoke(inframac, "check", "--only", "nothing:*")
    assert result.exit_code == 0
    assert "No record applies." in result.stderr


def test_the_report_wraps_a_long_note_to_the_terminal(invoke, inventory, monkeypatch):
    """The note wraps within the terminal, which is wider than help screens.

    The test runner of Click forces help screens to 80 columns while a command
    runs, which a terminal never does: the run lifts it, and the runner puts it
    back at the end.
    """
    note = " ".join(["raspberry"] * 40)

    def run_machines(*args):
        formatting.FORCED_WIDTH = None
        return [Outcome(None, "desk", None, Status.BLOCKED, note=note)]

    monkeypatch.setattr("inframac.cli.machines.run_machines", run_machines)
    monkeypatch.setenv("COLUMNS", "200")
    result = invoke(inframac, "check", "desk")
    assert result.exit_code == 0
    widths = [len(line) for line in result.stdout.splitlines()]
    assert 80 < max(widths) <= 200
    assert len(widths) > 5


@pytest.mark.parametrize(
    ("console", "virtual", "accounts"),
    [("alice", {"bob"}, '"alice, bob"'), ("root", set(), "none")],
    ids=["two sessions", "login window"],
)
def test_facts_name_the_accounts_with_a_session(
    invoke, inventory, monkeypatch, console, virtual, accounts
):
    mac = FakeMac(console=console, virtual_sessions=virtual)
    monkeypatch.setattr("inframac.cli.machines.make_target", lambda *args: mac)
    result = invoke(inframac, "--table-format", "csv", "facts", "desk")
    assert result.exit_code == 0, result.stderr
    assert f"gui-accounts,{accounts}" in result.stdout.splitlines()


def test_lint_records_refuses_keys_without_a_key_scan(invoke, tmp_path):
    keys_file = str(tmp_path / "keys.toml")
    result = invoke(inframac, "lint-records", "--no-scan", "--keys", keys_file)
    assert result.exit_code == 2
    assert "add --save, --load or --update" in result.stderr


@pytest.mark.parametrize("options", [("--save",), ("--update", "--keys")])
def test_lint_records_names_a_file_that_it_cannot_write(
    invoke, monkeypatch, tmp_path, options
):
    scan = KeyScan("27.3.1", "26C91", {})
    monkeypatch.setattr("inframac.cli.records.scan_this_mac", lambda records: scan)
    # No folder holds the file.
    path = str(tmp_path / "orchard" / "keys")
    result = invoke(inframac, "lint-records", *options, path)
    assert result.exit_code == 1
    assert "No such file or directory" in result.stderr


@pytest.fixture
def weather_mac(monkeypatch):
    """A Mac with one domain, which `learn` reaches in place of the machine."""
    mac = FakeMac(domains={"org.example.weather": {"Unit": "celsius"}})
    monkeypatch.setattr("inframac.cli.records.make_target", lambda *args: mac)
    monkeypatch.setattr("inframac.ops.survey.NOISE_SECONDS", 0)
    return mac


def test_learn_without_a_terminal_reads_nothing(invoke, inventory, weather_mac):
    result = invoke(inframac, "learn", "desk", "--domain", "org.example.weather")
    assert result.exit_code == 2
    assert "run it in a terminal" in result.stderr
    assert weather_mac.round_trips == 0


def test_learn_exports_again_after_the_key_press(
    invoke, inventory, weather_mac, monkeypatch
):
    """The change made at the key press shows, even with stdout in a file."""

    def getchar():
        weather_mac.domains["org.example.weather"]["Unit"] = "kelvin"
        return "x"

    monkeypatch.setattr("inframac.cli.records.getchar", getchar)
    monkeypatch.setattr(
        "inframac.cli.records.sys",
        SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True)),
    )
    result = invoke(inframac, "learn", "desk", "--domain", "org.example.weather")
    assert result.exit_code == 0
    assert 'key = "Unit"\nvalue = "kelvin"' in result.stdout
    assert "1 keys changed." in result.stderr


def test_learn_watches_this_mac_without_an_inventory(invoke, weather_mac, monkeypatch):
    """The output names no machine, and shows the home folder as its placeholder."""
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)

    def getchar():
        weather_mac.domains["org.example.weather"]["Radar"] = "/Users/alice/Radar"
        return "x"

    monkeypatch.setattr("inframac.cli.records.getchar", getchar)
    monkeypatch.setattr(
        "inframac.cli.records.sys",
        SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True)),
    )
    result = invoke(inframac, "learn", "--domain", "org.example.weather")
    assert result.exit_code == 0, result.stderr
    assert 'key = "Radar"\nvalue = "{home}/Radar"' in result.stdout
    assert "alice" not in result.stdout
    assert "Make the change on this Mac, then press a key." in result.stderr


def test_capture_reads_this_mac_without_an_inventory(invoke, monkeypatch):
    """Capture compares this Mac with the records of every role, for the account that
    runs. The table names no account, and shows the home folder as its placeholder.
    """
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)
    monkeypatch.setattr("getpass.getuser", lambda: "alice")
    text = (
        '[[defaults]]\ndomain = "org.example.weather"\nkey = "Unit"\n'
        'value = "celsius"\nroles = ["guest"]\n'
    )
    records = load_records([("weather.toml", text)], RECORD_KINDS)
    monkeypatch.setattr("inframac.cli.records.bundled_records", lambda: records)
    mac = FakeMac(
        domains={
            "org.example.weather": {
                "Unit": "kelvin",
                "Radar": "/Users/alice/Radar",
                "Map": "/Users/alice2/Map",
            }
        }
    )
    machines = []

    def make_target(machine, timeout):
        machines.append(machine)
        return mac

    monkeypatch.setattr("inframac.cli.records.make_target", make_target)
    result = invoke(
        inframac, "--table-format", "csv", "capture", "--domain", "org.example.*"
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.splitlines() == [
        "Domain,Key,Machine,Records",
        "org.example.weather,Unit,kelvin,celsius",
        "org.example.weather,Map,/Users/alice2/Map,(no record)",
        "org.example.weather,Radar,{home}/Radar,(no record)",
    ]
    assert machines == [
        Machine(
            name="this Mac",
            roles=(),
            transport="local",
            accounts=(Account("alice", ("guest",)),),
        )
    ]


def test_capture_and_learn_name_no_account_or_mac(invoke, monkeypatch):
    """A value can hold the account or a name of this Mac: the output shows the
    placeholders of the records in their place."""
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)
    monkeypatch.setattr("getpass.getuser", lambda: "alice")
    text = (
        '[[defaults]]\ndomain = "org.example.weather"\nkey = "Unit"\n'
        'value = "celsius"\nroles = ["owner"]\n'
    )
    records = load_records([("weather.toml", text)], RECORD_KINDS)
    monkeypatch.setattr("inframac.cli.records.bundled_records", lambda: records)
    mac = FakeMac(
        names={"ComputerName": "Orchard Mac", "LocalHostName": "orchard-mac"},
        domains={
            "org.example.weather": {
                "Unit": "celsius",
                "Address": "Orchard-Mac.local",
                "Label": "Orchard Mac",
                "Owner": "alice",
                "Radio": "malice",
            }
        },
    )
    monkeypatch.setattr("inframac.cli.records.make_target", lambda *args: mac)
    result = invoke(
        inframac, "--table-format", "csv", "capture", "--domain", "org.example.*"
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.splitlines()[1:] == [
        "org.example.weather,Address,{machine}.local,(no record)",
        "org.example.weather,Label,{machine},(no record)",
        "org.example.weather,Owner,{account},(no record)",
        "org.example.weather,Radio,malice,(no record)",
    ]

    def getchar():
        mac.domains["org.example.weather"]["Owner"] = "alice's ORCHARD-MAC"
        return "x"

    monkeypatch.setattr("inframac.cli.records.getchar", getchar)
    monkeypatch.setattr(
        "inframac.cli.records.sys",
        SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True)),
    )
    result = invoke(inframac, "learn", "--domain", "org.example.weather")
    assert result.exit_code == 0, result.stderr
    assert 'value = "{account}\'s {machine}"' in result.stdout
    assert 'roles = ["owner"]' in result.stdout


def test_capture_without_host_reads_no_machine_of_an_inventory(invoke, inventory):
    result = invoke(inframac, "capture")
    assert result.exit_code == 2
    assert "Give HOST, a machine of the inventory." in result.stderr


@pytest.fixture
def this_mac(monkeypatch):
    """No inventory, and a Mac named orchard-mac that has the account alice.

    Return the list of the machines that a run gets.
    """
    monkeypatch.delenv("INFRAMAC_INVENTORY", raising=False)
    monkeypatch.setattr("socket.gethostname", lambda: "orchard-mac.local")

    def getpwnam(name):
        if name != "alice":
            raise KeyError(name)

    monkeypatch.setattr("pwd.getpwnam", getpwnam)
    machines = []

    def run_machines(selected, options):
        machines.extend(selected)
        return []

    monkeypatch.setattr("inframac.cli.machines.run_machines", run_machines)
    return machines


def test_machine_role_runs_on_this_mac_without_an_inventory(invoke, this_mac):
    result = invoke(
        inframac,
        "check",
        "--machine-role",
        "server",
        "--account",
        "alice=admin",
        "--account",
        "bob=guest",
    )
    assert result.exit_code == 0, result.stderr
    assert this_mac == [
        Machine(
            name="orchard-mac",
            roles=("server",),
            transport="local",
            accounts=(
                Account("alice", ("admin",), TypedSecret("alice")),
                Account("bob", ("guest",), TypedSecret("bob")),
            ),
            skip=("machine-name:*",),
        )
    ]
    assert "Password" not in result.stderr


def test_apply_asks_for_the_password_of_a_missing_account(invoke, this_mac):
    result = invoke(
        inframac,
        "apply",
        "--machine-role",
        "desktop",
        "--account",
        "alice=owner",
        "--account",
        "bob=guest",
        input="plum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 0, result.stderr
    (machine,) = this_mac
    alice, bob = machine.accounts
    assert alice.password == TypedSecret("alice")
    assert bob.password.reveal() == "plum-jam-7"
    assert "Password of the new account bob" in result.stderr
    assert "plum-jam-7" not in result.output


def test_a_dry_run_asks_for_no_password(invoke, this_mac):
    result = invoke(
        inframac,
        "apply",
        "--dry-run",
        "--machine-role",
        "server",
        "--account",
        "bob=guest",
    )
    assert result.exit_code == 0, result.stderr
    assert this_mac[0].accounts[0].password == TypedSecret("bob")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--account", "alice=admin"), "--account needs --machine-role."),
        (("--machine-role", "server", "desk"), "give no HOST"),
        (("--machine-role", "admin"), "--machine-role admin: not one of base,"),
        (("--machine-role", "server", "--account", "alice"), "write NAME=ROLE"),
        (("--machine-role", "server", "--account", "a b=admin"), "write NAME=ROLE"),
        (
            ("--machine-role", "server", "--account", "alice=guest,admin"),
            "guest,admin is not one of owner, admin, guest.",
        ),
        (
            ("--machine-role", "server", "--account", "alice=server"),
            "server is not one of owner, admin, guest.",
        ),
        (
            (
                "--machine-role",
                "server",
                "--account",
                "alice=admin",
                "--account",
                "alice=guest",
            ),
            "--account alice appears twice.",
        ),
    ],
)
def test_machine_role_refuses_bad_options(invoke, this_mac, args, message):
    result = invoke(inframac, "check", *args)
    assert result.exit_code == 2
    assert message in result.stderr
    assert this_mac == []


ORCHARD = "\n".join(
    f'[[defaults]]\ndomain = "org.example.orchard"\nkey = "{key}"\n'
    f"value = {value}\nroles = {roles}\n"
    for key, value, roles in (
        ("PickHour", 6, '["server"]'),
        ("PickHour", 9, '["desktop"]'),
        ("Basket", '"wicker"', '["admin", "guest"]'),
    )
)
"""Records of an orchard: two of them set the pick hour for different roles."""


@pytest.fixture
def orchard_mac(this_mac, monkeypatch):
    """This Mac, with the records of {data}`ORCHARD` in place of those of the
    package, and alice as the account that runs inframac.

    Return the list of the machines that a run gets.
    """
    records = load_records([("orchard.toml", ORCHARD)], RECORD_KINDS)
    monkeypatch.setattr("inframac.cli.machines.bundled_records", lambda: records)
    monkeypatch.setattr("getpass.getuser", lambda: "alice")
    return this_mac


@pytest.mark.parametrize("command", [("apply",), ("apply", "--dry-run"), ("check",)])
def test_only_runs_on_this_mac_with_the_roles_of_its_records(
    invoke, orchard_mac, command
):
    """Without an inventory, the Mac takes the machine roles of the records of
    `--only`, and the account that runs inframac their account roles."""
    result = invoke(inframac, *command, "--only", "defaults:*:Basket")
    assert result.exit_code == 0, result.stderr
    assert orchard_mac == [
        Machine(
            name="orchard-mac",
            roles=(),
            transport="local",
            accounts=(Account("alice", ("admin", "guest")),),
            skip=("machine-name:*",),
        )
    ]


def test_only_stops_on_records_that_set_the_same_thing_for_two_roles(
    invoke, orchard_mac
):
    result = invoke(inframac, "check", "--only", "defaults:*")
    assert result.exit_code == 2
    assert (
        "The records of defaults:org.example.orchard:PickHour set the same thing for"
        " the roles desktop, server: keep the records of one role with --role, or"
        " choose the roles of this Mac with --machine-role and --account."
    ) in result.stderr
    assert orchard_mac == []


@pytest.mark.parametrize(
    ("args", "roles"),
    [
        (("--role", "server"), ("server",)),
        (("--skip", "defaults:*:Basket", "--role", "desktop"), ("desktop",)),
        (("--machine-role", "desktop"), ("desktop",)),
    ],
)
def test_only_runs_the_roles_that_the_options_choose(invoke, orchard_mac, args, roles):
    result = invoke(inframac, "check", "--only", "defaults:*", *args)
    assert result.exit_code == 0, result.stderr
    assert [machine.roles for machine in orchard_mac] == [roles]


def test_only_runs_on_the_machines_of_an_inventory(invoke, inventory, monkeypatch):
    machines = []

    def run_machines(selected, options):
        machines.extend(selected)
        return []

    monkeypatch.setattr("inframac.cli.machines.run_machines", run_machines)
    result = invoke(inframac, "check", "--only", "defaults:*")
    assert result.exit_code == 0, result.stderr
    assert [machine.name for machine in machines] == ["desk"]


@pytest.mark.skipif(sys.platform != "darwin", reason="Runs the defaults of macOS.")
def test_a_local_round_trip_through_defaults(tmp_path):
    """Apply a key with the real `defaults`, check it again, change it by hand.

    A process that cfprefsd refuses, like one in a sandbox that denies its
    writes, gets an exit code of `0` and no change: the read-back then fails
    the apply.
    """
    domain = str(tmp_path / "org.example.orchard")
    records = load_records(
        [
            (
                "orchard.toml",
                (
                    f'[[defaults]]\ndomain = "{domain}"\nkey = "Apples"\n'
                    'value = 3\nroles = ["owner"]\n'
                ),
            )
        ],
        RECORD_KINDS,
    )
    user = getpass.getuser()
    machine = Machine(
        "desk", ("desktop",), "local", accounts=(Account(user, ("owner",)),)
    )
    target = LocalTarget("desk")

    def run(apply: bool):
        (outcome,) = run_machine(
            machine, target, records, bundled_roles(), RunOptions(apply=apply)
        )
        return outcome

    applied = run(apply=True)
    assert applied.status is Status.APPLIED, applied.note
    assert run(apply=False).status is Status.OK
    subprocess.run(
        ["/usr/bin/defaults", "write", domain, "Apples", "-int", "5"], check=True
    )
    drift = run(apply=False)
    assert (drift.status, drift.current, drift.desired) == (Status.CHANGE, "5", "3")
