"""Network service and order records, against a Mac in memory."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.ops.network import TAILSCALE as TAILSCALE_COMMAND
from inframac.ops.network import ordered, served
from inframac.ops.packages import BREW

from .fake_mac import FakeMac
from .test_engine import apply, plan, records
from .test_system_records import server


def mac_with_services() -> FakeMac:
    return FakeMac(
        services=[
            {"name": "Wi-Fi", "device": "en0", "mac": "0a:1b:2c:3d:4e:01"},
            {
                "name": "USB LAN",
                "device": "en5",
                "mac": "0a:1b:2c:3d:4e:02",
                "dnsservers": ["192.0.2.53"],
                "searchdomains": ["example.com"],
            },
            {"name": "Recipes VPN", "device": "", "mac": ""},
        ]
    )


EMPTY_DNS = """
[[network-service]]
service = "*"
dns-servers = []
search-domains = []
root = true
roles = ["base"]
"""


def test_a_service_pattern_clears_the_settings_of_each_match():
    mac = mac_with_services()
    outcomes = plan(mac, EMPTY_DNS)
    assert outcomes[0].status is Status.CHANGE
    assert [step.argv[1:] for step in outcomes[0].steps] == [
        ("-setdnsservers", "USB LAN", "Empty"),
        ("-setsearchdomains", "USB LAN", "Empty"),
    ]
    assert [outcome.status for outcome in apply(mac, EMPTY_DNS)] == [Status.APPLIED]
    assert [outcome.status for outcome in plan(mac, EMPTY_DNS)] == [Status.OK]


def test_a_mac_address_finds_the_service_under_any_name():
    text = """
[[network-service]]
mac = "0A:1B:2C:3D:4E:01"
routes = [["198.51.100.0", "255.255.255.0", "192.0.2.1"]]
root = true
roles = ["base"]
"""
    mac = mac_with_services()
    outcomes = apply(mac, text)
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert mac.services[0]["additionalroutes"] == [
        "198.51.100.0 255.255.255.0 192.0.2.1"
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "service = 'x'\nmac = '0a:1b:2c:3d:4e:01'\ndns-servers = []",
            "either a service",
        ),
        ("mac = 'kitchen'\ndns-servers = []", "must read like"),
        ("service = 'x'", "sets dns-servers"),
        ("service = 'x'\nroutes = [['198.51.100.0']]", "a destination, a mask"),
        ("service = 'x'\nenabled = false", "add root = true"),
    ],
)
def test_bad_network_service_records(text, message):
    with pytest.raises(RecordError, match=message):
        records(f"[[network-service]]\n{text}\nroles = ['base']\n")


def test_the_order_puts_the_patterns_first_and_keeps_the_rest():
    assert ordered(
        ["Wi-Fi", "Recipes VPN", "USB LAN", "iPhone USB"],
        ["*LAN*", "Wi-Fi", "iPhone*"],
    ) == ["USB LAN", "Wi-Fi", "iPhone USB", "Recipes VPN"]


def test_an_order_record_reorders_the_services():
    text = """
[[network-order]]
first = ["*LAN*", "Wi-Fi"]
root = true
roles = ["base"]
"""
    mac = mac_with_services()
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert [service["name"] for service in mac.services] == [
        "USB LAN",
        "Wi-Fi",
        "Recipes VPN",
    ]


WIFI_OFF = """
[[network-service]]
service = "Wi-Fi"
enabled = false
wifi-power = false
root = true
roles = ["server"]
"""


def test_a_server_turns_its_wifi_off():
    mac = mac_with_services()
    mac.services[0]["power"] = "On"
    mac.services[1]["address"] = "192.0.2.10"
    outcomes = apply(mac, WIFI_OFF, server())
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED]
    assert (mac.services[0]["enabled"], mac.services[0]["power"]) == (False, "Off")
    assert [outcome.status for outcome in plan(mac, WIFI_OFF, server())] == [Status.OK]


def test_the_last_service_with_an_address_stays_on():
    mac = mac_with_services()
    mac.services[0].update(power="On", address="192.0.2.11")
    (outcome,) = plan(mac, WIFI_OFF, server())
    assert outcome.status is Status.BLOCKED
    assert "lose its network" in outcome.note
    assert not outcome.steps


def test_wifi_power_needs_a_wifi_radio():
    mac = mac_with_services()
    mac.services[0]["address"] = "192.0.2.11"
    (outcome,) = plan(mac, WIFI_OFF.replace('"Wi-Fi"', '"USB LAN"'), server())
    assert outcome.status is Status.ERROR
    assert "USB LAN has no Wi-Fi radio" in outcome.note


TAILSCALE = """
[[formula]]
name = "tailscale"
roles = ["server"]

[[tailscale]]
root = true
roles = ["server"]
"""


def test_tailscaled_starts_then_waits_for_its_login():
    mac = FakeMac(executables={BREW})
    outcomes = apply(mac, TAILSCALE, server())
    assert [(o.record.kind, o.status) for o in outcomes] == [
        ("formula", Status.APPLIED),
        ("tailscale", Status.BLOCKED),
    ]
    assert outcomes[1].note.startswith("The change ran. ")
    assert "sudo tailscale up" in outcomes[1].note
    mac.tailnet = "Running"
    assert [o.status for o in plan(mac, TAILSCALE, server())] == [Status.OK] * 2


def test_a_node_out_of_its_tailnet_is_blocked():
    mac = FakeMac(
        executables={BREW, TAILSCALE_COMMAND},
        formulae={"tailscale"},
        loaded={"sh.brew.tailscale"},
        tailnet="NeedsLogin",
    )
    outcomes = plan(mac, TAILSCALE, server())
    assert (outcomes[1].status, outcomes[1].current) == (Status.BLOCKED, "NeedsLogin")


@pytest.mark.parametrize(
    ("tailnet", "status"), [("Running", Status.OK), ("NeedsLogin", Status.BLOCKED)]
)
def test_tailscaled_under_its_old_label_runs(tailnet, status):
    mac = FakeMac(
        executables={BREW, TAILSCALE_COMMAND},
        formulae={"tailscale"},
        loaded={"homebrew.mxcl.tailscale"},
        tailnet=tailnet,
    )
    outcomes = apply(mac, TAILSCALE, server())
    assert outcomes[1].status is status
    assert "sudo brew services restart tailscale" in outcomes[1].note
    assert "sh.brew.tailscale" not in mac.loaded


PAGE = "/Library/WebServer/Documents/recipes.html"

SERVE = f"""
[[tailscale-serve]]
path = "{PAGE}"
root = true
roles = ["server"]
"""


def web(port: str, handler: dict, http: bool = True) -> dict:
    """A serve configuration with one handler at the root of `port`."""
    return {
        "TCP": {port: {"HTTP": True} if http else {"HTTPS": True}},
        "Web": {f"orchard-mac.example.ts.net:{port}": {"Handlers": {"/": handler}}},
    }


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, None),
        (web("80", {"Path": PAGE}), PAGE),
        (web("80", {"Proxy": "http://127.0.0.1:3000"}), "http://127.0.0.1:3000"),
        (web("80", {"Text": "Soup of the day"}), "Soup of the day"),
        (web("80", {"Path": PAGE}, http=False), None),
        (web("8080", {"Path": PAGE}), None),
    ],
)
def test_served_reads_the_handler_at_the_root_of_the_port(config, expected):
    assert served(config, 80) == expected


def test_tailscale_serves_a_file_to_the_tailnet():
    mac = FakeMac(tailnet="Running")
    (outcome,) = plan(mac, SERVE, server())
    assert (outcome.status, outcome.current) == (Status.CHANGE, "off")
    assert outcome.steps[0].argv == (
        TAILSCALE_COMMAND,
        "serve",
        "--bg",
        "--yes",
        "--http=80",
        PAGE,
    )
    assert outcome.steps[0].root
    assert [o.status for o in apply(mac, SERVE, server())] == [Status.APPLIED]
    assert [o.status for o in plan(mac, SERVE, server())] == [Status.OK]


def test_tailscale_serve_replaces_what_the_port_serves():
    mac = FakeMac(tailnet="Running", serve=web("80", {"Text": "Soup of the day"}))
    (outcome,) = plan(mac, SERVE, server())
    assert (outcome.status, outcome.current) == (Status.CHANGE, "Soup of the day")


def test_tailscale_serve_waits_for_tailscaled():
    (outcome,) = plan(FakeMac(), SERVE, server())
    assert outcome.status is Status.BLOCKED
    assert "apply the tailscale record first" in outcome.note


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("root = true", "root = false", "runs as root"),
        (f'"{PAGE}"', '"recipes.html"', "absolute path"),
        (f'"{PAGE}"', '"/srv/../etc/hosts"', "absolute path"),
        ("root = true", "port = 0\nroot = true", "not a TCP port"),
        ("root = true", 'port = "80"\nroot = true', "not a TCP port"),
        ("root = true", "port = true\nroot = true", "not a TCP port"),
    ],
)
def test_tailscale_serve_refuses_a_bad_record(old, new, message):
    with pytest.raises(RecordError, match=message):
        records(SERVE.replace(old, new))
