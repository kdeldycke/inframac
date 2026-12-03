"""Remote access records: Remote Login and Screen Sharing.

```{code-block} toml
[[remote-access]]
service = "screen-sharing"
enabled = true
roles = ["server"]
```

The fact of a service is its entry in `launchctl print-disabled system`, and
whether launchd runs it. A change enables and loads the service, or unloads and
disables it, as root.

Turning Remote Login off over SSH would cut the connection that carries the
run: the record is blocked, and the report says to do it at the machine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


LAUNCHCTL: Final = "/bin/launchctl"

SERVICES: Final[dict[str, tuple[str, str]]] = {
    "remote-login": ("com.openssh.sshd", "/System/Library/LaunchDaemons/ssh.plist"),
    "screen-sharing": (
        "com.apple.screensharing",
        "/System/Library/LaunchDaemons/com.apple.screensharing.plist",
    ),
}
"""The launchd label and the property list of each service."""

DISABLED_RE: Final = re.compile(r'^\s*"([^"]+)" => (\w+)$', re.MULTILINE)
"""A line of `launchctl print-disabled`, like `"com.openssh.sshd" => enabled`."""

DISABLED_WORDS: Final = {
    "disabled": True,
    "true": True,
    "enabled": False,
    "false": False,
}
"""How `launchctl print-disabled` says that a service is off, across versions."""

ALREADY_LOADED: Final = frozenset({0, 5, 37})
"""Exit codes of `launchctl bootstrap` for a service that runs."""

NOT_LOADED: Final = frozenset({0, 3, 113})
"""Exit codes of `launchctl bootout` for a service that does not run."""

_FACT_KEY: Final = ("remote-access",)


def _read_states(scope: Scope) -> None:
    """Read whether each service is enabled and running, in one round trip."""
    commands = [(LAUNCHCTL, "print-disabled", "system")]
    commands.extend(
        (LAUNCHCTL, "print", f"system/{label}") for label, _ in SERVICES.values()
    )
    results = scope.target.run_batch(commands)
    disabled = {
        label: DISABLED_WORDS.get(word.lower())
        for label, word in DISABLED_RE.findall(results[0].stdout)
    }
    states = {}
    for (service, (label, _)), loaded in zip(
        SERVICES.items(), results[1:], strict=True
    ):
        states[service] = (disabled.get(label) is not True) and loaded.ok
    scope.facts.store(_FACT_KEY, states)


@dataclass(frozen=True, kw_only=True)
class RemoteAccessRecord(Record):
    """Remote Login or Screen Sharing, on or off."""

    kind: ClassVar[str] = "remote-access"

    service: str
    """`remote-login` or `screen-sharing`."""

    enabled: bool
    """Whether the service runs."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.service not in SERVICES:
            msg = f"service {self.service!r} is not one of {', '.join(SERVICES)}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("remote-access", self.service)

    @property
    def id(self) -> str:
        return f"remote-access:{self.service}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every service in one round trip."""
        if not scope.facts.known(_FACT_KEY):
            _read_states(scope)

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(("remote-access", self.service))
        if planned is not None:
            current = planned
        else:
            if not scope.facts.known(_FACT_KEY):
                _read_states(scope)
            current = scope.facts.value(_FACT_KEY, dict)[self.service]
        shown, desired = _on_off(current), _on_off(self.enabled)
        if current is self.enabled:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        if self.service == "remote-login" and not self.enabled and scope.target.remote:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=shown,
                desired=desired,
                note="Turn Remote Login off at the machine: over SSH, it cuts the"
                " connection of the run.",
            )
        label, plist = SERVICES[self.service]
        if self.enabled:
            steps = (
                Step((LAUNCHCTL, "enable", f"system/{label}"), root=True),
                Step(
                    (LAUNCHCTL, "bootstrap", "system", plist),
                    root=True,
                    ok_codes=ALREADY_LOADED,
                ),
            )
        else:
            steps = (
                Step(
                    (LAUNCHCTL, "bootout", f"system/{label}"),
                    root=True,
                    ok_codes=NOT_LOADED,
                ),
                Step((LAUNCHCTL, "disable", f"system/{label}"), root=True),
            )
        scope.facts.planned[("remote-access", self.service)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )


def _on_off(enabled: bool) -> str:
    return "on" if enabled else "off"
