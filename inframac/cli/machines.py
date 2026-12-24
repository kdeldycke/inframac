"""Commands that act on machines: bootstrap, apply, check, facts and updates."""

from __future__ import annotations

import getpass
import logging
import re
import shlex
import shutil
import socket
from contextlib import contextmanager
from typing import Final

from click_extra import (
    UsageError,
    VersionOption,
    argument,
    echo,
    option,
    pass_context,
    prompt,
)
from click_extra.context import TABLE_FORMAT
from click_extra.table import CSV_FORMATS, SERIALIZATION_FORMATS, TableFormat

from ..engine.facts import Facts
from ..engine.plan import (
    DRIFT,
    FAILURES,
    conflicts,
    machine_of_records,
    named_roles,
    select,
)
from ..engine.report import HEADERS, open_log, summary, table_rows
from ..engine.run import (
    RunOptions,
    bundled_records,
    bundled_roles,
    make_target,
    run_machines,
)
from ..inventory import Account, Machine
from ..ops import updates
from ..ops import versions as tool_versions
from ..ops.files import FileRecord
from ..ops.filevault import (
    FileVaultError,
    come_back,
    require_unlock_path,
    restart,
)
from ..ops.filevault import (
    unlock as unlock_machine,
)
from ..ops.remote_access import SUDO_RULE_PATH, BootstrapError, prepare
from ..secrets import TypedSecret
from ..transport.base import TransportError
from ..transport.local import LocalTarget
from .main import (
    INVENTORY,
    account_option,
    hosts_argument,
    machine_role_option,
    machines_for,
    only_option,
    page_option,
    role_option,
    skip_option,
    subcommand,
    timeout_option,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from click_extra import Context

    from ..engine.plan import Outcome
    from ..transport.base import Target


BOOTSTRAP_RECORDS: Final = (
    f"file:{SUDO_RULE_PATH}",
    "file:/etc/ssh/sshd_config.d/010-key-only.conf",
    "machine-name:*",
)
"""The records that `bootstrap` applies once the machine knows the controller."""

ACCOUNT_NAME_RE: Final = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
"""The short name of an account of `--account`."""

SCRIPT_FORMATS: Final = CSV_FORMATS | SERIALIZATION_FORMATS | {TableFormat.TSV}
"""The table formats that scripts read: their rows keep every column and the
plain status, so each run gives the same fields and values."""

THIS_MAC_SKIP: Final = ("machine-name:*",)
"""The records that a run on this Mac without the inventory leaves out. No
inventory names the Mac, so it keeps the names it has."""


def _sudo_rule() -> tuple[str, str, str, str]:
    """The `sudo` rule as its `file` record holds it, for `bootstrap`."""
    for record in bundled_records():
        if isinstance(record, FileRecord) and record.path == SUDO_RULE_PATH:
            assert record.content and record.mode
            return (
                record.content,
                record.path,
                record.mode,
                f"{record.owner or 'root'}:{record.group or 'wheel'}",
            )
    msg = f"No file record holds {SUDO_RULE_PATH}."
    raise LookupError(msg)


@contextmanager
def _terminal_width(ctx: Context) -> Generator[None, None, None]:
    """Give the table the width of the terminal, then put back the width of help.

    click-extra sizes an `AUTO_WIDTH` column from the help formatter, which Click
    caps at 80 columns: the other columns then leave a few characters to the
    values and the notes, whatever the width of the terminal. The wider budget
    holds for the render only, so help screens keep their width.
    """
    previous = ctx.max_content_width
    ctx.max_content_width = shutil.get_terminal_size().columns
    try:
        yield
    finally:
        ctx.max_content_width = previous


def _exists(account: str) -> bool:
    """Whether this Mac has `account`."""
    # Windows lacks `pwd`, and the `--help` of its binary loads every command
    # module: imported at the top, it stops that binary before any command runs.
    import pwd

    try:
        pwd.getpwnam(account)
    except KeyError:
        return False
    return True


def _this_mac_name() -> str:
    """The name of this Mac, from its host name: no inventory names it."""
    return socket.gethostname().split(".")[0]


def _this_mac(
    ctx: Context,
    machine_roles: tuple[str, ...],
    accounts: tuple[str, ...],
    *,
    ask: bool,
) -> Machine:
    """This Mac, with the roles and the accounts of the command line.

    :param ask: ask for the password of each account that the Mac lacks, at a
        hidden prompt, for the `account` record that creates it.
    :raises UsageError: on a role of the other axis, or a malformed account.
    """
    roles = bundled_roles()

    def known(axis: str) -> str:
        return ", ".join(role for role, of in roles.axes.items() if of == axis)

    for role in machine_roles:
        if roles.axes.get(role) != "machine":
            msg = f"--machine-role {role}: not one of {known('machine')}."
            raise UsageError(msg, ctx=ctx)
    parsed: dict[str, str] = {}
    for value in accounts:
        name, _, role = value.partition("=")
        if not ACCOUNT_NAME_RE.match(name) or not role:
            msg = f"--account {value}: write NAME=ROLE, like alice=admin."
            raise UsageError(msg, ctx=ctx)
        if roles.axes.get(role) != "account":
            msg = f"--account {value}: {role} is not one of {known('account')}."
            raise UsageError(msg, ctx=ctx)
        if name in parsed:
            msg = f"--account {name} appears twice."
            raise UsageError(msg, ctx=ctx)
        parsed[name] = role
    members = []
    for name, role in parsed.items():
        typed = None
        if ask and not _exists(name):
            typed = prompt(
                f"Password of the new account {name}",
                hide_input=True,
                confirmation_prompt=True,
                err=True,
            )
        members.append(Account(name, (role,), TypedSecret(name, typed)))
    return Machine(
        name=_this_mac_name(),
        roles=machine_roles,
        transport="local",
        accounts=tuple(members),
        skip=THIS_MAC_SKIP,
    )


def _records_mac(
    ctx: Context, only: tuple[str, ...], skip: tuple[str, ...], roles: tuple[str, ...]
) -> Machine:
    """This Mac, with the roles that the records of `--only` name.

    The Mac takes their machine roles, and the account that runs inframac takes
    their account roles. So a one-line `inframac apply --only ID` sets the records
    of `ID` on this Mac, with no inventory. The run asks for no confirmation: the
    person who types the line owns what it changes, like a line of a dotfile, a
    setup script or a CI step.

    :param skip: the patterns of `--skip`. `roles` holds those of `--role`.
    :raises UsageError: when two of these records set the same thing for different
        roles: `--role` keeps the records of one role, or `--machine-role` and
        `--account` choose the roles of this Mac.
    """
    known = bundled_roles()
    kept = select(
        bundled_records(), only=only, skip=(*skip, *THIS_MAC_SKIP), roles=roles
    )
    machine = machine_of_records(
        kept,
        known,
        name=_this_mac_name(),
        account=getpass.getuser(),
        skip=THIS_MAC_SKIP,
    )
    clashes = conflicts(kept, known, machine)
    if clashes:
        ids = sorted({record.id for group in clashes for record in group})
        between = named_roles((record for group in clashes for record in group), known)
        msg = (
            f"The records of {', '.join(ids)} set the same thing for the roles"
            f" {', '.join((*between[0], *between[1]))}: keep the records of one role"
            " with --role, or choose the roles of this Mac with --machine-role and"
            " --account."
        )
        raise UsageError(msg, ctx=ctx)
    return machine


def _machines(
    ctx: Context,
    hosts: tuple[str, ...],
    machine_roles: tuple[str, ...],
    accounts: tuple[str, ...],
    *,
    ask: bool,
    only: tuple[str, ...] = (),
    skip: tuple[str, ...] = (),
    roles: tuple[str, ...] = (),
) -> Sequence[Machine]:
    """The machines of the inventory that `hosts` select, or this Mac alone.

    Without an inventory, the records of `--only` run on this Mac: see
    {func}`_records_mac`.

    :param ask: ask for the password of each account that this Mac lacks.
    :param only: the patterns of `--only`. `skip` and `roles` hold those of
        `--skip` and `--role`.
    :raises UsageError: on `--account` without `--machine-role`, or on a HOST
        with it.
    """
    if not machine_roles:
        if accounts:
            msg = "--account needs --machine-role."
            raise UsageError(msg, ctx=ctx)
        if only and not hosts and ctx.meta.get(INVENTORY) is None:
            return [_records_mac(ctx, only, skip, roles)]
        return machines_for(ctx, hosts)
    if hosts:
        msg = "--machine-role runs on this Mac: give no HOST."
        raise UsageError(msg, ctx=ctx)
    return [_this_mac(ctx, machine_roles, accounts, ask=ask)]


def _report(ctx: Context, outcomes: list[Outcome], account: str | None = None) -> None:
    """Print the table of outcomes and their summary.

    A column with one value on each row tells nothing row by row. So the table
    leaves out the machine of a run on one machine, and the account of a run
    narrowed to `account`, and the summary names each of them once. Each status
    comes after its emoji, and a record of the whole machine shows
    {data}`~inframac.engine.report.SYSTEM_MARK` as its account. The formats of
    {data}`SCRIPT_FORMATS` keep every column and the plain values.
    """
    script = ctx.meta.get(TABLE_FORMAT) in SCRIPT_FORMATS
    rows = table_rows(outcomes, plain=script)
    left_out: dict[str, str] = {}
    if rows and not script:
        machines = {row[0] for row in rows}
        if len(machines) == 1:
            left_out["machine"] = machines.pop()
        if account is not None:
            left_out["account"] = account
    kept = [index for index, spec in enumerate(HEADERS) if spec.id not in left_out]
    if rows:
        with _terminal_width(ctx):
            ctx.print_table(
                [[row[index] for index in kept] for row in rows],
                [HEADERS[index] for index in kept],
            )
    line = summary(outcomes)
    echo(f"{', '.join(left_out.values())}: {line}" if left_out else line, err=True)


@subcommand(short_help="Prepare a machine whose Remote Login is on.")
@argument("host")
@timeout_option
@pass_context
def bootstrap(ctx: Context, host: str, timeout: float) -> None:
    """Prepare HOST for the other commands, then apply its first records.

    Remote Login must be on. The first connection pins the host key of the
    machine, and the command prints its fingerprint. The key of the controller
    goes in with the password of the account, which the inventory names, and
    so does the sudo rule. The command also tells whether its SSH session has
    full disk access. Then the key-only sshd file and the machine names go in.
    A step that the machine already holds is skipped. Exit with 1 when a step
    fails.
    """
    (machine,) = machines_for(ctx, [host])
    if machine.transport != "ssh":
        echo(f"{machine.name}: bootstrap reaches a machine over SSH.", err=True)
        ctx.exit(1)
    try:
        for line in prepare(machine, _sudo_rule()):
            echo(f"{machine.name}: {line}", err=True)
    except (BootstrapError, LookupError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    log_path, close_log = open_log("bootstrap")
    ctx.call_on_close(close_log)
    logging.info(f"Log of this run: {log_path}")
    outcomes = run_machines(
        [machine], RunOptions(apply=True, only=BOOTSTRAP_RECORDS, timeout=timeout)
    )
    _report(ctx, outcomes)
    if any(outcome.status in FAILURES for outcome in outcomes):
        ctx.exit(1)


@subcommand(short_help="Apply the roles of each machine and its accounts.")
@hosts_argument
@option(
    "--dry-run",
    is_flag=True,
    help=(
        "Print the plan and change nothing. The plan chains: each record sees the"
        " changes that the records before it plan."
    ),
)
@machine_role_option
@account_option
@only_option
@skip_option
@role_option
@timeout_option
@option(
    "--stop-on-error/--continue-on-error",
    default=False,
    show_default=True,
    help="Stop the changes of a machine at its first failure, or run them all.",
)
@option(
    "--sudo/--no-sudo",
    default=True,
    show_default=True,
    help="Run the records that need root, or skip them and list them, without"
    " reading them as root.",
)
@page_option(default=True)
@pass_context
def apply(
    ctx: Context,
    hosts: tuple[str, ...],
    dry_run: bool,
    machine_roles: tuple[str, ...],
    accounts: tuple[str, ...],
    only: tuple[str, ...],
    skip: tuple[str, ...],
    roles: tuple[str, ...],
    timeout: float,
    stop_on_error: bool,
    sudo: bool,
    page: bool,
) -> None:
    """Apply the roles of each machine, then read each change back.

    Without HOST, apply every machine of the inventory. With --machine-role,
    apply the roles to this Mac instead, and to the accounts of --account: a
    missing account is created with the password typed at the prompt. Without
    an inventory, --only applies its records to this Mac, with the roles that
    they name: the account that runs inframac takes their account roles. Exit
    with 1 when a change fails or a record cannot be planned.
    """
    machines = _machines(
        ctx,
        hosts,
        machine_roles,
        accounts,
        ask=not dry_run,
        only=only,
        skip=skip,
        roles=roles,
    )
    log_path, close_log = open_log("apply")
    ctx.call_on_close(close_log)
    logging.info(f"Log of this run: {log_path}")
    outcomes = run_machines(
        machines,
        RunOptions(
            apply=not dry_run,
            only=only,
            skip=skip,
            roles=roles,
            timeout=timeout,
            stop_on_error=stop_on_error,
            sudo=sudo,
            page=page and not dry_run,
        ),
    )
    _report(ctx, outcomes)
    if any(outcome.status in FAILURES for outcome in outcomes):
        ctx.exit(1)


@subcommand(short_help="Report the drift of each machine, and change no setting.")
@hosts_argument
@machine_role_option
@account_option
@only_option
@skip_option
@role_option
@timeout_option
@page_option(default=False)
@pass_context
def check(
    ctx: Context,
    hosts: tuple[str, ...],
    machine_roles: tuple[str, ...],
    accounts: tuple[str, ...],
    only: tuple[str, ...],
    skip: tuple[str, ...],
    roles: tuple[str, ...],
    timeout: float,
    page: bool,
) -> None:
    """Compare each machine with its records, and change no setting.

    Without HOST, check every machine of the inventory, or this Mac with
    --machine-role. Without an inventory, --only checks its records on this
    Mac, with the roles that they name. Exit with 1 when a record drifts or
    cannot be planned. A ✋ blocked record does not count as drift: it waits on
    a step done by hand. With --page, write the report to the status page of
    each machine.
    """
    machines = _machines(
        ctx,
        hosts,
        machine_roles,
        accounts,
        ask=False,
        only=only,
        skip=skip,
        roles=roles,
    )
    log_path, close_log = open_log("check")
    ctx.call_on_close(close_log)
    logging.info(f"Log of this run: {log_path}")
    outcomes = run_machines(
        machines,
        RunOptions(
            apply=False,
            only=only,
            skip=skip,
            roles=roles,
            timeout=timeout,
            page=page,
        ),
    )
    _report(ctx, outcomes)
    if any(outcome.status in DRIFT for outcome in outcomes):
        ctx.exit(1)


@subcommand(short_help="Print the facts of a machine.")
@argument("host")
@timeout_option
@pass_context
def facts(ctx: Context, host: str, timeout: float) -> None:
    """Print the facts that gates and conditions of records test."""
    (machine,) = machines_for(ctx, [host])
    target = make_target(machine, timeout)
    try:
        with target:
            basics = Facts(target).basics()
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    rows = [
        [name, "unknown" if value is None else str(value)]
        for name, value in sorted(basics.items())
    ]
    ctx.print_table(rows, ("Fact", "Value"))


@subcommand(short_help="Restart a machine, then unlock FileVault over SSH.")
@argument("host")
@timeout_option
@pass_context
def reboot(ctx: Context, host: str, timeout: float) -> None:
    """Restart HOST, unlock FileVault over SSH, then wait for macOS to run.

    The password comes from the keychain of the controller, through the unlock
    table of the inventory. Refuse the restart when the controller does not
    reach the address of the unlock alias, as FileVault would then keep HOST
    locked. Exit with 1 when the machine does not run again.
    """
    (machine,) = machines_for(ctx, [host])
    try:
        restart(machine, make_target(machine, timeout))
    except (FileVaultError, TransportError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    echo(f"{machine.name}: running.", err=True)


@subcommand(short_help="Unlock FileVault over SSH, after a power cut.")
@argument("host")
@pass_context
def unlock(ctx: Context, host: str) -> None:
    """Unlock FileVault on HOST over SSH, then wait for macOS to run.

    For a machine that started by itself, like after a power cut. Exit with 1
    when the machine does not run.
    """
    (machine,) = machines_for(ctx, [host])
    try:
        unlock_machine(machine)
    except FileVaultError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    echo(f"{machine.name}: running.", err=True)


@subcommand(short_help="List the pending updates of a machine, or install them.")
@argument("host")
@option(
    "--install",
    is_flag=True,
    help="Install the pending updates. As with reboot, an update that restarts the"
    " machine first needs a connection to the address of the unlock, and ends with"
    " the unlock of FileVault over SSH.",
)
@timeout_option
@pass_context
def update(ctx: Context, host: str, install: bool, timeout: float) -> None:
    """List the updates that HOST can install, and install them with --install.

    A server installs no update by itself: review what is pending, then install
    it when the downtime suits. The run starts the daemons that the updates need
    and the records of the machine stop, then turns them off again. Exit with 1
    when an update fails.
    """
    (machine,) = machines_for(ctx, [host])
    target = make_target(machine, timeout)
    restarts = False
    try:
        with target:
            asleep = updates.asleep(target)
            updates.wake(target, asleep)
            try:
                found = updates.pending(target)
                rows = [
                    [
                        item.kind,
                        item.name,
                        item.version,
                        "yes" if item.restart else "no",
                    ]
                    for item in found
                ]
                if found:
                    ctx.print_table(rows, ("Kind", "Update", "Version", "Restart"))
                else:
                    echo(f"{machine.name}: no update pending.", err=True)
                if found and install:
                    needs_restart = any(item.restart for item in found)
                    if needs_restart:
                        # Before `restarts` turns true, so that the daemons that
                        # the run woke go off again.
                        require_unlock_path(machine)
                    restarts = needs_restart
                    account = Facts(target).basics().get("whoami") or ""
                    password = (
                        updates.owner_password(machine, account) if restarts else None
                    )
                    try:
                        results = updates.install(target, found, account, password)
                    except TransportError:
                        if not restarts:
                            raise
                        # The connection drops when the machine restarts.
                        results = []
                    failed = [result for result in results if not result.ok]
                    if results and not results[-1].ok:
                        # `softwareupdate` failed, so no restart follows.
                        restarts = False
                    if failed and not restarts:
                        for result in failed:
                            echo(
                                f"{shlex.join(result.argv)}: {result.stdout}", err=True
                            )
                        ctx.exit(1)
            finally:
                if not restarts:
                    updates.rest(target, asleep)
        if restarts:
            echo(f"{machine.name}: restarts to install the update.", err=True)
            come_back(machine, updates.RESTART_TIMEOUTS)
            with make_target(machine, timeout) as again:
                updates.rest(again, asleep)
    except (LookupError, ValueError, FileVaultError, TransportError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    if install and found:
        echo(f"{machine.name}: updated.", err=True)


@subcommand(short_help="Print the versions of the tools that inframac calls.")
@argument("host", required=False)
@timeout_option
@pass_context
def versions(ctx: Context, host: str | None, timeout: float) -> None:
    """Print the versions of inframac and of the tools that it calls.

    The Controller column holds inframac, Python, the dependencies of
    inframac and the tools of the controller. With HOST, the Machine column
    holds the tools of that machine. The table holds no name, account or
    address: paste it in a bug report, with --table-format github.
    """
    targets: list[tuple[str, Target]] = [
        ("Controller", LocalTarget("controller", timeout=timeout))
    ]
    if host is not None:
        (machine,) = machines_for(ctx, [host])
        targets.append(("Machine", make_target(machine, timeout)))
    readings = []
    try:
        for _, target in targets:
            with target:
                readings.append(tool_versions.read(target))
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    own = next(
        (
            param.version
            for param in ctx.find_root().command.params
            if isinstance(param, VersionOption) and param.version
        ),
        "?",
    )
    blank = [""] * (len(targets) - 1)
    rows = [[name, value, *blank] for name, value in tool_versions.runtime(own)]
    rows.extend(
        [label, *(reading[label] for reading in readings)]
        for label, _, _ in tool_versions.TOOLS
    )
    ctx.print_table(rows, ("Tool", *(title for title, _ in targets)))
