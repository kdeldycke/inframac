"""Defaults records: one key of a preferences domain.

```{code-block} toml
[[defaults]]
domain = "com.apple.screencapture"
key = "location-screenshot"
value = "~/Downloads"
roles = ["owner"]
macos = ">=27.2.1"
```

The fact of a domain is the output of `defaults export {domain} -`, read for
every domain of a scope in one round trip and compared key by key. A key is
written with the `defaults` type flag of its TOML type, and an array or a table
as a property list. A change of the types of numbers alone deletes the key
first: see {func}`keeps_type`. The type flags take no array or dictionary inside
another: on macOS 27.2.1, `defaults write {domain} {key} -dict {name} -array {item}`
stops with
`Error: Cannot nest composite types (arrays and dictionaries); exiting`.
A string value can name `{home}`, the home folder of the
account on the machine, `{safari-major-version}`, the first number of the
`CFBundleVersion` of Safari there, like `22626`, `{macos-version}`, the version
of macOS there, like
`27.2.1`, and `{guest-page}`, the `guest-page` of the machine file. A `~` stays
as written, for the apps that store it.

With `merge = true`, a table sets only the keys it names: the other keys of the
dictionary in the domain stay as they are, like the keys that Finder and Safari
add to the configuration of a toolbar. An array keeps as many items as the
value, and each of its tables merges the same way, like a tile of the Dock, to
which the Dock adds keys of its own.

A table that merges is written key by key, with `-dict-add`: the write never
names a key the record does not, so it cannot drop one. That matters where an
agent writes the file of the domain on its own, like the menu bar agent that
keeps the position of each icon. A read of the domain can lag its file, and a
write of the whole dictionary would drop what the read missed.

`item` picks one table of an array by some of its keys, and merges the value
into it, like the notification settings of one app among all apps:

```{code-block} toml
[[defaults]]
domain = "org.example.pantry"
key = "Shelves"
item = { name = "Spices" }
value = { full = false }
roles = ["owner"]
```

A record whose `item` matches no table is in sync: it has nothing to set.

With `once = true`, the record sets a key only where the domain holds none, then
leaves it to the app, like the position of an item that the user drags.

With `existing-only = true`, such a record writes an array without the items
that name a file that the machine lacks, like the Dock tile of an app that is not
installed: the Dock of macOS 27.3.1 showed a question mark for such a tile. The
write checks each file, so an app that an earlier record of the run installs
counts.

`seed` holds keys that a merged record adds under `value` where the domain lacks
them, like the dates that an app stamps at each use but needs in a new store. A
key of the seed that the domain lacks is a change. A key that the domain holds
keeps its value, which the record never compares:

```{code-block} toml
[[defaults]]
domain = "org.example.pantry"
key = "Jar"
value = { Label = "Honey" }
merge = true
seed = { Filled = 2026-12-01T12:00:00 }
roles = ["owner"]
```

`encoding` stores the value in a `data` value, for the apps that keep a setting
as a blob: `json` writes its JSON text, and `binary-plist` its binary property
list. In a keyed archive, a `{"CF$UID" = n}` table stands for a UID.

`suffix-of` completes `key` with the suffix that an app adds to the keys of an
account, like its user name: the suffix that at least two of the keys it names
share in the domain. The record is blocked until the app holds such keys.

A `domain` by name is the domain of any host, or the domain of the current host
with `current-host = true`. `CFPreferencesCopyAppValue` searches the domain of
the current host first, so a record of the domain of any host also reads it.
Where that domain holds the key at another value, the record is a change, and
`apply` deletes the key there. On macOS 27.3.1, the Dock stayed in view while
the domain of the current host held `autohide` at `false`, whatever the domain
of any host held.

`domain` can also be the path of a preferences file, which can start with
`{home}`. The domain of a record with `root = true` is such a path, and root
reads and writes it, like the preferences of root itself under `/var/root`.
Another account reads a domain there as empty, so such a domain needs
`root = true`. `defaults` can rewrite the file of a path as `600 root:wheel`,
which the other accounts then cannot read, like the analytics settings in
`/Library/Application Support/CrashReporter/`. So a write as root keeps the
mode, owner and group that the file had.

`value-file` names a property list of `inframac/data/values/` that holds the
value, for a value that TOML cannot hold, like the binary data of a Terminal
profile.

`container` names the bundle ID of a sandboxed app. The key is then read and
written by the path of the app's preferences file inside its container. On
macOS 27.3.1, `defaults` given the domain by name wrote the file of the home
folder while the container did not exist, and the file of the container once it
did. A `container` record must create the container before it. Contacts keeps
its settings in the home folder instead, so its records give the path of that
file.

`closed` names processes that keep the domain in memory and write it back, like
the daemon of a device driver: a change waits until they stop, rather than see
its write undone.
"""

from __future__ import annotations

import json
import logging
import plistlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from typing import Any, ClassVar, Final
from urllib.parse import unquote, urlsplit
from xml.parsers.expat import ExpatError

from click_extra import deep_merge

from ..engine.plan import PROTECTED_PROCESSES, Status, Step
from ..engine.records import Record, RecordError
from .containers import container_ready, preferences_folder

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


DEFAULTS: Final = "/usr/bin/defaults"
"""The `defaults` command of the system."""

GLOBAL_DOMAIN: Final = "NSGlobalDomain"
"""The domain that every app of an account reads."""

INPUT_DOMAINS: Final = frozenset({
    "com.apple.AppleMultitouchTrackpad",
    "com.apple.driver.AppleBluetoothMultitouch.trackpad",
    "com.apple.symbolichotkeys",
})
"""The domains whose keys `activateSettings` gives to the drivers: the built-in
trackpad, a Bluetooth trackpad, and the shortcuts of the Keyboard settings."""

INPUT_KEYS: Final = frozenset({
    "InitialKeyRepeat",
    "KeyRepeat",
    "com.apple.keyboard.fnState",
    "com.apple.mouse.scaling",
    "com.apple.scrollwheel.scaling",
    "com.apple.trackpad.scaling",
})
"""The keys of the global domain that `activateSettings` gives to the drivers."""

MODIFIER_MAPPING: Final = "com.apple.keyboard.modifiermapping."
"""How the name of a key that maps the modifier keys of one keyboard starts, in
the global domain of the current host. `activateSettings` gives it to the driver."""

PGREP: Final = "/usr/bin/pgrep"

PATTERN_CHARACTERS: Final = frozenset("[]()*+?{}|^$\\")
"""The characters that make `pgrep` miss a process whose name holds them: see
{func}`check_closed`."""

KEEP_MODE_SCRIPT: Final = """\
set -eu
file=$1
shift
mode= owners=
if [ -f "$file" ]; then
  mode=$(/usr/bin/stat -f %Lp "$file")
  owners=$(/usr/bin/stat -f %Su:%Sg "$file")
fi
"$@"
if [ -n "$mode" ]; then
  /bin/chmod "$mode" "$file"
  /usr/sbin/chown "$owners" "$file"
fi
"""
"""Run a command that rewrites a file, then give the file back the mode, owner
and group it had. Arguments: the file, then the command. A file that did not
exist keeps the mode the command gave it."""

EXISTING_SCRIPT: Final = """\
set -eu
host=$1 domain=$2 key=$3
shift 3
n=$#
while [ "$n" -gt 0 ]; do
  path=$1 item=$2
  shift 2
  n=$((n - 2))
  if [ -z "$path" ] || [ -e "$path" ]; then
    set -- "$@" "$item"
  fi
done
exec /usr/bin/defaults ${host:+"$host"} write "$domain" "$key" -array "$@"
"""
"""Write an array without the items whose files the machine lacks. After the
`-currentHost` flag or an empty string, the domain and the key, each item comes
as a pair: the path of its file, or an empty string, then its property list."""

HOME_PLACEHOLDER: Final = "{home}"
"""Stands for the home folder of the account in a string value."""

GUEST_PAGE_PLACEHOLDER: Final = "{guest-page}"
"""The landing page of the machine, from the `guest-page` key of its machine file.

A record that names it runs `when = ["guest-page"]`, so that a machine file
without that key skips it.
"""

MACOS_VERSION_PLACEHOLDER: Final = "{macos-version}"
"""Stands for the version of macOS on the machine in a string value."""

SAFARI_INFO: Final = "/Applications/Safari.app/Contents/Info"
"""The domain of the property list of Safari, which `defaults read` takes."""

SAFARI_VERSION_PLACEHOLDER: Final = "{safari-major-version}"
"""Stands for the first number of the `CFBundleVersion` of Safari in a string
value, which Safari calls its major version."""

NOT_IN_XML: Final = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
"""The characters that XML 1.0 forbids, even as character references."""

ENCODINGS: Final = ("binary-plist", "json")
"""How a `data` value can hold the value of a record."""

ROOT_HOME: Final = ("/var/root/", "/private/var/root/")
"""The home folder of root, which only root can enter: as another account,
`defaults export` of a domain there prints an empty domain and exits 0."""

SUFFIX_PLACEHOLDER: Final = "{suffix}"
"""Stands for the suffix of the key in the ID of a record with `suffix-of`."""

VALUE_FILE_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.plist$")
"""The name of a value file: one file of the values folder, no path."""

UID_KEY: Final = "CF$UID"
"""The key of the table that stands for a UID, as the XML form of a keyed
archive writes it."""


class _Absent:
    """The state of a key that the domain does not hold."""

    def __repr__(self) -> str:
        return "absent"


ABSENT: Final = _Absent()
"""A key that the domain does not hold, or that the record deletes."""


def same_value(current: Any, desired: Any, *, typed: bool = True) -> bool:
    """Whether a value read from a domain equals the value of a record.

    The types must match too: `defaults` stores `true` and `1` differently, and
    an app reads them differently. Dates compare in UTC.

    :param typed: with `False`, a number matches an equal number of any type, a
        boolean included, at each depth: the way `defaults write` compares.
    """
    if isinstance(current, dict) and isinstance(desired, dict):
        return current.keys() == desired.keys() and all(
            same_value(current[key], desired[key], typed=typed) for key in current
        )
    if isinstance(current, (list, tuple)) and isinstance(desired, (list, tuple)):
        return len(current) == len(desired) and all(
            same_value(a, b, typed=typed) for a, b in zip(current, desired, strict=True)
        )
    if isinstance(current, datetime) and isinstance(desired, datetime):
        return _utc(current) == _utc(desired)
    # A boolean is an `int`: these are the numbers of a property list.
    numbers = (int, float)
    if not typed and isinstance(current, numbers) and isinstance(desired, numbers):
        return current == desired
    return type(current) is type(desired) and bool(current == desired)


def holds_value(current: Any, desired: Any) -> bool:
    """Whether a value read from a domain holds each key that `desired` names.

    A dictionary nested in `desired` compares the same way, and the keys that
    `desired` does not name are ignored. A list must hold as many items as
    `desired`, each compared the same way, like the tiles of the Dock, to which
    the Dock adds keys of its own. Any other value compares with
    {func}`same_value`.
    """
    if isinstance(current, dict) and isinstance(desired, dict):
        return all(
            key in current and holds_value(current[key], value)
            for key, value in desired.items()
        )
    if isinstance(current, (list, tuple)) and isinstance(desired, (list, tuple)):
        return len(current) == len(desired) and all(
            holds_value(old, new) for old, new in zip(current, desired, strict=True)
        )
    return same_value(current, desired)


def lacking(
    seed: dict[str, Any], current: dict[str, Any], prefix: str = ""
) -> list[str]:
    """The path of each key of `seed` that `current` does not hold, at each depth.

    A path joins the keys of the nested tables with dots, like `Alerts.Issued`.
    Where `current` holds a value that is no table in place of a table of the
    seed, the key counts as held: the write keeps that value.
    """
    paths: list[str] = []
    for key, value in seed.items():
        if key not in current:
            paths.append(prefix + key)
        elif isinstance(value, dict) and isinstance(current[key], dict):
            paths += lacking(value, current[key], f"{prefix}{key}.")
    return paths


def merge_items(current: list[Any], desired: list[Any]) -> list[Any]:
    """Merge each table of `desired` into the item of `current` at its place.

    An array of another length goes whole.
    """
    if len(current) != len(desired):
        return list(desired)
    return [
        deep_merge(old, new) if isinstance(old, dict) and isinstance(new, dict) else new
        for old, new in zip(current, desired, strict=True)
    ]


def _utc(moment: datetime) -> datetime:
    """A date as naive UTC, the way `plistlib` reads one."""
    if moment.tzinfo is None:
        return moment
    return moment.astimezone(UTC).replace(tzinfo=None)


def _expanded(value: Any, placeholders: dict[str, str]) -> Any:
    """`value` with each placeholder of its strings replaced by its text."""
    if isinstance(value, str):
        for placeholder, text in placeholders.items():
            value = value.replace(placeholder, text)
        return value
    if isinstance(value, list):
        return [_expanded(item, placeholders) for item in value]
    if isinstance(value, dict):
        return {key: _expanded(item, placeholders) for key, item in value.items()}
    return value


def _names(value: Any, placeholder: str) -> bool:
    """Whether a string of `value` names `placeholder`."""
    if isinstance(value, str):
        return placeholder in value
    if isinstance(value, list):
        return any(_names(item, placeholder) for item in value)
    if isinstance(value, dict):
        return any(_names(item, placeholder) for item in value.values())
    return False


def running(scope: Scope, names: Sequence[str], *, root: bool = False) -> list[str]:
    """The processes of `names` that the account of `scope` runs, in one round trip.

    `pgrep` lists the processes of every account: `-u` keeps those of the
    account, so the session of another account blocks nothing. A record of the
    system, `root`, counts every process.

    `pgrep` exits with `0` when a process matches and with `1` when none does.
    Any other exit leaves the answer unknown: in a sandbox that hides the
    process list, `pgrep` prints `pgrep: Cannot get process list` and exits
    with `3`, whether the process runs or not (macOS 27.3.1). A record that took
    that for a closed app would write a file that the app then writes over.

    :raises RecordError: when `pgrep` fails or times out.
    """
    account = None if root else scope.run_as
    user = None if root else scope.account or scope.connection_account
    owner = ("-u", user) if user else ()
    results = scope.target.run_batch(
        [(PGREP, "-x", *owner, name) for name in names], account=account
    )
    found = []
    for name, result in zip(names, results, strict=True):
        if result.ok:
            found.append(name)
        elif result.returncode != 1:
            # `run_batch` puts the message of `pgrep` on the standard output.
            lines = f"{result.stdout}{result.stderr}".strip().splitlines()
            if result.timed_out:
                reason = "timed out"
            else:
                reason = lines[-1] if lines else f"exit code {result.returncode}"
            msg = f"pgrep cannot tell whether {name} runs: {reason}."
            raise RecordError(msg)
    return found


def check_closed(names: Sequence[str]) -> None:
    """Refuse a process name of `closed` that `pgrep` reads as a pattern.

    {func}`running` passes each name to `pgrep -x`, which matches the whole name
    as an extended regular expression. On macOS 27.3.1, `pgrep -x` finds no
    `Claude Helper (Renderer)` while one runs: the parentheses group, so the
    pattern matches `Claude Helper Renderer`. A record with such a name would
    never wait for the process. A dot matches any character, itself included,
    so a name like `zoom.us` passes.

    :raises ValueError: on such a name.
    """
    for name in names:
        found = sorted(PATTERN_CHARACTERS.intersection(name))
        if found:
            msg = (
                f"closed {name!r} holds {' '.join(found)}, which pgrep reads as a"
                " pattern: no running process would match it."
            )
            raise ValueError(msg)


def load_value(name: str) -> Any:
    """The value that a property list of `inframac/data/values/` holds.

    :raises ValueError: on a name outside that folder, or a file that does not
        load.
    """
    if not VALUE_FILE_RE.match(name):
        msg = f"value-file {name!r} must name a .plist file of the values folder."
        raise ValueError(msg)
    entry = files("inframac") / "data" / "values" / name
    try:
        return plistlib.loads(entry.read_bytes())
    except (OSError, plistlib.InvalidFileException) as ex:
        msg = f"cannot load the value file {name!r}: {ex}"
        raise ValueError(msg) from None


def _check_type(value: Any) -> None:
    """Refuse a TOML value that a property list cannot hold, like a bare time.

    :raises ValueError: on an unsupported type.
    """
    if isinstance(value, (bool, int, float, str, bytes, datetime)):
        return
    if isinstance(value, list):
        for item in value:
            _check_type(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            _check_type(item)
        return
    msg = f"a property list cannot hold {type(value).__name__} values."
    raise ValueError(msg)


def _to_uids(value: Any) -> Any:
    """`value` with each `{"CF$UID": n}` table as the UID it stands for.

    The objects of an `NSKeyedArchiver` archive point to each other by UID, a
    type that TOML lacks.
    """
    if isinstance(value, dict):
        uid = value.get(UID_KEY)
        if len(value) == 1 and isinstance(uid, int) and not isinstance(uid, bool):
            return plistlib.UID(uid)
        return {key: _to_uids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_uids(item) for item in value]
    return value


def _from_uids(value: Any) -> Any:
    """`value` with each UID as a `{"CF$UID": n}` table, the way records write it."""
    if isinstance(value, plistlib.UID):
        return {UID_KEY: value.data}
    if isinstance(value, dict):
        return {key: _from_uids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_from_uids(item) for item in value]
    return value


def encode(value: Any, encoding: str) -> bytes:
    """The bytes of a `data` value that holds `value` in `encoding`."""
    if encoding == "json":
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        return text.encode("UTF-8")
    return plistlib.dumps(_to_uids(value), fmt=plistlib.FMT_BINARY, sort_keys=False)


def decode(data: bytes, encoding: str) -> Any:
    """The value that a `data` value holds in `encoding`.

    :raises ValueError: when the bytes do not decode.
    """
    if encoding == "json":
        return json.loads(data.decode("UTF-8"))
    return _from_uids(plistlib.loads(data))


def typed_value(value: Any) -> list[str]:
    """The arguments of `defaults write` that set `value`, type flag first."""
    if isinstance(value, bytes):
        return ["-data", value.hex()]
    if isinstance(value, bool):
        return ["-bool", "true" if value else "false"]
    if isinstance(value, int):
        return ["-int", str(value)]
    if isinstance(value, float):
        return ["-float", repr(value)]
    if isinstance(value, str):
        return ["-string", value]
    if isinstance(value, datetime):
        return ["-date", _utc(value).strftime("%Y-%m-%d %H:%M:%S +0000")]
    # An array or a dictionary goes whole, as the XML of its property list.
    return [xml_value(value)]


def xml_value(value: Any) -> str:
    """The XML of the property list of `value`, as `defaults write` takes it."""
    document = plistlib.dumps(value, fmt=plistlib.FMT_XML).decode("UTF-8")
    start = document.index('<plist version="1.0">') + len('<plist version="1.0">')
    end = document.rindex("</plist>")
    return document[start:end].strip()


def file_of(value: Any) -> str:
    """The path of the first `file://` URL that `value` holds at any depth, or an
    empty string."""
    if isinstance(value, str):
        return unquote(urlsplit(value).path) if value.startswith("file://") else ""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return next(filter(None, map(file_of, value)), "")
    return ""


def write_arguments(current: Any, written: Any, merge: bool) -> list[str]:
    """The value arguments of the `defaults write` that sets `written`.

    A table of a merged record goes key by key, with `-dict-add`: the command
    adds each key to the dictionary on its own, and never rewrites a key the
    record does not name. A value that is no table, or that replaces one, goes
    whole.
    """
    if not (merge and isinstance(written, dict)) or not (
        current is ABSENT or isinstance(current, dict)
    ):
        return typed_value(written)
    pending = written
    if isinstance(current, dict):
        pending = {
            key: value
            for key, value in written.items()
            if key not in current or not holds_value(current[key], value)
        }
    if not pending:
        # An empty table where the domain holds no key: `-dict-add` takes no
        # pair, so the empty dictionary goes whole.
        return typed_value(written)
    arguments: list[str] = ["-dict-add"]
    for key, value in pending.items():
        arguments += [key, *typed_value(value)]
    return arguments


def keeps_type(current: Any, written: Any) -> bool:
    """Whether `defaults write` of `written` would leave a type of `current`.

    On macOS 27.3.1, `defaults write` of a value that equals the one of the domain
    changed nothing, where an equal number of another type counts as equal:
    `-float 52.0` over the integer 52 left the integer, and `-bool true` over the
    integer 1 left the integer. A number inside a dictionary or an array stayed
    too, unless the write changed another value of it. So a change of types alone
    deletes the key, then writes the whole value.
    """
    return same_value(current, written, typed=False) and not same_value(
        current, written
    )


def show(value: Any) -> str:
    """A short form of a value, for the report."""
    if value is ABSENT:
        return "(absent)"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, bytes):
        return f"({len(value)} bytes of data)"
    if isinstance(value, (list, dict)):
        text = json.dumps(value, default=str, ensure_ascii=False)
    else:
        text = str(value)
    return text if len(text) <= 60 else text[:59] + "…"


def parse_export(output: str) -> dict[str, Any]:
    """The domain that `defaults export` printed.

    macOS stores some strings with control characters, like the map ID of the
    time zone city in `/Library/Preferences/.GlobalPreferences`, and `defaults
    export` prints them as they are, which XML forbids. Each such character
    reads as U+FFFD, so that the other keys of the domain still compare.

    :raises ValueError: when the output holds no property list, or one that does
        not parse.
    """
    start = output.find("<?xml")
    if start < 0:
        msg = f"defaults export printed no property list: {output.strip()[:200]}"
        raise ValueError(msg)
    document = NOT_IN_XML.sub("\ufffd", output[start:])
    try:
        domain = plistlib.loads(document.encode("UTF-8"))
    except ExpatError as ex:
        msg = f"defaults export printed a property list that does not parse: {ex}."
        raise ValueError(msg) from None
    if not isinstance(domain, dict):
        msg = "defaults export printed a property list that is not a dictionary."
        raise TypeError(msg)
    return domain


@dataclass(frozen=True, kw_only=True)
class DefaultsRecord(Record):
    """One key of a preferences domain."""

    kind: ClassVar[str] = "defaults"

    domain: str
    """The domain, like `com.apple.finder` or `NSGlobalDomain`, or the path of a
    preferences file, which can start with `{home}`."""

    key: str
    """The key in the domain."""

    value: Any = None
    """The value of the key. Leave it out with `absent`."""

    value_file: str | None = None
    """A property list of `inframac/data/values/` that holds the value, in place
    of `value`: for a value that TOML cannot hold, like the data of a profile."""

    absent: bool = False
    """Delete the key instead of setting it."""

    merge: bool = False
    """Compare and write only the keys of `value`, a table or an array.

    The keys of the dictionary that `value` does not name keep the value that
    the domain holds. A nested table merges the same way. An array keeps as many
    items as `value`, and each of its tables merges the same way.
    """

    item: dict[str, Any] | None = None
    """The keys that pick one table of the array that `key` holds, like the
    bundle ID of an app. The record merges `value` into that table, and is in
    sync when no table matches: it has nothing to set."""

    once: bool = False
    """Set the value only where the domain holds none, then leave it to the app.

    A key that the domain holds is in sync, whatever its value, like the
    position of an item that the user drags. With `merge`, each key of the table
    counts on its own.
    """

    seed: dict[str, Any] | None = None
    """Keys that the write adds under `value` where the domain lacks them, in
    each nested table too, like the dates that an app stamps at each use. A key
    of `value` wins over the seed.

    The record never compares the value of a key of the seed. A key that the
    domain lacks is a change, so a later run adds it to a table that an earlier
    write left without it.

    Two merged records of the same key, like the icon view and the list view of
    `StandardViewSettings` in `com.apple.finder`, each fill their own table, in
    any order: the second write reads the first one as the domain."""

    existing_only: bool = False
    """Leave out of the array `value` each item that names a file that the
    machine lacks, in a `file://` URL, when the record writes the key.

    Only with `once`: a later run would compare the whole array of the record
    with the one that the machine holds."""

    encoding: str | None = None
    """Store `value` in a `data` value: `json` writes its JSON text, and
    `binary-plist` its binary property list."""

    suffix_of: tuple[str, ...] = ()
    """Keys whose names end with a suffix that the app adds, like the user name
    of an account. The record sets `key` followed by each suffix that at least
    two of these keys share in the domain."""

    current_host: bool = False
    """Use the domain of the current host, like `defaults -currentHost`."""

    container: str | None = None
    """The bundle ID of the sandboxed app whose container holds the domain."""

    restart: tuple[str, ...] = ()
    """Processes to restart after a change, so that they read it, like `Dock`."""

    closed: tuple[str, ...] = ()
    """Processes that write the domain back from memory: a change waits until they
    stop."""

    def __post_init__(self) -> None:
        super().__post_init__()
        check_closed(self.closed)
        if self.value_file is not None:
            if self.value is not None:
                msg = "value-file replaces value: give one of them."
                raise ValueError(msg)
            object.__setattr__(self, "value", load_value(self.value_file))
        if self.absent == (self.value is not None):
            msg = "a defaults record sets either value or absent = true."
            raise ValueError(msg)
        if self.value is not None:
            _check_type(self.value)
        if self.merge and not isinstance(self.value, (dict, list)):
            msg = "merge = true needs a table or an array as value."
            raise ValueError(msg)
        if self.item is not None and (
            not isinstance(self.item, dict)
            or not self.item
            or not isinstance(self.value, dict)
            or self.encoding is not None
        ):
            msg = "item needs a table of keys, and a table as value to merge."
            raise ValueError(msg)
        if self.encoding is not None and self.encoding not in ENCODINGS:
            msg = f"encoding {self.encoding!r} is not one of {', '.join(ENCODINGS)}."
            raise ValueError(msg)
        if self.encoding is not None and (self.absent or self.merge):
            msg = "encoding needs a value, and does not merge."
            raise ValueError(msg)
        if self.once and self.absent:
            msg = "once = true needs a value to set."
            raise ValueError(msg)
        if self.existing_only and not (
            self.once and self.encoding is None and isinstance(self.value, list)
        ):
            msg = "existing-only needs once = true and an array as value."
            raise ValueError(msg)
        if self.seed is not None:
            if not (
                self.merge
                and isinstance(self.value, dict)
                and isinstance(self.seed, dict)
                and self.item is None
            ):
                msg = "seed needs merge = true, a table as value and a table as seed."
                raise ValueError(msg)
            _check_type(self.seed)
        if len(self.suffix_of) == 1:
            msg = "suffix-of needs at least two keys, which share the suffix."
            raise ValueError(msg)
        if self.root and not self.domain.startswith("/"):
            msg = (
                "root = true needs the path of the file as domain, like"
                " /Library/Preferences/com.apple.loginwindow: as root, a domain"
                " name is a domain of root."
            )
            raise ValueError(msg)
        if self.domain.startswith(ROOT_HOME) and not self.root:
            msg = (
                "a domain in the home folder of root needs root = true: another"
                " account reads it as empty, so each key would read as absent."
            )
            raise ValueError(msg)
        if HOME_PLACEHOLDER in self.domain and (
            self.container or not self.domain.startswith(HOME_PLACEHOLDER)
        ):
            msg = f"{HOME_PLACEHOLDER} can only start a domain outside a container."
            raise ValueError(msg)
        protected = sorted(set(self.restart) & PROTECTED_PROCESSES)
        if protected:
            msg = f"cannot restart {', '.join(protected)}: it can carry the run."
            raise ValueError(msg)

    @property
    def key_name(self) -> str:
        """The key, followed by `{suffix}` when `suffix_of` completes it."""
        return self.key + SUFFIX_PLACEHOLDER if self.suffix_of else self.key

    @property
    def is_input(self) -> bool:
        """Whether the drivers of the keyboard, the mouse or the trackpad take the
        key, at a login or from {func}`inframac.engine.run.activate_settings`."""
        if self.root or self.container:
            return False
        if self.current_host:
            return self.domain == GLOBAL_DOMAIN and self.key.startswith(
                MODIFIER_MAPPING
            )
        return self.domain in INPUT_DOMAINS or (
            self.domain == GLOBAL_DOMAIN and self.key in INPUT_KEYS
        )

    @property
    def identity(self) -> tuple[Any, ...]:
        return (
            "defaults",
            self.container,
            self.domain,
            self.current_host,
            self.key_name,
            json.dumps(self.item, sort_keys=True) if self.item else None,
        )

    @property
    def identities(self) -> tuple[tuple[Any, ...], ...]:
        """The key, or each part of the key that the record writes.

        Two merged records can share a key when their tables name different
        keys, like the icon view and the list view of `StandardViewSettings` in
        `com.apple.finder`: each record names the keys of its table. A record
        with `item` names the table of the array that it picks. A record of the
        whole key conflicts with each of them.
        """
        base = (
            "defaults",
            self.container,
            self.domain,
            self.current_host,
            self.key_name,
        )
        if self.item:
            return ((*base, "item", json.dumps(self.item, sort_keys=True)),)
        if self.merge and not self.encoding and isinstance(self.value, dict):
            seeded = [name for name in self.seed or {} if name not in self.value]
            names = [*self.value, *seeded]
            if names:
                return tuple((*base, "key", name) for name in names)
        return (base,)

    @property
    def id(self) -> str:
        host = "@current-host" if self.current_host else ""
        where = f"{self.container}/" if self.container else ""
        picked = (
            "[" + ",".join(f"{key}={value}" for key, value in self.item.items()) + "]"
            if self.item
            else ""
        )
        return f"defaults:{where}{self.domain}{host}:{self.key_name}{picked}"

    def address(self, scope: Scope) -> str:
        """The domain as `defaults` takes it: a name, or a path."""
        if self.container:
            return f"{preferences_folder(scope.home, self.container)}/{self.domain}"
        if self.domain.startswith(HOME_PLACEHOLDER):
            return scope.home + self.domain[len(HOME_PLACEHOLDER) :]
        return self.domain

    @property
    def checks_current_host(self) -> bool:
        """Whether the record also reads the domain of the current host, for a
        key that hides its value: a record of a domain of any host, by name."""
        return not (
            self.current_host
            or self.root
            or self.container
            or self.domain.startswith(("/", HOME_PLACEHOLDER))
        )

    @staticmethod
    def _export_argv(address: str, current_host: bool) -> tuple[str, ...]:
        host = ("-currentHost",) if current_host else ()
        return (DEFAULTS, *host, "export", address, "-")

    def _fact_key(
        self, scope: Scope, address: str, current_host: bool
    ) -> tuple[Any, ...]:
        return ("defaults", scope.account, address, current_host, self.root)

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Export each domain of `records` once, in one round trip per account.

        The records that write as root read as root, like file records: another
        account cannot read the preferences of root.
        """
        for root in (False, True):
            wanted: dict[tuple[Any, ...], tuple[str, ...]] = {}
            for record in records:
                assert isinstance(record, DefaultsRecord)
                if record.root is not root:
                    continue
                try:
                    address = record.address(scope)
                except LookupError:
                    # resolve() reports the missing account.
                    continue
                hosts = (record.current_host,)
                if record.checks_current_host:
                    hosts = (False, True)
                for current_host in hosts:
                    fact_key = record._fact_key(scope, address, current_host)
                    if not scope.facts.known(fact_key):
                        wanted[fact_key] = record._export_argv(address, current_host)
            if not wanted:
                continue
            results = scope.target.run_batch(
                list(wanted.values()),
                root=root,
                account=None if root else scope.run_as,
            )
            for fact_key, result in zip(wanted, results, strict=True):
                scope.facts.store(fact_key, result)

    def read_domain(
        self, scope: Scope, address: str, current_host: bool | None = None
    ) -> dict[str, Any]:
        """The domain at `address`, from the cache that {meth}`prefetch` fills.

        :param current_host: read the domain of the current host, or of any
            host. `None` reads the domain of the record.
        """
        host = self.current_host if current_host is None else current_host
        fact_key = self._fact_key(scope, address, host)
        result = scope.facts.value(
            fact_key,
            lambda: scope.target.run_batch(
                [self._export_argv(address, host)],
                root=self.root,
                account=None if self.root else scope.run_as,
            )[0],
        )
        if not result.ok:
            # The standard error holds the refusal of sudo, for a domain of root.
            output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
            msg = f"defaults export {address} failed: {output}"
            raise LookupError(msg)
        return parse_export(result.stdout)

    def resolve(self, scope: Scope) -> Outcome:
        if self.container and not container_ready(scope, self.container):
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"No container for {self.container}: a container record must"
                " create it first.",
            )
        address = self.address(scope)
        fact_key = self._fact_key(scope, address, self.current_host)
        host_key = self._fact_key(scope, address, True)
        placeholders = {HOME_PLACEHOLDER: scope.home}
        if _names(self.value, MACOS_VERSION_PLACEHOLDER):
            version = scope.facts.basics().get("macos-version")
            if not version:
                return scope.outcome(
                    self, Status.ERROR, note="sw_vers did not tell the macOS version."
                )
            placeholders[MACOS_VERSION_PLACEHOLDER] = version
        if _names(self.value, SAFARI_VERSION_PLACEHOLDER):
            read = (DEFAULTS, "read", SAFARI_INFO, "CFBundleVersion")
            result = scope.facts.value(
                ("safari-version",), lambda: scope.target.run(read)
            )
            major = result.stdout.strip().split(".")[0] if result.ok else ""
            if not major:
                return scope.outcome(
                    self, Status.ERROR, note="Safari holds no CFBundleVersion."
                )
            placeholders[SAFARI_VERSION_PLACEHOLDER] = major
        if _names(self.value, GUEST_PAGE_PLACEHOLDER):
            page = scope.inventory.guest_page if scope.inventory else None
            if not page:
                return scope.outcome(
                    self, Status.ERROR, note="The machine file sets no `guest-page`."
                )
            placeholders[GUEST_PAGE_PLACEHOLDER] = page
        desired = ABSENT if self.absent else _expanded(self.value, placeholders)
        domain: dict[str, Any] = {}
        hiding: dict[str, Any] = {}
        # A container that comes from a change planned before this record holds
        # an empty domain until that change runs.
        if not self.container or container_ready(scope, self.container, planned=False):
            try:
                domain = self.read_domain(scope, address)
                if self.checks_current_host:
                    hiding = self.read_domain(scope, address, current_host=True)
            except (TypeError, ValueError) as ex:
                return scope.outcome(self, Status.ERROR, note=str(ex))
        keys = self.keys_in(domain)
        if not keys:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"No keys of {self.domain} share a suffix after"
                f" {', '.join(self.suffix_of)}: sign in to the app first.",
            )
        host = ("-currentHost",) if self.current_host else ()
        account = None if self.root else scope.run_as
        keep_mode: tuple[str, ...] = ()
        if self.root:
            plist = address if address.endswith(".plist") else f"{address}.plist"
            keep_mode = ("/bin/sh", "-c", KEEP_MODE_SCRIPT, "inframac", plist)
        shown: list[str] = []
        notes: list[str] = []
        steps: list[Step] = []
        changes: dict[tuple[Any, ...], Any] = {}
        for key in keys:
            planned = scope.facts.planned.get((*fact_key, key), None)
            current = planned if planned is not None else domain.get(key, ABSENT)
            in_sync, written, part = self.compare(current, desired)
            if self.checks_current_host:
                planned = scope.facts.planned.get((*host_key, key), None)
                held = planned if planned is not None else hiding.get(key, ABSENT)
                held_in_sync, _, held_part = self.compare(held, desired)
                if held is not ABSENT and not held_in_sync:
                    # Apps read the value of the current host: the report shows it.
                    part = held_part
                    notes.append(
                        f"The domain of the current host holds {key} at"
                        f" {show(held_part)}, which apps read first: the change"
                        " deletes it there."
                    )
                    changes[(*host_key, key)] = ABSENT
                    steps.append(
                        Step(
                            (DEFAULTS, "-currentHost", "delete", address, key),
                            account=account,
                        )
                    )
            shown.append(show(part))
            if in_sync:
                continue
            if self.seed is not None and isinstance(current, dict):
                paths = lacking(self.seed, current)
                if paths:
                    notes.append(
                        f"The seed adds {show(', '.join(paths))}, which {key} lacks."
                    )
            changes[(*fact_key, key)] = written
            commands: list[tuple[str, ...]] = []
            retyped = keeps_type(current, written)
            if written is ABSENT or retyped:
                commands.append((DEFAULTS, *host, "delete", address, key))
            if self.existing_only:
                commands.append((
                    "/bin/sh",
                    "-c",
                    EXISTING_SCRIPT,
                    "inframac",
                    host[0] if host else "",
                    address,
                    key,
                    *(
                        part
                        for item in written
                        for part in (file_of(item), xml_value(item))
                    ),
                ))
            elif written is not ABSENT:
                commands.append((
                    DEFAULTS,
                    *host,
                    "write",
                    address,
                    key,
                    # A key that the step deletes takes the whole value again.
                    *write_arguments(
                        ABSENT if retyped else current, written, self.merge
                    ),
                ))
            steps.extend(
                Step((*keep_mode, *argv), root=self.root, account=account)
                for argv in commands
            )
        current_text = ", ".join(dict.fromkeys(shown))
        if not steps:
            return scope.outcome(
                self, Status.OK, current=current_text, desired=show(desired)
            )
        names = running(scope, self.closed, root=self.root) if self.closed else []
        if names:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=current_text,
                desired=show(desired),
                note=" ".join([
                    f"Stop {', '.join(names)}: it writes {address} back itself.",
                    *notes,
                ]),
            )
        scope.facts.planned.update(changes)
        logging.debug(
            f"{scope.machine}: {self.id} plans {current_text} -> {show(desired)}."
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current_text,
            desired=show(desired),
            note=" ".join(notes),
            steps=tuple(steps),
            restart=self.restart,
        )

    def keys_in(self, domain: dict[str, Any]) -> list[str]:
        """The keys the record sets: `key`, completed by each suffix of an account.

        A suffix counts when at least two keys of `suffix_of` end with it, so a
        longer key that only starts like one of them passes for no account.
        """
        if not self.suffix_of:
            return [self.key]
        counts: dict[str, int] = {}
        for name in domain:
            for prefix in self.suffix_of:
                if name.startswith(prefix) and len(name) > len(prefix):
                    suffix = name[len(prefix) :]
                    counts[suffix] = counts.get(suffix, 0) + 1
        return [
            self.key + suffix for suffix, count in sorted(counts.items()) if count >= 2
        ]

    def compare(self, current: Any, desired: Any) -> tuple[bool, Any, Any]:
        """Compare one key with the record.

        :return: whether the key holds the record, the value to write when it
            does not, and the part of `current` that the report shows.
        """
        if desired is ABSENT:
            return current is ABSENT, ABSENT, current
        if self.item is not None:
            return self._compare_item(current, desired)
        if current is ABSENT:
            if self.seed is not None:
                desired = deep_merge(self.seed, desired)
            written = encode(desired, self.encoding) if self.encoding else desired
            return False, written, current
        if self.once and not self.merge:
            return True, current, current
        if self.encoding:
            written = encode(desired, self.encoding)
            if not isinstance(current, bytes):
                return False, written, current
            try:
                decoded = decode(current, self.encoding)
            except ValueError:
                return False, written, current
            return same_value(decoded, desired), written, decoded
        if self.merge and isinstance(current, dict) and isinstance(desired, dict):
            # The write keeps the keys that the record does not name, and the
            # report shows only the keys that it names. The seed goes under the
            # keys of the domain, so it fills only the keys that the domain lacks,
            # and each key of the seed that the domain lacks is a change.
            part = {key: current[key] for key in desired if key in current}
            base = current if self.seed is None else deep_merge(self.seed, current)
            seeded = self.seed is None or not lacking(self.seed, current)
            if self.once:
                missing = {
                    key: value for key, value in desired.items() if key not in current
                }
                return seeded and not missing, deep_merge(base, missing), part
            held = holds_value(current, desired)
            return seeded and held, deep_merge(base, desired), part
        if self.merge and isinstance(current, list) and isinstance(desired, list):
            if self.once:
                return True, current, current
            return holds_value(current, desired), merge_items(current, desired), current
        return same_value(current, desired), desired, current

    def _compare_item(self, current: Any, desired: Any) -> tuple[bool, Any, Any]:
        """Compare the table of the array `current` that `item` picks."""
        assert self.item is not None
        if isinstance(current, list):
            for index, table in enumerate(current):
                if isinstance(table, dict) and holds_value(table, self.item):
                    part = {key: table[key] for key in desired if key in table}
                    written = [
                        *current[:index],
                        deep_merge(table, desired),
                        *current[index + 1 :],
                    ]
                    return holds_value(table, desired), written, part
        return True, current, ABSENT
