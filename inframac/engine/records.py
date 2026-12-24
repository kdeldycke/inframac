"""Records: the desired state of a machine, as data.

A record file is TOML. Each top-level key names a kind of record and holds an
array of tables, one per record:

```{code-block} toml
[[defaults]]
domain = "com.apple.finder"
key = "ShowStatusBar"
value = true
roles = ["owner", "admin"]
```

The keys every kind shares are the fields of {class}`Record`. Each kind adds
its own, and the loader refuses a key that no field declares, so a typo fails
the load instead of being ignored.

A record that a test on a Mac revised stays in its file, whole, with `retired`
and the results of the tests in `tested`:

```{code-block} toml
[[defaults]]
domain = "org.example.weather"
key = "Radar"
value = true
roles = ["owner"]
retired = "0.4.0"
tested = { "27.2.1" = "ignored" }
```

No run applies it, unless the `revive` of a machine file names it, like on a
Mac whose version of macOS still reads its key. Its ID stays known, so a `skip`
or `after` pattern that names it does not stop the load: see
{func}`load_records`.
"""

from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import MISSING, dataclass, field, fields
from fnmatch import fnmatchcase
from typing import Any, ClassVar, Final

from .facts import CHECKS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from .plan import Outcome, Scope


VERDICTS: Final = ("ignored", "works")
"""The results of a test of a record on a Mac: `works` when the setting had its
effect, `ignored` when macOS did not act on it."""


class RecordError(ValueError):
    """A record file that does not load."""


@dataclass(frozen=True, kw_only=True)
class Record:
    """The fields every kind of record shares."""

    kind: ClassVar[str]
    """The top-level key of the record files that holds this kind."""

    opens_scope: ClassVar[bool] = False
    """Whether the record creates the scope that other records act on, like an
    account. `apply` runs the changes of such records first, then plans the
    other records again, against the scope they created."""

    source: str
    """Where the record comes from, like `finder.toml#3`, for messages."""

    roles: tuple[str, ...]
    """The roles that apply the record.

    Machine roles and account roles combine: a record that names an account
    role applies to each account holding one of them, on a machine holding one
    of its machine roles, if it names any. A record that names only machine
    roles applies once per machine.
    """

    when: tuple[str, ...] = ()
    """Facts that must hold for the record to apply. When one does not, the
    record is skipped: it does not concern the machine."""

    gates: tuple[str, ...] = ()
    """Facts that must hold before the record can apply. When one does not, the
    record is blocked, and the report names the step to do by hand."""

    macos: str | None = None
    """The macOS versions the record applies to, like `>=27.2.1` or `>=26,<27`.

    A check of a kind that depends on the version of macOS belongs in `resolve`,
    against the `macos-version` fact: `__post_init__` runs when the inventory
    loads, before any machine is known.
    """

    mscp: str | None = None
    """The mSCP rule the record implements, if any."""

    root: bool = False
    """Whether the record writes as root."""

    after: tuple[str, ...] = ()
    """Glob patterns of the IDs of the records that must run before this one.

    They must be of the same kind, since the kinds already run in order: like a
    Terminal profile set as the default after the record that imports it.
    """

    retired: str | None = None
    """The release of inframac that retired the record, like `0.4.0`.

    A run leaves a retired record out, unless the `revive` of a machine file
    names it.
    """

    successor: str | None = None
    """The ID of the record that replaces a retired record, if any."""

    tested: dict[str, str] = field(default_factory=dict)
    """The result of each test of the record on a Mac, by version of macOS, like
    `{"27.2.1": "ignored"}`: one of {data}`VERDICTS`."""

    def __post_init__(self) -> None:
        """Refuse a gate or a condition that names no check, a bad range, and a
        bad retirement or test result."""
        unknown = sorted((set(self.when) | set(self.gates)) - set(CHECKS))
        if unknown:
            msg = f"unknown checks {', '.join(unknown)}."
            raise ValueError(msg)
        if self.macos is not None:
            macos_matches("0", self.macos)
        if not self.roles:
            msg = "a record needs at least one role."
            raise ValueError(msg)
        if self.retired is not None and not _RELEASE.match(str(self.retired)):
            msg = f"retired {self.retired!r} is not a release, like 0.4.0."
            raise ValueError(msg)
        if self.successor is not None and self.retired is None:
            msg = "successor needs retired."
            raise ValueError(msg)
        if not isinstance(self.tested, dict):
            msg = 'tested must be a table, like { "27.2.1" = "works" }.'
            raise TypeError(msg)
        for version, verdict in self.tested.items():
            if not _VERSION.match(version):
                msg = f"tested {version!r} is not a version of macOS, like 27.2.1."
                raise ValueError(msg)
            if verdict not in VERDICTS:
                msg = (
                    f"tested {version}: {verdict!r} is not one of"
                    f" {', '.join(VERDICTS)}."
                )
                raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        """What the record sets."""
        raise NotImplementedError

    @property
    def identities(self) -> tuple[tuple[Any, ...], ...]:
        """Each thing that the record sets: two records that share one conflict.

        It is the identity alone, unless the kind names more, like a `json`
        record, which names each key it sets. A thing also conflicts with each
        thing that it holds, like a whole key with one key of its table.
        """
        return (self.identity,)

    @property
    def id(self) -> str:
        """The name of the record in reports, and for `--only`."""
        raise NotImplementedError

    def names(self, account: str) -> bool:
        """Whether the record acts on the machine for `account`, like the access
        list that lets it in. A run of one account keeps such records."""
        return False

    def held_by_accounts(self, axes: Mapping[str, str]) -> bool:
        """Whether the accounts of a machine hold the record.

        A record of machine roles sets the state of each account too, like the
        preferences of the account that connects. A kind that acts on the
        machine alone, like the launchd domain of the system, says so, and the
        records of its accounts then never meet it.

        :param axes: the axis of each role, `machine` or `account`.
        """
        return True

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the state that `records` need in as few round trips as possible.

        The engine calls it once per scope, before it resolves any of them.
        Nothing to do by default.
        """

    def resolve(self, scope: Scope) -> Outcome:
        """Compare the state of `scope` with the record, and plan the change."""
        raise NotImplementedError

    def after_run(self, scope: Scope, outcome: Outcome) -> None:
        """Check the machine once an apply ran its changes. Nothing by default.

        A record that guards what other records change, like a checkout that a
        run must leave alone, marks its outcome failed here.
        """


def _field_names(record_type: type[Record]) -> dict[str, bool]:
    """The TOML keys a kind accepts, each mapped to whether it is required."""
    return {
        field.name.replace("_", "-"): field.default is MISSING
        and field.default_factory is MISSING
        for field in fields(record_type)
        if field.init and field.name != "source"
    }


def _tuple_fields(record_type: type[Record]) -> set[str]:
    """The fields of a kind that hold a tuple, which a TOML array fills."""
    return {
        field.name
        for field in fields(record_type)
        if str(field.type).startswith("tuple")
    }


def load_records(
    files: Iterable[tuple[str, str]],
    kinds: Mapping[str, type[Record]],
    documents: Iterable[tuple[str, Mapping[str, Any]]] = (),
    skip: Sequence[str] = (),
    revive: Sequence[str] = (),
    *,
    retired: bool = False,
) -> list[Record]:
    """Load the records of TOML files, in the order they run.

    The records run kind by kind, in the order of `kinds`: a TOML file keeps
    the order of the tables of one array, but not the order between two arrays.
    Within a kind, the records run file by file, then in file order, except that
    a record runs after the records its `after` names.

    A retired record runs only when `revive` names it. A `skip` or `after`
    pattern that names only retired records logs a warning, since nothing runs
    in their place. It is an error when one of them has a successor: the pattern
    must then name the successor, or the setting it covered would run unseen.

    :param files: `(name, text)` pairs.
    :param kinds: the record class of each kind, by its top-level key, in the
        order the kinds run.
    :param documents: `(name, document)` pairs of TOML already parsed, like the
        record tables of a machine of the inventory. They come after `files`.
    :param skip: glob patterns of the IDs of the records of `files` to leave
        out, after the order of `after`. The records of `documents` stay, so a
        machine file can set a key in place of the package.
    :param revive: glob patterns of the IDs of the retired records to run.
    :param retired: keep each retired record, like the docs, which show them.
    :raises RecordError: on a TOML error, an unknown kind or key, a missing
        key, a pattern of `skip` that names no record of `files`, a pattern of
        `revive` that names no retired record, a pattern that names a retired
        record with a successor, or a successor that names no current record.
    """
    records: list[Record] = []
    for name, text in files:
        try:
            parsed = tomllib.loads(text)
        except tomllib.TOMLDecodeError as ex:
            msg = f"{name}: {ex}"
            raise RecordError(msg) from None
        records.extend(_document_records(name, parsed, kinds))
    package = list(records)
    for name, document in documents:
        records.extend(_document_records(name, document, kinds))
    revived: set[int] = set()
    for pattern in revive:
        matches = {
            id(record)
            for record in records
            if record.retired is not None and fnmatchcase(record.id, pattern)
        }
        if not matches:
            msg = f"revive {pattern!r} names no retired record."
            raise RecordError(msg)
        revived |= matches
    current = {record.id for record in records if record.retired is None}
    for record in records:
        if record.successor is not None and record.successor not in current:
            msg = (
                f"{record.source}: successor {record.successor!r} names no"
                " current record."
            )
            raise RecordError(msg)
    gone = [
        record
        for record in records
        if record.retired is not None and id(record) not in revived
    ]
    gone_ids = {id(record) for record in gone}
    left_out: set[int] = set()
    for pattern in skip:
        matches = [record for record in package if fnmatchcase(record.id, pattern)]
        if not matches:
            msg = f"skip {pattern!r} names no record."
            raise RecordError(msg)
        if all(id(record) in gone_ids for record in matches):
            _name_retired(f"skip {pattern!r}", matches)
        left_out |= {id(record) for record in matches}
    if not retired:
        records = [record for record in records if id(record) not in gone_ids]
    rank = {kind: position for position, kind in enumerate(kinds)}
    ordered = _follow(
        sorted(records, key=lambda record: rank[record.kind]),
        () if retired else gone,
    )
    return [record for record in ordered if id(record) not in left_out]


def _name_retired(where: str, matches: Sequence[Record]) -> None:
    """Warn that the pattern of `where` names only retired records, or refuse it
    when one of them has a successor.

    :raises RecordError: when one of `matches` has a successor.
    """
    first = matches[0]
    successors = sorted({record.successor for record in matches if record.successor})
    if successors:
        msg = (
            f"{where} names {first.id}, retired in {first.retired}: name"
            f" {' or '.join(successors)} instead."
        )
        raise RecordError(msg)
    if len({record.id for record in matches}) == 1:
        logging.warning(
            f"{where} names {first.id}, retired in {first.retired}: delete the pattern."
        )
    else:
        logging.warning(
            f"{where} names only retired records, like {first.id}: delete the pattern."
        )


def _document_records(
    name: str, document: Mapping[str, Any], kinds: Mapping[str, type[Record]]
) -> list[Record]:
    """The records of one TOML document, in file order.

    :raises RecordError: on an unknown kind or key, or a missing key.
    """
    records: list[Record] = []
    for kind, tables in document.items():
        record_type = kinds.get(kind)
        if record_type is None:
            msg = f"{name}: unknown kind of record {kind!r}."
            raise RecordError(msg)
        if not isinstance(tables, list):
            msg = f"{name}: {kind} must be an array of tables, like [[{kind}]]."
            raise RecordError(msg)
        accepted = _field_names(record_type)
        tuple_fields = _tuple_fields(record_type)
        for index, table in enumerate(tables, start=1):
            source = f"{name}#{kind}{index}"
            unknown = sorted(set(table) - set(accepted))
            if unknown:
                msg = f"{source}: unknown keys {', '.join(unknown)}."
                raise RecordError(msg)
            missing = sorted(
                key
                for key, required in accepted.items()
                if required and key not in table
            )
            if missing:
                msg = f"{source}: missing keys {', '.join(missing)}."
                raise RecordError(msg)
            values = {key.replace("-", "_"): value for key, value in table.items()}
            for field_name in tuple_fields & set(values):
                if not isinstance(values[field_name], list):
                    key = field_name.replace("_", "-")
                    msg = f"{source}: {key} must be an array."
                    raise RecordError(msg)
                values[field_name] = tuple(values[field_name])
            try:
                records.append(record_type(source=source, **values))
            except (TypeError, ValueError) as ex:
                msg = f"{source}: {ex}"
                raise RecordError(msg) from None
    return records


def _follow(records: Sequence[Record], gone: Sequence[Record] = ()) -> list[Record]:
    """`records` in order, but each one after the records that its `after` names.

    :param gone: the retired records that the run leaves out. A pattern that
        names only some of them orders nothing: see {func}`_name_retired`.
    :raises RecordError: on a pattern that names no record, a record of another
        kind, or a cycle.
    """
    ids = [record.id for record in records]
    placed: list[Record] = []
    done: set[int] = set()
    visiting: set[int] = set()

    def place(index: int) -> None:
        if index in done:
            return
        record = records[index]
        if index in visiting:
            msg = f"{record.source}: its after makes a cycle."
            raise RecordError(msg)
        visiting.add(index)
        for pattern in record.after:
            matches = [
                other
                for other, name in enumerate(ids)
                if other != index and fnmatchcase(name, pattern)
            ]
            if not matches:
                named = [other for other in gone if fnmatchcase(other.id, pattern)]
                if not named:
                    msg = f"{record.source}: after {pattern!r} names no record."
                    raise RecordError(msg)
                _name_retired(f"{record.source}: after {pattern!r}", named)
            for other in matches:
                if records[other].kind != record.kind:
                    msg = (
                        f"{record.source}: after names {records[other].source},"
                        " of another kind."
                    )
                    raise RecordError(msg)
                place(other)
        visiting.discard(index)
        done.add(index)
        placed.append(record)

    for index in range(len(records)):
        place(index)
    return placed


_RELEASE = re.compile(r"^\d+\.\d+\.\d+$")
"""A release of inframac, like `0.4.0`."""

_VERSION = re.compile(r"^\d+(?:\.\d+){0,2}$")
"""A version of macOS, like `27.2.1`."""

_VERSION_CLAUSE = re.compile(r"^(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+)*)$")


def _version_tuple(version: str) -> tuple[int, ...]:
    """`27.2.1` as `(27, 2, 1)`, with the missing trailing parts as `0`.

    `sw_vers` leaves out a patch part of 0: a report says that it printed `10.14`
    on macOS 10.14.0.
    """
    parts = tuple(int(part) for part in version.split("."))
    return parts + (0,) * (3 - len(parts))


def retirement(record: Record) -> str:
    """The release that retired `record`, and the results of its tests, for the
    report of a run that revives it."""
    results = ", ".join(
        f"{verdict} on macOS {version}"
        for version, verdict in sorted(
            record.tested.items(), key=lambda item: _version_tuple(item[0])
        )
    )
    return f"Retired in {record.retired}" + (f": {results}." if results else ".")


def macos_matches(version: str, spec: str) -> bool:
    """Whether macOS `version` satisfies every clause of `spec`.

    :param spec: comma-separated clauses like `>=27.2.1` or `>=26,<27`.
    :raises RecordError: on a clause that does not parse.
    """
    current = _version_tuple(version)
    for clause in spec.split(","):
        match = _VERSION_CLAUSE.match(clause.strip())
        if not match:
            msg = f"Cannot read the macOS range {spec!r}."
            raise RecordError(msg)
        operator, bound = match.groups()
        limit = _version_tuple(bound)
        if not {
            ">=": current >= limit,
            "<=": current <= limit,
            "==": current == limit,
            "!=": current != limit,
            ">": current > limit,
            "<": current < limit,
        }[operator]:
            return False
    return True
