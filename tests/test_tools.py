"""The scripts of `tools/`, which run against a Mac and are tested here in parts."""

from __future__ import annotations

import contextlib
import importlib.util
import os
import plistlib
import subprocess
import sys
import threading
from pathlib import Path

import click
import pytest

from inframac.cli.main import inframac
from inframac.engine.run import bundled_roles

TOOLS = Path(__file__).parents[1] / "tools"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LOG = """\
2026-12-21 19:31:45.251 Df Setup Assistant[45321:3a3a0] [com.apple.xpc:connection] [0x763f440b40] activating connection: mach=true listener=false peer=false name=com.apple.linkd.autoShortcut
2026-12-21 19:31:45.251 Df Setup Assistant[45321:3a3a0] [com.apple.xpc:connection] [0x763f440b40] failed to do a bootstrap look-up: xpc_error=[3: No such process]
2026-12-21 19:31:45.410 Df Setup Assistant[45321:3a397] [com.apple.xpc:connection] [0x763f4435c0] activating connection: mach=true listener=false peer=false name=com.apple.weather.helper
2026-12-21 19:31:45.420 Df Dock[45400:3a397] [com.apple.xpc:connection] [0x763f4435c0] activating connection: mach=true listener=false peer=false name=com.apple.orchard
2026-12-21 19:31:47.445 Df Setup Assistant[45321:3a39e] [com.apple.xpc:connection] [0x763f4435c0] failed to do a bootstrap look-up: xpc_error=[145: Unknown error: 145]
"""


def console_users(*sessions: tuple[str, int, bool, bool]) -> str:
    """Write the `IOConsoleUsers` plist of a name, user ID, console flag and login flag per session."""
    return plistlib.dumps([
        {
            "kCGSSessionOnConsoleKey": console,
            "kCGSSessionUserIDKey": uid,
            "kCGSSessionUserNameKey": name,
            "kCGSessionLoginDoneKey": done,
        }
        for name, uid, console, done in sessions
    ]).decode()


@pytest.mark.parametrize(
    ("users", "account"),
    [
        (console_users(("unknown", 88, True, False)), ""),
        (console_users(("alice", 501, True, True)), "alice"),
        (console_users(("bob", 502, False, True), ("alice", 501, True, True)), "alice"),
        (console_users(("alice", 501, False, True), ("root", 0, True, False)), ""),
        (console_users(), ""),
    ],
    ids=["login window", "session", "virtual session", "switched user", "none"],
)
def test_the_console_account_is_the_one_of_the_session_on_the_console(users, account):
    """A session behind the login window, or in a virtual session, is off the console."""
    assert load("first_login").console_account(users) == account


def test_each_failed_lookup_is_paired_with_the_service_of_its_connection():
    """A connection names its service once, and the failure of the same process
    and connection gives the error: another process can reuse the address."""
    assert load("first_login").failed_lookups(LOG) == {
        "Setup Assistant": {
            "com.apple.linkd.autoShortcut (3)": 1,
            "com.apple.weather.helper (145)": 1,
        }
    }


SHARING = """\
2026-12-22 10:39:25.991 Df screensharingd[90153:ae495] SSDaemon_Checkin  port = 9475 agentPort 4383 effectiveUID 0 sessionID 258 agent pid 90254 onconsole 0 vfb 1 loginwindow 1 postEventFlag 1 screenCaptureFlag 1
2026-12-22 10:40:26.001 E  screensharingd[90153:ae494] unable to get width and height of display.
2026-12-22 10:41:20.485 Df screensharingd[90153:ae495] SSDaemon_Checkin  port = 9475 agentPort 19323 effectiveUID 513 sessionID 258 agent pid 90490 onconsole 0 vfb 1 loginwindow 0 postEventFlag 1 screenCaptureFlag 1
2026-12-22 10:50:13.100 Df screensharingd[90153:ae495] SSDaemon_Checkin  port = 9475 agentPort 20001 effectiveUID 513 sessionID 270 agent pid 91000 onconsole 0 vfb 1 loginwindow 0 postEventFlag 1 screenCaptureFlag 1
"""
"""The log of Screen Sharing for a first login with a gap, then a second login."""


def test_each_login_is_timed_until_the_agent_of_its_session_checks_in():
    tool = load("first_login")
    timings = tool.check_ins(
        SHARING, "513", ["2026-12-22 10:39:12", "2026-12-22 10:50:00"]
    )
    assert timings == [
        {"agent after": 128, "display gaps": 1},
        {"agent after": 13, "display gaps": 0},
    ]


@pytest.mark.parametrize("role", [None, "owner"])
def test_the_account_add_of_a_first_login_takes_the_role_of_its_option(role):
    """The real `account add` parses the arguments that the tool gives it."""
    group, name, *args = load("first_login").account_add("orchard-mac", "alice", role)
    accounts = inframac.get_command(click.Context(inframac), group)
    assert isinstance(accounts, click.Group)
    command = accounts.get_command(click.Context(accounts), name)
    assert command is not None
    params = command.make_context(name, args).params
    assert params["host"] == "orchard-mac"
    assert params["name"] == "alice"
    assert params["role"] == role


def test_the_role_option_of_a_first_login_takes_each_account_role():
    tool = load("first_login")
    roles = tool.account_roles(tool.ROLES.read_text(encoding="UTF-8"))
    axes = bundled_roles().axes
    assert sorted(roles) == sorted(role for role in axes if axes[role] == "account")


ASK_TWICE = "import getpass; print(getpass.getpass() + '+' + getpass.getpass())"
"""A command with the two hidden prompts of `account add`."""


def drain(leader: int) -> None:
    """Read what a terminal prints until it closes: on macOS, a process that holds
    the terminal cannot exit while its output waits."""
    with contextlib.suppress(OSError):
        while os.read(leader, 1024):
            pass


@pytest.mark.skipif(sys.platform == "win32", reason="Needs a terminal.")
def test_a_first_login_types_the_password_with_a_terminal_in_front():
    """The child takes a terminal, as the tool has one when a person runs it, then
    runs a command that asks for a password twice."""
    import pty

    code = (
        "import fcntl, importlib.util, sys, termios\n"
        "fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n"
        "spec = importlib.util.spec_from_file_location('first_login', sys.argv[1])\n"
        "tool = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(tool)\n"
        "argv = [sys.executable, '-c', sys.argv[2]]\n"
        "print(tool.run_with_password(argv, 'plum').stdout)\n"
    )
    leader, follower = pty.openpty()
    reader = threading.Thread(target=drain, args=(leader,))
    reader.start()
    try:
        result = subprocess.run(
            [sys.executable, "-c", code, str(TOOLS / "first_login.py"), ASK_TWICE],
            stdin=follower,
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=False,
            start_new_session=True,
            timeout=30,
        )
    finally:
        os.close(follower)
        reader.join(timeout=10)
        os.close(leader)
    assert result.stdout.strip() == "plum+plum", result.stderr


def test_a_first_login_that_creates_no_account_removes_its_block(monkeypatch, tmp_path):
    """`account add` writes the block of the account before it creates it."""
    tool = load("first_login")
    ran: list[list[str]] = []

    class Mac:
        def __init__(self, inventory, machine):
            pass

        def run(self, command, input=None, timeout=300):
            return subprocess.CompletedProcess(command, 1, "", "")

    def run(argv, **kwargs):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 1, "", "No password.")

    monkeypatch.setattr(tool, "Mac", Mac)
    monkeypatch.setattr(tool.subprocess, "run", run)
    argv = ["first_login.py", "--inventory", str(tmp_path), "orchard-mac", "alice"]
    monkeypatch.setattr(sys, "argv", [*argv, "--out", str(tmp_path / "out")])
    assert tool.main() == 1
    assert ran[-1][-5:] == ["account", "remove", "orchard-mac", "alice", "--yes"]


def test_the_password_of_an_account_comes_from_its_reference_in_the_machine_file():
    document = {
        "accounts": [
            {"name": "alice", "password": "keychain:orchard-mac/alice"},
            {"name": "bob"},
        ]
    }
    screen = load("screen")
    assert screen.secret_reference(document, "alice") == "keychain:orchard-mac/alice"
    with pytest.raises(LookupError, match="--secret"):
        screen.secret_reference(document, "bob")


def test_the_caps_lock_script_compiles_for_the_python_of_the_mac():
    """The script runs on the Mac, so only its syntax is checked here."""
    compile(load("screen").CAPS_SCRIPT, "caps", "exec")
