"""Time Machine records: automatic backups, destinations and exclusions.

```{code-block} toml
[[time-machine]]
enabled = true
root = true
roles = ["base"]

[[time-machine-destination]]
url = "smb://alice@nas.lan/orchard-backups"
password = "keychain:orchard-backups"
root = true
roles = ["server"]

[[time-machine-exclusion]]
path = "/Users/Shared/Orchard/Cache"
root = true
roles = ["desktop"]
```

The fact is the property list of `tmutil destinationinfo -X`, and the
preferences of Time Machine, read once per machine. Each change runs `tmutil`
as root.

A destination is an SMB or AFP share, found by its URL among the destinations
of the machine. An AFP share is an error from {data}`AFP_REMOVED` on, where
macOS ships no AFP client. A record with a `password` adds a missing
destination with `tmutil setdestination -a -p`, which reads the password of the
share on stdin. Without a `password`, a missing destination is blocked, for
System Settings to add with its password. A destination that names a person or
a network belongs to a machine file of the inventory.

On macOS 27.2.1, `tmutil setdestination -p` read the password from stdin when
no terminal was attached. With a password on stdin, `NetAuthSysAgent` logged
the URL of the share with a masked password. With an empty stdin, `tmutil`
exited 1 after its prompt, before it opened a connection. Over SSH, `tmutil`
saved a password typed at its prompt.

An exclusion is a fixed path, which `tmutil addexclusion -p` keeps in the
`SkipPaths` of the preferences: it holds before the folder exists, unlike the
exclusion that `tmutil` stores on the folder itself. On a host of virtual
machines, exclude their disks: a backup of a running disk can damage it.

On macOS 27.3.1, the manual page of `tmutil` says that `addexclusion -p` needs
root and full disk access, as do `setdestination`, `enable` and `disable`. A
report on macOS 13.2 says that the exclusion that `tmutil` stores on an item
needs no root: `addexclusion` without `-p` sets the extended attribute
`com.apple.metadata:com_apple_backup_excludeItem` on it. The same report says
that `addexclusion` and `removeexclusion` exit with 0 when they change nothing.
A setup script of August 2026 for macOS 26 says that a second `addexclusion -p`
of the same volume fails, and prints `POSIXError Code=22` on the standard
output: no test checked it.

A report of 2026 says that `tmutil isexcluded` prints the same result for an
exclusion on the item and for a fixed path. On macOS 27.3.1, it printed
`[Excluded]` for a fixed path of `SkipPaths`, and its `-X` output held only
`Path` and `IsExcluded`. So the records read `SkipPaths`, which lists the fixed
paths alone.

"""

from __future__ import annotations

import plistlib
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record, macos_matches
from ..secrets import SecretReference
from .defaults import DEFAULTS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


AFP_REMOVED: Final = "27.0.1"
"""The first version of macOS with no AFP client.

The catalog of services marks the AFP daemons, like `com.apple.afpfs_afpLoad`,
removed from this version. macOS 27.2.1 has no `mount_afp` and no AFP plugin of
NetFS either.
"""

TMUTIL: Final = "/usr/bin/tmutil"

PREFERENCES: Final = "/Library/Preferences/com.apple.TimeMachine"
"""The preferences of Time Machine, for all accounts."""

_FACT_KEY: Final = ("time-machine",)


@dataclass(frozen=True)
class TimeMachineState:
    """What a machine holds of Time Machine."""

    auto_backup: bool
    """Whether backups run on their own."""

    urls: frozenset[str]
    """The URLs of the network destinations."""

    skip_paths: frozenset[str]
    """The fixed paths that backups leave out."""


def _plist(text: str) -> dict[str, Any]:
    """A property list as a dictionary, or an empty one when it does not load."""
    try:
        document = plistlib.loads(text.encode("UTF-8"))
    except (plistlib.InvalidFileException, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def _read(scope: Scope) -> TimeMachineState:
    """Read the destinations and the preferences in one round trip."""
    destinations, preferences = scope.target.run_batch([
        (TMUTIL, "destinationinfo", "-X"),
        (DEFAULTS, "export", PREFERENCES, "-"),
    ])
    info = _plist(destinations.stdout) if destinations.ok else {}
    settings = _plist(preferences.stdout) if preferences.ok else {}
    return TimeMachineState(
        auto_backup=bool(settings.get("AutoBackup")),
        urls=frozenset(
            destination["URL"]
            for destination in info.get("Destinations", [])
            if isinstance(destination, dict) and "URL" in destination
        ),
        skip_paths=frozenset(
            path for path in settings.get("SkipPaths", []) if isinstance(path, str)
        ),
    )


def _state(scope: Scope) -> TimeMachineState:
    return scope.facts.value(_FACT_KEY, lambda: _read(scope))


class _TimeMachineBase(Record):
    """What the Time Machine records share: one read, and changes as root."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.root:
            msg = "Time Machine changes run as root: add root = true."
            raise ValueError(msg)

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the state of Time Machine once per machine."""
        _state(scope)


@dataclass(frozen=True, kw_only=True)
class TimeMachineRecord(_TimeMachineBase):
    """Whether backups run on their own."""

    kind: ClassVar[str] = "time-machine"

    enabled: bool
    """Run backups on their own, as `tmutil enable` does."""

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("time-machine",)

    @property
    def id(self) -> str:
        return "time-machine"

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(("time-machine", "auto"))
        current = planned if planned is not None else _state(scope).auto_backup
        shown, desired = _on_off(current), _on_off(self.enabled)
        if current is self.enabled:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        scope.facts.planned[("time-machine", "auto")] = self.enabled
        verb = "enable" if self.enabled else "disable"
        return scope.outcome(
            self,
            Status.CHANGE,
            current=shown,
            desired=desired,
            steps=(Step((TMUTIL, verb), root=True),),
        )


@dataclass(frozen=True, kw_only=True)
class TimeMachineDestinationRecord(_TimeMachineBase):
    """A network share that backups go to."""

    kind: ClassVar[str] = "time-machine-destination"

    url: str
    """The URL of the share, like `smb://alice@nas.lan/orchard-backups`."""

    password: str | None = None
    """The secret reference of the password of the share on the controller, like
    `keychain:orchard-backups`. Without it, a missing destination is blocked."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.url.startswith(("smb://", "afp://")):
            msg = f"url {self.url!r} must be an smb:// or afp:// share."
            raise ValueError(msg)
        if self.password is not None:
            SecretReference.parse(self.password)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("time-machine-destination", self.url)

    @property
    def id(self) -> str:
        return f"time-machine-destination:{self.url}"

    def resolve(self, scope: Scope) -> Outcome:
        if self.url.startswith("afp://"):
            version = scope.facts.basics().get("macos-version")
            if not version:
                return scope.outcome(self, Status.ERROR, note="Unknown macOS version.")
            if macos_matches(version, f">={AFP_REMOVED}"):
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"macOS {version} has no AFP client: back up to an"
                    " smb:// share.",
                )
        if self.url in _state(scope).urls:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        if self.password is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired="present",
                note="Add the share in System Settings > General > Time Machine, with"
                " its password, or give the record the password of the share.",
            )
        try:
            secret = SecretReference.parse(self.password).reveal()
        except LookupError as ex:
            return scope.outcome(self, Status.ERROR, note=str(ex))
        step = Step(
            (TMUTIL, "setdestination", "-a", "-p", self.url),
            root=True,
            input=f"{secret}\n",
            secrets=(secret,),
        )
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="present", steps=(step,)
        )


@dataclass(frozen=True, kw_only=True)
class TimeMachineExclusionRecord(_TimeMachineBase):
    """A fixed path that backups leave out."""

    kind: ClassVar[str] = "time-machine-exclusion"

    path: str
    """The absolute path to leave out, which may not exist yet."""

    def __post_init__(self) -> None:
        super().__post_init__()
        parts = self.path.split("/")
        if not self.path.startswith("/") or ".." in parts or self.path == "/":
            msg = f"refuses the path {self.path!r}: give an absolute path, not /."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("time-machine-exclusion", self.path)

    @property
    def id(self) -> str:
        return f"time-machine-exclusion:{self.path}"

    def resolve(self, scope: Scope) -> Outcome:
        key = ("time-machine-exclusion", self.path)
        excluded = scope.facts.planned.get(key) or self.path in _state(scope).skip_paths
        if excluded:
            return scope.outcome(
                self, Status.OK, current="excluded", desired="excluded"
            )
        scope.facts.planned[key] = True
        return scope.outcome(
            self,
            Status.CHANGE,
            current="included",
            desired="excluded",
            steps=(Step((TMUTIL, "addexclusion", "-p", self.path), root=True),),
        )


def _on_off(enabled: bool) -> str:
    return "on" if enabled else "off"
