"""Plans: what each record changes on a machine, in order.

{func}`plan_machine` selects the records that the roles of a machine and of its
accounts apply, refuses two records that set the same thing, then resolves each
record against the facts. A record resolves to an {class}`Outcome`: in sync, a
change with the {class}`Step` list that makes it, blocked on a gate, or skipped.
"""

from __future__ import annotations

import logging
import tomllib
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from fnmatch import fnmatchcase
from typing import Final

from ..inventory import Account, Machine
from .facts import CHECKS
from .records import RecordError, macos_matches, retirement

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from ..transport.base import Target
    from .facts import Facts
    from .records import Record


class Status(StrEnum):
    """Where a record stands on a machine."""

    OK = "ok"
    """The machine holds the state of the record."""

    CHANGE = "change"
    """The machine differs from the record: the plan changes it."""

    BLOCKED = "blocked"
    """A gate of the record does not hold: a step remains to do by hand."""

    SKIPPED = "skipped"
    """The record does not concern this machine or this account."""

    ERROR = "error"
    """The record could not be planned."""

    APPLIED = "applied"
    """The change ran, and its read-back matches the record."""

    FAILED = "failed"
    """The change did not run, or its read-back differs from the record."""


DRIFT: Final = frozenset({Status.CHANGE, Status.ERROR})
"""The statuses that make `check` exit with `1`."""

FAILURES: Final = frozenset({Status.ERROR, Status.FAILED})
"""The statuses that make `apply` exit with `1`."""

NEEDS_ROOT: Final = "Needs root: run without --no-sudo."
"""The note of what `--no-sudo` skips: a record that writes as root, or a change
with a step that runs as root."""

PROTECTED_PROCESSES: Final = frozenset({"SecretAgent", "Terminal", "iTerm2", "sshd"})
"""Processes a record may not restart: each one can carry the run itself."""


@dataclass(frozen=True)
class Step:
    """One command of a change."""

    argv: tuple[str, ...]
    """The command, starting with an absolute path."""

    root: bool = False
    """Run as root."""

    account: str | None = None
    """Run as this account. `None` keeps the account of the connection."""

    input: str | None = None
    """Text for the command's stdin."""

    ok_codes: frozenset[int] = frozenset({0})
    """The exit codes that count as success."""

    timeout: float | None = None
    """Seconds before the command is stopped. `None` takes the run's default."""

    secrets: tuple[str, ...] = ()
    """Values to mask in the log and in the report, like a password on stdin."""

    controller: bool = False
    """Run on the controller, not on the machine: like a call to the API of a
    service, or a signature from a key that the controller alone holds."""

    @property
    def batchable(self) -> bool:
        """Whether the step can share a script with its neighbors."""
        return (
            self.input is None
            and self.timeout is None
            and not self.secrets
            and not self.controller
        )


@dataclass
class Outcome:
    """Where one record stands on one scope, and what changes it."""

    record: Record | None
    """The record, or `None` for a failure of the whole machine."""

    machine: str
    account: str | None
    status: Status
    current: str = ""
    """The state on the machine, for the report."""

    desired: str = ""
    """The state of the record, for the report."""

    note: str = ""
    """Why the record is blocked, skipped or failed, or the release that retired a
    record that a machine file revives."""

    steps: tuple[Step, ...] = ()
    """The commands of the change."""

    restart: tuple[str, ...] = ()
    """Processes to restart once the change ran, so that they read it."""

    memo: object = None
    """What a record keeps from its plan for its check after the run."""


@dataclass
class Scope:
    """Where a record applies: a machine, or one of its accounts."""

    machine: str
    target: Target
    facts: Facts
    account: str | None
    """The account the record applies to. `None` for a machine-wide record."""

    inventory: Machine | None = None
    """The machine file, for the records that read it, like the password of an
    account."""

    @property
    def connection_account(self) -> str | None:
        """The account the commands run as by default."""
        whoami = self.facts.basics().get("whoami")
        return None if whoami is None else str(whoami)

    @property
    def run_as(self) -> str | None:
        """The account to pass to `sudo -u`, or `None` for the connection's."""
        if self.account is None or self.account == self.connection_account:
            return None
        return self.account

    @property
    def home(self) -> str:
        """The home folder of the account of the scope."""
        account = self.account or self.connection_account
        if account is None:
            msg = f"{self.machine}: cannot tell the account of the connection."
            raise LookupError(msg)
        return self.facts.home(account)

    def outcome(
        self,
        record: Record,
        status: Status,
        *,
        current: str = "",
        desired: str = "",
        note: str = "",
        steps: tuple[Step, ...] = (),
        restart: tuple[str, ...] = (),
    ) -> Outcome:
        """An outcome of `record` on this scope."""
        return Outcome(
            record,
            self.machine,
            self.account,
            status,
            current=current,
            desired=desired,
            note=note,
            steps=steps,
            restart=restart,
        )


@dataclass(frozen=True)
class Roles:
    """The roles of `roles.toml`: their axis, their includes and their emoji."""

    axes: dict[str, str]
    """`machine` or `account`, by role."""

    includes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """The roles each role brings with it."""

    emojis: dict[str, str] = field(default_factory=dict)
    """The emoji that names each role in the columns of the documentation."""

    @classmethod
    def load(cls, text: str) -> Roles:
        """Read `roles.toml`.

        :raises RecordError: on an unknown axis, an included role that is not
            defined, or an emoji that is not a string.
        """
        document = tomllib.loads(text)
        axes: dict[str, str] = {}
        includes: dict[str, tuple[str, ...]] = {}
        emojis: dict[str, str] = {}
        for name, table in document.items():
            axis = table.get("axis")
            if axis not in {"machine", "account"}:
                msg = f"roles.toml: role {name!r} needs an axis, machine or account."
                raise RecordError(msg)
            axes[name] = axis
            includes[name] = tuple(table.get("includes", ()))
            if "emoji" in table:
                if not isinstance(table["emoji"], str):
                    msg = f"roles.toml: the emoji of role {name!r} must be a string."
                    raise RecordError(msg)
                emojis[name] = table["emoji"]
        for name, included in includes.items():
            for other in included:
                if axes.get(other) != axes[name]:
                    msg = (
                        f"roles.toml: {name} includes {other!r},"
                        f" not a {axes[name]} role."
                    )
                    raise RecordError(msg)
        return cls(axes, includes, emojis)

    def expand(self, roles: Iterable[str]) -> set[str]:
        """`roles` with every role they include, at any depth.

        :raises RecordError: on a role that `roles.toml` does not define.
        """
        expanded: set[str] = set()
        pending = list(roles)
        while pending:
            role = pending.pop()
            if role not in self.axes:
                msg = f"Unknown role {role!r}."
                raise RecordError(msg)
            if role not in expanded:
                expanded.add(role)
                pending.extend(self.includes.get(role, ()))
        return expanded

    def scopes(self, record: Record, machine: Machine) -> list[str | None]:
        """The accounts of `machine` that `record` applies to.

        `[None]` stands for the machine itself, for a record that names no
        account role.
        """
        machine_roles = {
            role for role in record.roles if self.axes.get(role) == "machine"
        }
        account_roles = {
            role for role in record.roles if self.axes.get(role) == "account"
        }
        if machine_roles and not machine_roles & self.expand(machine.roles):
            return []
        if not account_roles:
            return [None] if machine_roles else []
        return [
            account.name
            for account in machine.accounts
            if account_roles & self.expand(account.roles)
        ]

    def applying(self, record: Record) -> list[str]:
        """The roles that apply `record`, in the order of `roles.toml`.

        A machine role applies a record that acts on the machine itself. An
        account role applies a record that acts on an account of that role, on a
        machine of any role. Both count the roles that they include, like `ci`
        the records of `server`.
        """
        machine_roles = [role for role, axis in self.axes.items() if axis == "machine"]
        found = []
        for role, axis in self.axes.items():
            if axis == "machine":
                applies = None in self.scopes(record, Machine(role, (role,), "local"))
            else:
                accounts = (Account(role, (role,)),)
                applies = any(
                    role
                    in self.scopes(
                        record, Machine(host, (host,), "local", accounts=accounts)
                    )
                    for host in machine_roles
                )
            if applies:
                found.append(role)
        return found


def select(
    records: Sequence[Record],
    *,
    only: Sequence[str] = (),
    skip: Sequence[str] = (),
    roles: Sequence[str] = (),
) -> list[Record]:
    """Keep the records that `--only`, `--skip` and `--role` select.

    :param only: glob patterns matched against the record IDs. Empty keeps all.
    :param skip: glob patterns of the record IDs to leave out, after `only`.
    :param roles: keep the records that name one of these roles. Empty keeps all.
    """
    return [
        record
        for record in records
        if (not only or any(fnmatchcase(record.id, pattern) for pattern in only))
        and not any(fnmatchcase(record.id, pattern) for pattern in skip)
        and (not roles or set(roles) & set(record.roles))
    ]


def named_roles(
    records: Iterable[Record], roles: Roles
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The machine roles, then the account roles, that `records` name, in the order
    of `roles.toml`."""
    named = {role for record in records for role in record.roles}

    def of(axis: str) -> tuple[str, ...]:
        return tuple(
            role
            for role, found in roles.axes.items()
            if found == axis and role in named
        )

    return of("machine"), of("account")


def machine_of_records(
    records: Iterable[Record],
    roles: Roles,
    *,
    name: str,
    account: str,
    skip: tuple[str, ...] = (),
) -> Machine:
    """A Mac with the roles that `records` name, which no inventory describes.

    The Mac takes their machine roles, and its account `account` their account
    roles. {func}`conflicts` tells whether the records agree on it.
    """
    machine_roles, account_roles = named_roles(records, roles)
    return Machine(
        name=name,
        roles=machine_roles,
        transport="local",
        accounts=(Account(account, account_roles),) if account_roles else (),
        skip=skip,
    )


def covers(first: tuple[object, ...], second: tuple[object, ...]) -> bool:
    """Whether two things that records set overlap: they are the same, or one
    holds the other, like a whole key of a domain and one key of its table."""
    shorter, longer = sorted((first, second), key=len)
    return longer[: len(shorter)] == shorter


class _Owners:
    """The records that set each thing of each scope, from the pairs of a record
    and the account of a scope where it applies."""

    def __init__(self, pairs: Iterable[tuple[Record, str | None]]) -> None:
        self.exact: dict[tuple[object, ...], list[Record]] = defaultdict(list)
        """The records of each thing, by the account and the identity."""
        self.below: dict[tuple[object, ...], list[Record]] = defaultdict(list)
        """The records of the things that each thing holds."""
        for record, account in pairs:
            for identity in record.identities:
                thing = (account, *identity)
                self.exact[thing].append(record)
                for end in range(2, len(thing)):
                    self.below[thing[:end]].append(record)

    def rivals(self, record: Record, account: str | None) -> list[Record]:
        """The other records that set a thing of `record` on the scope of
        `account`, or a thing that holds it, or a thing that it holds."""
        found: list[Record] = []
        for identity in record.identities:
            thing = (account, *identity)
            candidates = [*self.exact[thing], *self.below[thing]]
            for end in range(2, len(thing)):
                candidates.extend(self.exact.get(thing[:end], ()))
            for other in candidates:
                if other is not record and all(other is not seen for seen in found):
                    found.append(other)
        return found


def conflicts(
    records: Sequence[Record], roles: Roles, machine: Machine
) -> list[list[Record]]:
    """The groups of `records` that set the same thing on the same scope of
    `machine`, each group once. {func}`plan_machine` resolves each record of such
    a group to an error."""
    pairs = [
        (record, account)
        for record in records
        for account in roles.scopes(record, machine)
    ]
    owners = _Owners(pairs)
    order = {id(record): index for index, record in enumerate(records)}
    groups: list[list[Record]] = []
    for record, account in pairs:
        rivals = owners.rivals(record, account)
        if not rivals:
            continue
        group = sorted([record, *rivals], key=lambda member: order[id(member)])
        if all(group != seen for seen in groups):
            groups.append(group)
    return groups


def plan_machine(
    machine: Machine,
    target: Target,
    facts: Facts,
    records: Sequence[Record],
    roles: Roles,
    *,
    sudo: bool = True,
) -> list[Outcome]:
    """Resolve every record that applies to `machine`, in order.

    Two records that set the same thing on the same scope both resolve to an
    error, whatever their values: the records disagree, or one of them is
    redundant. A thing holds the things below it, like a key of a domain and
    each key of its table: a record of the key conflicts with a record of one of
    these keys, and two records of two different keys of the table do not.

    :param sudo: resolve the records that write as root. `False` skips them
        with {data}`NEEDS_ROOT`, and reads none of them, since a record that
        writes as root also reads as root.
    """
    scopes: dict[str | None, Scope] = {}
    pairs: list[tuple[Record, Scope]] = []
    for record in records:
        for account in roles.scopes(record, machine):
            if account not in scopes:
                scopes[account] = Scope(machine.name, target, facts, account, machine)
            pairs.append((record, scopes[account]))

    owners = _Owners((record, scope.account) for record, scope in pairs)

    by_kind: dict[tuple[str | None, type[Record]], list[Record]] = defaultdict(list)
    for record, scope in pairs:
        if sudo or not record.root:
            by_kind[(scope.account, type(record))].append(record)
    for (account, record_type), group in by_kind.items():
        try:
            record_type.prefetch(scopes[account], group)
        except (LookupError, ValueError) as ex:
            # Each record reads its own state again, and reports the error.
            logging.debug(
                f"{machine.name}: prefetch of {record_type.kind} failed: {ex}"
            )

    outcomes = []
    for record, scope in pairs:
        rivals = owners.rivals(record, scope.account)
        if rivals:
            others = ", ".join(other.source for other in rivals)
            outcomes.append(
                scope.outcome(record, Status.ERROR, note=f"Conflicts with {others}.")
            )
            continue
        if record.root and not sudo:
            outcomes.append(scope.outcome(record, Status.SKIPPED, note=NEEDS_ROOT))
            continue
        outcomes.append(resolve(record, scope))
    return outcomes


def resolve(record: Record, scope: Scope) -> Outcome:
    """Check the range, conditions and gates of `record`, then resolve it.

    A record of an account that the plan creates, which a record that opens its
    scope marks under `("account", name)` in the planned facts, waits for it. A
    record of an account that the machine lacks, and that the plan does not
    create, is blocked.
    """
    if scope.account is not None and not record.opens_scope:
        if scope.facts.planned.get(("account", scope.account)):
            return scope.outcome(
                record,
                Status.BLOCKED,
                note=f"Waits for the account {scope.account}, which this run"
                " creates first.",
            )
        if not has_account(scope, scope.account):
            return scope.outcome(
                record,
                Status.BLOCKED,
                note=f"The machine has no account {scope.account}.",
            )
    basics = scope.facts.basics()
    if record.macos:
        version = basics.get("macos-version")
        if not version:
            return scope.outcome(record, Status.ERROR, note="Unknown macOS version.")
        if not macos_matches(version, record.macos):
            return scope.outcome(
                record, Status.SKIPPED, note=f"macOS {version} is not {record.macos}."
            )
    for name in record.when:
        if CHECKS[name].test(scope) is not True:
            return scope.outcome(record, Status.SKIPPED, note=f"Not {name}.")
    for name in record.gates:
        if CHECKS[name].test(scope) is not True:
            return scope.outcome(
                record, Status.BLOCKED, note=f"{name}: {CHECKS[name].manual_step}"
            )
    try:
        outcome = record.resolve(scope)
    except (LookupError, RecordError) as ex:
        return scope.outcome(record, Status.ERROR, note=str(ex))
    if record.retired is not None:
        # A machine file revived the record: the report says what the tests found.
        outcome.note = " ".join(filter(None, (retirement(record), outcome.note)))
    return outcome


def has_account(scope: Scope, name: str) -> bool:
    """Whether the machine has the account `name`, read once per run.

    `Facts.home()` keeps no answer for a missing account, so each record of that
    account would ask the machine again: once per record, over SSH.
    """

    def read() -> bool:
        try:
            scope.facts.home(name)
        except LookupError:
            return False
        return True

    return scope.facts.value(("account", name), read)
