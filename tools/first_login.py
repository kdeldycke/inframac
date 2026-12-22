#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography"]
# ///
"""Test the first login of a new account on a Mac that inframac manages.

One run creates an account with a random password, which it never prints, and
applies its records with `inframac account add`. Then it logs in to Screen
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

Run it only against a Mac that its owner names as a test machine: a login at
the login window takes the console of the Mac. See *Tests on a Mac that
inframac manages* in `AGENTS.md`.

    uv run --script tools/first_login.py --inventory DIR MACHINE NAME
        [--enable-system LABEL]... [--disable-system LABEL]...
        [--enable-user LABEL]... [--write DOMAIN KEY TYPE VALUE]...
        [--save DOMAIN]... [--frames 15,45,90] [--keep] [--out DIR]

`--enable-system` enables a daemon and loads it, `--disable-system` stops and
disables one, and `--enable-user` enables an agent in the `user` domain of the
account, which holds its overrides before its first login. `--write` runs
`defaults write` as the account before the login, and `--save` exports a domain
of the account before the login and after it. `--keep` keeps the account and
its session: a second run then tests a console that another account holds. The
run writes its frames, its exports and `report.json` to `--out`.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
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
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable

REPOSITORY = Path(__file__).resolve().parents[1]
"""The checkout whose inframac the run calls."""

SESSION_BLOCK = re.compile(
    r"^\s+\d+ : <dictionary> \{$(.*?)^\s+\}$", re.MULTILINE | re.DOTALL
)
"""A session in the `SessionInfo` array of `State:/Users/ConsoleUser`."""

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

QUIET_SECONDS = 10
"""How long the viewer waits for an update before it asks for the screen again."""


def console_account(shown: str) -> str:
    """Read the account of the console from `show State:/Users/ConsoleUser`.

    On macOS 27.2.1, the top-level `Name` names the last account that logged
    in, in a virtual session too, and keeps it after that account is deleted.
    `/dev/console` cannot tell it either: the loginwindow of a virtual session
    also takes that device. The session with `kCGSSessionOnConsoleKey : TRUE`
    holds the console. At the login window, it has not finished a login, and
    the result is empty.
    """
    for block in SESSION_BLOCK.findall(shown):
        keys = dict(re.findall(r"^\s+(\w+) : (.*)$", block, re.MULTILINE))
        if keys.get("kCGSSessionOnConsoleKey") == "TRUE":
            if keys.get("kCGSessionLoginDoneKey") != "TRUE":
                return ""
            return keys.get("kCGSSessionUserNameKey", "")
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
        document = tomllib.loads(
            (inventory / f"{machine}.toml").read_text(encoding="UTF-8")
        )
        self.alias = str(document["host"])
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
        return console_account(
            self.run(
                "echo 'show State:/Users/ConsoleUser' | /usr/sbin/scutil", timeout=60
            ).stdout
        )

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
    logged the account in: about 25 seconds for a first login.
    """
    # A dependency of this script alone, from its inline metadata.
    from cryptography.hazmat.primitives.ciphers import (  # ty: ignore[import-not-found]
        Cipher,
        algorithms,
        modes,
    )

    sock = socket.create_connection((address, 5900), timeout=60)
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
    sock.sendall(struct.pack(">BxHi", 2, 1, 0))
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
        write_png(screen, self.width, self.height, path)
        age = round(time.monotonic() - last, 1) if last is not None else None
        return {"updates": updates, "age": age}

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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--inventory", type=Path, required=True, help="the folder of the machine files"
    )
    parser.add_argument("machine", help="the machine file, without .toml")
    parser.add_argument("account", help="the short name of the new account")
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
    password = "".join(secrets.choice(PASSWORD_LETTERS) for _ in range(20))
    made = mac.run(
        f"sudo -n /usr/sbin/sysadminctl -addUser {account} -password -",
        input=password + "\n",
    )
    if made.returncode:
        print(made.stderr[-500:], file=sys.stderr)
        return 1
    added = subprocess.run(
        [*inframac, "account", "add", args.machine, account],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=False,
        stdin=subprocess.DEVNULL,
    )
    report["account add"] = added.stderr.strip().splitlines()[-1:]
    uid = mac.run(f"id -u {account}").stdout.strip()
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
    console = mac.console()
    virtual = bool(console) and console != account
    report["console"] = console or "login window"
    report["session"] = "virtual" if virtual else "console"
    since = mac.run("date '+%Y-%m-%d %H:%M:%S'").stdout.strip()
    stop, timeline = threading.Event(), []
    watcher = threading.Thread(
        target=watch, args=(mac, account, stop, timeline), daemon=True
    )
    watcher.start()
    frames: list[dict] = []
    viewer = None
    try:
        sock, width, height = login(mac.address, account, password)
        viewer = Viewer(sock, width, height)
        viewer.start()
        if not viewer.first.wait(30):
            # A new virtual session can start no capture: see `Viewer`.
            report["reconnected"] = "no update in 30 s"
            viewer.close()
            sock, width, height = login(mac.address, account, password)
            viewer = Viewer(sock, width, height)
            viewer.start()
            viewer.first.wait(30)
        frames.append({"at": 0, **viewer.snapshot(out / "t000.png")})
        if not virtual:
            for attempt in (1, 2):
                type_at_login_window(viewer.send, account, password)
                report["typed logins"] = attempt
                if mac.wait_for_console(account, LOGIN_SECONDS):
                    break
        start = time.monotonic()
        for at in (int(value) for value in args.frames.split(",")):
            time.sleep(max(0, at - (time.monotonic() - start)))
            frames.append({"at": at, **viewer.snapshot(out / f"t{at:03d}.png")})
    except (OSError, RuntimeError) as ex:
        report["vnc error"] = repr(ex)
    finally:
        if viewer:
            viewer.close()
            if viewer.error:
                report["viewer error"] = repr(viewer.error)
    report["frames"] = frames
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
        removed = subprocess.run(
            [*inframac, "account", "remove", args.machine, account, "--yes"],
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=False,
            stdin=subprocess.DEVNULL,
        )
        report["account remove"] = removed.stderr.strip().splitlines()[-2:]
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="UTF-8")
    for key in (
        "account add",
        "session",
        "console",
        "reconnected",
        "typed logins",
        "vnc error",
        "viewer error",
        "failed and off",
        "account remove",
    ):
        if key in report:
            print(f"{key}: {report[key]}")
    print(
        "frames:",
        ", ".join(
            f"t{frame['at']:03d} ({frame['updates']} updates, last {frame['age']} s ago)"
            for frame in frames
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
