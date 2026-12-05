"""Favorite server records: a server in the Connect to Server window of Finder.

```{code-block} toml
[[favorite-server]]
url = "smb://alice@orchard-nas.local"
roles = ["owner"]
```

The list of each account is an archive that `sharedfilelistd` writes, in the
Application Support folder of the account. The record reads that file, which
needs no session, so a server at its login window still compares.

To add a server, the record calls the API of LaunchServices, deprecated since
macOS 10.11, through `swift` from the Command Line Tools. That API reaches
`sharedfilelistd` only in the session of the account at the screen: over SSH,
the script runs in that session through `launchctl asuser`, as root. Without
the session, the record is blocked.
"""

from __future__ import annotations

import plistlib
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


LAUNCHCTL: Final = "/bin/launchctl"
PLUTIL: Final = "/usr/bin/plutil"
SUDO: Final = "/usr/bin/sudo"
XCRUN: Final = "/usr/bin/xcrun"

LIST_FILE: Final = (
    "{home}/Library/Application Support/com.apple.sharedfilelist/"
    "com.apple.LSSharedFileList.FavoriteServers.sfl4"
)
"""The archive of the favorite servers of an account, under macOS 27."""

ADD_SCRIPT: Final = """\
import CoreServices
import Foundation

typealias Insert = @convention(c) (
    LSSharedFileList, UnsafeRawPointer?, CFString?, OpaquePointer?, CFURL,
    CFDictionary?, CFArray?
) -> UnsafeRawPointer?

let name = "com.apple.LSSharedFileList.FavoriteServers" as CFString
let anywhere = UnsafeMutableRawPointer(bitPattern: -2)  // RTLD_DEFAULT
guard let list = LSSharedFileListCreate(nil, name, nil)?.takeRetainedValue(),
      let url = URL(string: CommandLine.arguments[1]),
      let symbol = dlsym(anywhere, "LSSharedFileListInsertItemURL")
else {
    exit(1)
}
// The position is a marker, not an object: a raw pointer keeps Swift from
// retaining and releasing it, which crashes.
let last = UnsafeRawPointer(kLSSharedFileListItemLast.toOpaque())
let insert = unsafeBitCast(symbol, to: Insert.self)
// Finder names a favorite server after its URL.
let label = url.absoluteString as CFString
if insert(list, last, label, nil, url as CFURL, nil, nil) == nil {
    exit(1)
}
"""
"""Add a server at the end of the favorite servers. Argument: its URL.

A server already in the list keeps its place.
"""

WAIT_SCRIPT: Final = (
    "for attempt in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do"
    ' /usr/bin/plutil -convert xml1 -o - "$1" 2>/dev/null |'
    ' /usr/bin/grep -q -F "$2" && exit 0; /bin/sleep 0.5; done'
)
"""Wait up to 10 seconds for the archive at `$1` to name the server `$2`.

`sharedfilelistd` writes the archive a moment after the insert returns, and a
read-back then finds the server absent (macOS 27.2.1). The script ends with
status 0 either way: the read-back judges.
"""

COMMAND_LINE_TOOLS: Final = CHECKS["command-line-tools"]
"""The check of the Command Line Tools, which hold `swift`.

Without them, `xcrun swift` opens the window that installs them: the record
tests them first.
"""

GUI_SESSION: Final = CHECKS["gui-session"]
"""The check of the session at the screen, where `sharedfilelistd` runs."""


def list_names(xml: str) -> list[str]:
    """The names of the items of a shared file list, from its archive as XML.

    `plutil -convert xml1` writes each reference of the archive as a
    `CF$UID` dictionary, which this follows to the object it names.

    :raises ValueError: when the archive does not hold a list of items.
    """
    archive = plistlib.loads(xml.encode())
    objects = archive["$objects"]

    def follow(value: Any) -> Any:
        if isinstance(value, dict) and set(value) == {"CF$UID"}:
            return objects[value["CF$UID"]]
        return value

    def fields(value: Any) -> dict[Any, Any]:
        table = follow(value)
        return {
            follow(key): field
            for key, field in zip(table["NS.keys"], table["NS.objects"], strict=True)
        }

    try:
        items = follow(fields(archive["$top"]["root"])["items"])["NS.objects"]
        names = [follow(fields(item).get("Name")) for item in items]
    except (IndexError, KeyError, TypeError) as ex:
        msg = f"no list of items in the archive: {ex!r}"
        raise ValueError(msg) from ex
    return [name for name in names if isinstance(name, str)]


@dataclass(frozen=True, kw_only=True)
class FavoriteServerRecord(Record):
    """A server in the Connect to Server window of Finder."""

    kind: ClassVar[str] = "favorite-server"

    url: str
    """The URL of the server, like `smb://alice@orchard-nas.local`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if "://" not in self.url:
            msg = f"url {self.url!r} must start with a scheme, like smb://."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("favorite-server", self.url)

    @property
    def id(self) -> str:
        return f"favorite-server:{self.url}"

    def resolve(self, scope: Scope) -> Outcome:
        account = scope.account or scope.connection_account
        key = ("favorite-servers", account)
        planned = scope.facts.planned.get(key, set())
        if self.url in planned:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        path = LIST_FILE.format(home=scope.home)
        exists, archive = scope.facts.value(
            key,
            lambda: scope.target.run_batch(
                [
                    ("/bin/test", "-f", path),
                    (PLUTIL, "-convert", "xml1", "-o", "-", path),
                ],
                account=scope.run_as,
            ),
        )
        names: list[str] = []
        if exists.ok:
            if not archive.ok:
                return scope.outcome(
                    self, Status.ERROR, note=f"plutil did not read {path}."
                )
            try:
                names = list_names(archive.stdout)
            except ValueError as ex:
                return scope.outcome(self, Status.ERROR, note=f"{path}: {ex}")
        if self.url.rstrip("/") in {name.rstrip("/") for name in names}:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        for gate in (COMMAND_LINE_TOOLS, GUI_SESSION):
            if gate.test(scope) is not True:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current="absent",
                    desired="present",
                    note=f"{gate.name}: {gate.manual_step}",
                )
        if account is None:
            return scope.outcome(self, Status.ERROR, note="Unknown account.")
        scope.facts.planned[key] = {*planned, self.url}
        step = Step(
            (
                LAUNCHCTL,
                "asuser",
                str(scope.facts.uid(account)),
                SUDO,
                "-H",
                "-u",
                account,
                XCRUN,
                "swift",
                "-",
                self.url,
            ),
            root=True,
            input=ADD_SCRIPT,
        )
        wait = Step(
            ("/bin/sh", "-c", WAIT_SCRIPT, "inframatic", path, self.url), root=True
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current="absent",
            desired="present",
            steps=(step, wait),
        )
