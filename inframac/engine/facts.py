"""Facts: the state of a machine, read once per run.

A fact is read-only. {meth}`Facts.basics` reads the common facts of a machine in
one round trip. Each kind of record reads its own state through
{meth}`Facts.value`, which caches it for the run.

The dry run chains: a record that plans a change writes the state it leaves in
{attr}`Facts.planned`, and a later record reads that state instead of the one
on the machine.

A gate or a condition of a record names a check of {data}`CHECKS`. An unmet
gate blocks the record, and the report prints its manual step. An unmet
condition skips the record.
"""

from __future__ import annotations

import json
import plistlib
from dataclasses import dataclass
from typing import Any, Final, TypeVar, cast
from xml.parsers.expat import ExpatError

from ..transport.local import LocalTarget

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from ..transport.base import CommandResult, Target
    from .plan import Scope


FactT = TypeVar("FactT")
"""The type of a fact in the cache of {class}`Facts`, which its reader returns."""

TCC_DATABASE: Final = "/Library/Application Support/com.apple.TCC/TCC.db"
"""The system TCC database. Opening it needs full disk access. On macOS 27.3, its
mode is `0644` and root owns it: a process that does not run as root opens it
once it has that access.

With SIP off, on macOS 27.2.1, a process without that access opened it too. It
also read the data that full disk access guards, like the bookmarks of Safari
and the preferences in its container: a LaunchAgent of an account and a daemon
as root read them all. The `full-disk-access` check then holds, whatever the
setting of {data}`REMOTE_LOGIN_FULL_DISK_ACCESS`, and the records of the
sandboxed apps read their keys.

The release notes of macOS 27 say that apps can no longer access the local TCC
database directly, and the notes for enterprise name `tccutil list` for a
managed Mac. On macOS 27.3.1, a process with full disk access that did not run
as root still read the database with SQLite. On a Mac that no MDM manages,
`/usr/bin/tccutil list` printed `tccutil: Usage: tccutil reset SERVICE [BUNDLE_ID]`
and exited with 64. That answer comes from a check in the binary: it offers
`list` only on a Mac that a server manages. It asks `CP_IsEnrolledWithMDMv1`
and `CP_DeviceIsEnrolledViaDEP` of ConfigurationProfiles. In its full usage,
`list -s {service} -b {bundle ID}` exits with 0 for granted. It exits with 1
for denied, and with 2 for limited.

A first-login app of 2026 reads the Screen Recording access of a managed Mac
with `tccutil list`. It does so from beta 5 of macOS 27, and needs no full disk
access then. It also says that macOS 27.2 changed `tccutil`, so that its
earlier version saw no new grant. No test checked these claims.

A TCC editor of 2026 says that the system database is in `/var/db/TCC`. On
macOS 27.3.1, that folder does not exist, and `tccd` carries no path in
`/var/db`.
"""

REMOTE_LOGIN_FULL_DISK_ACCESS: Final = (
    "System Settings > General > Sharing > Remote Login > (i) > Allow full disk"
    " access for remote users"
)
"""The setting that gives full disk access to the SSH sessions of a Mac. With
the setting on, on macOS 27.2.1, {data}`TCC_DATABASE` held an allowed
`kTCCServiceSystemPolicyAllFiles` row for `/usr/libexec/sshd-keygen-wrapper`."""

HOMEBREW_PREFIX: Final = "/opt/homebrew"
"""Homebrew's prefix on Apple silicon."""

MPM: Final = f"{HOMEBREW_PREFIX}/bin/mpm"
"""Where Homebrew installs mpm."""

SQLITE: Final = "/usr/bin/sqlite3"
"""The SQLite shell of the system.

On macOS 27.3.1, its SQLite 3.54.0 keeps the `-wal` and `-shm` files of a
database in WAL mode after the last connection closes, where the SQLite 3.55.0
of Homebrew deletes both. A `-readonly` read of such a database, like
{data}`ACCOUNTS_DATABASE`, needs its `-wal` file: without it, the read fails
with `unable to open database file (14)`. A missing `-shm` file does no harm,
as the read creates it again. {data}`TCC_DATABASE` keeps a rollback journal
in place of a WAL.
"""

SESSIONS: Final = ("/usr/sbin/ioreg", "-n", "Root", "-d1", "-a")
"""Prints the graphical sessions of the Mac, in `IOConsoleUsers`."""

SESSION_ACCOUNT: Final = "kCGSSessionUserNameKey"
"""The key of a session of {data}`SESSIONS` that names its account."""

SYSTEM_PROFILER: Final = "/usr/sbin/system_profiler"
"""The hardware report of the system."""

INTERNAL_DISPLAY: Final = "spdisplays_internal"
"""How `system_profiler` names the connection of a built-in display."""

ACCOUNTS_DATABASE: Final = "Library/Accounts/Accounts4.sqlite"
"""The database of the Internet accounts of a user, under the home folder.

The iCloud and App Store sign-ins are rows in it: macOS 27 keeps neither in
the `MobileMeAccounts` domain anymore.
A hardening checklist of 2021 for macOS 11 reads the iCloud sign-in from
that domain, at `Accounts:0:LoggedIn`.
"""

ACTIVE_ACCOUNTS_QUERY: Final = (
    "SELECT DISTINCT t.ZIDENTIFIER FROM ZACCOUNT a"
    " JOIN ZACCOUNTTYPE t ON a.ZACCOUNTTYPE = t.Z_PK WHERE a.ZACTIVE = 1"
)
"""The types of the accounts a user signed in to, one per line."""

APP_STORE_ACCOUNT: Final = "com.apple.account.iTunesStore"
"""The account type of the App Store sign-in."""

ICLOUD_ACCOUNT: Final = "com.apple.account.AppleAccount"
"""The account type of the iCloud sign-in."""


def _text(result: CommandResult) -> str | None:
    """The output of a command that succeeded, without its last newline."""
    return result.stdout.strip() if result.ok else None


def _success(result: CommandResult) -> bool | None:
    """Whether a probe command succeeded. `None` when it never ran."""
    return None if result.returncode is None else result.ok


def _filevault(result: CommandResult) -> bool | None:
    """`fdesetup isactive` prints `true` or `false`.

    With FileVault off, it also exits with status 1, as its manual page says on
    macOS 27.3.1: the parser reads the output, not the exit code. A report that
    names no version of macOS says that a Mac with a T2 chip encrypts its disk
    even with FileVault off, and a report of 2026 says the same of a Mac with
    Apple silicon: a check of the disk encryption cannot tell whether FileVault
    is on.

    `fdesetup status` prints a sentence instead, like `FileVault is On.` on a
    desktop under macOS 27.3.1. Its binary also carries the sentences of a
    change that waits for a restart, like `FileVault is Off, but will be enabled
    after the next restart.`

    The same binary carries the lines of a conversion of the disk, like
    `Encryption in progress: Percent completed = %s` and
    `Decryption in progress: Pending`. A cleanup tool of 2026 reads FileVault
    as on when the output of `fdesetup status` holds `on`, in any case. It then
    reads `Decryption in progress: Pending` as on too.

    A report of 2021 shows `Error: FileVault is already On.` from
    `fdesetup enable` on a Mac with FileVault on. The `fdesetup` of macOS 27.3.1
    carries that sentence too.
    """
    return {"true": True, "false": False}.get(result.stdout.strip())


def _sip(result: CommandResult) -> bool | None:
    """The first line of `csrutil status` ends with `enabled.` or `disabled.`.

    A custom configuration, like the one of `csrutil enable --without fs`, ends
    it with `unknown (Custom Configuration).` instead. The output then lists
    each protection, like `Filesystem Protections: disabled`, and ends with
    `This is an unsupported configuration, likely to break in the future and
    leave your machine in an unknown state.` A report shows this output on
    macOS 12.4. On macOS 27.3.1, `csrutil enable --without fs` gave it too, with
    `Filesystem Protections: disabled` and the other protections enabled, apart
    from `Apple Internal`. The parser then returns `None`, and no record of a
    service reports ✋ blocked: launchd keeps the overrides under that
    configuration, as the docstring of `inframac/ops/services.py` says.

    An audit tool of 2026 reads SIP as on when the output holds `enabled`
    anywhere. It then reads a custom configuration as on, as the line of each
    protection that stays on ends with `enabled`.

    A report says that, on macOS 15, the custom configuration `0x803` reads as
    unknown too. It sets `CSR_ALLOW_UNTRUSTED_KEXTS`, `CSR_ALLOW_UNRESTRICTED_FS`
    and `CSR_ALLOW_UNAUTHENTICATED_ROOT`. The same report says that root stopped
    `com.apple.apsd` with `launchctl unload -w` under it, and not with SIP on. On
    macOS 27.3.1, the `RemovableServices` of `com.apple.xpc.launchd.rootless.plist`
    does not list that service.

    A tool of 2021 gives these three flags the bits 0, 1 and 11 of the mask.
    On a laptop under macOS 27.3.1 with SIP on, `csr_get_active_config` of
    `libsystem_kernel` read the mask `0x0`, and `csr_check` returned -1 with
    `EPERM` for each bit from 0 to 11. So a process can read the configuration
    without `csrutil`.
    """
    if "status: enabled" in result.stdout:
        return True
    if "status: disabled" in result.stdout:
        return False
    return None


def _flag(result: CommandResult) -> bool:
    """A state that a command prints as `1`: a failure or another value reads
    as false."""
    return result.ok and result.stdout.strip() == "1"


def _sessions(result: CommandResult) -> list[dict[str, Any]] | None:
    """The sessions of {data}`SESSIONS` that finished a login."""
    if not result.ok:
        return None
    try:
        sessions = plistlib.loads(result.stdout.encode()).get("IOConsoleUsers", [])
    except (ValueError, ExpatError):
        return None
    return [session for session in sessions if session.get("kCGSessionLoginDoneKey")]


def _gui_accounts(result: CommandResult) -> frozenset[str] | None:
    """The accounts with a graphical session, from the `IOConsoleUsers` of
    `ioreg -n Root -d1 -a`: at the screen, a virtual session of Screen Sharing,
    or one that fast user switching left behind.

    A session at the login window has not finished a login, so it names no
    account. `/dev/console` does not serve: it belongs to the last
    `loginwindow` that took it, the one of a virtual session too. On a laptop
    under macOS 27.3.1, after virtual sessions of accounts deleted since,
    `stat` named the deleted user ID `(544)` while an account was at the
    screen.
    """
    sessions = _sessions(result)
    if sessions is None:
        return None
    return frozenset(str(session.get(SESSION_ACCOUNT)) for session in sessions)


def screen_account(target: Target) -> str | None:
    """The account whose session is at the screen, or `None` when no account is,
    as at the login window."""
    for session in _sessions(target.run(SESSIONS)) or []:
        if session.get("kCGSSessionOnConsoleKey"):
            return str(session.get(SESSION_ACCOUNT))
    return None


BASIC_FACTS: Final[
    dict[str, tuple[tuple[str, ...], Callable[[CommandResult], Any]]]
] = {
    "command-line-tools": (("/usr/bin/xcode-select", "-p"), _success),
    "filevault": (("/usr/bin/fdesetup", "isactive"), _filevault),
    # head opens the file, which TCC refuses without full disk access. BSD head
    # refuses a count of 0 as illegal, so it reads one byte.
    "full-disk-access": (("/usr/bin/head", "-c", "1", TCC_DATABASE), _success),
    "gui-accounts": (SESSIONS, _gui_accounts),
    "home": (("/usr/bin/printenv", "HOME"), _text),
    "homebrew": (("/bin/test", "-x", f"{HOMEBREW_PREFIX}/bin/brew"), _success),
    "lockdown-mode": (
        ("/usr/sbin/sysctl", "-n", "security.mac.lockdown_mode_state"),
        _flag,
    ),
    "macos-version": (("/usr/bin/sw_vers", "-productVersion"), _text),
    "mpm": (("/bin/test", "-x", MPM), _success),
    "sip": (("/usr/bin/csrutil", "status"), _sip),
    "whoami": (("/usr/bin/id", "-un"), _text),
}
"""The facts {meth}`Facts.basics` reads, each with its command and its parser.

Each command is a base-system tool. A tool of the Command Line Tools, like
`git` or `python3`, starts their installer on a Mac that lacks them.
On macOS 27.3.1, `/usr/bin/git`, `/usr/bin/python3`, `/usr/bin/make` and
`/usr/bin/gcc` are the same file, a stub that links `libxcselect.dylib`, and
the tools ship no `xcode-select`: `/usr/bin/xcode-select` is part of macOS. So
a test like `command -v git`, `which gcc` or `command -v xcode-select`, which
setup scripts run to tell whether the tools are in place, also passes on a Mac
without them.

On macOS 27.3.1, the binary of `xcode-select` names the link
`/var/db/xcode_select_link`, and a report says that this link holds the folder
that `xcode-select --switch` selects. On a desktop with the Command Line Tools
and no Xcode, the link did not exist, and `xcode-select -p` printed
`/Library/Developer/CommandLineTools`, from the default search that its manual
page names. A read of the link alone misses these tools.

The `lockdown-mode` fact reads the state of Lockdown Mode from the kernel. On
macOS 27.3.1, Lockdown Mode wrote `LDMGlobalEnabled` only in the global domain
of the account that turned it on, so a read of that key as the account of the
connection missed Lockdown Mode that another account turned on.
`sysctl -n security.mac.lockdown_mode_state` printed `1` without root while
Lockdown Mode was on, and `0` while it was off.

A report says that macOS has no public call that tells whether a process has
full disk access, so an app lists a folder that this access guards, like
`~/Library/Mail`, `~/Library/Safari` or `/private/var/db/diagnostics`. On
macOS 27.3.1, the last one belongs to root and to the group `admin`, with the
mode `0750`: an account that is not an administrator cannot list it, with or
without that access. The `full-disk-access` fact reads one byte of
{data}`TCC_DATABASE` instead, which any account opens once it has that access.

A deployment tool says in 2020 that on macOS 11, `platform.mac_ver()` of a
Python built with an SDK older than macOS 11 read the version as `10.16`, and
that `sw_vers -productVersion` with `SYSTEM_VERSION_COMPAT=0` in its
environment read the real one. On a laptop under macOS 27.3.1,
`sw_vers -productVersion` printed `27.3.1` with that variable at `0`, at `1`
and unset, and so did `platform.mac_ver()` of `/usr/bin/python3` with it at
`1`. `/System/Library/CoreServices` held `SystemVersion.plist` alone, with no
`SystemVersionCompat.plist`. So the `macos-version` fact sets no such variable.
"""


@dataclass(frozen=True)
class Check:
    """A fact that a gate or a condition of a record tests."""

    name: str
    """The name records use in `gates` and `when`."""

    test: Callable[[Scope], bool | None]
    """Whether the fact holds in a scope. `None` when it cannot tell."""

    manual_step: str
    """What to do by hand when the fact does not hold, for a gate."""


def _basic(name: str) -> Callable[[Scope], bool | None]:
    """A check that reads one boolean of the basic facts.

    A record that plans to make the fact true, like the install of mpm, counts
    for the records after it in the same run: see {func}`planned_basic`.
    """

    def test(scope: Scope) -> bool | None:
        if scope.facts.planned.get(("basic", name)):
            return True
        value = scope.facts.basics().get(name)
        return None if value is None else bool(value)

    return test


def planned_basic(scope: Scope, name: str) -> None:
    """Count the basic fact `name` as true for the rest of the dry run.

    A record calls it when it plans the change that makes the fact true.
    """
    scope.facts.planned[("basic", name)] = True


def _signed_in(account_type: str) -> Callable[[Scope], bool | None]:
    """A check that the account of a scope signed in to an account of this type.

    It reads the accounts database of the account, once per run. The database
    needs full disk access, without which the check cannot tell.
    """

    def test(scope: Scope) -> bool | None:
        def read() -> frozenset[str] | None:
            result = scope.target.run(
                [
                    SQLITE,
                    "-readonly",
                    f"{scope.home}/{ACCOUNTS_DATABASE}",
                    ACTIVE_ACCOUNTS_QUERY,
                ],
                account=scope.run_as,
            )
            if not result.ok:
                return None
            return frozenset(result.stdout.split())

        active = scope.facts.value(("accounts", scope.account), read)
        return None if active is None else account_type in active

    return test


def _external_display(scope: Scope) -> bool | None:
    """Whether a display other than the built-in one is connected.

    A record for the hardware of a display, like the brightness range of a
    monitor, applies only while one is connected.
    """

    def read() -> bool | None:
        result = scope.target.run([SYSTEM_PROFILER, "-json", "SPDisplaysDataType"])
        if not result.ok:
            return None
        try:
            report = json.loads(result.stdout)
        except ValueError:
            return None
        return any(
            display.get("spdisplays_connection_type") != INTERNAL_DISPLAY
            for card in report.get("SPDisplaysDataType", [])
            for display in card.get("spdisplays_ndrvs", [])
        )

    return scope.facts.value(("external-display",), read)


def _gui_session(scope: Scope) -> bool | None:
    """Whether the account of the scope has a graphical session.

    The fact `gui-accounts` reads `IOConsoleUsers`: see {func}`_gui_accounts`.
    Reports of 2022 and 2023 say that `SCDynamicStoreCopyConsoleUser()` named
    `loginwindow` as the console user while an account was logged in, on macOS
    11.6.5 and 12.6.3. After an automated device enrollment, on macOS 12.6 and
    13, it gave the name of the account in capital letters until a logout,
    where the `userName` of `NSProcessInfo` gave it in lowercase. No test
    checked what `IOConsoleUsers` names in these cases.
    """
    accounts = scope.facts.basics().get("gui-accounts")
    if accounts is None:
        return None
    return scope.account in accounts


CHECKS: Final[dict[str, Check]] = {
    check.name: check
    for check in (
        Check(
            "app-store",
            _signed_in(APP_STORE_ACCOUNT),
            "Sign in to the App Store with the Apple Account: open the App Store,"
            " then Store > Sign In.",
        ),
        Check(
            "command-line-tools",
            _basic("command-line-tools"),
            "Install the Command Line Tools: run `xcode-select --install` on the"
            " machine.",
        ),
        Check(
            "external-display",
            _external_display,
            "Connect an external display.",
        ),
        Check(
            "filevault",
            _basic("filevault"),
            "Turn on FileVault in System Settings > Privacy & Security.",
        ),
        Check(
            "full-disk-access",
            _basic("full-disk-access"),
            "Give full disk access to the process that runs the commands. Over SSH:"
            f" {REMOTE_LOGIN_FULL_DISK_ACCESS}. Locally: add the terminal app in"
            " System Settings > Privacy & Security > Full Disk Access.",
        ),
        Check(
            "gui-session",
            _gui_session,
            "Log in to the account at the screen of the machine, or over Screen"
            " Sharing: macOS opens an app only in a session.",
        ),
        Check(
            "guest-page",
            lambda scope: bool(scope.inventory and scope.inventory.guest_page),
            "Name the landing page of the machine in the `guest-page` key of its"
            " machine file.",
        ),
        Check(
            "homebrew",
            _basic("homebrew"),
            "Install Homebrew on the machine.",
        ),
        Check(
            "icloud",
            _signed_in(ICLOUD_ACCOUNT),
            "Sign in to iCloud: System Settings > Sign in with your Apple Account.",
        ),
        Check(
            "lockdown-mode",
            _basic("lockdown-mode"),
            "Turn on Lockdown Mode in System Settings > Privacy & Security.",
        ),
        Check(
            "mpm",
            _basic("mpm"),
            "Install mpm on the machine: `brew install meta-package-manager`.",
        ),
        Check(
            "sip",
            _basic("sip"),
            "Turn on System Integrity Protection from recoveryOS: `csrutil enable`.",
        ),
    )
}
"""The checks that records can name as gates or conditions."""


class Facts:
    """The facts of one machine for one run, and the changes planned so far."""

    def __init__(self, target: Target, controller: Target | None = None) -> None:
        self.target = target
        self._controller = controller
        self._values: dict[Hashable, Any] = {}
        self.planned: dict[Hashable, Any] = {}
        """The state that the planned changes leave, keyed like the cached facts.

        A record reads it before the cache, so that it plans against the state
        that the records before it leave.
        """

    @property
    def controller(self) -> Target:
        """The machine that runs inframac, for the records that read it or run a
        step there, like the signature of a node."""
        if self._controller is None:
            self._controller = LocalTarget("controller", timeout=self.target.timeout)
        return self._controller

    def value(self, key: Hashable, read: Callable[[], FactT]) -> FactT:
        """Return the fact cached under `key`, reading it with `read` once.

        A key holds one type of fact: the type that its `read` returns.
        """
        if key not in self._values:
            self._values[key] = read()
        return cast("FactT", self._values[key])

    def store(self, key: Hashable, value: Any) -> None:
        """Cache a fact read by a batch, like the domains of several records."""
        self._values[key] = value

    def known(self, key: Hashable) -> bool:
        """Whether a fact is cached under `key`."""
        return key in self._values

    def forget(self) -> None:
        """Drop every cached fact and every planned change.

        The read-back calls it, to read the state again after the changes ran.
        """
        self._values.clear()
        self.planned.clear()

    def basics(self) -> dict[str, Any]:
        """The facts of {data}`BASIC_FACTS`, read in one round trip."""
        return self.value("basics", self._read_basics)

    def _read_basics(self) -> dict[str, Any]:
        names = sorted(BASIC_FACTS)
        results = self.target.run_batch([BASIC_FACTS[name][0] for name in names])
        return {
            name: BASIC_FACTS[name][1](result)
            for name, result in zip(names, results, strict=True)
        }

    def home(self, account: str) -> str:
        """The home folder of `account` on the machine.

        The home of the connection's account comes with the basic facts. Any
        other account's comes from the directory service.

        :raises LookupError: when the machine knows no such account.
        """
        basics = self.basics()
        if account == basics.get("whoami") and basics.get("home"):
            return str(basics["home"])

        def read() -> str:
            result = self.target.run([
                "/usr/bin/dscl",
                ".",
                "-read",
                f"/Users/{account}",
                "NFSHomeDirectory",
            ])
            prefix = "NFSHomeDirectory:"
            if result.ok and result.stdout.startswith(prefix):
                return result.stdout[len(prefix) :].strip()
            msg = f"{self.target.name}: no account {account!r}."
            raise LookupError(msg)

        return self.value(("home", account), read)

    def uid(self, account: str) -> int:
        """The user ID of `account` on the machine, from the directory service.

        :raises LookupError: when the machine knows no such account.
        """

        def read() -> int:
            result = self.target.run([
                "/usr/bin/dscl",
                ".",
                "-read",
                f"/Users/{account}",
                "UniqueID",
            ])
            prefix = "UniqueID:"
            if result.ok and result.stdout.startswith(prefix):
                return int(result.stdout[len(prefix) :].strip())
            msg = f"{self.target.name}: no account {account!r}."
            raise LookupError(msg)

        return self.value(("uid", account), read)
