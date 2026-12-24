"""The pages of the documentation that the build writes from the data of the package.

`docs/conf.py` writes the page of each service of the catalog into
`docs/services/`, and the page of each file of records into `docs/records/`,
before Sphinx looks for the sources. Git ignores both folders. The tables of the
catalog and of the records give each role a column, under its emoji.

The page of a file of records follows the file. A comment right above a record
holds the notes of that record, and goes on the page above its TOML. A comment
that a blank line parts from the next record is loose: it goes on the page as a
note, at its place in the file.
"""

from __future__ import annotations

import re
import shlex
import tomllib
from collections import Counter
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Final
from urllib.parse import urlencode

from click_extra import corner_header

from .catalog import KINDS, OTHER, turned_by, version_key, write_texts

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from .catalog import Catalog, Entry, Family
    from .engine.plan import Roles
    from .engine.records import Record


APPLY_MARK: Final = "✔️"
"""The mark of a role that applies a record, on the page of its file."""

DOCS_URL: Final = "https://inframac.run"
"""The published documentation, which `urls.Documentation` of `pyproject.toml`
names too. The status page of a machine links each record there."""

EXAMPLE_HOST: Final = "orchard-mac"
"""The machine of an inventory that the pages name, to run their commands there:
the name that the server tutorial gives its Mac."""

FENCE_RE: Final = re.compile(r"^ {0,3}(`{3,}|~{3,})")
"""The mark that opens or closes a fenced block of Markdown."""

GLOB_RE: Final = re.compile(r"[*?[]")
"""A character that `--only` reads as a part of a glob, like the `[` of a key path
or the `*` of a record of every network service."""

MSCP_FILE: Final = Path(__file__).parent / "data" / "mscp.toml"
"""The macOS rules of one release of mSCP, which `tools/mscp_rules.py` writes."""

MSCP_RELEASE_URL: Final = (
    "https://github.com/usnistgov/macos_security/releases/tag/{release}"
)
"""The page of a release of mSCP."""

OFF_MARK: Final = "🛑"
"""The mark of a role that turns a service off and keeps it off, on the page of
the catalog."""

ON_MARK: Final = "🔒"
"""The mark of a role that turns a service on and keeps it on, on the page of
the catalog."""

SIP_CAUTION: Final = (
    "```{caution}\n"
    "While SIP is on, `launchd` loads the services of macOS whatever their override,"
    " and refuses to stop them, apart from those that its `RemovableServices` lists:"
    " a record that turns off one of the others reports blocked."
    " See [SIP on or off](../tutorials/server.md#sip-on-or-off).\n"
    "```"
)
"""The warning of the page of each service of macOS, whose label SIP protects."""

RECORD_FOLDER: Final = "records"
"""The folder of the pages of the files of records, in `docs/`."""

RECORD_HEADER_RE: Final = re.compile(r"^\[\[(?P<kind>[a-z][a-z-]*)\]\]\s*$")
"""The header of a record: an array of tables named after its kind."""

RECORD_REPORT_FORM: Final = (
    "https://github.com/kdeldycke/inframac/issues/new?template=record-report.yml"
)
"""The issue form that the section of each retired record links to.

The form is `.github/ISSUE_TEMPLATE/record-report.yml`. It asks for the result of
a test of the record on a version of macOS, and for the key scan of that Mac.
"""

RECORD_SOURCE: Final = "inframac/data/records"
"""The folder of the files of records in a checkout, which an edit link opens."""

REPORT_FORM: Final = (
    "https://github.com/kdeldycke/inframac/issues/new?template=service-report.yml"
)
"""The issue form that the page of each service links to.

The form is `.github/ISSUE_TEMPLATE/service-report.yml`. GitHub fills each field of
an issue form from the query parameter named after its `id`.
"""

ROLE_FEATURES_FILE: Final = Path(__file__).parent / "data" / "role-features.toml"
"""What each role gets, for the roles page: see {func}`role_feature_rows`."""

RECORD_CHECK: Final = "`check` the current value of this record:"
"""The line above the `check` command of a record, on the page of its file, like
the line above the `check` command of a service."""

HOST_CHECK: Final = (
    f"`check` the current value of this record on `{EXAMPLE_HOST}`, a machine of"
    " your inventory:"
)
"""The line above a `check` command that names a machine, because a run on this
Mac leaves out its record: see {func}`_run_options`."""

SERVICE_FOLDER: Final = "services"
"""The folder of the pages of the services, in `docs/`."""

SERVICE_SOURCE: Final = "inframac/data/services"
"""The folder of the catalog in a checkout, which the edit link of a page opens."""

SERVICES_FILE: Final = "services.toml"
"""The file of records whose services have pages of their own."""

SETTINGS_FORM: Final = (
    "https://github.com/kdeldycke/inframac/issues/new?template=settings-report.yml"
)
"""The issue form that takes the settings of a Mac, from the line of a page.

The form is `.github/ISSUE_TEMPLATE/settings-report.yml`. The page of each file
of `defaults` records gives a `capture` line, and the records page a `learn`
line: see {func}`learn_call`.
"""

SOURCE_URL: Final = "https://github.com/kdeldycke/inframac/blob/main"
"""The files of the default branch on GitHub, which the *Source* fact of each
record links to. The build writes the pages again from each commit of the branch,
so the lines that each link highlights match the file."""

URL_RE: Final = re.compile(r"(?<![<(`])https?://[^\s<>`]*[^\s<>`.,:;!?)\]]")
"""A bare URL of a comment, without the punctuation that ends its sentence."""

WRAP_CLASS: Final = "wrap-code"
"""A class whose long code wraps, by a rule of `docs/_static/custom.css`."""

RECORD_CLASS: Final = "record"
"""The class of the section of a record. By a rule of `docs/_static/custom.css`,
its title takes the size of a fourth-level heading, where a long ID takes fewer
lines."""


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


def _fence(info: str, body: str) -> str:
    """A fenced block of `body`, with more backticks than any run in `body`."""
    ticks = "`" * max([3, *(len(run) + 1 for run in re.findall(r"`+", body))])
    return f"{ticks}{info}\n{body}\n{ticks}"


def _target(family: Family) -> str:
    """The target of the section of a family, on the page of the catalog."""
    return f"{SERVICE_FOLDER}-{family.key}"


def _role_headers(roles: Roles, root: str) -> list[str]:
    """The header of the column of each role: its emoji, which links to the role.

    :param root: the path from the page to the folder of the roles page.
    """
    return [
        f"[{roles.emojis.get(role, role)}]({root}roles.md#{role})"
        for role in roles.axes
    ]


def role_marks(
    records: Iterable[Record], roles: Roles
) -> dict[str, dict[str, set[bool]]]:
    """Whether each role turns each service on or off, by label, then by role.

    :return: the `enabled` values of the `service` records that each role
        applies, inheritance included.
    """
    from .ops.services import ServiceRecord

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


def _role_link(roles: Roles, role: str, root: str) -> str:
    """A role, led by its emoji, linked to its definition on the roles page.

    :param root: the path from the page to the root of the docs, like `../`.
    """
    return f"[{_role_name(roles, role)}]({root}roles.md#{role})"


def role_legend() -> str:
    """The key of the role columns of the page of the catalog, in Markdown."""
    from .engine.run import bundled_roles

    roles = bundled_roles()
    names = [_role_link(roles, role, "") for role in roles.axes]
    return (
        f"Each table has a column per role: {', '.join(names[:-1])} and {names[-1]}."
        f" {OFF_MARK} marks a role that turns the service off and keeps it off,"
        f" and {ON_MARK} a role that turns it on and keeps it on. A role also gets"
        " the marks of the roles that it includes."
    )


@dataclass(frozen=True)
class Feature:
    """Something that a role gets, made by some records: a row of the roles page."""

    theme: str
    """The group of rows of the feature, like `Privacy`."""

    name: str

    records: tuple[str, ...]
    """Globs of the IDs of the records that make the feature."""

    with_roles: tuple[str, ...] = ()
    """Roles that each of these records names: they tell apart records of one ID,
    like the Dock of an administrator and the Dock of a guest."""

    def matches(self, record: Record) -> bool:
        """Whether `record` makes the feature."""
        return set(self.with_roles) <= set(record.roles) and any(
            fnmatchcase(record.id, pattern) for pattern in self.records
        )


def load_features(path: Path = ROLE_FEATURES_FILE) -> list[Feature]:
    """Read the features of {data}`ROLE_FEATURES_FILE`, in their order."""
    data = tomllib.loads(path.read_text(encoding="UTF-8"))
    return [
        Feature(
            entry["theme"],
            entry["name"],
            tuple(entry["records"]),
            tuple(entry.get("with", ())),
        )
        for entry in data["feature"]
    ]


def role_feature_rows(
    roles: Roles, records: Iterable[Record], features: Sequence[Feature]
) -> list[list[str]]:
    """The rows of the table of what each role gets: a row per feature, with a
    mark under each role that applies one of its records.

    A bold row names each theme before its features.
    """
    found = list(records)
    rows: list[list[str]] = []
    theme = None
    for feature in features:
        if feature.theme != theme:
            theme = feature.theme
            rows.append([f"**{theme}**", *("" for _ in roles.axes)])
        applying = {
            role
            for record in found
            if feature.matches(record)
            for role in roles.applying(record)
        }
        rows.append([
            feature.name,
            *(APPLY_MARK if role in applying else "" for role in roles.axes),
        ])
    return rows


def render_page(catalog: Catalog, records: Iterable[Record]) -> str:
    """The tables of the page of the catalog, one per family, in Markdown.

    Each label links to the page of its service, in {data}`SERVICE_FOLDER`, and
    each role gets a column, under its emoji, with its {data}`OFF_MARK` or
    {data}`ON_MARK`.
    """
    from .engine.run import bundled_roles

    roles = bundled_roles()
    marks = role_marks(records, roles)
    headers = _role_headers(roles, "")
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
            _row((corner_header("Service", "Role"), *headers)),
            _row((":------", *(":-:" for _ in headers))),
        ))
        for label in sorted({label for _, label in family.entries}):
            found = marks.get(label, {})
            lines.append(
                _row((
                    f"[`{label}`]({SERVICE_FOLDER}/{label}.md)",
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


def _start_link(start: str) -> str:
    """A value of the *Starts* fact, linked to its definition on the services page.

    Each `every N s` value of `StartInterval` shares one definition.
    """
    anchor = "every" if start.startswith("every ") else start.replace(" ", "-")
    return f"[`{start}`](../services.md#start-{anchor})"


def _default(entry: Entry) -> str:
    """The value of the *macOS default* fact of a service, linked to its definition
    on the services page.

    The fact reads the property list that the newest scan found: a service that
    macOS no longer ships gets none.
    """
    if entry.removed:
        return ""
    if entry.disabled:
        return "[`off`](../services.md#default-off)"
    if entry.disabled_flags:
        flags = ", ".join(f"`{flag}`" for flag in entry.disabled_flags)
        return f"[`set by a feature flag`](../services.md#default-flag): {flags}"
    return "[`on`](../services.md#default-on)"


def _role_groups(groups: Sequence[str], roles: Roles) -> str:
    """The roles of the records of `groups`, each linked to its definition.

    Each group holds the roles of one record, parted by spaces. A semicolon parts
    two records.
    """
    return "; ".join(
        ", ".join(_role_link(roles, role, "../") for role in group.split())
        for group in groups
    )


def _facts(
    found: Sequence[tuple[Family, Entry]],
    off: Mapping[tuple[str, str], list[str]],
    on: Mapping[tuple[str, str], list[str]],
    oldest: str | None,
    roles: Roles,
) -> str:
    """The facts of a service, as a definition list.

    The program, the family and the kind come first. How the service starts, its
    state in macOS and the roles that change it follow, and the versions of macOS
    that shipped it close the list.

    A fact that differs between the kinds of a label gets one definition per
    kind, led by the kind. Each value of *Starts* and of *macOS default* links to
    its definition, and the
    roles that turn the service off, or on, link to theirs, under the
    {data}`OFF_MARK` or the {data}`ON_MARK` of the table of the catalog. A service
    that no role turns on gets no *On for* fact.
    """
    kinds = " and ".join(entry.kind for _, entry in found)
    facts = {
        "Program": [
            f"`{entry.program}`" if entry.program else "" for _, entry in found
        ],
        "Family": [
            f"{{ref}}`{family.name} <{_target(family)}>`" for family, _ in found
        ],
        "Kind": [kinds for _ in found],
        "Starts": [
            ", ".join(_start_link(start) for start in entry.starts)
            for _, entry in found
        ],
        "Sessions": [
            ", ".join(f"`{session}`" for session in entry.sessions)
            for _, entry in found
        ],
        "macOS default": [_default(entry) for _, entry in found],
        f"{OFF_MARK} Off for": [
            _role_groups(off.get((entry.kind, entry.label), []), roles) or "No role"
            for _, entry in found
        ],
        f"{ON_MARK} On for": [
            _role_groups(on.get((entry.kind, entry.label), []), roles)
            for _, entry in found
        ],
        "Added": [_added(entry, oldest) for _, entry in found],
        "First seen": [entry.first_seen or "" for _, entry in found],
    }
    terms = []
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
            terms.append("\n".join((term, *(f": {item}" for item in definitions))))
    return _fence(f"{{container}} {WRAP_CLASS}", "\n\n".join(terms))


def _report_call(label: str, record_id: str | None) -> str:
    """The call to report on the service of `label`, which closes its page.

    The query of its link fills the `service` field of the form and the title of
    the issue with the label. A service that a record names gets the `check` line
    of the record, whose output tells the state of the service on a Mac.

    :param record_id: the ID of the records of the service, or `None`.
    """
    query = urlencode({"service": label, "title": label})
    opening = (
        "To add or correct a fact on this page, like what breaks while the service"
        f" is off, open an issue with the [service report form]({REPORT_FORM}"
        f"&{query}). It opens with this service filled in."
    )
    parts = [":class: tip", opening]
    if record_id:
        share = (
            "To share the state of this service on your Mac, add the output of this"
            " line to the form:"
        )
        parts += [share, _command("check", record_id)]
    parts.append(
        "The issue is public: leave out the names of your machines, accounts and"
        " networks."
    )
    return _fence("{admonition} Report on this service", "\n\n".join(parts))


def _settings_call(title: str, page: str, lead: str, command: str, ask: str) -> str:
    """The call to post what `command` prints with the settings report form.

    The query of its link fills the `page` field of the form and the title of the
    issue with `page`.

    :param page: the page, from the root of the docs, like `records/finder`.
    :param lead: the text above the command, which says what it prints.
    :param ask: the text after the link, which says what the form needs.
    """
    query = urlencode({"page": page, "title": page})
    post = (
        f"Post its output with the [settings report form]({SETTINGS_FORM}"
        f"&{query}), which opens with this page filled in. {ask} The issue is"
        " public: a value can hold a private name or path, so read the output"
        " before you post it."
    )
    command_block = _fence("shell-session", f"$ {command}")
    body = f":class: tip\n\n{lead}\n\n{command_block}\n\n{post}"
    return _fence(f"{{admonition}} {title}", body)


def _capture_call(name: str, records: Iterable[Record]) -> str:
    """The call to share the values of a Mac for the records of the file `name`.

    Its `capture` line reads the domains of the `defaults` records of the file
    that are not retired. A file without them gets no call.

    :param records: the records of the package.
    """
    from .ops.defaults import DefaultsRecord

    domains = sorted({
        record.domain
        for record in records
        if isinstance(record, DefaultsRecord)
        and _file(record) == name
        and record.retired is None
    })
    if not domains:
        return ""
    options = " ".join(f"--domain {shlex.quote(domain)}" for domain in domains)
    return _settings_call(
        "Share the values of your Mac",
        f"{RECORD_FOLDER}/{Path(name).stem}",
        "To add keys to these records, or to correct them, run this line on your"
        " Mac. It lists each key of their domains that no record names, and each"
        " value that differs from a record. It changes nothing:",
        f"uvx inframac capture {options}",
        "Add the version of the app.",
    )


def learn_call() -> str:
    """The call to share the settings of an app, at the top of the records page.

    Its `learn` line watches the domain of the app while the person changes its
    settings, then prints each key that changed as a record.
    """
    return _settings_call(
        "Share the settings of an app",
        "records",
        "To add the settings of an app that you use or make, run this line on your"
        " Mac, with the bundle ID of the app as the domain. Change the settings of"
        " the app when the line asks, then press a key: it prints each key that"
        " changed, as a record. `osascript -e 'id of app \"Weather\"'` prints the"
        " bundle ID of the Weather app.",
        "uvx inframac learn --domain org.example.Weather",
        "Add the version of the app, and the name of each setting that you changed.",
    )


def _only_pattern(record_id: str) -> str:
    """The `--only` pattern that keeps the records of `record_id` alone, for the shell.

    Each character of {data}`GLOB_RE` goes in brackets, where it matches itself.
    """
    return shlex.quote(GLOB_RE.sub(r"[\g<0>]", record_id))


def _command(command: str, record_id: str, options: str = "", host: str = "") -> str:
    """The block of `command`, narrowed to `record_id`, which `uvx` runs.

    `options` go before `--only`, and `host` after it. Each command gets a block of
    its own: the copy button of a block copies each of its commands, so one block
    would paste `apply` with `check`.
    """
    machine = f" {host}" if host else ""
    return _fence(
        "shell-session",
        f"$ uvx inframac {command}{options} --only {_only_pattern(record_id)}{machine}",
    )


def _run_options(
    record: Record, rivals: Sequence[Record], roles: Roles
) -> tuple[str, str]:
    """The options of the command of `record` that come before `--only`, and the
    machine that comes after it.

    The command runs on this Mac, with no inventory. The records of one ID usually
    agree on a Mac that takes all their roles, and the command needs no option. Else
    `--role` keeps the records of one role of `record`, whose records agree: its
    first account role, or else its first machine role, in the order of
    `roles.toml`. When no role of `record` parts it from the records that it clashes
    with, the options name the roles of `record`: its first machine role, or the
    first of `roles.toml`, and its first account role, for the account that runs.

    A run on this Mac leaves out the records of
    {data}`~inframac.cli.machines.THIS_MAC_SKIP`, so their command names
    {data}`EXAMPLE_HOST`, a machine of an inventory, in place of this Mac.

    :param rivals: the records of the ID of `record`, `record` included.
    """
    from .cli.machines import THIS_MAC_SKIP
    from .engine.plan import conflicts, machine_of_records, named_roles, select

    if not select([record], skip=THIS_MAC_SKIP):
        return "", EXAMPLE_HOST
    machine = machine_of_records(rivals, roles, name="this-mac", account="alice")
    if not conflicts(rivals, roles, machine):
        return "", ""
    machine_roles, account_roles = named_roles([record], roles)
    for role in (*account_roles, *machine_roles):
        kept = select(rivals, roles=(role,))
        machine = machine_of_records(kept, roles, name="this-mac", account="alice")
        if not conflicts(kept, roles, machine):
            return f" --role {role}", ""
    first = next(role for role, axis in roles.axes.items() if axis == "machine")
    options = f" --machine-role {(*machine_roles, first)[0]}"
    if account_roles:
        options += f' --account "$USER={account_roles[0]}"'
    return options, ""


def _run_call(record_id: str, setting: str) -> str:
    """The section of the commands that check, then apply, the records of a service
    on this Mac.

    `--only` keeps the records of `record_id` alone: the records of the daemon and
    of the agent of one label share it.

    :param setting: the line above the `apply` command: see {func}`_apply_lead`.
    """
    return "\n\n".join((
        "## Check and apply",
        "`check` the current status of this service:",
        _command("check", record_id),
        setting,
        _command("apply", record_id),
    ))


def _apply_lead(
    found: Sequence[tuple[Family, Entry]],
    off: Mapping[tuple[str, str], list[str]],
    on: Mapping[tuple[str, str], list[str]],
    roles: Roles,
) -> str:
    """The line above the `apply` command of a service: the state that its records
    set, and the roles that they set it for."""
    states = []
    for state, turned in (("off", off), ("on", on)):
        named = {
            role
            for _, entry in found
            for group in turned.get((entry.kind, entry.label), [])
            for role in group.split()
        }
        links = [_role_link(roles, role, "../") for role in roles.axes if role in named]
        if links:
            states.append(f"{state} for {_listed(links)}")
    if not states:
        return "`apply` sets this service as its records say:"
    return (
        f"`apply` turns this service {', and '.join(states)}, as inframac recommends:"
    )


def _listed(items: Sequence[str]) -> str:
    """`items` in a sentence, like `a, b and c`."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _paragraphs(notes: str) -> list[str]:
    """The paragraphs of `notes`, which a blank line outside a fenced block parts.

    A fenced block stays in one paragraph, with the blank lines that it holds.
    """
    paragraphs: list[str] = []
    lines: list[str] = []
    fence = ""
    for line in notes.split("\n"):
        mark = FENCE_RE.match(line)
        if mark and not fence:
            fence = mark[1]
        elif (
            mark
            and mark[1][0] == fence[0]
            and len(mark[1]) >= len(fence)
            and not line.strip().strip(fence[0])
        ):
            fence = ""
        if line.strip() or fence:
            lines.append(line)
        elif lines:
            paragraphs.append("\n".join(lines))
            lines = []
    if lines:
        paragraphs.append("\n".join(lines))
    return paragraphs


def _service_page(
    label: str,
    found: Sequence[tuple[Family, Entry]],
    off: Mapping[tuple[str, str], list[str]],
    on: Mapping[tuple[str, str], list[str]],
    oldest: str | None,
    *,
    sip: bool,
    roles: Roles,
    record_id: str | None,
) -> str:
    """The page of the service of `label`, from its entry of each kind.

    :param record_id: the ID of the records of the service, or `None` when no
        record names it.
    """
    blocks = [
        f"---\norphan: true\nedit-path: {SERVICE_SOURCE}/{found[0][0].key}.toml\n---",
        f"# {{octicon}}`server` {label}",
    ]
    jobs = dict.fromkeys(entry.description for _, entry in found if entry.description)
    if jobs:
        blocks.append(" ".join(jobs))
    if sip:
        blocks.append(SIP_CAUTION)
    blocks.append(_facts(found, off, on, oldest, roles))
    seen: set[str] = set()
    for _, entry in found:
        kept = [part for part in _paragraphs(entry.notes) if part not in seen]
        seen.update(kept)
        if kept:
            blocks.append("\n\n".join(kept))
    if record_id:
        blocks.append(_run_call(record_id, _apply_lead(found, off, on, roles)))
    blocks.append(_report_call(label, record_id))
    return "\n\n".join(blocks) + "\n"


def service_pages(catalog: Catalog, records: Iterable[Record]) -> dict[str, str]:
    """The page of each service of the catalog, in MyST Markdown, by label.

    A page opens on the role of the service. For a service of macOS, it then
    warns that launchd keeps the service on while SIP is on. A definition list
    gives the facts of each kind of the label, and the notes of the catalog
    follow. A paragraph that the notes of two kinds share shows once: see
    {func}`_paragraphs`. When a record names the service, the commands that check, then
    apply, its records on this Mac come next: a page without one would give
    commands that select no record. A link to {data}`REPORT_FORM`,
    with the label filled in, closes the page.

    The page of a service is an orphan: no table of contents lists the hundreds
    of pages, and the page of the catalog links to each one. Its `edit-path`
    names the file of the catalog that holds its notes, for its edit link.
    """
    from .engine.run import bundled_roles
    from .ops.services import MACOS_PREFIX, ServiceRecord

    roles = bundled_roles()
    kept = list(records)
    off = turned_by(kept, enabled=False)
    on = turned_by(kept, enabled=True)
    ids = {
        record.label: record.id for record in kept if isinstance(record, ServiceRecord)
    }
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
            on,
            oldest,
            sip=label.startswith(MACOS_PREFIX),
            roles=roles,
            record_id=ids.get(label),
        )
        for label, found in sorted(services.items())
    }


@dataclass(frozen=True)
class RecordBlock:
    """A record of a file of records, as the file writes it."""

    kind: str

    notes: str
    """The comment right above the record, without the `#` of its lines."""

    text: str
    """The TOML of the record, from its header to its last key."""

    first: int
    """The line of the file where the record starts: the first line of its notes,
    or its header."""

    last: int
    """The line of the file where the TOML of the record ends."""


def _comment(line: str) -> str:
    """The text of a comment line, without its `#` and the space after it."""
    return line.removeprefix("#").removeprefix(" ")


def _linked(text: str) -> str:
    """`text` with each bare URL in angle brackets, which MyST renders as a link."""
    return URL_RE.sub(lambda match: f"<{match.group()}>", text)


def _loose(lines: Sequence[str]) -> list[str]:
    """The text of each run of comment lines of `lines`: blank lines part them."""
    runs: list[list[str]] = []
    after_blank = True
    for line in lines:
        if line.startswith("#"):
            if after_blank:
                runs.append([])
            runs[-1].append(_comment(line))
        after_blank = not line.startswith("#")
    return ["\n".join(run) for run in runs]


def record_blocks(text: str) -> list[RecordBlock | str]:
    """The records of a file of records, and its loose comments, in file order.

    A comment right above the header of a record holds its notes. A comment that
    a blank line parts from the next record is loose, and stays a string. A
    comment between the keys of a record, like each line of a multi-line string,
    belongs to the TOML of the record.
    """
    blocks: list[RecordBlock | str] = []
    lines: list[str] = []
    kind = notes = ""
    held: list[str] = []
    quote = None
    first = start = 1
    for number, line in enumerate(text.split("\n"), start=1):
        if quote:
            lines.append(line)
            if line.count(quote) % 2:
                quote = None
            continue
        header = RECORD_HEADER_RE.match(line)
        if header:
            above: list[str] = []
            while held and held[-1].startswith("#"):
                above.insert(0, _comment(held.pop()))
            if lines:
                blocks.append(
                    RecordBlock(
                        kind, notes, "\n".join(lines), first, start + len(lines) - 1
                    )
                )
            blocks.extend(_loose(held))
            kind, notes, lines, held = header["kind"], "\n".join(above), [line], []
            first, start = number - len(above), number
        elif not line.strip() or line.startswith("#"):
            held.append(line)
        else:
            lines.extend((*held, line))
            held = []
            quote = next(
                (mark for mark in ("'''", '"""') if line.count(mark) % 2), None
            )
    if lines:
        blocks.append(
            RecordBlock(kind, notes, "\n".join(lines), first, start + len(lines) - 1)
        )
    blocks.extend(_loose(held))
    return blocks


def _anchor(title: str) -> str:
    """The anchor of a heading of `title`: the ID that docutils gives its section.

    The `docutils` preset of `myst_heading_slug_func` gives the same anchor to a
    `title` in ASCII. The build fails on a link to an anchor that no heading has.
    """
    return re.sub(r"^[-0-9]+|-+$", "", re.sub(r"[^a-z0-9]+", "-", title.lower()))


def _file(record: Record) -> str:
    """The name of the file of records that holds `record`."""
    return record.source.partition("#")[0]


def _doc(name: str, record: Record | None, suffixes: Mapping[str, str]) -> str:
    """The docs of `record` of the file `name`, from the root of the docs.

    Without a record, the docs of the file itself.
    """
    from .ops.services import ServiceRecord

    if name == SERVICES_FILE:
        if isinstance(record, ServiceRecord):
            return f"{SERVICE_FOLDER}/{record.label}.md"
        return "services.md"
    page = f"{RECORD_FOLDER}/{Path(name).stem}.md"
    if record is None:
        return page
    return f"{page}#{_anchor(record.id + suffixes[record.source])}"


def _suffixes(records: Iterable[Record]) -> dict[str, str]:
    """What the title of each record adds to its ID, by source.

    The ID of each record titles its section on the page of its file, so that a
    link to the record stays valid when the file gets more records. Records of
    one ID in one file differ by their roles, which their titles add. A retired
    record says so in its title, and counts apart from the others: a record that
    retires leaves the links to the others as they were.
    """
    found = [(record, _file(record), record.retired is not None) for record in records]
    ids = Counter((name, record.id, retired) for record, name, retired in found)
    suffixes = {}
    for record, name, retired in found:
        parts = [", ".join(record.roles)] if ids[name, record.id, retired] > 1 else []
        if retired:
            parts.append("retired")
        suffixes[record.source] = f" ({', '.join(parts)})" if parts else ""
    return suffixes


def _record_page(
    name: str,
    blocks: Sequence[RecordBlock | str],
    records: Mapping[str, Record],
    suffixes: Mapping[str, str],
    roles: Roles,
    options: Mapping[str, tuple[str, str]],
) -> str:
    """The page of the file of records `name`: a table of its records, then the file.

    The call of {func}`_capture_call` comes first, above the table.

    The ID of each record titles its section, with the roles that `_suffixes`
    adds to some. The section opens on the facts of the record: see
    {func}`_record_facts`. The section of a record that a role applies ends with
    the commands that check, then apply, its ID: see {func}`_record_calls`. A
    record that no role applies gets no command: it would select a record that
    acts nowhere. No role applies a retired record: its facts link its successor
    instead, and the call of {func}`_retired_call` ends its section.

    :param options: the options and the machine of the command of each record
        that is not retired, by source: see {func}`_run_options`.
    """
    rows = [
        _row((corner_header("Record", "Role"), *_role_headers(roles, "../"))),
        _row((":-----", *(":-:" for _ in roles.axes))),
    ]
    parts: list[str] = []
    counts: Counter[str] = Counter()
    for block in blocks:
        if isinstance(block, str):
            parts.append(_fence("{note}", _linked(block)))
            continue
        counts[block.kind] += 1
        record = records[f"{name}#{block.kind}{counts[block.kind]}"]
        suffix = suffixes[record.source]
        title = f"`{record.id}`{suffix}"
        applying = [] if record.retired else roles.applying(record)
        rows.append(
            _row((
                f"[{title}](#{_anchor(record.id + suffix)})",
                *(APPLY_MARK if role in applying else "" for role in roles.axes),
            ))
        )
        names = [
            _role_link(roles, role, "../") for role in roles.axes if role in applying
        ]
        flags, host = options[record.source] if names else ("", "")
        body = (
            _record_facts(
                name,
                block,
                ", ".join(names) or "No role",
                _retired_facts(record, records.values(), suffixes)
                if record.retired
                else (),
            ),
            _linked(block.notes.strip()),
            _fence("toml", block.text),
            *(_record_calls(record.id, names, flags, host) if names else ()),
            _retired_call(record) if record.retired else "",
        )
        parts.append(
            f"## {title}\n\n"
            + _fence(
                f"{{container}} {WRAP_CLASS} {RECORD_CLASS}",
                "\n\n".join(filter(None, body)),
            )
        )
    legend = (
        f"{APPLY_MARK} marks each role that applies a record. A role also gets the"
        " marks of the roles that it includes."
    )
    call = _capture_call(name, records.values())
    return (
        "\n\n".join((
            f"---\norphan: true\nedit-path: {RECORD_SOURCE}/{name}\n---",
            f"# {{octicon}}`checklist` {name}",
            *((call,) if call else ()),
            legend,
            _fence(f"{{container}} {WRAP_CLASS}", "\n".join(rows)),
            *parts,
        ))
        + "\n"
    )


def _record_facts(
    name: str,
    block: RecordBlock,
    applies: str,
    retired: Sequence[tuple[str, Sequence[str]]] = (),
) -> str:
    """The facts of a record, as a definition list like the facts of a service: the
    roles that apply it, the facts of its retirement, and its file. The link to the
    file opens it at the lines of the record, which the text leaves out.

    :param applies: the links to the roles that apply the record, or why none
        does.
    :param retired: the facts of a retired record: see {func}`_retired_facts`.
    """
    anchor = (
        f"L{block.first}"
        if block.first == block.last
        else f"L{block.first}-L{block.last}"
    )
    source = f"[`{name}`]({SOURCE_URL}/{RECORD_SOURCE}/{name}#{anchor})"
    facts = (("Applies to", (applies,)), *retired, ("Source", (source,)))
    return "\n\n".join(
        label + "".join(f"\n: {value}" for value in values) for label, values in facts
    )


def _record_calls(
    record_id: str, names: Sequence[str], flags: str, host: str
) -> tuple[str, ...]:
    """The commands that check, then apply, the records of `record_id`, each after
    its line, like the commands of the page of a service: see {func}`_run_call`.

    :param names: the links to the roles that apply the record.
    :param flags: the options of the commands: see {func}`_run_options`.
    :param host: the machine of the commands, if any.
    """
    where = f"on `{host}`" if host else f"for {_listed(names)}"
    apply = f"`apply` sets the value of this record {where}, as inframac recommends:"
    return (
        HOST_CHECK if host else RECORD_CHECK,
        _command("check", record_id, flags, host),
        apply,
        _command("apply", record_id, flags, host),
    )


def _retired_facts(
    record: Record, records: Iterable[Record], suffixes: Mapping[str, str]
) -> list[tuple[str, list[str]]]:
    """The facts of the retired `record`: the release that retired it, the record
    that replaces it, if any, and the result of each test of it."""
    release = (
        f"inframac `{record.retired}`. A machine file runs it again with"
        " [`revive`](../configuration.md#inventory)."
    )
    facts = [("Retired in", [release])]
    successor = next(
        (
            other
            for other in records
            if other.id == record.successor and other.retired is None
        ),
        None,
    )
    if successor is not None:
        link = _doc(_file(successor), successor, suffixes)
        facts.append(("Replaced by", [f"[`{successor.id}`](../{link})"]))
    if record.tested:
        versions = sorted(record.tested, key=version_key)
        facts.append((
            "Tested",
            [f"macOS `{version}`: {record.tested[version]}" for version in versions],
        ))
    return facts


def _retired_call(record: Record) -> str:
    """The call to report a test of the retired `record`, which closes its section.

    The query of the link to {data}`RECORD_REPORT_FORM` fills the `record` field of
    the form and the title of the issue with the ID of the record.
    """
    query = urlencode({"record": record.id, "title": record.id})
    body = (
        ":class: tip\n\n"
        "To report what it does on another version of macOS, open an issue with the"
        f" [record report form]({RECORD_REPORT_FORM}&{query}). It opens with this"
        " record filled in. The issue is public: leave out the names of your"
        " machines, accounts and networks."
    )
    return _fence("{admonition} Report on this record", body)


def record_pages(
    files: Iterable[tuple[str, str]], records: Iterable[Record]
) -> dict[str, str]:
    """The page of each file of records, in MyST Markdown, by the stem of its name.

    The services of {data}`SERVICES_FILE` have pages of their own, so that file
    gets none. A page is an orphan, like the page of a service: the records page
    links to each one.

    :param files: the name and the text of each file of records.
    :param records: each record of `files`, the retired ones included.
    """
    from .engine.run import bundled_roles

    roles = bundled_roles()
    by_source = {record.source: record for record in records}
    suffixes = _suffixes(by_source.values())
    current = {
        source: record for source, record in by_source.items() if record.retired is None
    }
    by_id: dict[str, list[Record]] = {}
    for record in current.values():
        by_id.setdefault(record.id, []).append(record)
    options = {
        source: _run_options(record, by_id[record.id], roles)
        for source, record in current.items()
    }
    return {
        Path(name).stem: _record_page(
            name, record_blocks(text), by_source, suffixes, roles, options
        )
        for name, text in files
        if name != SERVICES_FILE
    }


def record_urls(records: Iterable[Record]) -> dict[str, str]:
    """The address of the docs of each record of the package, by source.

    The docs of a record are its section on the page of its file, like
    `https://inframac.run/records/finder#defaults-nsglobaldomain-appleshowallfiles`.
    A record of {data}`SERVICES_FILE` has the page of its service instead.
    """
    from .ops.services import ServiceRecord

    found = list(records)
    suffixes = _suffixes(found)
    urls = {}
    for record in found:
        name = _file(record)
        if name != SERVICES_FILE:
            anchor = _anchor(record.id + suffixes[record.source])
            urls[record.source] = (
                f"{DOCS_URL}/{RECORD_FOLDER}/{Path(name).stem}#{anchor}"
            )
        elif isinstance(record, ServiceRecord):
            urls[record.source] = f"{DOCS_URL}/{SERVICE_FOLDER}/{record.label}"
    return urls


def records_index(records: Iterable[Record]) -> str:
    """The table of the files of records, with the records that each role applies.

    The services of {data}`SERVICES_FILE` link to the page of the catalog.
    """
    from .engine.run import bundled_roles

    roles = bundled_roles()
    files: dict[str, list[Record]] = {}
    for record in records:
        files.setdefault(_file(record), []).append(record)
    rows = [
        _row((corner_header("File", "Records"), "All", *_role_headers(roles, ""))),
        _row((":---", "---:", *("---:" for _ in roles.axes))),
    ]
    for name, found in sorted(files.items()):
        counts = Counter(role for record in found for role in roles.applying(record))
        rows.append(
            _row((
                f"[`{name}`]({_doc(name, None, {})})",
                str(len(found)),
                *(str(counts[role] or "") for role in roles.axes),
            ))
        )
    return "\n".join(rows)


@dataclass(frozen=True)
class MscpRule:
    """A macOS rule of mSCP."""

    title: str

    section: str
    """The section of the baselines that lists the rule, like `Auditing`."""

    baselines: tuple[str, ...]
    """The baselines that pick the rule, like `cis_lvl1`."""


@dataclass(frozen=True)
class MscpRelease:
    """The macOS rules of one release of mSCP, by ID."""

    release: str
    """The tag of the release, like `release_27.1`."""

    macos: str
    """The version of macOS that the baselines of the release target."""

    rules: dict[str, MscpRule]


def load_mscp(path: Path = MSCP_FILE) -> MscpRelease:
    """Read the macOS rules of the release that {data}`MSCP_FILE` holds."""
    data = tomllib.loads(path.read_text(encoding="UTF-8"))
    return MscpRelease(
        data["release"],
        data["macos"],
        {
            rule: MscpRule(
                fields["title"], fields["section"], tuple(fields["baselines"])
            )
            for rule, fields in data["rules"].items()
        },
    )


def mscp_page(
    release: MscpRelease, files: Iterable[tuple[str, str]], records: Iterable[Record]
) -> str:
    """The rules of `release` that the records apply or decline, in MyST Markdown.

    A record that names a rule in its `mscp` key applies it, through the roles
    that apply the record, unless it is retired. A rule that a note of a file of
    records names in a code span, while no `mscp` key names it, is declined: the
    note gives the reason. The other rules of the release are not covered.

    :param files: the name and the text of each file of records.
    """
    from .engine.run import bundled_roles

    roles = bundled_roles()
    found = list(records)
    suffixes = _suffixes(found)
    by_source = {record.source: record for record in found}
    applied: dict[str, list[Record]] = {}
    for record in found:
        if record.mscp and record.retired is None:
            applied.setdefault(record.mscp, []).append(record)
    reach = {
        rule: {role for record in named for role in roles.applying(record)}
        for rule, named in applied.items()
    }
    declined: dict[str, tuple[str, str]] = {}
    for name, text in files:
        counts: Counter[str] = Counter()
        for block in record_blocks(text):
            record = None
            if isinstance(block, RecordBlock):
                counts[block.kind] += 1
                record = by_source.get(f"{name}#{block.kind}{counts[block.kind]}")
            note = block.notes if isinstance(block, RecordBlock) else block
            for rule in re.findall(r"`([^`\n]+)`", note):
                if rule in release.rules and rule not in applied:
                    declined.setdefault(rule, (name, _doc(name, record, suffixes)))

    def tally(label: str, rules: Sequence[str], by_role: bool) -> str:
        cells = [
            label,
            str(len(rules)),
            *(
                str(sum(rule in state for rule in rules) or "")
                for state in (applied, declined)
            ),
            str(
                sum(rule not in applied and rule not in declined for rule in rules)
                or ""
            ),
        ]
        if by_role:
            cells.extend(
                str(sum(role in reach.get(rule, ()) for rule in rules) or "")
                for role in roles.axes
            )
        return _row(cells)

    states = ("All", f"{APPLY_MARK} Applied", "Declined", "Not covered")
    baselines = sorted({
        name for rule in release.rules.values() for name in rule.baselines
    })
    by_baseline = [
        _row((corner_header("Baseline", "Rules"), *states, *_role_headers(roles, ""))),
        _row((":-------", *("---:" for _ in (*states, *roles.axes)))),
        tally("All the rules", list(release.rules), by_role=True),
        *(
            tally(
                f"`{name}`",
                [
                    rule
                    for rule, info in release.rules.items()
                    if name in info.baselines
                ],
                by_role=True,
            )
            for name in baselines
        ),
    ]
    sections = sorted({rule.section for rule in release.rules.values()})
    by_section = [
        _row((corner_header("Section", "Rules"), *states)),
        _row((":------", *("---:" for _ in states))),
        *(
            tally(
                section,
                [
                    rule
                    for rule, info in release.rules.items()
                    if info.section == section
                ],
                by_role=False,
            )
            for section in sections
        ),
    ]
    rules = [
        _row((corner_header("Rule", "Role"), *_role_headers(roles, ""))),
        _row((":---", *(":-:" for _ in roles.axes))),
        *(
            _row((
                f"[`{rule}`]({_doc(_file(applied[rule][0]), applied[rule][0], suffixes)})",
                *(APPLY_MARK if role in reach[rule] else "" for role in roles.axes),
            ))
            for rule in sorted(applied)
            if rule in release.rules
        ),
    ]
    reasons = "\n\n".join(
        f"`{rule}`\n: {release.rules[rule].title}. A note of [`{name}`]({doc})"
        " names it, and no `mscp` key does."
        for rule, (name, doc) in sorted(declined.items())
    )
    url = MSCP_RELEASE_URL.format(release=release.release)
    intro = (
        f"The counts come from mSCP [`{release.release}`]({url}), whose baselines"
        f" target macOS {release.macos}. Each role column counts the rules that the"
        " role applies."
    )
    return "\n\n".join((
        intro,
        "## By baseline",
        "\n".join(by_baseline),
        "## By section",
        "\n".join(by_section),
        "## Applied rules",
        f"{APPLY_MARK} marks each role that applies a record that names the rule.",
        _fence(f"{{container}} {WRAP_CLASS}", "\n".join(rules)),
        "## Declined rules",
        _fence(f"{{container}} {WRAP_CLASS}", reasons or "No rule."),
    ))


def write_pages(pages: Mapping[str, str], folder: Path) -> list[Path]:
    """Write each page into `folder`, named after its key.

    Delete each other page of the folder: the folder holds the pages alone.

    :return: the files written or deleted.
    """
    folder.mkdir(parents=True, exist_ok=True)
    gone = [path for path in sorted(folder.glob("*.md")) if path.stem not in pages]
    for path in gone:
        path.unlink()
    return gone + write_texts(
        folder, {f"{key}.md": text for key, text in pages.items()}
    )
