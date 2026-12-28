"""Display records: the settings of the screens of a machine.

```{code-block} toml
[[display]]
screens = "external"
auto-brightness = false
when = ["external-display"]
gates = ["gui-session"]
roles = ["desktop", "owner"]
```

`screens` is `external`, for every screen but the built-in one, or `built-in`,
for the screen of a laptop or an iMac. `auto-brightness` is the switch
*Automatically adjust brightness* of System Settings > Displays, on each of
these screens that has a light sensor. A screen without a light sensor has no
such switch, and a record whose screens all lack one is skipped.

The fact is the answer of the private DisplayServices framework for each screen
that `NSScreen` lists, read once per account by a JavaScript for Automation
script. The script runs in the session at the screen, so a record names the
`gui-session` gate, and a script that lists no screen at all is an error. On
macOS 27.3.1, `NSScreen` still listed the two screens of a laptop in display
sleep, and the script read both of them. `CGGetActiveDisplayList` leaves such
screens out. On macOS 27.3, DisplayServices reads and sets the switch of an
external screen without root and without an entitlement, and `system_profiler
SPDisplaysDataType` then shows the new value. Neither script needs the Screen
Recording permission: on macOS 27.3, both worked from a terminal with that
permission off.

`DisplayServicesAmbientLightCompensationEnabled` returns a status, and writes
the state of the switch through a pointer to a `bool`. On macOS 27.3, a call
without the pointer crashed the process that made it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, ClassVar, Final, TypeGuard

from ..engine.plan import Status, Step
from ..engine.records import Record
from .login_items import OSASCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


SCREENS: Final = ("external", "built-in")
"""The values of `screens`."""

SCREEN_FUNCTIONS: Final = """\
ObjC.import("AppKit");
ObjC.import("CoreGraphics");
$.NSBundle.bundleWithPath(
  "/System/Library/PrivateFrameworks/DisplayServices.framework"
).load;
ObjC.bindFunction("CGDisplayIsBuiltin", ["bool", ["unsigned int"]]);
ObjC.bindFunction(
  "DisplayServicesHasAmbientLightCompensation", ["bool", ["unsigned int"]]
);
ObjC.bindFunction(
  "DisplayServicesAmbientLightCompensationEnabled",
  ["int", ["unsigned int", "bool *"]]
);
ObjC.bindFunction(
  "DisplayServicesEnableAmbientLightCompensation",
  ["int", ["unsigned int", "bool"]]
);
const listScreens = () => ObjC.unwrap($.NSScreen.screens).map(screen => {
  const id = ObjC.unwrap(
    screen.deviceDescription.objectForKey("NSScreenNumber")
  );
  return {
    id,
    builtIn: Boolean($.CGDisplayIsBuiltin(id)),
    sensor: Boolean($.DisplayServicesHasAmbientLightCompensation(id)),
  };
});
const check = (name, id, status) => {
  if (status !== 0) {
    throw new Error(`${name} answered ${status} for screen ${id}.`);
  }
};
"""
"""The functions that both scripts call, and a list of the screens.

The script loads DisplayServices by its path, since `ObjC.import` finds only
public frameworks.
"""

SCREENS_SCRIPT: Final = (
    SCREEN_FUNCTIONS
    + """\
function run() {
  return JSON.stringify(listScreens().map(screen => {
    if (screen.sensor) {
      const enabled = Ref();
      check(
        "DisplayServicesAmbientLightCompensationEnabled",
        screen.id,
        $.DisplayServicesAmbientLightCompensationEnabled(screen.id, enabled)
      );
      screen.autoBrightness = Boolean(enabled[0]);
    }
    return screen;
  }));
}
"""
)
"""Print each screen as JSON: its `id`, whether it is `builtIn`, whether it has a
light `sensor`, and the state of its `autoBrightness` when it has one."""

AUTO_BRIGHTNESS_SCRIPT: Final = (
    SCREEN_FUNCTIONS
    + """\
function run(argv) {
  const [screens, value] = argv;
  if (screens !== "external" && screens !== "built-in") {
    throw new Error(`Unknown screens ${screens}.`);
  }
  if (value !== "true" && value !== "false") {
    throw new Error(`Auto-brightness is true or false, not ${value}.`);
  }
  for (const screen of listScreens()) {
    if (!screen.sensor || screen.builtIn !== (screens === "built-in")) continue;
    check(
      "DisplayServicesEnableAmbientLightCompensation",
      screen.id,
      $.DisplayServicesEnableAmbientLightCompensation(screen.id, value === "true")
    );
  }
}
"""
)
"""Set the auto-brightness of each screen of a kind that has a light sensor.
Arguments: `external` or `built-in`, then `true` or `false`."""


def _answer_holds(screens: Any) -> TypeGuard[list[dict[str, Any]]]:
    """Whether `screens` has the shape of an answer of {data}`SCREENS_SCRIPT`."""
    if not isinstance(screens, list):
        return False
    for screen in screens:
        if not isinstance(screen, dict) or not isinstance(screen.get("id"), int):
            return False
        if not all(isinstance(screen.get(key), bool) for key in ("builtIn", "sensor")):
            return False
        if screen["sensor"] and not isinstance(screen.get("autoBrightness"), bool):
            return False
    return True


def _read(scope: Scope) -> dict[str, Any]:
    """Ask DisplayServices for the screens of the session of the account.

    :return: the answer of {data}`SCREENS_SCRIPT` under `screens`, or an
        `error` note.
    """
    result = scope.target.run_batch(
        [(OSASCRIPT, "-l", "JavaScript", "-e", SCREENS_SCRIPT)],
        account=scope.run_as,
    )[0]
    if not result.ok:
        output = (result.stderr or result.stdout).strip()[:200]
        return {
            "error": f"The script of the screens exited with {result.returncode}:"
            f" {output}"
        }
    try:
        screens = json.loads(result.stdout)
    except ValueError:
        screens = None
    if not _answer_holds(screens):
        return {
            "error": "Cannot read the answer of the script of the screens:"
            f" {result.stdout[:200]}"
        }
    if not screens:
        return {
            "error": "NSScreen lists no screen: the script runs outside the session"
            " at the screen."
        }
    return {"screens": screens}


def _shown(value: bool) -> str:
    """A state of the switch, for the report."""
    return "on" if value else "off"


@dataclass(frozen=True, kw_only=True)
class DisplayRecord(Record):
    """A setting of the external screens of a machine, or of its built-in one."""

    kind: ClassVar[str] = "display"

    screens: str
    """`external` or `built-in`."""

    auto_brightness: bool
    """Whether the brightness of each of these screens follows its light sensor."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.screens not in SCREENS:
            msg = f"screens {self.screens!r} is not one of {', '.join(SCREENS)}."
            raise ValueError(msg)
        if not isinstance(self.auto_brightness, bool):
            msg = f"auto-brightness takes true or false, not {self.auto_brightness!r}."
            raise TypeError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("display", self.screens, "auto-brightness")

    @property
    def id(self) -> str:
        return f"display:{self.screens}:auto-brightness"

    def resolve(self, scope: Scope) -> Outcome:
        state = scope.facts.value(("display", scope.account), lambda: _read(scope))
        if "error" in state:
            return scope.outcome(self, Status.ERROR, note=state["error"])
        built_in = self.screens == "built-in"
        values = {
            screen["autoBrightness"]
            for screen in state["screens"]
            if screen["sensor"] and screen["builtIn"] == built_in
        }
        if not values:
            return scope.outcome(
                self,
                Status.SKIPPED,
                note=f"No {self.screens} screen with a light sensor.",
            )
        current = ", ".join(sorted(_shown(value) for value in values))
        desired = _shown(self.auto_brightness)
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        step = Step(
            (
                OSASCRIPT,
                "-l",
                "JavaScript",
                "-e",
                AUTO_BRIGHTNESS_SCRIPT,
                self.screens,
                "true" if self.auto_brightness else "false",
            ),
            account=scope.run_as,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=(step,)
        )
