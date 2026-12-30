"""The `account` commands: add an account to a machine, lock it, unlock it, or
remove it, each in one run.

Each command writes the block of the account in the machine file, then applies
the records of that account alone: the records of its account roles, its access
lists, its share and the signatures of its devices. The machine file stays the
source of truth, so `check` reports the drift of the account like any other.
See {func}`inframac.inventory.write_block`.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Final

from click_extra import (
    Spinner,
    UsageError,
    argument,
    echo,
    group,
    option,
    pass_context,
    prompt,
)

from ..engine.plan import FAILURES, Status
from ..engine.report import open_log
from ..engine.run import RunOptions, bundled_roles, make_target, run_machines
from ..inventory import (
    SSH_KEY_RE,
    AccountBlock,
    InventoryError,
    hand_written,
    parse_machine,
    read_block,
    with_block,
    write_block,
)
from ..ops.accounts import (
    DSCL,
    LAUNCHCTL,
    NO_PROCESS,
    NO_RECORD,
    NO_SESSION,
    PKILL,
    PREFERENCES_DAEMON,
    SYSADMINCTL,
    AccountRecord,
    login_window_commands,
    share_group_commands,
)
from ..ops.defaults import DEFAULTS, parse_export
from ..ops.network import TAILSCALE
from ..ops.remote_access import ACCESS_LISTS, leave_commands
from ..ops.tailnet import (
    LOGIN_RE,
    NODE_KEY_RE,
    ROTATION_KEY_RE,
    TOKEN,
    TailnetError,
    fetch,
    invite_login,
    token_note,
)
from ..secrets import SecretReference, TypedSecret
from ..transport.base import TransportError
from .machines import ACCOUNT_NAME_RE, _report
from .main import INVENTORY, machines_for, subcommand, timeout_option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable

    from click_extra import Context

    from ..engine.plan import Outcome
    from ..inventory import Machine
    from ..transport.base import Target


SERVICES: Final = tuple(ACCESS_LISTS)
"""The services that an account can be let in through, in the order of the
block: `remote-login`, then `screen-sharing`."""

WAIT_RECORDS: Final = ("tailscale-share:*", "tailnet-lock-node:*")
"""The records that `add --wait` runs again, while the guest accepts the share."""

PASSWORD_MAX_BYTES: Final = 63
"""The longest password that Screen Sharing logs in with, in bytes of UTF-8.

Apple's Diffie-Hellman login, RFB security type 30, carries the password in a
field of 64 bytes that ends in a null byte. TigerVNC `1.16.2` refuses a longer
password with *Password is too long* before it sends anything
([`common/rfb/CSecurityDH.cxx`](https://github.com/TigerVNC/tigervnc/blob/v1.16.2/common/rfb/CSecurityDH.cxx#L139)):
the limit is in the protocol, not a bug of TigerVNC.
"""

POLL_SECONDS: Final = 30
"""How long `add --wait` waits between two reads of the machine."""


@group(params=[], short_help="Add, lock, unlock or remove an account of a machine.")
def account() -> None:
    """Manage an account of a machine in one run each.

    Each command writes the block of the account in the machine file, between
    two marker comments, then applies the records of that account alone.
    """


def _new_password(name: str) -> str:
    """Ask for the password of the new account `name`, until Screen Sharing takes it.

    See {data}`PASSWORD_MAX_BYTES`.
    """
    while True:
        typed = prompt(
            f"Password of the new account {name}",
            hide_input=True,
            confirmation_prompt=True,
            err=True,
        )
        if len(typed.encode("UTF-8")) <= PASSWORD_MAX_BYTES:
            return typed
        echo(
            f"Screen Sharing takes a password of {PASSWORD_MAX_BYTES} bytes at most:"
            " type a shorter one.",
            err=True,
        )


def _machine_file(ctx: Context, host: str) -> tuple[Machine, Path]:
    """The machine of HOST, and its file in the inventory."""
    (machine,) = machines_for(ctx, [host])
    path = Path(ctx.meta[INVENTORY]) / f"{machine.name}.toml"
    if not path.is_file():
        msg = f"No machine file at {path}."
        raise UsageError(msg, ctx=ctx)
    return machine, path


def _block(ctx: Context, path: Path, name: str) -> AccountBlock:
    """The block of `name` in the machine file.

    :raises UsageError: when the file holds no such block.
    """
    try:
        block = read_block(path.read_text(encoding="UTF-8"), name)
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None
    if block is None:
        msg = (
            f"{path.name} holds no block of the inframac account commands for"
            f" {name}: add it with `inframac account add`."
        )
        raise UsageError(msg, ctx=ctx)
    return block


def _node_keys(
    ctx: Context, values: tuple[str, ...]
) -> tuple[tuple[str, str | None], ...]:
    """The node keys of `--node-key`, each with its rotation key.

    A value is `nodekey:…`, then optionally `tlpub:…`, or the JSON that
    `tailscale lock status --json` prints on the device.
    """
    found = []
    for value in values:
        text = value.strip()
        if text.startswith("{"):
            try:
                status = json.loads(text)
            except ValueError:
                msg = "--node-key: the JSON of `tailscale lock status --json` does not read."
                raise UsageError(msg, ctx=ctx) from None
            node, rotation = status.get("NodeKey"), status.get("PublicKey")
        else:
            node, _, rotation = text.partition(" ")
            rotation = rotation.strip() or None
        if not isinstance(node, str) or not NODE_KEY_RE.match(node):
            msg = f"--node-key {value[:40]!r}: give nodekey:…, then tlpub:…"
            raise UsageError(msg, ctx=ctx)
        if rotation is not None and (
            not isinstance(rotation, str) or not ROTATION_KEY_RE.match(rotation)
        ):
            msg = f"--node-key {value[:40]!r}: the rotation key is tlpub:…"
            raise UsageError(msg, ctx=ctx)
        found.append((node, rotation))
    return tuple(found)


def _exists(machine: Machine, name: str, timeout: float) -> bool:
    """Whether the machine has the account `name`.

    The connection stays open for the run that follows, which reuses it: one
    connection, so one signing request of the key of the controller.
    """
    target = make_target(machine, timeout)
    target.open()
    return target.run((DSCL, ".", "-read", f"/Users/{name}", "UniqueID")).ok


def _close_at_end(ctx: Context, machine: Machine, timeout: float) -> None:
    """Close the connection to `machine` when the command ends.

    The helpers of this module leave the connection open for the next step,
    which reuses it. A run closes it at its end, but a command can end after a
    helper, like `message`, or after a wait that missed. An SSH master left
    open stays until its `ControlPersist` delay ends.
    """
    ctx.call_on_close(make_target(machine, timeout).close)


def _run(
    ctx: Context,
    machine: Machine,
    name: str,
    *,
    apply: bool,
    timeout: float,
    only: tuple[str, ...] = (),
) -> list[Outcome]:
    """Run the records of the account `name`, then print their report."""
    outcomes = run_machines(
        [machine], RunOptions(apply=apply, account=name, only=only, timeout=timeout)
    )
    _report(ctx, outcomes, account=name)
    return outcomes


def guest_message(block: AccountBlock, host: str, page: str | None = None) -> str:
    """The message to send to a new guest: how to reach their account.

    It holds no password, which inframac never keeps, and says that it comes on
    another channel. With `page`, the page of the guests of the machine, it sends
    the guest there. Without one, it lists the steps of each service that the
    block lets the account in through.

    :param host: the name that the guest connects to, like the full tailnet name.
    """
    steps = []
    if block.share:
        step = "Accept the invite in the email from Tailscale, if you have not yet."
        if block.node_keys:
            step += " The Mac then needs a minute to let your device in."
        steps.append(step)
    steps.append("I send you the password of your account on another channel.")
    ssh = "remote-login" in block.services
    if page:
        steps.append(f"Open {page} and follow its steps.")
    else:
        ways = []
        if "screen-sharing" in block.services:
            ways += [
                (
                    "Desktop from a Mac: open Screen Sharing, choose Connection > New"
                    f" Connection, type {host} as the Server Address and {block.name}"
                    " as the Username, then pick Standard as the Screen Sharing Type."
                ),
                (
                    "Desktop from Windows or Linux: run the viewer of TigerVNC 1.14.0"
                    f" or later, from https://tigervnc.org, with {host} as the server,"
                    f" then type {block.name} and the password. If it shows the login"
                    " window of the Mac, log in there with the same account and"
                    " password."
                ),
            ]
        if ssh and block.ssh_keys:
            ways.append(f"Shell: ssh {block.name}@{host}")
        elif ssh:
            ways.append(
                "Shell: send me the public key of an SSH key, the line of its .pub"
                f" file, then run ssh {block.name}@{host}"
            )
        if ways:
            steps.append(
                f"Connect to {host}:\n" + "\n".join(f"   - {way}" for way in ways)
            )
    lines = [f"Your account {block.name} on {host} is ready.", ""]
    lines += [f"{number}. {step}" for number, step in enumerate(steps, start=1)]
    if page and ssh and block.ssh_keys:
        lines += ["", f"SSH works with the key you sent: ssh {block.name}@{host}"]
    return "\n".join(lines) + "\n"


def _tailscale_json(target: Target, *args: str) -> dict[str, Any]:
    """The JSON object that `tailscale ARGS --json` prints on the machine.

    :return: an empty object when the command fails or prints no object, like
        on a machine without Tailscale.
    """
    result = target.run((TAILSCALE, *args, "--json"))
    try:
        value = json.loads(result.stdout) if result.ok else {}
    except ValueError:
        value = {}
    return value if isinstance(value, dict) else {}


def _host_name(machine: Machine, timeout: float) -> str:
    """The name that a guest connects to: the full tailnet name of the machine.

    A shared machine answers to no shorter name. Without Tailscale on the
    machine, the name is its SSH host alias.
    """
    target = make_target(machine, timeout)
    target.open()
    status = _tailscale_json(target, "status")
    name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    return name or machine.host or machine.name


def _waiting(outcomes: list[Outcome]) -> bool:
    """Whether a device of the account waits for its guest to accept the share."""
    return any(
        outcome.status is Status.BLOCKED
        and outcome.record is not None
        and outcome.record.kind == "tailnet-lock-node"
        for outcome in outcomes
    )


def _span(minutes: float) -> str:
    """A length of time in words, like `45 seconds`, `24 hours` or `1 hour 30
    minutes`.

    click-extra's `format_duration` writes `24:00:00`, which reads like a time of
    day in a sentence like `waiting up to 24:00:00`.
    """
    if minutes * 60 < 59.5:
        seconds = round(minutes * 60)
        return f"{seconds} second{'' if seconds == 1 else 's'}"
    hours, rest = divmod(round(minutes), 60)
    parts = [f"{hours} hour{'' if hours == 1 else 's'}"] if hours else []
    if rest:
        parts.append(f"{rest} minute{'' if rest == 1 else 's'}")
    return " ".join(parts)


def _wait_for_devices(
    machine: Machine, block: AccountBlock, deadline: float, timeout: float
) -> bool:
    """Read the lock status of the machine until it lists a device of `block`.

    One connection carries every read: a new SSH master for each one would be a
    new signing request of the key of the controller.

    :param deadline: the time of `time.monotonic()` to give up at.
    :return: whether a device showed up before the deadline.
    """
    keys = {node_key for node_key, _ in block.node_keys}
    target = make_target(machine, timeout)
    target.open()
    while True:
        status = _tailscale_json(target, "lock", "status")
        peers = [
            *(status.get("FilteredPeers") or ()),
            *(status.get("VisiblePeers") or ()),
        ]
        if keys & {peer.get("NodeKey") for peer in peers}:
            return True
        if time.monotonic() + POLL_SECONDS > deadline:
            return False
        time.sleep(POLL_SECONDS)


def _dock_wrote_settings(target: Target, name: str) -> bool:
    """Whether the Dock of the account `name` wrote its first settings, so that
    its first login, which overwrites some records, is behind.

    On macOS 27.3.1, `mod-count` of `com.apple.dock` reached 2 once the Dock of a
    new account had written them, 8 seconds after it started. No record writes
    that key. A domain that does not read counts as one that the Dock never
    wrote.
    """
    result = target.run((DEFAULTS, "export", "com.apple.dock", "-"), account=name)
    try:
        dock = parse_export(result.stdout) if result.ok else {}
    except (TypeError, ValueError):
        dock = {}
    return dock.get("mod-count", 0) >= 2


def _dock_never_ran(machine: Machine, name: str, timeout: float) -> bool:
    """Whether the first login of the account `name`, which resets the Dock, is
    still to come."""
    target = make_target(machine, timeout)
    target.open()
    return not _dock_wrote_settings(target, name)


def _wait_for_first_login(
    machine: Machine, name: str, deadline: float, timeout: float
) -> bool:
    """Wait until the Dock of the account `name` wrote its first settings.

    On macOS 27.3.1, the first login of an account writes the default apps of
    macOS over the Dock of a domain with no `version`, and adds the apps of
    `Dock.app/Contents/Resources/com.apple.dockfixup.plist` to a Dock with one.
    A record applied after that login holds.

    :param deadline: the time of `time.monotonic()` to give up at.
    :return: whether the Dock wrote its settings before the deadline.
    """
    target = make_target(machine, timeout)
    target.open()
    while not _dock_wrote_settings(target, name):
        if time.monotonic() + POLL_SECONDS > deadline:
            return False
        time.sleep(POLL_SECONDS)
    return True


def _spin(label: str, wait: Callable[[], bool], *, done: str, missed: str) -> bool:
    """Run `wait` under a spinner, then keep the line of its result.

    :param done: the line that stays when `wait` returns true.
    :param missed: the line that stays when it returns false.
    :return: what `wait` returned.
    """
    with Spinner(label, timer=True) as spinner:
        found = wait()
        spinner.label = done if found else missed
        if found:
            spinner.ok()
        else:
            spinner.skip()
    return found


def _wait(
    ctx: Context,
    machine: Machine,
    block: AccountBlock,
    minutes: float,
    *,
    new: bool,
    outcomes: list[Outcome],
    timeout: float,
) -> list[Outcome]:
    """Wait up to `minutes` for the guest, and apply records again after each wait.

    While a device waits for the guest to accept the share, the share and the
    signature of the devices run again once a device shows up. Then, for an
    account that never logged in, every record of the account runs again after
    its first login, which overwrites some of them. Both waits share the limit.

    :param new: whether the account did not exist before the run.
    :return: the outcomes of the last run.
    """
    name = block.name
    deadline = time.monotonic() + minutes * 60
    if _waiting(outcomes) and _spin(
        f"{name}: waiting up to {_span(minutes)} for the guest to accept the share",
        partial(_wait_for_devices, machine, block, deadline, timeout),
        done=f"{name}: the guest accepted the share",
        missed=f"{name}: no device yet: run the same command again later",
    ):
        outcomes = _run(
            ctx, machine, name, apply=True, timeout=timeout, only=WAIT_RECORDS
        )
    if (new or _dock_never_ran(machine, name, timeout)) and _spin(
        f"{name}: waiting for the first login of the account",
        partial(_wait_for_first_login, machine, name, deadline, timeout),
        done=f"{name}: the account logged in for the first time",
        missed=f"{name}: no first login yet: run the same command again after it",
    ):
        outcomes = _run(ctx, machine, name, apply=True, timeout=timeout)
    return outcomes


@subcommand(short_help="Add an account to a machine, or change it, in one run.")
@argument("host")
@argument("name")
@option("--full-name", help="The name that the login window shows.")
@option(
    "--role",
    default=None,
    help="The account role. Defaults to guest for a new account.",
)
@option(
    "--ssh-key",
    "ssh_keys",
    multiple=True,
    metavar="KEY",
    help="A public key that logs in over SSH, the line of a .pub file. Repeat to"
    " add one. Replaces the keys of the block.",
)
@option(
    "--remote-login/--no-remote-login",
    default=None,
    help="Let the account in through Remote Login. On for a new account.",
)
@option(
    "--screen-sharing/--no-screen-sharing",
    default=None,
    help="Let the account in through Screen Sharing. On for a new account.",
)
@option(
    "--share",
    metavar="LOGIN",
    help="Share the machine with this tailnet login, the email of the guest.",
)
@option(
    "--node-key",
    "node_keys",
    multiple=True,
    metavar="KEYS",
    help="A device that Tailnet Lock lets in: its node key then its rotation key,"
    " like 'nodekey:… tlpub:…', or the JSON that tailscale lock status --json"
    " prints on it. Repeat to add one. Replaces the devices of the block.",
)
@option(
    "--wait",
    type=float,
    default=0.0,
    show_default=True,
    metavar="MINUTES",
    help="Wait up to this long for the guest: for the share and the signature of"
    " the devices, then, for an account that never logged in, for its first login,"
    " after which the run sets again what that login overwrote, like the Dock.",
)
@option("--dry-run", is_flag=True, help="Print the block and the plan, change nothing.")
@timeout_option
@pass_context
def add(
    ctx: Context,
    host: str,
    name: str,
    full_name: str | None,
    role: str | None,
    ssh_keys: tuple[str, ...],
    remote_login: bool | None,
    screen_sharing: bool | None,
    share: str | None,
    node_keys: tuple[str, ...],
    wait: float,
    dry_run: bool,
    timeout: float,
) -> None:
    """Add the account NAME to HOST, or change it, then apply its records.

    The block of the account in the machine file holds its roles, its SSH keys,
    the services that let it in, the tailnet login that HOST is shared with,
    and the devices that Tailnet Lock lets in. An option left out keeps the
    value of the block. A new account asks for its password at a hidden prompt:
    Screen Sharing asks for it, and the block keeps none. The first login of an
    account resets its Dock: with --wait, the run waits for that login while
    the account has never logged in, then sets the records again. Without it,
    run the same command again after that login. Exit with 1 when a change
    fails.
    """
    machine, path = _machine_file(ctx, host)
    if not ACCOUNT_NAME_RE.match(name):
        msg = f"{name!r} is not the short name of an account."
        raise UsageError(msg, ctx=ctx)
    roles = bundled_roles()
    if role is not None and roles.axes.get(role) != "account":
        known = ", ".join(
            each for each, axis in roles.axes.items() if axis == "account"
        )
        msg = f"--role {role}: not one of {known}."
        raise UsageError(msg, ctx=ctx)
    for key in ssh_keys:
        if not SSH_KEY_RE.match(key.strip()):
            msg = f"--ssh-key {key[:40]!r}: give the line of a .pub file."
            raise UsageError(msg, ctx=ctx)
    if share is not None and not LOGIN_RE.match(share):
        msg = f"--share {share!r}: give the email of the tailnet login."
        raise UsageError(msg, ctx=ctx)
    if full_name is not None and any(char < " " for char in full_name):
        msg = "--full-name holds a control character."
        raise UsageError(msg, ctx=ctx)
    devices = _node_keys(ctx, node_keys)
    if not machine.roles:
        msg = f"{machine.name} has no machine role for the records of the account."
        raise UsageError(msg, ctx=ctx)
    text = path.read_text(encoding="UTF-8")
    try:
        found = hand_written(text, name)
        old = read_block(text, name)
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None
    if found:
        msg = (
            f"{path.name} holds {', '.join(found)}, outside the block of the"
            " account commands: move it into the block by hand, or remove it."
        )
        raise UsageError(msg, ctx=ctx)
    services = old.services if old else SERVICES
    for service, wanted in (
        ("remote-login", remote_login),
        ("screen-sharing", screen_sharing),
    ):
        if wanted is True and service not in services:
            services = (*services, service)
        elif wanted is False:
            services = tuple(each for each in services if each != service)
    block = AccountBlock(
        name=name,
        roles=(role,) if role else (old.roles if old else ("guest",)),
        machine_roles=machine.roles,
        full_name=full_name
        if full_name is not None
        else (old.full_name if old else None),
        ssh_keys=tuple(key.strip() for key in ssh_keys)
        if ssh_keys
        else (old.ssh_keys if old else ()),
        locked=old.locked if old else False,
        services=tuple(each for each in SERVICES if each in services),
        share=share if share is not None else (old.share if old else None),
        node_keys=devices or (old.node_keys if old else ()),
    )
    if dry_run:
        echo(block.render(), nl=False)
    log_path, close_log = open_log("account")
    ctx.call_on_close(close_log)
    logging.info(f"Log of this run: {log_path}")
    _close_at_end(ctx, machine, timeout)
    try:
        planned = parse_machine(
            machine.name, with_block(text, name, block), path.parent
        )
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None
    try:
        exists = _exists(machine, name, timeout)
        typed = None if exists or dry_run else _new_password(name)
        planned = replace(
            planned,
            accounts=tuple(
                replace(entry, password=TypedSecret(name, typed))
                if entry.name == name and not exists
                else entry
                for entry in planned.accounts
            ),
        )
        if not dry_run:
            write_block(path, name, block)
        outcomes = _run(ctx, planned, name, apply=not dry_run, timeout=timeout)
        # The message and the wait need an account that the guest can reach: a
        # failed creation, or an error of the whole machine, gives none.
        made = not dry_run and not any(
            outcome.status in FAILURES
            and (outcome.record is None or isinstance(outcome.record, AccountRecord))
            for outcome in outcomes
        )
        if made and not exists:
            host_name = _host_name(planned, timeout)
            echo(
                f"{name}: send this to the guest, and the password on another channel:",
                err=True,
            )
            echo(guest_message(block, host_name, planned.guest_page), nl=False)
        if made and wait > 0:
            outcomes = _wait(
                ctx,
                planned,
                block,
                wait,
                new=not exists,
                outcomes=outcomes,
                timeout=timeout,
            )
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    if any(outcome.status in FAILURES for outcome in outcomes):
        ctx.exit(1)


def _set_lock(ctx: Context, host: str, name: str, locked: bool, timeout: float) -> None:
    """Write the lock of the account in its block, then apply its records."""
    machine, path = _machine_file(ctx, host)
    block = _block(ctx, path, name)
    log_path, close_log = open_log("account")
    ctx.call_on_close(close_log)
    logging.info(f"Log of this run: {log_path}")
    try:
        write_block(
            path, name, replace(block, locked=locked, machine_roles=machine.roles)
        )
        (machine,) = machines_for(ctx, [host])
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None
    outcomes = _run(ctx, machine, name, apply=True, timeout=timeout)
    if any(outcome.status in FAILURES for outcome in outcomes):
        ctx.exit(1)


@subcommand(short_help="Lock an account: no login, no remote access.")
@argument("host")
@argument("name")
@timeout_option
@pass_context
def lock(ctx: Context, host: str, name: str, timeout: float) -> None:
    """Lock the account NAME of HOST, then apply its records.

    Its password is disabled, so it logs in neither at the screen nor over SSH,
    the access lists keep it out, and its session and processes stop. Its files
    and its share stay: `unlock` gives the access back at once. Exit with 1 when
    a change fails.
    """
    _set_lock(ctx, host, name, True, timeout)


@subcommand(short_help="Unlock an account that lock locked.")
@argument("host")
@argument("name")
@timeout_option
@pass_context
def unlock(ctx: Context, host: str, name: str, timeout: float) -> None:
    """Unlock the account NAME of HOST, then apply its records.

    Its password works again, and the access lists let it in. Exit with 1 when
    a change fails.
    """
    _set_lock(ctx, host, name, False, timeout)


@subcommand(short_help="Remove an account: its share, the account and its block.")
@argument("host")
@argument("name")
@option("--keep-home", is_flag=True, help="Keep the home folder of the account.")
@option("--yes", is_flag=True, help="Remove without asking first.")
@timeout_option
@pass_context
def remove(
    ctx: Context, host: str, name: str, keep_home: bool, yes: bool, timeout: float
) -> None:
    """Remove the account NAME of HOST, and its block of the machine file.

    First the share with its tailnet login is revoked, and the account leaves the
    access lists of Remote Login and Screen Sharing, so the guest loses the
    machine at once. Then the session and the processes of the account stop,
    `sysadminctl` deletes it, with its home folder unless --keep-home. Then
    `dscl` deletes the group of the share of its Public folder, which each
    account is a member of, and launchd ends the domain of its user ID, with the
    agents that run there. `defaults` takes its name out of the lists of the
    login window. Last, launchd restarts the daemon of preferences, which kept a
    source for the account. The files stay in the backups and the snapshots until those expire. The
    signatures of its devices stay in the tailnet: without the share, they
    reach nothing. Exit with 1 when a step fails.
    """
    machine, path = _machine_file(ctx, host)
    block = _block(ctx, path, name)
    if not yes:
        what = "the account" if keep_home else "the account and its home folder"
        if (
            prompt(
                f"Delete {what} {name} of {machine.name}? Type its name to confirm",
                default="",
                show_default=False,
                err=True,
            )
            != name
        ):
            echo("Nothing removed.", err=True)
            ctx.exit(1)
    failed = False
    try:
        with make_target(machine, timeout) as target:
            if block.share:
                failed |= not _revoke(target, block.share)
            exists = target.run((DSCL, ".", "-read", f"/Users/{name}", "UniqueID"))
            if exists.ok:
                uid = exists.stdout.rpartition(":")[2].strip()
                # Read before the delete, which removes the share that names it.
                share_groups = share_group_commands(target, name)
                steps = [
                    *((argv, frozenset({0})) for argv in leave_commands(target, name)),
                    ((LAUNCHCTL, "bootout", f"gui/{uid}"), NO_SESSION),
                    ((PKILL, "-u", name), NO_PROCESS),
                    (
                        (
                            SYSADMINCTL,
                            "-deleteUser",
                            name,
                            *(("-keepHome",) if keep_home else ()),
                        ),
                        frozenset({0}),
                    ),
                    *((argv, NO_RECORD) for argv in share_groups),
                    # On macOS 27.3.1, launchd keeps the domain `user/{uid}` of a
                    # deleted account, and agents of it, like `trustd --agent`,
                    # run on as that user ID. The bootout ends them, and exits 0
                    # for a domain that is gone.
                    ((LAUNCHCTL, "bootout", f"user/{uid}"), NO_SESSION),
                ]
                for argv, codes in steps:
                    _run_step(ctx, target, machine.name, argv, codes)
                # Read after the delete, so that each list holds what the logout
                # of the account wrote.
                for argv in login_window_commands(target, name):
                    _run_step(ctx, target, machine.name, argv, frozenset({0}))
                # The daemon of preferences keeps a source for the deleted
                # account, which slows down each later login: see
                # `PREFERENCES_DAEMON`.
                _run_step(
                    ctx,
                    target,
                    machine.name,
                    (LAUNCHCTL, "kickstart", "-k", PREFERENCES_DAEMON),
                    frozenset({0}),
                )
                echo(f"{machine.name}: deleted the account {name}.", err=True)
            else:
                echo(f"{machine.name}: no account {name} to delete.", err=True)
    except (TransportError, LookupError) as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    try:
        write_block(path, name, None)
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None
    echo(f"{path.name}: removed the block of {name}.", err=True)
    if failed:
        ctx.exit(1)


def _run_step(
    ctx: Context,
    target: Target,
    machine: str,
    argv: tuple[str, ...],
    codes: frozenset[int],
) -> None:
    """Run one step of `remove` as root, and exit with 1 when it ends with a code
    out of `codes`."""
    result = target.run(argv, root=True)
    if result.returncode not in codes:
        echo(
            f"{machine}: {argv[0]} failed:"
            f" {(result.stdout + result.stderr).strip()[:300]}",
            err=True,
        )
        ctx.exit(1)


def _revoke(target: Target, login: str) -> bool:
    """Delete each invite of the machine for `login`, accepted or not.

    :return: whether each delete went through.
    """
    node = (_tailscale_json(target, "status").get("Self") or {}).get("ID")
    if not node:
        echo(
            f"{target.name}: tailscaled does not answer, so the share stays.", err=True
        )
        return False
    try:
        token = SecretReference.parse(TOKEN).reveal()
        invites = fetch("GET", f"/device/{node}/device-invites", token) or []
        mine = [
            invite
            for invite in invites
            if str(invite.get("email") or "").casefold() == login.casefold()
            or invite_login(invite).casefold() == login.casefold()
        ]
        for invite in mine:
            fetch("DELETE", f"/device-invites/{invite['id']}", token)
    except TailnetError as ex:
        echo(f"{target.name}: the share stays: {ex}", err=True)
        return False
    except LookupError as ex:
        echo(f"{target.name}: the share stays: {ex} {token_note(TOKEN)}", err=True)
        return False
    echo(f"{target.name}: revoked {len(mine)} invite(s) of {login}.", err=True)
    return True


@subcommand(short_help="Print the message to send to the guest of an account.")
@argument("host")
@argument("name")
@timeout_option
@pass_context
def message(ctx: Context, host: str, name: str, timeout: float) -> None:
    """Print the message that tells the guest NAME how to reach HOST.

    `add` prints it once, for a new account: this prints it again, from the
    block of the account. It names the account and the share, then the guest
    page of the machine file, or else the steps of SSH and Screen Sharing. It
    holds no password: send that on another channel.
    """
    machine, path = _machine_file(ctx, host)
    block = _block(ctx, path, name)
    _close_at_end(ctx, machine, timeout)
    try:
        host_name = _host_name(machine, timeout)
    except TransportError as ex:
        echo(str(ex), err=True)
        ctx.exit(1)
    echo(guest_message(block, host_name, machine.guest_page), nl=False)


for _command in (add, lock, message, unlock, remove):
    account.add_command(_command)
