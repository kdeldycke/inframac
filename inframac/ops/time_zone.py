"""Time zone records: whether macOS sets the time zone from the location.

```{code-block} toml
[[time-zone]]
automatic = false
root = true
roles = ["server"]
```

`automatic` is the switch *Set time zone automatically using your current
location* of System Settings > General > Date & Time.

`timed` holds that switch, as `TMAutomaticTimeZoneEnabled` in its own
preferences, `/var/db/timed/Library/Preferences/com.apple.timed.plist`. The fact
is the answer of `TMIsAutomaticTimeZoneEnabled` of the private CoreTime
framework, which `timed` gives to any account. The change calls
`TMSetAutomaticTimeZoneEnabled` as root: `timed` takes it from root, or from a
client with its private entitlement, like the Date & Time pane. On macOS 27.3, it
refused the same call from an administrator with `Client lacks authorization`. A
JavaScript for Automation script calls both functions, so neither needs the
Command Line Tools.

The key `Active` of `/Library/Preferences/com.apple.timezone.auto`, which older
setups write, does nothing on macOS 27.2.1: `timed` reported the switch off with
that key at `1`, also after a restart of `timed`.

A setup script of 2019 also writes `TMAutomaticTimeZoneEnabled` to the file of
`timed` with `defaults write`, as root, with `TMAutomaticTimeOnlyEnabled` beside
it. On macOS 27.3.1, `timed` carries both keys, and the folder of that file
belongs to `_timed`, with mode 750.

When the switch turns on, `timed` looks up the zone of the location at once.
That needs Location Services, with *Setting time zone* on in their System
Services: on macOS 27.3, with that service off, `timed` logged
`TZ,setSourceUnavailable,src,Location` and kept the zone, then set the zone of
the location as soon as the service went on. No record reads or sets that
service: `locationd` keeps it in its own store.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .login_items import OSASCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


CORE_TIME_FUNCTIONS: Final = """\
$.NSBundle.bundleWithPath(
  "/System/Library/PrivateFrameworks/CoreTime.framework"
).load;
ObjC.bindFunction("TMIsAutomaticTimeZoneEnabled", ["bool", []]);
ObjC.bindFunction("TMSetAutomaticTimeZoneEnabled", ["void", ["bool"]]);
"""
"""The functions of CoreTime that both scripts call.

The script loads CoreTime by its path, since `ObjC.import` finds only public
frameworks.
"""

AUTOMATIC_READ_SCRIPT: Final = (
    CORE_TIME_FUNCTIONS
    + """\
function run() {
  return String($.TMIsAutomaticTimeZoneEnabled());
}
"""
)
"""Print `true` or `false`: whether the time zone follows the location."""

AUTOMATIC_WRITE_SCRIPT: Final = (
    CORE_TIME_FUNCTIONS
    + """\
function run(argv) {
  const [value] = argv;
  if (value !== "true" && value !== "false") {
    throw new Error(`Automatic is true or false, not ${value}.`);
  }
  $.TMSetAutomaticTimeZoneEnabled(value === "true");
}
"""
)
"""Turn the automatic time zone on or off. Argument: `true` or `false`.

The setter returns nothing, and `timed` ignores a caller that it does not
authorize: the read-back of the run tells whether the change held.
"""


def _read(scope: Scope) -> dict[str, Any]:
    """Ask `timed` whether the time zone follows the location.

    :return: the switch under `automatic`, or an `error` note.
    """
    result = scope.target.run_batch([
        (OSASCRIPT, "-l", "JavaScript", "-e", AUTOMATIC_READ_SCRIPT)
    ])[0]
    answer = result.stdout.strip()
    if not result.ok:
        output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
        return {
            "error": f"The script of the time zone exited with {result.returncode}:"
            f" {output}"
        }
    if answer not in {"true", "false"}:
        return {
            "error": "Cannot read the answer of the script of the time zone:"
            f" {answer[:200]}"
        }
    return {"automatic": answer == "true"}


def _shown(value: bool) -> str:
    """A state of the switch, for the report."""
    return "on" if value else "off"


@dataclass(frozen=True, kw_only=True)
class TimeZoneRecord(Record):
    """Whether macOS sets the time zone from the location of the machine."""

    kind: ClassVar[str] = "time-zone"

    automatic: bool
    """Whether the time zone follows the location."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.automatic, bool):
            msg = f"automatic takes true or false, not {self.automatic!r}."
            raise TypeError(msg)
        if not self.root:
            msg = "timed takes the switch from root only: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("time-zone", "automatic")

    @property
    def id(self) -> str:
        return "time-zone:automatic"

    def resolve(self, scope: Scope) -> Outcome:
        state = scope.facts.value(("time-zone", "automatic"), lambda: _read(scope))
        if "error" in state:
            return scope.outcome(self, Status.ERROR, note=state["error"])
        current = _shown(state["automatic"])
        desired = _shown(self.automatic)
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        step = Step(
            (
                OSASCRIPT,
                "-l",
                "JavaScript",
                "-e",
                AUTOMATIC_WRITE_SCRIPT,
                "true" if self.automatic else "false",
            ),
            root=True,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=(step,)
        )
