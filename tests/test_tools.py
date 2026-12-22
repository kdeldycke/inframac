"""The scripts of `tools/`, which run against a Mac and are tested here in parts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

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


LOGIN_WINDOW = """\
<dictionary> {
  SessionInfo : <array> {
    0 : <dictionary> {
      kCGSSessionOnConsoleKey : TRUE
      kCGSSessionUserIDKey : 88
      kCGSSessionUserNameKey : unknown
      kCGSessionLoginDoneKey : FALSE
    }
  }
}
"""

SESSION = """\
<dictionary> {
  GID : 20
  Name : alice
  SessionInfo : <array> {
    0 : <dictionary> {
      kCGSSessionOnConsoleKey : TRUE
      kCGSSessionUserIDKey : 501
      kCGSSessionUserNameKey : alice
      kCGSessionLoginDoneKey : TRUE
    }
  }
  UID : 501
}
"""


VIRTUAL = """\
<dictionary> {
  GID : 20
  Name : bob
  SessionInfo : <array> {
    0 : <dictionary> {
      kCGSSessionIDKey : 259
      kCGSSessionOnConsoleKey : FALSE
      kCGSSessionUserIDKey : 502
      kCGSSessionUserNameKey : bob
      kCGSessionLoginDoneKey : TRUE
    }
    1 : <dictionary> {
      kCGSSessionIDKey : 257
      kCGSSessionOnConsoleKey : TRUE
      kCGSSessionUserIDKey : 501
      kCGSSessionUserNameKey : alice
      kCGSessionLoginDoneKey : TRUE
    }
  }
  UID : 502
}
"""


@pytest.mark.parametrize(
    ("shown", "account"),
    [(LOGIN_WINDOW, ""), (SESSION, "alice"), (VIRTUAL, "alice")],
    ids=["login window", "session", "virtual session"],
)
def test_the_console_account_is_the_one_of_the_session_on_the_console(shown, account):
    """The top-level `Name` names the last login, a virtual session too."""
    assert load("first_login").console_account(shown) == account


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
