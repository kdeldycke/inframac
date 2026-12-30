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
session opens, or in that `user` domain for an agent that runs in the
background too, like `contactsd`. For an account with no session, `launchctl`
answers `Could not find domain for user gui: 501` about the `gui` domain, with
the exit code 112 on macOS 27.2.1. A report of 2016 on an OS X virtual machine
reached over SSH shows `launchctl load` of the property list of an agent fail
with only `Could not find domain for`, until a login at the screen of the
machine. A record of machine roles only acts in the
`system` domain, as root. The facts are the overrides of `launchctl
print-disabled`, and whether each service runs: a service is off when it is
disabled and not running. On macOS 27.2.1, launchd keeps the overrides in
`/private/var/db/com.apple.xpc.launchd/`: `disabled.plist` for the system, and
`disabled.{uid}.plist` for each account. `sysadminctl -deleteUser` leaves the
file of the account, and launchd keeps its overrides in memory, even after the
file goes away. So the next account that gets the same user ID starts with the
services of the old account off.

A change to off disables the service, then boots it out of each domain that
loads it, even when it does not run: a client can still start a loaded service
on demand. A report of December 2026 that names no version of macOS adds a
timer: an agent that starts every 15 seconds still started 11, 26 and 41 seconds
after `launchctl disable`, and stopped only at `launchctl bootout`. Once booted
out, the service starts neither on demand nor at the next login. A change to on
enables it, which takes effect at the next login or restart.

On macOS 27.2.1 with SIP on, launchd loads the services of macOS, whose labels
start with `com.apple.`, whatever their override, and refuses to stop them.
`launchctl disable` exits 0, but `launchctl bootout` fails with `150: Operation
not permitted while System Integrity Protection is engaged`, and the next
startup drops the override. launchd logs `Ignoring enabled state due to rootless
restrictions` for an override that it drops in the domain of an account, and
nothing in the system domain. A report of December 2026 on the same version
shows that line with `disabled` too. A kill does not help either: launchd
starts the service again at the next call of a client. Such a record is blocked
while SIP is on, and its manual step turns SIP off.

A report on macOS 10.14.4 says that from macOS 10.12.4, with SIP on, the
services of macOS that `launchctl unload -w` turned off came back at the next
restart. As a workaround, it adds their labels to
`/System/Library/Sandbox/com.apple.xpc.launchd.rootless.plist`, with SIP off. It
adds that from macOS 10.15, where `/System` is a read-only volume, the file can
only change from recoveryOS, with the Data volume mounted.

A server setup script for macOS 15.7.3 turns off services of the `system` and
`gui` domains. It says that `launchctl disable` holds over a restart only while
SIP is off. The Mac of that script had SIP off: no test checked the claim on
that version.

A report on a laptop under macOS 26.7 says that after `launchctl disable` of the
agents `com.apple.photoanalysisd` and `com.apple.mediaanalysisd` of an account,
and a restart, `launchctl print-disabled` still listed both as disabled. launchd
still ran both from a minute after the restart, and `launchctl blame` printed
`ipc (mach)` for each: a client had asked for its Mach service. The disable of a
third-party agent held over the same restart, and that agent did not run. A tool
of November 2026 that names no version of macOS says that the `launchctl
disable` of an agent in the `user` domain does not hold over a restart. No test
checked it.

On macOS 27.3.1 with SIP on, launchd drops the overrides of the system domain at
startup. It drops those of an account when it creates the domain of the
account: at a login, an SSH login included, or at `launchctl print-disabled
user/{uid}` as root, which `check` runs. It then logs `Clearing enabled state
for service {label}` for each override, and rewrites the file of the account.
`launchctl disable` still writes the override while SIP is on, and the override
applies after a startup with the file system protections of SIP off. launchd
also dropped the override of `com.apple.mobiledeviceupdater`, which the
`InstallerRemovableServices` of the same file lists. It kept the override of
`com.apple.CSCSupportd`, but started that daemon at startup anyway.

`csrutil enable --without fs` turns SIP on apart from its file system
protections. On macOS 27.3.1, launchd then keeps and applies every override, as
with SIP off: across two startups, in the domain that it creates for an account,
and for the overrides that `launchctl disable` wrote while SIP was on. `bootout`
stops the services of macOS too, apart from `com.apple.cloudtelemetryd`: see its
note in `inframac/data/services/analytics.toml`. The `sip` fact reads that
configuration as unknown, so the records of services apply.

launchd also starts a service that `launchctl print` marks `force-enabled`
whatever its override, with SIP on or off, so no record keeps it off. The
services page lists the 15 such services of macOS 27.2.1.

The services that the `RemovableServices` of
`/System/Library/Sandbox/com.apple.xpc.launchd.rootless.plist` lists, like
`com.apple.smbd`, are the exception: `bootout` stops them, and their overrides
hold across restarts, even when SIP comes back on. So their records apply while
SIP is on too. A record reads that list from the file of the machine, once per
run, and only while SIP is on. The override of an agent holds too, like that of
`com.apple.Siri.agent` in the `user` domain of an account. On macOS 27.3.1 with
SIP on, `launchctl bootout` stopped that agent in a session, and
`com.apple.deviceinterfaced` in the system domain.

On macOS 27.2.1 and 27.3.1, that list holds 62 labels. A report of December
2026 on macOS 27.0.1 says that launchd reads the list and the state of SIP once,
when it starts, so a change of the list needs a restart. The report also says
that launchd writes the file of the overrides about 3 seconds after `launchctl
disable` returns.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .launchd import service_is_running
from .remote_access import DISABLED_RE, DISABLED_WORDS, LAUNCHCTL, NOT_LOADED

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from ..engine.plan import Outcome, Scope


MACOS_PREFIX: Final = "com.apple."
"""The start of the label of a service of macOS, which SIP protects."""

PLUTIL: Final = "/usr/bin/plutil"

ROOTLESS_PLIST: Final = "/System/Library/Sandbox/com.apple.xpc.launchd.rootless.plist"
"""The file whose `RemovableServices` lists the services of macOS that SIP lets
launchd stop."""

SIP_STEP: Final = (
    "SIP is on and blocks the change. Turn SIP off from recoveryOS"
    " (`csrutil disable`) to allow changes."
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


def _domains(scope: Scope) -> tuple[str, tuple[str, ...]]:
    """The domain of the overrides of the scope, then the domains its services run in.

    For an account, the `user` domain holds the overrides even without a session.
    The `gui` domain of its session runs its agents, and the `user` domain those
    that run in the background too, like `contactsd`.
    """
    if scope.account is None:
        return "system", ("system",)
    uid = scope.facts.uid(scope.account)
    return f"user/{uid}", (f"gui/{uid}", f"user/{uid}")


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


def _removable(scope: Scope) -> frozenset[str]:
    """The labels that the `RemovableServices` of launchd lists, on the machine.

    A machine whose file lacks the list, or which cannot read it, lists none: its
    records of services of macOS stay blocked while SIP is on.
    """

    def read() -> frozenset[str]:
        result = scope.target.run((
            PLUTIL,
            "-extract",
            "RemovableServices",
            "json",
            "-o",
            "-",
            ROOTLESS_PLIST,
        ))
        if not result.ok:
            return frozenset()
        try:
            listed = json.loads(result.stdout)
        except json.JSONDecodeError:
            return frozenset()
        return frozenset(listed) if isinstance(listed, dict) else frozenset()

    return scope.facts.value(("service-removable",), read)


def _read_loaded(scope: Scope, domains: Sequence[str], labels: Sequence[str]) -> None:
    """Read whether each service of `labels` is loaded, and runs, in each of `domains`.

    `launchctl print` knows a loaded service, whether it runs or not. The domains
    of one scope all run as the same account: one batch reads them.
    """
    missing = [
        (domain, label)
        for domain in domains
        for label in labels
        if not scope.facts.known(("service-loaded", domain, label))
    ]
    if not missing:
        return
    results = scope.target.run_batch(
        [(LAUNCHCTL, "print", f"{domain}/{label}") for domain, label in missing],
        account=_account(scope, domains[0]),
    )
    for (domain, label), result in zip(missing, results, strict=True):
        scope.facts.store(("service-loaded", domain, label), result.ok)
        scope.facts.store(
            ("service-running", domain, label), service_is_running(result)
        )


def _loaded(scope: Scope, domain: str, label: str) -> bool:
    """Whether the service of `label` is loaded in `domain`, running or not."""
    _read_loaded(scope, [domain], [label])
    return bool(scope.facts.value(("service-loaded", domain, label), bool))


def _running(scope: Scope, domain: str, label: str) -> bool:
    """Whether the service of `label` runs in `domain`."""
    _read_loaded(scope, [domain], [label])
    return bool(scope.facts.value(("service-running", domain, label), bool))


@dataclass(frozen=True, kw_only=True)
class ServiceRecord(Record):
    """A launchd service, on or off."""

    kind: ClassVar[str] = "service"

    label: str
    """The launchd label of the service, like `com.apple.tipsd`."""

    enabled: bool
    """Whether launchd may start the service."""

    def __post_init__(self) -> None:
        super().__post_init__()
        # On macOS 27.3.1, `launchctl bootout gui/{uid}/`, with an empty label,
        # ended the session of the account.
        if not self.label:
            msg = "an empty label names the whole domain."
            raise ValueError(msg)

    def held_by_accounts(self, axes: Mapping[str, str]) -> bool:
        """Whether the record names an account role, and so acts on agents.

        A record of machine roles acts on the `system` domain, which no account
        holds, so a label that is both a daemon and an agent takes a record of
        each.
        """
        return any(axes.get(role) == "account" for role in self.roles)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("service", self.label)

    @property
    def id(self) -> str:
        return f"service:{self.label}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the overrides and the loaded services in one round trip each."""
        overrides, runtimes = _domains(scope)
        _disabled(scope, overrides)
        _read_loaded(
            scope,
            runtimes,
            [record.label for record in records if isinstance(record, ServiceRecord)],
        )

    def resolve(self, scope: Scope) -> Outcome:
        overrides, runtimes = _domains(scope)
        target = f"{overrides}/{self.label}"
        loaded_in = [
            domain for domain in runtimes if _loaded(scope, domain, self.label)
        ]
        runs = any(_running(scope, domain, self.label) for domain in runtimes)
        planned = scope.facts.planned.get(("service", target))
        if planned is not None:
            shown = "on" if planned else "off"
        else:
            disabled = _disabled(scope, overrides).get(self.label) is True
            if not disabled:
                shown = "on"
            elif self.enabled or not runs:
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
            and self.label not in _removable(scope)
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
            for runtime in loaded_in:
                # Boot the service out of each domain that loads it, even when it
                # does not run: a client can start a loaded service on demand.
                running = f"{runtime}/{self.label}"
                steps += (
                    Step(
                        (LAUNCHCTL, "bootout", running),
                        root=root,
                        account=account,
                        ok_codes=NOT_LOADED,
                    ),
                    Step(
                        ("/bin/sh", "-c", WAIT_SCRIPT, "inframac", running),
                        root=root,
                        account=account,
                    ),
                )
        scope.facts.planned[("service", target)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )
