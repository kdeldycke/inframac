"""Surveys of the `defaults` domains of a machine: `capture` and `learn`.

`capture` exports the domains that the records name on a reference machine,
then lists the keys that no record names and the values that differ from the
records. `learn` exports domains before and after a change made by hand, and
prints the keys that the change set as records, ready to paste in a file.
"""

from __future__ import annotations

import json
import plistlib
import re
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from typing import Any, Final

from ..engine.facts import Facts
from ..engine.plan import Scope
from .defaults import (
    ABSENT,
    DEFAULTS,
    DefaultsRecord,
    decode,
    parse_export,
    show,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Roles
    from ..engine.records import Record
    from ..inventory import Machine
    from ..transport.base import Target


NO_RECORD: Final = "(no record)"
"""What `capture` shows for a key that no record names."""

BARE_KEY_RE: Final = re.compile(r"^[A-Za-z0-9_-]+$")
"""A TOML key that needs no quotes."""


def capture(
    machine: Machine,
    target: Target,
    records: Sequence[Record],
    roles: Roles,
    patterns: Sequence[str] = (),
) -> list[list[str]]:
    """Compare the domains that the records name with a reference machine.

    :param patterns: keep only the domains that match one of these globs.
    :return: rows of account, domain, key, value on the machine, and value of
        the record or {data}`NO_RECORD`.
    """
    facts = Facts(target)
    scopes: dict[str | None, Scope] = {}
    groups: dict[tuple[Any, ...], list[DefaultsRecord]] = {}
    for record in records:
        if not isinstance(record, DefaultsRecord):
            continue
        if patterns and not any(fnmatchcase(record.domain, p) for p in patterns):
            continue
        for account in roles.scopes(record, machine):
            scope = scopes.setdefault(
                account, Scope(machine.name, target, facts, account)
            )
            address = record.address(scope)
            group_key = (account, address, record.current_host)
            groups.setdefault(group_key, []).append(record)
    rows: list[list[str]] = []
    for (account, address, _), group in groups.items():
        scope = scopes[account]
        try:
            domain = group[0].read_domain(scope, address)
        except (LookupError, TypeError, ValueError):
            continue
        covered: set[str] = set()
        for record in group:
            desired = ABSENT if record.absent else record.value
            for key in record.keys_in(domain):
                covered.add(key)
                in_sync, _, part = record.compare(domain.get(key, ABSENT), desired)
                if not in_sync:
                    rows.append([
                        account or "",
                        record.domain,
                        key,
                        show(part),
                        show(desired),
                    ])
        rows.extend(
            [account or "", group[0].domain, key, show(value), NO_RECORD]
            for key, value in sorted(domain.items())
            if key not in covered
        )
    return rows


def domain_names(target: Target, *, account: str | None = None) -> list[str]:
    """Every domain of the account, as `defaults domains` lists them."""
    result = target.run([DEFAULTS, "domains"], account=account)
    names = [name.strip() for name in result.stdout.split(",") if name.strip()]
    return ["NSGlobalDomain", *names]


def export(
    target: Target,
    domains: Sequence[str],
    *,
    current_host: bool = False,
    account: str | None = None,
) -> dict[str, dict[str, Any]]:
    """The content of each domain, in one round trip."""
    host = ("-currentHost",) if current_host else ()
    results = target.run_batch(
        [(DEFAULTS, *host, "export", domain, "-") for domain in domains],
        account=account,
    )
    exported: dict[str, dict[str, Any]] = {}
    for domain, result in zip(domains, results, strict=True):
        try:
            exported[domain] = parse_export(result.stdout) if result.ok else {}
        except (TypeError, ValueError):
            exported[domain] = {}
    return exported


def changes(
    before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]
) -> list[tuple[str, str, Any]]:
    """The keys that differ between two exports, as `(domain, key, new value)`.

    A key that the change deleted has {data}`~inframatic.ops.defaults.ABSENT` as
    its new value.
    """
    found: list[tuple[str, str, Any]] = []
    for domain in sorted(set(before) | set(after)):
        old, new = before.get(domain, {}), after.get(domain, {})
        for key in sorted(set(old) | set(new)):
            value = new.get(key, ABSENT)
            if key not in old or value is ABSENT or old[key] != value:
                found.append((domain, key, value))
    return found


def toml_key(name: str) -> str:
    """A TOML key, quoted when it needs to be."""
    return name if BARE_KEY_RE.match(name) else json.dumps(name, ensure_ascii=False)


def toml_value(value: Any) -> str:
    """A value as TOML writes it inline.

    :raises TypeError: on a value that TOML cannot hold, like bytes.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=UTC)
        return moment.isoformat()
    if isinstance(value, plistlib.UID):
        return f'{{ "CF$UID" = {value.data} }}'
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        pairs = ", ".join(f"{toml_key(k)} = {toml_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    msg = f"TOML cannot hold a {type(value).__name__} value."
    raise TypeError(msg)


def as_records(found: Sequence[tuple[str, str, Any]], *, current_host: bool) -> str:
    """The changed keys as `defaults` records, with roles to choose."""
    blocks = []
    for domain, key, value in found:
        lines = [
            "[[defaults]]",
            f"domain = {toml_value(domain)}",
            *(["current-host = true"] if current_host else []),
            f"key = {toml_value(key)}",
        ]
        if value is ABSENT:
            lines.append("absent = true")
        else:
            encoding = None
            if isinstance(value, bytes):
                encoding, value = _decoded(value)
                if encoding is None:
                    blocks.append(
                        f"# {domain} {key}: a data value that is neither JSON nor a"
                        " property list: save it in a value file."
                    )
                    continue
                lines.append(f'encoding = "{encoding}"')
            try:
                lines.append(f"value = {toml_value(value)}")
            except TypeError:
                blocks.append(
                    f"# {domain} {key}: a value that holds data: save it in a value"
                    " file."
                )
                continue
        lines.append('roles = ["owner"]')
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n" if blocks else ""


def _decoded(data: bytes) -> tuple[str | None, Any]:
    """The encoding of a `data` value that a record can hold, and its content."""
    for encoding in ("binary-plist", "json"):
        try:
            return encoding, decode(data, encoding)
        except ValueError:
            continue
    return None, data
