"""Runs: plan each machine, apply its plan, then read each change back.

{func}`run_machines` opens the connections one machine at a time, since each new
connection to a Secretive key is a signing request, and Secretive queues a
second request behind the prompt of the first. Then it plans, and applies, the
machines in parallel.

An apply runs the changes that create an account first, then plans again, so
the records of a new account apply in the same run. Then it runs the steps of
each change in plan order. Neighbor steps that share
their account and need no stdin run as one script, in one round trip. After the
steps, the processes that the records name restart, and the drivers take the
changed input settings of the account at the screen: see
{func}`activate_settings`. Then the engine forgets every fact, reads the state
again and resolves each applied record: a change whose state differs from its
record fails, whatever the exit code of its commands said. A change that leaves
its record blocked on a step done by hand, like a node that waits for its login,
reports blocked, with that step.

After a change as root, like a hardening rule, the engine opens a new connection
to the machine: a change that refuses new connections fails the run while the
open one can still undo it.

Last, a run with {attr}`RunOptions.page` writes the report of the machine to
its status page, as the account that runs: see
{data}`inframac.engine.report.PAGE_PATH`. A run with `--only` or `--role`
covers part of the records, so it leaves the page of a full run in place. A
failed write adds an error to the report.
"""

from __future__ import annotations

import logging
import posixpath
import subprocess
from dataclasses import dataclass, replace
from datetime import datetime
from importlib.resources import files
from secrets import token_hex
from typing import Final

from click_extra import run_jobs

from ..ops.accounts import AccountRecord
from ..ops.app_extensions import AppExtensionRecord
from ..ops.chromium import ChromiumExtensionRecord
from ..ops.containers import ContainerRecord
from ..ops.defaults import DefaultsRecord
from ..ops.display import DisplayRecord
from ..ops.favorite_servers import FavoriteServerRecord
from ..ops.files import WRITE_SCRIPT, FileRecord, JsonRecord
from ..ops.filevault import FileVaultUserRecord
from ..ops.keychain import KeychainRecord
from ..ops.location_services import LocationServiceRecord
from ..ops.login_items import LoginItemRecord
from ..ops.lulu import LuluRuleRecord
from ..ops.network import (
    NetworkOrderRecord,
    NetworkServiceRecord,
    TailscaleRecord,
    TailscaleServeRecord,
)
from ..ops.nvram import NvramRecord
from ..ops.packages import (
    CommandLineToolsRecord,
    FormulaRecord,
    HomebrewRecord,
    HomebrewTapRecord,
    PackagesRecord,
)
from ..ops.paths import (
    CheckoutRecord,
    LineRecord,
    LinkRecord,
    NoAclRecord,
    SweepRecord,
)
from ..ops.privacy import PrivacyRecord
from ..ops.profiles import ProfileRecord
from ..ops.remote_access import (
    AuthorizedKeysRecord,
    RemoteAccessAccountRecord,
    RemoteAccessRecord,
)
from ..ops.safari_bookmarks import SafariBookmarkRecord
from ..ops.screen_sharing import ScreenSharingConnectionRecord
from ..ops.services import ServiceRecord
from ..ops.spotlight import SpotlightRecord
from ..ops.sysctl import SysctlRecord
from ..ops.system import (
    AuthorizationRecord,
    ChargingRecord,
    MachineNameRecord,
    PowerRecord,
)
from ..ops.tailnet import TailnetLockNodeRecord, TailscaleShareRecord
from ..ops.time_machine import (
    TimeMachineDestinationRecord,
    TimeMachineExclusionRecord,
    TimeMachineRecord,
)
from ..ops.time_zone import TimeZoneRecord
from ..transport.base import (
    ACTIVATE_SETTINGS,
    SUDO,
    CommandResult,
    TransportError,
)
from ..transport.local import LocalTarget
from ..transport.ssh import SSHTarget, agent_refusal
from .facts import Facts, screen_account
from .plan import (
    NEEDS_ROOT,
    Outcome,
    Roles,
    Scope,
    Status,
    Step,
    plan_machine,
    select,
)
from .records import Record, RecordError, load_records
from .report import PAGE_PATH, render_page, summary

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..inventory import Machine
    from ..transport.base import Target


RECORD_KINDS: Final[dict[str, type[Record]]] = {
    record_type.kind: record_type
    for record_type in (
        AccountRecord,
        FileVaultUserRecord,
        CommandLineToolsRecord,
        HomebrewRecord,
        HomebrewTapRecord,
        FormulaRecord,
        PackagesRecord,
        FileRecord,
        LineRecord,
        LinkRecord,
        SweepRecord,
        NoAclRecord,
        RemoteAccessRecord,
        RemoteAccessAccountRecord,
        AuthorizedKeysRecord,
        SpotlightRecord,
        ServiceRecord,
        MachineNameRecord,
        AuthorizationRecord,
        ProfileRecord,
        PrivacyRecord,
        PowerRecord,
        ChargingRecord,
        DisplayRecord,
        LocationServiceRecord,
        TimeZoneRecord,
        SysctlRecord,
        NvramRecord,
        TimeMachineRecord,
        TimeMachineDestinationRecord,
        TimeMachineExclusionRecord,
        NetworkServiceRecord,
        NetworkOrderRecord,
        TailscaleRecord,
        TailscaleServeRecord,
        TailscaleShareRecord,
        TailnetLockNodeRecord,
        KeychainRecord,
        ContainerRecord,
        DefaultsRecord,
        JsonRecord,
        ChromiumExtensionRecord,
        AppExtensionRecord,
        LoginItemRecord,
        FavoriteServerRecord,
        SafariBookmarkRecord,
        ScreenSharingConnectionRecord,
        LuluRuleRecord,
        CheckoutRecord,
    )
}
"""The record class of each kind, by the top-level key of the record files.

The order is the order the kinds run in: the accounts come first, then the
Command Line Tools, Homebrew, its taps and mpm before the packages they
install, the files of the system go in before the services that read them,
Spotlight stops indexing before a `service` record turns `mds` off, a first
launch creates the containers of the apps, then the settings go in. The System
Services of Location Services go in before the automatic time zone, which needs
one of them. The login items come once their apps hold their settings. The rules
of LuLu come after the apps that they name, and the checks of the checkouts come
last.
"""


def bundled_files() -> list[tuple[str, str]]:
    """The name and text of each file of `inframac/data/records/`, in name order."""
    folder = files("inframac") / "data" / "records"
    return sorted(
        (entry.name, entry.read_text(encoding="UTF-8"))
        for entry in folder.iterdir()
        if entry.name.endswith(".toml")
    )


def bundled_records(*, retired: bool = False) -> list[Record]:
    """The records of `inframac/data/records/`, file by file in name order.

    :param retired: keep the retired records too, which no run applies.
    """
    return load_records(bundled_files(), RECORD_KINDS, retired=retired)


def machine_records(machine: Machine) -> list[Record]:
    """The records of the package that the machine keeps, and of its machine file.

    :raises RecordError: when a table of the machine file does not load, a
        pattern of its `skip` names no record of the package, or a pattern of its
        `revive` names no retired record.
    """
    return load_records(
        bundled_files(),
        RECORD_KINDS,
        [(f"{machine.name}.toml", machine.records)],
        skip=machine.skip,
        revive=machine.revive,
    )


def bundled_roles() -> Roles:
    """The roles of `inframac/data/roles.toml`."""
    roles_file = files("inframac") / "data" / "roles.toml"
    return Roles.load(roles_file.read_text(encoding="UTF-8"))


@dataclass(frozen=True)
class RunOptions:
    """What a run does, from the options of the command."""

    apply: bool = False
    """Run the changes. `False` stops after the plan."""

    only: tuple[str, ...] = ()
    """Glob patterns of the record IDs to keep."""

    skip: tuple[str, ...] = ()
    """Glob patterns of the record IDs to leave out."""

    roles: tuple[str, ...] = ()
    """Keep only the records that name one of these roles."""

    timeout: float | None = 300.0
    """Seconds before a command is stopped."""

    stop_on_error: bool = False
    """Stop the changes of a machine at its first failure."""

    sudo: bool = True
    """Run the records that need root. `False` skips them, and reads none of the
    records that write as root."""

    page: bool = False
    """Write the report of each machine to its status page."""

    account: str | None = None
    """Run the records of this account alone: the records of its account roles,
    and the records of the machine that name it, like its access lists. Such a
    run writes no status page."""


def make_target(machine: Machine, timeout: float | None) -> Target:
    """The transport that reaches `machine`."""
    if machine.transport == "local":
        return LocalTarget(machine.name, timeout=timeout)
    assert machine.host is not None
    return SSHTarget(machine.name, machine.host, timeout=timeout)


def describe(result: CommandResult) -> str:
    """Why a step failed, in one line for the report."""
    if result.timed_out:
        return "Timed out."
    output = " ".join((result.stdout + " " + result.stderr).split())
    if result.returncode is None:
        return "Not run: the script stopped before it."
    return (
        f"Exit {result.returncode}: {output[-300:]}"
        if output
        else f"Exit {result.returncode}."
    )


def _groups(changes: Sequence[Outcome]) -> list[list[tuple[Outcome, Step]]]:
    """The steps of `changes` in order, neighbors that can share a script grouped."""
    groups: list[list[tuple[Outcome, Step]]] = []
    for outcome in changes:
        for step in outcome.steps:
            if groups:
                last = groups[-1][-1][1]
                if (
                    step.batchable
                    and last.batchable
                    and (last.root, last.account) == (step.root, step.account)
                ):
                    groups[-1].append((outcome, step))
                    continue
            groups.append([(outcome, step)])
    return groups


def execute(
    target: Target,
    changes: Sequence[Outcome],
    *,
    stop_on_error: bool,
    controller: Target | None = None,
) -> None:
    """Run the steps of `changes`, and mark each change whose step fails.

    A change whose step fails runs none of its later steps. With
    `stop_on_error`, no change runs after the first failure. A step of the
    controller runs on `controller`, alone.
    """
    failed: set[int] = set()
    stopped = False
    for group in _groups(changes):
        live = [(outcome, step) for outcome, step in group if id(outcome) not in failed]
        if not live:
            continue
        if stopped:
            for outcome, _ in live:
                failed.add(id(outcome))
                outcome.status = Status.FAILED
                outcome.note = "Not run: an earlier change failed."
            continue
        first = live[0][1]
        runner = target
        if first.controller:
            if controller is None:
                msg = "A step of the controller needs the controller."
                raise ValueError(msg)
            runner = controller
        try:
            if len(live) == 1 and not first.batchable:
                results = [
                    runner.run(
                        first.argv,
                        root=first.root,
                        account=first.account,
                        input=first.input,
                        timeout=first.timeout,
                        secrets=first.secrets,
                    )
                ]
            else:
                results = target.run_batch(
                    [step.argv for _, step in live],
                    root=first.root,
                    account=first.account,
                )
        except TransportError as ex:
            results = [CommandResult(step.argv, 1, "", str(ex)) for _, step in live]
        for (outcome, step), result in zip(live, results, strict=True):
            if result.returncode not in step.ok_codes:
                failed.add(id(outcome))
                outcome.status = Status.FAILED
                outcome.note = describe(result)
                stopped = stop_on_error


def restart(target: Target, applied: Sequence[Outcome], connection: str | None) -> None:
    """Restart once each process that the applied changes name, per account.

    A process that does not run is no failure: it reads the change when it
    starts.

    On macOS 27.3.1, `killall` matches the name with its case, and exits with 1
    when no process matches, as for a process that does not run. `killall -s dock`
    printed `No matching processes belonging to you were found`, and
    `killall -s Dock` named the process of the Dock. So a name with the wrong case
    restarts nothing, with no warning.
    """
    processes: dict[str | None, set[str]] = {}
    for outcome in applied:
        if outcome.restart:
            account = None if outcome.account == connection else outcome.account
            processes.setdefault(account, set()).update(outcome.restart)
    for account, names in processes.items():
        results = target.run_batch(
            [("/usr/bin/killall", name) for name in sorted(names)], account=account
        )
        for name, result in zip(sorted(names), results, strict=True):
            if result.returncode not in {0, 1}:
                logging.warning(
                    f"{target.name}: cannot restart {name}: {describe(result)}"
                )


def activate_settings(
    target: Target, applied: Sequence[Outcome], connection: str | None
) -> None:
    """Give the changed input settings of the account at the screen to the drivers.

    On macOS 27.3.1, `loginwindow` runs {data}`ACTIVATE_SETTINGS` at each login,
    and a write with `defaults` alone changed nothing in the drivers of the
    keyboard and the trackpad. With `-u`, the program gave them the changes at
    once. It ran over SSH, as the account. As root, it applies the preferences of
    root.

    ```{caution}
    The drivers belong to the Mac, not to a session. A run for the account of a
    virtual session of Screen Sharing changed the keyboard of the person at the
    screen. So the changes of every other account wait for its next login.
    ```
    """
    accounts = {
        outcome.account
        for outcome in applied
        if isinstance(outcome.record, DefaultsRecord) and outcome.record.is_input
    }
    if not accounts:
        return
    account = screen_account(target)
    if account not in accounts:
        return
    result = target.run(
        (ACTIVATE_SETTINGS, "-u"), account=None if account == connection else account
    )
    if not result.ok:
        logging.warning(
            f"{target.name}: the input settings of {account} apply at its next"
            f" login: {describe(result)}"
        )


def prime_sudo() -> bool:
    """Ask for the `sudo` password once, on the terminal, before a local run.

    :return: whether `sudo` now runs without a password.
    """
    return subprocess.run([SUDO, "-v"], check=False).returncode == 0


def read_back(
    machine: Machine,
    target: Target,
    facts: Facts,
    applied: Sequence[Outcome],
    roles: Roles,
) -> None:
    """Resolve the applied records again, against a fresh read of the machine."""
    facts.forget()
    fresh = plan_machine(
        machine,
        target,
        facts,
        list(
            {
                id(outcome.record): outcome.record
                for outcome in applied
                if outcome.record
            }.values()
        ),
        roles,
    )
    by_scope = {(id(outcome.record), outcome.account): outcome for outcome in fresh}
    for outcome in applied:
        again = by_scope.get((id(outcome.record), outcome.account))
        if again is not None and again.status is Status.OK:
            outcome.status = Status.APPLIED
            outcome.current = again.current
            continue
        if again is not None and again.status is Status.BLOCKED:
            outcome.status = Status.BLOCKED
            outcome.current = again.current
            outcome.note = f"The change ran. {again.note}"
            continue
        outcome.status = Status.FAILED
        current = again.current if again else "unknown"
        detail = f" {again.note}" if again and again.note else ""
        outcome.note = f"Read back {current}, not {outcome.desired}.{detail}"


def open_scopes(
    machine: Machine,
    target: Target,
    facts: Facts,
    records: Sequence[Record],
    roles: Roles,
    outcomes: list[Outcome],
    changes: list[Outcome],
    options: RunOptions,
) -> tuple[list[Outcome], list[Outcome]]:
    """Apply the changes that create a scope, like an account, then plan again.

    The records of a new account wait for it in the first plan. Once it exists,
    the second plan resolves them against it, so they apply in the same run.

    :return: the outcomes and the changes left to apply.
    """
    first = [
        outcome
        for outcome in changes
        if outcome.record is not None and outcome.record.opens_scope
    ]
    if not first:
        return outcomes, changes
    execute(
        target,
        first,
        stop_on_error=options.stop_on_error,
        controller=facts.controller,
    )
    created = [outcome for outcome in first if outcome.status is Status.CHANGE]
    if created:
        read_back(machine, target, facts, created, roles)
    facts.forget()
    done = {(id(outcome.record), outcome.account): outcome for outcome in first}
    outcomes = [
        done.get((id(outcome.record), outcome.account), outcome)
        for outcome in plan_machine(
            machine, target, facts, records, roles, sudo=options.sudo
        )
    ]
    changes = [outcome for outcome in outcomes if outcome.status is Status.CHANGE]
    return outcomes, changes


def for_account(
    machine: Machine, records: Sequence[Record], roles: Roles, account: str
) -> tuple[Machine, list[Record]]:
    """The machine with `account` alone, and the records of that account.

    They are the records of its account roles, and the records of the machine
    that name it, like the access lists that let it in.

    :raises RecordError: when the machine file holds no such account.
    """
    accounts = tuple(entry for entry in machine.accounts if entry.name == account)
    if not accounts:
        msg = f"{machine.name}: the machine file holds no account {account}."
        raise RecordError(msg)
    narrowed = replace(machine, accounts=accounts)
    kept = []
    for record in records:
        scopes = roles.scopes(record, narrowed)
        if scopes and (None not in scopes or record.names(account)):
            kept.append(record)
    return narrowed, kept


def run_machine(
    machine: Machine,
    target: Target,
    records: Sequence[Record],
    roles: Roles,
    options: RunOptions,
    controller: Target | None = None,
) -> list[Outcome]:
    """Plan `machine`, then apply its changes and write its page when asked to.

    :param controller: the machine that runs inframac, for the steps that run
        there. `None` runs them on this Mac.
    """
    facts = Facts(target, controller)
    try:
        outcomes = _run(machine, target, facts, records, roles, options)
        note_missing_keys(outcomes, facts)
        if (
            options.page
            and not options.only
            and not options.roles
            and options.account is None
        ):
            problem = write_page(machine, target, facts, outcomes, options)
            if problem is not None:
                outcomes.append(problem)
    except TransportError as ex:
        return [Outcome(None, machine.name, None, Status.ERROR, note=str(ex))]
    return outcomes


def note_missing_keys(outcomes: Sequence[Outcome], facts: Facts) -> None:
    """Add a note to each record whose key no scanned binary of its macOS carries.

    `inframac/data/keys.toml` lists the versions of macOS whose binaries carry each
    key: see {func}`inframac.engine.lint.key_note`. A skipped record gets no such
    note, nor any record of a machine that gives no version of macOS. The plan
    reads the version with the basic facts, so the note costs no round trip.
    """
    from .lint import bundled_key_history, key_note

    if all(
        outcome.record is None or outcome.status is Status.SKIPPED
        for outcome in outcomes
    ):
        return
    try:
        version = facts.basics().get("macos-version")
    except TransportError:
        return
    if not version:
        return
    history = bundled_key_history()
    for outcome in outcomes:
        if outcome.record is None or outcome.status is Status.SKIPPED:
            continue
        note = key_note(outcome.record, version, history)
        if note:
            outcome.note = " ".join(filter(None, (outcome.note, note)))


def _run(
    machine: Machine,
    target: Target,
    facts: Facts,
    records: Sequence[Record],
    roles: Roles,
    options: RunOptions,
) -> list[Outcome]:
    """Plan `machine`, then apply and read back its changes when asked to."""
    outcomes = plan_machine(machine, target, facts, records, roles, sudo=options.sudo)
    changes = [outcome for outcome in outcomes if outcome.status is Status.CHANGE]
    if not options.sudo:
        # Before the dry run returns, so that it lists what the run would skip.
        for outcome in changes:
            if any(step.root for step in outcome.steps):
                outcome.status = Status.SKIPPED
                outcome.note = NEEDS_ROOT
        changes = [outcome for outcome in changes if outcome.status is Status.CHANGE]
    logging.info(f"{machine.name}: {summary(outcomes)}")
    if not options.apply or not changes:
        return outcomes
    needs_root = [outcome for outcome in changes if any(s.root for s in outcome.steps)]
    if needs_root and isinstance(target, LocalTarget) and not prime_sudo():
        # The steps call `sudo -n`, which cannot prompt: without a password
        # cached now, each of them would fail on its own.
        for outcome in needs_root:
            outcome.status = Status.FAILED
            outcome.note = "sudo refused the password."
        changes = [outcome for outcome in changes if outcome.status is Status.CHANGE]
    outcomes, changes = open_scopes(
        machine, target, facts, records, roles, outcomes, changes, options
    )
    execute(
        target,
        changes,
        stop_on_error=options.stop_on_error,
        controller=facts.controller,
    )
    applied = [outcome for outcome in changes if outcome.status is Status.CHANGE]
    connection = facts.basics().get("whoami")
    restart(target, applied, connection)
    activate_settings(target, applied, connection)
    if applied:
        read_back(machine, target, facts, applied, roles)
    if any(step.root for outcome in applied for step in outcome.steps):
        problem = target.reconnect_problem()
        refusal = None if problem is None else agent_refusal(problem)
        if refusal is not None:
            outcomes.append(
                Outcome(
                    None,
                    machine.name,
                    None,
                    Status.BLOCKED,
                    note="After the changes, the key agent of the controller"
                    " signed no new connection, so the run did not test one:"
                    f" {refusal}. Check by hand that `ssh {machine.host} true`"
                    " connects.",
                )
            )
        elif problem is not None:
            outcomes.append(
                Outcome(
                    None,
                    machine.name,
                    None,
                    Status.ERROR,
                    note="After the changes, a new connection fails, while the"
                    f" open one still works: {problem}",
                )
            )
    for outcome in outcomes:
        if outcome.record is not None:
            scope = Scope(machine.name, target, facts, outcome.account, machine)
            outcome.record.after_run(scope, outcome)
    return outcomes


def write_page(
    machine: Machine,
    target: Target,
    facts: Facts,
    outcomes: Sequence[Outcome],
    options: RunOptions,
) -> Outcome | None:
    """Write the report of `machine` to its status page, as the account that runs.

    :return: an error outcome when the page cannot be written, else `None`.
    """
    home = facts.basics().get("home")
    if not home:
        return Outcome(
            None,
            machine.name,
            None,
            Status.ERROR,
            note="No home folder to write the status page in.",
        )
    path = f"{home}/{PAGE_PATH}"
    folder, name = posixpath.split(path)
    temporary = f"{folder}/.{name}.inframac-{token_hex(4)}"
    guide = machine.status_page
    page = render_page(
        machine.name,
        "apply" if options.apply else "check",
        outcomes,
        when=datetime.now().astimezone(),
        skip=options.skip,
        documented=bundled_records(retired=True),
        guide_title=guide.title if guide else "",
        guide_steps=guide.steps if guide else (),
    )
    result = target.run(
        ("/bin/sh", "-c", WRITE_SCRIPT, "inframac", temporary, path, "600", ""),
        input=page,
    )
    if result.ok:
        logging.info(f"{machine.name}: wrote the status page {path}.")
        return None
    return Outcome(
        None,
        machine.name,
        None,
        Status.ERROR,
        note=f"Cannot write the status page {path}: {describe(result)}",
    )


def run_machines(machines: Sequence[Machine], options: RunOptions) -> list[Outcome]:
    """Run each machine of `machines`, and return every outcome in machine order."""
    roles = bundled_roles()
    targets = {
        machine.name: make_target(machine, options.timeout) for machine in machines
    }
    results: dict[str, list[Outcome]] = {}
    records: dict[str, list[Record]] = {}
    prepared: list[Machine] = []
    for machine in machines:
        try:
            kept = select(
                machine_records(machine),
                only=options.only,
                skip=options.skip,
                roles=options.roles,
            )
            if options.account is not None:
                machine, kept = for_account(machine, kept, roles, options.account)
            records[machine.name] = kept
        except RecordError as ex:
            results[machine.name] = [
                Outcome(None, machine.name, None, Status.ERROR, note=str(ex))
            ]
        prepared.append(machine)
    machines = prepared
    opened: list[Target] = []
    try:
        for machine in machines:
            if machine.name in results:
                continue
            target = targets[machine.name]
            try:
                target.open()
            except TransportError as ex:
                results[machine.name] = [
                    Outcome(None, machine.name, None, Status.ERROR, note=str(ex))
                ]
                continue
            opened.append(target)
        ready = [machine for machine in machines if machine.name not in results]
        for machine, outcomes in zip(
            ready,
            run_jobs(
                lambda machine: run_machine(
                    machine,
                    targets[machine.name],
                    records[machine.name],
                    roles,
                    options,
                ),
                ready,
            ),
            strict=True,
        ):
            results[machine.name] = outcomes
    finally:
        for target in opened:
            target.close()
    return [outcome for machine in machines for outcome in results[machine.name]]
