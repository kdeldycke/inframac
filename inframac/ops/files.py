"""File records: the content, mode and owner of a file, or the mode of a folder.

```{code-block} toml
[[file]]
path = "/etc/sudoers.d/agent"
content = "{account} ALL=(ALL) NOPASSWD: ALL\\n"
mode = "440"
owner = "root"
group = "wheel"
validate = ["/usr/sbin/visudo", "-c", "-q", "-f", "{path}"]
root = true
roles = ["server"]
```

The fact of a file is its type, mode, owner and group from `stat`, and its
content, read in one round trip for every file of a scope. A change writes the
content to a temporary file in the same folder, sets its mode and owner, runs
the `validate` command on it, then renames it over the file. A failed check
leaves the file as it was, and no reader ever sees half a file. A folder that
the machine lacks is created first, by the account that writes the file.

On macOS 27.3.1, that rename fails over a file with the `uchg` flag, also for
the owner of the file: `mv` printed `Operation not permitted` and exited with
1, and an append to the file failed the same way. After `chflags nouchg`, the
rename worked. A setup engine of September 2026 can set that flag on each
dotfile that it installs, so a `file` record that writes such a dotfile fails
until `chflags nouchg` clears the flag.

On macOS 27.3.1, no group is named `root`: the group of ID 0 is `wheel`. On a
Mac under that version, each account had `staff`, ID 20, as its primary group,
and no group of its own name.

On macOS 27.3.1, the manual pages of `open(2)` and `mkdir(2)` say that a new
file or folder takes the group of the folder that holds it. In
`/Library/Application Support`, which belongs to `root:admin`, a file or a
folder that root creates belongs to the group `admin`, unless a record names
its `group`. A `launchd` tool of November 2026 gives the program that its
daemons run from there the mode 755 for that reason: a mode that the group can
write would let each administrator change a program that runs as root.

`path` can name `{home}`, the home folder of the account, and `content` can name
`{home}` and `{account}`, the account itself. In `validate`, `{path}` stands for
the temporary file. A record without `content` sets only the mode and the owner
of a file or a folder. In a machine file of the inventory, `source` takes the
content from a file of the controller: see {mod}`inframac.inventory`.

The engine refuses a path that is not absolute, that holds `..`, or that is the
root folder, and it never writes through a symbolic link.

With `once = true`, a record writes the file only where the path holds none,
then leaves it to the app, like the bookmarks of Safari, which Safari rewrites
with its own keys. `closed` names the processes that write the file themselves:
a change waits until they stop.

A `json` record sets keys of a JSON file, and keeps the others as the app wrote
them, like the onboarding keys of `~/.claude.json`. An app that writes the
whole file when it quits would undo the change: the record waits until the
processes that its `closed` names stop. Two records can set other keys of one
file, even inside one object, like a machine file that adds a key next to the
keys of a record of the package. Two records that set the same key conflict. A
record reads a file through a symbolic link, like a file of a dotfiles
checkout, but writes none: the rename of its write would replace the link with
a copy. A link whose file holds the values is in sync, and a change is an error.

```{code-block} toml
[[json]]
path = "{home}/.claude.json"
closed = ["claude"]
roles = ["owner"]

[json.values]
hasCompletedOnboarding = true
```
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass
from secrets import token_hex
from typing import Any, ClassVar, Final

from click_extra import deep_merge

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..transport.base import check_argv
from .defaults import check_closed, holds_value, running, show

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


CAT: Final = "/bin/cat"
CHMOD: Final = "/bin/chmod"
CHOWN: Final = "/usr/sbin/chown"
STAT: Final = "/usr/bin/stat"

STAT_FORMAT: Final = "%HT|%Lp|%Su|%Sg"
"""The type, the permission bits in octal, the owner and the group of a path."""

ACCOUNT_PLACEHOLDER: Final = "{account}"
"""Stands for the account of the record in a content."""

HOME_PLACEHOLDER: Final = "{home}"
"""Stands for the home folder of the account in a path or a content."""

PATH_PLACEHOLDER: Final = "{path}"
"""Stands for the temporary file in the `validate` command."""

WRITE_SCRIPT: Final = """\
set -eu
tmp=$1 path=$2 mode=$3 owners=$4
shift 4
folder=${tmp%/*}
if [ -n "$folder" ]; then /bin/mkdir -p "$folder"; fi
trap '/bin/rm -f "$tmp"' EXIT
set -C
/bin/cat > "$tmp"
set +C
/bin/chmod "$mode" "$tmp"
if [ -n "$owners" ]; then /usr/sbin/chown "$owners" "$tmp"; fi
if [ "$#" -gt 0 ]; then "$@"; fi
/bin/mv -f "$tmp" "$path"
trap - EXIT
"""
"""Write stdin to a new temporary file, set its mode and owner, check it, then
rename it over the file. A missing folder comes first, owned by the account
that writes, like `~/.local/bin` in a new account. Arguments: the temporary
file, the file, the mode, the owner and group as `chown` takes them, then the
command that checks the temporary file."""

MODE_RE: Final = re.compile(r"^[0-7]{3,4}$")


@dataclass(frozen=True)
class FileState:
    """What `stat` and `cat` read of a path."""

    kind: str
    """The type of the path, like `Regular File`, `Directory` or `Symbolic Link`."""

    mode: str
    owner: str
    group: str
    content: str | None = None

    def show(self) -> str:
        """A short form of the state, for the report."""
        lines = (
            "" if self.content is None else f", {len(self.content.splitlines())} lines"
        )
        return f"{self.mode} {self.owner}:{self.group}{lines}"


ABSENT: Final = "absent"
"""The state of a path that does not exist."""

MISSING: Final = "No such file or directory"
"""What `stat` prints for a path that does not exist."""


@dataclass(frozen=True)
class ReadError:
    """A path whose state did not read, like a file of root when `sudo` refuses.

    A batch whose `sudo` refuses runs no command, so each `stat` fails: only the
    answer of `stat` itself tells a missing path.
    """

    message: str
    """Why the read failed, like `sudo: a password is required`."""


def _fact_key(scope: Scope, path: str) -> tuple[Any, ...]:
    return ("file", scope.account, path)


def _parse_stat(output: str) -> tuple[str, str, str, str] | None:
    parts = output.strip().split("|")
    if len(parts) != 4:
        return None
    kind, mode, owner, group = parts
    return kind, mode, owner, group


def _read_states(scope: Scope, records: Sequence[FileRecord]) -> None:
    """Read the state of the paths of `records` in one round trip per account.

    The records that write as root read as root, since a file like a `sudo` rule
    is not readable by the account of the connection.
    """
    for root in (False, True):
        group = [record for record in records if record.root is root]
        if not group:
            continue
        commands: list[tuple[str, ...]] = []
        for record in group:
            path = record.expanded_path(scope)
            commands.extend(((STAT, "-f", STAT_FORMAT, path), (CAT, path)))
        results = scope.target.run_batch(
            commands, root=root, account=None if root else scope.run_as
        )
        for index, record in enumerate(group):
            stat, cat = results[2 * index], results[2 * index + 1]
            path = record.expanded_path(scope)
            state: FileState | ReadError | str
            if not stat.ok:
                if MISSING in stat.stdout or MISSING in stat.stderr:
                    state = ABSENT
                else:
                    lines = (stat.stderr or stat.stdout).strip().splitlines()
                    state = ReadError(lines[-1] if lines else "no answer")
            elif (parsed := _parse_stat(stat.stdout)) is None:
                state = ABSENT
            else:
                kind, mode, owner, group_name = parsed
                content = cat.stdout if cat.ok and kind == "Regular File" else None
                state = FileState(kind, mode, owner, group_name, content)
            scope.facts.store(_fact_key(scope, path), state)


@dataclass(frozen=True, kw_only=True)
class FileRecord(Record):
    """The content, mode and owner of a file, or the mode of a folder."""

    kind: ClassVar[str] = "file"

    path: str
    """The absolute path of the file or folder. It can start with `{home}`."""

    content: str | None = None
    """The text of the file. Leave it out to set only the mode and the owner."""

    mode: str | None = None
    """The permission bits in octal, like `644`."""

    owner: str | None = None
    """The account that owns the file."""

    group: str | None = None
    """The group of the file."""

    validate: tuple[str, ...] = ()
    """A command that checks the new file before it replaces the old one, with
    `{path}` for the new file, like `visudo -c -f {path}`."""

    once: bool = False
    """Write the file only where the path holds none, then leave it to the app.

    A file that exists is in sync, whatever its content, mode and owner.
    """

    closed: tuple[str, ...] = ()
    """Processes that write the file themselves: a change waits until they
    stop."""

    def __post_init__(self) -> None:
        super().__post_init__()
        check_closed(self.closed)
        if self.once and self.content is None:
            msg = "once = true needs a content to write."
            raise ValueError(msg)
        path = self.path.replace(HOME_PLACEHOLDER, "/home", 1)
        parts = path.split("/")
        if not path.startswith("/") or ".." in parts or path.rstrip("/") == "":
            msg = f"refuses the path {self.path!r}: give an absolute path, not /."
            raise ValueError(msg)
        if HOME_PLACEHOLDER in self.path and not self.path.startswith(HOME_PLACEHOLDER):
            msg = f"{HOME_PLACEHOLDER} can only start a path."
            raise ValueError(msg)
        if self.mode is not None and not MODE_RE.match(self.mode):
            msg = f"mode {self.mode!r} must be 3 or 4 octal digits, like '644'."
            raise ValueError(msg)
        if self.content is None and self.validate:
            msg = "validate needs a content to check."
            raise ValueError(msg)
        if self.content is None and not (self.mode or self.owner or self.group):
            msg = "a file record sets a content, a mode, an owner or a group."
            raise ValueError(msg)
        if self.validate:
            check_argv(self.validate)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("file", self.path)

    @property
    def id(self) -> str:
        return f"file:{self.path}"

    def expanded_path(self, scope: Scope) -> str:
        """The path, with `{home}` replaced by the home folder of the account."""
        if self.path.startswith(HOME_PLACEHOLDER):
            return scope.home + self.path[len(HOME_PLACEHOLDER) :]
        return self.path

    def expanded_content(self, scope: Scope) -> str | None:
        """The content, with its placeholders replaced."""
        if self.content is None:
            return None
        account = scope.account or scope.connection_account or ""
        content = self.content.replace(ACCOUNT_PLACEHOLDER, account)
        if HOME_PLACEHOLDER in content:
            content = content.replace(HOME_PLACEHOLDER, scope.home)
        return content

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every path of `records` in one round trip per account."""
        _read_states(
            scope, [record for record in records if isinstance(record, FileRecord)]
        )

    def _state(self, scope: Scope, path: str) -> FileState | ReadError | str:
        key = _fact_key(scope, path)
        if not scope.facts.known(key):
            _read_states(scope, [self])
        return scope.facts.value(key, lambda: ABSENT)

    def _desired(self, current: FileState | str, content: str | None) -> FileState:
        """The state the record leaves, with the current values it does not set."""
        base = current if isinstance(current, FileState) else None
        return FileState(
            kind=base.kind if base else "Regular File",
            mode=self.mode or (base.mode if base else "644"),
            owner=self.owner or (base.owner if base else ""),
            group=self.group or (base.group if base else ""),
            content=content
            if content is not None
            else (base.content if base else None),
        )

    def resolve(self, scope: Scope) -> Outcome:
        path = self.expanded_path(scope)
        planned = scope.facts.planned.get(_fact_key(scope, path))
        current = planned if planned is not None else self._state(scope, path)
        if isinstance(current, ReadError):
            return scope.outcome(
                self, Status.ERROR, note=f"{path} did not read: {current.message}"
            )
        content = self.expanded_content(scope)
        if isinstance(current, FileState) and current.kind == "Symbolic Link":
            return scope.outcome(
                self,
                Status.ERROR,
                note=f"{path} is a symbolic link: no write goes through it.",
            )
        if (
            content is not None
            and isinstance(current, FileState)
            and current.kind != "Regular File"
        ):
            return scope.outcome(
                self,
                Status.ERROR,
                note=f"{path} is a {current.kind.lower()}, not a file.",
            )
        if content is None and current == ABSENT:
            return scope.outcome(self, Status.ERROR, note=f"{path} does not exist.")
        shown = current.show() if isinstance(current, FileState) else ABSENT
        if self.once and isinstance(current, FileState):
            return scope.outcome(self, Status.OK, current=shown, desired=shown)
        desired = self._desired(current, content)
        if isinstance(current, FileState) and _same(current, desired):
            return scope.outcome(self, Status.OK, current=shown, desired=desired.show())
        account = None if self.root else scope.run_as
        if self.closed:
            names = running(scope, self.closed, root=self.root)
            if names:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=shown,
                    desired=desired.show(),
                    note=f"Quit {', '.join(names)}: it writes {path} itself.",
                )
        scope.facts.planned[_fact_key(scope, path)] = desired
        if content is not None and (
            not isinstance(current, FileState) or current.content != content
        ):
            folder, name = posixpath.split(path)
            temporary = f"{folder}/.{name}.inframac-{token_hex(4)}"
            validate = tuple(
                argument.replace(PATH_PLACEHOLDER, temporary)
                for argument in self.validate
            )
            steps: tuple[Step, ...] = (
                Step(
                    (
                        "/bin/sh",
                        "-c",
                        WRITE_SCRIPT,
                        "inframac",
                        temporary,
                        path,
                        desired.mode,
                        _owners(self.owner, self.group),
                        *validate,
                    ),
                    root=self.root,
                    account=account,
                    input=content,
                ),
            )
        else:
            assert isinstance(current, FileState)
            steps = ()
            if int(current.mode, 8) != int(desired.mode, 8):
                steps += (
                    Step((CHMOD, desired.mode, path), root=self.root, account=account),
                )
            if not (
                desired.owner in ("", current.owner)
                and desired.group in ("", current.group)
            ):
                steps += (
                    Step(
                        (CHOWN, _owners(self.owner, self.group), path),
                        root=self.root,
                        account=account,
                    ),
                )
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired.show(), steps=steps
        )


def _owners(owner: str | None, group: str | None) -> str:
    """The owner and the group as `chown` takes them, or an empty string."""
    if owner and group:
        return f"{owner}:{group}"
    if group:
        return f":{group}"
    return owner or ""


def _same(current: FileState, desired: FileState) -> bool:
    """Whether `current` holds `desired`. An empty owner or group is not set."""
    return (
        int(current.mode, 8) == int(desired.mode, 8)
        and desired.owner in ("", current.owner)
        and desired.group in ("", current.group)
        and current.content == desired.content
    )


def key_paths(values: dict[str, Any]) -> list[tuple[str, ...]]:
    """The path of each key of `values` that holds a value other than an object."""
    paths: list[tuple[str, ...]] = []
    for key, value in values.items():
        if isinstance(value, dict) and value:
            paths.extend((key, *path) for path in key_paths(value))
        else:
            paths.append((key,))
    return paths


def project(current: Any, desired: Any) -> Any:
    """The part of `current` at the keys that `desired` names, for a report."""
    if isinstance(current, dict) and isinstance(desired, dict) and desired:
        return {
            key: project(current[key], value)
            for key, value in desired.items()
            if key in current
        }
    return current


@dataclass(frozen=True, kw_only=True)
class JsonRecord(Record):
    """Keys of a JSON file, set without touching the others."""

    kind: ClassVar[str] = "json"

    path: str
    """The absolute path of the file. It can start with `{home}`."""

    values: dict[str, Any]
    """The keys to set. A table merges into the object of its key."""

    mode: str | None = None
    """The permissions of the file, in octal, like `644` for a file that every
    account reads. A file of another mode is a change. Without it, a write keeps
    the mode of the file, or creates it as `600`."""

    closed: tuple[str, ...] = ()
    """Processes that write the file themselves: the record waits until they
    stop, rather than see its change undone."""

    def __post_init__(self) -> None:
        super().__post_init__()
        check_closed(self.closed)
        path = self.path.replace(HOME_PLACEHOLDER, "/home", 1)
        if not path.startswith("/") or ".." in path.split("/"):
            msg = f"refuses the path {self.path!r}: give an absolute path."
            raise ValueError(msg)
        if not self.values:
            msg = "values needs at least one key."
            raise ValueError(msg)
        if self.mode is not None and not MODE_RE.match(self.mode):
            msg = f"mode {self.mode!r} must be 3 or 4 octal digits, like '644'."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("json", self.path, tuple(key_paths(self.values)))

    @property
    def identities(self) -> tuple[tuple[Any, ...], ...]:
        return tuple(("json", self.path, *key) for key in key_paths(self.values))

    @property
    def id(self) -> str:
        return f"json:{self.path}"

    def resolve(self, scope: Scope) -> Outcome:
        path = (
            scope.home + self.path[len(HOME_PLACEHOLDER) :]
            if self.path.startswith(HOME_PLACEHOLDER)
            else self.path
        )
        account = None if self.root else scope.run_as
        # The path names one file, like one of `/Users/Shared` that the records of
        # each account write, so the plan of one account shows to the next.
        planned = scope.facts.planned.get(("json", path))
        link = False
        if planned is not None:
            current = planned
            mode = scope.facts.planned[("json-mode", path)]
        else:
            stat, cat, kind = scope.target.run_batch(
                [(STAT, "-f", "%Lp", path), (CAT, path), (STAT, "-f", "%HT", path)],
                root=self.root,
                account=account,
            )
            mode = stat.stdout.strip() if stat.ok else "600"
            link = kind.ok and kind.stdout.strip() == "Symbolic Link"
            try:
                current = (
                    json.loads(cat.stdout) if cat.ok and cat.stdout.strip() else {}
                )
            except ValueError:
                return scope.outcome(
                    self, Status.ERROR, note=f"{path} holds no valid JSON."
                )
            if not isinstance(current, dict):
                return scope.outcome(
                    self, Status.ERROR, note=f"{path} holds no JSON object."
                )
        part = project(current, self.values)
        held = holds_value(current, self.values)
        same_mode = self.mode is None or int(self.mode, 8) == int(mode, 8)
        if held and same_mode:
            return scope.outcome(
                self, Status.OK, current=show(part), desired=show(self.values)
            )
        if link:
            # The rename of the write would replace the link with a file, and
            # fork it from the file it points to, like a file of dotfiles.
            return scope.outcome(
                self,
                Status.ERROR,
                current=show(part),
                desired=show(self.values),
                note=f"{path} is a symbolic link: no write goes through it.",
            )
        if self.closed:
            names = running(scope, self.closed, root=self.root)
            if names:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    note=f"Quit {', '.join(names)}: it writes {path} itself.",
                )
        merged = deep_merge(current, self.values)
        written_mode = self.mode or mode
        scope.facts.planned[("json", path)] = merged
        scope.facts.planned[("json-mode", path)] = written_mode
        content = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
        folder, name = posixpath.split(path)
        temporary = f"{folder}/.{name}.inframac-{token_hex(4)}"
        step = Step(
            (
                "/bin/sh",
                "-c",
                WRITE_SCRIPT,
                "inframac",
                temporary,
                path,
                written_mode,
                "",
            ),
            root=self.root,
            account=account,
            input=content,
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=show(part),
            desired=show(self.values),
            note=f"The mode of {path} is {mode}, not {self.mode}." if held else "",
            steps=(step,),
        )
