"""System records: the names of a machine, its rights and its power settings.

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
"""

from __future__ import annotations

import plistlib
import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .defaults import DEFAULTS, holds_value, show

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


PMSET: Final = "/usr/bin/pmset"

SCUTIL: Final = "/usr/sbin/scutil"

SMB_SERVER: Final = "/Library/Preferences/SystemConfiguration/com.apple.smb.server"
"""The preferences of the SMB server, which hold its NetBIOS name."""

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
"""What each name may hold, beyond `ComputerName`, which takes any text."""

NOT_SET: Final = "not set"
"""How the report shows a name that the machine does not hold."""

_NAMES_KEY: Final = ("machine-name",)

SECURITY: Final = "/usr/bin/security"

PLIST_RE: Final = re.compile(r"<\?xml.*?</plist>", re.DOTALL)
"""The property list in the output of `security authorizationdb read`, which
prints `YES (0)` after it."""

SUPPLIES: Final[dict[str, tuple[tuple[str, ...], str]]] = {
    "ac": (("AC Power",), "-c"),
    "battery": (("Battery Power",), "-b"),
    "all": (("AC Power", "Battery Power"), "-a"),
}
"""The sections of `pmset -g custom` that each supply reads, and its flag."""

_FACT_KEY: Final = ("power",)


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


def _read_names(scope: Scope) -> dict[str, str]:
    """Read the four names in one round trip."""
    commands: list[tuple[str, ...]] = [(SCUTIL, "--get", name) for name in SCUTIL_NAMES]
    commands.append((DEFAULTS, "export", SMB_SERVER, "-"))
    results = scope.target.run_batch(commands)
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
        scope.facts.value(_NAMES_KEY, lambda: _read_names(scope))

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
            else scope.facts.value(_NAMES_KEY, lambda: _read_names(scope))[self.setting]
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
            return ", ".join(definition.get("rule", [])) or str(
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
