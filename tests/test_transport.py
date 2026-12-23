"""The transports: the checks of each argv, and the scripts that batch them."""

from __future__ import annotations

import shlex
import subprocess
import sys
from types import SimpleNamespace

import pytest

from inframac.transport import local, ssh
from inframac.transport.base import (
    SUDO,
    CommandResult,
    Target,
    TransportError,
    UnsafeCommandError,
    check_argv,
    escalate,
)
from inframac.transport.local import LocalTarget
from inframac.transport.ssh import SSHTarget

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX tools.")


@pytest.mark.parametrize(
    "argv",
    [
        ("/usr/bin/defaults", "read"),
        ("/bin/sh", "-s"),
        ("/opt/homebrew/bin/mpm", "installed"),
        ("/usr/libexec/PlistBuddy", "-c", "Print"),
    ],
)
def test_check_argv_accepts_system_paths(argv):
    check_argv(argv)


@pytest.mark.parametrize(
    "argv",
    [
        (),
        ("defaults", "read"),
        ("./defaults",),
        ("/tmp/defaults",),
        ("/usr/local/bin/chmod", "-N"),
        ("/usr/bin/../../tmp/x",),
    ],
)
def test_check_argv_refuses_other_paths(argv):
    with pytest.raises(UnsafeCommandError):
        check_argv(argv)


@pytest.mark.parametrize(
    ("root", "account", "expected"),
    [
        (False, None, ["/bin/ls"]),
        (True, None, ["/usr/bin/sudo", "-n", "--", "/bin/ls"]),
        (False, "bob", ["/usr/bin/sudo", "-n", "-u", "bob", "-H", "--", "/bin/ls"]),
    ],
)
def test_escalate(root, account, expected):
    assert escalate(["/bin/ls"], root=root, account=account) == expected


def test_escalate_refuses_root_and_an_account():
    with pytest.raises(ValueError, match="either as root or as an account"):
        escalate(["/bin/ls"], root=True, account="bob")


@posix_only
def test_run_sends_input_on_stdin():
    result = LocalTarget("local").run(["/bin/cat"], input="sunflower\n")
    assert (result.returncode, result.stdout) == (0, "sunflower\n")


@posix_only
def test_run_masks_secrets_in_the_result():
    """The report shows the output of a failed step: no secret reaches it."""
    result = LocalTarget("local").run(
        ["/bin/cat"], input="opened with s3cr3t\n", secrets=("s3cr3t",)
    )
    assert result.stdout == "opened with ***\n"


@posix_only
def test_run_batch_returns_each_exit_code_and_output():
    results = LocalTarget("local").run_batch([
        ("/bin/echo", "tulip"),
        # A command reading stdin must not swallow the rest of the script.
        ("/bin/cat",),
        ("/usr/bin/printf", "no final newline"),
        ("/bin/sh", "-c", "echo daisy >&2; exit 3"),
        ("/bin/echo", "lily"),
    ])
    assert [(result.returncode, result.stdout) for result in results] == [
        (0, "tulip\n"),
        (0, ""),
        (0, "no final newline"),
        (3, "daisy\n"),
        (0, "lily\n"),
    ]


@posix_only
def test_run_batch_reports_commands_after_a_dead_script_as_not_run():
    results = LocalTarget("local").run_batch([
        ("/bin/echo", "rose"),
        ("/bin/sh", "-c", "kill -9 $PPID"),
        ("/bin/echo", "iris"),
    ])
    assert [result.returncode for result in results] == [0, None, None]


class ScriptTarget(Target):
    """A machine that keeps the script of each batch, and runs nothing."""

    scripts: list[str]

    def _execute(self, argv, *, input, timeout, secrets):
        self.scripts.append(input or "")
        return CommandResult(tuple(argv), 0, "", "")


@pytest.mark.parametrize(
    ("account", "first"), [("bob", "cd / || exit 1"), (None, "PATH=")]
)
def test_a_batch_of_another_account_starts_in_the_root_folder(account, first):
    """The folder of the connection, like a home folder at mode 700, can be
    closed to the other account, and the shell then prints a `getcwd` error
    into the output of each command."""
    target = ScriptTarget("orchard-mac")
    target.scripts = []
    target.run_batch([("/bin/echo", "rose")], account=account)
    assert target.scripts[0].startswith(first)


class RefusingTarget(Target):
    """A machine whose `sudo` wants a password, which `sudo -n` cannot ask for."""

    def _execute(self, argv, *, input, timeout, secrets):
        return CommandResult(tuple(argv), 1, "", "sudo: a password is required\n")


def test_run_batch_gives_each_command_the_refusal_of_sudo():
    results = RefusingTarget("orchard-mac").run_batch(
        [("/bin/echo", "rose"), ("/bin/echo", "iris")], root=True
    )
    assert [(result.returncode, result.stderr) for result in results] == [
        (1, "sudo: a password is required\n"),
        (None, "sudo: a password is required\n"),
    ]


@pytest.mark.parametrize(
    ("cached", "terminal", "asked"),
    [(True, True, False), (False, True, True), (False, False, False)],
)
def test_local_target_asks_the_sudo_password_once_before_its_first_sudo_command(
    monkeypatch, cached, terminal, asked
):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(argv, 0 if cached else 1)

    monkeypatch.setattr(local.subprocess, "run", fake_run)
    monkeypatch.setattr(
        local, "run_cli", lambda argv, **_: subprocess.CompletedProcess(argv, 0, "", "")
    )
    monkeypatch.setattr(
        local, "sys", SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: terminal))
    )
    target = LocalTarget("local")
    target.run(["/bin/echo", "basil"])
    assert calls == []
    target.run(["/usr/bin/true"], root=True)
    target.run(["/usr/bin/true"], account="alice")
    assert calls.count((SUDO, "-n", "/usr/bin/true")) == 1
    assert ((SUDO, "-v") in calls) is asked


def test_ssh_quotes_each_argument_for_the_remote_shell(monkeypatch):
    calls = []

    def fake_run_cli(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "ok\n", "")

    monkeypatch.setattr(ssh, "run_cli", fake_run_cli)
    target = SSHTarget("lab", "lab-mac")
    argv = [
        "/usr/bin/defaults",
        "write",
        "org.example.garden",
        "Name",
        "-string",
        "Rose; rm -rf ~",
    ]
    result = target.run(argv, input="script")
    (ssh_argv, kwargs) = calls[0]
    assert ssh_argv[0] == "/usr/bin/ssh"
    assert "BatchMode=yes" in ssh_argv
    assert ssh_argv[-3:] == ["--", "lab-mac", shlex.join(argv)]
    assert kwargs["input"] == "script"
    assert result.stdout == "ok\n"


SIGNATURE_REFUSED = (
    'sign_and_send_pubkey: signing failed for ECDSA "alice@orchard-mac" from agent:'
    " agent refused operation"
)
"""The line of `ssh` when a Secretive key at Require Authentication gets no Touch ID."""

AGENT_GONE = (
    "sign_and_send_pubkey: signing failed for ED25519"
    ' "/Users/alice/.ssh/id_ed25519" from agent: communication with agent failed'
)


@pytest.mark.parametrize(
    ("problem", "refusal"),
    [
        (f"{SIGNATURE_REFUSED}\nPermission denied (publickey).", SIGNATURE_REFUSED),
        (
            f"+---[ED25519 256]--+\n{AGENT_GONE}\nPermission denied (publickey).",
            AGENT_GONE,
        ),
        ("Permission denied (publickey).", None),
        ("ssh: connect to host orchard-mac port 22: Connection refused", None),
    ],
)
def test_a_refused_signature_is_told_from_a_refused_connection(problem, refusal):
    assert ssh.agent_refusal(problem) == refusal


def test_each_run_keeps_a_master_connection_of_its_own(monkeypatch, tmp_path):
    """A run that ends closes its master: another run must never share it.

    Two runs on the same machine at once each start a master, and each closes
    only its own.
    """
    controls = []

    def fake_run(argv, **kwargs):
        controls.append(argv)
        return subprocess.CompletedProcess(argv, 1 if "check" in argv else 0)

    monkeypatch.setattr(ssh.subprocess, "run", fake_run)
    paths = []
    for pid in (101, 202):
        monkeypatch.setattr(ssh.os, "getpid", lambda pid=pid: pid)
        target = SSHTarget("lab", "lab-mac", control_dir=tmp_path)
        target.open()
        target.close()
        paths.append(target.control_path)
    assert paths[0] != paths[1]
    exits = [argv for argv in controls if "exit" in argv]
    assert [f"ControlPath={path}" in argv for argv, path in zip(exits, paths)] == [
        True,
        True,
    ]


def test_ssh_raises_on_its_own_failures(monkeypatch):
    monkeypatch.setattr(
        ssh,
        "run_cli",
        lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 255, "", "ssh: connect to host lab-mac port 22: Connection refused\n"
        ),
    )
    with pytest.raises(TransportError, match="Connection refused"):
        SSHTarget("lab", "lab-mac").run(["/usr/bin/true"])
