"""The `location-service` records: the System Services of Location Services."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.ops.location_services import (
    AUTHORIZE_SCRIPT,
    CLIENTS,
    SERVICES,
    client_key,
)

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

SERVICE = """
[[location-service]]
service = "{service}"
authorized = {value}
root = true
roles = ["base"]
"""

ANALYTICS = client_key("mac-analytics")
"""The entry of Mac Analytics in `clients.plist`."""


def test_a_location_service_record_writes_the_switch_then_restarts_locationd():
    """The write comes first, as root: `locationd` reads the file when it starts."""
    mac = FakeMac(location_clients={ANALYTICS: {"Authorized": True}})
    (outcome,) = apply(mac, SERVICE.format(service="mac-analytics", value="false"))
    assert outcome.status is Status.APPLIED
    assert mac.location_clients == {ANALYTICS: {"Authorized": False}}
    steps = [
        (call.root, call.argv[0], call.argv[-2:])
        for call in mac.calls
        if AUTHORIZE_SCRIPT in call.argv or call.argv[0] == "/usr/bin/killall"
    ]
    assert steps == [
        (True, "/usr/bin/osascript", (ANALYTICS, "false")),
        (True, "/usr/bin/killall", ("/usr/bin/killall", "locationd")),
    ]
    reads = [call for call in mac.calls if CLIENTS in call.argv]
    assert reads
    assert all(call.root for call in reads)


@pytest.mark.parametrize(
    ("entry", "status", "current"),
    [
        ({}, Status.CHANGE, "unset"),
        ({"Authorized": True}, Status.CHANGE, "on"),
        ({"Authorized": False}, Status.OK, "off"),
    ],
)
def test_a_location_service_record_compares_the_switch(entry, status, current):
    """A switch that `locationd` never stored counts as drift."""
    mac = FakeMac(location_clients={ANALYTICS: entry})
    (outcome,) = plan(mac, SERVICE.format(service="mac-analytics", value="false"))
    assert (outcome.status, outcome.current, outcome.desired) == (
        status,
        current,
        "off",
    )


def test_a_location_service_record_waits_for_the_entry_of_its_service():
    mac = FakeMac(location_clients={ANALYTICS: {}})
    (outcome,) = plan(mac, SERVICE.format(service="home", value="false"))
    assert outcome.status is Status.BLOCKED
    assert outcome.note.startswith(f"No entry {client_key('home')} in {CLIENTS}")


def test_a_location_service_record_reports_a_file_it_cannot_read():
    mac = FakeMac(location_clients=None)
    (outcome,) = plan(mac, SERVICE.format(service="mac-analytics", value="false"))
    assert outcome.status is Status.ERROR
    assert outcome.note.startswith(f"plutil did not read {CLIENTS}")


def test_each_service_names_a_bundle_of_the_system():
    """The keys of `clients.plist` follow `root:p{bundle path}:`."""
    for service in SERVICES:
        key = client_key(service)
        assert key.startswith("root:p/System/Library/")
        assert key.endswith((".bundle:", ".framework:"))


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('service = "weather"\nauthorized = false\nroot = true', "is not one of"),
        ('service = "home"\nauthorized = "no"\nroot = true', "takes true or false"),
        ('service = "home"\nauthorized = false', "add root = true"),
    ],
)
def test_a_location_service_record_refuses_a_bad_table(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[location-service]]\n{table}\nroles = ["base"]\n')
