"""Location service records: the System Services of Location Services.

```{code-block} toml
[[location-service]]
service = "mac-analytics"
authorized = false
root = true
roles = ["base"]
```

`service` names a row of System Settings > Privacy & Security > Location
Services > System Services, and `authorized` is its switch. Each name is the
label of the row in kebab case, like `significant-locations-and-routes`:
{data}`SERVICES` lists them.

`locationd` keeps each switch as the boolean `Authorized` of one entry of
`/var/db/locationd/clients.plist`, keyed by the bundle of the service, like
`root:p/System/Library/LocationBundles/CarbonAnalytics.bundle:`. Only root
reads that file. On macOS 27.2.1, each of the 9 rows of the sheet read back to
exactly one entry, and an entry may hold no `Authorized` key until a switch is
set. An entry appears once the service first asks for the location: a record of
a service without one is blocked.

Reports of OS X 10.10 and macOS 10.12 show keys of two other forms:
`com.apple.locationd.bundle-{path}` for a bundle of the system, and
`com.apple.locationd.executable-{path}` for a program. On macOS 10.12, the
key of the *Siri & Dictation* row was
`com.apple.locationd.bundle-/System/Library/PrivateFrameworks/AssistantServices.framework`.
On OS X 10.10, the entry of a program built on the Mac held its code directory
hash in `Requirement`, like `cdhash H"{hash}"`. On macOS 27.3.1, the binary of
`locationd` still carries both prefixes, and names like
`com.apple.locationd.bundle-/System/Library/LocationBundles/Traffic.bundle`. A
report on macOS 10.12 says that a change made with `defaults` needed a
`killall -9` of `cfprefsd` and of `locationd` before `launchctl load` started
`locationd` again.

The change writes `Authorized` in place, which keeps the owner `_locationd` and
the mode of the file, then stops `locationd`, which launchd starts again at
once. On macOS 27.2.1 with SIP off, a running `locationd` did not read the file
again, and it kept the new value after the restart: it writes nothing back when
it stops. On macOS 27.3 with SIP on, the change held too: launchd started
`locationd` again 3 seconds later, and it logged `System service group contains
Denied entity` for the rows turned off. `timed` lost the location while
`locationd` stopped, and got it back less than a second after the start. The
setter of CoreLocation refuses even root, for want of an entitlement:
`#Spi, connecting process isn't entitled, they shall not pass`.

While Location Services are off, the sheet shows each row off, whatever its
switch holds.

The kind does not clear the history of *Significant locations & routes*.
`RTRoutineManager` of CoreRoutine has `clearRoutineWithHandler:`, but on macOS
27.3, `routined` refused a client without library validation: `Client does not
have library validation enabled.` A copy of that client signed ad hoc with the
`runtime` and `library` flags crashed with exit code 139.
"""

from __future__ import annotations

import plistlib
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .login_items import OSASCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


CLIENTS: Final = "/var/db/locationd/clients.plist"
"""The authorizations of the clients of `locationd`, each one keyed by its
bundle."""

KILLALL: Final = "/usr/bin/killall"
"""Stops `locationd`, which launchd starts again: `KeepAlive` holds it."""

PLUTIL: Final = "/usr/bin/plutil"
"""Prints `clients.plist` as XML, which `plistlib` reads."""

SERVICES: Final = {
    "alerts-and-shortcuts-automations": "LocationBundles/DoNotDisturb.bundle",
    "find-my-mac": "PrivateFrameworks/FindMyDevice.framework",
    "home": "PrivateFrameworks/HomeKitDaemon.framework",
    "mac-analytics": "LocationBundles/CarbonAnalytics.bundle",
    "networking-and-wireless": "PrivateFrameworks/WirelessDiagnostics.framework",
    "setting-time-zone": "LocationBundles/TimeZone.bundle",
    "significant-locations-and-routes": "LocationBundles/Routine.bundle",
    "suggestions-and-search": "PrivateFrameworks/CoreParsec.framework",
    "system-customization": "LocationBundles/CountryTracker.bundle",
}
"""The bundle of each row, under `/System/Library/`, by the name of its record.

*Networking and wireless* is Apple Wireless Diagnostics, and *System
customization* is the bundle that names itself `Regulatory Domain`.
"""

AUTHORIZE_SCRIPT: Final = """\
ObjC.import("Foundation");
function run(argv) {
  const [path, key, value] = argv;
  if (value !== "true" && value !== "false") {
    throw new Error(`Authorized is true or false, not ${value}.`);
  }
  const data = $.NSData.dataWithContentsOfFile(path);
  if (data.isNil()) {
    throw new Error(`Cannot read ${path}.`);
  }
  // 2 is NSPropertyListMutableContainersAndLeaves.
  const clients = $.NSPropertyListSerialization
    .propertyListWithDataOptionsFormatError(data, 2, null, null);
  if (clients.isNil()) {
    throw new Error(`${path} holds no property list.`);
  }
  const entry = clients.objectForKey(key);
  if (entry.isNil()) {
    throw new Error(`${path} has no entry ${key}.`);
  }
  entry.setObjectForKey($.NSNumber.numberWithBool(value === "true"), "Authorized");
  // 200 is NSPropertyListBinaryFormat_v1_0, the format of the file.
  const updated = $.NSPropertyListSerialization
    .dataWithPropertyListFormatOptionsError(clients, 200, 0, null);
  // 0 writes in place: the file keeps its owner and its mode.
  if (updated.isNil() || !updated.writeToFileOptionsError(path, 0, null)) {
    throw new Error(`Cannot write ${path}.`);
  }
}
"""
"""Set `Authorized` in one entry of `clients.plist`. Arguments: the path of the
file, the key of the entry, then `true` or `false`."""

_FACT: Final = ("location-service", CLIENTS)
"""The key of the clients of `locationd` in the facts of a machine."""


def client_key(service: str) -> str:
    """The key of the entry of a service in `clients.plist`."""
    return f"root:p/System/Library/{SERVICES[service]}:"


def _read(scope: Scope) -> dict[str, Any]:
    """Read the clients of `locationd`, as root.

    :return: the entries under `clients`, or an `error` note.
    """
    result = scope.target.run_batch(
        [(PLUTIL, "-convert", "xml1", "-o", "-", CLIENTS)], root=True
    )[0]
    if not result.ok:
        output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
        return {"error": f"plutil did not read {CLIENTS}: {output}"}
    try:
        clients = plistlib.loads(result.stdout.encode("UTF-8"))
    except (plistlib.InvalidFileException, ValueError) as ex:
        return {"error": f"{CLIENTS} holds no property list: {ex}"}
    if not isinstance(clients, dict):
        return {"error": f"{CLIENTS} holds no dictionary."}
    return {"clients": clients}


def _shown(value: Any) -> str:
    """A state of the switch, for the report."""
    if not isinstance(value, bool):
        return "unset"
    return "on" if value else "off"


@dataclass(frozen=True, kw_only=True)
class LocationServiceRecord(Record):
    """Whether a System Service of Location Services may use the location."""

    kind: ClassVar[str] = "location-service"

    service: str
    """The row of the sheet, as a key of {data}`SERVICES`."""

    authorized: bool
    """Whether the service may use the location."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.service not in SERVICES:
            msg = f"service {self.service!r} is not one of {', '.join(SERVICES)}."
            raise ValueError(msg)
        if not isinstance(self.authorized, bool):
            msg = f"authorized takes true or false, not {self.authorized!r}."
            raise TypeError(msg)
        if not self.root:
            msg = f"only root reads {CLIENTS}: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("location-service", self.service)

    @property
    def id(self) -> str:
        return f"location-service:{self.service}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the clients once per machine."""
        scope.facts.value(_FACT, lambda: _read(scope))

    def resolve(self, scope: Scope) -> Outcome:
        state = scope.facts.value(_FACT, lambda: _read(scope))
        if "error" in state:
            return scope.outcome(self, Status.ERROR, note=state["error"])
        key = client_key(self.service)
        entry = state["clients"].get(key)
        desired = _shown(self.authorized)
        if not isinstance(entry, dict):
            return scope.outcome(
                self,
                Status.BLOCKED,
                desired=desired,
                note=f"No entry {key} in {CLIENTS}: locationd adds it when the"
                " service first asks for the location.",
            )
        value = entry.get("Authorized")
        current = _shown(value)
        if value is self.authorized:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        steps = (
            Step(
                (
                    OSASCRIPT,
                    "-l",
                    "JavaScript",
                    "-e",
                    AUTHORIZE_SCRIPT,
                    CLIENTS,
                    key,
                    "true" if self.authorized else "false",
                ),
                root=True,
            ),
            # A running locationd reads the file only when it starts. Exit code 1
            # means that it did not run: it reads the file when it starts.
            Step((KILLALL, "locationd"), root=True, ok_codes=frozenset({0, 1})),
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=steps
        )
