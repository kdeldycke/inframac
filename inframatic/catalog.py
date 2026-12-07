"""The catalog of the services of macOS, and the versions of macOS that ship them.

It says what each service does and what starts it.

The catalog is data, in `inframatic/data/services/`: one TOML file per family of
services, like Siri or iCloud. A file holds the name of its family, what the
family does and what turning it off costs, then one table per service, keyed by
its kind and its launchd label:

```{code-block} toml
name = "iCloud, CloudKit and sync"
does = "Syncs iCloud Drive, the CloudKit containers of the apps, and the keychain."
cost = "iCloud, the sync of the apps and the CloudKit updates of XProtect stop."

[daemon."com.apple.cloudd"]
# XProtect gets its data through CloudKit: `inframatic update` starts this
# daemon for its run.
program = "/System/Library/PrivateFrameworks/CloudKitDaemon.framework/Support/cloudd"
starts = ["on demand"]
added = "27.2.1"
first-seen = "27.2.1"
```

A `daemon` runs once for the machine, an `agent` in the session of each
account, so a label can be both. `starts` and `sessions` come from the property
list of the service. `added` is the oldest version of macOS that a scan found
the service on, and `removed` the first version that a scan found it gone from:
`scans.toml` lists each version scanned, so an `added` equal to the oldest one
only bounds the version that brought the service. `first-seen` is the first
version on which a survey saw the service run.

The comment right below the header of a table holds the notes of the service,
in MyST Markdown: what no scan reads, like a behavior seen on a Mac, a measure
or a report upstream. A line of `#` alone separates two paragraphs. The notes go
on the page of the service, so a relative link in them starts from
`docs/services/`. `--update` writes the notes back as they are. A comment
anywhere else stops the load, since the written form would lose it.

The choices of the roles, like the services that a server turns off, stay in
the records: the pages of the catalog read them from there.
"""

from __future__ import annotations

import json
import re
import tomllib
from copy import deepcopy
from dataclasses import dataclass, field, replace
from importlib.resources import files
from pathlib import Path
from typing import Any, Final

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from .engine.plan import Roles
    from .engine.records import Record
    from .ops.launchd import Survey


OFF_MARK: Final = "❎"
"""The mark of a role that turns a service off, on the page of the catalog."""

ON_MARK: Final = "✅"
"""The mark of a role that turns a service on, on the page of the catalog."""

SIP_CAUTION: Final = (
    "```{caution}\n"
    "While SIP is on, launchd loads the services of macOS whatever their override,"
    " and refuses to stop them: a record that turns this one off reports blocked."
    " See [SIP on or off](../tutorials/server.md#sip-on-or-off).\n"
    "```"
)
"""The warning of the page of each service of macOS, whose label SIP protects."""

KINDS: Final = ("daemon", "agent")
"""The kinds of services, in the order of the files."""

SCANS_FILE: Final = "scans.toml"
"""The file of the catalog that lists the versions of macOS scanned."""

OTHER: Final = "other"
"""The family of the services that no family names yet."""

FAMILY_KEYS: Final = frozenset({"name", "does", "cost", *KINDS})

ENTRY_KEYS: Final = frozenset({
    "program",
    "starts",
    "sessions",
    "added",
    "removed",
    "first-seen",
    "role",
})

VERSION_RE: Final = re.compile(r"^\d+(\.\d+){0,2}$")

HEADER_RE: Final = re.compile(
    rf'^\[(?P<kind>{"|".join(KINDS)})\.(?P<label>"[^"\\]*")\]$'
)
"""The header of the table of a service, as {func}`dump_family` writes it."""

PAGE_FOLDER: Final = "services"
"""The folder of the pages of the services, in `docs/`."""

FACTS_CLASS: Final = "service-facts"
"""The class of the facts of a page, whose paths `docs/_static/custom.css` wraps."""

SOURCE_FOLDER: Final = "inframatic/data/services"
"""The folder of the catalog in a checkout, which the edit link of a page opens."""


class CatalogError(ValueError):
    """A catalog file that does not load."""


def version_key(version: str) -> tuple[int, ...]:
    """`27.2` as `(27, 2, 0)`, for comparisons."""
    parts = tuple(int(part) for part in version.split("."))
    return parts + (0,) * (3 - len(parts))


@dataclass
class Entry:
    """A service of macOS."""

    kind: str
    """`daemon` or `agent`."""

    label: str

    program: str = ""

    starts: tuple[str, ...] = ()
    """What starts the service, like `at load` or `on demand`."""

    sessions: tuple[str, ...] = ()
    """The sessions an agent loads in, like `Aqua`."""

    added: str | None = None
    """The oldest version of macOS that a scan found the service on."""

    removed: str | None = None
    """The first version of macOS that a scan found the service gone from."""

    first_seen: str | None = None
    """The first version of macOS on which a survey saw the service run."""

    role: str | None = None
    """What the service does."""

    notes: str = ""
    """The notes of the service in MyST Markdown, from the comment below its header."""


@dataclass
class Family:
    """A family of services, from one file of the catalog."""

    key: str
    """The name of the file, without its extension."""

    name: str
    does: str
    """What the family does."""

    cost: str
    """What turning the family off costs."""

    entries: dict[tuple[str, str], Entry] = field(default_factory=dict)
    """The services of the family, by kind and label."""


@dataclass
class Catalog:
    """Every family of services, and the versions of macOS scanned."""

    families: dict[str, Family]
    scans: list[str] = field(default_factory=list)

    def find(self, kind: str, label: str) -> tuple[Family, Entry] | None:
        """The family and the entry of a service, if the catalog holds it."""
        for family in self.families.values():
            entry = family.entries.get((kind, label))
            if entry is not None:
                return family, entry
        return None

    def family_of(self, label: str) -> Family | None:
        """The family of a label, whatever its kind."""
        for kind in KINDS:
            found = self.find(kind, label)
            if found:
                return found[0]
        return None


def default_folder() -> Path:
    """The folder of the catalog in the package."""
    return Path(str(files("inframatic") / "data" / "services"))


def _strings(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        msg = f"{where} must be an array of strings."
        raise CatalogError(msg)
    return tuple(value)


def _version(value: Any, where: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not VERSION_RE.match(value):
        msg = f"{where} must be a version of macOS, like 27.2.1."
        raise CatalogError(msg)
    return value


def _notes(key: str, text: str) -> dict[tuple[str, str], str]:
    """The notes of each service of a file, by kind and label.

    The notes are the comment lines right below the header of a table, without
    their `#` and the space after it.

    :raises CatalogError: on a comment anywhere else, which {func}`dump_family`
        would drop.
    """
    found: dict[tuple[str, str], list[str]] = {}
    block: list[str] | None = None
    for number, line in enumerate(text.splitlines(), 1):
        header = HEADER_RE.match(line)
        if header:
            block = found.setdefault((header["kind"], json.loads(header["label"])), [])
        elif line.startswith("#"):
            if block is None:
                msg = (
                    f"{key}.toml, line {number}: a comment can only hold the notes of"
                    " a service, right below the header of its table."
                )
                raise CatalogError(msg)
            block.append(line.removeprefix("#").removeprefix(" "))
        else:
            block = None
    return {service: "\n".join(lines) for service, lines in found.items() if lines}


def parse_family(key: str, text: str) -> Family:
    """Read one file of the catalog.

    :raises CatalogError: on a TOML error, an unknown key, a bad value, or a
        comment that is not the notes of a service.
    """
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as ex:
        msg = f"{key}.toml: {ex}"
        raise CatalogError(msg) from None
    unknown = sorted(set(document) - FAMILY_KEYS)
    if unknown:
        msg = f"{key}.toml: unknown keys {', '.join(unknown)}."
        raise CatalogError(msg)
    for name in ("name", "does", "cost"):
        if not isinstance(document.get(name), str):
            msg = f"{key}.toml needs {name}, a string."
            raise CatalogError(msg)
    family = Family(key, document["name"], document["does"], document["cost"])
    notes = _notes(key, text)
    for kind in KINDS:
        for label, table in document.get(kind, {}).items():
            where = f"{key}.toml: {kind} {label}"
            unknown = sorted(set(table) - ENTRY_KEYS)
            if unknown:
                msg = f"{where}: unknown keys {', '.join(unknown)}."
                raise CatalogError(msg)
            family.entries[kind, label] = Entry(
                kind,
                label,
                str(table.get("program", "")),
                _strings(table.get("starts", []), f"{where}: starts"),
                _strings(table.get("sessions", []), f"{where}: sessions"),
                _version(table.get("added"), f"{where}: added"),
                _version(table.get("removed"), f"{where}: removed"),
                _version(table.get("first-seen"), f"{where}: first-seen"),
                table.get("role"),
                notes.get((kind, label), ""),
            )
    return family


def load_catalog(folder: Path | None = None) -> Catalog:
    """Read every file of the catalog.

    :raises CatalogError: on a file that does not load, or a service that two
        families hold.
    """
    folder = folder or default_folder()
    families = {}
    owners: dict[tuple[str, str], str] = {}
    for path in sorted(folder.glob("*.toml")):
        if path.name == SCANS_FILE:
            continue
        family = parse_family(path.stem, path.read_text(encoding="UTF-8"))
        for key in family.entries:
            if key in owners:
                msg = f"{key[0]} {key[1]} is in {owners[key]}.toml and {path.name}."
                raise CatalogError(msg)
            owners[key] = path.stem
        families[family.key] = family
    scans: list[str] = []
    scans_path = folder / SCANS_FILE
    if scans_path.exists():
        document = tomllib.loads(scans_path.read_text(encoding="UTF-8"))
        scans = [
            str(_version(version, f"{SCANS_FILE}: versions"))
            for version in document.get("versions", [])
        ]
    return Catalog(families, scans)


def _string(text: str) -> str:
    """A TOML basic string: JSON escapes are valid TOML escapes."""
    return json.dumps(text, ensure_ascii=False)


def _array(values: Sequence[str]) -> str:
    return "[" + ", ".join(_string(value) for value in values) + "]"


def dump_family(family: Family) -> str:
    """The text of the file of a family, with its services in label order."""
    lines = [
        f"name = {_string(family.name)}",
        f"does = {_string(family.does)}",
        f"cost = {_string(family.cost)}",
    ]
    for kind in KINDS:
        for (entry_kind, label), entry in sorted(family.entries.items()):
            if entry_kind != kind:
                continue
            lines.extend(("", f"[{kind}.{_string(label)}]"))
            if entry.notes:
                lines.extend(
                    f"# {line}" if line else "#" for line in entry.notes.split("\n")
                )
            if entry.program:
                lines.append(f"program = {_string(entry.program)}")
            if entry.starts:
                lines.append(f"starts = {_array(entry.starts)}")
            if entry.sessions:
                lines.append(f"sessions = {_array(entry.sessions)}")
            for key, value in (
                ("added", entry.added),
                ("removed", entry.removed),
                ("first-seen", entry.first_seen),
                ("role", entry.role),
            ):
                if value is not None:
                    lines.append(f"{key} = {_string(value)}")
    return "\n".join(lines) + "\n"


def dump_scans(scans: Sequence[str]) -> str:
    """The text of the file of the versions scanned."""
    return (
        "# The versions of macOS that a scan of the services read.\n"
        f"versions = {_array(scans)}\n"
    )


def _write_texts(folder: Path, texts: Mapping[str, str]) -> list[Path]:
    """Write each file of `texts`, by name, whose text changed.

    :return: the files written.
    """
    written = []
    for name, text in sorted(texts.items()):
        path = folder / name
        if not path.exists() or path.read_text(encoding="UTF-8") != text:
            path.write_text(text, encoding="UTF-8")
            written.append(path)
    return written


def write_catalog(catalog: Catalog, folder: Path) -> list[Path]:
    """Write each file of the catalog whose text changed.

    :return: the files written.
    """
    texts = {
        f"{key}.toml": dump_family(family) for key, family in catalog.families.items()
    }
    texts[SCANS_FILE] = dump_scans(catalog.scans)
    return _write_texts(folder, texts)


def merge(catalog: Catalog, survey: Survey) -> tuple[Catalog, list[list[str]]]:
    """The catalog with what a survey found, and a row per change.

    A service that the catalog lacks goes to the family {data}`OTHER`. No scan
    of the catalog found it, so it gets as `removed` the oldest version scanned
    after the survey, if any. A service of the catalog that the version of the
    survey no longer ships gets that version as `removed`, once it was added
    before. With processes, the survey also sets the `first-seen` of each
    service that runs.

    :return: the new catalog, and rows of change, kind, label and detail.
    """
    catalog = deepcopy(catalog)
    version = survey.version
    key = version_key(version)
    changes: list[list[str]] = []
    if OTHER not in catalog.families:
        catalog.families[OTHER] = Family(
            OTHER,
            "Other",
            "Services that no family names yet.",
            "Unknown until a family names them.",
        )
    shipped = {(plist.kind, plist.label): plist for plist in survey.plists}
    later = [scan for scan in catalog.scans if version_key(scan) > key]
    gone = min(later, key=version_key) if later else None
    for (kind, label), plist in sorted(shipped.items()):
        found = catalog.find(kind, label)
        if found is None:
            catalog.families[OTHER].entries[kind, label] = Entry(
                kind, label, plist.program, plist.starts, plist.sessions, version, gone
            )
            detail = f"shipped by {version}" + (f", gone from {gone}" if gone else "")
            changes.append(["new", kind, label, detail])
            continue
        family, entry = found
        updated = entry
        if not entry.added or key < version_key(entry.added):
            updated = replace(updated, added=version)
            changes.append(["added", kind, label, f"{entry.added} -> {version}"])
        if entry.removed and key >= version_key(entry.removed):
            updated = replace(updated, removed=None)
            changes.append(["back", kind, label, f"shipped again by {version}"])
        if (plist.program, plist.starts, plist.sessions) != (
            entry.program,
            entry.starts,
            entry.sessions,
        ) and (not catalog.scans or key >= max(map(version_key, catalog.scans))):
            updated = replace(
                updated,
                program=plist.program,
                starts=plist.starts,
                sessions=plist.sessions,
            )
            changes.append(["changed", kind, label, f"as of {version}"])
        family.entries[kind, label] = updated
    for family in catalog.families.values():
        for (kind, label), entry in family.entries.items():
            if (kind, label) in shipped or not entry.added:
                continue
            if key > version_key(entry.added) and (
                entry.removed is None or key < version_key(entry.removed)
            ):
                family.entries[kind, label] = replace(entry, removed=version)
                changes.append(["removed", kind, label, f"gone from {version}"])
    for label in survey.running:
        for kind in KINDS:
            found = catalog.find(kind, label)
            if found is None:
                continue
            family, entry = found
            if entry.first_seen is None or key < version_key(entry.first_seen):
                family.entries[kind, label] = replace(entry, first_seen=version)
                changes.append(["seen", kind, label, f"runs on {version}"])
    if version not in catalog.scans:
        catalog.scans = sorted({*catalog.scans, version}, key=version_key)
    return catalog, changes


def off_for(records: Iterable[Record]) -> dict[tuple[str, str], list[str]]:
    """The roles whose `service` records turn each service off, by kind and label.

    A record of machine roles only acts on a daemon, and one that names an
    account role on an agent.
    """
    from .engine.run import bundled_roles  # noqa: PLC0415
    from .ops.services import ServiceRecord  # noqa: PLC0415

    axes = bundled_roles().axes
    found: dict[tuple[str, str], list[str]] = {}
    for record in records:
        if isinstance(record, ServiceRecord) and not record.enabled:
            account = any(axes.get(role) == "account" for role in record.roles)
            kind = "agent" if account else "daemon"
            found.setdefault((kind, record.label), []).append(" ".join(record.roles))
    return found


def _added(entry: Entry, oldest: str | None) -> str:
    """When macOS shipped a service, for the page."""
    if entry.added is None:
        text = ""
    elif entry.added == oldest:
        text = f"{entry.added} or earlier"
    else:
        text = entry.added
    if entry.removed:
        text += f", removed in {entry.removed}"
    return text


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _row(cells: Iterable[str]) -> str:
    """A row of a Markdown table."""
    return "| " + " | ".join(_cell(cell) for cell in cells) + " |"


def _target(family: Family) -> str:
    """The target of the section of a family, on the page of the catalog."""
    return f"{PAGE_FOLDER}-{family.key}"


def role_marks(
    records: Iterable[Record], roles: Roles
) -> dict[str, dict[str, set[bool]]]:
    """Whether each role turns each service on or off, by label, then by role.

    :return: the `enabled` values of the `service` records that each role
        applies, inheritance included.
    """
    from .ops.services import ServiceRecord  # noqa: PLC0415

    marks: dict[str, dict[str, set[bool]]] = {}
    for record in records:
        if isinstance(record, ServiceRecord):
            for role in roles.applying(record):
                marks.setdefault(record.label, {}).setdefault(role, set()).add(
                    record.enabled
                )
    return marks


def _role_name(roles: Roles, role: str) -> str:
    """A role, led by its emoji."""
    return " ".join(filter(None, (roles.emojis.get(role), f"`{role}`")))


def role_legend() -> str:
    """The key of the role columns of the page of the catalog, in Markdown."""
    from .engine.run import bundled_roles  # noqa: PLC0415

    roles = bundled_roles()
    names = [f"[{_role_name(roles, role)}](roles.md#{role})" for role in roles.axes]
    return (
        f"Each table has a column per role: {', '.join(names[:-1])} and {names[-1]}."
        f" {OFF_MARK} marks a role that turns the service off, and {ON_MARK} a role"
        " that turns it on. A role also gets the marks of the roles that it"
        " includes."
    )


def render_page(catalog: Catalog, records: Iterable[Record]) -> str:
    """The tables of the page of the catalog, one per family, in Markdown.

    Each label links to the page of its service, in {data}`PAGE_FOLDER`, and
    each role gets a column, under its emoji, with its {data}`OFF_MARK` or
    {data}`ON_MARK`.
    """
    from .engine.run import bundled_roles  # noqa: PLC0415

    roles = bundled_roles()
    marks = role_marks(records, roles)
    headers = [
        f"[{roles.emojis.get(role, role)}](roles.md#{role})" for role in roles.axes
    ]
    order = sorted(
        catalog.families.values(), key=lambda family: (family.key == OTHER, family.name)
    )
    lines: list[str] = []
    for family in order:
        if not family.entries:
            continue
        lines.extend((
            f"({_target(family)})=",
            f"## {family.name}",
            "",
            f"{family.does} {family.cost}",
            "",
            _row(("Service", *headers)),
            _row((":------", *(":-:" for _ in headers))),
        ))
        for label in sorted({label for _, label in family.entries}):
            found = marks.get(label, {})
            lines.append(
                _row((
                    f"[`{label}`]({PAGE_FOLDER}/{label}.md)",
                    *(
                        " ".join(
                            mark
                            for enabled, mark in ((True, ON_MARK), (False, OFF_MARK))
                            if enabled in found.get(role, set())
                        )
                        for role in roles.axes
                    ),
                ))
            )
        lines.append("")
    return "\n".join(lines)


def _facts(
    found: Sequence[tuple[Family, Entry]],
    off: Mapping[tuple[str, str], list[str]],
    oldest: str | None,
) -> str:
    """The facts of a service, as a definition list.

    A fact that differs between the kinds of a label gets one definition per
    kind, led by the kind.
    """
    facts = {
        "Family": [
            f"{{ref}}`{family.name} <{_target(family)}>`" for family, _ in found
        ],
        "Program": [
            f"`{entry.program}`" if entry.program else "" for _, entry in found
        ],
        "Starts": [", ".join(entry.starts) for _, entry in found],
        "Sessions": [
            ", ".join(f"`{session}`" for session in entry.sessions)
            for _, entry in found
        ],
        "Added": [_added(entry, oldest) for _, entry in found],
        "First seen": [entry.first_seen or "" for _, entry in found],
        "Off for": [
            "; ".join(
                ", ".join(f"`{role}`" for role in roles.split())
                for roles in off.get((entry.kind, entry.label), [])
            )
            or "No role"
            for _, entry in found
        ],
    }
    lines = ["Kind", f": {' and '.join(entry.kind for _, entry in found)}"]
    for term, values in facts.items():
        if len(set(values)) == 1:
            definitions = [value for value in values[:1] if value]
        else:
            definitions = [
                f"{entry.kind}: {value}"
                for (_, entry), value in zip(found, values, strict=True)
                if value
            ]
        if definitions:
            lines.extend(("", term, *(f": {definition}" for definition in definitions)))
    return f"```{{container}} {FACTS_CLASS}\n" + "\n".join(lines) + "\n```"


def _service_page(
    label: str,
    found: Sequence[tuple[Family, Entry]],
    off: Mapping[tuple[str, str], list[str]],
    oldest: str | None,
    *,
    sip: bool,
) -> str:
    """The page of the service of `label`, from its entry of each kind."""
    blocks = [
        f"---\norphan: true\nedit-path: {SOURCE_FOLDER}/{found[0][0].key}.toml\n---",
        f"# {{octicon}}`server` {label}",
    ]
    roles = dict.fromkeys(entry.role for _, entry in found if entry.role)
    if roles:
        blocks.append(" ".join(roles))
    if sip:
        blocks.append(SIP_CAUTION)
    blocks.append(_facts(found, off, oldest))
    blocks.extend(entry.notes.strip() for _, entry in found if entry.notes.strip())
    return "\n\n".join(blocks) + "\n"


def service_pages(catalog: Catalog, records: Iterable[Record]) -> dict[str, str]:
    """The page of each service of the catalog, in MyST Markdown, by label.

    A page opens on the role of the service. For a service of macOS, it then
    warns that launchd keeps the service on while SIP is on. A definition list
    gives the facts of each kind of the label, and the notes of the catalog
    close the page.

    The page of a service is an orphan: no table of contents lists the hundreds
    of pages, and the page of the catalog links to each one. Its `edit-path`
    names the file of the catalog that holds its notes, for its edit link.
    """
    from .ops.services import MACOS_PREFIX  # noqa: PLC0415

    off = off_for(records)
    oldest = min(catalog.scans, key=version_key) if catalog.scans else None
    services: dict[str, list[tuple[Family, Entry]]] = {}
    for family in catalog.families.values():
        for (_, label), entry in family.entries.items():
            services.setdefault(label, []).append((family, entry))
    return {
        label: _service_page(
            label,
            sorted(found, key=lambda pair: KINDS.index(pair[1].kind)),
            off,
            oldest,
            sip=label.startswith(MACOS_PREFIX),
        )
        for label, found in sorted(services.items())
    }


def write_pages(pages: Mapping[str, str], folder: Path) -> list[Path]:
    """Write the page of each service into `folder`, by label.

    Delete the page of each service that left the catalog: the folder holds the
    pages alone.

    :return: the files written or deleted.
    """
    folder.mkdir(parents=True, exist_ok=True)
    gone = [path for path in sorted(folder.glob("*.md")) if path.stem not in pages]
    for path in gone:
        path.unlink()
    return gone + _write_texts(
        folder, {f"{label}.md": text for label, text in pages.items()}
    )


INSTANCE_RE: Final = re.compile(
    r"\.(?:\d+\.\d+|[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})$"
)
"""The suffix that launchd adds to the label of an app or of a session, like the
process numbers of `application.com.apple.Notes.1234.5678`."""

APP_PREFIX: Final = "application."
"""The start of the label of an app that runs."""


@dataclass
class Running:
    """A service that runs, in one or more domains."""

    kind: str
    label: str
    family: str
    """The name of its family, `Apps` for an app, or `Not in the catalog`."""

    runs_for: set[str] = field(default_factory=set)
    """`system`, or the accounts whose sessions run it."""

    pids: set[int] = field(default_factory=set)

    rss_kb: int = 0
    """The resident memory of its processes, in KiB."""


def running(catalog: Catalog, survey: Survey) -> list[Running]:
    """Each service that runs on the machine of `survey`, with its family and memory.

    The instances of an app or of a session count as one service.
    """
    memory = {process.pid: process.rss_kb for process in survey.processes}
    found: dict[tuple[str, str], Running] = {}
    for domain, services in survey.domains.items():
        kind = "daemon" if domain == "system" else "agent"
        if domain == "system":
            who = "system"
        else:
            uid = int(domain.rsplit("/", 1)[-1])
            who = survey.accounts.get(uid, str(uid))
        for pid, raw in services.items():
            label = INSTANCE_RE.sub("", raw)
            item = found.get((kind, label))
            if item is None:
                if label.startswith(APP_PREFIX):
                    family = "Apps"
                else:
                    entry = catalog.find(kind, label)
                    family = entry[0].name if entry else "Not in the catalog"
                item = found[kind, label] = Running(kind, label, family)
            item.runs_for.add(who)
            if pid not in item.pids:
                item.pids.add(pid)
                item.rss_kb += memory.get(pid, 0)
    return sorted(found.values(), key=lambda item: (item.family, -item.rss_kb))
