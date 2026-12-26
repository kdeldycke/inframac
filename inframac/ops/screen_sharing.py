"""Screen Sharing connection records: a Mac in the connection list of Screen Sharing.

```{code-block} toml
[[screen-sharing-connection]]
address = "orchard-mac.local"
name = "Orchard Mac"
username = "alice"
group = "orchard"
roles = ["owner"]
```

Screen Sharing 7.1, the app of macOS 27.2.1 and 27.3, keeps its connections in
the `connectionsStore` key of its domain, `com.apple.ScreenSharing`: a binary
property list inside a `data` value. The list holds each connection under a
UUID, with its address, its port, its name and the account to sign in with.
Beside it, the same value holds the groups and the data of the past sessions,
like the last connection date. The record adds a connection that the list
lacks, matched by its address and its port, and leaves everything else as the
app wrote it. A listed connection with another name or account takes the name
and the account of the record.

A group of the sidebar keeps the UUIDs of its connections in `members`, under
`connectionGroups`. On macOS 27.2.1, a connection dragged from one group to
another stayed in both. A record with a `group` adds its connection to the
group of that name, and creates the group when the list lacks it. The
connection stays in the other groups that hold it. On macOS 27.2.1, the app
showed a group that the record created while it was closed, at its next start.

The app keeps the data of each session under the UUID of its connection, in
`sessionMetadatas`. On macOS 27.2.1, a connection that never reached its Mac
had `distantPast` as its `lastConnectedDate`: 63,114,076,800 seconds before
2001, a date that `datetime` cannot hold. So the record reads each date as a
{class}`RawDate`, its count of seconds, and writes it back unchanged.

On macOS 27.3, the app listed a connection that the record wrote while it was
closed, at its next start. Until a first session, the list shows such a
connection with no date, and with the icon of a desktop Mac.

The record sets no password: the app asks for it at the first connection, and
keeps it in the keychain when the box to remember it is on. A new connection
takes the *Standard* type of screen sharing, which works on any network.

The app is sandboxed, so a process without full disk access reads its domain
as empty: the record names the `full-disk-access` gate. The app writes its
domain back from memory, so a change waits until it quits. On a Mac where the
app never ran, the domain holds no list yet: the record stays blocked until the
app opens once.

Screen Sharing 7.1 of macOS 27.3.1 offers *Use Shared Clipboard* in its Edit
menu and in its session window. A setup of 2026 turns it off on each Mac where
another tool syncs the clipboards, so that the two do not compete. The setup
also says that Screen Sharing cannot connect to a VNC server that offers only
VeNCrypt with TLS or RSA-AES logins, like wayvnc on Linux, as the app speaks
neither: no test checked it.
"""

from __future__ import annotations

import io
import plistlib
import struct
import uuid
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record, RecordError
from .defaults import DEFAULTS, parse_export, running

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


APP: Final = "Screen Sharing"
"""The process of the app, which writes its domain back from memory."""

BINARY_HEADER: Final = b"bplist00"
"""The first bytes of a binary property list."""

DATE_TOKEN: Final = 0x33
"""The marker of a date in a binary property list, before its 8 bytes."""

DEFAULT_PORT: Final = 5900
"""The port of screen sharing, which a new connection names explicitly."""

DOMAIN: Final = "com.apple.ScreenSharing"
"""The domain of the app, in its container."""

STANDARD_DISPLAY: Final = {"displayType": {"compatibilityMode": {}}}
"""The display configuration of a connection of the *Standard* type."""

STORE_KEY: Final = "connectionsStore"
"""The key of the domain that holds the connections, as a binary property list."""


class RawDate(float):
    """A date of a binary property list, as its count of seconds since 2001-01-01."""

    __slots__ = ()


class _StoreParser(plistlib._BinaryPlistParser):  # ty: ignore[missing-attribute]
    """The binary parser of `plistlib`, which reads each date as a {class}`RawDate`."""

    def _read_object(self, ref: int) -> Any:
        self._fp.seek(self._object_offsets[ref])
        if self._fp.read(1)[0] == DATE_TOKEN:
            return RawDate(struct.unpack(">d", self._fp.read(8))[0])
        return super()._read_object(ref)


class _StoreWriter(plistlib._BinaryPlistWriter):  # ty: ignore[missing-attribute]
    """The binary writer of `plistlib`, which writes each {class}`RawDate` as a date."""

    def _write_object(self, value: Any) -> None:
        if isinstance(value, RawDate):
            self._object_offsets[self._getrefnum(value)] = self._fp.tell()
            self._fp.write(struct.pack(">Bd", DATE_TOKEN, value))
        else:
            super()._write_object(value)


def load_store(data: bytes) -> Any:
    """Decode a binary property list, with each date as a {class}`RawDate`.

    ```{note}
    The public functions of `plistlib` turn a date into a `datetime`, which
    fails on a date before the year 1, like `distantPast`. So the parser and
    the writer extend the private classes of `plistlib`, `_BinaryPlistParser`
    and `_BinaryPlistWriter`, which Python 3.11 to 3.15 share.
    ```

    :raises plistlib.InvalidFileException: when `data` is not a binary property
        list.
    """
    if not data.startswith(BINARY_HEADER):
        raise plistlib.InvalidFileException
    return _StoreParser(dict).parse(io.BytesIO(data))


def dump_store(value: Any) -> bytes:
    """Encode `value` as a binary property list, with sorted keys.

    Each {class}`RawDate` goes back as a date, with the seconds it held.
    """
    buffer = io.BytesIO()
    _StoreWriter(buffer, True, False).write(value)
    return buffer.getvalue()


def connection_address(entry: Any) -> dict[str, Any]:
    """The address part of a connection: its address, port, name and account.

    Screen Sharing 7.1 stores it under `connectionParameters`, `networkAddress`,
    `_0`. An entry of another shape gives an empty dictionary.
    """
    if not isinstance(entry, dict):
        return {}
    parameters = entry.get("connectionParameters")
    network = parameters.get("networkAddress") if isinstance(parameters, dict) else None
    address = network.get("_0") if isinstance(network, dict) else None
    return address if isinstance(address, dict) else {}


@dataclass(frozen=True, kw_only=True)
class ScreenSharingConnectionRecord(Record):
    """A computer in the connection list of Screen Sharing."""

    kind: ClassVar[str] = "screen-sharing-connection"

    address: str
    """The host name or the IP address of the Mac, like `orchard-mac.local`."""

    name: str
    """The name that the list shows."""

    username: str
    """The account to sign in with on that Mac."""

    port: int = DEFAULT_PORT
    """The TCP port of screen sharing on that Mac."""

    group: str | None = None
    """The name of a group of the sidebar, like `orchard`, that lists the connection."""

    gates: tuple[str, ...] = ("full-disk-access",)

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.address or "/" in self.address or ":" in self.address:
            msg = f"address {self.address!r} must be a host name or an IPv4 address."
            raise ValueError(msg)
        if not self.name or not self.username:
            msg = "name and username must not be empty."
            raise ValueError(msg)
        if self.group is not None and (
            not isinstance(self.group, str) or not self.group
        ):
            msg = f"group {self.group!r} must be the name of a group."
            raise ValueError(msg)
        if not 0 < self.port < 65536:
            msg = f"port {self.port} is not a TCP port."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("screen-sharing-connection", self.address.lower(), self.port)

    @property
    def id(self) -> str:
        port = "" if self.port == DEFAULT_PORT else f":{self.port}"
        return f"screen-sharing-connection:{self.address}{port}"

    def _matches(self, entry: Any) -> bool:
        address = connection_address(entry)
        return bool(
            str(address.get("address", "")).lower() == self.address.lower()
            and address.get("port", DEFAULT_PORT) == self.port
        )

    def _entry(self) -> dict[str, Any]:
        """A new connection, in the form that Screen Sharing 7.1 writes."""
        identifier = str(uuid.uuid4()).upper()
        return {
            "connectionParameters": {
                "networkAddress": {
                    "_0": {
                        "address": self.address,
                        "displayConfiguration": deepcopy(STANDARD_DISPLAY),
                        "displayName": self.name,
                        "port": self.port,
                        "username": self.username,
                    }
                }
            },
            "createdFromMigration": False,
            "id": identifier,
            "isManaged": False,
        }

    def _group(self, store: dict[str, Any]) -> dict[str, Any] | None:
        """The group of {attr}`group` in `store`, or `None` when the list lacks it."""
        return next(
            (
                group
                for group in store.get("connectionGroups", {}).values()
                if isinstance(group, dict) and group.get("groupName") == self.group
            ),
            None,
        )

    def _join(self, store: dict[str, Any], connection: str) -> None:
        """Add `connection` to the group of {attr}`group`, created when it is missing.

        A new group takes the form of Screen Sharing 7.1, under its UUID in
        `connectionGroups`.
        """
        group: dict[str, Any] | None = self._group(store)
        if group is None:
            identifier = str(uuid.uuid4()).upper()
            group = {
                "groupName": self.group,
                "id": identifier,
                "isManaged": False,
                "members": [],
            }
            store.setdefault("connectionGroups", {})[identifier] = group
        members = group.setdefault("members", [])
        if connection not in members:
            members.append(connection)

    def _read_store(self, scope: Scope) -> dict[str, Any] | None:
        """The decoded value of {data}`STORE_KEY`, or `None` when the domain lacks it.

        :raises LookupError: when the domain does not read.
        :raises RecordError: when the value does not hold a list of connections.
        """
        result = scope.facts.value(
            ("defaults", scope.account, DOMAIN, False, False),
            lambda: scope.target.run_batch(
                [(DEFAULTS, "export", DOMAIN, "-")], account=scope.run_as
            )[0],
        )
        if not result.ok:
            output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
            msg = f"defaults export {DOMAIN} failed: {output}"
            raise LookupError(msg)
        raw = parse_export(result.stdout).get(STORE_KEY)
        if raw is None:
            return None
        if not isinstance(raw, bytes):
            msg = f"{STORE_KEY} of {DOMAIN} is not a data value."
            raise RecordError(msg)
        try:
            store = load_store(raw)
        except (plistlib.InvalidFileException, ValueError) as ex:
            msg = f"{STORE_KEY} of {DOMAIN} does not decode: {ex}"
            raise RecordError(msg) from None
        if not isinstance(store, dict) or not all(
            isinstance(store.get(key, {}), dict)
            for key in ("connectionDetails", "connectionGroups")
        ):
            msg = f"{STORE_KEY} of {DOMAIN} holds no list of connections."
            raise RecordError(msg)
        return store

    def resolve(self, scope: Scope) -> Outcome:
        account = scope.account or scope.connection_account
        key = ("screen-sharing", account)
        listed = "" if self.group is None else f", in {self.group}"
        desired = f"{self.name}, {self.username}{listed}"
        store = scope.facts.planned.get(key)
        if store is None:
            store = self._read_store(scope)
        if store is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=desired,
                note=f"Open {APP} once: it creates its list of connections.",
            )
        details = store.get("connectionDetails", {})
        match = next(
            (name for name, entry in details.items() if self._matches(entry)), None
        )
        current = "absent"
        if match is not None:
            address = connection_address(details[match])
            current = f"{address.get('displayName', '')}, {address.get('username', '')}"
            group = self._group(store) if self.group is not None else None
            if group is not None and match in group.get("members", ()):
                current += listed
            if current == desired:
                return scope.outcome(self, Status.OK, current=current, desired=desired)
        if running(scope, (APP,)):
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=current,
                desired=desired,
                note=f"Quit {APP}: it writes its connections back from memory.",
            )
        updated = deepcopy(store)
        connections = updated.setdefault("connectionDetails", {})
        if match is None:
            entry = self._entry()
            match = entry["id"]
            connections[match] = entry
        else:
            address = connection_address(connections[match])
            address["displayName"] = self.name
            address["username"] = self.username
        if self.group is not None:
            self._join(updated, match)
        scope.facts.planned[key] = updated
        data = dump_store(updated)
        step = Step(
            (DEFAULTS, "write", DOMAIN, STORE_KEY, "-data", data.hex()),
            account=scope.run_as,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=(step,)
        )
