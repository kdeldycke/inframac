#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography"]
# ///
"""Drive a session of an existing account on a Mac that inframac manages.

A test at the screen of a Mac needs a login, a command in the session, Caps Lock
or a screenshot. Each command of this tool does one of them, with no one at the
screen:

- `login` logs the account in at the login window, through Screen Sharing.
- `logout` logs the account out, over SSH.
- `run` runs a command in the session of the account, over SSH.
- `caps` turns Caps Lock on or off, over SSH.
- `shot` saves the screen as a PNG at half size, through Screen Sharing.

The Screen Sharing commands reuse the client of `tools/first_login.py`, and log
in to Screen Sharing as the account. Its password comes from the keychain of the
controller, through the `password` of the account in the machine file, or
through `--secret` for an account that the machine file holds no password for,
like a guest of `inframac account add`. The tool never prints the password.

The tool presses no key in a session. On macOS 27.2.1, `screensharingd` keeps a
viewer that sends no mode message of Apple in observe mode: it logs `ignore key
event` and drops each key of the viewer in a session, and takes them only at the
login window and at the lock screen. `run` opens apps, and `caps` sets Caps Lock
without a key.

A password typed at the lock screen unlocks the session until the viewer
disconnects. On macOS 27.2.1, when the session was locked at the connection,
`ScreensharingAgent` asked `loginwindow` to lock it again at the disconnect, with
`SACLockScreenImmediate`. A session that was not locked at the connection stayed
unlocked.

On macOS 27.3.1, after the display slept, a connection got a framebuffer of
0 x 0, and `screensharingd` logged `getactivedisplay list error 268435459`. It
worked again once the `ScreensharingAgent` and `screensharingd` processes were
killed: they start again at the next connection.

Run it only against a Mac that its owner names as a test machine: `login` takes
the console of the Mac. While another account holds the console, the Screen
Sharing commands stop: Screen Sharing would give the account a virtual session.
See *Tests on a Mac that inframac manages* in `AGENTS.md`.

    uv run --script tools/screen.py --inventory DIR MACHINE ACCOUNT login
    uv run --script tools/screen.py --inventory DIR MACHINE ACCOUNT run open -a TextEdit
    uv run --script tools/screen.py --inventory DIR MACHINE ACCOUNT caps on
    uv run --script tools/screen.py --inventory DIR MACHINE ACCOUNT shot screen.png
    uv run --script tools/screen.py --inventory DIR MACHINE ACCOUNT logout
"""

from __future__ import annotations

import argparse
import shlex
import sys
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
"""The checkout whose `tools/first_login.py` and `inframac.secrets` the tool reuses."""

sys.path[:0] = [str(REPOSITORY / "tools"), str(REPOSITORY)]

import first_login  # ty: ignore[import-not-found]

from inframac.secrets import SecretReference

LOGOUT_SECONDS = 60
"""How long a logout may take to give the console back to the login window."""

CAPS_SCRIPT = """\
import ctypes
import sys

iokit = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/IOKit.framework/IOKit")
libc = ctypes.cdll.LoadLibrary("/usr/lib/libSystem.B.dylib")
iokit.IOServiceMatching.restype = ctypes.c_void_p
iokit.IOServiceMatching.argtypes = [ctypes.c_char_p]
iokit.IOServiceGetMatchingService.restype = ctypes.c_uint32
iokit.IOServiceGetMatchingService.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
iokit.IOServiceOpen.restype = ctypes.c_int
iokit.IOServiceOpen.argtypes = [
    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
]
iokit.IOHIDSetModifierLockState.restype = ctypes.c_int
iokit.IOHIDSetModifierLockState.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_bool]
iokit.IOHIDGetModifierLockState.restype = ctypes.c_int
iokit.IOHIDGetModifierLockState.argtypes = [
    ctypes.c_uint32, ctypes.c_int, ctypes.POINTER(ctypes.c_bool)
]
CAPS_LOCK = 1  # kIOHIDCapsLockState.
PARAM_CONNECT = 1  # kIOHIDParamConnectType.
service = iokit.IOServiceGetMatchingService(0, iokit.IOServiceMatching(b"IOHIDSystem"))
connect = ctypes.c_uint32()
task = ctypes.c_uint32.in_dll(libc, "mach_task_self_")
if iokit.IOServiceOpen(service, task, PARAM_CONNECT, ctypes.byref(connect)):
    sys.exit("IOHIDSystem refused the connection.")
if iokit.IOHIDSetModifierLockState(connect, CAPS_LOCK, sys.argv[1] == "on"):
    sys.exit("IOHIDSystem refused the new state of Caps Lock.")
state = ctypes.c_bool()
iokit.IOHIDGetModifierLockState(connect, CAPS_LOCK, ctypes.byref(state))
print("Caps Lock " + ("on" if state.value else "off"))
"""
"""Set Caps Lock with `IOHIDSetModifierLockState`, then print its state.

It runs in `/usr/bin/python3` of the Mac, from the Command Line Tools, as the
account of the SSH connection. On macOS 27.2.1, the text cursor of the focused
field then shows its Caps Lock bubble, as with the key, until Caps Lock turns
off.
"""


def secret_reference(document: dict, account: str) -> str:
    """The `password` reference of `account` in a machine file.

    :raises LookupError: when the machine file holds no password for it.
    """
    for entry in document.get("accounts", []):
        if entry.get("name") == account and entry.get("password"):
            return str(entry["password"])
    msg = (
        f"The machine file holds no password for {account}: name its keychain"
        " item with --secret keychain:SERVICE/ACCOUNT."
    )
    raise LookupError(msg)


class Session:
    """The session of one account on the Mac of a machine file."""

    def __init__(
        self, inventory: Path, machine: str, account: str, secret: str | None
    ) -> None:
        self.mac = first_login.Mac(inventory, machine)
        self.account = account
        self._secret = secret

    def password(self) -> str:
        """Read the password of the account from the keychain of the controller.

        :raises LookupError: when neither `--secret` nor the machine file names it.
        """
        reference = self._secret or secret_reference(self.mac.document, self.account)
        return SecretReference.parse(reference).reveal()

    def uid(self) -> str:
        """The user ID of the account on the Mac."""
        return self.mac.run(
            f"/usr/bin/id -u {shlex.quote(self.account)}"
        ).stdout.strip()

    def stop_cursor_service(self) -> None:
        """Stop each `CursorUIViewService` of the account.

        On macOS 27.2.1, the `CursorUIViewService` of an account outlives its
        logout, by any means, and serves its next session, where the text
        cursor shows no Caps Lock bubble. It ignores SIGTERM, so the tool sends
        SIGKILL, at each logout and before each login.
        """
        account = shlex.quote(self.account)
        for _ in range(10):
            left = self.mac.run(
                f"/usr/bin/pkill -9 -u {account} CursorUIViewService;"
                f" sleep 1; /usr/bin/pgrep -u {account} CursorUIViewService"
            )
            if not left.stdout.strip():
                return

    def connect(self) -> first_login.Viewer:
        """Log in to Screen Sharing as the account, and wait for the first update.

        :raises SystemExit: while another account holds the console, or when no
            update comes.
        """
        console = self.mac.console()
        if console not in {"", self.account}:
            msg = (
                f"{console} holds the console: Screen Sharing would give"
                f" {self.account} a virtual session."
            )
            raise SystemExit(msg)
        sock, width, height = first_login.login(
            self.mac.address, self.account, self.password()
        )
        viewer = first_login.Viewer(sock, width, height)
        viewer.start()
        if not viewer.first.wait(first_login.FIRST_UPDATE_SECONDS):
            viewer.close()
            msg = (
                "Screen Sharing sent no update of the screen in"
                f" {first_login.FIRST_UPDATE_SECONDS} s."
            )
            raise SystemExit(msg)
        return viewer


def log_in(session: Session) -> int:
    """Type the account and its password at the login window.

    `screensharingd` drops each key that a viewer sends before its first update
    request (macOS 27.2.1): the viewer sends that request as it starts, and the
    login waits for the update that answers it.
    """
    if session.mac.console() == session.account:
        print(f"{session.account} holds the console already.")
        return 0
    password = session.password()
    session.stop_cursor_service()
    viewer = session.connect()
    try:
        for attempt in (1, 2):
            first_login.type_at_login_window(viewer.send, session.account, password)
            if session.mac.wait_for_console(session.account, first_login.LOGIN_SECONDS):
                print(
                    f"{session.account} holds the console, after {attempt} typed login."
                )
                return 0
    finally:
        viewer.close()
    print(f"{session.account} did not get the console.", file=sys.stderr)
    return 1


def log_out(session: Session) -> int:
    """Log the account out, then stop the `CursorUIViewService` it leaves."""
    session.mac.run(f"sudo -n /bin/launchctl bootout gui/{session.uid()}")
    deadline = time.monotonic() + LOGOUT_SECONDS
    while session.mac.console() == session.account and time.monotonic() < deadline:
        time.sleep(3)
    session.stop_cursor_service()
    console = session.mac.console()
    print(f"console: {console or 'login window'}")
    return 1 if console == session.account else 0


def run_in_session(session: Session, argv: list[str]) -> int:
    """Run a command as the account, in the bootstrap of its GUI session.

    On macOS 27.2.1, `open` of a quarantined app waits on the prompt of its
    first launch. `CoreServicesUIAgent` shows that prompt after the XProtect
    check of the app, and logs `XProtect suppress first launch warning: false`
    under `GKQuarantineResolver`. syspolicyd logs nothing on that path. The app
    stays stopped, in the state `T` of `ps`, until someone answers, and `run`
    stops at the timeout of 300 seconds of its SSH call. A shot of the session
    does not show the prompt: see {func}`save_shot`.

    The command gets the home folder of the account with `sudo -H`. On macOS
    27.3.1, `sudo` keeps the `HOME` of the SSH user, and `open` gives the
    environment of its caller to the app. Without `-H`, Helium found no
    keychain in that home and showed `Keychain Not Found`.
    """
    result = session.mac.run(
        f"sudo -n /bin/launchctl asuser {session.uid()}"
        f" sudo -n -u {shlex.quote(session.account)} -H {shlex.join(argv)}"
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result.returncode


def set_caps_lock(session: Session, state: str) -> int:
    """Turn Caps Lock on or off: see {data}`CAPS_SCRIPT`."""
    result = session.mac.run(f"/usr/bin/python3 - {state}", input=CAPS_SCRIPT)
    print((result.stdout or result.stderr).strip())
    return result.returncode


def save_shot(session: Session, path: Path) -> int:
    """Save the screen as a PNG at half size.

    On macOS 27.2.1, the shots of the sessions of `guest` and `admin` accounts
    showed the desktop, the Dock and the menu bar. The connection wakes the
    display when it sleeps: at the login of the viewer, `powerd` logged `Display
    is asleep on activity tickle. Lets turn it on`.
    """
    viewer = session.connect()
    try:
        frame = viewer.snapshot(path)
    finally:
        viewer.close()
    print(f"{path}: {frame['updates']} updates")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--inventory", type=Path, required=True, help="the folder of the machine files"
    )
    parser.add_argument(
        "--secret",
        help="the keychain reference of the password, when the machine file holds none",
    )
    parser.add_argument("machine", help="the machine file, without .toml")
    parser.add_argument("account", help="the short name of the account")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="type the login at the login window")
    commands.add_parser("logout", help="log the account out")
    run = commands.add_parser("run", help="run a command in the session")
    run.add_argument("argv", nargs=argparse.REMAINDER)
    caps = commands.add_parser("caps", help="turn Caps Lock on or off")
    caps.add_argument("state", choices=("on", "off"))
    shot = commands.add_parser("shot", help="save the screen as a PNG at half size")
    shot.add_argument("path", type=Path)
    args = parser.parse_args()
    session = Session(args.inventory, args.machine, args.account, args.secret)
    if args.command == "login":
        return log_in(session)
    if args.command == "logout":
        return log_out(session)
    if args.command == "run":
        return run_in_session(session, args.argv)
    if args.command == "caps":
        return set_caps_lock(session, args.state)
    return save_shot(session, args.path)


if __name__ == "__main__":
    sys.exit(main())
