"""Commands that work on the records and on the catalog of services."""

from __future__ import annotations

import base64
import getpass
import logging
import re
import sys
import time
from pathlib import Path
from typing import Final

from click_extra import (
    UsageError,
    argument,
    echo,
    file_path,
    getchar,
    option,
    pass_context,
)

from ..catalog import (
    CatalogError,
    default_folder,
    load_catalog,
    merge,
    running,
    version_key,
    write_catalog,
    write_texts,
)
from ..engine.facts import Facts
from ..engine.lint import (
    collect_binaries,
    default_keys_file,
    dump_key_history,
    dump_key_scan,
    lint,
    load_key_history,
    load_key_scan,
    merge_keys,
    scan_keys,
    scan_this_mac,
    scanned_keys,
)
from ..engine.plan import machine_of_records
from ..engine.run import bundled_records, bundled_roles, make_target
from ..inventory import Machine
from ..ops import launchd, survey
from ..ops.chromium import pack
from ..ops.defaults import HOME_PLACEHOLDER
from ..ops.files import ACCOUNT_PLACEHOLDER
from ..ops.system import MACHINE_PLACEHOLDER, NOT_SET, read_names
from ..secrets import SecretReference
from ..transport.base import TransportError
from ..transport.local import LocalTarget
from .main import INVENTORY, machines_for, subcommand, timeout_option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from click_extra import Context

    from ..engine.records import Record
    from ..transport.base import Target


THIS_MAC: Final = "this Mac"
"""The name of this Mac in a run of `capture` or `learn` without an inventory.

The output of such a run names no machine and no account, so that it can go in a
public issue: see the settings report form of `.github/ISSUE_TEMPLATE/`.
"""


def _survey_machine(
    ctx: Context, host: str | None, records: Sequence[Record] = ()
) -> tuple[Machine, bool]:
    """The machine that `capture` or `learn` reads, and whether it is this Mac.

    Without HOST and without an inventory, it is this Mac, for the account that
    runs. The Mac takes the machine roles of `records`, and the account their
    account roles, so that each record compares with that account.

    :raises UsageError: on a run without HOST and with an inventory.
    """
    if host is not None:
        (machine,) = machines_for(ctx, [host])
        return machine, False
    if ctx.meta.get(INVENTORY) is not None:
        msg = (
            "Give HOST, a machine of the inventory. Without an inventory, the command"
            " reads this Mac."
        )
        raise UsageError(msg, ctx=ctx)
    machine = machine_of_records(
        records, bundled_roles(), name=THIS_MAC, account=getpass.getuser()
    )
    return machine, True


def _anonymizer(target: Target) -> Callable[[str], str]:
    """Replace the home folder, the account and the names of this Mac with the
    placeholders of the records, so that the output of a run on this Mac names
    neither.

    The names are those of `scutil` and of the SMB server, in any case.
    """
    home = str(Facts(target).basics().get("home") or "").rstrip("/")
    names = set(read_names(target).values()) - {NOT_SET}
    patterns: list[tuple[re.Pattern[str], str]] = []
    if home:
        patterns.append((
            re.compile(rf"{re.escape(home)}(?![\w.-])"),
            HOME_PLACEHOLDER,
        ))
    user = re.escape(getpass.getuser())
    patterns.append((
        re.compile(rf"(?<![\w.-]){user}(?![\w.-])"),
        ACCOUNT_PLACEHOLDER,
    ))
    # The longest name first, since `HostName` can hold `LocalHostName`.
    patterns.extend(
        (
            re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])", re.IGNORECASE),
            MACHINE_PLACEHOLDER,
        )
        for name in sorted(names, key=len, reverse=True)
    )

    def anonymize(text: str) -> str:
        for pattern, placeholder in patterns:
            text = pattern.sub(placeholder, text)
        return text

    return anonymize


@subcommand(short_help="List the keys of a reference machine that the records lack.")
@argument("host", required=False)
@option(
    "--domain",
    "patterns",
    multiple=True,
    metavar="PATTERN",
    help="Keep only the domains whose name matches this glob pattern. Repeat to"
    " add one.",
)
@timeout_option
@pass_context
def capture(
    ctx: Context, host: str | None, patterns: tuple[str, ...], timeout: float
) -> None:
    """Compare the domains that the records name with those of HOST.

    List each key of these domains that no record names, and each value that
    differs from its record.

    Without HOST and without an inventory, read this Mac, for the account that
    runs, against the records of every role. The table then shows the home folder
    as {home}, the account as {account} and the names of this Mac as {machine}.
    """
    records = bundled_records()
    machine, here = _survey_machine(ctx, host, records)
    target = make_target(machine, timeout)
    try:
        with target:
            rows = survey.capture(machine, target, records, bundled_roles(), patterns)
            anonymize = _anonymizer(target) if here else None
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    headers: Sequence[str] = ("Account", "Domain", "Key", "Machine", "Records")
    if anonymize:
        headers = headers[1:]
        rows = [[anonymize(cell) for cell in row[1:]] for row in rows]
    if rows:
        ctx.print_table(rows, headers)
    echo(f"{len(rows)} keys.", err=True)


@subcommand(short_help="Print the keys that a change made by hand sets, as records.")
@argument("host", required=False)
@option(
    "--domain",
    "domains",
    multiple=True,
    metavar="DOMAIN",
    help="A domain to watch. Repeat to add one. Default: every domain of the account.",
)
@option(
    "--current-host",
    is_flag=True,
    help="Watch the domains of the current host, like `defaults -currentHost`.",
)
@timeout_option
@pass_context
def learn(
    ctx: Context,
    host: str | None,
    domains: tuple[str, ...],
    current_host: bool,
    timeout: float,
) -> None:
    """Export the domains of HOST, wait for a change made by hand, export again.

    Print each key that the change set, or deleted, as a defaults record, but
    the keys that macOS writes by itself, like counters and times. The wait
    reads a key press, so stdin must be a terminal. The records can go to a
    file.

    Without HOST and without an inventory, watch this Mac, for the account that
    runs. The records then show the home folder as {home}, the account as
    {account} and the names of this Mac as {machine}.
    """
    # The pause() of Click returns at once when stdin or stdout is not a
    # terminal: both exports then run together and find no change.
    if not sys.stdin.isatty():
        msg = "learn waits for a key press: run it in a terminal."
        raise UsageError(msg, ctx=ctx)
    machine, here = _survey_machine(ctx, host)
    target = make_target(machine, timeout)
    try:
        with target:
            names = list(domains) or survey.domain_names(target)
            first = survey.export(target, names, current_host=current_host)
            time.sleep(survey.NOISE_SECONDS)
            before = survey.export(target, names, current_host=current_host)
            echo(
                f"Make the change on {machine.name}, then press a key.",
                nl=False,
                err=True,
            )
            getchar()
            echo(err=True)
            after = survey.export(target, names, current_host=current_host)
            anonymize = _anonymizer(target) if here else None
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    found, left_out = survey.changed_by_hand(first, before, after)
    text = survey.as_records(found, current_host=current_host)
    if anonymize:
        # The `roles` of a record come from inframac, never from the Mac.
        text = "".join(
            line if line.startswith("roles = ") else anonymize(line)
            for line in text.splitlines(keepends=True)
        )
    echo(text, nl=False)
    echo(f"{len(found)} keys changed.", err=True)
    if left_out:
        echo(f"Left out {left_out} keys that macOS writes by itself.", err=True)


@subcommand(
    name="lint-records",
    short_help="Check the records against the system of this Mac.",
)
@option(
    "--scan/--no-scan",
    default=True,
    show_default=True,
    help="Look for each key of an Apple domain in the system binaries, which"
    " takes a minute and needs the Command Line Tools.",
)
@option(
    "--save",
    type=Path,
    default=None,
    help="Write the key scan of this Mac to this JSON file, to merge it elsewhere"
    " with --load. The file holds no path, account or host name.",
)
@option(
    "--load",
    "loads",
    type=Path,
    multiple=True,
    help="Merge a key scan that --save wrote, instead of scanning this Mac. Repeat"
    " to add one.",
)
@option(
    "--update",
    is_flag=True,
    help="Write what the key scans found into the file of keys.",
)
@option(
    "--keys",
    "keys_file",
    type=Path,
    default=None,
    help="The file of the keys that the scans found. Default: the file of the"
    " package, which --update writes in a checkout of inframac.",
)
@pass_context
def lint_records(
    ctx: Context,
    scan: bool,
    save: Path | None,
    loads: tuple[Path, ...],
    update: bool,
    keys_file: Path | None,
) -> None:
    """Report the records whose domain or key is wrong for this Mac.

    The errors are the domains that differ from the bundle ID of their app, the
    records of a sandboxed app without the full-disk-access gate, and the
    records that conflict. The warnings are the keys that no scanned binary
    carries. Exit with 1 on an error.

    With --save, --load or --update, scan the keys of the records instead,
    retired records included. List each key whose result differs from the
    nearest version of macOS in the file of keys. Exit with 0: the file follows
    each version of macOS.
    """
    if save or loads or update:
        merge_key_scans(ctx, scan, save, loads, update, keys_file)
        return
    if keys_file:
        msg = "--keys names the file of the key scans: add --save, --load or --update."
        raise UsageError(msg, ctx=ctx)
    scanner = None
    if scan:
        binaries = collect_binaries()
        logging.info(f"Scanning {len(binaries)} binaries.")

        def scanner(keys: set[str]) -> set[str]:
            return scan_keys(keys, binaries)

    findings = lint(bundled_records(), scan=scanner)
    if findings:
        ctx.print_table(
            [
                [
                    finding.record,
                    finding.source,
                    "warning" if finding.warning else "error",
                    finding.problem,
                ]
                for finding in findings
            ],
            ("Record", "Source", "Level", "Finding"),
        )
    errors = sum(not finding.warning for finding in findings)
    echo(f"{errors} errors, {len(findings) - errors} warnings.", err=True)
    if errors:
        ctx.exit(1)


def merge_key_scans(
    ctx: Context,
    scan: bool,
    save: Path | None,
    loads: tuple[Path, ...],
    update: bool,
    keys_file: Path | None,
) -> None:
    """The key scans of `lint-records`: see its help."""
    if loads and save:
        msg = "--save writes the scan of this Mac, which --load replaces."
        raise UsageError(msg)
    if not loads and not scan:
        msg = "--no-scan leaves no scan of this Mac for --save and --update."
        raise UsageError(msg)
    records = bundled_records(retired=True)
    known = scanned_keys(records)
    path = keys_file or default_keys_file()
    try:
        history = load_key_history(path)
        if loads:
            scans = [load_key_scan(load.read_text(encoding="UTF-8")) for load in loads]
        else:
            scans = [scan_this_mac(records)]
        if save:
            save.write_text(dump_key_scan(scans[0]), encoding="UTF-8")
    except (OSError, ValueError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    history = {key: versions for key, versions in history.items() if key in known}
    rows: list[list[str]] = []
    for one in sorted(scans, key=lambda one: version_key(one.version)):
        history, changes = merge_keys(history, one, known)
        rows.extend([one.version, *change] for change in changes)
    if rows:
        ctx.print_table(rows, ("macOS", "Key", "Change"))
    echo(f"{len(rows)} changes.", err=True)
    if update:
        try:
            written = write_texts(path.parent, {path.name: dump_key_history(history)})
        except OSError as ex:
            echo(str(ex), err=True)
            ctx.exit(1)
        echo(f"{len(written)} files written.", err=True)


catalog_option = option(
    "--catalog",
    "folder",
    type=Path,
    default=None,
    help="The folder of the catalog of services. Default: the catalog of the"
    " package, which --update writes in a checkout of inframac.",
)


@subcommand(short_help="List the services that run on a machine, by family.")
@argument("host")
@option(
    "--update",
    is_flag=True,
    help="Add to the catalog the services that it lacks, and the version of"
    " macOS that each service runs on first.",
)
@catalog_option
@timeout_option
@pass_context
def services(
    ctx: Context, host: str, update: bool, folder: Path | None, timeout: float
) -> None:
    """List each service that runs on HOST, with its family and its memory.

    The families come from the catalog of the services of macOS. An app counts
    as one service, whatever its instances.
    """
    (machine,) = machines_for(ctx, [host])
    target = make_target(machine, timeout)
    try:
        with target:
            found = launchd.survey(target)
        catalog = load_catalog(folder)
    except (TransportError, ValueError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    rows = running(catalog, found)
    ctx.print_table(
        [
            [
                item.family,
                item.label,
                item.kind,
                ", ".join(sorted(item.runs_for)),
                f"{item.rss_kb / 1024:.0f} MB",
            ]
            for item in rows
        ],
        ("Family", "Service", "Kind", "Runs for", "Memory"),
    )
    total = sum(process.rss_kb for process in found.processes)
    echo(
        f"{len(rows)} services run on macOS {found.version} ({found.build}),"
        f" in {len(found.processes)} processes and {total / 1024 / 1024:.2f} GB.",
        err=True,
    )
    if update:
        merged, changes = merge(catalog, found)
        written = write_catalog(merged, folder or default_folder())
        echo(f"{len(changes)} changes, {len(written)} files written.", err=True)


@subcommand(
    name="lint-services",
    short_help="Compare the services of this Mac with the catalog.",
)
@option(
    "--update",
    is_flag=True,
    help="Write what the scans found into the catalog.",
)
@option(
    "--save",
    type=Path,
    default=None,
    help="Write the scan of this Mac to this JSON file, to merge it elsewhere with"
    " --load.",
)
@option(
    "--load",
    "loads",
    type=Path,
    multiple=True,
    help="Merge a scan that --save wrote, instead of scanning this Mac. Repeat to"
    " add one.",
)
@catalog_option
@pass_context
def lint_services(
    ctx: Context,
    update: bool,
    save: Path | None,
    loads: tuple[Path, ...],
    folder: Path | None,
) -> None:
    """List the services of macOS that the catalog lacks, or holds wrong.

    The services that the catalog lacks, those that this version of macOS no
    longer ships, and those whose program or start changed. Exit with 0: the
    catalog follows each version of macOS.
    """
    try:
        if loads:
            scans = [
                launchd.load_scan(path.read_text(encoding="UTF-8")) for path in loads
            ]
        else:
            scans = [launchd.survey(LocalTarget("localhost"), running=False)]
        catalog = load_catalog(folder)
    except (OSError, ValueError, CatalogError, TransportError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    if save:
        save.write_text(launchd.dump_scan(scans[0]), encoding="UTF-8")
    rows: list[list[str]] = []
    for scan in sorted(
        scans, key=lambda scan: [int(part) for part in scan.version.split(".")]
    ):
        catalog, changes = merge(catalog, scan)
        rows.extend([scan.version, *change] for change in changes)
    if rows:
        ctx.print_table(rows, ("macOS", "Change", "Kind", "Service", "Detail"))
    echo(f"{len(rows)} changes.", err=True)
    if update:
        written = write_catalog(catalog, folder or default_folder())
        echo(f"{len(written)} files written.", err=True)


@subcommand(
    name="pack-extension",
    short_help="Sign the zip of an extension release for a chromium-extension record.",
)
@argument("archive", type=file_path(exists=True, resolve_path=True))
@option(
    "--key",
    "reference",
    required=True,
    metavar="REFERENCE",
    help="The key of the extension in the login keychain of this Mac, like"
    " keychain:inframac-chromium-extensions/NAME: an RSA private key in PEM,"
    " encoded in base64.",
)
@pass_context
def pack_extension(ctx: Context, archive: Path, reference: str) -> None:
    """Sign ARCHIVE, the zip of an extension release, with the signing key.

    Print the extension, sha256 and header keys of its chromium-extension record.
    The key gives the extension ID: each extension takes a key of its own, and
    keeps it from one release to the next. Create the key of a new extension once,
    from a terminal of this Mac, with its name in place of weather:

    \b
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 | /usr/bin/base64 |
      sed "s/^/add-generic-password -a weather -s inframac-chromium-extensions -w /" |
      security -i
    """
    try:
        private_key = base64.b64decode(
            SecretReference.parse(reference).reveal(), validate=True
        )
        packed = pack(archive.read_bytes(), private_key)
    except (LookupError, OSError, ValueError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    echo(f'extension = "{packed.extension}"')
    echo(f'sha256 = "{packed.sha256}"')
    echo(f'header = "{packed.header}"')
