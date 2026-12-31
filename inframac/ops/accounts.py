"""Account records: the accounts of a machine file, on the machine.

```{code-block} toml
[[account]]
admin = false
root = true
roles = ["guest"]
```

An `account` record applies to each account of the machine file that holds one
of its roles. A missing account is created with `sysadminctl`, with the
password that the `password` of its machine file names in the keychain of the
controller, or that `apply --account` asks for, on stdin. `sysadminctl` then
gives it no secure token: the account cannot unlock FileVault at startup, nor
install macOS updates. `full-name` in the machine file sets the name that the
login window shows.

The password goes on stdin, not in the arguments: on macOS 27.3.1, the manual
page of `sudoers` says that `sudo` logs each command that it runs, with its
arguments, after `COMMAND=`. A report of 2018 says that a script that ran
`sudo sysadminctl` with two passwords in its arguments left both in the system
log. The usage text of `sysadminctl` of that version says that `-` in place of
a password asks for it, which it prefers for security.

The `sudoers` file of `sudo-114.100.11`, in the sources that Apple publishes,
turns off the log of the commands that `sudo` allows, with
`Defaults !log_allowed`, beside a comment that this log can hold sensitive
arguments. Only root can read the `/etc/sudoers` of a Mac: no test read its
lines. On macOS 27.3.1, `ps -axww -o args` in an administrator account, without
`sudo`, also printed the arguments of the processes of root, like
`/usr/sbin/systemstats --daemon`. So that account can read a password in the
arguments of a command while it runs.

On macOS 27.3.1, `sysadminctl -secureTokenStatus {name}` tells whether an
account holds a secure token, without root. It prints its answer on the standard
error, as a log line that ends with
`Secure token is ENABLED for user {full name}`, and nothing on the standard
output. The line names the account by its full name, like `Unprivileged User`
for `nobody`, and says `DISABLED` for an account with no token. An unknown name
gives `Unknown user {name}`. `sysadminctl` exits with 0 for each of these
answers.

The usage text of `sysadminctl` of that version gives `-secureTokenOn {name}`
and `-secureTokenOff {name}`, each with the `-password` of the account, and
either `interactive` or the `-adminUser` and `-adminPassword` of an
administrator. A script of 2026 gives a token with `-secureTokenOn`, so that the
account can turn FileVault on and unlock it: the administrator that it names
must already hold one. The script says that on macOS 10.15 and later, the first
account that turns FileVault on gets a token when no account holds one. Its
version of February 2018 also passed that administrator to `-secureTokenStatus`,
which the builds of macOS 10.13.3 asked for. Its version of May 2018, for macOS
10.13.4, read the status without it.

The script checks each password first with
`dscl /Local/Default authonly {name} {password}`, which exits with 0 when the
password is right. On macOS 27.3.1, the manual page of `dscl` says that
`authonly` asks for the password when the command gives none.

A readme of 2018 for macOS 10.13 says that root holds no secure token, so it
cannot give one to a new account. It names three ways that gave a token on that
version: an account that a device management server creates during the
enrollment in Setup Assistant, an account created in Setup Assistant or in
System Preferences, and `sysadminctl` with `interactive`. It says that
`sysadminctl -addUser` with the `-adminUser` and `-adminPassword` of an
administrator, run as root, gave no token. No test checked these claims.

The mobile accounts payload of the device management reference of macOS 27.3, of
the type `com.apple.MCX`, skips the dialog that asks to give a secure token to a
mobile account at its first login, with
`cachedaccounts.askForSecureTokenAuthBypass` at `true`. It says that this dialog
shows only on an APFS volume. A profile of 2018 sets the key for the accounts of
Active Directory. ManagedClient of macOS 27.3.1 carries it.

The usage text of `sysadminctl` of macOS 27.3.1 gives two ways to set a
password: `-newPassword` with the `-oldPassword` of the account, and
`-resetPasswordFor {name} -newPassword` with `interactive` or the `-adminUser`
and `-adminPassword` of an administrator. The readme of 2018 says that
`-resetPasswordFor` always creates a new login keychain. A script of 2019 says
that a change of the password with `dscl` caused problems with the secure token
on macOS 10.13 and 10.14. No test checked these claims.

A guide of 2022 says that macOS 10.15 added the bootstrap token, which a Mac
escrows to its device management server. Once the server holds it, each account
gets a secure token at its first login. macOS also uses it for the updates that
the server asks for, for the kernel extensions of a Mac with Apple silicon, and
to erase the Mac. A change of 2021 to a server says that the Mac asks for the
token with `GetBootstrapToken` at each login of an account with no secure
token. On macOS 27.3.1, `mdmclient` carries
`Sending SetBootstrapToken with token of length: %@` and
`Sending GetBootstrapToken`. The manual page of `profiles` says that
`profiles install -type bootstraptoken` creates the token and escrows it. The
guide says that `profiles validate -type bootstraptoken` asks for the name and
password of an account with a secure token, then checks that the server returns
the token. It also says that `profiles status -type bootstraptoken` reports the
token as escrowed once the Mac sent it, with no check of the server. On macOS
27.3.1, `profiles` carries `profiles: Bootstrap Token validated.` and
`Error: User '%s' is not Secure Token enabled.`

A report of November 2026 on macOS 15.1.1 says that the Mac sends
`SetBootstrapToken` right after the `Authenticate` of a new enrollment. A
renewal of the identity certificate installs the enrollment profile again: the
Mac then sends `Authenticate` too, but no `SetBootstrapToken`, even after a
logout and a login. `profiles status -type bootstraptoken` still printed
`profiles: Bootstrap Token escrowed to server: YES`. A server that drops the
token at each `Authenticate` thus loses it at the first renewal, and a command
that needs it, like `EraseDevice`, then fails. The only fix that the report
knows is `sudo profiles install -type bootstraptoken` on the Mac.

A new account takes a user ID above those of the accounts of the machine: the
lowest one for which launchd keeps no overrides, as
`launchctl print-disabled user/{uid}` reads them as root. On macOS 27.2.1,
`sysadminctl` alone gives the lowest free user ID, often the one of a deleted
account. launchd keeps the overrides of that account, so the new account would
start with its services off: see the docstring of `inframac/ops/services.py`.

A configuration tool creates an account with `dscl . -create`, in place of
`sysadminctl`. Its change of 2021 says that from macOS 11, such an account has
no `AuthenticationAuthority`, so it cannot log in until the tool writes
`;ShadowHash;HASHLIST:<SALTED-SHA512-PBKDF2,SRP-RFC5054-4096-SHA512-PBKDF2>` to
that attribute. On a laptop under macOS 27.3.1, an administrator account held
that value, then a `;SecureToken;` value and a `Kerberosv5` value.

The same tool says that from macOS 10.14, `dscl . -merge` changes the `UniqueID`
or the `NFSHomeDirectory` of an account only with Full Disk Access. A report of
2019 on that tool says that an access given to the tool itself still asked for
an approval, and that the access must go to the program that starts the tool,
like `sshd` or Terminal. No record changes either attribute of an account that
exists.

A script of May 2026 for macOS 26.4 and later renames an account: it changes its
`RecordName` and its `NFSHomeDirectory` with `dscl . -change`, then moves its
home folder and leaves a symbolic link at the old path. It says that from macOS
15, macOS asks for a consent of TCC before a change of `NFSHomeDirectory`, and
that a privacy profile must first allow Apple events for `/usr/bin/dscl`. It
also says that the rename keeps the `GeneratedUID` of the account, and that
macOS creates `metadata.keychain-db` again at the next login, so the script
deletes that file from `~/Library/Keychains`. No test checked these claims.

A test of the same tool says that its account changes take about a minute, as
`dscl readall` also returns the picture of each account. On a laptop under macOS
27.3.1, `dscl -plist . readall /Users` read 134 accounts in 0.14 seconds,
although the `JPEGPhoto` of 2 accounts made 2.5 MB of its 2.65 MB of output.

The record reads whether an account exists with
`dscl . -read /Users/{name} UniqueID`. On macOS 27.3.1, for an account that does
not exist, this command prints `<dscl_cmd> DS Error: -14136 (eDSRecordNotFound)`
and exits with 56. `dscl . -list /Users/{name}` prints
`<dscl_cmd> DS Error: -14009 (eDSUnknownNodeName)`, then `list: Invalid Path`,
and exits with 185.

A package of the same tool, in 2012, created an account on the volume of its
install. Its script ran
`dscl -f {volume}/var/db/dslocal/nodes/Default localonly`, and wrote the account
to the node `/Local/Target`. On macOS 27.3.1, the manual page of `dscl` says
that with `-f`, the `localonly` data source opens the local database at that
path as `/Local/Target`.

On macOS 27.2.1 with FileVault on, the one global account policy,
`com.apple.defaultpasswordpolicy.fde`, asks for a password of four characters or
more. `pwpolicy -getaccountpolicies` prints it, and
`pwpolicy -clearaccountpolicies` deletes the global policies. A report of 2026
that names no version of macOS says that a global policy that set
`maxMinutesUntilChangePassword` locked out each account whose password was
already older than that limit.

A script of 2019 for macOS 10.13 and 10.14 says that when a configuration
profile limits the age of the local passwords, macOS warns of an expiry at the
login window at most, never in a session. So the script warns the person itself,
opens the Users & Groups pane and clicks its button `Change Password…`, whose
name ends with the character U+2026, not with three dots. Its readme reads the
time of the last change of the password in `accountPolicyData`. On a laptop
under macOS 27.3.1, an account read that time without root, in seconds since
1970, with `dscl . readpl /Users/{name} accountPolicyData passwordLastSetTime`.
Its `accountPolicyData` held `creationTime`, `failedLoginCount`,
`failedLoginTimestamp` and `passwordLastSetTime`.

A hardening tool of December 2015 for OS X 10.11 set the global policy
`maxFailedLoginAttempts=5` with `pwpolicy -setglobalpolicy`. Its readme says
that this policy locks a person out after more than five wrong passwords at
login, which does not suit a Mac with one account, and gives
`pwpolicy clearaccountpolicies` to delete all the password policies. On
macOS 27.3.1, the usage text of `pwpolicy` marks `setglobalpolicy` as
deprecated, in favor of `setaccountpolicies` with no user.

On macOS 27.3.1, the usage text of `pwpolicy` says that `setaccountpolicies`
takes the path of a file that holds the policies as an XML property list. It has
no option that sets one policy, like the minimum length of a password.

A setup script of 2022 saves the output of `pwpolicy getaccountpolicies` to a
file without its first line, then gives that file to
`pwpolicy setaccountpolicies`. A comment of the script gives the rule that
allows a password of one character:
`policyAttributePassword matches '^$|.{1,}+'`. On macOS 27.3.1,
`pwpolicy -getaccountpolicies` printed `Getting global account policies` on the
first line of its standard output, before the property list, without root.
`pwpolicy getaccountpolicies`, with no dash, printed the same. `plutil -lint`
reported `Unexpected character G at line 1` for that output, and `OK` for it
without its first line. The policy of FileVault held
`policyAttributePassword matches '.{4,}+'`. No test checked whether `passwd` or
`sysadminctl` then takes a shorter password.

A report of October 2026 says that `pwpolicy -setglobalpolicy minChars=15`
writes a global policy whose identifier is `com.apple.policy.legacy.minChars`,
the same for any length. The shared cache of macOS 27.3.1 carries that
identifier, beside others of the same form, like
`com.apple.policy.legacy.maxFailedLoginAttempts`. A report on macOS 26.4.1
found two rules of length in `pwpolicy -getaccountpolicies`:
`policyAttributePassword matches '.{15,}?'`, from a policy of 15 characters,
and the `'.{4,}+'` of FileVault. A password must match each rule, so the
largest minimum applies.

A report on macOS 10.10 read the lockout threshold of the accounts from the
`policyAttributeMaximumFailedAuthentications` key in the output of
`pwpolicy -getaccountpolicies`. On a laptop under macOS 27.3.1, that output held
only the policy of FileVault, and the binary of `opendirectoryd` carries the
key.

A report of 2019 that names no version of macOS says that `sysadminctl -addUser`
creates no account when the password breaks a password policy, like one that
refuses the same letter twice in a row. It then prints
`New account password error.  (5402)`, and exits with 0. On macOS 27.3.1 with
FileVault on, a password of three characters gave that message: `sysadminctl
-addUser` exited with 0 and created no account. The read-back of `apply` then
reports the record of the account ❌ failed, with `Read back absent, not
standard.`

A report on macOS 10.13.6 ran `sysadminctl -addUser` with the `-adminUser` and
`-adminPassword` of an administrator, from a script that did not run as root. It
printed
`sysadminctl should be run as root, or in interactive mode! (Error Domain=NSOSStatusErrorDomain Code=-60007 "errAuthorizationInteractionNotAllowed: The authorization was denied since no user interaction was possible. ")`,
then exited with 0, and the account got no home folder.

On macOS 27.3.1, `sysadminctl -addUser` asks the `writeconfig` service of
`SystemAdministration.framework` to create the home folder, and to share its
Public folder. In one run on a server, another process deleted an account while
that service shared the Public folder of a new account. The service then
stopped. A `sample` of it showed two threads that each waited for the queue of
the other: one held the queue of the list of shares, the other the queue of the
share manager. `sysadminctl -addUser` waited after `Creating home directory`.
inframac stopped the step after its timeout of 300 seconds, and reported
`Timed out.` for the account record. The new account had a home folder and no
password, and each later `sysadminctl -addUser` waited the same way.
`sudo launchctl kickstart -k system/com.apple.systemadministration.writeconfig`
started the service again, and both waits ended with an error. So run one
`account add` or `account remove` at a time on a Mac.

`apply` creates the missing accounts first, then plans the other records again,
so the records of a new account apply in the same run, before its first login.
`check` reports them blocked until the account exists.

An account that exists keeps its kind: one that is an administrator where the
record wants a standard account, or the reverse, is blocked, for a change in
System Settings. No record deletes an account: `inframac account remove` does,
or `sudo sysadminctl -deleteUser {name}` by hand.

A report of 2021 says that, after an upgrade from macOS 10.13 to 10.14, macOS
refused to delete the only account that held a secure token. A new administrator
from Setup Assistant got a token, gave tokens to the other accounts with
`sysadminctl`, and macOS then deleted the old account. The report runs Setup
Assistant again with a delete of `/var/db/.AppleSetupDone` in single-user mode,
which a Mac with Apple silicon does not have.

An account with `locked = true` in its machine file has its password disabled,
with `pwpolicy -disableuser`. On macOS 27.2.1, it then logs in neither at the
login window nor over Screen Sharing, and `sshd` closes the connection of its
SSH keys too. The lock also ends its GUI session and stops its processes, its
SSH sessions included. `pwpolicy -enableuser` unlocks it, with its password and
its files as they were. `pwpolicy -authentication-allowed` reads the state,
without root. The record never locks the account that the run connects as.
"""

from __future__ import annotations

import plistlib
from dataclasses import dataclass
from typing import Any, ClassVar, Final
from xml.parsers.expat import ExpatError

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..transport.base import LAUNCHCTL
from .defaults import DEFAULTS, parse_export, typed_value

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope
    from ..transport.base import CommandResult, Target


DSCL: Final = "/usr/bin/dscl"

DSMEMBERUTIL: Final = "/usr/bin/dsmemberutil"

SYSADMINCTL: Final = "/usr/sbin/sysadminctl"

PWPOLICY: Final = "/usr/bin/pwpolicy"

PKILL: Final = "/usr/bin/pkill"

ALLOWED: Final = "Policy allows user"
"""What `pwpolicy -authentication-allowed` prints for an account that logs in."""

DISABLED: Final = "account is disabled"
"""What `pwpolicy -authentication-allowed` prints for a locked account."""

NO_SESSION: Final = frozenset({0, 3, 112, 113, 125})
"""Exit codes of `launchctl bootout gui/{uid}` for an account with no GUI
session. On macOS 27.2.1, it answered 125: `Domain does not support specified
action`. On macOS 27.3.1, an account with no session since the last restart
answered 112: `Could not find domain for user gui: {uid}`."""

NO_PROCESS: Final = frozenset({0, 1})
"""Exit codes of `pkill`: 1 when no process matched."""

NO_RECORD: Final = frozenset({0, 185})
"""Exit codes of `dscl . -delete` of a record. On macOS 27.3.1, it answered 185
for a record that did not exist, with `DS Error: -14009 (eDSUnknownNodeName)`."""

SHARE_KEYS: Final = ("directory_path", "sharepoint_group_id")
"""The keys of a share in `/SharePoints` that name its folder and the
`GeneratedUID` of its group."""

LOGIN_WINDOW: Final = "/Library/Preferences/com.apple.loginwindow"
"""The domain where the login window lists the accounts that logged in.

On macOS 27.3.1, the name of each account that logs in goes to the head of
`RecentUsers`. The account tracking of the login window, which feeds Core
Analytics, adds it to `FirstLogins` of `AccountInfo` at its first login.
`sysadminctl -deleteUser` leaves the name in both lists, in a file that each
account can read: on a server, `RecentUsers` held 124 names, most of them of
deleted accounts."""

PREFERENCES_DAEMON: Final = "system/com.apple.cfprefsd.xpc.daemon"
"""The service of the `cfprefsd` daemon, which `account remove` restarts after
the deletion. On macOS 27.3.1, the daemon kept a source of preferences for each
deleted account whose session had run, and looked its name up again, in vain, at
each comparison with it. The notes of the service in the catalog give the
measures."""

ADMIN_GROUP: Final = "admin"
"""The group of the administrators of a Mac.

A report on a beta of macOS 10.12.2 removed an account from the
`GroupMembership` of this group with `dscl . -delete`. After restarts, `id` and
`dsmemberutil checkmembership` still showed the account as a member, while
`dscacheutil -q group` did not: `GroupMembers` still held the `GeneratedUID` of
the account. The account became a standard account once `dscl . -delete` removed
that `GeneratedUID` from `GroupMembers` too.
"""

MEMBER: Final = "user is a member of the group"
"""What `dsmemberutil checkmembership` prints for a member."""

NOT_MEMBER: Final = "user is not a member of the group"
"""What `dsmemberutil checkmembership` prints for an account outside the group."""

FIRST_UID: Final = 501
"""The user ID of the first account that macOS creates."""

OVERRIDE: Final = '" => '
"""What `launchctl print-disabled` prints between a label and its override, like
`"com.apple.Siri.agent" => disabled`."""

UID_PROBES: Final = 4
"""How many user IDs a new account asks launchd about in one round trip."""

UID_RANGE: Final = 64
"""How many user IDs above the highest one of the machine a new account tries."""


@dataclass(frozen=True, kw_only=True)
class AccountRecord(Record):
    """An account of the machine file, of the kind its roles give."""

    kind: ClassVar[str] = "account"

    opens_scope: ClassVar[bool] = True

    admin: bool
    """Whether the account is an administrator of the machine."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.root:
            msg = "sysadminctl creates an account as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("account",)

    @property
    def id(self) -> str:
        return f"account:{self.wanted}"

    @property
    def wanted(self) -> str:
        """The kind of account, for the report."""
        return "admin" if self.admin else "standard"

    def resolve(self, scope: Scope) -> Outcome:
        name = scope.account
        if name is None:
            return scope.outcome(
                self, Status.ERROR, note="An account record names account roles."
            )
        entry = next(
            (
                account
                for account in (scope.inventory.accounts if scope.inventory else ())
                if account.name == name
            ),
            None,
        )
        locked = entry is not None and entry.locked
        desired = shown(self.wanted, locked=locked)
        exists, membership, policy = scope.target.run_batch([
            (DSCL, ".", "-read", f"/Users/{name}", "UniqueID"),
            (DSMEMBERUTIL, "checkmembership", "-U", name, "-G", ADMIN_GROUP),
            (PWPOLICY, "-u", name, "-authentication-allowed"),
        ])
        if exists.ok:
            if NOT_MEMBER in membership.stdout:
                kind = "standard"
            elif MEMBER in membership.stdout:
                kind = "admin"
            else:
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"dsmemberutil did not tell whether {name} is an"
                    f" administrator: {membership.stdout.strip()[:200]}",
                )
            if kind != self.wanted:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=kind,
                    desired=desired,
                    note=f"Make {name} a {self.wanted} account in System Settings >"
                    " Users & Groups: a record never changes the kind of an account.",
                )
            if DISABLED in policy.stdout:
                is_locked = True
            elif ALLOWED in policy.stdout:
                is_locked = False
            else:
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"pwpolicy did not tell whether {name} logs in:"
                    f" {policy.stdout.strip()[:200]}",
                )
            current = shown(kind, locked=is_locked)
            if is_locked is locked:
                return scope.outcome(self, Status.OK, current=current, desired=desired)
            if locked and name == scope.connection_account:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=current,
                    desired=desired,
                    note=f"The run connects as {name}: a lock would stop it.",
                )
            uid = exists.stdout.rpartition(":")[2].strip()
            steps = (
                lock_steps(name, uid)
                if locked
                else (Step((PWPOLICY, "-u", name, "-enableuser"), root=True),)
            )
            return scope.outcome(
                self, Status.CHANGE, current=current, desired=desired, steps=steps
            )
        if entry is None or entry.password is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=desired,
                note=f"Name the password of {name} in its machine file, like"
                ' password = "keychain:SERVICE": the record creates the account'
                " with it.",
            )
        try:
            secret = entry.password.reveal()
        except LookupError as ex:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=desired,
                note=str(ex),
            )
        uid = new_uid(scope, name)
        # The other records of the account wait for it: see `plan.resolve()`.
        scope.facts.planned[("account", name)] = True
        argv = (
            SYSADMINCTL,
            "-addUser",
            name,
            "-UID",
            str(uid),
            "-fullName",
            entry.full_name or name,
            "-password",
            "-",
            *(("-admin",) if self.admin else ()),
        )
        create = Step(argv, root=True, input=f"{secret}\n", secrets=(secret,))
        disable = Step((PWPOLICY, "-u", name, "-disableuser"), root=True)
        return scope.outcome(
            self,
            Status.CHANGE,
            current="absent",
            desired=desired,
            steps=(create, disable) if locked else (create,),
        )


def shown(kind: str, *, locked: bool) -> str:
    """The kind of an account and its lock, for the report."""
    return f"{kind}, locked" if locked else kind


def lock_steps(name: str, uid: str) -> tuple[Step, ...]:
    """Disable the password of an account, end its GUI session, then stop the
    processes it has left, like its SSH sessions."""
    return (
        Step((PWPOLICY, "-u", name, "-disableuser"), root=True),
        Step((LAUNCHCTL, "bootout", f"gui/{uid}"), root=True, ok_codes=NO_SESSION),
        Step((PKILL, "-u", name), root=True, ok_codes=NO_PROCESS),
    )


def share_group_commands(target: Target, name: str) -> list[tuple[str, ...]]:
    """The commands that delete the group of the share of the Public folder of
    the account `name`, to run after the delete of the account.

    On macOS 27.3.1, `sysadminctl -addUser` shares the Public folder of the new
    account, with a group `com.apple.sharepoint.group.{n}` that holds the group
    `everyone`. `sysadminctl -deleteUser` removes the share but keeps the group,
    so each account stays a member of the group of each deleted account: on a
    server with 156 such groups, `id -G` listed 171 groups for an account.

    :raises LookupError: when `dscl` prints no property list.
    """
    home, shares, groups = target.run_batch([
        (DSCL, ".", "-read", f"/Users/{name}", "NFSHomeDirectory"),
        (DSCL, "-plist", ".", "-readall", "/SharePoints", *SHARE_KEYS),
        (DSCL, "-plist", ".", "-readall", "/Groups", "GeneratedUID"),
    ])
    if not home.ok:
        return []
    folder = f"{home.stdout.partition(':')[2].strip()}/Public"
    ids = {
        group_id
        for record in _records(shares)
        if folder in record.get(f"dsAttrTypeNative:{SHARE_KEYS[0]}", [])
        for group_id in record.get(f"dsAttrTypeNative:{SHARE_KEYS[1]}", [])
    }
    return [
        (DSCL, ".", "-delete", f"/Groups/{group}")
        for record in _records(groups)
        if ids & set(record.get("dsAttrTypeStandard:GeneratedUID", []))
        for group in record.get("dsAttrTypeStandard:RecordName", [])[:1]
    ]


def _records(result: CommandResult) -> list[dict[str, list[str]]]:
    """The records that `dscl -plist . -readall` printed, or none when it failed.

    :raises LookupError: when `dscl` exited with 0 and printed no property list.
    """
    if not result.ok:
        return []
    try:
        records = plistlib.loads(result.stdout.encode("UTF-8"))
    except (plistlib.InvalidFileException, ValueError, ExpatError):
        msg = f"dscl printed no property list: {result.stdout.strip()[:200]}"
        raise LookupError(msg) from None
    return [record for record in records if isinstance(record, dict)]


def login_window_commands(target: Target, name: str) -> list[tuple[str, ...]]:
    """The commands that take the account `name` out of the lists of
    `LOGIN_WINDOW`, to run after the delete of the account.

    Each command writes a copy of a list that names the account, without its
    name. The other keys of `AccountInfo` stay as the login window wrote them.
    """
    result = target.run((DEFAULTS, "export", LOGIN_WINDOW, "-"), root=True)
    if not result.ok:
        return []
    try:
        domain = parse_export(result.stdout)
    except (TypeError, ValueError):
        return []
    commands: list[tuple[str, ...]] = []
    recent = domain.get("RecentUsers")
    if isinstance(recent, list) and name in recent:
        kept = [user for user in recent if user != name]
        commands.append((
            DEFAULTS,
            "write",
            LOGIN_WINDOW,
            "RecentUsers",
            *typed_value(kept),
        ))
    info = domain.get("AccountInfo")
    first = info.get("FirstLogins") if isinstance(info, dict) else None
    if isinstance(info, dict) and isinstance(first, dict) and name in first:
        others = {user: value for user, value in first.items() if user != name}
        commands.append((
            DEFAULTS,
            "write",
            LOGIN_WINDOW,
            "AccountInfo",
            *typed_value({**info, "FirstLogins": others}),
        ))
    return commands


def new_uid(scope: Scope, name: str) -> int:
    """The user ID of the new account `name`.

    It is the lowest one above the user IDs of the machine and of the other new
    accounts of the run, for which launchd keeps no overrides. The plan keeps it,
    so two new accounts of one run take two user IDs.

    On macOS 27.3.1, `launchctl print-disabled user/{uid}` creates the domain of
    the user ID that it reads. launchd then starts the agents that it keeps alive
    there, like `com.apple.distnoted.xpc.agent`. With no account, each start
    fails, and launchd tries again every 10 seconds until the domain ends. No
    account has the user IDs of the probe yet, so the probe ends each domain that
    it read, in the same round trip.

    :raises LookupError: when `launchctl` fails, or when launchd keeps overrides
        for each user ID that `UID_RANGE` allows.
    """
    planned = scope.facts.planned
    if ("uid", name) in planned:
        return planned[("uid", name)]
    given = [
        value
        for key, value in planned.items()
        if isinstance(key, tuple) and key[:1] == ("uid",)
    ]
    start = max([FIRST_UID - 1, *read_uids(scope), *given]) + 1
    for first in range(start, start + UID_RANGE, UID_PROBES):
        uids = range(first, first + UID_PROBES)
        results = scope.target.run_batch(
            [
                *((LAUNCHCTL, "print-disabled", f"user/{uid}") for uid in uids),
                *((LAUNCHCTL, "bootout", f"user/{uid}") for uid in uids),
            ],
            root=True,
        )
        for uid, result in zip(uids, results[: len(uids)], strict=True):
            if not result.ok:
                msg = (
                    f"launchctl print-disabled user/{uid} failed:"
                    f" {(result.stdout + result.stderr).strip()[:200]}"
                )
                raise LookupError(msg)
            if OVERRIDE not in result.stdout:
                planned[("uid", name)] = uid
                return uid
    msg = (
        f"launchd keeps overrides for each user ID from {start} to"
        f" {start + UID_RANGE - 1}: no user ID is left for {name}."
    )
    raise LookupError(msg)


def read_uids(scope: Scope) -> list[int]:
    """The user IDs of the accounts of the machine, read once per run."""

    def read() -> list[int]:
        result = scope.target.run((DSCL, ".", "-list", "/Users", "UniqueID"))
        if not result.ok:
            msg = f"dscl lists no accounts: {result.stdout.strip()[:200]}"
            raise LookupError(msg)
        return [
            int(fields[1])
            for fields in (line.split() for line in result.stdout.splitlines())
            if len(fields) == 2 and fields[1].lstrip("-").isdigit()
        ]

    return scope.facts.value("uids", read)
