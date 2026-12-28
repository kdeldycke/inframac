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
path = "{home}/Library/Caches/org.example.weather"
closed = ["Weather"]
roles = ["owner"]

[[sweep]]
path = "{home}"
name = "node_modules"
folders = true
keep = ["Library", ".*"]
gates = ["full-disk-access"]
roles = ["guest"]
```

A `link` record replaces the link in one rename, and never writes through a
link to a folder: `ln -f -s` without `-n` puts a new link inside the folder that
the old one points to. A `*` or `?` in the last part of its target matches the
folder that carries the name of an account, like Proton Drive's: the pattern
must match one path, or the record is blocked.

A report of September 2026 says that `launchctl bootstrap` refuses a property
list that is a symbolic link, so a setup copies its LaunchAgents into
`~/Library/LaunchAgents` in place of links. No test checked it on macOS 27.3.1:
the records that install a property list write a file. A dotfiles repository
of May 2026 links each of its LaunchAgents into that folder, which stays a real
folder. It says that on macOS 26, the agents of the folder do not always load
at login when the folder itself is a link: one of them did not run at some
startups. No test checked it either.

A script of October 2023 says that from macOS 14.0, `launchd` ignores the
symbolic links of a `LaunchAgents` folder at startup and at login. Until then,
the script linked into that folder the property lists of another folder, like
one of iCloud Drive. It says that `launchctl load` of a link still loads its
job, and that macOS 13 and earlier loaded such links. A report of November 2023
says that, on macOS 14, a daemon of `/Library/LaunchDaemons` loaded from its
property list, but not from a link to it. It also says that a link made before
the upgrade to macOS 14 still worked after it. No test checked these claims.

Reports from macOS 10.15 to 14 say that an app loses its settings while its
preferences file in `~/Library/Preferences` is a link to a file of a synced
folder. On macOS 13 and 14, `cfprefsd` logged that it may not read the target:
see the note of `com.apple.cfprefsd.xpc.agent`. A report on macOS 10.14.5 says
that Quick Actions do not follow a link of `~/Library/Services`: see the note of
`com.apple.pbs`.

A `line` record appends its line to a file that lacks it, after a final newline
when the file has none: without it, the line joins the last one.

A `sweep` record deletes the entries of a folder whose names match a pattern
and that changed more than `age` days ago, 30 by default: `age = 0` takes every
match. It deletes the files, links and other entries that are not folders, and
leaves the folders, even empty ones. With `folders = true`, it deletes the
folders whose names match instead, each with what it holds, and never walks into
them, old or young: a `node_modules` folder holds more folders of that name. The
age of a folder is that of its list of entries, which changes when an entry
comes or goes, not when a file inside it changes. `keep` names the entries that
the sweep leaves whole, at every level, and `closed` the processes that write in
the folder: the delete waits until they stop.

A sweep walks its folder alone: it never follows a link and never enters another
volume, where a sweep of `/` would walk every disk the Mac mounts. With
`folders = true`, the delete of a folder that holds a mount point stops at the
mount. On macOS 27.3.1, `rm -x` deletes the entries on the volume of the folder,
then fails with `Resource busy` on the mount point, so the record fails. A
folder that does not exist is in sync. An entry that refuses access is an error,
with the first line that `find` printed: on macOS 27.3.1, `find` lists the
entries it can read, then exits 1 on those it cannot, like 3 entries of
`/Library/Caches`. The sweep then deletes nothing.

A `no-acl` record clears the access control lists of a folder and of what it
holds. Data restored from Time Machine keeps a deny ACL that stops apps from
writing to it: UTM then refuses a guest with `The boot loader is invalid`. The
check reads the folder itself, and the change clears the whole tree. A home
folder holds deny ACLs of macOS too: on a desktop under macOS 27.2.1,
`~/Library` and `~/.Trash` carried `group:everyone deny delete`, which a record
on the whole home folder would clear. On a laptop under macOS 27.3.1,
`Desktop`, `Documents`, `Downloads`, `Music`, `Pictures` and `Public` carried
that entry too, and `Movies` did not. A dotfiles repository of 2026 runs
`chmod -N` on `Downloads`, `Movies`, `Music` and `Pictures` before it deletes
each with `rmdir`, to put a link to a folder of iCloud Drive in its place.

A restore guide of May 2026 found the entry
`group:everyone deny add_file,delete,add_subdirectory,delete_child,writeattr,writeextattr,chown`
on the folders that a first copy out of a Time Machine backup made. A later copy
into them with `ditto` failed, even for their owner, until `chmod -RN` cleared
the lists. On macOS 27.3.1, the manual page of `ditto` says that it copies the
access control lists unless `--noacl` is given. It also says that `ditto` does
not change the mode, owner, group, extended attributes or access control lists
of the folders that already exist in the destination. The guide says that
`rsync` leaves files named `.BC.T_{random}` when a copy stops. On macOS 27.3.1,
the shared cache holds that pattern in the copier of the private framework
`Bom`, which `/usr/bin/ditto` links. `/usr/bin/rsync`, which is openrsync, does
not link `Bom`.

A backup tool of December 2026 says that on macOS 27.3, `chmod -R -N` opens each
file of a tree, and that the open of a named pipe waits until another program
writes to it. On a laptop under macOS 27.3.1, `/bin/chmod -R -N` on a scratch
folder did not return within 8 seconds while a subfolder held a named pipe, with
or without an ACL on the folder. It returned at once with no pipe, and so did
`chmod -N` on the pipe alone and `chmod -R u+rw` on the folder. A `no-acl`
record that ran it on such a folder failed with `Timed out`, and left that
`chmod` running on the Mac: see {func}`clear_acl_commands` for the commands
that the record runs.

A `checkout` record reports the files of a git checkout that a run changed, like
the lines that the zinit installer appended to `.zshrc` through its link into
the dotfiles. The files that were already changed before the run do not count.

The paths start with `/` or `{home}`, hold no `..`, and are not `/` itself.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from secrets import token_hex
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record
from .defaults import check_closed, running

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


ACL_ENTRY_RE: Final = re.compile(r"^\s*\d+: ", re.MULTILINE)
"""A line of `ls -le` that lists an entry of an access control list."""


CAT: Final = "/bin/cat"
CHMOD: Final = "/bin/chmod"
FIND: Final = "/usr/bin/find"
GIT: Final = "/usr/bin/git"
LS: Final = "/bin/ls"
READLINK: Final = "/usr/bin/readlink"
RM: Final = "/bin/rm"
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
            ["/bin/sh", "-c", GLOB_SCRIPT, "inframac", folder, name],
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
        temporary = f"{folder}/.{name}.inframac-{token_hex(4)}"
        step = Step(
            ("/bin/sh", "-c", LINK_SCRIPT, "inframac", temporary, path, target),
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
            ("/bin/sh", "-c", APPEND_SCRIPT, "inframac", path, self.line),
            root=self.root,
            account=account,
        )
        current = "absent" if result.ok else "no file"
        return scope.outcome(
            self, Status.CHANGE, current=current, desired="present", steps=(step,)
        )


@dataclass(frozen=True, kw_only=True)
class SweepRecord(Record):
    """A folder that holds no old entry whose name matches a pattern."""

    kind: ClassVar[str] = "sweep"

    path: str
    """The folder to sweep. It can start with `{home}`."""

    name: str = "*"
    """The pattern of the names to delete, as `find -name` takes it."""

    depth: int | None = None
    """How deep the sweep goes: `1` for the entries of the folder alone. `None`
    walks every level."""

    age: int = 30
    """The days since the last change of an entry, above which it goes, as
    `find -mtime` counts them. `0` takes every match, whatever its age."""

    folders: bool = False
    """Delete the folders whose names match, each with what it holds, in place
    of the entries that are not folders."""

    keep: tuple[str, ...] = ()
    """Patterns of the names of entries that the sweep leaves whole, at every
    level."""

    closed: tuple[str, ...] = ()
    """Processes that write in the folder: the delete waits until they stop."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)
        check_closed(self.closed)
        if self.depth is not None and self.depth < 1:
            msg = "depth must be 1 or more."
            raise ValueError(msg)
        if isinstance(self.age, bool) or not isinstance(self.age, int) or self.age < 0:
            msg = "age must be a number of days, 0 or more."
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
        keep: tuple[str, ...] = ()
        for pattern in self.keep:
            keep += ("-o", "-name", pattern) if keep else ("-name", pattern)
        if keep:
            keep = ("(", *keep, ")", "-prune", "-o")
        if self.folders:
            # A match goes whole, so the walk never enters one, old or young.
            match = ("-type", "d", "-name", self.name, "-prune")
        else:
            match = ("!", "-type", "d", "-name", self.name)
        age = ("-mtime", f"+{self.age}") if self.age else ()
        return (
            FIND,
            "-P",
            path,
            "-xdev",
            "-mindepth",
            "1",
            *depth,
            *keep,
            *match,
            *age,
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
            first = next(iter(result.stderr.splitlines()), "")
            if first == f"find: {path}: No such file or directory":
                # A folder that does not exist holds nothing to sweep.
                return scope.outcome(
                    self, Status.OK, current="no folder", desired="0 entries"
                )
            # An entry that refuses access hides what it holds, so the sweep
            # cannot say that the folder holds no match.
            return scope.outcome(
                self, Status.ERROR, note=first or f"find did not finish in {path}."
            )
        found = [line for line in result.stdout.splitlines() if line]
        if not found:
            return scope.outcome(
                self, Status.OK, current="0 entries", desired="0 entries"
            )
        current = f"{len(found)} {'entry' if len(found) == 1 else 'entries'}"
        if self.closed:
            names = running(scope, self.closed, root=self.root)
            if names:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=current,
                    desired="0 entries",
                    note=f"Quit {', '.join(names)}: it writes in {path}.",
                )
        scope.facts.planned[key] = True
        # find -delete walks the deepest entries first, where -prune does
        # nothing, so the matches go through rm.
        remove = (RM, "-r", "-f", "-x") if self.folders else (RM, "-f")
        step = Step(
            self._find(path, "-exec", *remove, "--", "{}", "+"),
            root=self.root,
            account=account,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired="0 entries", steps=(step,)
        )


def clear_acl_commands(path: str) -> tuple[tuple[str, ...], ...]:
    """The commands that clear each access control list of the tree of `path`.

    `chmod -R -N` opens each file, and waits on a named pipe. So `find` walks
    the tree and gives each entry to `chmod -N`: the folders one at a time,
    parents first, so that `find` can then read a folder whose list denied it,
    then the other entries in batches. Links take `-h`, so that `chmod` leaves
    their target alone. `chmod -h -N` on a named pipe also waits, so no other
    entry takes it.
    """
    return (
        (FIND, path, "-type", "d", "-exec", CHMOD, "-N", "{}", ";"),
        (FIND, path, "!", "-type", "l", "-exec", CHMOD, "-N", "{}", "+"),
        (FIND, path, "-type", "l", "-exec", CHMOD, "-h", "-N", "{}", "+"),
    )


@dataclass(frozen=True, kw_only=True)
class NoAclRecord(Record):
    """A folder whose tree holds no access control list."""

    kind: ClassVar[str] = "no-acl"

    path: str
    """The folder. It can start with `{home}`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("no-acl", self.path)

    @property
    def id(self) -> str:
        return f"no-acl:{self.path}"

    def resolve(self, scope: Scope) -> Outcome:
        path = expand(self.path, scope)
        if scope.facts.planned.get(("no-acl", scope.account, path)):
            return scope.outcome(self, Status.OK, current="no ACL", desired="no ACL")
        account = _account(self, scope)
        result = scope.target.run([LS, "-lde", path], root=self.root, account=account)
        if not result.ok:
            return scope.outcome(self, Status.SKIPPED, note=f"No folder {path}.")
        entries = len(ACL_ENTRY_RE.findall(result.stdout))
        if not entries:
            return scope.outcome(self, Status.OK, current="no ACL", desired="no ACL")
        scope.facts.planned[("no-acl", scope.account, path)] = True
        steps = tuple(
            Step(command, root=self.root, account=account)
            for command in clear_acl_commands(path)
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=f"{entries} ACL {'entry' if entries == 1 else 'entries'}",
            desired="no ACL",
            steps=steps,
        )


@dataclass(frozen=True, kw_only=True)
class CheckoutRecord(Record):
    """A git checkout that a run must leave as it found it."""

    kind: ClassVar[str] = "checkout"

    path: str
    """The folder of the checkout. It can start with `{home}`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_path(self.path)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("checkout", self.path)

    @property
    def id(self) -> str:
        return f"checkout:{self.path}"

    def _changed(self, scope: Scope) -> set[str] | None:
        """The paths that `git status` lists, or `None` when git cannot tell."""
        result = scope.target.run(
            [GIT, "-C", expand(self.path, scope), "status", "--porcelain"],
            account=_account(self, scope),
        )
        if not result.ok:
            return None
        return {line[3:] for line in result.stdout.splitlines() if len(line) > 3}

    def resolve(self, scope: Scope) -> Outcome:
        # `git` of a Mac without the Command Line Tools starts their installer.
        if CHECKS["command-line-tools"].test(scope) is not True:
            return scope.outcome(
                self, Status.SKIPPED, note="No Command Line Tools to run git."
            )
        changed = self._changed(scope)
        if changed is None:
            return scope.outcome(
                self, Status.SKIPPED, note=f"No checkout at {self.path}."
            )
        outcome = scope.outcome(
            self,
            Status.OK,
            current=f"{len(changed)} changed files",
            desired="no file changed by the run",
        )
        outcome.memo = changed
        return outcome

    def after_run(self, scope: Scope, outcome: Outcome) -> None:
        """Fail the record when the run changed a file of the checkout."""
        if not isinstance(outcome.memo, set):
            return
        changed = self._changed(scope)
        if changed is None:
            return
        new = sorted(changed - outcome.memo)
        if new:
            outcome.status = Status.FAILED
            outcome.note = f"The run changed {', '.join(new)} in {self.path}."
