"""The records of the system: files, remote access and power settings."""

from __future__ import annotations

import stat
import subprocess

import pytest

from inframatic.engine.plan import Status
from inframatic.engine.records import RecordError
from inframatic.inventory import Account, Machine
from inframatic.ops.defaults import parse_export
from inframatic.ops.files import WRITE_SCRIPT
from inframatic.ops.system import parse_custom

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
    assert temporary.startswith("/etc/sudoers.d/.agent.inframatic-")
    assert write.argv[-1] == temporary
    assert write.root
    assert write.input == "alice ALL=(ALL) NOPASSWD: ALL\n"


def test_a_file_that_fails_its_check_stays_as_it_was():
    mac = FakeMac(refuse_validation=True)
    mac.files["/etc/sudoers.d/agent"] = FakeFile("bob ALL=(ALL) ALL\n", "440")
    outcomes = apply(mac, RULE, server())
    assert [outcome.status for outcome in outcomes] == [Status.FAILED]
    assert mac.files["/etc/sudoers.d/agent"].content == "bob ALL=(ALL) ALL\n"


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


def test_remote_login_stays_on_over_a_connection_it_carries():
    mac = FakeMac(
        disabled={"com.openssh.sshd": False}, loaded={"com.openssh.sshd"}, remote=True
    )
    outcomes = plan(mac, SERVICES.format(enabled="false"), server())
    assert outcomes[0].status is Status.BLOCKED
    assert "at the machine" in outcomes[0].note


def test_power_settings_skip_a_missing_battery():
    mac = FakeMac()
    outcomes = apply(mac, POWER, server())
    assert [(outcome.record.id, outcome.status) for outcome in outcomes] == [
        ("power:ac:sleep", Status.APPLIED),
        ("power:battery:sleep", Status.SKIPPED),
    ]
    assert mac.power["AC Power"]["sleep"] == "0"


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


def _write(tmp_path, *check: str, content: str = "Lisbon\n"):
    """Run the write script of the file records in a real shell."""
    target = tmp_path / "cities.txt"
    temporary = tmp_path / ".cities.txt.inframatic-test"
    return (
        target,
        temporary,
        subprocess.run(
            [
                "/bin/sh",
                "-c",
                WRITE_SCRIPT,
                "inframatic",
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


def test_the_write_script_keeps_the_file_on_a_failed_check(tmp_path):
    (tmp_path / "cities.txt").write_text("Oslo\n", encoding="UTF-8")
    target, temporary, result = _write(tmp_path, "/usr/bin/false")
    assert result.returncode != 0
    assert target.read_text(encoding="UTF-8") == "Oslo\n"
    assert not temporary.exists()
