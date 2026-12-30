"""System records: the names of a machine, its rights, its power and charging.

```{code-block} toml
[[machine-name]]
setting = "LocalHostName"
root = true
roles = ["base"]
```

`setting` is `ComputerName`, `HostName` or `LocalHostName`, which `scutil` sets,
or `NetBIOSName`, the name of the SMB server. `value` defaults to `{machine}`,
the name of the machine in the inventory, so the public records name no
machine. The fact is the output of `scutil --get` for each name, and the SMB
server's preferences, read once per machine. A name that is not set reads as
`not set`.

```{code-block} toml
[[authorization]]
right = "system.preferences"
root = true
roles = ["base"]

[authorization.values]
shared = false
group = "admin"
```

An `authorization` record sets a right of the authorization database: `rule`
points it at a rule by name, and `values` sets keys of its definition and keeps
the others. The fact is the output of `security authorizationdb read`, for
every right of a machine in one round trip.

```{code-block} toml
[[power]]
supply = "ac"
setting = "sleep"
value = 0
roles = ["server"]
```

`supply` is `ac` for the charger, `battery`, or `all` for both. The fact is the
output of `pmset -g custom`, read once per machine, which lists each setting
that the Mac has, with its value. A Mac without a battery has no battery
settings: there, a `battery` record is skipped. So is a setting that the list
leaves out, like `womp` in a virtual machine: `pmset` accepts the change, and
the setting stays unset.

`pmset -g` with no `custom` can add a note after a value. On macOS 27.3.1, its
`sleep` line ended with `(sleep prevented by` and the names of processes, like
`caffeinate` and `sharingd`. `pmset -g custom` printed no such note. A server
setup script for macOS 15.7.3 says that a value of `pmset -g` can read like
`1 (charged)`. `pmset -g` also prints header lines, which end with a colon. On
macOS 15.7.3 and on macOS 27.3.1, the settings in use come after the line
`Currently in use:`. On a laptop under macOS 27.3.1, the line
`System-wide power settings:` came before it, with `DestroyFVKeyOnStandby`
below.

`pmset` lists the energy mode as `powermode` on a Mac with High Power Mode: `0`
for Automatic, `1` for Low Power and `2` for High Power. On a Mac without it,
`pmset` lists the same setting as `lowpowermode`, and a `powermode` record is
skipped there.

```{code-block} toml
[[charging]]
setting = "limit"
value = 80
roles = ["base"]
```

`setting` is `limit`, the percentage that the battery charges to, from 80 to
100, where 100 turns the limit off, or `optimized`, whether optimized battery
charging is on. PowerUIAgent holds both. The fact is its answer to the client
of the private PowerUI framework, read once per machine by a JavaScript for
Automation script. On macOS 27.2.1, that client reads and sets both without root
and without an entitlement. PowerUIAgent answers a status for each feature: `0`
is off, and any other status counts as on, since PowerUIAgent also lifts a
limit until a date, then turns it back on by itself.

A Mac without a battery has neither setting: there, the record is skipped. A
PowerUIAgent that the client cannot reach answers that it supports neither, and
the getters of the client then crash `osascript`. So the script asks for the
support first, and a Mac with a battery whose PowerUIAgent answers no optimized
charging is an error.

Apple documents the charge limit from macOS 26.4, on Apple silicon only: System
Settings > Battery sets it from 80% to 100%. The Mac stops within a few percent
of the limit, and charges again once the charge drops more than 5% below it. It
sometimes charges to 100%, to calibrate the battery. A report says that the
*Set Battery Charge Limit* action of Shortcuts sets the limit too.

Reports on macOS 26.4 and later say that the limit holds through sleep and
restarts, and that a limit below the charge drains the battery to it, with the
charger in. On a Mac with an M4 under macOS 27.2, a limit at the charge held the
battery at no current. The same reports say that the client crashes on a limit
below 80, and that root sets such a limit: it writes `MCLFeatureState` and
`mclLimitValue` to the domain `com.apple.smartcharging.topoffprotection`, then
posts `com.apple.smartcharging.defaultschanged`. On macOS 27.3.1, the shared
cache carries both keys, and the property list of PowerUIAgent starts it on that
notification.
"""

from __future__ import annotations

import json
import plistlib
import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final, TypeGuard

from ..engine.plan import Status, Step
from ..engine.records import Record
from .defaults import DEFAULTS, holds_value, show
from .login_items import OSASCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope
    from ..transport.base import Target


PMSET: Final = "/usr/bin/pmset"

SCUTIL: Final = "/usr/sbin/scutil"

SMB_SERVER: Final = "/Library/Preferences/SystemConfiguration/com.apple.smb.server"
"""The preferences of the SMB server, which hold its NetBIOS name.

A report on macOS 15 says that a `defaults write` to this file failed from the
activation of a configuration tool that `launchd` ran. On macOS 27.3.1, the file
carries no flag, and its folder carries `sunlnk`, which only keeps the folder
from being deleted."""

SCUTIL_NAMES: Final = ("ComputerName", "HostName", "LocalHostName")
"""The names that `scutil --get` and `scutil --set` take."""

NETBIOS_NAME: Final = "NetBIOSName"
"""The key of the SMB server's NetBIOS name."""

MACHINE_PLACEHOLDER: Final = "{machine}"
"""Stands for the name of the machine in the inventory."""

NAME_RULES: Final[dict[str, tuple[re.Pattern[str], str]]] = {
    "LocalHostName": (
        re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"),
        "letters, digits and inner hyphens, 63 at most",
    ),
    "HostName": (
        re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$"),
        "letters, digits, inner hyphens and dots",
    ),
    NETBIOS_NAME: (
        re.compile(r"^[A-Za-z0-9!@#$%^&()_'{}.~-]{1,15}$"),
        "15 characters at most, with no space",
    ),
}
"""What each name may hold, beyond `ComputerName`, which takes any text.

A report of 2018, which names no version of macOS, set a `HostName` with a space
and an apostrophe. A mail client that looks up the output of `hostname` then
took about 30 seconds to start, and it started at once with a name of letters
and hyphens."""

NOT_SET: Final = "not set"
"""How the report shows a name that the machine does not hold."""

_NAMES_KEY: Final = ("machine-name",)

SECURITY: Final = "/usr/bin/security"

PLIST_RE: Final = re.compile(r"<\?xml.*?</plist>", re.DOTALL)
"""The property list in the output of `security authorizationdb read`, which
prints `YES (0)` after it."""

AC_POWER: Final = "AC Power"
"""The section of `pmset -g custom` that holds the settings of the charger."""

BATTERY_POWER: Final = "Battery Power"
"""The section of `pmset -g custom` that holds the settings of the battery, which
only a Mac with a battery lists."""

SUPPLIES: Final[dict[str, tuple[tuple[str, ...], str]]] = {
    "ac": ((AC_POWER,), "-c"),
    "battery": ((BATTERY_POWER,), "-b"),
    "all": ((AC_POWER, BATTERY_POWER), "-a"),
}
"""The sections of `pmset -g custom` that each supply reads, and its flag."""

_FACT_KEY: Final = ("power",)

CHARGING_SETTINGS: Final = {"limit": "charge limit", "optimized": "optimized charging"}
"""The settings of a `charging` record, with the name of each in the notes."""

CHARGE_LIMITS: Final = range(80, 101)
"""The charge limits that System Settings offers, in percent."""

NO_CHARGE_LIMIT: Final = 100
"""A limit of 100% charges the battery full: the limit is off."""

CHARGING_READ_SCRIPT: Final = """\
ObjC.import("Foundation");
function run() {
  const state = {limit: {supported: null}, optimized: {supported: null}};
  const bundle = $.NSBundle.bundleWithPath(
    "/System/Library/PrivateFrameworks/PowerUI.framework"
  );
  const Client = !bundle.isNil() && bundle.load
    ? $.NSClassFromString("PowerUISmartChargeClient")
    : $();
  if (Client.isNil()) return JSON.stringify(state);
  const client = Client.alloc.initWithClientName($("inframac"));
  const ask = (call) => {
    const error = Ref();
    const value = Number(call(error));
    if (error[0] && !error[0].isNil()) {
      throw new Error(error[0].localizedDescription.js);
    }
    return value;
  };
  if (client.respondsToSelector("isMCLSupported")) {
    state.limit = {supported: Boolean(client.isMCLSupported)};
    if (state.limit.supported) {
      state.limit.status = ask(error => client.isMCLCurrentlyEnabled(error));
      state.limit.percent = ask(error => client.getMCLLimitWithError(error));
    }
  }
  if (client.respondsToSelector("isOBCSupported")) {
    state.optimized = {supported: Boolean(client.isOBCSupported)};
    if (state.optimized.supported) {
      state.optimized.status = ask(
        error => client.isSmartChargingCurrentlyEnabled(error)
      );
    }
  }
  return JSON.stringify(state);
}
"""
"""Print the charge limit and optimized charging as JSON.

Each setting holds `supported`: `null` when this macOS has no client for it,
then the `status` of the feature, and the limit in `percent`.
"""

CHARGING_WRITE_SCRIPT: Final = """\
ObjC.import("Foundation");
function run(argv) {
  const [setting, value] = argv;
  const percent = Number(value);
  if (setting !== "limit" && setting !== "optimized") {
    throw new Error(`Unknown setting ${setting}.`);
  }
  if (
    setting === "limit"
    && !(Number.isInteger(percent) && percent >= 80 && percent <= 100)
  ) {
    throw new Error(`A charge limit runs from 80 to 100, not ${value}.`);
  }
  if (setting === "optimized" && value !== "true" && value !== "false") {
    throw new Error(`Optimized charging is true or false, not ${value}.`);
  }
  $.NSBundle.bundleWithPath(
    "/System/Library/PrivateFrameworks/PowerUI.framework"
  ).load;
  const client = $.NSClassFromString("PowerUISmartChargeClient").alloc
    .initWithClientName($("inframac"));
  const call = (name, invoke) => {
    const error = Ref();
    if (!invoke(error)) {
      const reason = error[0] && !error[0].isNil()
        ? error[0].localizedDescription.js
        : "no reason given";
      throw new Error(`${name} failed: ${reason}`);
    }
  };
  if (setting === "optimized") {
    if (value === "true") {
      call("enableSmartCharging", error => client.enableSmartCharging(error));
    } else {
      call("disableSmartCharging", error => client.disableSmartCharging(error));
    }
  } else if (percent === 100) {
    call("disableMCL", error => client.disableMCL(error));
  } else {
    call("enableMCL", error => client.enableMCL(error));
    call("setMCLLimit", error => client.setMCLLimitError(percent, error));
  }
}
"""
"""Set the charge limit or optimized charging. Arguments: `limit` and a
percentage from 80 to 100, or `optimized` and `true` or `false`.

The script checks its arguments before it loads the client: System Settings
offers no limit below 80.
"""

_CHARGING_KEY: Final = ("charging",)


def parse_custom(output: str) -> dict[str, dict[str, str]]:
    """The settings of each section of `pmset -g custom`.

    A line holds a setting name, which can have spaces, then its value.
    """
    sections: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in output.splitlines():
        if line.endswith(":") and not line.startswith(" "):
            current = sections.setdefault(line[:-1].strip(), {})
        elif current is not None and line.strip():
            parts = line.strip().rsplit(None, 1)
            if len(parts) == 2:
                current[parts[0]] = parts[1]
    return sections


def _read(scope: Scope) -> dict[str, dict[str, str]]:
    result = scope.target.run_batch([(PMSET, "-g", "custom")])[0]
    return parse_custom(result.stdout) if result.ok else {}


@dataclass(frozen=True, kw_only=True)
class PowerRecord(Record):
    """One power setting, for the charger, the battery, or both."""

    kind: ClassVar[str] = "power"

    supply: str
    """The power supply the setting applies to: `ac`, `battery` or `all`."""

    setting: str
    """The name `pmset` takes, like `sleep` or `womp`."""

    value: int | str
    """The value, like `0` for never."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.supply not in SUPPLIES:
            msg = f"supply {self.supply!r} is not one of {', '.join(SUPPLIES)}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("power", self.supply, self.setting)

    @property
    def id(self) -> str:
        return f"power:{self.supply}:{self.setting}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the settings once per machine."""
        scope.facts.value(_FACT_KEY, lambda: _read(scope))

    def resolve(self, scope: Scope) -> Outcome:
        sections = scope.facts.value(_FACT_KEY, lambda: _read(scope))
        names, flag = SUPPLIES[self.supply]
        present = [name for name in names if name in sections]
        desired = str(self.value)
        if not present:
            return scope.outcome(
                self,
                Status.SKIPPED,
                note=f"No {' or '.join(names)} settings on this machine.",
            )
        listed = [name for name in present if self.setting in sections[name]]
        if not listed:
            return scope.outcome(
                self,
                Status.SKIPPED,
                note=f"No {self.setting} setting on this machine: `pmset -g custom`"
                " does not list it.",
            )
        planned = scope.facts.planned.get(("power", self.setting))
        values = {
            name: planned.get(name, sections[name][self.setting])
            if planned
            else sections[name][self.setting]
            for name in listed
        }
        current = ", ".join(sorted(values.values()))
        if all(value == desired for value in values.values()):
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        scope.facts.planned.setdefault(("power", self.setting), {}).update(
            dict.fromkeys(listed, desired)
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current,
            desired=desired,
            steps=(Step((PMSET, flag, self.setting, desired), root=True),),
        )


def _read_charging(scope: Scope) -> dict[str, Any]:
    """Ask PowerUIAgent for the charge limit and optimized charging.

    :return: the answer of {data}`CHARGING_READ_SCRIPT`, or an `error` note.
    """
    result = scope.target.run_batch([
        (OSASCRIPT, "-l", "JavaScript", "-e", CHARGING_READ_SCRIPT)
    ])[0]
    if not result.ok:
        output = (result.stderr or result.stdout).strip()[:200]
        return {
            "error": f"The client of PowerUIAgent exited with {result.returncode}:"
            f" {output}"
        }
    try:
        state = json.loads(result.stdout)
    except ValueError:
        state = None
    if not _charging_answer_holds(state):
        return {
            "error": f"Cannot read the answer of PowerUIAgent: {result.stdout[:200]}"
        }
    return state


def _charging_answer_holds(state: Any) -> TypeGuard[dict[str, Any]]:
    """Whether `state` has the shape of an answer of {data}`CHARGING_READ_SCRIPT`.

    A supported setting holds its status, and the limit its percentage.
    """
    if not isinstance(state, dict):
        return False
    for setting in CHARGING_SETTINGS:
        entry = state.get(setting)
        if not isinstance(entry, dict) or entry.get("supported") not in {
            None,
            True,
            False,
        }:
            return False
        numbers = ("status", "percent") if setting == "limit" else ("status",)
        if entry["supported"] and not all(
            isinstance(entry.get(key), int) for key in numbers
        ):
            return False
    return True


@dataclass(frozen=True, kw_only=True)
class ChargingRecord(Record):
    """The charge limit of the battery, or its optimized charging."""

    kind: ClassVar[str] = "charging"

    setting: str
    """`limit` or `optimized`."""

    value: int | bool
    """For `limit`, a percentage from 80 to 100, where 100 turns the limit off.
    For `optimized`, whether optimized battery charging is on."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.setting not in CHARGING_SETTINGS:
            names = ", ".join(CHARGING_SETTINGS)
            msg = f"setting {self.setting!r} is not one of {names}."
            raise ValueError(msg)
        if self.setting == "limit" and (
            isinstance(self.value, bool)
            or not isinstance(self.value, int)
            or self.value not in CHARGE_LIMITS
        ):
            msg = (
                f"limit {self.value!r} is not a percentage from {CHARGE_LIMITS[0]}"
                f" to {CHARGE_LIMITS[-1]}."
            )
            raise ValueError(msg)
        if self.setting == "optimized" and not isinstance(self.value, bool):
            msg = f"optimized takes true or false, not {self.value!r}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("charging", self.setting)

    @property
    def id(self) -> str:
        return f"charging:{self.setting}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the settings once per machine, on a Mac with a battery only."""
        if BATTERY_POWER in scope.facts.value(_FACT_KEY, lambda: _read(scope)):
            scope.facts.value(_CHARGING_KEY, lambda: _read_charging(scope))

    def _shown(self, value: int | bool) -> str:
        """A value of the setting, for the report."""
        if self.setting == "limit":
            return f"{value}%"
        return "on" if value else "off"

    def resolve(self, scope: Scope) -> Outcome:
        name = CHARGING_SETTINGS[self.setting]
        if BATTERY_POWER not in scope.facts.value(_FACT_KEY, lambda: _read(scope)):
            return scope.outcome(
                self, Status.SKIPPED, note="No battery on this machine."
            )
        state = scope.facts.value(_CHARGING_KEY, lambda: _read_charging(scope))
        if "error" in state:
            return scope.outcome(self, Status.ERROR, note=state["error"])
        entry = state[self.setting]
        if entry["supported"] is None:
            return scope.outcome(
                self, Status.SKIPPED, note=f"This macOS has no client for the {name}."
            )
        if state["optimized"]["supported"] is False:
            return scope.outcome(
                self,
                Status.ERROR,
                note="PowerUIAgent did not answer, or answered that a Mac with a"
                " battery has no optimized charging.",
            )
        if not entry["supported"]:
            return scope.outcome(
                self, Status.SKIPPED, note=f"No {name} on this machine."
            )
        on = entry["status"] != 0
        if self.setting == "limit":
            current = self._shown(entry["percent"] if on else NO_CHARGE_LIMIT)
            argument = str(self.value)
        else:
            current = self._shown(on)
            argument = "true" if self.value else "false"
        desired = self._shown(self.value)
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        step = Step(
            (
                OSASCRIPT,
                "-l",
                "JavaScript",
                "-e",
                CHARGING_WRITE_SCRIPT,
                self.setting,
                argument,
            ),
            account=scope.run_as,
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=(step,)
        )


def read_names(target: Target) -> dict[str, str]:
    """Read the four names in one round trip, {data}`NOT_SET` for a missing one."""
    commands: list[tuple[str, ...]] = [(SCUTIL, "--get", name) for name in SCUTIL_NAMES]
    commands.append((DEFAULTS, "export", SMB_SERVER, "-"))
    results = target.run_batch(commands)
    names = {
        name: result.stdout.strip() if result.ok and result.stdout.strip() else NOT_SET
        for name, result in zip(SCUTIL_NAMES, results, strict=False)
    }
    names[NETBIOS_NAME] = NOT_SET
    if results[-1].ok:
        try:
            server = plistlib.loads(results[-1].stdout.encode("UTF-8"))
        except (plistlib.InvalidFileException, ValueError):
            server = {}
        if isinstance(server.get(NETBIOS_NAME), str):
            names[NETBIOS_NAME] = server[NETBIOS_NAME]
    return names


@dataclass(frozen=True, kw_only=True)
class MachineNameRecord(Record):
    """One name of the machine: on the network, at the screen, or for SMB."""

    kind: ClassVar[str] = "machine-name"

    setting: str
    """`ComputerName`, `HostName`, `LocalHostName` or `NetBIOSName`."""

    value: str = MACHINE_PLACEHOLDER
    """The name. `{machine}` stands for the name of the machine in the inventory."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.setting not in (*SCUTIL_NAMES, NETBIOS_NAME):
            names = ", ".join((*SCUTIL_NAMES, NETBIOS_NAME))
            msg = f"setting {self.setting!r} is not one of {names}."
            raise ValueError(msg)
        if not self.root:
            msg = "a machine name is set as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("machine-name", self.setting)

    @property
    def id(self) -> str:
        return f"machine-name:{self.setting}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the names once per machine."""
        scope.facts.value(_NAMES_KEY, lambda: read_names(scope.target))

    def resolve(self, scope: Scope) -> Outcome:
        desired = self.value.replace(MACHINE_PLACEHOLDER, scope.machine)
        rule = NAME_RULES.get(self.setting)
        if rule and not rule[0].match(desired):
            return scope.outcome(
                self,
                Status.ERROR,
                desired=desired,
                note=f"{self.setting} {desired!r} must hold {rule[1]}.",
            )
        planned = scope.facts.planned.get(("machine-name", self.setting))
        current = (
            planned
            if planned is not None
            else scope.facts.value(_NAMES_KEY, lambda: read_names(scope.target))[
                self.setting
            ]
        )
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        scope.facts.planned[("machine-name", self.setting)] = desired
        if self.setting == NETBIOS_NAME:
            argv: tuple[str, ...] = (
                DEFAULTS,
                "write",
                SMB_SERVER,
                NETBIOS_NAME,
                "-string",
                desired,
            )
        else:
            argv = (SCUTIL, "--set", self.setting, desired)
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current,
            desired=desired,
            steps=(Step(argv, root=True),),
        )


def _parse_right(output: str) -> dict[str, Any] | None:
    """The definition of a right, from the output of `authorizationdb read`."""
    match = PLIST_RE.search(output)
    if match is None:
        return None
    try:
        definition = plistlib.loads(match.group(0).encode("UTF-8"))
    except (plistlib.InvalidFileException, ValueError):
        return None
    return definition if isinstance(definition, dict) else None


def _read_rights(scope: Scope, rights: Sequence[str]) -> None:
    """Read the definition of each right in one round trip."""
    results = scope.target.run_batch([
        (SECURITY, "authorizationdb", "read", right) for right in rights
    ])
    for right, result in zip(rights, results, strict=True):
        scope.facts.store(("authorization", right), _parse_right(result.stdout))


@dataclass(frozen=True, kw_only=True)
class AuthorizationRecord(Record):
    """A right of the authorization database: a rule by name, or keys to set."""

    kind: ClassVar[str] = "authorization"

    right: str
    """The name of the right, like `system.login.screensaver`."""

    rule: str | None = None
    """The rule the right points to, like `use-login-window-ui`."""

    values: dict[str, Any] | None = None
    """Keys of the definition of the right, like `shared = false`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if (self.rule is None) == (self.values is None):
            msg = "an authorization record sets either a rule or values."
            raise ValueError(msg)
        if not self.root:
            msg = "a right is written as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("authorization", self.right)

    @property
    def id(self) -> str:
        return f"authorization:{self.right}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every right of `records` in one round trip."""
        _read_rights(
            scope,
            [
                record.right
                for record in records
                if isinstance(record, AuthorizationRecord)
            ],
        )

    def _shown(self, definition: dict[str, Any]) -> str:
        """The part of a definition that the record sets, for the report."""
        if self.rule is not None:
            return ", ".join(str(rule) for rule in definition.get("rule", [])) or str(
                definition.get("class", "")
            )
        assert self.values is not None
        return ", ".join(
            f"{key}={show(definition.get(key))}" for key in sorted(self.values)
        )

    def resolve(self, scope: Scope) -> Outcome:
        key = ("authorization", self.right)
        definition = scope.facts.planned.get(key)
        if definition is None:
            if not scope.facts.known(key):
                _read_rights(scope, [self.right])
            definition = scope.facts.value(key, lambda: None)
        if definition is None:
            return scope.outcome(
                self, Status.ERROR, note=f"Cannot read the right {self.right}."
            )
        if self.rule is not None:
            desired = {**definition, "class": "rule", "rule": [self.rule]}
            argv: tuple[str, ...] = (
                SECURITY,
                "authorizationdb",
                "write",
                self.right,
                self.rule,
            )
            content = None
            in_sync = definition.get("rule") == [self.rule]
        else:
            assert self.values is not None
            desired = {**definition, **self.values}
            argv = (SECURITY, "authorizationdb", "write", self.right)
            content = plistlib.dumps(desired).decode("UTF-8")
            in_sync = holds_value(definition, self.values)
        shown, wanted = self._shown(definition), self._shown(desired)
        if in_sync:
            return scope.outcome(self, Status.OK, current=shown, desired=wanted)
        scope.facts.planned[key] = desired
        return scope.outcome(
            self,
            Status.CHANGE,
            current=shown,
            desired=wanted,
            steps=(Step(argv, root=True, input=content),),
        )
