"""Service records: a launchd service of the system or of an account, on or off.

```{code-block} toml
[[service]]
label = "com.apple.tipsd"
enabled = false
roles = ["server", "admin"]
```

A record that names an account role acts in the `gui` domain of each of those
accounts. A record of machine roles only acts in the `system` domain, as root.
The fact of a domain is its `launchctl print-disabled`, read once: a service
with no entry there runs as its property list says.

A change to off disables the service, then stops it: launchd then starts it
neither on demand nor at the next login. SIP refuses to stop most services of
macOS, with exit code 150: such a service runs on until the next login, which
leaves it off. A change to on enables the service, which takes effect at the
next login or restart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .remote_access import DISABLED_RE, DISABLED_WORDS, LAUNCHCTL, NOT_LOADED

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


SIP_REFUSED: Final = 150
"""The exit code of `launchctl bootout` for a service that SIP protects."""


def _domain(scope: Scope) -> str:
    """The domain of the scope: the GUI session of its account, or the system."""
    if scope.account is None:
        return "system"
    return f"gui/{scope.facts.uid(scope.account)}"


def _disabled(scope: Scope, domain: str) -> dict[str, bool | None]:
    """Whether each service that `launchctl` lists for `domain` is off."""

    def read() -> dict[str, bool | None]:
        result = scope.target.run(
            (LAUNCHCTL, "print-disabled", domain),
            account=None if domain == "system" else scope.run_as,
        )
        return {
            label: DISABLED_WORDS.get(word.lower())
            for label, word in DISABLED_RE.findall(result.stdout)
        }

    return scope.facts.value(("service", domain), read)


def _on_off(enabled: bool) -> str:
    return "on" if enabled else "off"


@dataclass(frozen=True, kw_only=True)
class ServiceRecord(Record):
    """A launchd service, on or off."""

    kind: ClassVar[str] = "service"

    label: str
    """The launchd label of the service, like `com.apple.tipsd`."""

    enabled: bool
    """Whether launchd may start the service."""

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("service", self.label)

    @property
    def id(self) -> str:
        return f"service:{self.label}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the services of the domain in one round trip."""
        _disabled(scope, _domain(scope))

    def resolve(self, scope: Scope) -> Outcome:
        domain = _domain(scope)
        target = f"{domain}/{self.label}"
        planned = scope.facts.planned.get(("service", target))
        if planned is not None:
            current = planned
        else:
            current = _disabled(scope, domain).get(self.label) is not True
        shown, desired = _on_off(current), _on_off(self.enabled)
        if current is self.enabled:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        root = domain == "system"
        account = None if root else scope.run_as
        if self.enabled:
            steps: tuple[Step, ...] = (
                Step((LAUNCHCTL, "enable", target), root=root, account=account),
            )
        else:
            # Disabled first: a stop that SIP refuses still leaves the service
            # off from the next login on.
            steps = (
                Step((LAUNCHCTL, "disable", target), root=root, account=account),
                Step(
                    (LAUNCHCTL, "bootout", target),
                    root=root,
                    account=account,
                    ok_codes=NOT_LOADED | {SIP_REFUSED},
                ),
            )
        scope.facts.planned[("service", target)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )
