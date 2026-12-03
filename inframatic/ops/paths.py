"""Path records: a symbolic link, a line of a file, and a sweep of a folder.

```{code-block} toml
[[link]]
path = "{home}/ProtonDrive"
target = "{home}/Library/CloudStorage/ProtonDrive-*"
roles = ["owner"]

[[line]]
path = "/etc/shells"
line = "/opt/homebrew/bin/zsh"
root = true
roles = ["base"]

[[sweep]]
path = "{home}/Library/Application Support/Dock"
name = "*-*.db"
roles = ["owner"]
```

A `link` record replaces the link in one rename, and never writes through a
link to a folder: `ln -f -s` without `-n` puts a new link inside the folder that
the old one points to. A `*` or `?` in the last part of its target matches the
folder that carries the name of an account, like Proton Drive's: the pattern
must match one path, or the record is blocked.

A `line` record appends its line to a file that lacks it, after a final newline
when the file has none: without it, the line joins the last one.

A `sweep` record deletes the entries of a folder whose names match a pattern.
It walks that folder alone: it never follows a link and never enters another
volume, where a sweep of `/` would walk every disk the Mac mounts.

The paths start with `/` or `{home}`, hold no `..`, and are not `/` itself.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from secrets import token_hex
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


CAT: Final = "/bin/cat"
FIND: Final = "/usr/bin/find"
READLINK: Final = "/usr/bin/readlink"
STAT: Final = "/usr/bin/stat"

HOME_PLACEHOLDER: Final = "{home}"
"""Stands for the home folder of the account at the start of a path."""

GLOB_CHARACTERS: Final = frozenset("*?[")
"""The characters that make a link target a pattern."""

GLOB_SCRIPT: Final = """\
cd "$1" 2>/dev/null || exit 0
IFS=''
for match in $2; do
  if [ -e "$match" ]; then printf '%s/%s\\n' "$1" "$match"; fi
done
"""
"""Print each path of folder `$1` whose name matches the pattern `$2`.

`IFS` is empty, so a name with a space stays one word, and the unquoted pattern
still expands."""

LINK_SCRIPT: Final = """\
set -eu
tmp=$1 path=$2 target=$3
trap '/bin/rm -f "$tmp"' EXIT
/bin/ln -s "$target" "$tmp"
/bin/mv -f -h "$tmp" "$path"
trap - EXIT
"""
"""Make a new link next to `path`, then rename it over `path` in one step.

`mv -h` replaces a link to a folder instead of moving the new link into that
folder."""

APPEND_SCRIPT: Final = """\
set -eu
path=$1 line=$2
if [ -s "$path" ] && [ -n "$(/usr/bin/tail -c 1 "$path")" ]; then
  printf '\\n' >> "$path"
fi
printf '%s\\n' "$line" >> "$path"
"""
"""Append a line to a file, after a final newline when the file lacks one."""


def _check_path(path: str) -> None:
    """Refuse a path that is relative, that climbs, or that is the root folder.

    :raises ValueError: on such a path.
    """
    plain = path.replace(HOME_PLACEHOLDER, "/home", 1)
    if not plain.startswith("/") or ".." in plain.split("/") or plain.rstrip("/") == "":
        msg = f"refuses the path {path!r}: give an absolute path, not /."
        raise ValueError(msg)
    if HOME_PLACEHOLDER in path and not path.startswith(HOME_PLACEHOLDER):
        msg = f"{HOME_PLACEHOLDER} can only start a path."
        raise ValueError(msg)


def expand(path: str, scope: Scope) -> str:
    """`path` with a leading `{home}` replaced by the home folder of the account."""
    if path.startswith(HOME_PLACEHOLDER):
        return scope.home + path[len(HOME_PLACEHOLDER) :]
    return path


def _account(record: Record, scope: Scope) -> str | None:
    """The account a command of `record` runs as."""
    return None if record.root else scope.run_as


@dataclass(frozen=True, kw_only=True)
class LinkRecord(Record):
    """A symbolic link."""

    kind: ClassVar[str] = "link"

    path: str
    """The path of the link. It can start with `{home}`."""

    target: str
    """What the link points to. It can start with `{home}`, and its last part can
    be a pattern that must match one path."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)
        _check_path(self.target)
        folder = posixpath.dirname(self.target)
        if GLOB_CHARACTERS & set(folder):
            msg = "only the last part of a target can be a pattern."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("link", self.path)

    @property
    def id(self) -> str:
        return f"link:{self.path}"

    def _targets(self, scope: Scope) -> list[str]:
        """The paths that the target names: itself, or the matches of its pattern."""
        target = expand(self.target, scope)
        folder, name = posixpath.split(target)
        if not GLOB_CHARACTERS & set(name):
            return [target]
        result = scope.target.run(
            ["/bin/sh", "-c", GLOB_SCRIPT, "inframatic", folder, name],
            account=_account(self, scope),
        )
        return [line for line in result.stdout.splitlines() if line]

    def resolve(self, scope: Scope) -> Outcome:
        path = expand(self.path, scope)
        targets = self._targets(scope)
        if len(targets) != 1:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"{self.target} matches {len(targets)} paths, not one.",
            )
        target = targets[0]
        account = _account(self, scope)
        planned = scope.facts.planned.get(("link", scope.account, path))
        if planned is not None:
            current = planned
        else:
            kind, link = scope.target.run_batch(
                [(STAT, "-f", "%HT", path), (READLINK, path)], account=account
            )
            if not kind.ok:
                current = "(absent)"
            elif kind.stdout.strip() != "Symbolic Link":
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"{path} is a {kind.stdout.strip().lower()}, not a link.",
                )
            else:
                current = link.stdout.strip()
        if current == target:
            return scope.outcome(self, Status.OK, current=current, desired=target)
        scope.facts.planned[("link", scope.account, path)] = target
        folder, name = posixpath.split(path)
        temporary = f"{folder}/.{name}.inframatic-{token_hex(4)}"
        step = Step(
            ("/bin/sh", "-c", LINK_SCRIPT, "inframatic", temporary, path, target),
            root=self.root,
            account=account,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=target, steps=(step,)
        )


@dataclass(frozen=True, kw_only=True)
class LineRecord(Record):
    """A line that a file holds."""

    kind: ClassVar[str] = "line"

    path: str
    """The path of the file. It can start with `{home}`."""

    line: str
    """The line, without its newline."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)
        if not self.line or "\n" in self.line:
            msg = "line must be one line of text."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("line", self.path, self.line)

    @property
    def id(self) -> str:
        return f"line:{self.path}:{self.line}"

    def resolve(self, scope: Scope) -> Outcome:
        path = expand(self.path, scope)
        key = ("line", scope.account, path, self.line)
        if scope.facts.planned.get(key):
            return scope.outcome(self, Status.OK, current="present", desired="present")
        account = _account(self, scope)
        result = scope.target.run([CAT, path], root=self.root, account=account)
        if result.ok and self.line in result.stdout.splitlines():
            return scope.outcome(self, Status.OK, current="present", desired="present")
        scope.facts.planned[key] = True
        step = Step(
            ("/bin/sh", "-c", APPEND_SCRIPT, "inframatic", path, self.line),
            root=self.root,
            account=account,
        )
        current = "absent" if result.ok else "no file"
        return scope.outcome(
            self, Status.CHANGE, current=current, desired="present", steps=(step,)
        )


@dataclass(frozen=True, kw_only=True)
class SweepRecord(Record):
    """A folder that holds no entry whose name matches a pattern."""

    kind: ClassVar[str] = "sweep"

    path: str
    """The folder to sweep. It can start with `{home}`."""

    name: str = "*"
    """The pattern of the names to delete, as `find -name` takes it."""

    depth: int | None = None
    """How deep the sweep goes: `1` for the entries of the folder alone. `None`
    walks every level."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)
        if self.depth is not None and self.depth < 1:
            msg = "depth must be 1 or more."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("sweep", self.path, self.name)

    @property
    def id(self) -> str:
        return f"sweep:{self.path}:{self.name}"

    def _find(self, path: str, *action: str) -> tuple[str, ...]:
        """A `find` of the matches under `path` that stays on its volume."""
        depth = ("-maxdepth", str(self.depth)) if self.depth else ()
        return (
            FIND,
            "-P",
            path,
            "-xdev",
            "-mindepth",
            "1",
            *depth,
            "-name",
            self.name,
            *action,
        )

    def resolve(self, scope: Scope) -> Outcome:
        path = expand(self.path, scope)
        key = ("sweep", scope.account, path, self.name)
        if scope.facts.planned.get(key):
            return scope.outcome(
                self, Status.OK, current="0 entries", desired="0 entries"
            )
        account = _account(self, scope)
        result = scope.target.run(
            self._find(path, "-print"), root=self.root, account=account
        )
        if not result.ok:
            # A folder that does not exist holds nothing to sweep.
            return scope.outcome(
                self, Status.OK, current="no folder", desired="0 entries"
            )
        found = [line for line in result.stdout.splitlines() if line]
        if not found:
            return scope.outcome(
                self, Status.OK, current="0 entries", desired="0 entries"
            )
        scope.facts.planned[key] = True
        step = Step(self._find(path, "-delete"), root=self.root, account=account)
        return scope.outcome(
            self,
            Status.CHANGE,
            current=f"{len(found)} entries",
            desired="0 entries",
            steps=(step,),
        )
