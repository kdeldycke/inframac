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
`ssh-keys` lists the public keys that log in to the account over SSH, which an
`authorized-keys` record writes, and `locked = true` keeps the account from
logging in at all: see {mod}`inframac.ops.accounts`.

The `inframac account` commands write an account and the records of its access
as one block of the machine file, between two marker comments, and change or
delete that block alone. The rest of the file keeps its text and its comments:

```{code-block} toml
# >>> inframac account bob
# Written by the inframac account commands: change it with them.
[[accounts]]
name = "bob"
full-name = "Bob Apple"
roles = ["guest"]
ssh-keys = [
  "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOrangeTreeInTheGardenOfTheBakery00000000 bob@laptop",
]
locked = false

[[remote-access-account]]
service = "remote-login"
account = "bob"
allowed = true
roles = ["server"]
# <<< inframac account bob
```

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

`revive` lists the retired records that this machine runs again, as glob
patterns of their IDs, like on a Mac whose version of macOS still reads their
keys. A pattern that names no retired record is an error. See
{mod}`inframac.engine.records`.

```{code-block} toml
revive = ["defaults:org.example.weather:Radar"]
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

import json
import os
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from .secrets import SecretReference, TypedSecret

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


ACCOUNT_KEYS: Final = frozenset({
    "name",
    "roles",
    "password",
    "full-name",
    "ssh-keys",
    "locked",
})
"""The keys of an account of a machine file."""

SSH_KEY_RE: Final = re.compile(
    r"^(?:ssh-(?:ed25519|rsa)|ecdsa-sha2-nistp(?:256|384|521)"
    r"|sk-(?:ssh-ed25519|ecdsa-sha2-nistp256)@openssh\.com)"
    r" [A-Za-z0-9+/]+={0,3}(?: [^\n\r]*)?$"
)
"""An OpenSSH public key on one line: its type, its base64 data, then an
optional comment."""

BLOCK_BEGIN: Final = "# >>> inframac account {name}"
"""The line that opens the block of an account that `inframac account` writes."""

BLOCK_END: Final = "# <<< inframac account {name}"
"""The line that closes the block of an account."""

BLOCK_NOTE: Final = "# Written by the inframac account commands: change it with them."
"""The line under the opening marker, for a reader of the machine file."""

ACCESS_KINDS: Final = ("remote-access-account", "tailscale-share", "tailnet-lock-node")
"""The kinds of records that name an account, which its block holds."""

TRANSPORTS: Final = frozenset({"local", "ssh"})
"""How the controller reaches a machine."""

MACHINE_KEYS: Final = frozenset({
    "roles",
    "transport",
    "host",
    "accounts",
    "unlock",
    "skip",
    "revive",
    "status-page",
    "guest-page",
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

    ssh_keys: tuple[str, ...] = ()
    """The public keys that log in to the account over SSH, one per line of its
    `authorized_keys`. An account without keys keeps the file it has."""

    locked: bool = False
    """Whether the account is locked: its password is disabled, so it logs in
    neither at the screen nor over SSH, with a key or not."""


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

    revive: tuple[str, ...] = ()
    """Glob patterns of the IDs of the retired records that this machine runs."""

    status_page: StatusPage | None = None
    """A section that the status page of the machine shows above the report."""

    guest_page: str | None = None
    """The web page that the guests of the machine follow, like a page that the
    machine serves to its tailnet. The message to a new guest links to it, in
    place of the steps of SSH and Screen Sharing."""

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
        unknown = sorted(set(table) - ACCOUNT_KEYS)
        if unknown:
            msg = f"{where}: unknown keys {', '.join(unknown)}."
            raise InventoryError(msg)
        if not isinstance(table.get("name"), str):
            msg = f"{where} needs a name."
            raise InventoryError(msg)
        if not isinstance(table.get("full-name", ""), str):
            msg = f"{where}: full-name is a string."
            raise InventoryError(msg)
        if not isinstance(table.get("locked", False), bool):
            msg = f"{where}: locked is true or false."
            raise InventoryError(msg)
        keys = _strings(table.get("ssh-keys", []), f"{where}: ssh-keys")
        for key in keys:
            if not SSH_KEY_RE.match(key):
                msg = (
                    f"{where}: {key[:40]!r} is not an OpenSSH public key, like"
                    " the line of a .pub file."
                )
                raise InventoryError(msg)
        accounts.append(
            Account(
                table["name"],
                _strings(table.get("roles", []), where),
                _secret(where, table.get("password")),
                table.get("full-name"),
                keys,
                table.get("locked", False),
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
        revive=_strings(document.get("revive", []), f"{name}: revive"),
        status_page=_status_page(name, document.get("status-page")),
        guest_page=_guest_page(name, document.get("guest-page")),
        records=records,
    )


def _guest_page(name: str, value: object) -> str | None:
    """The `guest-page` of a machine file, if it has one.

    :raises InventoryError: on a value that is not an http or https URL.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        msg = f"{name}: guest-page is the http or https URL of a page."
        raise InventoryError(msg)
    return value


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


@dataclass(frozen=True)
class AccountBlock:
    """An account of a machine file and the records of its access, as the
    `inframac account` commands write them."""

    name: str
    """The short name of the account."""

    roles: tuple[str, ...]
    """The account roles, like `guest`."""

    machine_roles: tuple[str, ...]
    """The machine roles of the records of its access: the roles of the machine."""

    full_name: str | None = None
    """The name that the login window shows."""

    ssh_keys: tuple[str, ...] = ()
    """The public keys that log in to the account over SSH."""

    locked: bool = False
    """Whether the account is locked. Its access lists then keep it out."""

    services: tuple[str, ...] = ()
    """The services whose access list lets the account in, like `remote-login`."""

    share: str | None = None
    """The tailnet login that the machine is shared with, for this account."""

    node_keys: tuple[tuple[str, str | None], ...] = ()
    """The node key of each device that Tailnet Lock lets in for this account,
    with the tailnet-lock key of that device, which signs its next node keys."""

    def render(self) -> str:
        """The block, from its opening marker to its closing marker."""
        roles = _toml_array(self.machine_roles)
        lines = [
            BLOCK_BEGIN.format(name=self.name),
            BLOCK_NOTE,
            "[[accounts]]",
            f"name = {_toml_string(self.name)}",
        ]
        if self.full_name:
            lines.append(f"full-name = {_toml_string(self.full_name)}")
        lines.append(f"roles = {_toml_array(self.roles)}")
        if self.ssh_keys:
            lines.append("ssh-keys = [")
            lines.extend(f"  {_toml_string(key)}," for key in self.ssh_keys)
            lines.append("]")
        lines.append(f"locked = {_toml_bool(self.locked)}")
        for service in self.services:
            lines.extend((
                "",
                "[[remote-access-account]]",
                f"service = {_toml_string(service)}",
                f"account = {_toml_string(self.name)}",
                f"allowed = {_toml_bool(not self.locked)}",
                f"roles = {roles}",
            ))
        if self.share:
            lines.extend((
                "",
                "[[tailscale-share]]",
                f"account = {_toml_string(self.name)}",
                f"login = {_toml_string(self.share)}",
                f"roles = {roles}",
            ))
        for node_key, rotation_key in self.node_keys:
            lines.extend((
                "",
                "[[tailnet-lock-node]]",
                f"account = {_toml_string(self.name)}",
                f"node-key = {_toml_string(node_key)}",
            ))
            if rotation_key:
                lines.append(f"rotation-key = {_toml_string(rotation_key)}")
            lines.append(f"roles = {roles}")
        lines.append(BLOCK_END.format(name=self.name))
        return "\n".join(lines) + "\n"


def _toml_string(value: str) -> str:
    """A TOML basic string. JSON escapes are TOML escapes."""
    return json.dumps(value, ensure_ascii=False)


def _toml_array(values: Sequence[str]) -> str:
    """A TOML array of basic strings, on one line."""
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


def _toml_bool(value: bool) -> str:
    return "true" if value else "false"


def block_span(text: str, name: str) -> tuple[int, int] | None:
    """The first and last line of the block of `name` in a machine file.

    :raises InventoryError: on a block that opens and never closes, or that
        appears twice.
    """
    lines = text.splitlines()
    begin, end = BLOCK_BEGIN.format(name=name), BLOCK_END.format(name=name)
    starts = [index for index, line in enumerate(lines) if line.rstrip() == begin]
    if not starts:
        return None
    if len(starts) > 1:
        msg = f"The block of account {name} appears twice."
        raise InventoryError(msg)
    for index in range(starts[0] + 1, len(lines)):
        if lines[index].rstrip() == end:
            return starts[0], index
    msg = f"The block of account {name} opens and never closes: add {end!r}."
    raise InventoryError(msg)


def read_block(text: str, name: str) -> AccountBlock | None:
    """The block of `name` in a machine file, or `None` when it has none.

    :raises InventoryError: on a block that does not read.
    """
    span = block_span(text, name)
    if span is None:
        return None
    lines = text.splitlines()[span[0] : span[1] + 1]
    try:
        document = tomllib.loads("\n".join(lines))
    except tomllib.TOMLDecodeError as ex:
        msg = f"The block of account {name} does not read: {ex}"
        raise InventoryError(msg) from None
    accounts = document.get("accounts", [])
    if len(accounts) != 1 or accounts[0].get("name") != name:
        msg = f"The block of account {name} must hold that one account."
        raise InventoryError(msg)
    account = accounts[0]
    shares = document.get("tailscale-share", [])
    tables = [table for kind in ACCESS_KINDS for table in document.get(kind, ())]
    try:
        return AccountBlock(
            name=name,
            roles=tuple(account.get("roles", ())),
            machine_roles=tuple(tables[0]["roles"]) if tables else (),
            full_name=account.get("full-name"),
            ssh_keys=tuple(account.get("ssh-keys", ())),
            locked=bool(account.get("locked", False)),
            services=tuple(
                str(table["service"])
                for table in document.get("remote-access-account", [])
            ),
            share=str(shares[0]["login"]) if shares else None,
            node_keys=tuple(
                (str(table["node-key"]), table.get("rotation-key"))
                for table in document.get("tailnet-lock-node", [])
            ),
        )
    except KeyError as ex:
        msg = f"The block of account {name} does not read: a table lacks {ex}."
        raise InventoryError(msg) from None


def without_block(text: str, name: str) -> str:
    """The text of a machine file without the block of `name`, nor the blank
    line before it."""
    span = block_span(text, name)
    if span is None:
        return text
    lines = text.splitlines(keepends=True)
    first, last = span
    if first > 0 and not lines[first - 1].strip():
        first -= 1
    return "".join(lines[:first] + lines[last + 1 :])


def hand_written(text: str, name: str) -> list[str]:
    """What a machine file holds for `name` outside its block, as messages.

    :raises InventoryError: on a file that does not read.
    """
    try:
        document = tomllib.loads(without_block(text, name))
    except tomllib.TOMLDecodeError as ex:
        msg = str(ex)
        raise InventoryError(msg) from None
    found = [
        f"an [[accounts]] table named {name}"
        for table in document.get("accounts", [])
        if table.get("name") == name
    ]
    found.extend(
        f"a [[{kind}]] record of {name}"
        for kind in ACCESS_KINDS
        for table in document.get(kind, [])
        if table.get("account") == name
    )
    return found


def with_block(text: str, name: str, block: AccountBlock | None) -> str:
    """The text of a machine file with `block` in place of the block of `name`.

    A new block goes at the end of the file. With `None`, the block goes. The
    rest of the file keeps its text.

    :raises InventoryError: on a block that opens and never closes.
    """
    if block is None:
        return without_block(text, name)
    span = block_span(text, name)
    if span is None:
        base = text if text.endswith("\n") or not text else text + "\n"
        return base + ("\n" if base else "") + block.render()
    lines = text.splitlines(keepends=True)
    return "".join(lines[: span[0]]) + block.render() + "".join(lines[span[1] + 1 :])


def write_block(path: Path, name: str, block: AccountBlock | None) -> None:
    """Put `block` in a machine file, in place of the block of `name`.

    The new file replaces the old one in one rename, with the same mode, once
    it reads as an inventory. See {func}`with_block`.

    :raises InventoryError: when the new file would not load.
    """
    new = with_block(path.read_text(encoding="UTF-8"), name, block)
    parse_machine(path.stem, new, path.parent)
    handle, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".inframac", dir=path.parent
    )
    try:
        with os.fdopen(handle, "w", encoding="UTF-8") as stream:
            stream.write(new)
        shutil.copymode(path, temporary)
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
