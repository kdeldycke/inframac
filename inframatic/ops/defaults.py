"""Defaults records: one key of a preferences domain.

```{code-block} toml
[[defaults]]
domain = "com.apple.screencapture"
key = "location-screenshot"
value = "~/Downloads"
roles = ["owner"]
macos = ">=27.2.1"
```

The fact of a domain is the output of `defaults export {domain} -`, read for
every domain of a scope in one round trip and compared key by key. A key is
written with the `defaults` type flag of its TOML type, and an array or a table
as a property list. A string value can name `{home}`, the home folder of the
account on the machine: a `~` stays as written, for the apps that store it.

With `merge = true`, a table sets only the keys it names: the other keys of the
dictionary in the domain stay as they are, like the keys that Finder and Safari
add to the configuration of a toolbar.

`container` names the bundle ID of a sandboxed app. The key is then read and
written by the path of the app's preferences file inside its container, since
`defaults` refuses the domain of some sandboxed apps, like Contacts, by name. A
`container` record must create the container before it.
"""

from __future__ import annotations

import json
import logging
import plistlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, ClassVar, Final
from xml.parsers.expat import ExpatError

from click_extra import deep_merge

from ..engine.plan import PROTECTED_PROCESSES, Status, Step
from ..engine.records import Record
from .containers import container_ready, preferences_folder

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


DEFAULTS: Final = "/usr/bin/defaults"
"""The `defaults` command of the system."""

HOME_PLACEHOLDER: Final = "{home}"
"""Stands for the home folder of the account in a string value."""

NOT_IN_XML: Final = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
"""The characters that XML 1.0 forbids, even as character references."""


class _Absent:
    """The state of a key that the domain does not hold."""

    def __repr__(self) -> str:
        return "absent"


ABSENT: Final = _Absent()
"""A key that the domain does not hold, or that the record deletes."""


def same_value(current: Any, desired: Any) -> bool:
    """Whether a value read from a domain equals the value of a record.

    The types must match too: `defaults` stores `true` and `1` differently, and
    an app reads them differently. Dates compare in UTC.
    """
    if isinstance(current, bool) or isinstance(desired, bool):
        return type(current) is type(desired) and current == desired
    if isinstance(current, dict) and isinstance(desired, dict):
        return current.keys() == desired.keys() and all(
            same_value(current[key], desired[key]) for key in current
        )
    if isinstance(current, (list, tuple)) and isinstance(desired, (list, tuple)):
        return len(current) == len(desired) and all(
            same_value(a, b) for a, b in zip(current, desired, strict=True)
        )
    if isinstance(current, datetime) and isinstance(desired, datetime):
        return _utc(current) == _utc(desired)
    return type(current) is type(desired) and current == desired


def holds_value(current: Any, desired: Any) -> bool:
    """Whether a value read from a domain holds each key that `desired` names.

    A dictionary nested in `desired` compares the same way, and the keys that
    `desired` does not name are ignored. Any other value compares with
    {func}`same_value`, so a list must match whole.
    """
    if isinstance(current, dict) and isinstance(desired, dict):
        return all(
            key in current and holds_value(current[key], value)
            for key, value in desired.items()
        )
    return same_value(current, desired)


def _utc(moment: datetime) -> datetime:
    """A date as naive UTC, the way `plistlib` reads one."""
    if moment.tzinfo is None:
        return moment
    return moment.astimezone(UTC).replace(tzinfo=None)


def _with_home(value: Any, home: str) -> Any:
    """`value` with each `{home}` of its strings replaced by `home`."""
    if isinstance(value, str):
        return value.replace(HOME_PLACEHOLDER, home)
    if isinstance(value, list):
        return [_with_home(item, home) for item in value]
    if isinstance(value, dict):
        return {key: _with_home(item, home) for key, item in value.items()}
    return value


def _check_type(value: Any) -> None:
    """Refuse a TOML value that a property list cannot hold, like a bare time.

    :raises ValueError: on an unsupported type.
    """
    if isinstance(value, (bool, int, float, str, datetime)):
        return
    if isinstance(value, list):
        for item in value:
            _check_type(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            _check_type(item)
        return
    msg = f"a property list cannot hold {type(value).__name__} values."
    raise ValueError(msg)


def typed_value(value: Any) -> list[str]:
    """The arguments of `defaults write` that set `value`, type flag first."""
    if isinstance(value, bool):
        return ["-bool", "true" if value else "false"]
    if isinstance(value, int):
        return ["-int", str(value)]
    if isinstance(value, float):
        return ["-float", repr(value)]
    if isinstance(value, str):
        return ["-string", value]
    if isinstance(value, datetime):
        return ["-date", _utc(value).strftime("%Y-%m-%d %H:%M:%S +0000")]
    # An array or a dictionary goes whole, as the XML of its property list.
    document = plistlib.dumps(value, fmt=plistlib.FMT_XML).decode("UTF-8")
    start = document.index('<plist version="1.0">') + len('<plist version="1.0">')
    end = document.rindex("</plist>")
    return [document[start:end].strip()]


def show(value: Any) -> str:
    """A short form of a value, for the report."""
    if value is ABSENT:
        return "(absent)"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        text = json.dumps(value, default=str, ensure_ascii=False)
    else:
        text = str(value)
    return text if len(text) <= 60 else text[:59] + "…"


def parse_export(output: str) -> dict[str, Any]:
    """The domain that `defaults export` printed.

    macOS stores some strings with control characters, like the map ID of the
    time zone city in `/Library/Preferences/.GlobalPreferences`, and `defaults
    export` prints them as they are, which XML forbids. Each such character
    reads as U+FFFD, so that the other keys of the domain still compare.

    :raises ValueError: when the output holds no property list, or one that does
        not parse.
    """
    start = output.find("<?xml")
    if start < 0:
        msg = f"defaults export printed no property list: {output.strip()[:200]}"
        raise ValueError(msg)
    document = NOT_IN_XML.sub("\ufffd", output[start:])
    try:
        domain = plistlib.loads(document.encode("UTF-8"))
    except ExpatError as ex:
        msg = f"defaults export printed a property list that does not parse: {ex}."
        raise ValueError(msg) from None
    if not isinstance(domain, dict):
        msg = "defaults export printed a property list that is not a dictionary."
        raise TypeError(msg)
    return domain


@dataclass(frozen=True, kw_only=True)
class DefaultsRecord(Record):
    """One key of a preferences domain."""

    kind: ClassVar[str] = "defaults"

    domain: str
    """The domain, like `com.apple.finder`, or `NSGlobalDomain`."""

    key: str
    """The key in the domain."""

    value: Any = None
    """The value of the key. Leave it out with `absent`."""

    absent: bool = False
    """Delete the key instead of setting it."""

    merge: bool = False
    """Compare and write only the keys of `value`, a table.

    The keys of the dictionary that `value` does not name keep the value that
    the domain holds. A nested table merges the same way.
    """

    current_host: bool = False
    """Use the domain of the current host, like `defaults -currentHost`."""

    container: str | None = None
    """The bundle ID of the sandboxed app whose container holds the domain."""

    restart: tuple[str, ...] = ()
    """Processes to restart after a change, so that they read it, like `Dock`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.absent == (self.value is not None):
            msg = "a defaults record sets either value or absent = true."
            raise ValueError(msg)
        if self.value is not None:
            _check_type(self.value)
        if self.merge and not isinstance(self.value, dict):
            msg = "merge = true needs a table as value."
            raise ValueError(msg)
        protected = sorted(set(self.restart) & PROTECTED_PROCESSES)
        if protected:
            msg = f"cannot restart {', '.join(protected)}: it can carry the run."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("defaults", self.container, self.domain, self.current_host, self.key)

    @property
    def id(self) -> str:
        host = "@current-host" if self.current_host else ""
        where = f"{self.container}/" if self.container else ""
        return f"defaults:{where}{self.domain}{host}:{self.key}"

    def address(self, scope: Scope) -> str:
        """The domain as `defaults` takes it: a name, or a path in a container."""
        if self.container:
            return f"{preferences_folder(scope.home, self.container)}/{self.domain}"
        return self.domain

    def _export_argv(self, address: str) -> tuple[str, ...]:
        host = ("-currentHost",) if self.current_host else ()
        return (DEFAULTS, *host, "export", address, "-")

    def _fact_key(self, scope: Scope, address: str) -> tuple[Any, ...]:
        return ("defaults", scope.account, address, self.current_host)

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Export each domain of `records` once, in one round trip."""
        wanted: dict[tuple[Any, ...], tuple[str, ...]] = {}
        for record in records:
            assert isinstance(record, DefaultsRecord)
            try:
                address = record.address(scope)
            except LookupError:
                # resolve() reports the missing account.
                continue
            fact_key = record._fact_key(scope, address)
            if not scope.facts.known(fact_key):
                wanted[fact_key] = record._export_argv(address)
        if not wanted:
            return
        results = scope.target.run_batch(list(wanted.values()), account=scope.run_as)
        for fact_key, result in zip(wanted, results, strict=True):
            scope.facts.store(fact_key, result)

    def _read_domain(self, scope: Scope, address: str) -> dict[str, Any]:
        """The domain at `address`, from the cache that {meth}`prefetch` fills."""
        fact_key = self._fact_key(scope, address)
        result = scope.facts.value(
            fact_key,
            lambda: scope.target.run_batch(
                [self._export_argv(address)], account=scope.run_as
            )[0],
        )
        if not result.ok:
            msg = f"defaults export {address} failed: {result.stdout.strip()[:200]}"
            raise LookupError(msg)
        return parse_export(result.stdout)

    def resolve(self, scope: Scope) -> Outcome:
        if self.container and not container_ready(scope, self.container):
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"No container for {self.container}: a container record must"
                " create it first.",
            )
        address = self.address(scope)
        fact_key = self._fact_key(scope, address)
        desired = ABSENT if self.absent else _with_home(self.value, scope.home)
        planned = scope.facts.planned.get((*fact_key, self.key), None)
        if planned is not None:
            current = planned
        elif self.container and not container_ready(
            scope, self.container, planned=False
        ):
            # The container comes from a change planned before this record: the
            # domain is empty until it runs.
            current = ABSENT
        else:
            try:
                domain = self._read_domain(scope, address)
            except (TypeError, ValueError) as ex:
                return scope.outcome(self, Status.ERROR, note=str(ex))
            current = domain.get(self.key, ABSENT)
        shown = current
        written = desired
        if self.merge and isinstance(current, dict) and isinstance(desired, dict):
            in_sync = holds_value(current, desired)
            # The write keeps the keys that the record does not name, and the
            # report shows only the keys that it names.
            written = deep_merge(current, desired)
            shown = {key: current[key] for key in desired if key in current}
        elif current is ABSENT or desired is ABSENT:
            in_sync = current is desired
        else:
            in_sync = same_value(current, desired)
        if in_sync:
            return scope.outcome(
                self, Status.OK, current=show(shown), desired=show(desired)
            )
        scope.facts.planned[(*fact_key, self.key)] = written
        host = ("-currentHost",) if self.current_host else ()
        if desired is ABSENT:
            argv = (DEFAULTS, *host, "delete", address, self.key)
        else:
            argv = (DEFAULTS, *host, "write", address, self.key, *typed_value(written))
        logging.debug(
            f"{scope.machine}: {self.id} plans {show(shown)} -> {show(desired)}."
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=show(shown),
            desired=show(desired),
            steps=(
                Step(argv, root=self.root, account=None if self.root else scope.run_as),
            ),
            restart=self.restart,
        )
