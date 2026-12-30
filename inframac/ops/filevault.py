"""FileVault: restart a machine, unlock its volume over SSH, and its accounts.

macOS 26 and later run an `sshd` before FileVault unlocks the volume (see
`man apple_ssh_and_filevault`). A password login there unlocks it, then the Mac
drops the session without closing it, and goes on to start. That `sshd` has its
own host key and takes no SSH key, so it has an SSH alias of its own, which the
`unlock` table of the inventory names:

```{code-block} toml
[unlock]
host = "lab-unlock"
password = "keychain:lab-admin"
```

The alias turns public keys off and pins the host key of that `sshd` under a
`HostKeyAlias`. inframac adds a short keepalive, so that `ssh` returns once
the Mac drops the session.

A report on a Mac with macOS 27.0.1 found the public host keys in
`/System/Volumes/Preboot/{UUID}/var/db/sshd/` identical to those of
`/etc/ssh`, from the files on disk. A tool of 2026 says that the `sshd`
before the unlock presents the host key of the running system, from tests on
macOS 26. No test on a Mac of the inventory compared the two keys: the
`{todo}` of the `unlock` table, on the configuration page, names that test.

On macOS 27.3.1, the manual page of `fdesetup` says that
`fdesetup enable -defer {file}` turns FileVault on only after an account logs
in or out, so that the command itself asks for no password: the account types
it at that logout or login. `fdesetup` then writes the recovery key to the
file, owned by root with mode 600, in a folder that must exist. When a file
that root does not own, a link or a file with an immutable flag is already at
that path, the turn-on fails with exit status 38. `fdesetup showdeferralinfo`
shows the deferral, and `fdesetup disable` removes it, even with FileVault off.

A setup playbook of 2020 creates the keychain of an institutional recovery key
with `security create-filevaultmaster-keychain`, then writes its certificate to
a file with `security export -k {keychain} -t certs -o {file}`. Its guide puts
the certificate alone on each Mac, and keeps the keychain, which holds the
private key, off the Mac. On macOS 27.3.1, the help of `security` says that
`create-filevaultmaster-keychain` creates a keychain that holds a key pair for
the recovery of FileVault, in `~/Library/Keychains/` by default, with a key of
2048 bits unless `-s` asks for 1024 or 4096. It asks for the password of the
keychain when `-p` does not give it. The help of `security export` gives
`openssl` as the default format of a single item, and offers `-f x509`: no
test checked which one writes a DER file.

The manual page of `fdesetup` of that version says that
`fdesetup enable -certificate {file}` takes the certificate as a DER file, and
creates `FileVaultMaster.keychain` from it. With `-keychain`, `fdesetup` reads
the certificate from `/Library/Keychains/FileVaultMaster.keychain`. The
certificate must be self-signed, with the common name *FileVault Recovery Key*.
`fdesetup enable` still returns a personal recovery key, unless
`-norecoverykey` is given. A guide of 2023 says that Apple no longer recommends
institutional recovery keys.

On macOS 27.3.1, the manual page of `fdesetup` says that
`fdesetup changerecovery -personal` makes a new personal recovery key and
removes the old one. With `-inputplist`, it reads the name and the password of
an account from a property list on its standard input, in the keys `Username`
and `Password`. Its exit status 11 means an authentication error. A report on
macOS 14.0 shows an account that logs in with a smart card.
`fdesetup changerecovery -personal` refused its PIN with exit status 11,
`Error: User could not be authenticated.` and
`Error: Unable to unlock or authenticate to FileVault.`, and took its password.
A report of May 2025 that names no version of macOS gives the same first error
for a smart card.

On macOS 27.3.1, the manual page of `fdesetup` says that `-outputplist` writes
the recovery key to the standard output, in a property list, with other facts
of the system. A script of 2026 passes it to `fdesetup enable` and to
`fdesetup changerecovery -personal`, and reads the key from the `RecoveryKey`
entry of that list, a name that the binary of `fdesetup` carries. The script
sends the output to a file, and says that the questions of `fdesetup` still
show in the terminal.

The same script says that on APFS, `fdesetup enable` needs no restart:
FileVault encrypts the disk in the background, and `fdesetup status` shows the
progress. On macOS 27.3.1, the manual page says that `-forcerestart` works on
CoreStorage volumes only, and the binary carries the line
`Encryption in progress: Percent completed = %s`.
"""

from __future__ import annotations

import logging
import re
import socket
import subprocess
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, ClassVar, Final

from click_extra import format_cli_prompt, run_cli

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..secrets import askpass_program
from ..transport.base import TransportError
from ..transport.ssh import SSH

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable

    from ..engine.plan import Outcome, Scope
    from ..inventory import Machine
    from ..transport.base import Target


SHUTDOWN: Final = "/sbin/shutdown"

PROBE_TIMEOUT: Final = 15.0
"""Seconds for one probe of a machine, connection included."""

UNLOCK_TIMEOUT: Final = 60.0
"""Seconds for the unlock login: the keepalive ends it once the Mac drops it."""

UNLOCK_OPTIONS: Final = (
    "-o",
    "ControlPath=none",
    "-o",
    "ServerAliveInterval=5",
    "-o",
    "ServerAliveCountMax=2",
    "-o",
    "NumberOfPasswordPrompts=1",
    "-o",
    "BatchMode=no",
)
"""Options of the unlock login: no shared connection, a short keepalive, and one
password try, so that a wrong password never locks the account."""


class State(StrEnum):
    """Where a machine stands, seen from the controller."""

    RUNNING = "running"
    """macOS runs: the `sshd` of the system takes the SSH key."""

    LOCKED = "locked"
    """The `sshd` before the unlock answers: FileVault waits for a password."""

    DOWN = "down"
    """No `sshd` answers."""


@dataclass(frozen=True)
class Timeouts:
    """How long each wait of a restart lasts, in seconds."""

    stop: float = 180.0
    """For macOS to stop after the restart command."""

    locked: float = 600.0
    """For the `sshd` before the unlock to answer."""

    running: float = 600.0
    """For macOS to start after the unlock."""

    interval: float = 5.0
    """Between two probes."""


METHODS_RE: Final = re.compile(r"Permission denied \(([^)]*)\)")
"""The refusal of `sshd`, with the methods of authentication it takes."""


def _ssh(host: str, *options: str) -> subprocess.CompletedProcess[str] | None:
    """Run `/usr/bin/true` on `host` with a connection of its own.

    :return: `None` when the connection times out.
    """
    argv = [
        SSH,
        "-o",
        "BatchMode=yes",
        "-o",
        "ControlPath=none",
        "-o",
        f"ConnectTimeout={int(PROBE_TIMEOUT)}",
        *options,
        "-T",
        "--",
        host,
        "/usr/bin/true",
    ]
    logging.debug(format_cli_prompt(argv))
    try:
        return subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="UTF-8",
            timeout=PROBE_TIMEOUT + 5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None


def _methods(host: str) -> set[str] | None:
    """The methods of authentication that the `sshd` of `host` takes.

    The login offers no method, so the `sshd` refuses it and lists the methods
    it takes: no key signs anything, and no password goes out. `None` when no
    `sshd` answers, or when its host key differs from the one the alias pins.
    """
    result = _ssh(host, "-o", "PreferredAuthentications=none")
    match = METHODS_RE.search(result.stderr) if result else None
    return set(match.group(1).split(",")) if match else None


def classify(methods: set[str] | None, key_login: Callable[[], bool]) -> State:
    """The state of a machine, from the methods its `sshd` takes.

    The `sshd` before the unlock takes passwords, and offers SSH keys too while
    it refuses them (macOS 27.2.1). An `sshd` that takes no password is the
    one of a running system, like the key-only `sshd` of the `server` role.
    Otherwise `key_login` tells the two apart: the client offers the key first,
    and signs only when the `sshd` accepts it, so a refusal costs no signature.
    """
    if methods is None:
        return State.DOWN
    if "publickey" not in methods:
        return State.LOCKED
    if not methods & {"password", "keyboard-interactive"}:
        return State.RUNNING
    return State.RUNNING if key_login() else State.LOCKED


def probe(machine: Machine) -> State:
    """Tell whether the machine runs, waits for its unlock, or is down."""
    assert machine.host is not None
    host = machine.host
    methods = _methods(host)
    if methods is None and machine.unlock is not None:
        host = machine.unlock.host
        methods = _methods(host)

    def key_login() -> bool:
        result = _ssh(host)
        return result is not None and result.returncode == 0

    return classify(methods, key_login)


def wait_for(
    machine: Machine,
    wanted: set[State],
    timeout: float,
    interval: float,
    probe: Callable[[Machine], State] = probe,
) -> State | None:
    """Probe the machine until it reaches a state of `wanted`.

    :return: the state of `wanted` that the machine reached, or `None` when
        `timeout` runs out first.
    """
    deadline = time.monotonic() + timeout
    while True:
        state = probe(machine)
        logging.info(f"{machine.name}: {state}.")
        if state in wanted:
            return state
        if time.monotonic() >= deadline:
            return None
        time.sleep(interval)


def unlock_login(machine: Machine) -> None:
    """Log in to the `sshd` before the unlock with the password of the account.

    `ssh` reads the password from the program that {func}`askpass_program`
    writes, which reads it from the keychain.
    """
    assert machine.unlock is not None
    with askpass_program(machine.unlock.password) as program:
        argv = [SSH, *UNLOCK_OPTIONS, "-T", "--", machine.unlock.host]
        try:
            run_cli(
                argv,
                extra_env={"SSH_ASKPASS": str(program), "SSH_ASKPASS_REQUIRE": "force"},
                timeout=UNLOCK_TIMEOUT,
                label=machine.name,
            )
        except subprocess.TimeoutExpired:
            # The Mac drops the session without closing it: the keepalive, or
            # this timeout, ends the login. The probes after it tell the result.
            logging.debug(f"{machine.name}: the unlock login timed out.")


class FileVaultError(RuntimeError):
    """A restart or an unlock that did not end with macOS running."""


def unlock(
    machine: Machine,
    timeouts: Timeouts = Timeouts(),
    probe: Callable[[Machine], State] = probe,
    login: Callable[[Machine], None] = unlock_login,
) -> None:
    """Unlock a machine that waits for its FileVault password.

    Then wait for macOS to run. A machine that starts macOS with no unlock, like
    after the restart of an update, needs none: on macOS 27.2.1, the restart of
    `softwareupdate --restart --user {account} --stdinpass` went from no `sshd`
    to the `sshd` of macOS 27.3.1, with no `sshd` before the unlock between them.

    When macOS does not run in time, the last probe names the cause. An `sshd`
    before the unlock that still answers points to a wrong password. No `sshd`
    that answers points to macOS itself: on macOS 27.3.1, after the restart that
    turned Lockdown Mode on, the unlock worked, and then the firewall, in
    block-all mode, reset each connection.

    :raises FileVaultError: when the machine has no `unlock` table, when neither
        its `sshd` before the unlock nor the one of macOS answers, or when macOS
        does not start.
    """
    if machine.unlock is None:
        msg = f"{machine.name}: the inventory gives no [unlock] table."
        raise FileVaultError(msg)
    state = probe(machine)
    if state is not State.LOCKED and state is not State.RUNNING:
        state = wait_for(
            machine,
            {State.LOCKED, State.RUNNING},
            timeouts.locked,
            timeouts.interval,
            probe,
        )
        if state is None:
            msg = (
                f"{machine.name}: no sshd before the unlock after"
                f" {timeouts.locked:.0f}s."
            )
            raise FileVaultError(msg)
    if state is State.RUNNING:
        logging.info(f"{machine.name}: unlocked and running.")
        return
    login(machine)
    seen: list[State] = []

    def watched(target: Machine) -> State:
        seen.append(probe(target))
        return seen[-1]

    if wait_for(machine, {State.RUNNING}, timeouts.running, timeouts.interval, watched):
        return
    if seen[-1] is State.LOCKED:
        msg = (
            f"{machine.name}: FileVault still waits for its password"
            f" {timeouts.running:.0f}s after the unlock. Check the password that"
            " the inventory names."
        )
    else:
        msg = (
            f"{machine.name}: no sshd answers {timeouts.running:.0f}s after the"
            " unlock. macOS can still start, or run with a firewall that blocks"
            " each connection, like the block-all mode that Lockdown Mode turns on."
        )
    raise FileVaultError(msg)


def parse_address(config: str) -> tuple[str, int] | None:
    """The address and port of an SSH alias, from the output of `ssh -G`.

    :return: `None` for an alias that goes through a proxy, whose path only
        `ssh` knows.
    """
    values = {
        key: value
        for key, _, value in (line.partition(" ") for line in config.splitlines())
    }
    if any(values.get(key, "none") != "none" for key in ("proxyjump", "proxycommand")):
        return None
    return values["hostname"], int(values["port"])


def ssh_address(alias: str) -> tuple[str, int] | None:
    """The address and port that `ssh` connects to for `alias`.

    `ssh -G` prints the configuration of the alias, and connects to nothing.

    :raises FileVaultError: when `ssh` cannot read its configuration.
    """
    argv = [SSH, "-G", "--", alias]
    logging.debug(format_cli_prompt(argv))
    result = subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="UTF-8",
        timeout=PROBE_TIMEOUT,
        check=False,
    )
    if result.returncode != 0:
        msg = f"ssh -G {alias}: {result.stderr.strip()}"
        raise FileVaultError(msg)
    return parse_address(result.stdout)


def unlock_reachable(machine: Machine) -> bool:
    """Whether the controller reaches the address of the unlock alias now.

    The `sshd` of the running system listens on that address too. So before a
    restart, a TCP connection there tells whether the unlock will reach the
    `sshd` that waits after it. From a network that does not reach the address,
    the Mac stays at its FileVault screen, and off the tailnet, whose
    `tailscaled` waits for the unlock too. An alias that goes through a proxy
    counts as reachable.
    """
    assert machine.unlock is not None
    address = ssh_address(machine.unlock.host)
    if address is None:
        return True
    try:
        with socket.create_connection(address, timeout=PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def require_unlock_path(
    machine: Machine, reachable: Callable[[Machine], bool] = unlock_reachable
) -> None:
    """Refuse a restart that the unlock over SSH could not follow.

    :raises FileVaultError: when the controller does not reach the address of
        the unlock.
    """
    if machine.unlock is not None and not reachable(machine):
        msg = (
            f"{machine.name}: no connection to {machine.unlock.host}, where the"
            " unlock logs in, so FileVault would keep the Mac locked after the"
            " restart. Run this command from a network that reaches that address."
        )
        raise FileVaultError(msg)


def restart(
    machine: Machine,
    target: Target,
    timeouts: Timeouts = Timeouts(),
    probe: Callable[[Machine], State] = probe,
    login: Callable[[Machine], None] = unlock_login,
    reachable: Callable[[Machine], bool] = unlock_reachable,
) -> None:
    """Restart a machine, unlock FileVault over SSH, then wait for macOS to run.

    :raises FileVaultError: when the controller does not reach the address of
        the unlock, when the machine does not stop, or when the unlock fails.
    """
    require_unlock_path(machine, reachable)
    try:
        with target:
            result = target.run((SHUTDOWN, "-r", "now"), root=True)
    except TransportError:
        # The connection can drop before the command returns: the probes tell
        # whether the restart started.
        logging.debug(f"{machine.name}: the connection dropped on the restart.")
    else:
        if not result.ok:
            msg = f"{machine.name}: the restart failed: {result.stdout}{result.stderr}"
            raise FileVaultError(msg)
    come_back(machine, timeouts, probe, login)


def come_back(
    machine: Machine,
    timeouts: Timeouts = Timeouts(),
    probe: Callable[[Machine], State] = probe,
    login: Callable[[Machine], None] = unlock_login,
) -> None:
    """Wait for a machine that restarts to stop, unlock it, then wait for macOS.

    :raises FileVaultError: when the machine does not stop, or when the unlock
        fails.
    """
    if not wait_for(
        machine, {State.DOWN, State.LOCKED}, timeouts.stop, timeouts.interval, probe
    ):
        msg = f"{machine.name}: still running {timeouts.stop:.0f}s after the restart."
        raise FileVaultError(msg)
    unlock(machine, timeouts, probe, login)


FDESETUP: Final = "/usr/bin/fdesetup"

_FILEVAULT_USERS_KEY: Final = ("filevault-users",)


def _filevault_users(scope: Scope) -> list[str] | None:
    """The accounts that unlock FileVault at startup, from `fdesetup list`."""

    def read() -> list[str] | None:
        result = scope.target.run((FDESETUP, "list"), root=True)
        if not result.ok:
            return None
        return [line.split(",", 1)[0] for line in result.stdout.splitlines() if line]

    planned = scope.facts.planned.get(_FILEVAULT_USERS_KEY)
    if planned is not None:
        return [str(user) for user in planned]
    return scope.facts.value(_FILEVAULT_USERS_KEY, read)


@dataclass(frozen=True, kw_only=True)
class FileVaultUserRecord(Record):
    """Whether an account unlocks FileVault at startup.

    ```{code-block} toml
    [[filevault-user]]
    enabled = false
    when = ["filevault"]
    root = true
    roles = ["server", "guest"]
    ```

    A record takes the accounts of its roles out of FileVault, with `fdesetup
    remove`: they log in once an account of FileVault unlocked the disk. It
    never adds one, which needs the password of the account at the screen, and
    it never takes out the last account of FileVault.

    On macOS 27.3.1, the manual page of `fdesetup` says that
    `fdesetup add -usertoadd {account}` needs the password of an account of
    FileVault, or the recovery key. A script of 2026 says that the command also
    asks for the password of the added account, and the binary of that version
    carries that question.

    A report of 2019 runs `diskutil apfs updatePreboot /` after `fdesetup list`,
    as a fix for a FileVault that fails. On macOS 27.3.1, the usage text of this
    command says that it matches the crypto users of an APFS volume with the
    accounts of Open Directory. It then updates the Preboot volume with their
    data, like the graphics of the login screen that unlocks FileVault.

    A script of January 2019 for macOS 10.14 brings the FileVault password of a
    mobile account of Active Directory in line with its new password. It runs
    `sysadminctl -secureTokenOff`, then `-secureTokenOn`, for the account, with
    its new password and the password of an administrator. It then runs
    `diskutil apfs updatePreboot /`, and restarts the Mac. Its readme says that
    on macOS 10.14, still on 10.14.3, a password changed off the Mac never
    reached FileVault, and that a restart did not fix it. The login window then
    took the old or the new password, by whether the Mac reached the network of
    the organization.
    """

    kind: ClassVar[str] = "filevault-user"

    enabled: bool
    """Whether the account unlocks FileVault. Only `false` applies."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.enabled:
            msg = (
                "a record only takes an account out of FileVault: adding one needs"
                " its password, at the screen."
            )
            raise ValueError(msg)
        if not self.root:
            msg = "fdesetup runs as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("filevault-user",)

    @property
    def id(self) -> str:
        return "filevault-user:off"

    def resolve(self, scope: Scope) -> Outcome:
        name = scope.account
        if name is None:
            return scope.outcome(
                self, Status.ERROR, note="A filevault-user record names account roles."
            )
        users = _filevault_users(scope)
        if users is None:
            return scope.outcome(
                self, Status.ERROR, note="fdesetup list did not tell the accounts."
            )
        if name not in users:
            return scope.outcome(self, Status.OK, current="off", desired="off")
        if len(users) == 1:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="on",
                desired="off",
                note=f"{name} is the only account that unlocks FileVault: add"
                " another one in System Settings > Users & Groups first.",
            )
        scope.facts.planned[_FILEVAULT_USERS_KEY] = [
            user for user in users if user != name
        ]
        return scope.outcome(
            self,
            Status.CHANGE,
            current="on",
            desired="off",
            steps=(Step((FDESETUP, "remove", "-user", name), root=True),),
        )
