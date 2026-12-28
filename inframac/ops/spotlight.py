"""Spotlight records: whether Spotlight indexes the volumes of a machine.

```{code-block} toml
[[spotlight]]
indexing = false
roles = ["server"]
```

The fact is what `mdutil -s /` prints, read once per machine: `Indexing
enabled.`, a line that says indexing is disabled, or `Spotlight server is
disabled.` when `mds` does not answer, like once a `service` record turned it
off. The read takes `/`: after `mdutil -d`, the Data volume answers with an
unknown state, where `/` says that indexing is disabled. A report of 2026 for
macOS 15 and later says that `mdutil -s` can hang on an external disk that
sleeps or does not answer.

A change runs `mdutil` as root, on every volume. Off is `mdutil -a -d`, which
stops the indexing and the searches: on macOS 26, `mdutil -a -i off` leaves
the Data volume indexing. On is `mdutil -a -i on`, then
`mdutil -a -E`, which rebuilds the index: an index turned back on with `-i on`
alone stays in an unknown state, and the searches of Finder hang. The rebuild
runs in the background for 10 to 30 minutes of CPU, and `mdutil -s` then says
neither on nor off: a record that wants indexing on leaves the rebuild alone,
where running `-E` again would erase the index again.

On macOS 27.3.1, `mdutil` carries two answers for a volume that does not index,
`Indexing disabled.` and `Indexing and searching disabled.`, and the message
`(Indexing level may not be changed on volumes which have a Time Machine backup)`.
A report on macOS 26 says that `-i off` sets the search level
`kMDConfigSearchLevelFSSearchOnly`, where searches still run but are less
thorough and less reliable, and that `-d` sets `kMDConfigSearchLevelOff`, where
every search fails. `mds`, Spotlight and `spotlightknowledged` still run in both
cases. Reports on macOS 13.2 and 15.4.1 say that
`system_profiler SPApplicationsDataType` lists no app while the indexing is
off. The report on macOS 15.4.1 also says that the list can leave out an app,
and that nothing in its output shows it. On macOS 27.3.1, the reporter of that
list carries the Spotlight query
`kMDItemContentTypeTree == com.apple.application`.

On macOS 27.3.1, the manual page of `mdutil` says that it manages the stores of
the mounted volumes. A setup script of 2026 says that `mdutil -a -i off` acts
on the volumes mounted at that time, so that a volume that mounts later can
still index. The read of `/` does not show such a volume.

A setup script of October 2025 runs `mdutil -i off` on folders of the home,
like `~/.npm` and `~/Library/Developer`, to keep them out of the index. On
macOS 27.3.1, the synopsis of `mdutil` takes mount points, and `mdutil -s` on
`~/Library` printed the path of the folder, then
`Error: unknown indexing state.`, with the exit code 0. `mdutil` also carries
the message `Must be root to run this command`. No test checked what `-i off`
does to a folder.

Setup scripts write `/Volumes` in `Exclusions` of
`/.Spotlight-V100/VolumeConfiguration`, so that Spotlight indexes no volume
that mounts later. A report says that, on macOS 10.14, this write failed with
`Could not write domain`. On macOS 10.15, another report shows the whole line:
`Could not write domain /.Spotlight-V100/VolumeConfiguration; exiting`. On
macOS 27.3.1, the sealed system volume holds no `/.Spotlight-V100`: that folder
sits on the Data volume, at `/System/Volumes/Data/.Spotlight-V100`. The folder
has the mode `drwx--x---`, the owner `root` and the group `_mds_stores`: an
account that is neither root nor in that group cannot open
`VolumeConfiguration.plist`.

A report on macOS 27.3.1, from a Mac with SIP off, says that Spotlight reads
`Exclusions` there. Folders of the home went into the list as root, then
`launchctl kickstart -k system/com.apple.metadata.mds` restarted `mds`. A new
file in one of these folders then stayed out of the index, where a new file in
`~/Documents` was in it within 30 seconds. The index went from 8 GB to 4.2 GB
without `mdutil -E`. The report also says that `mdutil -E` or an update of macOS
can empty the list, and that `PlistBuddy` exits with 0 even when it cannot save
the file. No test checked these claims, or the list with SIP on.

A setup script of 2017 sets `ExternalVolumesIgnore` to `true` in
`/Library/Preferences/com.apple.SpotlightServer.plist`, as root, and says that
this turns off the indexing of network volumes. On macOS 27.3.1, `mds` carries
that key and `ExternalVolumesDefaultOff`, with the log lines
`"ExternalVolumesIgnore" is set.  All external volumes (except backup) will be ignored`
and
`"ExternalVolumesDefaultOff" is set.  All external volumes (except backup) will default off, override with mdutil -i on`.
It also carries `Linked default Mac OS X Server com.apple.SpotlightServer.plist`,
and `mddiagnose` reports whether that file exists. A Mac under that version had
no such file: no test checked either key.

A setup script of 2026 writes an empty `.metadata_never_index` file into each
folder that Spotlight must skip, like the build folders of projects. On macOS
27.3.1, `mds` carries that name, `.metadata_never_index_unless_rootfs` and the
log line `Found metadata_never_index token:%s`, and `mdutil` carries the answer
`Indexing and searching disabled because of ".metadata_never_index" file at root of volume.`
A report on macOS 26.7.3 says that the file does not keep its folder out of the
index: a file written into the folder later was in the index within 4 seconds.
A setup checklist of October 2026 also says that this file is not a reliable
way to keep a folder out of the index, and adds the folder to the Privacy list
of the Spotlight settings in its place.

The same report says that Spotlight indexes no file of a folder whose name ends
in `.noindex`, or of its subfolders. A file written through a symbolic link to
such a folder stayed out of the index too, and the rename of an indexed folder
to such a name took its files out of the index within 2 seconds. The report
looked for each file with `mdfind -onlyin`, 60 seconds after it wrote the file.

The report also sampled the CPU of `mds`, `mds_stores` and `mdworker` each
second for 2 minutes, while a script wrote 40,426 files and committed them to
git. In a `.noindex` folder, these processes took 2.1% on average, 26.9% at the
peak and 2.5 seconds of CPU in all. In an indexed folder of the home, they took
190.1% on average, 376.8% at the peak and 228.2 seconds. With no load, they
took 2.6% on average.

A report of November 2026 that names no version of macOS says that
`mdutil -s /System/Volumes/Data` printed `Index is read-only`, and that
Spotlight then indexed no new file and no new app. `mdutil -i on`, then
`mdutil -E`, on that volume, as root, fixed it. The report adds that `/`
normally answers read-only, as the system volume is sealed. On a laptop under
macOS 27.3.1, `mdutil -s` printed `Indexing enabled.` for `/` and for
`/System/Volumes/Data`, and `mdutil` carries the answer `Index is read-only.`
The record reads `/` alone, and counts that answer as a rebuild, which a record
that wants indexing on leaves alone.

A report says that an update of macOS turns the indexing back on after
`mdutil -a -i off`, on a beta of macOS 27: a `check` after each update shows it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


MDUTIL: Final = "/usr/bin/mdutil"

ROOT_VOLUME: Final = "/"
"""The volume whose indexing state the record reads."""

_FACT_KEY: Final = ("spotlight",)


def parse_status(text: str) -> bool | None:
    """Whether the volume that `mdutil -s` printed indexes, or `None` while it rebuilds.

    `Spotlight server is disabled.` counts as off: no `mds`, no index.
    """
    if "disabled" in text:
        return False
    if "Indexing enabled" in text:
        return True
    return None


def _read(scope: Scope) -> bool | None:
    result = scope.target.run((MDUTIL, "-s", ROOT_VOLUME))
    return parse_status(result.stdout + result.stderr)


def _state(scope: Scope) -> bool | None:
    return scope.facts.value(_FACT_KEY, lambda: _read(scope))


def _shown(indexing: bool | None) -> str:
    return {True: "on", False: "off", None: "rebuilding"}[indexing]


@dataclass(frozen=True, kw_only=True)
class SpotlightRecord(Record):
    """Whether Spotlight indexes the volumes of the machine."""

    kind: ClassVar[str] = "spotlight"

    indexing: bool
    """Index every volume and answer searches, as macOS does by default."""

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("spotlight",)

    @property
    def id(self) -> str:
        return "spotlight"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the indexing state once per machine."""
        _state(scope)

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(_FACT_KEY)
        current = planned if planned is not None else _state(scope)
        shown, desired = _shown(current), _shown(self.indexing)
        if current is self.indexing or (current is None and self.indexing):
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        scope.facts.planned[_FACT_KEY] = self.indexing
        if self.indexing:
            steps: tuple[Step, ...] = (
                Step((MDUTIL, "-a", "-i", "on"), root=True),
                Step((MDUTIL, "-a", "-E"), root=True),
            )
        else:
            steps = (Step((MDUTIL, "-a", "-d"), root=True),)
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )
