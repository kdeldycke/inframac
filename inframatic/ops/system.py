"""System records: the power settings of `pmset`.

```{code-block} toml
[[power]]
supply = "ac"
setting = "sleep"
value = 0
roles = ["server"]
```

`supply` is `ac` for the charger, `battery`, or `all` for both. The fact is the
output of `pmset -g custom`, read once per machine. A Mac without a battery has
no battery settings: there, a `battery` record is skipped.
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


PMSET: Final = "/usr/bin/pmset"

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
        planned = scope.facts.planned.get(("power", self.setting))
        values = {
            name: planned.get(name, sections[name].get(self.setting))
            if planned
            else sections[name].get(self.setting)
            for name in present
        }
        current = ", ".join(sorted({value or "unset" for value in values.values()}))
        if all(value == desired for value in values.values()):
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        scope.facts.planned.setdefault(("power", self.setting), {}).update(
            dict.fromkeys(present, desired)
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current,
            desired=desired,
            steps=(Step((PMSET, flag, self.setting, desired), root=True),),
        )
