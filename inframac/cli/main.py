"""The `inframac` command-line group, and the options its commands share."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from click_extra import (
    LazySubcommand,
    Section,
    UsageError,
    argument,
    command,
    default_params,
    dir_path,
    jobs_option,
    lazy_group,
    option,
    pass_context,
)

from ..inventory import InventoryError, load_inventory, select_machines
from ..logo import VERSION_SCREEN

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any, TypeVar

    from click_extra import Command, Context

    from ..inventory import Machine

    FC = TypeVar("FC", bound="Callable[..., Any]")


INVENTORY = "inframac.inventory"
"""The key of `ctx.meta` that holds the `--inventory` folder."""

_section_machines = Section("Machines")
_section_records = Section("Records")


COMMANDS: dict[str, LazySubcommand] = {
    "bootstrap": LazySubcommand(
        "inframac.cli.machines.bootstrap", section=_section_machines
    ),
    "apply": LazySubcommand("inframac.cli.machines.apply", section=_section_machines),
    "check": LazySubcommand("inframac.cli.machines.check", section=_section_machines),
    "facts": LazySubcommand("inframac.cli.machines.facts", section=_section_machines),
    "reboot": LazySubcommand("inframac.cli.machines.reboot", section=_section_machines),
    "unlock": LazySubcommand("inframac.cli.machines.unlock", section=_section_machines),
    "update": LazySubcommand("inframac.cli.machines.update", section=_section_machines),
    "versions": LazySubcommand(
        "inframac.cli.machines.versions", section=_section_machines
    ),
    "account": LazySubcommand(
        "inframac.cli.accounts.account", section=_section_machines
    ),
    "capture": LazySubcommand("inframac.cli.records.capture", section=_section_records),
    "learn": LazySubcommand("inframac.cli.records.learn", section=_section_records),
    "lint-records": LazySubcommand(
        "inframac.cli.records.lint_records", section=_section_records
    ),
    "services": LazySubcommand(
        "inframac.cli.records.services", section=_section_records
    ),
    "lint-services": LazySubcommand(
        "inframac.cli.records.lint_services", section=_section_records
    ),
    "pack-extension": LazySubcommand(
        "inframac.cli.records.pack_extension", section=_section_records
    ),
}
"""Every command, keyed by name, with the import path of its object."""


@lazy_group(
    lazy_subcommands=COMMANDS, params=partial(default_params, screen=VERSION_SCREEN)
)
@option(
    "--inventory",
    type=dir_path(resolve_path=True),
    envvar="INFRAMAC_INVENTORY",
    default=None,
    help=(
        "Folder of the private inventory, one TOML file per machine. Defaults to"
        " $INFRAMAC_INVENTORY, then to the inventory key of the configuration file."
    ),
)
@jobs_option()
@pass_context
def inframac(ctx: Context, inventory: Path | None) -> None:
    """Set up macOS machines and accounts from records, then check them for drift."""
    ctx.meta[INVENTORY] = inventory


def subcommand(**kwargs: Any) -> Callable[[Callable[..., Any]], Command]:
    """Declare a command of the group, with only the options it declares.

    The `command` decorator of click-extra adds the options of a root command,
    like `--config` and `--verbosity`, to each command it builds. A command of
    the group gets those from `inframac` instead.
    """
    return command(params=[], **kwargs)


def machines_for(ctx: Context, names: Sequence[str]) -> Sequence[Machine]:
    """The machines of the inventory that `names` select, or all of them.

    :raises UsageError: when no inventory is set, or it does not load.
    """
    folder = ctx.meta.get(INVENTORY)
    if folder is None:
        msg = (
            "No inventory: pass --inventory, set $INFRAMAC_INVENTORY, or set"
            " inventory in the configuration file."
        )
        raise UsageError(msg, ctx=ctx)
    try:
        return select_machines(load_inventory(Path(folder)), names)
    except InventoryError as ex:
        raise UsageError(str(ex), ctx=ctx) from None


# Options of the machine commands.

hosts_argument = argument("hosts", nargs=-1, metavar="[HOST]...")

only_option = option(
    "--only",
    multiple=True,
    metavar="PATTERN",
    help="Keep only the records whose ID matches this glob pattern. Repeat to add one.",
)

skip_option = option(
    "--skip",
    multiple=True,
    metavar="PATTERN",
    help="Leave out the records whose ID matches this glob pattern. Repeat to add one.",
)

role_option = option(
    "--role",
    "roles",
    multiple=True,
    metavar="ROLE",
    help="Keep only the records of this role. Repeat to add one.",
)

machine_role_option = option(
    "--machine-role",
    "machine_roles",
    multiple=True,
    metavar="ROLE",
    help=(
        "Run on this Mac with this machine role, like server, instead of a machine"
        " of the inventory. Repeat to add one."
    ),
)

account_option = option(
    "--account",
    "accounts",
    multiple=True,
    metavar="NAME=ROLE",
    help=(
        "An account of this Mac and its account role, like alice=admin, with"
        " --machine-role. Repeat to add one."
    ),
)

timeout_option = option(
    "--timeout",
    type=float,
    default=300.0,
    show_default=True,
    help="Seconds before a command on a machine is stopped.",
)


def page_option(*, default: bool) -> Callable[[FC], FC]:
    """The `--page/--no-page` option, with the default of its command."""
    return option(
        "--page/--no-page",
        default=default,
        show_default=True,
        help=(
            "Write the report of each machine to its status page, in the home"
            " folder of the account that runs. A run with --only or --role writes"
            " none."
        ),
    )
