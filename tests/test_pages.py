"""The pages that the documentation build writes: services, records and their roles."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import itertools
import re
import shlex
import tomllib
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import click
import pytest
from click_extra import Context, corner_header

from inframac.catalog import Entry, load_catalog
from inframac.cli.machines import THIS_MAC_SKIP, _machines
from inframac.cli.main import inframac
from inframac.engine.plan import Status, conflicts, select
from inframac.engine.records import Record, load_records
from inframac.engine.report import STATUS_EMOJIS
from inframac.engine.run import (
    RECORD_KINDS,
    bundled_files,
    bundled_records,
    bundled_roles,
)
from inframac.inventory import Account, Machine
from inframac.ops.defaults import DefaultsRecord
from inframac.ops.services import ServiceRecord
from inframac.pages import (
    APPLY_MARK,
    DOCS_URL,
    EXAMPLE_HOST,
    HOST_CHECK,
    OFF_MARK,
    ON_MARK,
    RECORD_CHECK,
    RECORD_FOLDER,
    RECORD_REPORT_FORM,
    REPORT_FORM,
    SERVICE_FOLDER,
    SETTINGS_FORM,
    SIP_CAUTION,
    SOURCE_URL,
    Feature,
    MscpRelease,
    MscpRule,
    RecordBlock,
    learn_call,
    load_features,
    load_mscp,
    mscp_page,
    record_blocks,
    record_pages,
    record_urls,
    records_index,
    render_page,
    role_feature_rows,
    service_pages,
    write_pages,
)

from .test_catalog import weather_catalog

ORCHARD_RECORDS = (
    "# Picks the apples before the frost.\n"
    "\n"
    "# Pick at dawn.\n"
    "[[defaults]]\n"
    'domain = "org.example.orchard"\n'
    "# The hour is local.\n"
    'key = "PickHour"\n'
    "value = 6\n"
    'roles = ["server"]\n'
    "\n"
    "# The basket has no record: the orchard sells it.\n"
    "\n"
    "[[defaults]]\n"
    'domain = "org.example.orchard"\n'
    'key = "Recipe"\n'
    "value = '''\n"
    "# Apple pie\n"
    "\n"
    "Bake for 40 minutes.\n"
    "'''\n"
    'roles = ["admin"]\n'
)
"""A file of records with notes, loose comments and a multi-line string."""

RIVAL_RECORDS = (
    "\n".join(
        f'[[defaults]]\ndomain = "org.example.orchard"\nkey = "{key}"\n'
        f"value = {value}\nroles = {roles}\n"
        for key, value, roles in (
            ("PickHour", 6, '["server"]'),
            ("PickHour", 9, '["desktop"]'),
            ("Recipe", '"pie"', '["admin"]'),
            ("Recipe", '"tart"', '["guest"]'),
            ("Ladder", '"wood"', '["admin"]'),
            ("Ladder", '"metal"', '["server", "admin"]'),
            ("Basket", '"wicker"', '["admin"]'),
        )
    )
    + '\n[[machine-name]]\nsetting = "ComputerName"\nroot = true\nroles = ["base"]\n'
)
"""A file of records whose IDs set one thing for two roles, and the name of a Mac.

No role of the first `Ladder` record parts it from the second, which applies
to the same accounts on servers."""


def service_records(*tables: tuple[str, bool, str]) -> list[Record]:
    """A `service` record per label, `enabled` value and role."""
    text = "".join(
        f'[[service]]\nlabel = "{label}"\nenabled = {str(enabled).lower()}\n'
        f'roles = ["{role}"]\n\n'
        for label, enabled, role in tables
    )
    return load_records([("test.toml", text)], RECORD_KINDS)


def server_records(label: str) -> list[Record]:
    """A record that turns the service of `label` off on servers."""
    return service_records((label, False, "server"))


def test_each_feature_of_the_roles_page_names_records():
    """Each glob of a feature matches a record that runs, or the feature could miss
    a role, like with the glob of a retired record."""
    records = bundled_records()
    assert [
        (feature.name, glob)
        for feature in load_features()
        for glob in feature.records
        if not any(
            dataclasses.replace(feature, records=(glob,)).matches(record)
            for record in records
        )
    ] == []


def test_a_role_gets_a_feature_through_the_records_it_applies():
    records = load_records([("orchard.toml", ORCHARD_RECORDS)], RECORD_KINDS)
    feature = Feature("Orchard", "Picks at dawn", ("defaults:*:PickHour",))
    roles = bundled_roles()
    theme, row = role_feature_rows(roles, records, [feature])
    assert theme == ["**Orchard**", *("" for _ in roles.axes)]
    # `ci` includes `server`, so it gets the feature of `server` too.
    assert row == [
        "Picks at dawn",
        *(APPLY_MARK if role in {"server", "ci"} else "" for role in roles.axes),
    ]


def test_the_cli_page_lists_each_status_after_its_emoji():
    """The statuses of the CLI page show the emoji of the reports, in order."""
    page = (Path(__file__).parents[1] / "docs" / "cli.md").read_text(encoding="UTF-8")
    rows = re.findall(r"^\| (\S+) (\w+) +\| ", page, re.MULTILINE)
    assert rows == [(STATUS_EMOJIS[status], str(status)) for status in Status]


def role_cells(values: dict[str, str]) -> str:
    """The cells of the role columns of a row, in the order of `roles.toml`: the
    value of each role in `values`, and an empty cell for the others."""
    return "|" + "".join(
        f" {values[role]} |" if role in values else "  |"
        for role in bundled_roles().axes
    )


def test_render_page_marks_the_roles_that_turn_a_service_on_or_off():
    records = service_records(
        ("org.example.weatherd", False, "server"), ("org.example.tides", True, "admin")
    )
    page = render_page(weather_catalog(), records)
    assert "(services-weather)=\n## Weather\n" in page
    corner = corner_header("Service", "Role")
    assert f"| {corner} | [{bundled_roles().emojis['base']}](roles.md#base) |" in page
    # `ci` includes `server`, so it gets the mark of its record too.
    off = role_cells(dict.fromkeys(("server", "ci"), OFF_MARK))
    assert f"| [`org.example.weatherd`](services/org.example.weatherd.md) {off}" in page
    on = role_cells({"admin": ON_MARK})
    assert f"| [`org.example.tides`](services/org.example.tides.md) {on}" in page


def test_the_page_of_a_service_merges_its_kinds_and_ends_on_a_call_to_report():
    catalog = weather_catalog()
    family = catalog.families["weather"]
    family.entries["daemon", "com.apple.weatherd"] = Entry(
        "daemon",
        "com.apple.weatherd",
        "/usr/libexec/weatherd",
        ("on demand",),
        added="27.2",
        description="Forecasts of the city.",
        notes="Reads the barometer of the roof.",
        disabled=True,
    )
    family.entries["agent", "com.apple.weatherd"] = Entry(
        "agent", "com.apple.weatherd", "/usr/libexec/weatherd", ("at load",)
    )
    pages = service_pages(catalog, server_records("com.apple.weatherd"))
    assert sorted(pages) == [
        "com.apple.weatherd",
        "org.example.tides",
        "org.example.weatherd",
    ]
    page = pages["com.apple.weatherd"]
    assert page.startswith(
        "---\norphan: true\nedit-path: inframac/data/services/weather.toml\n---\n\n"
        "# {octicon}`server` com.apple.weatherd\n\nForecasts of the city.\n\n"
        f"{SIP_CAUTION}\n\n```{{container}} wrap-code\n"
        "Program\n: `/usr/libexec/weatherd`\n\n"
    )
    # The program, the family and the kind lead the facts, and the versions of
    # macOS that shipped the service close them.
    facts = page.split("```{container} wrap-code\n", 1)[1].split("\n```", 1)[0]
    assert [line for line in facts.splitlines() if line[:1] not in ("", ":")] == [
        "Program",
        "Family",
        "Kind",
        "Starts",
        "macOS default",
        f"{OFF_MARK} Off for",
        "Added",
    ]
    # A fact that both kinds share takes one definition, the others one per kind.
    assert "\n\nFamily\n: {ref}`Weather <services-weather>`\n\n" in page
    assert "\n\nKind\n: daemon and agent\n\n" in page
    assert (
        "\n\nStarts\n: daemon: [`on demand`](../services.md#start-on-demand)"
        "\n: agent: [`at load`](../services.md#start-at-load)\n\n"
    ) in page
    assert (
        "\n\nmacOS default\n: daemon: [`off`](../services.md#default-off)"
        "\n: agent: [`on`](../services.md#default-on)\n\n"
    ) in page
    server = f"[{bundled_roles().emojis['server']} `server`](../roles.md#server)"
    assert f"\n\n{OFF_MARK} Off for\n: daemon: {server}\n: agent: No role\n\n" in page
    # The line above `apply` names the state that the records set, and their roles.
    run = (
        "## Check and apply\n\n"
        "`check` the current status of this service:\n\n"
        "```shell-session\n"
        "$ uvx inframac check --only service:com.apple.weatherd\n```\n\n"
        f"`apply` turns this service off for {server}, as inframac recommends:\n\n"
        "```shell-session\n"
        "$ uvx inframac apply --only service:com.apple.weatherd\n```"
    )
    assert page.endswith(
        f"\n\nReads the barometer of the roof.\n\n{run}\n\n"
        "````{admonition} Report on this service\n:class: tip\n\n"
        "To add or correct a fact on this page, like what breaks while the service"
        f" is off, open an issue with the [service report form]({REPORT_FORM}"
        "&service=com.apple.weatherd&title=com.apple.weatherd). It opens with this"
        " service filled in.\n\n"
        "To share the state of this service on your Mac, add the output of this"
        " line to the form:\n\n"
        "```shell-session\n"
        "$ uvx inframac check --only service:com.apple.weatherd\n```\n\n"
        "The issue is public: leave out the names of your machines, accounts and"
        " networks.\n````\n"
    )
    # SIP protects the services of macOS alone.
    assert SIP_CAUTION not in pages["org.example.weatherd"]
    # No record names this service, so a command would select none.
    assert "uvx inframac" not in pages["org.example.weatherd"]


def test_the_page_of_a_service_shows_each_paragraph_of_its_notes_once():
    """A paragraph that the notes of two kinds share shows once. A fenced block
    stays whole, even with a blank line and a shared paragraph in it."""
    catalog = weather_catalog()
    family = catalog.families["weather"]
    shared = "Reads the barometer of the roof."
    fence = f"```text\nOn the roof:\n\n{shared}\n\n```"
    family.entries["daemon", "com.apple.weatherd"] = Entry(
        "daemon",
        "com.apple.weatherd",
        "/usr/libexec/weatherd",
        ("on demand",),
        notes=f"{shared}\n\nReads the rain gauge of the garden.",
    )
    family.entries["agent", "com.apple.weatherd"] = Entry(
        "agent",
        "com.apple.weatherd",
        "/usr/libexec/weatherd",
        ("at load",),
        notes=f"{shared}\n\n{fence}",
    )
    page = service_pages(catalog, [])["com.apple.weatherd"]
    assert (
        f"```\n\n{shared}\n\nReads the rain gauge of the garden.\n\n{fence}\n\n"
    ) in page
    assert page.count(shared) == 2


def test_the_page_of_a_service_names_the_roles_that_turn_it_on():
    """The roles of a record that turns a service on get a fact of their own."""
    records = service_records(("org.example.tides", True, "admin"))
    page = service_pages(weather_catalog(), records)["org.example.tides"]
    admin = f"[{bundled_roles().emojis['admin']} `admin`](../roles.md#admin)"
    assert (
        f"\n\n{OFF_MARK} Off for\n: No role\n\n{ON_MARK} On for\n: {admin}\n\nAdded\n"
    ) in page
    # A service that no role turns on gets no such fact.
    page = service_pages(weather_catalog(), [])["org.example.tides"]
    assert f"{ON_MARK} On for" not in page


def test_each_start_of_the_catalog_has_a_definition_on_the_services_page():
    """The services page defines each value of *Starts* that the catalog holds."""
    page = (Path(__file__).parents[1] / "docs" / "services.md").read_text(
        encoding="UTF-8"
    )
    targets = set(re.findall(r"^\(start-([\w-]+)\)=$", page, re.MULTILINE))
    starts = {
        start
        for family in load_catalog().families.values()
        for entry in family.entries.values()
        for start in entry.starts
    }
    missing = sorted(
        start
        for start in starts
        if ("every" if start.startswith("every ") else start.replace(" ", "-"))
        not in targets
    )
    assert not missing


def test_each_default_of_a_service_page_has_a_definition_on_the_services_page():
    """The services page defines each value of *macOS default* that a page links."""
    page = (Path(__file__).parents[1] / "docs" / "services.md").read_text(
        encoding="UTF-8"
    )
    targets = set(re.findall(r"^\(default-([\w-]+)\)=$", page, re.MULTILINE))
    linked = {
        anchor
        for text in service_pages(load_catalog(), bundled_records()).values()
        for anchor in re.findall(r"\(\.\./services\.md#default-([\w-]+)\)", text)
    }
    assert linked
    assert linked <= targets


def test_the_default_of_a_service_names_its_flags_and_skips_a_removed_service():
    catalog = weather_catalog()
    entries = catalog.families["weather"].entries
    weatherd = entries["daemon", "org.example.weatherd"]
    flags = ("Weather/Rain", "Weather/Hail")
    entries[weatherd.kind, weatherd.label] = dataclasses.replace(
        weatherd, disabled_flags=flags
    )
    tides = entries["agent", "org.example.tides"]
    entries[tides.kind, tides.label] = dataclasses.replace(tides, removed="27.3")
    pages = service_pages(catalog, [])
    assert (
        "\n\nmacOS default\n: [`set by a feature flag`](../services.md#default-flag):"
        " `Weather/Rain`, `Weather/Hail`\n\n"
    ) in pages["org.example.weatherd"]
    assert "macOS default" not in pages["org.example.tides"]


SELECTION = ("hosts", "machine_roles", "accounts", "only", "skip", "roles")
"""The parameters of a command that choose its machines and its records."""


def page_commands(text: str) -> list[tuple[str, dict[str, Any]]]:
    """The name and the parsed parameters of each `uvx inframac` command of `text`.

    The shell expands `$USER` and splits each line, then the command of the CLI
    parses its arguments, as in a terminal.
    """
    found = []
    for line in re.findall(r"^\$ uvx inframac (.+)$", text, re.MULTILINE):
        name, *args = shlex.split(line.replace("$USER", "alice"))
        command = inframac.get_command(click.Context(inframac), name)
        assert command is not None, line
        found.append((name, command.make_context(name, args).params))
    return found


def run_on_this_mac(
    name: str, params: dict[str, Any], records: list[Record]
) -> list[Record]:
    """The records that the command `name` runs on this Mac, with no inventory.

    The Mac is the one that the CLI builds from `params`. Its records must agree:
    two that set the same thing would resolve to errors.
    """
    command = inframac.get_command(click.Context(inframac), name)
    assert command is not None
    selection = {key: params[key] for key in ("only", "skip", "roles")}
    (machine,) = _machines(
        Context(command),
        params["hosts"],
        params["machine_roles"],
        params["accounts"],
        ask=False,
        **selection,
    )
    roles = bundled_roles()
    kept = select(
        records,
        only=params["only"],
        skip=(*params["skip"], *machine.skip),
        roles=params["roles"],
    )
    assert conflicts(kept, roles, machine) == [], params["only"]
    return [record for record in kept if roles.scopes(record, machine)]


def test_the_commands_of_the_page_of_a_service_run_its_records_alone(monkeypatch):
    """Each command parses, and runs the records of the service of its page on this
    Mac, with no inventory.

    The page of a service that no record names gives no command. The call to
    report on a service that a record names gives its `check` command again.
    """
    records = bundled_records()
    monkeypatch.setattr("inframac.cli.machines.bundled_records", lambda: records)
    labels: dict[str, list[Record]] = {}
    for record in records:
        if isinstance(record, ServiceRecord):
            labels.setdefault(record.label, []).append(record)
    for label, page in service_pages(load_catalog(), records).items():
        commands = page_commands(page)
        expected = ["check", "apply", "check"] if label in labels else []
        assert [name for name, _ in commands] == expected, label
        for name, params in commands:
            assert params["hosts"] == (), label
            assert run_on_this_mac(name, params, records) == labels[label], label


def test_record_blocks_part_the_notes_from_the_loose_comments():
    """A comment in a record or in its multi-line string belongs to its TOML."""
    assert record_blocks(ORCHARD_RECORDS) == [
        "Picks the apples before the frost.",
        RecordBlock(
            "defaults",
            "Pick at dawn.",
            '[[defaults]]\ndomain = "org.example.orchard"\n# The hour is local.\n'
            'key = "PickHour"\nvalue = 6\nroles = ["server"]',
            3,
            9,
        ),
        "The basket has no record: the orchard sells it.",
        RecordBlock(
            "defaults",
            "",
            '[[defaults]]\ndomain = "org.example.orchard"\nkey = "Recipe"\n'
            "value = '''\n# Apple pie\n\nBake for 40 minutes.\n'''\n"
            'roles = ["admin"]',
            13,
            21,
        ),
    ]


def test_the_lines_of_each_record_block_hold_its_notes_and_its_toml():
    """The lines that the card of a record links to hold its notes, then its TOML."""
    for name, text in bundled_files():
        lines = text.split("\n")
        for block in record_blocks(text):
            if not isinstance(block, RecordBlock):
                continue
            toml = block.text.split("\n")
            header = block.last - len(toml) + 1
            assert block.first <= header, (name, block.first)
            assert lines[header - 1 : block.last] == toml, (name, block.first)
            above = lines[block.first - 1 : header - 1]
            notes = block.notes.split("\n") if block.notes else []
            assert len(above) == len(notes), (name, block.first)
            assert all(line.startswith("#") for line in above), (name, block.first)


def test_each_record_block_is_the_toml_of_its_record():
    """The blocks of each file of records cut it at the records that TOML reads."""
    for name, text in bundled_files():
        found: dict[str, list[dict]] = {}
        for block in record_blocks(text):
            if isinstance(block, RecordBlock):
                document = tomllib.loads(block.text)
                assert list(document) == [block.kind], name
                found.setdefault(block.kind, []).extend(document[block.kind])
        assert found == tomllib.loads(text), name


CODE_TERM_RE = re.compile(
    r"(?<![\w./-])(?:"
    r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+"
    r"|(?:com|io|net|org)\.[\w-]+(?:\.[\w-]+)+"
    r"|~?/(?:Applications|Library|System|Users|private|usr)/\S+"
    r")"
)
"""A term of code in a note: a snake-case ID, like the ID of an mSCP rule, a
reverse-DNS domain, or a path."""

NOTE_CODE_RE = re.compile(r"`[^`]*`|\]\([^)]*\)|<https?://[^>]*>|https?://\S+")
"""The code spans, link targets and URLs of a note."""

VALUE_LINE_RE = re.compile(
    r"^\s*(?:-?\d+|true|false)(?:\s*,\s*(?:true|false))?(?:\s*:|\s{2,})\s"
)
"""A line of a note that opens on a value, then gives its meaning."""


def _notes() -> list[tuple[str, str]]:
    """The notes and the loose comments of each bundled file of records."""
    return [
        (name, block.notes if isinstance(block, RecordBlock) else block)
        for name, text in bundled_files()
        for block in record_blocks(text)
    ]


def _prose(note: str) -> list[str]:
    """The lines of `note`, with its fences, code spans, links and URLs blanked."""
    kept = []
    fence = False
    for line in note.split("\n"):
        mark = line.strip()
        if mark.startswith("```"):
            if fence and not mark.strip("`"):
                fence = False
            elif not fence and mark.strip("`") and not mark.startswith("```{"):
                fence = True
            kept.append("")
        else:
            kept.append("" if fence else line)
    blank = NOTE_CODE_RE.sub(
        lambda match: re.sub(r"[^\n]", " ", match.group()), "\n".join(kept)
    )
    return blank.split("\n")


def test_the_notes_of_the_records_quote_their_terms_of_code():
    """An mSCP rule, a domain or a path in a note renders as code."""
    unquoted = [
        f"{name}: {match.group()}"
        for name, note in _notes()
        for line in _prose(note)
        for match in CODE_TERM_RE.finditer(line)
    ]
    assert not unquoted


def test_the_notes_of_the_records_list_their_values():
    """Lines that each give a value and its meaning form a Markdown list.

    Markdown joins the lines of a paragraph: without the list, they render as one
    line.
    """
    joined = [
        f"{name}: {first.strip()}"
        for name, note in _notes()
        for first, second in itertools.pairwise(_prose(note))
        if VALUE_LINE_RE.match(first) and VALUE_LINE_RE.match(second)
    ]
    assert not joined


ENGLISH_DAEMONS = frozenset({
    "bird",
    "deleted",
    "gamed",
    "heard",
    "homed",
    "scrod",
    "timed",
})
"""Daemons whose names are also English words, which a note can use as prose."""


def test_the_notes_name_each_daemon_as_code():
    """A daemon of the catalog, or `launchd`, in a note renders as code.

    The notes of the records and of the services count, and a daemon is a program
    of the catalog whose name ends in `d`, like `logd`.
    """
    catalog = load_catalog()
    entries = [
        (f"{family.key}.toml", entry)
        for family in catalog.families.values()
        for entry in family.entries.values()
    ]
    daemons = {
        name
        for _, entry in entries
        if re.fullmatch(r"[a-z]+d", name := entry.program.rpartition("/")[2])
    }
    names = "|".join(sorted(daemons - ENGLISH_DAEMONS | {"launchd"}))
    daemon_re = re.compile(rf"(?<![\w./'-])(?:{names})(?![\w/-]|\.\w)")
    notes = [*_notes(), *((name, entry.notes) for name, entry in entries)]
    bare = [
        f"{name}: {match.group()}"
        for name, note in notes
        for line in _prose(note)
        for match in daemon_re.finditer(line)
    ]
    assert not bare


def test_the_page_of_a_file_of_records_marks_its_roles_and_follows_the_file():
    records = load_records([("orchard.toml", ORCHARD_RECORDS)], RECORD_KINDS)
    page = record_pages([("orchard.toml", ORCHARD_RECORDS)], records)["orchard"]
    assert page.startswith(
        "---\norphan: true\nedit-path: inframac/data/records/orchard.toml\n---\n\n"
        "# {octicon}`checklist` orchard.toml\n\n"
        "````{admonition} Share the values of your Mac\n:class: tip\n\n"
    )
    # The call to share the values of a Mac comes before the table.
    capture = (
        "```shell-session\n$ uvx inframac capture --domain org.example.orchard\n```"
    )
    assert page.count(capture) == 1
    assert page.index(capture) < page.index(f"{APPLY_MARK} marks each role")
    # `ci` includes `server`, so it applies the record of `server` too.
    row = (
        "| [`defaults:org.example.orchard:PickHour`]"
        "(#defaults-org-example-orchard-pickhour) "
        + role_cells(dict.fromkeys(("server", "ci"), APPLY_MARK))
    )
    assert row in page
    emojis = bundled_roles().emojis
    server = f"[{emojis['server']} `server`](../roles.md#server)"
    ci = f"[{emojis['ci']} `ci`](../roles.md#ci)"
    assert "\n\n```{note}\nPicks the apples before the frost.\n```\n\n" in page
    # The section opens on the facts of the record: the roles that apply it, and
    # its file, whose link opens on its lines, from its notes to its last key.
    assert (
        "\n\n## `defaults:org.example.orchard:PickHour`\n\n"
        "````{container} wrap-code record\n"
        f"Applies to\n: {server}, {ci}\n\n"
        "Source\n: [`orchard.toml`]"
        f"({SOURCE_URL}/inframac/data/records/orchard.toml#L3-L9)\n\n"
        "Pick at dawn.\n\n"
        '```toml\n[[defaults]]\ndomain = "org.example.orchard"\n'
    ) in page
    # The section ends with the commands that check, then apply, its record, each
    # after the line that says what it does.
    assert (
        f'roles = ["server"]\n```\n\n{RECORD_CHECK}\n\n```shell-session\n'
        "$ uvx inframac check --only defaults:org.example.orchard:PickHour\n"
        f"```\n\n`apply` sets the value of this record for {server} and {ci}, as"
        " inframac recommends:\n\n```shell-session\n"
        "$ uvx inframac apply --only defaults:org.example.orchard:PickHour\n"
        "```\n````"
    ) in page
    # No text explains the commands above the records.
    assert "\n```\n\n```{note}\nPicks the apples before the frost." in page
    assert page.count(RECORD_CHECK) == page.count("$ uvx inframac check") == 2
    assert page.count("$ uvx inframac apply") == 2
    # The services have pages of their own.
    assert record_pages([("services.toml", "")], []) == {}


def test_a_command_names_the_role_or_the_machine_that_its_record_needs(
    monkeypatch,
):
    """Records of one ID that set the same thing for two roles get commands that
    keep the records of one role of their record. A record that no role parts from
    its rival gets commands that name the roles of this Mac. A record that a run on
    this Mac leaves out gets commands that name a machine of an inventory.

    Each command on this Mac runs the record of its section alone. The line above
    each command says what it does, and where.
    """
    records = load_records([("orchard.toml", RIVAL_RECORDS)], RECORD_KINDS)
    monkeypatch.setattr("inframac.cli.machines.bundled_records", lambda: records)
    page = record_pages([("orchard.toml", RIVAL_RECORDS)], records)["orchard"]
    sections = page.split("\n## ")[1:]
    line = re.compile(r"^\$ uvx inframac (\S+)(.*) --only (\S+)(.*)$", re.MULTILINE)
    options = [line.findall(section) for section in sections]
    expected = [
        (" --role server", "defaults:org.example.orchard:PickHour", ""),
        (" --role desktop", "defaults:org.example.orchard:PickHour", ""),
        (" --role admin", "defaults:org.example.orchard:Recipe", ""),
        (" --role guest", "defaults:org.example.orchard:Recipe", ""),
        (
            ' --machine-role base --account "$USER=admin"',
            "defaults:org.example.orchard:Ladder",
            "",
        ),
        (" --role server", "defaults:org.example.orchard:Ladder", ""),
        ("", "defaults:org.example.orchard:Basket", ""),
        ("", "machine-name:ComputerName", f" {EXAMPLE_HOST}"),
    ]
    assert options == [[("check", *found), ("apply", *found)] for found in expected]
    leads = re.findall(
        r"^(.*)\n\n```shell-session\n\$ uvx inframac check", page, re.MULTILINE
    )
    assert leads == [*(RECORD_CHECK,) * 7, HOST_CHECK]
    apply = (
        f"\n\n`apply` sets the value of this record on `{EXAMPLE_HOST}`, as"
        " inframac recommends:\n\n```shell-session\n"
        f"$ uvx inframac apply --only machine-name:ComputerName {EXAMPLE_HOST}\n"
        "```\n````"
    )
    assert sections[-1].rstrip().endswith(apply)
    defaults = [record for record in records if isinstance(record, DefaultsRecord)]
    for record, section in zip(defaults, sections[:-1], strict=True):
        for name, params in page_commands(section):
            assert run_on_this_mac(name, params, records) == [record], section


def test_the_section_of_each_record_checks_its_records_on_this_mac(monkeypatch):
    """Each section of a page of a file of records ends with a `check` command that
    parses, and runs records of the ID of its title on this Mac, with no inventory.
    Together, the sections of an ID run each of its records that a role applies.

    A run on this Mac leaves out some records, like the names of the Mac: their
    command runs on a machine of an inventory. `--only` reads a glob, which the ID of
    a key path with brackets breaks: the pattern escapes it. The line above each
    command says which Mac it checks.
    """
    records = bundled_records()
    monkeypatch.setattr("inframac.cli.machines.bundled_records", lambda: records)
    roles = bundled_roles()
    applied: dict[str, list[Record]] = {}
    for record in records:
        if roles.applying(record):
            applied.setdefault(record.id, []).append(record)
    ran: dict[str, list[Record]] = {}
    pages = record_pages(bundled_files(), bundled_records(retired=True))
    for page in pages.values():
        for section in page.split("\n## ")[1:]:
            record_id = section.split("`")[1]
            if section.split("\n", 1)[0].endswith("retired)"):
                # No run applies a retired record: its section checks nothing.
                assert page_commands(section) == [], record_id
                continue
            ((name, params), (again, other)) = page_commands(section)
            assert (name, again) == ("check", "apply"), record_id
            assert {key: other[key] for key in SELECTION} == {
                key: params[key] for key in SELECTION
            }, record_id
            lead = HOST_CHECK if params["hosts"] else RECORD_CHECK
            assert f"\n\n{lead}\n\n```shell-session\n" in section, record_id
            assert "\n\n`apply` sets the value of this record " in section, record_id
            if select(applied[record_id], skip=THIS_MAC_SKIP):
                assert params["hosts"] == (), record_id
                found = run_on_this_mac(name, params, records)
            else:
                assert params["hosts"] == (EXAMPLE_HOST,), record_id
                assert params["machine_roles"] == (), record_id
                found = select(records, only=params["only"])
            assert found, record_id
            assert {record.id for record in found} == {record_id}, record_id
            ran.setdefault(record_id, []).extend(found)
    for record_id, expected in applied.items():
        if record_id in ran:
            assert {id(record) for record in ran[record_id]} == {
                id(record) for record in expected
            }, record_id


def test_the_capture_line_of_each_page_reads_the_domains_of_its_file():
    """The `capture` line of the page of each file of records reads each domain of
    the `defaults` records of the file that are not retired, each alone, on this
    Mac. A file without such records gets no line."""
    records = bundled_records(retired=True)
    for name, page in record_pages(bundled_files(), records).items():
        domains = {
            record.domain
            for record in records
            if isinstance(record, DefaultsRecord)
            and record.source.startswith(f"{name}.toml#")
            and record.retired is None
        }
        captures = [
            params for command, params in page_commands(page) if command == "capture"
        ]
        if not domains:
            assert captures == [], name
            continue
        (params,) = captures
        assert params["host"] is None, name
        assert set(params["patterns"]) == domains, name
        for pattern in params["patterns"]:
            matched = [domain for domain in domains if fnmatchcase(domain, pattern)]
            assert matched == [pattern], name


def test_the_records_of_one_id_add_their_roles_to_their_titles():
    text = (
        '[[defaults]]\ndomain = "org.example.orchard"\nkey = "PickHour"\n'
        'value = 6\nroles = ["server", "guest"]\n\n'
        '[[defaults]]\ndomain = "org.example.orchard"\nkey = "PickHour"\n'
        'value = 9\nroles = ["desktop"]\n'
    )
    records = load_records([("orchard.toml", text)], RECORD_KINDS)
    page = record_pages([("orchard.toml", text)], records)["orchard"]
    for roles, anchor in (("server, guest", "server-guest"), ("desktop", "desktop")):
        title = f"`defaults:org.example.orchard:PickHour` ({roles})"
        assert f"\n\n## {title}\n\n" in page
        assert f"| [{title}](#defaults-org-example-orchard-pickhour-{anchor}) |" in page


def test_each_record_of_a_page_has_an_anchor_of_its_own():
    """A link to one record reaches it alone, by the anchor of its title."""
    records = bundled_records(retired=True)
    for stem, page in record_pages(bundled_files(), records).items():
        anchors = re.findall(r"^\| \[.+?\]\(#([a-z0-9-]+)\) \|", page, re.MULTILINE)
        assert len(anchors) == page.count("\n## "), stem
        assert [anchor for anchor, n in Counter(anchors).items() if n > 1] == [], stem


def test_the_source_of_each_record_names_its_file_and_opens_on_its_lines():
    """The *Source* fact of each record names its file alone: its link opens the
    file at the lines of the record."""
    records = bundled_records(retired=True)
    for stem, page in record_pages(bundled_files(), records).items():
        sources = re.findall(r"^Source\n: (.+)$", page, re.MULTILINE)
        assert len(sources) == page.count("\n## "), stem
        link = (
            rf"\[`{re.escape(stem)}\.toml`\]"
            rf"\({re.escape(SOURCE_URL)}/\S+\.toml#L\d+(-L\d+)?\)"
        )
        assert [source for source in sources if not re.fullmatch(link, source)] == []


def test_each_record_of_the_package_links_to_a_page_that_the_docs_build_writes():
    """The status page of a machine links each record of the package to its docs,
    a retired one included, which a machine file can revive."""
    records = bundled_records(retired=True)
    urls = record_urls(records)
    assert len(urls) == len(records)
    pages = record_pages(bundled_files(), records)
    services = service_pages(load_catalog(), bundled_records())
    for record in records:
        path, _, anchor = (
            urls[record.source].removeprefix(f"{DOCS_URL}/").partition("#")
        )
        folder, _, page = path.partition("/")
        if folder == SERVICE_FOLDER:
            assert page in services, record.source
        else:
            assert folder == RECORD_FOLDER, record.source
            assert f"](#{anchor}) |" in pages[page], record.source


def test_the_docs_url_is_the_documentation_url_of_the_project():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    project = tomllib.loads(pyproject.read_text(encoding="UTF-8"))["project"]
    assert project["urls"]["Documentation"] == DOCS_URL


RETIRED_ORCHARD = (
    '[[defaults]]\ndomain = "org.example.orchard"\nkey = "PickHour"\n'
    'value = 6\nroles = ["server"]\n\n'
    '[[defaults]]\ndomain = "org.example.orchard"\nkey = "PickHour"\n'
    'value = 5\nroles = ["server"]\nretired = "0.4.0"\n'
    'tested = { "27.2.1" = "ignored" }\n\n'
    '[[defaults]]\ndomain = "org.example.orchard"\nkey = "PickMinute"\n'
    'value = 30\nroles = ["server"]\nretired = "0.4.0"\n'
    'successor = "defaults:org.example.orchard:PickHour"\n'
    'tested = { "27.2.1" = "ignored" }\n'
)
"""A file of records with a record, a retired one of the same ID, and a retired one
that a successor replaces."""


def test_the_page_of_a_retired_record_links_its_successor_and_checks_nothing():
    records = load_records(
        [("orchard.toml", RETIRED_ORCHARD)], RECORD_KINDS, retired=True
    )
    page = record_pages([("orchard.toml", RETIRED_ORCHARD)], records)["orchard"]
    # The record of the same ID keeps the title it had before the other retired.
    assert "\n\n## `defaults:org.example.orchard:PickHour`\n\n" in page
    assert "\n\n## `defaults:org.example.orchard:PickHour` (retired)\n\n" in page
    # The facts of a retired record add its release, its successor and its tests.
    assert (
        "\n\n## `defaults:org.example.orchard:PickMinute` (retired)\n\n"
        "````{container} wrap-code record\n"
        "Applies to\n: No role\n\n"
        "Retired in\n: inframac `0.4.0`. A machine file runs it again with"
        " [`revive`](../configuration.md#inventory).\n\n"
        "Replaced by\n: [`defaults:org.example.orchard:PickHour`]"
        "(../records/orchard.md#defaults-org-example-orchard-pickhour)\n\n"
        "Tested\n: macOS `27.2.1`: ignored\n\n"
        "Source\n: [`orchard.toml`]"
        f"({SOURCE_URL}/inframac/data/records/orchard.toml#L15-L22)"
    ) in page
    assert page.count("$ uvx inframac check") == 1
    assert page.count("$ uvx inframac apply") == 1
    assert page.count(RECORD_REPORT_FORM) == 2
    # The call to report a test closes the section of each retired record.
    call_end = "leave out the names of your machines, accounts and networks.\n```\n````"
    for section in page.split("\n## ")[1:]:
        title = section.split("\n", 1)[0]
        assert section.rstrip().endswith(call_end) == title.endswith("(retired)"), title


def test_each_call_to_action_of_a_generated_page_sits_in_an_admonition():
    """Each link to an issue form, on each page that the docs build writes, sits in
    an admonition, where `AGENTS.md` puts each call to action."""
    records = bundled_records()
    pages = {
        **service_pages(load_catalog(), records),
        **record_pages(bundled_files(), bundled_records(retired=True)),
        "records": learn_call(),
    }
    for name, page in pages.items():
        fences: list[tuple[str, str]] = []
        for line in page.split("\n"):
            mark = re.match(r"(`{3,})(.*)$", line)
            if mark and mark[2]:
                fences.append((mark[1], mark[2]))
            elif mark and fences and len(mark[1]) >= len(fences[-1][0]):
                fences.pop()
            if "/issues/new?template=" in line:
                infos = [info for _, info in fences]
                assert any(info.startswith("{admonition}") for info in infos), name
        classes = re.findall(r"^`{3,}\{admonition\}.*\n(.*)$", page, re.MULTILINE)
        assert set(classes) <= {":class: tip"}, name


@pytest.mark.parametrize(
    ("form", "page", "field", "value"),
    [
        (
            REPORT_FORM,
            lambda: service_pages(weather_catalog(), [])["org.example.weatherd"],
            "service",
            "org.example.weatherd",
        ),
        (
            SETTINGS_FORM,
            lambda: record_pages(
                [("orchard.toml", ORCHARD_RECORDS)],
                load_records([("orchard.toml", ORCHARD_RECORDS)], RECORD_KINDS),
            )["orchard"],
            "page",
            "records/orchard",
        ),
        (SETTINGS_FORM, learn_call, "page", "records"),
        (
            RECORD_REPORT_FORM,
            lambda: record_pages(
                [("orchard.toml", RETIRED_ORCHARD)],
                load_records(
                    [("orchard.toml", RETIRED_ORCHARD)], RECORD_KINDS, retired=True
                ),
            )["orchard"],
            "record",
            "defaults:org.example.orchard:PickHour",
        ),
    ],
)
def test_the_call_to_report_fills_a_field_of_its_form(form, page, field, value):
    """The link names a form of the repository, and fills one of its fields.

    GitHub fills each field of an issue form from the query parameter named after
    its `id`.
    """
    link = re.search(rf"{re.escape(form)}[^)]*", page())
    assert link
    query = parse_qs(urlsplit(link.group()).query)
    root = Path(__file__).parents[1]
    text = (root / ".github" / "ISSUE_TEMPLATE" / query.pop("template")[0]).read_text(
        encoding="UTF-8"
    )
    fields = re.findall(r"^    id: (\S+)$", text, re.MULTILINE)
    assert query.pop("title") == [value]
    assert query == {field: [value]}
    assert field in fields


def test_the_page_of_a_file_of_records_links_each_bare_url():
    text = (
        "# The frost dates come from https://example.com/frost.\n"
        "\n"
        "# Source: https://example.com/orchard/harvest.h:\n"
        "[[defaults]]\n"
        'domain = "org.example.orchard"\n'
        'key = "PickHour"\n'
        "value = 6\n"
        'roles = ["server"]\n'
    )
    records = load_records([("orchard.toml", text)], RECORD_KINDS)
    page = record_pages([("orchard.toml", text)], records)["orchard"]
    assert "The frost dates come from <https://example.com/frost>." in page
    assert "Source: <https://example.com/orchard/harvest.h>:" in page


WEATHER_SERVICE = (
    '[[service]]\nlabel = "org.example.weatherd"\nenabled = false\nroles = ["server"]\n'
)
"""A file of records that turns a service off on servers."""


def test_the_records_index_counts_the_records_that_each_role_applies():
    records = load_records(
        [("orchard.toml", ORCHARD_RECORDS), ("services.toml", WEATHER_SERVICE)],
        RECORD_KINDS,
    )
    index = records_index(records)
    orchard = role_cells({"server": "1", "ci": "1", "admin": "1"})
    assert f"| [`orchard.toml`](records/orchard.md) | 2 {orchard}" in index
    services = role_cells({"server": "1", "ci": "1"})
    assert f"| [`services.toml`](services.md) | 1 {services}" in index


WEATHER_RELEASE = MscpRelease(
    "release_1.0",
    "1.0",
    {
        "audit_clouds_configure": MscpRule("Configure the Clouds", "Auditing", ()),
        "os_raincoat_disable": MscpRule(
            "Disable the Raincoat", "Operating System", ("cis_lvl1", "cis_lvl2")
        ),
        "os_umbrella_enable": MscpRule(
            "Enable the Umbrella", "Operating System", ("cis_lvl1",)
        ),
    },
)
"""A release of mSCP with one rule of each state for `WEATHER_RECORDS`."""

WEATHER_RECORDS = (
    "# Keep the raincoat: `os_raincoat_disable` leaves the walker wet.\n"
    "[[defaults]]\n"
    'domain = "org.example.weather"\n'
    'key = "Umbrella"\n'
    "value = true\n"
    'roles = ["desktop"]\n'
    'mscp = "os_umbrella_enable"\n'
)
"""A file of records that applies one rule and declines another."""


def test_the_mscp_page_counts_the_rules_of_each_state():
    files = [("weather.toml", WEATHER_RECORDS)]
    page = mscp_page(WEATHER_RELEASE, files, load_records(files, RECORD_KINDS))
    assert "| All the rules | 3 | 1 | 1 | 1 |" in page
    assert "| `cis_lvl1` | 2 | 1 | 1 |  |" in page
    assert "| `cis_lvl2` | 1 |  | 1 |  |" in page
    assert "| Auditing | 1 |  |  | 1 |\n| Operating System | 2 | 1 | 1 |  |\n" in page
    umbrella = "records/weather.md#defaults-org-example-weather-umbrella"
    assert f"| [`os_umbrella_enable`]({umbrella}) |  | {APPLY_MARK} |" in page
    assert (
        "`os_raincoat_disable`\n: Disable the Raincoat. A note of"
        f" [`weather.toml`]({umbrella}) names it, and no `mscp` key does."
    ) in page


def test_a_retired_record_applies_no_mscp_rule():
    files = [("weather.toml", WEATHER_RECORDS + 'retired = "0.4.0"\n')]
    records = load_records(files, RECORD_KINDS, retired=True)
    page = mscp_page(WEATHER_RELEASE, files, records)
    assert "| All the rules | 3 |  | 1 | 2 |" in page


MSCP_RULE_RE = re.compile(
    r"(?:audit|auth|icloud|os|pwpolicy|supplemental|system_settings)_[\w-]+"
)
"""The shape of the ID of an mSCP rule."""


def test_each_mscp_rule_of_the_records_is_a_rule_of_the_release():
    """The `mscp` keys and the notes of the records name rules that exist.

    A rule that mSCP renamed, or a misspelled one, would leave the mSCP page short
    of a rule.
    """
    rules = load_mscp().rules
    named = {record.mscp for record in bundled_records() if record.mscp}
    for name, note in _notes():
        named.update(
            span
            for span in re.findall(r"`([^`\n]+)`", note)
            if MSCP_RULE_RE.fullmatch(span)
        )
    assert sorted(named - set(rules)) == []


def test_write_pages_deletes_the_page_of_a_service_gone(tmp_path):
    folder = tmp_path / "services"
    pages = {"org.example.weatherd": "Sun.\n", "org.example.tides": "Moon.\n"}
    assert write_pages(pages, folder) == [
        folder / "org.example.tides.md",
        folder / "org.example.weatherd.md",
    ]
    assert write_pages({"org.example.weatherd": "Sun.\n"}, folder) == [
        folder / "org.example.tides.md"
    ]
    assert [path.name for path in folder.iterdir()] == ["org.example.weatherd.md"]


MIRROR_RE = re.compile(
    r"^```\{python:render\}\n:mirror:\n(?P<code>.*?)^```\n\n"
    r"<!-- mirror -->\n(?P<region>.*?)^<!-- mirror-end -->$",
    re.DOTALL | re.MULTILINE,
)
"""A `python:render` block with `:mirror:`, then the region that holds its output.

The test runs each block itself: `rewrite_mirrors()` of click-extra needs
docutils, which the `test` group of the CI jobs does not install.
"""


@pytest.mark.once
def test_each_mirror_region_of_the_docs_holds_what_its_code_prints():
    """GitHub shows the region as committed, and the docs build never rewrites it.

    `click-extra refresh-directives docs` refreshes a region that drifted, like
    the feature table of the roles page after a new record.
    """
    docs = Path(__file__).parents[1] / "docs"
    checked, stale = 0, []
    for page in sorted(docs.rglob("*.md")):
        if {RECORD_FOLDER, SERVICE_FOLDER} & set(page.relative_to(docs).parts[:-1]):
            continue
        namespace: dict[str, object] = {}
        for code, region in MIRROR_RE.findall(page.read_text(encoding="UTF-8")):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(code, namespace)
            checked += 1
            if output.getvalue().strip() != region.strip():
                stale.append(page.relative_to(docs).as_posix())
    assert checked
    assert stale == []


def test_the_cli_page_renders_the_command_tree():
    """The CLI page renders its reference with `{click:tree}`.

    The directive walks the live command tree at build time, so each command
    gets its section. This test only checks that the block stays on the page.
    """
    cli_page = Path(__file__).parents[1] / "docs" / "cli.md"
    assert "```{click:tree} inframac" in cli_page.read_text(encoding="UTF-8")


HALF_OF_THE_SERVICES = "more than half of the background services of macOS"
"""The share of the services that a server turns off, as the readme and the server
tutorial state it: a claim that a test checks, with no number that each new
record would change."""


def test_a_server_turns_off_more_than_half_of_the_services_that_the_docs_say():
    """A server turns its daemons off, and its `admin` and `guest` accounts the
    same agents: together, more than half of the services of the catalog. A
    record that keeps a service on counts in neither.
    """
    services = [
        record
        for record in bundled_records()
        if isinstance(record, ServiceRecord) and not record.enabled
    ]
    roles = bundled_roles()

    def count(account: str | None) -> int:
        """The services that a server turns off for itself, or for one account."""
        accounts = () if account is None else (Account(account, (account,)),)
        server = Machine("server", ("server",), "local", accounts=accounts)
        return sum(account in roles.scopes(record, server) for record in services)

    daemons, agents = count(None), count("admin")
    assert count("guest") == agents
    catalog = sum(len(family.entries) for family in load_catalog().families.values())
    assert 2 * (daemons + agents) > catalog
    root = Path(__file__).parents[1]
    readme = (root / "readme.md").read_text(encoding="UTF-8")
    tutorial = (root / "docs" / "tutorials" / "server.md").read_text(encoding="UTF-8")
    assert readme.count(HALF_OF_THE_SERVICES) == 2
    assert tutorial.count(HALF_OF_THE_SERVICES) == 2


def _first_column(page: str, header: str) -> list[str]:
    """The cells of the first column of the table whose first header is `header`."""
    lines = page.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"| {header} "))
    cells = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        cells.append(line.split("|")[1].strip().strip("`"))
    return cells


def test_the_configuration_page_lists_each_kind_and_key_in_code_order():
    """The list of the record kinds and the table of the keys follow the code.

    The kinds run in the order of `RECORD_KINDS`, as the page says, each under an
    anchor of its own. Each key is a field of `Record`, but for `source`, which
    the loader sets.
    """
    page = Path(__file__).parents[1] / "docs" / "configuration.md"
    text = page.read_text(encoding="UTF-8")
    kinds = re.findall(
        r"^\(kind-([\w-]+)\)=\n\[`\1`\]\(#kind-\1\)$", text, re.MULTILINE
    )
    assert kinds == list(RECORD_KINDS)
    keys = [field.name for field in dataclasses.fields(Record)]
    assert _first_column(text, "Key") == [key for key in keys if key != "source"]
