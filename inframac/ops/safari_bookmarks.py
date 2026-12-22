"""Safari bookmark records: a bookmark in the Favorites of Safari.

```{code-block} toml
[[safari-bookmark]]
title = "Orchard status"
url = "http://127.0.0.1:8080/status"
roles = ["owner"]
```

Safari keeps the bookmarks of an account in `~/Library/Safari/Bookmarks.plist`,
which macOS shows only to a process with full disk access: the record checks
that gate itself. A bookmark with the same URL anywhere in the file counts as
present, in any folder, so a bookmark that its owner moved stays where it is. A
missing one goes at the end of the Favorites, the `BookmarksBar` list of the
file.

Safari holds the bookmarks in memory and writes the whole file back, so the
record writes only while Safari is closed, and waits otherwise. It writes the
file as XML, and the new bookmark has no `Sync` dictionary. On macOS 27.3,
Safari keeps the bookmark when it starts, writes the file again within seconds,
and adds a `Sync` dictionary with a `ServerID` once iCloud holds the bookmark.
"""

from __future__ import annotations

import plistlib
import posixpath
import uuid
from dataclasses import dataclass
from secrets import token_hex
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record
from .defaults import running
from .files import WRITE_SCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


PLUTIL: Final = "/usr/bin/plutil"

BOOKMARKS_FILE: Final = "{home}/Library/Safari/Bookmarks.plist"
"""The bookmarks of Safari for an account, the Favorites included."""

FAVORITES: Final = "BookmarksBar"
"""The title of the list that Safari shows as its Favorites."""

FULL_DISK_ACCESS: Final = CHECKS["full-disk-access"]
"""The check of full disk access, without which macOS hides the file."""

SAFARI: Final = ("Safari",)
"""The process that writes the file itself, when it quits."""


def bookmark_urls(node: dict[str, Any]) -> set[str]:
    """The URLs of the bookmarks under `node`, at any depth, with no trailing slash."""
    found = set()
    if node.get("WebBookmarkType") == "WebBookmarkTypeLeaf" and "URLString" in node:
        found.add(str(node["URLString"]).rstrip("/"))
    for child in node.get("Children", []):
        found |= bookmark_urls(child)
    return found


def add_favorite(root: dict[str, Any], title: str, url: str) -> None:
    """Add a bookmark at the end of the Favorites of `root`.

    :raises ValueError: when the bookmarks hold no Favorites list.
    """
    for child in root.get("Children", []):
        if (
            child.get("Title") == FAVORITES
            and child.get("WebBookmarkType") == "WebBookmarkTypeList"
        ):
            child.setdefault("Children", []).append({
                "URIDictionary": {"title": title},
                "URLString": url,
                "WebBookmarkType": "WebBookmarkTypeLeaf",
                "WebBookmarkUUID": str(uuid.uuid4()).upper(),
            })
            return
    msg = f"no {FAVORITES} list in the bookmarks"
    raise ValueError(msg)


@dataclass(frozen=True, kw_only=True)
class SafariBookmarkRecord(Record):
    """A bookmark in the Favorites of Safari."""

    kind: ClassVar[str] = "safari-bookmark"

    url: str
    """The address of the page, like `http://127.0.0.1:8080/status`."""

    title: str
    """The name that the Favorites show."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if "://" not in self.url:
            msg = f"url {self.url!r} must start with a scheme, like https://."
            raise ValueError(msg)
        if not self.title.strip():
            msg = f"the bookmark of {self.url} needs a title."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("safari-bookmark", self.url)

    @property
    def id(self) -> str:
        return f"safari-bookmark:{self.url}"

    def resolve(self, scope: Scope) -> Outcome:
        if FULL_DISK_ACCESS.test(scope) is not True:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"{FULL_DISK_ACCESS.name}: {FULL_DISK_ACCESS.manual_step}",
            )
        account = scope.account or scope.connection_account
        path = BOOKMARKS_FILE.format(home=scope.home)
        key = ("safari-bookmarks", account)
        # A bookmark that an earlier record of the run adds is in the planned
        # file, which each later record builds on.
        root = scope.facts.planned.get(key)
        if root is None:
            (read,) = scope.facts.value(
                key,
                lambda: scope.target.run_batch(
                    [(PLUTIL, "-convert", "xml1", "-o", "-", path)],
                    account=scope.run_as,
                ),
            )
            if not read.ok:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current="absent",
                    desired="present",
                    note=f"Open Safari once: it creates {path}.",
                )
            try:
                root = plistlib.loads(read.stdout.encode("UTF-8"))
            except plistlib.InvalidFileException as ex:
                return scope.outcome(self, Status.ERROR, note=f"{path}: {ex}")
        if self.url.rstrip("/") in bookmark_urls(root):
            return scope.outcome(self, Status.OK, current="present", desired="present")
        if running(scope, SAFARI, scope.run_as, user=account):
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired="present",
                note=f"Quit Safari: it writes {path} itself.",
            )
        try:
            add_favorite(root, self.title, self.url)
        except ValueError as ex:
            return scope.outcome(self, Status.ERROR, note=f"{path}: {ex}")
        scope.facts.planned[key] = root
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
                "644",
                "",
                PLUTIL,
                "-lint",
                temporary,
            ),
            account=scope.run_as,
            input=plistlib.dumps(root, fmt=plistlib.FMT_XML).decode("UTF-8"),
        )
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="present", steps=(step,)
        )
