"""The private inventory: one TOML file per machine.

The inventory lives outside this repository. The CLI finds it through
`--inventory`, the `INFRAMAC_INVENTORY` variable, or the `inventory` key of its
configuration file. Each `*.toml` file of the folder describes one machine,
named after the file:

```{code-block} toml
roles = ["server"]
transport = "ssh"
host = "lab-mac"

[[accounts]]
name = "alice"
roles = ["admin"]
password = "keychain:lab-mac-alice"

[unlock]
host = "lab-mac-unlock"
password = "keychain:lab-mac-alice"
```

`host` is a `Host` alias of the controller's SSH configuration, which holds the
address, the user and the key. `transport = "local"` marks the controller
itself, which needs no `host`.

The `password` of an account is the reference to its password, which
`bootstrap` types for the first connection, before the machine knows the key of
the controller, and for the first `sudo`. An `account` record creates a missing
account with it, and with its `full-name`, the name that the login window shows.

The `unlock` table serves `reboot` and `unlock`: `host` is the alias of the
`sshd` that runs before FileVault unlocks the volume, and `password` the
reference to the password of its account, in the keychain of the controller.
See {mod}`inframac.ops.filevault` and {mod}`inframac.secrets`.

Any other array of tables is a kind of record, like `[[defaults]]`, that
applies to this machine alone, on top of the records of the package: a value
that names a person, a device or a network stays in the inventory.

```{code-block} toml
[[defaults]]
domain = "/Library/Preferences/com.apple.loginwindow"
key = "LoginwindowText"
value = "Found this Mac? Call the bakery."
root = true
roles = ["base"]
```

`skip` lists the records of the package that this machine leaves out, as glob
patterns of their IDs, like the `--skip` option of `apply` and `check`. A record
left out changes nothing: the machine keeps the value it has. A record of the
machine file can then set the same key, without a conflict. A pattern that names
no record of the package is an error, which stops the run of the machine, so
that a typo does not go unseen.

```{code-block} toml
skip = ["defaults:com.apple.dock:autohide"]
```

A `file` record of a machine file can take its content from a file of the
controller with `source`, a path relative to the folder of the machine file. The
content of that file then replaces the key, placeholders included, so `check`
reports the machine as drifted when the file of the controller changes.

```{code-block} toml
[[file]]
path = "/Library/WebServer/Documents/recipes.html"
source = "../recipes.html"
mode = "644"
owner = "root"
group = "wheel"
root = true
roles = ["server"]
```
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from typing import Any, Final

from .secrets import SecretReference, TypedSecret

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path


TRANSPORTS: Final = frozenset({"local", "ssh"})
"""How the controller reaches a machine."""

MACHINE_KEYS: Final = frozenset({
    "roles",
    "transport",
    "host",
    "accounts",
    "unlock",
    "skip",
    "status-page",
})
"""The keys of a machine file that describe the machine. Each other key holds
records."""


class InventoryError(ValueError):
    """An inventory that does not load, or a machine it does not hold."""


@dataclass(frozen=True)
class Account:
    """An account of a machine."""

    name: str
    """The short name of the account."""

    roles: tuple[str, ...]
    """The account roles, like `owner` or `admin`."""

    password: SecretReference | TypedSecret | None = None
    """Where the password of the account lives, for `bootstrap` and for the
    `account` record that creates it."""

    full_name: str | None = None
    """The name that the login window shows. The short name when absent."""


@dataclass(frozen=True)
class Machine:
    """A machine of the inventory."""

    name: str
    """The name of the machine, from its file name."""

    roles: tuple[str, ...]
    """The machine roles, like `server`."""

    transport: str
    """`local` for the controller itself, `ssh` for any other machine."""

    host: str | None = None
    """The `Host` alias that `ssh` connects to."""

    accounts: tuple[Account, ...] = ()
    """The accounts of the machine that roles apply to."""

    unlock: Unlock | None = None
    """How to unlock FileVault over SSH, after a restart."""

    skip: tuple[str, ...] = ()
    """Glob patterns of the IDs of the records that this machine leaves out."""

    status_page: StatusPage | None = None
    """A section that the status page of the machine shows above the report."""

    records: dict[str, list[dict[str, Any]]] = field(default_factory=dict, hash=False)
    """The record tables of the machine file, by kind, which apply to this
    machine alone."""


@dataclass(frozen=True)
class StatusPage:
    """Steps that the status page of a machine shows above its report.

    They suit what only that machine needs, like how a third party reaches its
    desktop: the names stay in the private inventory.
    """

    title: str
    """The heading of the section."""

    steps: tuple[str, ...]
    """The steps, which the page numbers. Text between backticks shows as code."""


@dataclass(frozen=True)
class Unlock:
    """The login that unlocks FileVault over SSH."""

    host: str
    """The `Host` alias of the `sshd` that runs before the unlock."""

    password: SecretReference
    """Where the password of the account lives."""


def _strings(value: object, where: str) -> tuple[str, ...]:
    """A TOML array of strings, as a tuple.

    :raises InventoryError: when `value` is anything else.
    """
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        msg = f"{where} must be an array of strings."
        raise InventoryError(msg)
    return tuple(str(item) for item in value)


def parse_machine(name: str, text: str, folder: Path | None = None) -> Machine:
    """Read the TOML of one machine.

    :param folder: the folder of the machine file, which the `source` of a `file`
        record is relative to.
    :raises InventoryError: on a TOML error, an unknown or missing key, an
        unknown transport, or a `source` that does not read.
    """
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as ex:
        msg = f"{name}: {ex}"
        raise InventoryError(msg) from None
    records = {
        key: value
        for key, value in document.items()
        if key not in MACHINE_KEYS
        and isinstance(value, list)
        and all(isinstance(table, dict) for table in value)
    }
    unknown = sorted(set(document) - MACHINE_KEYS - set(records))
    if unknown:
        msg = f"{name}: unknown keys {', '.join(unknown)}."
        raise InventoryError(msg)
    if "file" in records:
        records["file"] = [
            _read_source(f"{name}: file {index}", table, folder)
            for index, table in enumerate(records["file"], start=1)
        ]
    transport = document.get("transport", "ssh")
    if transport not in TRANSPORTS:
        msg = f"{name}: transport must be one of {', '.join(sorted(TRANSPORTS))}."
        raise InventoryError(msg)
    host = document.get("host")
    if transport == "ssh" and not isinstance(host, str):
        msg = f"{name}: an ssh machine needs a host, the Host alias to connect to."
        raise InventoryError(msg)
    if transport == "local" and host is not None:
        msg = f"{name}: a local machine takes no host."
        raise InventoryError(msg)
    accounts = []
    for index, table in enumerate(document.get("accounts", []), start=1):
        where = f"{name}: account {index}"
        unknown = sorted(set(table) - {"name", "roles", "password", "full-name"})
        if unknown:
            msg = f"{where}: unknown keys {', '.join(unknown)}."
            raise InventoryError(msg)
        if not isinstance(table.get("name"), str):
            msg = f"{where} needs a name."
            raise InventoryError(msg)
        if not isinstance(table.get("full-name", ""), str):
            msg = f"{where}: full-name is a string."
            raise InventoryError(msg)
        accounts.append(
            Account(
                table["name"],
                _strings(table.get("roles", []), where),
                _secret(where, table.get("password")),
                table.get("full-name"),
            )
        )
    names = [account.name for account in accounts]
    if len(set(names)) != len(names):
        msg = f"{name}: an account appears twice."
        raise InventoryError(msg)
    return Machine(
        name=name,
        roles=_strings(document.get("roles", []), f"{name}: roles"),
        transport=transport,
        host=host,
        accounts=tuple(accounts),
        unlock=_unlock(name, document.get("unlock")),
        skip=_strings(document.get("skip", []), f"{name}: skip"),
        status_page=_status_page(name, document.get("status-page")),
        records=records,
    )


def _status_page(name: str, table: object) -> StatusPage | None:
    """The `status-page` table of a machine file, if it has one.

    :raises InventoryError: on a table with other keys, no title, or no step.
    """
    if table is None:
        return None
    where = f"{name}: status-page"
    if not isinstance(table, dict) or set(table) - {"title", "steps"}:
        msg = f"{where} takes a title and steps only."
        raise InventoryError(msg)
    title = table.get("title")
    if not isinstance(title, str) or not title:
        msg = f"{where} needs a title."
        raise InventoryError(msg)
    steps = _strings(table.get("steps", []), f"{where}: steps")
    if not steps:
        msg = f"{where} needs at least one step."
        raise InventoryError(msg)
    return StatusPage(title, steps)


def _read_source(
    where: str, table: dict[str, Any], folder: Path | None
) -> dict[str, Any]:
    """A `file` table, with the content of its `source` in place of the key.

    :raises InventoryError: on a table with both a content and a source, or a
        source that does not read as UTF-8 text.
    """
    if "source" not in table:
        return table
    source = table["source"]
    if not isinstance(source, str):
        msg = f"{where}: source is a path, relative to the folder of the machine file."
        raise InventoryError(msg)
    if "content" in table:
        msg = f"{where} takes a content or a source, not both."
        raise InventoryError(msg)
    if folder is None:
        msg = f"{where}: a source needs the folder of the machine file."
        raise InventoryError(msg)
    try:
        content = (folder / source).read_text(encoding="UTF-8")
    except (OSError, UnicodeDecodeError) as ex:
        msg = f"{where}: the source {source} does not read: {ex}"
        raise InventoryError(msg) from None
    return {key: value for key, value in table.items() if key != "source"} | {
        "content": content
    }


def _secret(where: str, value: object) -> SecretReference | None:
    """A secret reference of the inventory, or `None` when the key is absent.

    :raises InventoryError: on a value that is no reference.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"{where}: password is a string, like keychain:SERVICE."
        raise InventoryError(msg)
    try:
        return SecretReference.parse(value)
    except ValueError as ex:
        msg = f"{where}: {ex}"
        raise InventoryError(msg) from None


def _unlock(name: str, table: object) -> Unlock | None:
    """The `unlock` table of a machine.

    :raises InventoryError: on a malformed table or secret reference.
    """
    if table is None:
        return None
    where = f"{name}: unlock"
    if not isinstance(table, dict) or set(table) != {"host", "password"}:
        msg = f"{where} needs exactly a host and a password."
        raise InventoryError(msg)
    if not isinstance(table["host"], str) or not isinstance(table["password"], str):
        msg = f"{where}: host and password are strings."
        raise InventoryError(msg)
    try:
        password = SecretReference.parse(table["password"])
    except ValueError as ex:
        msg = f"{where}: {ex}"
        raise InventoryError(msg) from None
    return Unlock(table["host"], password)


def load_inventory(folder: Path) -> dict[str, Machine]:
    """Read every machine of the inventory folder, by name.

    :raises InventoryError: when the folder does not exist, holds no machine, or
        holds a machine that does not load.
    """
    if not folder.is_dir():
        msg = f"No inventory folder at {folder}."
        raise InventoryError(msg)
    machines = {
        path.stem: parse_machine(
            path.stem, path.read_text(encoding="UTF-8"), path.parent
        )
        for path in sorted(folder.glob("*.toml"))
    }
    if not machines:
        msg = f"No machine in {folder}: add one TOML file per machine."
        raise InventoryError(msg)
    locals_ = [
        machine.name for machine in machines.values() if machine.transport == "local"
    ]
    if len(locals_) > 1:
        msg = f"Only the controller is local, but {', '.join(locals_)} all are."
        raise InventoryError(msg)
    return machines


def select_machines(
    machines: dict[str, Machine], names: Iterable[str]
) -> Sequence[Machine]:
    """The machines named, in order, or every machine when none is named.

    :raises InventoryError: on a name the inventory does not hold.
    """
    names = list(names)
    if not names:
        return list(machines.values())
    unknown = [name for name in names if name not in machines]
    if unknown:
        msg = (
            f"Unknown machines: {', '.join(unknown)}."
            f" The inventory holds {', '.join(machines)}."
        )
        raise InventoryError(msg)
    return [machines[name] for name in dict.fromkeys(names)]
