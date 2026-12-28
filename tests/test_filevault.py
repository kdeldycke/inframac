"""Secrets, and the restart and unlock of FileVault over SSH."""

from __future__ import annotations

import shlex
import socket
import stat
import sys

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.inventory import Account, InventoryError, Machine, parse_machine
from inframac.ops.filevault import (
    FileVaultError,
    State,
    Timeouts,
    classify,
    parse_address,
    require_unlock_path,
    restart,
    unlock,
    unlock_reachable,
)
from inframac.secrets import LOOKUP_SCRIPT, SecretReference, askpass_program

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

MACHINE = """
roles = ["server"]
host = "lab"

[unlock]
host = "lab-unlock"
password = "keychain:lab-admin/alice"
"""

FAST = Timeouts(stop=0.05, locked=0.05, running=0.05, interval=0)


@pytest.mark.parametrize(
    ("text", "service", "account"),
    [
        ("keychain:lab-admin", "lab-admin", None),
        ("keychain:lab-admin/alice", "lab-admin", "alice"),
    ],
)
def test_parse_a_keychain_reference(text, service, account):
    reference = SecretReference.parse(text)
    assert (reference.service, reference.account) == (service, account)
    assert str(reference) == text


@pytest.mark.parametrize("text", ["lab-admin", "keychain:", "pass:lab", "keychain:a b"])
def test_refuse_a_malformed_reference(text):
    with pytest.raises(ValueError, match="is not keychain:SERVICE"):
        SecretReference.parse(text)


def test_the_askpass_program_holds_the_lookup_not_the_secret():
    reference = SecretReference("lab-admin", "alice")
    with askpass_program(reference) as program:
        text = program.read_text(encoding="UTF-8")
        mode = stat.S_IMODE(program.stat().st_mode)
        folder_mode = stat.S_IMODE(program.parent.stat().st_mode)
    lookup = ["/bin/sh", "-c", LOOKUP_SCRIPT, "/usr/bin/security", "-s", "lab-admin"]
    assert text == f"#!/bin/sh\nexec {shlex.join([*lookup, '-a', 'alice'])}\n"
    assert mode == 0o700
    assert folder_mode == 0o700
    assert not program.exists()


STUB = """\
#!/bin/sh
case " $* " in
*" -w "*) printf '%s\\n' "$PRINTED" ;;
*) echo 'class: "genp"'; printf '%s\\n' "$LINE" >&2 ;;
esac
exit "${CODE:-0}"
"""
"""A `security` that prints `$PRINTED` for `-w`, and `$LINE` on standard error
otherwise, as for `-g`."""


@pytest.fixture
def security(tmp_path, monkeypatch):
    """Run each lookup of a secret through `STUB`."""
    stub = tmp_path / "security"
    stub.write_text(STUB, encoding="UTF-8")
    stub.chmod(0o755)
    monkeypatch.setattr("inframac.secrets.SECURITY", str(stub))
    return monkeypatch


macos_only = pytest.mark.skipif(
    sys.platform != "darwin", reason="Runs the tools of macOS."
)


@macos_only
@pytest.mark.parametrize(
    ("line", "printed", "password"),
    [
        ('password: "trailing "', "trailing ", "trailing "),
        ('password: "deadbeef"', "deadbeef", "deadbeef"),
        ('password: 0x636166C3A9  "calf\\303\\251"', "636166c3a9", "café"),
        ('password: 0x6122625C63  "a"b\\134c"', 'a"b\\c', 'a"b\\c'),
        ("password: 0x090D ", "090d", "\t\r"),
        ("password: ", "", ""),
    ],
)
def test_a_secret_comes_back_as_text_and_not_as_hex(security, line, printed, password):
    """What `security find-generic-password` printed on macOS 27.3.1, with
    `-g` and with `-w`."""
    security.setenv("LINE", line)
    security.setenv("PRINTED", printed)
    assert SecretReference("weather-api").reveal() == password


@macos_only
def test_a_missing_secret_is_a_lookup_error(security):
    security.setenv("LINE", "security: SecKeychainSearchCopyNext: not found.")
    security.setenv("CODE", "44")
    with pytest.raises(LookupError, match="holds no keychain:weather-api"):
        SecretReference("weather-api").reveal()


def test_the_inventory_reads_the_unlock_table():
    machine = parse_machine("lab", MACHINE)
    assert machine.unlock is not None
    assert machine.unlock.host == "lab-unlock"
    assert machine.unlock.password == SecretReference("lab-admin", "alice")


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('[unlock]\nhost = "lab-unlock"\n', "needs exactly a host and a password"),
        ('[unlock]\nhost = "lab-unlock"\npassword = "hunter2"\n', "is not keychain"),
    ],
)
def test_the_inventory_refuses_a_bad_unlock_table(table, message):
    with pytest.raises(InventoryError, match=message):
        parse_machine("lab", f'host = "lab"\n{table}')


def probes(*states: State):
    """A probe that answers `states` in order, then repeats the last one."""
    answers = list(states)

    def probe(_machine):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    return probe


def test_unlock_logs_in_once_then_waits_for_macos():
    logins = []
    unlock(
        parse_machine("lab", MACHINE),
        FAST,
        probes(State.DOWN, State.LOCKED, State.RUNNING),
        logins.append,
    )
    assert [machine.name for machine in logins] == ["lab"]


def test_unlock_needs_no_login_when_macos_starts_with_no_unlock():
    logins = []
    unlock(
        parse_machine("lab", MACHINE),
        FAST,
        probes(State.DOWN, State.DOWN, State.RUNNING),
        logins.append,
    )
    assert logins == []


def test_unlock_does_nothing_on_a_running_machine():
    logins = []
    unlock(parse_machine("lab", MACHINE), FAST, probes(State.RUNNING), logins.append)
    assert logins == []


def test_unlock_fails_when_macos_does_not_start():
    with pytest.raises(FileVaultError, match="Check the password"):
        unlock(
            parse_machine("lab", MACHINE), FAST, probes(State.LOCKED), lambda _: None
        )


def test_unlock_blames_no_password_when_no_sshd_answers_after_it():
    """After the restart that turns Lockdown Mode on, the unlock works, and the
    firewall then resets each connection to the `sshd` of macOS."""
    with pytest.raises(FileVaultError, match="block-all mode") as failure:
        unlock(
            parse_machine("lab", MACHINE),
            FAST,
            probes(State.LOCKED, State.DOWN),
            lambda _: None,
        )
    assert "password" not in str(failure.value)


def test_unlock_needs_an_unlock_table():
    with pytest.raises(FileVaultError, match=r"no \[unlock\] table"):
        unlock(parse_machine("lab", 'host = "lab"\n'), FAST, probes(State.LOCKED))


def test_restart_runs_shutdown_as_root_then_unlocks():
    mac = FakeMac()
    logins = []
    restart(
        parse_machine("lab", MACHINE),
        mac,
        FAST,
        probes(State.LOCKED, State.LOCKED, State.RUNNING),
        logins.append,
        reachable=lambda _: True,
    )
    shutdown = [call for call in mac.calls if call.argv[0] == "/sbin/shutdown"]
    assert [(call.argv, call.root) for call in shutdown] == [
        (("/sbin/shutdown", "-r", "now"), True)
    ]
    assert len(logins) == 1


def test_restart_refuses_when_the_unlock_address_does_not_answer():
    mac = FakeMac()
    with pytest.raises(FileVaultError, match="would keep the Mac locked"):
        restart(
            parse_machine("lab", MACHINE),
            mac,
            FAST,
            probes(State.RUNNING),
            reachable=lambda _: False,
        )
    assert not [call for call in mac.calls if call.argv[0] == "/sbin/shutdown"]


def test_a_machine_without_an_unlock_table_needs_no_path():
    checked = []

    def reachable(machine: Machine) -> bool:
        checked.append(machine)
        return False

    require_unlock_path(parse_machine("lab", 'host = "lab"\n'), reachable)
    assert checked == []


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ("user alice\nhostname 192.0.2.7\nport 22\n", ("192.0.2.7", 22)),
        (
            "hostname orchard.example\nport 2222\nproxyusefdpass no\n",
            ("orchard.example", 2222),
        ),
        ("hostname 192.0.2.7\nport 22\nproxyjump barn\n", None),
        ("hostname 192.0.2.7\nport 22\nproxycommand nc %h %p\n", None),
    ],
)
def test_parse_address_reads_the_output_of_ssh_g(config, expected):
    assert parse_address(config) == expected


def test_the_unlock_address_answers_while_its_port_listens(monkeypatch):
    machine = parse_machine("lab", MACHINE)
    with socket.create_server(("127.0.0.1", 0)) as server:
        address = server.getsockname()[:2]
        monkeypatch.setattr("inframac.ops.filevault.ssh_address", lambda _: address)
        assert unlock_reachable(machine)
    assert not unlock_reachable(machine)


def test_an_unlock_alias_behind_a_proxy_counts_as_reachable(monkeypatch):
    monkeypatch.setattr("inframac.ops.filevault.ssh_address", lambda _: None)
    assert unlock_reachable(parse_machine("lab", MACHINE))


@pytest.mark.parametrize(
    ("methods", "key_login", "expected"),
    [
        (None, False, State.DOWN),
        ({"password", "keyboard-interactive"}, False, State.LOCKED),
        ({"publickey"}, False, State.RUNNING),
        # The sshd before the unlock offers keys while it refuses them.
        ({"publickey", "password", "keyboard-interactive"}, False, State.LOCKED),
        ({"publickey", "password", "keyboard-interactive"}, True, State.RUNNING),
    ],
)
def test_classify_tells_the_two_sshd_apart(methods, key_login, expected):
    assert classify(methods, lambda: key_login) is expected


FILEVAULT_OFF = """
[[filevault-user]]
enabled = false
when = ["filevault"]
root = true
roles = ["server", "guest"]
"""


def guests(*names: str) -> Machine:
    return Machine(
        name="orchard",
        roles=("server",),
        transport="ssh",
        host="orchard",
        accounts=(
            Account("alice", ("admin",)),
            *(Account(name, ("guest",)) for name in names),
        ),
    )


def test_a_guest_leaves_filevault_and_the_admin_stays():
    mac = FakeMac(filevault_users=["alice", "bob", "carol"])
    outcomes = apply(mac, FILEVAULT_OFF, guests("bob", "carol"))
    assert [(o.account, o.status) for o in outcomes] == [
        ("bob", Status.APPLIED),
        ("carol", Status.APPLIED),
    ]
    assert mac.filevault_users == ["alice"]


def test_the_last_account_of_filevault_stays():
    mac = FakeMac(filevault_users=["bob"])
    (outcome,) = plan(mac, FILEVAULT_OFF, guests("bob"))
    assert outcome.status is Status.BLOCKED
    assert "the only account that unlocks FileVault" in outcome.note


def test_a_machine_without_filevault_skips_the_record():
    (outcome,) = plan(FakeMac(), FILEVAULT_OFF, guests("bob"))
    assert outcome.status is Status.SKIPPED


def test_a_record_cannot_add_an_account_to_filevault():
    with pytest.raises(RecordError, match="only takes an account out"):
        records(FILEVAULT_OFF.replace("enabled = false", "enabled = true"))
