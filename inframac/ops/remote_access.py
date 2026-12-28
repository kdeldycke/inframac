"""Remote access records: Remote Login and Screen Sharing, and who they let in.

```{code-block} toml
[[remote-access]]
service = "screen-sharing"
enabled = true
roles = ["server"]
```

The fact of a service is its entry in `launchctl print-disabled system`, and
whether launchd holds its job, which `launchctl print` tells. A loaded service
is on: launchd listens on its port, and starts a process at each connection.
Between two connections, `launchctl print` shows its job `state = not running`:
on macOS 27.3.1, it shows the same for each loaded job that launchd starts on
demand. A change enables and loads the service, or unloads and disables it, as
root.

Turning Remote Login off over SSH would cut the connection that carries the
run: the record is blocked, and the report says to do it at the machine.

Screen Sharing also needs two permissions of its agent, which `launchctl`
cannot give: see {data}`SCREEN_SHARING_GRANTS`. While the TCC database lacks
one, the record that turns Screen Sharing on is blocked, and the report says to
turn its switch off, then on, at the screen.

A `remote-access-account` record lets one account in, or keeps it out, through
the access list of the service: *Allow access for* in System Settings >
General > Sharing.

```{code-block} toml
[[remote-access-account]]
service = "screen-sharing"
account = "bob"
allowed = true
roles = ["server"]
```

The access list is a group, like `com.apple.access_screensharing`, and a
service lets in its members only. Without the group, the service lets in every
account: the record never creates it, since a new group would keep out every
account that it does not name. The record changes the direct members only, so
a member through a nested group, like the administrators, stays in. The record
names its account itself, since an account role would let in every account of
that role.

An `authorized-keys` record writes the `ssh-keys` that the machine file lists
for an account to its `~/.ssh/authorized_keys`, as the account, with mode 600:
those keys alone then log in to it. An account without `ssh-keys` keeps its
file as it is, like an administrator that holds the key of the controller.

```{code-block} toml
[[authorized-keys]]
roles = ["guest"]
```

{func}`prepare` makes the first contact with a machine whose Remote Login is on,
for `bootstrap`. It pins the host key of the machine, installs the key of the
controller with the password of the account, then the `sudo` rule: each step
that a machine already holds is skipped. The records of the machine then do the
rest, with no password. It also prints the fingerprint of the pinned host key,
to compare with the one that the Mac prints at its screen, and tells whether
the SSH session has full disk access.
"""

from __future__ import annotations

import logging
import plistlib
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Final
from xml.parsers.expat import ExpatError

from click_extra import run_cli

from ..engine.facts import BASIC_FACTS, REMOTE_LOGIN_FULL_DISK_ACCESS
from ..engine.plan import Status, Step
from ..engine.records import Record
from ..secrets import SecretReference, askpass_program
from ..transport.base import LAUNCHCTL
from ..transport.ssh import SSH
from .accounts import DSCL, DSMEMBERUTIL, MEMBER, NOT_MEMBER
from .files import ACCOUNT_PLACEHOLDER, FileRecord
from .privacy import ALLOWED, QUERY, parse_grants

TYPE_CHECKING = False
if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Mapping, Sequence

    from ..engine.plan import Outcome, Scope
    from ..inventory import Machine
    from ..transport.base import Target


SERVICES: Final[dict[str, tuple[str, str]]] = {
    "remote-login": ("com.openssh.sshd", "/System/Library/LaunchDaemons/ssh.plist"),
    "screen-sharing": (
        "com.apple.screensharing",
        "/System/Library/LaunchDaemons/com.apple.screensharing.plist",
    ),
}
"""The launchd label and the property list of each service."""

SCREEN_SHARING_AGENT: Final = "com.apple.screensharing.agent"
"""The client of the permissions that a Screen Sharing session needs."""

SCREEN_SHARING_GRANTS: Final = ("kTCCServiceScreenCapture", "kTCCServicePostEvent")
"""The permissions of the TCC database that let the agent capture the screen,
and control the mouse and keyboard.

Only the Screen Sharing switch of System Settings > General > Sharing gives
them: see *Before you start* in `docs/tutorials/server.md`. Without them, Screen
Sharing accepts the password, then refuses the session. On macOS 27.3.1,
`sqlite3` over SSH read both, with the `auth_value` 2, with SIP on and with SIP
off, as root and as the account of the connection."""

ACCESS_LISTS: Final[dict[str, tuple[str, str]]] = {
    "remote-login": ("Remote Login", "com.apple.access_ssh"),
    "screen-sharing": ("Screen Sharing", "com.apple.access_screensharing"),
}
"""The name of each service in System Settings, and the group of its access list.

On macOS 27.2.1 and 27.3, each group held the administrators only, as a nested
group. On macOS 27.3.1, `dscl . -read` showed that nested group as the
`GeneratedUID` of the group `admin`, in the `NestedGroups` attribute of both
groups, and no `GroupMembership` attribute. A report of 2020 deletes both
attributes with `dscl`, then creates `GroupMembership` with one account, to let
in that account alone.

On a laptop under macOS 27.3.1, `com.apple.access_ssh` had the group ID 399 and
the `RealName` `SSH Service ACL`, and `com.apple.access_screensharing` had 398
and `Screensharing Service ACL`. The local directory held six such groups, with
the IDs 395 to 400: the other four were `com.apple.access_ftp`,
`com.apple.access_disabled`, `com.apple.access_sessionkey` and
`com.apple.access_remote_ae`. A setup script of 2018 creates
`com.apple.access_ssh` with `dscl` when it turns Remote Login on, with the ID
104 and the `RealName` `Remote Login Group`. It adds one account to
`GroupMembership` by its short name, and to `GroupMembers` by its
`GeneratedUID`.
"""

DSEDITGROUP: Final = "/usr/sbin/dseditgroup"

GROUP_NOT_FOUND: Final = "Group not found"
"""What `dsmemberutil checkmembership` prints for a group that does not exist,
with the exit code 7."""

USER_NOT_FOUND: Final = "User not found"
"""What `dsmemberutil checkmembership` prints for an account that does not exist,
with the exit code 7."""

MEMBERSHIP_KEY: Final = "dsAttrTypeStandard:GroupMembership"
"""The direct members of a group, in the output of `dscl -plist . -read`. The
key is absent when the group has none."""

DISABLED_RE: Final = re.compile(r'^\s*"([^"]+)" => (\w+)$', re.MULTILINE)
"""A line of `launchctl print-disabled`, like `"com.openssh.sshd" => enabled`."""

DISABLED_WORDS: Final = {
    "disabled": True,
    "true": True,
    "enabled": False,
    "false": False,
}
"""How `launchctl print-disabled` says that a service is off, across versions.

On macOS 27.3.1, it prints `disabled` or `enabled` after each label. A
`launchctl` wrapper of 2020, tested on macOS 10.15, reads `true` there as the
mark of a disabled agent. A `launchd` GUI of October 2026 says that `disabled`
and `enabled` replaced `true` and `false` in macOS 11: no test checked it."""

ALREADY_LOADED: Final = frozenset({0, 5, 37})
"""Exit codes of `launchctl bootstrap` for a service that runs.

`launchctl` also answers `Bootstrap failed: 5: Input/output error` when
`launchd` refuses the property list. A report says that, on macOS 27.0,
`launchd` refused a LaunchDaemon whose files carried the
`com.apple.quarantine` attribute. `install` keeps that attribute when it
copies the files out of an app that a browser downloaded. The log then held
`Plist has the com.apple.quarantine xattr set` and
`error = 155: Refusing to execute/trust quarantined program/file`. The same
report says that, from macOS 15, a disabled service gives the code 5 too: the
record enables the service first. The read-back after the run tells such a
refusal from a service that runs."""

NOT_LOADED: Final = frozenset({0, 3, 113})
"""Exit codes of `launchctl bootout` for a service that does not run.

On macOS 15, the code 3 came with `Boot-out failed: 3: No such process`."""

_FACT_KEY: Final = ("remote-access",)


def _read_states(scope: Scope) -> None:
    """Read whether each service is enabled and running, in one round trip."""
    commands = [(LAUNCHCTL, "print-disabled", "system")]
    commands.extend(
        (LAUNCHCTL, "print", f"system/{label}") for label, _ in SERVICES.values()
    )
    results = scope.target.run_batch(commands)
    disabled = {
        label: DISABLED_WORDS.get(word.lower())
        for label, word in DISABLED_RE.findall(results[0].stdout)
    }
    states = {}
    for (service, (label, _)), loaded in zip(
        SERVICES.items(), results[1:], strict=True
    ):
        states[service] = (disabled.get(label) is not True) and loaded.ok
    scope.facts.store(_FACT_KEY, states)


@dataclass(frozen=True, kw_only=True)
class RemoteAccessRecord(Record):
    """Remote Login or Screen Sharing, on or off."""

    kind: ClassVar[str] = "remote-access"

    service: str
    """`remote-login` or `screen-sharing`."""

    enabled: bool
    """Whether the service runs."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.service not in SERVICES:
            msg = f"service {self.service!r} is not one of {', '.join(SERVICES)}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("remote-access", self.service)

    @property
    def id(self) -> str:
        return f"remote-access:{self.service}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every service in one round trip."""
        if not scope.facts.known(_FACT_KEY):
            _read_states(scope)

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(("remote-access", self.service))
        if planned is not None:
            current = planned
        else:
            if not scope.facts.known(_FACT_KEY):
                _read_states(scope)
            current = scope.facts.value(_FACT_KEY, dict)[self.service]
        shown, desired = _on_off(current), _on_off(self.enabled)
        if self.service == "screen-sharing" and self.enabled:
            missing = _missing_grants(scope)
            if missing:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=shown,
                    desired=desired,
                    note="Turn Screen Sharing off, then on, at the screen, in System"
                    " Settings > General > Sharing: its agent lacks "
                    + " and ".join(missing)
                    + ".",
                )
        if current is self.enabled:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        if self.service == "remote-login" and not self.enabled and scope.target.remote:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=shown,
                desired=desired,
                note="Turn Remote Login off at the machine: over SSH, it cuts the"
                " connection of the run.",
            )
        label, plist = SERVICES[self.service]
        if self.enabled:
            steps = (
                Step((LAUNCHCTL, "enable", f"system/{label}"), root=True),
                Step(
                    (LAUNCHCTL, "bootstrap", "system", plist),
                    root=True,
                    ok_codes=ALREADY_LOADED,
                ),
            )
        else:
            steps = (
                Step(
                    (LAUNCHCTL, "bootout", f"system/{label}"),
                    root=True,
                    ok_codes=NOT_LOADED,
                ),
                Step((LAUNCHCTL, "disable", f"system/{label}"), root=True),
            )
        scope.facts.planned[("remote-access", self.service)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )


def _on_off(enabled: bool) -> str:
    return "on" if enabled else "off"


def _missing_grants(scope: Scope) -> list[str]:
    """The permissions of {data}`SCREEN_SHARING_GRANTS` that the agent lacks.

    A TCC database that `sqlite3` cannot read, like over an SSH session with no
    full disk access, gives none: the record then cannot tell.
    """
    result = scope.facts.value(("tcc",), lambda: scope.target.run(QUERY, root=True))
    if not result.ok:
        return []
    grants = parse_grants(result.stdout)
    return [
        service.removeprefix("kTCCService")
        for service in SCREEN_SHARING_GRANTS
        if grants.get((service, SCREEN_SHARING_AGENT)) != ALLOWED
    ]


def _direct_members(output: str) -> set[str]:
    """The direct members of a group, from the output of `dscl -plist . -read`.

    :raises LookupError: when the output holds no property list.
    """
    try:
        listing = plistlib.loads(output.encode("UTF-8"))
    except (plistlib.InvalidFileException, ValueError, ExpatError):
        msg = f"dscl printed no property list: {output.strip()[:200]}"
        raise LookupError(msg) from None
    members = listing.get(MEMBERSHIP_KEY, []) if isinstance(listing, dict) else []
    return {str(member) for member in members}


def leave_commands(target: Target, account: str) -> list[tuple[str, ...]]:
    """The commands that take the account out of each access list that names it.

    On macOS 27.2.1, `sysadminctl -deleteUser` leaves the name of the account in
    these groups, and a new account with the same name then gets in. Only a
    direct member can leave: a member through a nested group, like the
    administrators, stays in. So the account leaves before its delete: once the
    account is gone, `dseditgroup` prints `Record was not found.`, exits with
    200 and keeps the name, which only `dscl . -delete` then takes out.

    A configuration tool of 2012 names that limit Apple bug 8481241,
    "dseditgroup can't remove unknown users from groups", and also takes such a
    name out with `dscl . -delete /Groups/{group} GroupMembership {name}`.

    :raises LookupError: when `dscl` prints no property list.
    """
    groups = sorted({group for _, group in ACCESS_LISTS.values()})
    results = target.run_batch([
        (DSCL, "-plist", ".", "-read", f"/Groups/{group}", "GroupMembership")
        for group in groups
    ])
    return [
        (DSEDITGROUP, "-o", "edit", "-d", account, "-t", "user", group)
        for group, result in zip(groups, results, strict=True)
        if result.ok and account in _direct_members(result.stdout)
    ]


def _read_access(scope: Scope, records: Sequence[RemoteAccessAccountRecord]) -> None:
    """Read the access of the account of each record, in one round trip.

    `dsmemberutil` tells whether the account is in the access list, through a
    nested group too. `dscl` lists the direct members of the list, the ones that
    `dseditgroup` can remove. The state of each record is one of `member`,
    `nested`, `outside`, `open` for a service with no access list, and `absent`
    for an account that does not exist.

    :raises LookupError: when `dsmemberutil` or `dscl` gives no answer that the
        record knows.
    """
    groups = sorted({ACCESS_LISTS[record.service][1] for record in records})
    commands = [
        (DSCL, "-plist", ".", "-read", f"/Groups/{group}", "GroupMembership")
        for group in groups
    ]
    commands.extend(
        (
            DSMEMBERUTIL,
            "checkmembership",
            "-U",
            record.account,
            "-G",
            ACCESS_LISTS[record.service][1],
        )
        for record in records
    )
    results = scope.target.run_batch(commands)
    direct = {
        group: _direct_members(result.stdout) if result.ok else set()
        for group, result in zip(groups, results, strict=False)
    }
    for record, result in zip(records, results[len(groups) :], strict=True):
        group = ACCESS_LISTS[record.service][1]
        answer = result.stdout
        if USER_NOT_FOUND in answer:
            state = "absent"
        elif GROUP_NOT_FOUND in answer:
            state = "open"
        elif NOT_MEMBER in answer:
            state = "outside"
        elif MEMBER in answer:
            state = "member" if record.account in direct[group] else "nested"
        else:
            msg = (
                f"dsmemberutil did not tell whether {group} holds"
                f" {record.account}: {answer.strip()[:200]}"
            )
            raise LookupError(msg)
        scope.facts.store(record.fact_key, state)


@dataclass(frozen=True, kw_only=True)
class RemoteAccessAccountRecord(Record):
    """An account that Remote Login or Screen Sharing lets in, or keeps out."""

    kind: ClassVar[str] = "remote-access-account"

    service: str
    """`remote-login` or `screen-sharing`."""

    account: str
    """The short name of the account."""

    allowed: bool
    """Whether the service lets the account in."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.service not in ACCESS_LISTS:
            msg = f"service {self.service!r} is not one of {', '.join(ACCESS_LISTS)}."
            raise ValueError(msg)
        if not self.account or any(
            character.isspace() or character in "/:" for character in self.account
        ):
            msg = f"account {self.account!r} is not the short name of an account."
            raise ValueError(msg)

    def held_by_accounts(self, axes: Mapping[str, str]) -> bool:
        """The access list belongs to the machine: the record names the account."""
        return False

    def names(self, account: str) -> bool:
        return self.account == account

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("remote-access-account", self.service, self.account)

    @property
    def id(self) -> str:
        return f"remote-access-account:{self.service}:{self.account}"

    @property
    def fact_key(self) -> tuple[str, ...]:
        """Where the facts hold the state of the account in the access list."""
        return ("remote-access-account", self.service, self.account)

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the access of every record in one round trip."""
        _read_access(scope, [record for record in records if isinstance(record, cls)])

    def resolve(self, scope: Scope) -> Outcome:
        if scope.account is not None:
            return scope.outcome(
                self,
                Status.ERROR,
                note="A remote-access-account record names machine roles only:"
                " its account field names the account.",
            )
        name, group = ACCESS_LISTS[self.service]
        state = scope.facts.planned.get(self.fact_key)
        if state is None:
            if not scope.facts.known(self.fact_key):
                _read_access(scope, [self])
            state = scope.facts.value(self.fact_key, str)
        desired = "let in" if self.allowed else "kept out"
        if state == "absent":
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="no account",
                desired=desired,
                note=f"The machine has no account {self.account}.",
            )
        if state == "open":
            if self.allowed:
                return scope.outcome(
                    self,
                    Status.OK,
                    current="let in",
                    desired=desired,
                    note=f"{name} lets in every account: it has no access list.",
                )
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="let in",
                desired=desired,
                note=f"{name} lets in every account: choose Only these users in"
                " System Settings > General > Sharing, then run again.",
            )
        current = "kept out" if state == "outside" else "let in"
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        if state == "nested":
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=current,
                desired=desired,
                note=f"{self.account} enters through a group of the access list,"
                " like the administrators: change it in System Settings > General >"
                " Sharing.",
            )
        if (
            self.service == "remote-login"
            and not self.allowed
            and scope.target.remote
            and self.account == scope.connection_account
        ):
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=current,
                desired=desired,
                note="Keep the account of the connection in: over SSH, the run"
                " needs Remote Login.",
            )
        flag = "-a" if self.allowed else "-d"
        # On macOS 27.2.1, dsmemberutil can keep the old answer after
        # dseditgroup: for an account with a user ID that no account had
        # before, it read "not a member" until the cache flush.
        steps = (
            Step(
                (DSEDITGROUP, "-o", "edit", flag, self.account, "-t", "user", group),
                root=True,
            ),
            Step((DSMEMBERUTIL, "flushcache"), root=True),
        )
        scope.facts.planned[self.fact_key] = "member" if self.allowed else "outside"
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=steps
        )


AUTHORIZED_KEYS: Final = "{home}/.ssh/authorized_keys"
"""The file that `sshd` reads the keys of an account from."""


@dataclass(frozen=True, kw_only=True)
class AuthorizedKeysRecord(FileRecord):
    """The SSH keys that log in to an account: the `ssh-keys` of its machine file."""

    kind: ClassVar[str] = "authorized-keys"

    path: str = AUTHORIZED_KEYS

    mode: str | None = "600"

    def __post_init__(self) -> None:
        super().__post_init__()
        if (
            self.path != AUTHORIZED_KEYS
            or self.mode != "600"
            or self.content is not None
            or self.owner
            or self.group
            or self.root
            or self.once
            or self.validate
            or self.closed
        ):
            msg = (
                "an authorized-keys record takes its keys from the machine file:"
                " give it roles, and no path, content, mode or owner."
            )
            raise ValueError(msg)

    @property
    def id(self) -> str:
        return "authorized-keys"

    def keys(self, scope: Scope) -> tuple[str, ...]:
        """The `ssh-keys` of the account of the scope, in its machine file."""
        for account in scope.inventory.accounts if scope.inventory else ():
            if account.name == scope.account:
                return account.ssh_keys
        return ()

    def expanded_content(self, scope: Scope) -> str | None:
        keys = self.keys(scope)
        return "".join(f"{key}\n" for key in keys) if keys else None

    def resolve(self, scope: Scope) -> Outcome:
        if scope.account is None:
            return scope.outcome(
                self,
                Status.ERROR,
                note="An authorized-keys record names account roles.",
            )
        if not self.keys(scope):
            return scope.outcome(
                self,
                Status.SKIPPED,
                note=f"The machine file lists no ssh-keys for {scope.account}: its"
                " authorized_keys stays as it is.",
            )
        return super().resolve(scope)


FIRST_CONTACT: Final = (
    "-o",
    "ControlPath=none",
    "-o",
    "StrictHostKeyChecking=accept-new",
)
"""Options of each connection of {func}`prepare`: no shared connection, and the
host key of a new machine pinned on first sight. A known machine whose key
changed stays refused."""

SSH_KEYGEN: Final = "/usr/bin/ssh-keygen"
"""Apple's key tool, which reads the `known_hosts` files of {data}`SSH`, hashed
names included."""

HOST_KEY_TYPES: Final = ("ED25519", "ECDSA", "RSA")
"""The types of the host keys of `sshd`, as `ssh-keygen -l` prints them, in the
order of {func}`pinned_host_key`. On macOS 27.2.1, `/etc/ssh` held one key of
each type, in `ssh_host_{type}_key.pub` with the type in lowercase."""

PASSWORD_LOGIN: Final = (
    "-o",
    "BatchMode=no",
    "-o",
    "PubkeyAuthentication=no",
    "-o",
    "PreferredAuthentications=keyboard-interactive,password",
    "-o",
    "NumberOfPasswordPrompts=1",
)
"""Options of the password login: one try, so that a wrong password never locks
the account."""

INSTALL_KEY_SCRIPT: Final = """\
set -eu
umask 077
key=$1
folder=$HOME/.ssh
file=$folder/authorized_keys
/bin/mkdir -p "$folder"
/usr/bin/touch "$file"
if ! /usr/bin/grep -qxF -- "$key" "$file"; then
  if [ -s "$file" ] && [ -n "$(/usr/bin/tail -c 1 "$file")" ]; then echo >> "$file"; fi
  printf '%s\\n' "$key" >> "$file"
fi
/bin/chmod 700 "$folder"
/bin/chmod 600 "$file"
"""
"""Add a public key to `authorized_keys` once, after a missing final newline.
Argument: the key."""

INSTALL_RULE_SCRIPT: Final = """\
set -eu
path=$1 mode=$2 owners=$3
tmp=$(/usr/bin/mktemp /etc/sudoers.d/.inframac.XXXXXX)
trap '/bin/rm -f "$tmp"' EXIT
/bin/cat > "$tmp"
/usr/sbin/visudo -c -q -f "$tmp"
/bin/chmod "$mode" "$tmp"
/usr/sbin/chown "$owners" "$tmp"
/bin/mv -f "$tmp" "$path"
trap - EXIT
"""
"""Write stdin to a `sudo` rule, once `visudo -c` accepts it. Arguments: the
path, the mode and the owner and group."""

SUDO_RULE_PATH: Final = "/etc/sudoers.d/agent"
"""The `sudo` rule of the account of the controller, which a `file` record of
the `server` role holds."""


def _run(
    argv: list[str],
    input: str | None,
    env: Mapping[str, str] | None,
    secrets: tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Run a command of {func}`prepare`, with its secrets masked in the log."""
    return run_cli(argv, input=input, extra_env=env, secrets=secrets, timeout=120)


class BootstrapError(RuntimeError):
    """A first contact that could not prepare the machine."""


def public_key(settings: str) -> str:
    """The public key that the SSH configuration of a host offers first.

    :param settings: the output of `ssh -G`.
    :raises BootstrapError: when no `identityfile` has a `.pub` file.
    """
    for line in settings.splitlines():
        name, _, value = line.partition(" ")
        if name != "identityfile":
            continue
        path = Path(value).expanduser()
        for candidate in (path, path.with_name(path.name + ".pub")):
            if candidate.suffix == ".pub" and candidate.is_file():
                return candidate.read_text(encoding="UTF-8").strip()
    msg = "The SSH configuration names no IdentityFile with a .pub file to install."
    raise BootstrapError(msg)


def _setting(settings: str, name: str) -> str | None:
    """One value of the output of `ssh -G`."""
    for line in settings.splitlines():
        key, _, value = line.partition(" ")
        if key == name:
            return value
    return None


def known_hosts_name(settings: str) -> str:
    """The name under which `known_hosts` keeps the key of a host.

    It is the `HostKeyAlias` of the host, when it has one. Otherwise it is its
    `HostName`, in brackets with the port when the port is not 22.

    :param settings: the output of `ssh -G`.
    """
    alias = _setting(settings, "hostkeyalias")
    if alias:
        return alias
    hostname = _setting(settings, "hostname") or ""
    port = _setting(settings, "port") or "22"
    return hostname if port == "22" else f"[{hostname}]:{port}"


def pinned_host_key(
    settings: str,
    run: Callable[..., subprocess.CompletedProcess[str]] = _run,
) -> tuple[str, str] | None:
    """The host key that the `known_hosts` files pin for a host.

    `ssh` adds the other host keys of a machine after a login, when its
    `UpdateHostKeys` is on: the Ed25519 key comes first, then the order of
    {data}`HOST_KEY_TYPES`, since step 6 of the bootstrap page prints the
    Ed25519 key at the screen of the Mac.

    :param settings: the output of `ssh -G`.
    :param run: how to run a command, for the tests.
    :return: the type and the fingerprint of the key, or `None` when no file
        pins one.
    """
    name = known_hosts_name(settings)
    files = [
        path
        for setting in ("userknownhostsfile", "globalknownhostsfile")
        for path in (_setting(settings, setting) or "").split()
    ]
    keys: dict[str, str] = {}
    for path in files:
        if not Path(path).is_file():
            continue
        result = run([SSH_KEYGEN, "-F", name, "-l", "-f", path], None, None, ())
        if result.returncode:
            continue
        marked = False
        for line in result.stdout.splitlines():
            fields = line.split()
            if line.startswith("#"):
                # `# Host lab found: line 2 REVOKED`, or `CA`, names the key of
                # the next line, which is no host key of the machine.
                marked = fields[-1] in ("CA", "REVOKED")
            elif len(fields) >= 3 and not marked:
                # The comment of a key follows its fingerprint.
                keys.setdefault(fields[1], fields[2])
    for kind in (*HOST_KEY_TYPES, *keys):
        if kind in keys:
            return kind, keys[kind]
    return None


def prepare(
    machine: Machine,
    rule: tuple[str, str, str, str],
    run: Callable[..., subprocess.CompletedProcess[str]] = _run,
) -> list[str]:
    """Make a machine whose Remote Login is on ready for the engine.

    :param rule: the `sudo` rule as the `file` record holds it: its content,
        with `{account}` for the account, its path, its mode, and its owner and
        group as `chown` takes them.
    :param run: how to run a command, for the tests.
    :return: what each step found or did, for the report.
    :raises BootstrapError: when a step fails.
    """
    assert machine.host is not None
    host = machine.host

    def ssh(
        *options: str,
        command: Sequence[str],
        input: str | None = None,
        env: Mapping[str, str] | None = None,
        secrets: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        argv = [SSH, *FIRST_CONTACT, *options, "-T", "--", host, shlex.join(command)]
        return run(argv, input, env, secrets)

    def key_login() -> bool:
        return ssh("-o", "BatchMode=yes", command=["/usr/bin/true"]).returncode == 0

    done = []
    settings = run([SSH, "-G", "--", host], None, None, ()).stdout
    account_name = _setting(settings, "user")
    account = next(
        (account for account in machine.accounts if account.name == account_name),
        None,
    )
    if key_login():
        done.append("The key of the controller logs in.")
    else:
        if account is None or not isinstance(account.password, SecretReference):
            msg = (
                f"{machine.name}: the inventory gives no password for {account_name},"
                " the account of the connection."
            )
            raise BootstrapError(msg)
        key = public_key(settings)
        with askpass_program(account.password) as program:
            result = ssh(
                *PASSWORD_LOGIN,
                command=["/bin/sh", "-c", INSTALL_KEY_SCRIPT, "inframac", key],
                env={"SSH_ASKPASS": str(program), "SSH_ASKPASS_REQUIRE": "force"},
            )
        if result.returncode != 0 or not key_login():
            msg = f"{machine.name}: cannot install the key: {result.stderr.strip()}"
            raise BootstrapError(msg)
        done.append("Installed the key of the controller, with the password.")
    pinned = pinned_host_key(settings, run)
    if pinned is None:
        done.append(f"known_hosts pins no host key for {known_hosts_name(settings)}.")
    else:
        kind, fingerprint = pinned
        done.append(
            f"known_hosts pins the host key {fingerprint} ({kind}). Compare it with"
            f" the output of `ssh-keygen -lf /etc/ssh/ssh_host_{kind.lower()}_key.pub`"
            " at the screen of the machine."
        )
    probe, _ = BASIC_FACTS["full-disk-access"]
    if ssh("-o", "BatchMode=yes", command=probe).returncode == 0:
        done.append("The SSH session has full disk access.")
    else:
        done.append(
            "The SSH session has no full disk access, so the records of the"
            " sandboxed apps report ✋ blocked. Turn on"
            f" {REMOTE_LOGIN_FULL_DISK_ACCESS}."
        )
    sudo = ssh("-o", "BatchMode=yes", command=["/usr/bin/sudo", "-n", "/usr/bin/true"])
    if sudo.returncode == 0:
        done.append("sudo runs with no password.")
        return done
    if account is None or account.password is None:
        msg = f"{machine.name}: sudo needs the password of {account_name}."
        raise BootstrapError(msg)
    content, path, mode, owners = rule
    content = content.replace(ACCOUNT_PLACEHOLDER, str(account_name))
    password = account.password.reveal()
    result = ssh(
        "-o",
        "BatchMode=yes",
        command=[
            "/usr/bin/sudo",
            "-S",
            "-p",
            "",
            "--",
            "/bin/sh",
            "-c",
            INSTALL_RULE_SCRIPT,
            "inframac",
            path,
            mode,
            owners,
        ],
        input=f"{password}\n{content}",
        secrets=(password,),
    )
    check = ssh("-o", "BatchMode=yes", command=["/usr/bin/sudo", "-n", "/usr/bin/true"])
    if result.returncode != 0 or check.returncode != 0:
        msg = f"{machine.name}: cannot install the sudo rule: {result.stderr.strip()}"
        raise BootstrapError(msg)
    done.append(f"Installed the sudo rule {path}, checked by visudo.")
    logging.info(f"{machine.name}: ready for the engine.")
    return done
