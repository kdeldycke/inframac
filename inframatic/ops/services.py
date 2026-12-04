"""Service records: a launchd service of the system or of an account, on or off.

```{code-block} toml
[[service]]
label = "com.apple.tipsd"
enabled = false
roles = ["server", "admin"]
```

A record that names an account role acts for each of those accounts. launchd
keeps the overrides of an account in its `user` domain, which exists even when
the account has no session, and runs its agents in its `gui` domain, which a
session opens. A record of machine roles only acts in the `system` domain, as
root. The facts are the overrides of `launchctl print-disabled`, and whether
each service is loaded: a service is off when it is disabled and not loaded.

A change to off disables the service, then stops it: launchd then starts it
neither on demand nor at the next login. A change to on enables it, which takes
effect at the next login or restart.

On macOS 27.2.1 with SIP on, launchd loads the services of macOS, whose labels
start with `com.apple.`, whatever their override, and refuses to stop them. Such
a record is blocked while SIP is on, and its manual step turns SIP off.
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


MACOS_PREFIX: Final = "com.apple."
"""The start of the label of a service of macOS, which SIP protects."""

SIP_STEP: Final = (
    "SIP is on, and launchd loads this service of macOS whatever its override:"
    " turn SIP off from recoveryOS (`csrutil disable`), then apply again."
)
"""The manual step of a service of macOS that runs while SIP is on."""

WAIT_SCRIPT: Final = (
    "for attempt in 1 2 3 4 5 6 7 8 9 10; do"
    ' /bin/launchctl print "$1" >/dev/null 2>&1 || exit 0; /bin/sleep 0.5; done'
)
"""Wait up to 5 seconds for launchd to unload the service of `$1`.

`launchctl bootout` can return while the service still unloads, and a read-back
then finds it loaded. The script ends with status 0 either way: the read-back
judges."""


def _domains(scope: Scope) -> tuple[str, str]:
    """The domain of the overrides of the scope, then the domain its services run in.

    For an account, the `user` domain holds the overrides even without a session,
    and the `gui` domain of its session runs the services.
    """
    if scope.account is None:
        return "system", "system"
    uid = scope.facts.uid(scope.account)
    return f"user/{uid}", f"gui/{uid}"


def _account(scope: Scope, domain: str) -> str | None:
    """The account to run as in `domain`: none for the system's."""
    return None if domain == "system" else scope.run_as


def _disabled(scope: Scope, domain: str) -> dict[str, bool | None]:
    """Whether each service that `launchctl` lists for `domain` is off."""

    def read() -> dict[str, bool | None]:
        result = scope.target.run(
            (LAUNCHCTL, "print-disabled", domain), account=_account(scope, domain)
        )
        return {
            label: DISABLED_WORDS.get(word.lower())
            for label, word in DISABLED_RE.findall(result.stdout)
        }

    return scope.facts.value(("service", domain), read)


def _read_loaded(scope: Scope, domain: str, labels: Sequence[str]) -> None:
    """Read whether each service of `labels` is loaded in `domain`, in one batch."""
    missing = [
        label
        for label in labels
        if not scope.facts.known(("service-loaded", domain, label))
    ]
    if not missing:
        return
    results = scope.target.run_batch(
        [(LAUNCHCTL, "print", f"{domain}/{label}") for label in missing],
        account=_account(scope, domain),
    )
    for label, result in zip(missing, results, strict=True):
        scope.facts.store(("service-loaded", domain, label), result.ok)


def _loaded(scope: Scope, domain: str, label: str) -> bool:
    """Whether the service of `label` is loaded in `domain`."""
    _read_loaded(scope, domain, [label])
    return bool(scope.facts.value(("service-loaded", domain, label), bool))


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
        """Read the overrides and the loaded services in one round trip each."""
        overrides, runtime = _domains(scope)
        _disabled(scope, overrides)
        _read_loaded(
            scope,
            runtime,
            [record.label for record in records if isinstance(record, ServiceRecord)],
        )

    def resolve(self, scope: Scope) -> Outcome:
        overrides, runtime = _domains(scope)
        target = f"{overrides}/{self.label}"
        loaded = _loaded(scope, runtime, self.label)
        planned = scope.facts.planned.get(("service", target))
        if planned is not None:
            shown = "on" if planned else "off"
        else:
            disabled = _disabled(scope, overrides).get(self.label) is True
            if not disabled:
                shown = "on"
            elif self.enabled or not loaded:
                shown = "off"
            else:
                shown = "disabled, loaded"
        desired = "on" if self.enabled else "off"
        if shown == desired:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        if (
            not self.enabled
            and self.label.startswith(MACOS_PREFIX)
            and scope.facts.basics().get("sip") is True
        ):
            return scope.outcome(
                self, Status.BLOCKED, current=shown, desired=desired, note=SIP_STEP
            )
        root = overrides == "system"
        account = _account(scope, overrides)
        if self.enabled:
            steps: tuple[Step, ...] = (
                Step((LAUNCHCTL, "enable", target), root=root, account=account),
            )
        else:
            steps = (Step((LAUNCHCTL, "disable", target), root=root, account=account),)
            if loaded:
                # A service that runs stops now, in the domain that runs it.
                running = f"{runtime}/{self.label}"
                steps += (
                    Step(
                        (LAUNCHCTL, "bootout", running),
                        root=root,
                        account=account,
                        ok_codes=NOT_LOADED,
                    ),
                    Step(
                        ("/bin/sh", "-c", WAIT_SCRIPT, "inframatic", running),
                        root=root,
                        account=account,
                    ),
                )
        scope.facts.planned[("service", target)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )
