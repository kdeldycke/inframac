#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography"]
# ///
"""Test the first login of a new account on a Mac that inframac manages.

One run creates an account and applies its records with `inframac account add`.
It types a random password at the hidden prompt of that command, and never
prints it. So the account gets the user ID that inframac gives, one for which
launchd keeps no overrides: an account that `sysadminctl` creates takes the
lowest free user ID, and the overrides that launchd kept for it. On macOS
27.3.1, such an account started with the 367 overrides of a deleted account,
Siri AI among them. Then the run logs in to Screen
Sharing with Apple's Diffie-Hellman login, RFB security type 30, as a guest on
Windows or Linux does. While the session starts, it keeps a copy of the screen
over VNC and saves it as frames, and it reads the processes of the account over
SSH. Last, it pairs each failed lookup of a mach service in the log with that
service, and deletes the account with `inframac account remove`.

The run follows the session that macOS 27.2.1 gives the account:

- When the login window holds the console, the viewer gets the login window,
  and the run types the account and its password there.
- When another account holds the console, Screen Sharing creates a virtual
  session for the new account and logs it in by itself, with the credentials of
  the Screen Sharing login. The run types nothing.

On macOS 27.3.1, a first login once ended in a panic of the Secure Enclave,
`SEP Panic: :sks`, 11 seconds into the session of the new account. The viewer
got a black screen and no update. The Mac restarted and waited at its FileVault
screen for the unlock, then wrote a `panic-full` report in
`/Library/Logs/DiagnosticReports`.

Run it only against a Mac that its owner names as a test machine: a login at
the login window takes the console of the Mac. See *Tests on a Mac that
inframac manages* in `AGENTS.md`.

    uv run --script tools/first_login.py --inventory DIR MACHINE NAME
        [--role ROLE] [--enable-system LABEL]... [--disable-system LABEL]...
        [--enable-user LABEL]... [--write DOMAIN KEY TYPE VALUE]...
        [--save DOMAIN]... [--frames 15,45,90] [--relogin] [--mode auto|WxH]
        [--keep] [--out DIR]

`--role` sets the account role that `inframac account add` writes into the
machine file. Without it, the account gets the `guest` role.

`--enable-system` enables a daemon and loads it, `--disable-system` stops and
disables one, and `--enable-user` enables an agent in the `user` domain of the
account, which holds its overrides before its first login. `--write` runs
`defaults write` as the account before the login, and `--save` exports a domain
of the account before the login and after it. `--keep` keeps the account and
its session: a second run then tests a console that another account holds.
`--relogin` ends the session after the first login, as `inframac account lock`
does, then logs in again: the report times both logins from the log of Screen
Sharing, from the start of the login to the check-in of the agent of the
session, and counts the display gaps before it. `--mode` sets the display mode
of the session after the first login, with `MODE_SCRIPT`, then connects again:
`auto` takes one pixel per point at the size in points of the session. On
macOS 27.2.1, the display of a virtual session had one mode alone, 1728 x 1117
points at 3456 x 2234 pixels, so no smaller mode exists to choose. Each login
reports the sizes of the screen that the viewer got: a viewer that asks for the
pseudo-encodings of a new size, like TigerVNC, gets each change, and TigerVNC
got 3456 x 2234 for that session. The run writes its frames, its exports and
`report.json` to `--out`.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import itertools
import json
import plistlib
import re
import secrets
import socket
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import zlib
from datetime import datetime
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable

REPOSITORY = Path(__file__).resolve().parents[1]
"""The checkout whose inframac the run calls."""

ROLES = REPOSITORY / "inframac" / "data" / "roles.toml"
"""The roles of inframac: `--role` takes a role of the `account` axis."""

CONSOLE_USERS = "/usr/sbin/ioreg -n Root -d1 -a | /usr/bin/plutil -extract IOConsoleUsers xml1 -o - -"
"""Print the `IOConsoleUsers` array of the I/O registry, one session of the
WindowServer per entry."""

WATCHED = re.compile(
    r"Dock|Finder|SystemUIServer|ControlCenter|Setup Assistant|loginwindow"
)
"""The processes of a session that tell how far a first login went."""

LOOKUP_LINE = re.compile(
    r"^\S+ \S+ +\S+ +(?P<process>.+?)\[(?P<pid>\d+):\w+\] \[com\.apple\.xpc:connection\]"
    r" \[(?P<connection>0x[0-9a-f]+)\] (?P<message>.*)$"
)
"""A line of `log show --style compact` about an XPC connection."""

PASSWORD_LETTERS = string.ascii_lowercase + string.digits
"""The characters of a test password: a key of each needs no Shift."""

BACKSPACE, TAB, RETURN, END = 0xFF08, 0xFF09, 0xFF0D, 0xFF57
"""The X keysyms that the login needs."""

LOGIN_SECONDS = 60
"""How long a typed login may take to give the console to the account: a
first login took 30 to 40 seconds on macOS 27.2.1."""

INIT_SECONDS = 180
"""How long a read of the Screen Sharing login may wait: the init of a virtual
session comes once the session has logged the account in."""

DESKTOP_SIZE, EXTENDED_DESKTOP_SIZE = -223, -308
"""The pseudo-encodings of a new size of the screen."""

FIRST_UPDATE_SECONDS = 30
"""How long a new viewer waits for its first update of the screen."""

MODE_SCRIPT = r"""import CoreGraphics
import Foundation

let display = CGMainDisplayID()
let options = [kCGDisplayShowDuplicateLowResolutionModes as String: true] as CFDictionary
let modes = (CGDisplayCopyAllDisplayModes(display, options) as? [CGDisplayMode]) ?? []
guard let current = CGDisplayCopyDisplayMode(display) else { print("no display"); exit(1) }
func describe(_ mode: CGDisplayMode) -> String {
    "\(mode.width)x\(mode.height) points, \(mode.pixelWidth)x\(mode.pixelHeight) pixels"
}
print("display \(display), current: \(describe(current))")
for mode in modes where mode.isUsableForDesktopGUI() { print("mode: \(describe(mode))") }
let wanted = CommandLine.arguments.dropFirst().first ?? "list"
if wanted == "list" { exit(0) }
let size = wanted == "auto" ? [current.width, current.height] : wanted.split(separator: "x").compactMap { Int($0) }
let target = modes.first { $0.width == size[0] && $0.height == size[1] && $0.pixelWidth == size[0] }
guard let mode = target else { print("no mode of one pixel per point at \(size)"); exit(2) }
var config: CGDisplayConfigRef?
CGBeginDisplayConfiguration(&config)
CGConfigureDisplayWithDisplayMode(config, display, mode, nil)
print("set: \(describe(mode)), error \(CGCompleteDisplayConfiguration(config, .permanently).rawValue)")
"""
"""A Swift script that lists the display modes of the session it runs in, then
sets the mode of one pixel per point at the size its argument names: `auto`
takes the current size in points."""

QUIET_SECONDS = 10
"""How long the viewer waits for an update before it asks for the screen again."""


def console_account(users: str) -> str:
    """Read the account of the console from the plist of `CONSOLE_USERS`.

    The session with `kCGSSessionOnConsoleKey` holds the console. At the login
    window, that session has not finished a login, and the result is empty.

    After a switch to the login window by fast user switching, the account
    keeps the console until the switch completes. On macOS 27.2.1, three
    switches completed 52 to 70 seconds after the request, each 1.5 seconds
    after a wake of the display.

    The other sources of the console fail on macOS 27.2.1:

    - The `SessionInfo` of `show State:/Users/ConsoleUser` in `scutil` keeps the
      console on an account that fast user switching sent behind the login
      window, after the switch completes too.
    - The top-level `Name` of that key names the last account that logged in,
      in a virtual session too, and keeps it after that account is deleted.
    - `/dev/console` belongs to the last loginwindow that took it, the one of a
      virtual session too.
    """
    for session in plistlib.loads(users.encode()):
        if session.get("kCGSSessionOnConsoleKey"):
            if not session.get("kCGSessionLoginDoneKey"):
                return ""
            return str(session.get("kCGSSessionUserNameKey", ""))
    return ""


def failed_lookups(log: str) -> dict[str, dict[str, int]]:
    """Count, by process, each mach service that a lookup failed to find.

    `activating connection` names the service of a connection, and the
    `failed to do a bootstrap look-up` line of the same process and connection
    gives the error: 3 for a service that is off.
    """
    names: dict[tuple[str, str], str] = {}
    found: dict[str, dict[str, int]] = {}
    for line in log.splitlines():
        match = LOOKUP_LINE.match(line)
        if not match:
            continue
        key = (match["pid"], match["connection"])
        message = match["message"]
        if message.startswith("activating connection"):
            name = re.search(r"name=(\S+)", message)
            if name:
                names[key] = name.group(1)
        elif "failed to do a bootstrap look-up" in message:
            code = re.search(r"xpc_error=\[(\d+)", message)
            tag = f"{names.get(key, '?')} ({code.group(1) if code else '?'})"
            counts = found.setdefault(match["process"], {})
            counts[tag] = counts.get(tag, 0) + 1
    return found


class Mac:
    """The Mac of a machine file, over its SSH alias."""

    def __init__(self, inventory: Path, machine: str) -> None:
        self.document = tomllib.loads(
            (inventory / f"{machine}.toml").read_text(encoding="UTF-8")
        )
        """The machine file."""
        self.alias = str(self.document["host"])
        settings = subprocess.run(
            ["/usr/bin/ssh", "-G", self.alias],
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=True,
        ).stdout
        self.address = next(
            line.split(" ", 1)[1]
            for line in settings.splitlines()
            if line.startswith("hostname ")
        )

    def run(
        self, command: str, input: str | None = None, timeout: int = 300
    ) -> subprocess.CompletedProcess[str]:
        """Run a shell command on the Mac, from the root folder."""
        return subprocess.run(
            ["/usr/bin/ssh", "-o", "BatchMode=yes", self.alias, "cd /; " + command],
            input=input,
            capture_output=True,
            text=True,
            encoding="UTF-8",
            timeout=timeout,
            check=False,
        )

    def console(self) -> str:
        """The account that holds the console, or an empty string at the login window."""
        return console_account(self.run(CONSOLE_USERS, timeout=60).stdout)

    def wait_for_console(self, account: str, seconds: int) -> bool:
        """Wait until `account` holds the console, for `seconds` at most."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.console() == account:
                return True
            time.sleep(3)
        return False


def receive(sock: socket.socket, size: int) -> bytes:
    """Read exactly `size` bytes."""
    chunks, left = [], size
    while left:
        chunk = sock.recv(min(left, 1 << 20))
        if not chunk:
            msg = f"the connection closed with {left} bytes left"
            raise ConnectionError(msg)
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


def login(address: str, account: str, password: str) -> tuple[socket.socket, int, int]:
    """Log in to Screen Sharing with Apple's Diffie-Hellman login, as TigerVNC
    does: an AES-128-ECB key from the MD5 of the shared secret, and a block of
    128 bytes with the account at 0 and the password at 64, each ending in NUL.

    For a virtual session, the server sends its init only once the session has
    logged the account in: from 25 seconds to more than a minute for a first
    login on macOS 27.2.1. Each read waits up to {data}`INIT_SECONDS`.
    """
    # A dependency of this script alone, from its inline metadata.
    from cryptography.hazmat.primitives.ciphers import (  # ty: ignore[import-not-found]
        Cipher,
        algorithms,
        modes,
    )

    sock = socket.create_connection((address, 5900), timeout=INIT_SECONDS)
    receive(sock, 12)
    sock.sendall(b"RFB 003.008\n")
    types = list(receive(sock, receive(sock, 1)[0]))
    if 30 not in types:
        msg = f"no security type 30 among {types}"
        raise RuntimeError(msg)
    sock.sendall(bytes([30]))
    generator, length = struct.unpack(">HH", receive(sock, 4))
    prime = int.from_bytes(receive(sock, length), "big")
    theirs = int.from_bytes(receive(sock, length), "big")
    private = int.from_bytes(secrets.token_bytes(length), "big")
    key = hashlib.md5(pow(theirs, private, prime).to_bytes(length, "big")).digest()
    block = bytearray(secrets.token_bytes(128))
    block[: len(account) + 1] = account.encode() + b"\0"
    block[64 : 64 + len(password) + 1] = password.encode() + b"\0"
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    ours = pow(generator, private, prime)
    sock.sendall(
        encryptor.update(bytes(block))
        + encryptor.finalize()
        + ours.to_bytes(length, "big")
    )
    if struct.unpack(">I", receive(sock, 4))[0]:
        (size,) = struct.unpack(">I", receive(sock, 4))
        msg = f"login refused: {receive(sock, size).decode(errors='replace')}"
        raise RuntimeError(msg)
    sock.sendall(b"\x01")
    width, height = struct.unpack(">HH", receive(sock, 4))
    receive(sock, 16)
    receive(sock, struct.unpack(">I", receive(sock, 4))[0])
    # 32 bits per pixel, little-endian, red at bit 16: B, G, R and a pad byte.
    sock.sendall(
        struct.pack(">Bxxx", 0)
        + struct.pack(">BBBBHHHBBBxxx", 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
    )
    # Raw, then the pseudo-encodings by which the server tells a new size of the
    # screen, which TigerVNC asks for too.
    sock.sendall(
        struct.pack(">BxH", 2, 3)
        + struct.pack(">iii", 0, DESKTOP_SIZE, EXTENDED_DESKTOP_SIZE)
    )
    return sock, width, height


def write_png(screen: bytes, width: int, height: int, path: Path) -> None:
    """Write a screen of B, G, R and pad bytes as a PNG at half size."""
    half_width, half_height = width // 2, height // 2
    rows = []
    for y in range(0, half_height * 2, 2):
        line = screen[y * width * 4 : (y + 1) * width * 4]
        rgb = bytearray(half_width * 3)
        rgb[0::3] = line[2::8][:half_width]
        rgb[1::3] = line[1::8][:half_width]
        rgb[2::3] = line[0::8][:half_width]
        rows.append(b"\0" + bytes(rgb))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", half_width, half_height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        + chunk(b"IEND", b"")
    )


class Viewer:
    """A viewer that keeps one update request open, as a real viewer does, and
    applies each update of the Raw encoding to its copy of the screen.

    In a virtual session, macOS 27.2.1 sends an update only when the screen
    changes: a request for the whole screen of a still desktop got no answer
    for more than a minute. A frame is therefore a snapshot of the copy, with
    the age of its last update.

    The agent of a new virtual session can also reject the first message of
    `screensharingd` during its check-in: `rejecting message id … - not the
    registered screensharingd`. No capture starts then, and the viewer gets no
    update at all.

    When a login at the console switches the session, the open request gets no
    answer, though the capture starts again in the new session. So after
    `QUIET_SECONDS` with no update, the viewer asks for the whole screen again.
    """

    def __init__(self, sock: socket.socket, width: int, height: int) -> None:
        self.sock, self.width, self.height = sock, width, height
        self.screen = bytearray(width * height * 4)
        self.updates = 0
        self.last_update: float | None = None
        self.first = threading.Event()
        self.started = time.monotonic()
        self.sizes: list[tuple[float, int, int]] = [(0.0, width, height)]
        """The size of the screen when the viewer started, then at each change."""
        self.error: Exception | None = None
        self._closing = False
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._reader = threading.Thread(target=self._read, daemon=True)

    def send(self, data: bytes) -> None:
        """Send one message, whole: the reader sends its requests at any time."""
        with self._send_lock:
            self.sock.sendall(data)

    def start(self) -> None:
        self.sock.settimeout(None)
        self._reader.start()

    def close(self) -> None:
        self._closing = True
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()
        self._reader.join(timeout=10)

    def snapshot(self, path: Path) -> dict:
        """Save the copy of the screen, and say how many updates made it and how
        old the last one is, in seconds."""
        with self._lock:
            screen = bytes(self.screen)
            updates, last = self.updates, self.last_update
            width, height = self.width, self.height
        write_png(screen, width, height, path)
        age = round(time.monotonic() - last, 1) if last is not None else None
        return {"updates": updates, "age": age, "size": f"{width}x{height}"}

    def _request(self, incremental: bool) -> None:
        self.send(
            struct.pack(">BBHHHH", 3, int(incremental), 0, 0, self.width, self.height)
        )

    def _read(self) -> None:
        try:
            self._request(incremental=False)
            while True:
                self.sock.settimeout(QUIET_SECONDS)
                try:
                    kind = receive(self.sock, 1)[0]
                except TimeoutError:
                    self._request(incremental=False)
                    continue
                self.sock.settimeout(None)
                if kind == 0:
                    receive(self.sock, 1)
                    count = struct.unpack(">H", receive(self.sock, 2))[0]
                    for _ in range(count):
                        self._rectangle()
                    if count:
                        with self._lock:
                            self.updates += 1
                            self.last_update = time.monotonic()
                        self.first.set()
                    time.sleep(0.1)
                    self._request(incremental=True)
                elif kind == 1:
                    receive(self.sock, 1)
                    receive(
                        self.sock, struct.unpack(">HH", receive(self.sock, 4))[1] * 6
                    )
                elif kind == 3:
                    receive(self.sock, 3)
                    receive(self.sock, struct.unpack(">I", receive(self.sock, 4))[0])
                elif kind != 2:
                    msg = f"server message {kind}"
                    raise RuntimeError(msg)
        except (OSError, RuntimeError) as ex:
            if not self._closing:
                self.error = ex

    def _rectangle(self) -> None:
        x, y, w, h, encoding = struct.unpack(">HHHHi", receive(self.sock, 12))
        if encoding in {DESKTOP_SIZE, EXTENDED_DESKTOP_SIZE}:
            if encoding == EXTENDED_DESKTOP_SIZE:
                screens = receive(self.sock, 4)[0]
                receive(self.sock, 16 * screens)
            with self._lock:
                self.width, self.height = w, h
                self.screen = bytearray(w * h * 4)
                self.sizes.append((round(time.monotonic() - self.started, 1), w, h))
            return
        if encoding != 0:
            msg = f"encoding {encoding}"
            raise RuntimeError(msg)
        data = receive(self.sock, w * h * 4)
        with self._lock:
            for row in range(h):
                start = ((y + row) * self.width + x) * 4
                self.screen[start : start + w * 4] = data[
                    row * w * 4 : (row + 1) * w * 4
                ]


def press(send: Callable[[bytes], None], keysym: int) -> None:
    """Press and release one key."""
    send(struct.pack(">BBxxI", 4, 1, keysym) + struct.pack(">BBxxI", 4, 0, keysym))
    time.sleep(0.04)


def type_at_login_window(
    send: Callable[[bytes], None], account: str, password: str
) -> None:
    """Clear both fields, then type the account, Tab, the password and Return.

    On macOS 27.2.1, the login window keeps the text of a failed attempt, and a
    click over VNC moves no focus there. The keyboard clears the field that has
    the focus, goes to the other one with Tab, and clears it too. In a fresh
    login window, the focus is then in the password field, and Return with an
    empty account field moves it to the account field.

    After a failed attempt, the focus starts in the password field, and that
    Return moves it from the account field to the password field instead. The
    account then goes into the password field, Tab goes to the arrow button,
    and the last Return submits an empty account, which puts the focus in the
    account field. A second run of this sequence logs in from there.
    """
    for _ in range(60):
        press(send, BACKSPACE)
    press(send, TAB)
    press(send, END)
    for _ in range(60):
        press(send, BACKSPACE)
    press(send, RETURN)
    time.sleep(1)
    for char in account:
        press(send, ord(char))
    press(send, TAB)
    time.sleep(0.5)
    for char in password:
        press(send, ord(char))
    press(send, RETURN)


def watch(mac: Mac, account: str, stop: threading.Event, timeline: list) -> None:
    """Read the account of the console and the session processes every 10 seconds."""
    start = time.monotonic()
    while not stop.is_set():
        console = mac.console()
        lines = mac.run(f"ps -U {account} -o comm=", timeout=60).stdout.splitlines()
        seen = sorted({Path(line).name for line in lines if WATCHED.search(line)})
        timeline.append((
            round(time.monotonic() - start),
            console or "login window",
            seen,
        ))
        stop.wait(10)


def log_in(
    mac: Mac, account: str, password: str, prefix: Path, frames_at: list[int]
) -> dict:
    """Log in to Screen Sharing as `account`, then save frames of its session.

    :param prefix: the start of the path of each frame, like `out/t`.
    :return: the console before the login, the session that the login got, the
        time on the Mac when the login started, the frames and the errors met.
    """
    console = mac.console()
    virtual = bool(console) and console != account
    result: dict = {
        "console": console or "login window",
        "session": "virtual" if virtual else "console",
        "started": mac.run("date '+%Y-%m-%d %H:%M:%S'").stdout.strip(),
    }
    frames: list[dict] = []
    viewer = None
    try:
        sock, width, height = login(mac.address, account, password)
        viewer = Viewer(sock, width, height)
        viewer.start()
        if not viewer.first.wait(FIRST_UPDATE_SECONDS):
            # A new virtual session can start no capture: see `Viewer`.
            result["reconnected"] = f"no update in {FIRST_UPDATE_SECONDS} s"
            viewer.close()
            sock, width, height = login(mac.address, account, password)
            viewer = Viewer(sock, width, height)
            viewer.start()
            viewer.first.wait(FIRST_UPDATE_SECONDS)
        frames.append({"at": 0, **viewer.snapshot(Path(f"{prefix}000.png"))})
        if not virtual:
            for attempt in (1, 2):
                type_at_login_window(viewer.send, account, password)
                result["typed logins"] = attempt
                if mac.wait_for_console(account, LOGIN_SECONDS):
                    break
        start = time.monotonic()
        for at in frames_at:
            time.sleep(max(0, at - (time.monotonic() - start)))
            frames.append({"at": at, **viewer.snapshot(Path(f"{prefix}{at:03d}.png"))})
        result["sizes"] = list(viewer.sizes)
    except (OSError, RuntimeError) as ex:
        result["vnc error"] = repr(ex)
    finally:
        if viewer:
            viewer.close()
            if viewer.error:
                result["viewer error"] = repr(viewer.error)
    result["frames"] = frames
    return result


def set_mode(mac: Mac, account: str, uid: str, mode: str) -> list[str]:
    """Set the display mode of the session of `account` with {data}`MODE_SCRIPT`.

    :return: what the script printed.
    """
    script = "/private/tmp/inframac-mode.swift"
    mac.run(f"cat > {script}", input=MODE_SCRIPT)
    ran = mac.run(
        f"sudo -n launchctl asuser {uid} sudo -n -u {account} -H"
        f" /usr/bin/swift {script} {mode}",
        timeout=600,
    )
    return (ran.stdout + ran.stderr).strip().splitlines()


def log_out(mac: Mac, account: str, uid: str) -> bool:
    """End the session of `account` as `inframac account lock` does, by stopping
    each process of the account, then wait until its `gui` domain is gone.

    launchd starts some processes of the account again in its `user` domain,
    so a process of the account can outlive the session.

    :return: whether the session ended within 2 minutes.
    """
    mac.run(f"sudo -n /usr/bin/pkill -u {account}")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if mac.run(
            f"sudo -n /bin/launchctl print gui/{uid} >/dev/null 2>&1"
        ).returncode:
            return True
        time.sleep(3)
    return False


def check_ins(log: str, uid: str, starts: list[str]) -> list[dict]:
    """Time each login from the log of Screen Sharing.

    Screen Sharing waits for the agent of the session of the account to check in
    before it can read the screen: the line `SSDaemon_Checkin` with the user ID
    of the account and `loginwindow 0`. On macOS 27.2.1, each login in a
    virtual session, the first one or a later one, checked in 107 seconds after
    its start, after a gap of about a minute once the agent of its login window
    had quit: Screen Sharing logged `unable to get width and height of
    display`, and sent a screen layout that TigerVNC refused with *Attempted to
    configure an invalid screen layout*. A login at the console checked in
    after 50 seconds, with no gap.

    :param log: the log of `screensharingd`, from `log show --style compact`.
    :param starts: the time on the Mac when each login started.
    :return: for each login, the seconds until the agent checked in, and the
        display gaps before then.
    """
    events = []
    for line in log.splitlines():
        try:
            when = datetime.strptime(line[:23], "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            continue
        if f"effectiveUID {uid} " in line and "loginwindow 0" in line:
            events.append((when, "agent"))
        elif "unable to get width and height of display" in line:
            events.append((when, "gap"))
    bounds = [datetime.strptime(start, "%Y-%m-%d %H:%M:%S") for start in starts]
    timings = []
    for begin, end in itertools.pairwise([*bounds, datetime.max]):
        inside = [(when, kind) for when, kind in events if begin <= when < end]
        agent = next((when for when, kind in inside if kind == "agent"), None)
        timings.append({
            "agent after": None
            if agent is None
            else round((agent - begin).total_seconds()),
            "display gaps": sum(
                kind == "gap" and (agent is None or when < agent)
                for when, kind in inside
            ),
        })
    return timings


def account_roles(text: str) -> list[str]:
    """The roles of the `account` axis in `text`, the content of a roles file."""
    return [
        name for name, role in tomllib.loads(text).items() if role["axis"] == "account"
    ]


def account_add(machine: str, account: str, role: str | None) -> list[str]:
    """The arguments of `inframac account add` that apply the records of `account`.

    With `role` at `None`, `account add` gives the account its default role.
    """
    return ["account", "add", machine, account, *(["--role", role] if role else [])]


def run_with_password(
    argv: list[str], password: str
) -> subprocess.CompletedProcess[str]:
    """Run `argv`, and type `password` at its two hidden prompts.

    `getpass` reads the terminal before stdin, so a command started from a
    terminal would wait there for the person. The command gets a session of its
    own, which has no terminal, and reads the password from stdin.
    """
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=False,
        input=f"{password}\n{password}\n",
        start_new_session=True,
    )


def remove_account(
    inframac: list[str], machine: str, account: str
) -> subprocess.CompletedProcess[str]:
    """Run `inframac account remove`, which also deletes the block of `account`."""
    return subprocess.run(
        [*inframac, "account", "remove", machine, account, "--yes"],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=False,
        stdin=subprocess.DEVNULL,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--inventory", type=Path, required=True, help="the folder of the machine files"
    )
    parser.add_argument("machine", help="the machine file, without .toml")
    parser.add_argument("account", help="the short name of the new account")
    parser.add_argument(
        "--role",
        choices=account_roles(ROLES.read_text(encoding="UTF-8")),
        help="the account role: guest when left out",
    )
    parser.add_argument("--enable-system", action="append", default=[], metavar="LABEL")
    parser.add_argument(
        "--disable-system", action="append", default=[], metavar="LABEL"
    )
    parser.add_argument("--enable-user", action="append", default=[], metavar="LABEL")
    parser.add_argument(
        "--write",
        nargs=4,
        action="append",
        default=[],
        metavar=("DOMAIN", "KEY", "TYPE", "VALUE"),
    )
    parser.add_argument("--save", action="append", default=[], metavar="DOMAIN")
    parser.add_argument(
        "--frames", default="15,45,90", help="seconds after the login, comma-separated"
    )
    parser.add_argument(
        "--relogin",
        action="store_true",
        help="end the session after the first login, then time a second login",
    )
    parser.add_argument(
        "--mode",
        help="after the first login, set the display mode of the session, then connect again",
    )
    parser.add_argument(
        "--keep", action="store_true", help="keep the account and its session"
    )
    parser.add_argument("--out", type=Path, help="where the frames and the report go")
    args = parser.parse_args()
    mac = Mac(args.inventory, args.machine)
    account = args.account
    out = args.out or Path(tempfile.gettempdir()) / "first-login" / account
    out.mkdir(parents=True, exist_ok=True)
    inframac = [
        "uv",
        "run",
        "--frozen",
        "--directory",
        str(REPOSITORY),
        "inframac",
        "--inventory",
        str(args.inventory),
    ]
    report: dict = {"account": account}
    if mac.run(f"id -u {account}").stdout.strip():
        print(f"{account} already exists: pick a new name.", file=sys.stderr)
        return 1
    password = "".join(secrets.choice(PASSWORD_LETTERS) for _ in range(20))
    added = run_with_password(
        [*inframac, *account_add(args.machine, account, args.role)], password
    )
    report["account add"] = added.stderr.strip().splitlines()[-1:]
    uid = mac.run(f"id -u {account}").stdout.strip()
    if not uid:
        print(added.stderr[-500:], file=sys.stderr)
        # `account add` writes the block of the account before it creates it.
        if not args.keep:
            remove_account(inframac, args.machine, account)
        return 1
    for label in args.disable_system:
        mac.run(
            f"sudo -n launchctl bootout system/{label}; sudo -n launchctl disable system/{label}"
        )
    for label in args.enable_system:
        mac.run(
            f"sudo -n launchctl enable system/{label}; "
            f"sudo -n launchctl bootstrap system /System/Library/LaunchDaemons/{label}.plist"
        )
    for label in args.enable_user:
        mac.run(f"sudo -n launchctl enable user/{uid}/{label}")
    for domain, key, kind, value in args.write:
        mac.run(
            f"sudo -n -u {account} -H /usr/bin/defaults write {domain} {key} -{kind} {value}"
        )
    for domain in args.save:
        exported = mac.run(
            f"sudo -n -u {account} -H /usr/bin/defaults export {domain} -"
        )
        (out / f"{domain}.before.plist").write_text(exported.stdout, encoding="UTF-8")
    since = mac.run("date '+%Y-%m-%d %H:%M:%S'").stdout.strip()
    stop, timeline = threading.Event(), []
    watcher = threading.Thread(
        target=watch, args=(mac, account, stop, timeline), daemon=True
    )
    watcher.start()
    frames_at = [int(value) for value in args.frames.split(",")]
    logins = [log_in(mac, account, password, out / "t", frames_at)]
    if args.mode:
        report["mode"] = set_mode(mac, account, uid, args.mode)
        logins.append(log_in(mac, account, password, out / "m", frames_at))
    if args.relogin:
        report["logged out"] = log_out(mac, account, uid)
        logins.append(log_in(mac, account, password, out / "r", frames_at))
    report["logins"] = logins
    stop.set()
    watcher.join(timeout=70)
    report["timeline"] = timeline
    for domain in args.save:
        exported = mac.run(
            f"sudo -n -u {account} -H /usr/bin/defaults export {domain} -"
        )
        (out / f"{domain}.after.plist").write_text(exported.stdout, encoding="UTF-8")
    log = mac.run(
        f"/usr/bin/log show --start '{since}' --style compact --predicate "
        '\'eventMessage CONTAINS "bootstrap look-up" OR eventMessage CONTAINS "activating connection"\'',
        timeout=600,
    ).stdout
    report["failed lookups"] = failed_lookups(log)
    sharing = mac.run(
        f"/usr/bin/log show --start '{since}' --style compact --predicate "
        '\'process == "screensharingd" AND (eventMessage CONTAINS "SSDaemon_Checkin"'
        ' OR eventMessage CONTAINS "unable to get width")\'',
        timeout=600,
    ).stdout
    starts = [entry["started"] for entry in logins]
    for entry, timing in zip(logins, check_ins(sharing, uid, starts), strict=True):
        entry.update(timing)
    disabled = mac.run(
        f"sudo -n launchctl print-disabled system; sudo -n launchctl print-disabled user/{uid}"
    ).stdout
    off = set(re.findall(r'"([^"]+)" => disabled', disabled))
    report["failed and off"] = sorted({
        tag.rsplit(" (", 1)[0]
        for counts in report["failed lookups"].values()
        for tag in counts
        if tag.rsplit(" (", 1)[0] in off
    })
    if not args.keep:
        removed = remove_account(inframac, args.machine, account)
        report["account remove"] = removed.stderr.strip().splitlines()[-2:]
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="UTF-8")
    for key in (
        "account add",
        "mode",
        "logged out",
        "failed and off",
        "account remove",
    ):
        if key in report:
            print(f"{key}: {report[key]}")
    for number, entry in enumerate(logins, 1):
        shown = {key: value for key, value in entry.items() if key != "frames"}
        print(f"login {number}: {shown}")
        print(
            "  frames:",
            ", ".join(
                f"{frame['at']} s ({frame['updates']} updates, last {frame['age']} s ago)"
                for frame in entry["frames"]
            ),
        )
    print(
        "timeline:",
        " | ".join(f"{at}s {owner}: {','.join(seen)}" for at, owner, seen in timeline),
    )
    print(f"frames and report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
