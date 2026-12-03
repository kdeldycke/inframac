"""Network records: the settings of the network services, and their order.

```{code-block} toml
[[network-service]]
service = "*"
dns-servers = []
search-domains = []
root = true
roles = ["base"]

[[network-order]]
first = ["*Ethernet*", "*LAN*", "Wi-Fi", "iPhone*"]
root = true
roles = ["base"]
```

A `network-service` record names its services by a pattern of their names, or by
the MAC address of their device, since a name differs between Macs: an Ethernet
adapter takes the name of the port it plugs into. An empty list clears a
setting, so that the service takes what the network hands out. The routes of a
service go in one command, since `-setadditionalroutes` replaces the whole list.

A `network-order` record puts the services that match its patterns first, in
the order of the patterns, and keeps the others in their current order. macOS
moves down that list only when a service loses its link or its address, not
when the internet behind it fails.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


NETWORKSETUP: Final = "/usr/sbin/networksetup"

ORDER_RE: Final = re.compile(
    r"^\((?:\d+|\*)\) (?P<service>.+)\n"
    r"\(Hardware Port: .*?, Device: (?P<device>\S*)\)$",
    re.MULTILINE,
)
"""A service and its device in `networksetup -listnetworkserviceorder`."""

PORT_RE: Final = re.compile(
    r"^Hardware Port: .*\nDevice: (?P<device>\S+)\nEthernet Address: (?P<mac>\S+)$",
    re.MULTILINE,
)
"""A device and its MAC address in `networksetup -listallhardwareports`."""

MAC_RE: Final = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

NONE_SET: Final = ("There aren't any", "There are no")
"""How `networksetup` starts the answer for a setting with no value."""


@dataclass(frozen=True)
class Service:
    """A network service of the machine."""

    name: str
    device: str
    mac: str | None


def services(scope: Scope) -> list[Service]:
    """The services of the machine in their order, read once per run."""

    def read() -> list[Service]:
        order, ports = scope.target.run_batch([
            (NETWORKSETUP, "-listnetworkserviceorder"),
            (NETWORKSETUP, "-listallhardwareports"),
        ])
        if not order.ok:
            msg = f"networksetup -listnetworkserviceorder failed: {order.stdout[:200]}"
            raise LookupError(msg)
        macs = {
            match["device"]: match["mac"].lower()
            for match in PORT_RE.finditer(ports.stdout)
        }
        return [
            Service(match["service"], match["device"], macs.get(match["device"]))
            for match in ORDER_RE.finditer(order.stdout)
        ]

    return scope.facts.value(("network-services",), read)


def _values(output: str) -> tuple[str, ...]:
    """The values a `-get…` command prints, one per line, or none."""
    text = output.strip()
    if not text or text.startswith(NONE_SET):
        return ()
    return tuple(line.strip() for line in text.splitlines() if line.strip())


@dataclass(frozen=True, kw_only=True)
class NetworkServiceRecord(Record):
    """The DNS servers, search domains and routes of network services."""

    kind: ClassVar[str] = "network-service"

    service: str | None = None
    """A pattern of the names of the services, like `Wi-Fi` or `*`."""

    mac: str | None = None
    """The MAC address of the device of the service, in place of `service`."""

    dns_servers: tuple[str, ...] | None = None
    """The DNS servers. An empty list uses those the network hands out."""

    search_domains: tuple[str, ...] | None = None
    """The search domains. An empty list clears them."""

    routes: tuple[tuple[str, ...], ...] | None = None
    """The additional routes, each a destination, a mask and a gateway."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if (self.service is None) == (self.mac is None):
            msg = "a network-service record names either a service or a mac."
            raise ValueError(msg)
        if self.mac is not None and not MAC_RE.match(self.mac.lower()):
            msg = f"mac {self.mac!r} must read like 0a:1b:2c:3d:4e:5f."
            raise ValueError(msg)
        if (
            self.dns_servers is None
            and self.search_domains is None
            and self.routes is None
        ):
            msg = "a network-service record sets dns-servers, search-domains or routes."
            raise ValueError(msg)
        if self.routes is not None:
            object.__setattr__(
                self, "routes", tuple(tuple(route) for route in self.routes)
            )
            for route in self.routes:
                if len(route) != 3:
                    msg = "each route is a destination, a mask and a gateway."
                    raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("network-service", self.service, self.mac)

    @property
    def id(self) -> str:
        return f"network-service:{self.service or self.mac}"

    def _selected(self, scope: Scope) -> list[Service]:
        if self.mac is not None:
            return [s for s in services(scope) if s.mac == self.mac.lower()]
        assert self.service is not None
        return [s for s in services(scope) if fnmatchcase(s.name, self.service)]

    def resolve(self, scope: Scope) -> Outcome:
        selected = self._selected(scope)
        if not selected:
            return scope.outcome(
                self,
                Status.SKIPPED,
                note=f"No network service matches {self.service or self.mac}.",
            )
        settings: list[tuple[str, tuple[str, ...]]] = []
        if self.dns_servers is not None:
            settings.append(("dnsservers", tuple(self.dns_servers)))
        if self.search_domains is not None:
            settings.append(("searchdomains", tuple(self.search_domains)))
        if self.routes is not None:
            routes = tuple(part for route in self.routes for part in route)
            settings.append(("additionalroutes", routes))
        queries = [
            (NETWORKSETUP, f"-get{flag}", service.name)
            for service in selected
            for flag, _ in settings
        ]
        results = iter(scope.target.run_batch(queries))
        steps: list[Step] = []
        currents: list[str] = []
        for service in selected:
            for flag, desired in settings:
                current = _values(next(results).stdout)
                if flag == "additionalroutes":
                    # One route per line: compare their parts in a row.
                    current = tuple(part for line in current for part in line.split())
                planned = scope.facts.planned.get(("network", service.name, flag))
                if planned is not None:
                    current = planned
                if current == desired:
                    continue
                currents.append(f"{service.name}: {' '.join(current) or 'none'}")
                scope.facts.planned[("network", service.name, flag)] = desired
                empty = ("Empty",) if flag != "additionalroutes" else ()
                steps.append(
                    Step(
                        (
                            NETWORKSETUP,
                            f"-set{flag}",
                            service.name,
                            *(desired or empty),
                        ),
                        root=self.root,
                    )
                )
        desired_text = _describe(self)
        if not steps:
            return scope.outcome(
                self, Status.OK, current=desired_text, desired=desired_text
            )
        return scope.outcome(
            self,
            Status.CHANGE,
            current="; ".join(currents),
            desired=desired_text,
            steps=tuple(steps),
        )


def _describe(record: NetworkServiceRecord) -> str:
    """The settings of a record, for the report."""
    parts = []
    if record.dns_servers is not None:
        parts.append(f"dns {' '.join(record.dns_servers) or 'from the network'}")
    if record.search_domains is not None:
        parts.append(f"search {' '.join(record.search_domains) or 'none'}")
    if record.routes is not None:
        parts.append(f"{len(record.routes)} routes")
    return ", ".join(parts)


@dataclass(frozen=True, kw_only=True)
class NetworkOrderRecord(Record):
    """The order of the network services."""

    kind: ClassVar[str] = "network-order"

    first: tuple[str, ...]
    """Patterns of the names of the services that come first, in this order."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.first:
            msg = "first needs at least one pattern."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("network-order",)

    @property
    def id(self) -> str:
        return "network-order"

    def resolve(self, scope: Scope) -> Outcome:
        current = [service.name for service in services(scope)]
        desired = ordered(current, self.first)
        if desired == current:
            return scope.outcome(
                self, Status.OK, current=", ".join(current), desired=", ".join(desired)
            )
        step = Step((NETWORKSETUP, "-ordernetworkservices", *desired), root=self.root)
        return scope.outcome(
            self,
            Status.CHANGE,
            current=", ".join(current),
            desired=", ".join(desired),
            steps=(step,),
        )


def ordered(names: Sequence[str], first: Sequence[str]) -> list[str]:
    """`names` with those that match `first` up front, in the order of `first`."""
    placed: list[str] = []
    for pattern in first:
        placed.extend(
            name for name in names if fnmatchcase(name, pattern) and name not in placed
        )
    return placed + [name for name in names if name not in placed]
