"""Commands that work on the records: capture, learn and lint-records."""

from __future__ import annotations

import logging

from click_extra import argument, echo, option, pass_context, pause

from ..engine.lint import collect_binaries, lint, scan_keys
from ..engine.run import bundled_records, bundled_roles, make_target
from ..ops import survey
from ..transport.base import TransportError
from .main import machines_for, subcommand, timeout_option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from click_extra import Context


@subcommand(short_help="List the keys of a reference machine that the records lack.")
@argument("host")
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
def capture(ctx: Context, host: str, patterns: tuple[str, ...], timeout: float) -> None:
    """Compare the domains that the records name with those of HOST.

    List each key of these domains that no record names, and each value that
    differs from its record.
    """
    (machine,) = machines_for(ctx, [host])
    target = make_target(machine, timeout)
    try:
        with target:
            rows = survey.capture(
                machine, target, bundled_records(), bundled_roles(), patterns
            )
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    if rows:
        ctx.print_table(rows, ("Account", "Domain", "Key", "Machine", "Records"))
    echo(f"{len(rows)} keys.", err=True)


@subcommand(short_help="Print the keys that a change made by hand sets, as records.")
@argument("host")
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
    host: str,
    domains: tuple[str, ...],
    current_host: bool,
    timeout: float,
) -> None:
    """Export the domains of HOST, wait for a change made by hand, export again.

    Print each key that the change set, or deleted, as a defaults record.
    """
    (machine,) = machines_for(ctx, [host])
    target = make_target(machine, timeout)
    try:
        with target:
            names = list(domains) or survey.domain_names(target)
            before = survey.export(target, names, current_host=current_host)
            pause(f"Make the change on {machine.name}, then press a key.", err=True)
            after = survey.export(target, names, current_host=current_host)
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    found = survey.changes(before, after)
    echo(survey.as_records(found, current_host=current_host), nl=False)
    echo(f"{len(found)} keys changed.", err=True)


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
@pass_context
def lint_records(ctx: Context, scan: bool) -> None:
    """Report the records whose domain or key is wrong for this Mac.

    The errors are the domains that differ from the bundle ID of their app, the
    records of a sandboxed app without the full-disk-access gate, and the
    records that conflict. The warnings are the keys that no scanned binary
    carries. Exit with 1 on an error.
    """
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
