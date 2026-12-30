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

```{code-block} toml
[[network-service]]
service = "Wi-Fi"
enabled = false
wifi-power = false
root = true
roles = ["server"]
```

`enabled` turns services on or off: a standard account cannot turn one back on,
so it joins no nearby network. `wifi-power` powers the Wi-Fi radio of the
services on or off, which also stops AirDrop's link: a standard account can
power it back on. A record never turns off the last service that holds an
address, since the machine would lose its network, and the connection that the
run goes through with it.

A `network-order` record puts the services that match its patterns first, in
the order of the patterns, and keeps the others in their current order. macOS
moves down that list only when a service loses its link or its address, not
when the internet behind it fails.

```{code-block} toml
[[tailscale]]
root = true
roles = ["server"]
```

A `tailscale` record runs the `tailscaled` of the Homebrew formula as a system
service, which runs before any login, and checks that the node is logged in to
its tailnet. The login stays a step by hand: it opens a page of the tailnet's
identity provider, and a tailnet with Tailnet Lock needs a signing node to sign
the new node.

```{code-block} toml
[[tailscale-serve]]
path = "/Library/WebServer/Documents/recipes.html"
port = 80
root = true
roles = ["server"]
```

A `tailscale-serve` record has `tailscaled` serve a file or a folder of the
machine to the tailnet, over plain HTTP on `port`, with `tailscale serve --bg`.
`tailscaled` keeps the configuration across restarts, and listens on the
tailnet only: the local network and the internet never reach the page. The
policy of the tailnet decides which nodes reach the port. HTTPS needs the
certificates of the tailnet, which publish the name of the machine in the
public Certificate Transparency logs. The record waits until `tailscaled`
answers, so the node runs a `tailscale` record first.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any, ClassVar, Final

from ..engine.facts import HOMEBREW_PREFIX
from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


NETWORKSETUP: Final = "/usr/sbin/networksetup"

ORDER_RE: Final = re.compile(
    r"^\((?P<number>\d+|\*)\) (?P<service>.+)\n"
    r"\(Hardware Port: .*?, Device: (?P<device>\S*)\)$",
    re.MULTILINE,
)
"""A service and its device in `networksetup -listnetworkserviceorder`, which
numbers a service that is on, and marks one that is off with `*`."""

IPCONFIG: Final = "/usr/sbin/ipconfig"

WIFI_POWER_RE: Final = re.compile(r"^Wi-Fi Power \(\S+\): (On|Off)$", re.MULTILINE)
"""The answer of `networksetup -getairportpower` for a Wi-Fi device."""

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
    enabled: bool = True
    """Whether the service is on."""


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
            Service(
                match["service"],
                match["device"],
                macs.get(match["device"]),
                enabled=match["number"] != "*",
            )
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

    enabled: bool | None = None
    """Whether the services are on."""

    wifi_power: bool | None = None
    """Whether the Wi-Fi radio of the services is powered."""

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
            and self.enabled is None
            and self.wifi_power is None
        ):
            msg = (
                "a network-service record sets dns-servers, search-domains, routes,"
                " enabled or wifi-power."
            )
            raise ValueError(msg)
        if (self.enabled is not None or self.wifi_power is not None) and not self.root:
            msg = "enabled and wifi-power change the network as root: add root = true."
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
        steps: list[Step] = []
        currents: list[str] = []
        if self.enabled is not None:
            blocked = self._switch(scope, selected, steps, currents)
            if blocked is not None:
                return blocked
        if self.wifi_power is not None:
            error = self._power(scope, selected, steps, currents)
            if error is not None:
                return error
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
        results = iter(scope.target.run_batch(queries) if queries else [])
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

    def _switch(
        self,
        scope: Scope,
        selected: Sequence[Service],
        steps: list[Step],
        currents: list[str],
    ) -> Outcome | None:
        """Plan the services on or off, or block the last one with an address."""
        wanted = bool(self.enabled)
        changing = []
        for service in selected:
            current = scope.facts.planned.get(
                ("network", service.name, "enabled"), service.enabled
            )
            if current != wanted:
                changing.append(service)
        if not changing:
            return None
        if not wanted:
            names = {service.name for service in changing}
            others = [
                service
                for service in services(scope)
                if service.name not in names
                and scope.facts.planned.get(
                    ("network", service.name, "enabled"), service.enabled
                )
                and service.device
            ]
            addresses = (
                scope.target.run_batch([
                    (IPCONFIG, "getifaddr", service.device) for service in others
                ])
                if others
                else []
            )
            if not any(result.ok for result in addresses):
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=", ".join(f"{name}: on" for name in sorted(names)),
                    desired=_describe(self),
                    note="No other network service holds an address: the machine"
                    " would lose its network. Connect it to another network, like"
                    " Ethernet, first.",
                )
        for service in changing:
            scope.facts.planned[("network", service.name, "enabled")] = wanted
            currents.append(f"{service.name}: {'off' if wanted else 'on'}")
            steps.append(
                Step(
                    (
                        NETWORKSETUP,
                        "-setnetworkserviceenabled",
                        service.name,
                        "on" if wanted else "off",
                    ),
                    root=self.root,
                )
            )
        return None

    def _power(
        self,
        scope: Scope,
        selected: Sequence[Service],
        steps: list[Step],
        currents: list[str],
    ) -> Outcome | None:
        """Plan the power of the Wi-Fi radios, or refuse a service without one."""
        wanted = "On" if self.wifi_power else "Off"
        results = scope.target.run_batch([
            (NETWORKSETUP, "-getairportpower", service.device) for service in selected
        ])
        for service, result in zip(selected, results, strict=True):
            match = WIFI_POWER_RE.search(result.stdout) if result.ok else None
            if match is None:
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"{service.name} has no Wi-Fi radio: wifi-power names the"
                    " service of a Wi-Fi device.",
                )
            current = str(
                scope.facts.planned.get(
                    ("network", service.device, "wifi-power"), match.group(1)
                )
            )
            if current == wanted:
                continue
            scope.facts.planned[("network", service.device, "wifi-power")] = wanted
            currents.append(f"{service.name}: Wi-Fi power {current.lower()}")
            steps.append(
                Step(
                    (
                        NETWORKSETUP,
                        "-setairportpower",
                        service.device,
                        wanted.lower(),
                    ),
                    root=self.root,
                )
            )
        return None


def _describe(record: NetworkServiceRecord) -> str:
    """The settings of a record, for the report."""
    parts = []
    if record.enabled is not None:
        parts.append("on" if record.enabled else "off")
    if record.wifi_power is not None:
        parts.append(f"Wi-Fi power {'on' if record.wifi_power else 'off'}")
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


BREW: Final = f"{HOMEBREW_PREFIX}/bin/brew"

TAILSCALE: Final = f"{HOMEBREW_PREFIX}/bin/tailscale"
"""The command of the `tailscale` formula."""

TAILSCALE_SERVICE: Final = "sh.brew.tailscale"
"""The launchd label that `brew services` gives `tailscaled` as root."""

TAILSCALE_OLD_SERVICE: Final = "homebrew.mxcl.tailscale"
"""The label that Homebrew 6.0.21 and earlier gave the same service.

The source of Homebrew 7.0.24 shows that `brew services start` prints `a service
label migration is pending` for a service that `launchd` holds under this label,
and changes nothing. So the record reads this label too: otherwise it would plan
a start that never moves the service, and each `apply` would fail.
"""

TAILSCALE_MIGRATION: Final = (
    f"tailscaled runs under the label {TAILSCALE_OLD_SERVICE} of Homebrew 6.0.21"
    f" or earlier. To move it to {TAILSCALE_SERVICE}, run `sudo brew services"
    " restart tailscale` at the screen of the machine: the restart cuts the"
    " tailnet for a moment."
)
"""The note of a service that still runs under {data}`TAILSCALE_OLD_SERVICE`."""

TAILSCALE_LOGIN: Final = (
    "Log the node in: run `sudo tailscale up` on the machine, with the tags of its"
    " role, open the page it prints, then sign the node from a signing node if"
    " the tailnet has Tailnet Lock."
)
"""The step by hand that a node out of its tailnet needs."""


@dataclass(frozen=True, kw_only=True)
class TailscaleRecord(Record):
    """The `tailscaled` system service, logged in to its tailnet."""

    kind: ClassVar[str] = "tailscale"

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.root:
            msg = "tailscaled runs as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("tailscale",)

    @property
    def id(self) -> str:
        return "tailscale"

    def resolve(self, scope: Scope) -> Outcome:
        installed, service, old_service, status = scope.target.run_batch([
            ("/bin/test", "-x", TAILSCALE),
            ("/bin/launchctl", "print", f"system/{TAILSCALE_SERVICE}"),
            ("/bin/launchctl", "print", f"system/{TAILSCALE_OLD_SERVICE}"),
            (TAILSCALE, "status", "--json"),
        ])
        planned = scope.facts.planned.get(("formula", "tailscale"))
        if not installed.ok and not planned:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired="logged in",
                note="Install the formula tailscale first, with a formula record.",
            )
        if not service.ok and not old_service.ok:
            return scope.outcome(
                self,
                Status.CHANGE,
                current="stopped",
                desired="logged in",
                steps=(Step((BREW, "services", "start", "tailscale"), root=True),),
            )
        try:
            state = json.loads(status.stdout).get("BackendState", "")
        except ValueError:
            state = ""
        migration = "" if service.ok else TAILSCALE_MIGRATION
        if state == "Running":
            return scope.outcome(
                self,
                Status.OK,
                current="logged in",
                desired="logged in",
                note=migration,
            )
        return scope.outcome(
            self,
            Status.BLOCKED,
            current=state or "unknown",
            desired="logged in",
            note=f"{TAILSCALE_LOGIN} {migration}".rstrip(),
        )


SERVE_STATUS: Final = (TAILSCALE, "serve", "status", "--json")
"""The serve configuration of `tailscaled`, as JSON: `{}` when it serves nothing."""

SERVE_HANDLERS: Final = ("Path", "Proxy", "Text")
"""The keys of a handler of the serve configuration: a file or a folder, a local
server, or a text."""


def served(config: dict[str, Any], port: int) -> str | None:
    """What a serve configuration serves over HTTP at the root of `port`.

    :return: the path, the URL or the text of the handler of `/`, or `None` when
        the port serves nothing over HTTP.
    """
    if not config.get("TCP", {}).get(str(port), {}).get("HTTP"):
        return None
    for host_port, web in config.get("Web", {}).items():
        if host_port.rpartition(":")[2] != str(port):
            continue
        handler = web.get("Handlers", {}).get("/", {})
        for key in SERVE_HANDLERS:
            if handler.get(key):
                return str(handler[key])
    return None


@dataclass(frozen=True, kw_only=True)
class TailscaleServeRecord(Record):
    """A file or a folder that `tailscaled` serves to the tailnet over HTTP."""

    kind: ClassVar[str] = "tailscale-serve"

    path: str
    """The absolute path of the file or the folder to serve."""

    port: int = 80
    """The HTTP port of the node on the tailnet."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.root:
            msg = "tailscale serve runs as root: add root = true."
            raise ValueError(msg)
        if (
            not self.path.startswith("/")
            or ".." in self.path.split("/")
            or self.path.rstrip("/") == ""
        ):
            msg = f"refuses the path {self.path!r}: give an absolute path, not /."
            raise ValueError(msg)
        if (
            not isinstance(self.port, int)
            or isinstance(self.port, bool)
            or not 0 < self.port < 65536
        ):
            msg = f"port {self.port!r} is not a TCP port."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("tailscale-serve", self.port)

    @property
    def id(self) -> str:
        return f"tailscale-serve:{self.port}"

    def resolve(self, scope: Scope) -> Outcome:
        result = scope.target.run(SERVE_STATUS)
        try:
            config = json.loads(result.stdout) if result.ok else None
        except ValueError:
            config = None
        if not isinstance(config, dict):
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="unknown",
                desired=self.path,
                note="tailscaled does not answer: apply the tailscale record first,"
                " then run again.",
            )
        current = served(config, self.port)
        if current == self.path:
            return scope.outcome(self, Status.OK, current=current, desired=self.path)
        argv = (TAILSCALE, "serve", "--bg", "--yes", f"--http={self.port}", self.path)
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current or "off",
            desired=self.path,
            steps=(Step(argv, root=True),),
        )
