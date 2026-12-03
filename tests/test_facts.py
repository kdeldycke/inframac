"""The probes of the facts, run on this machine, and the checks built on them."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from inframatic.engine.facts import (
    ACCOUNTS_DATABASE,
    ACTIVE_ACCOUNTS_QUERY,
    APP_STORE_ACCOUNT,
    BASIC_FACTS,
    ICLOUD_ACCOUNT,
    SQLITE,
    TCC_DATABASE,
    Facts,
)
from inframatic.engine.plan import Status, plan_machine
from inframatic.engine.records import load_records
from inframatic.engine.run import RECORD_KINDS, bundled_roles
from inframatic.inventory import Account, Machine
from inframatic.transport.local import LocalTarget

from .fake_mac import FakeMac

macos_only = pytest.mark.skipif(sys.platform != "darwin", reason="Probes macOS.")


@macos_only
def test_the_full_disk_access_probe_agrees_with_sqlite():
    """Both open the TCC database: they succeed or fail together.

    A probe that fails for another reason, like a count that `head` refuses,
    reads as a missing permission on every machine.
    """
    probe_argv, _ = BASIC_FACTS["full-disk-access"]
    probe = subprocess.run(probe_argv, capture_output=True, check=False)
    control = subprocess.run(
        ["/usr/bin/sqlite3", f"file:{TCC_DATABASE}?mode=ro", "select 1"],
        capture_output=True,
        check=False,
    )
    assert (probe.returncode == 0) is (control.returncode == 0), probe.stderr


@macos_only
def test_every_probe_runs():
    """No probe fails on its arguments: each one prints no usage error."""
    for name, (argv, _) in BASIC_FACTS.items():
        result = subprocess.run(argv, capture_output=True, text=True, check=False)
        for word in ("illegal", "usage:", "unknown option", "invalid option"):
            assert word not in result.stderr.lower(), f"{name}: {result.stderr}"


@macos_only
def test_the_accounts_query_fits_the_database_schema():
    """The sign-in checks read a private database: its schema can change."""
    database = Path.home() / ACCOUNTS_DATABASE
    result = subprocess.run(
        [SQLITE, "-readonly", str(database), ACTIVE_ACCOUNTS_QUERY],
        capture_output=True,
        text=True,
        check=False,
    )
    if "unable to open" in result.stderr or "authorization denied" in result.stderr:
        pytest.skip("No accounts database, or no full disk access to read it.")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("signed_in", "expected"),
    [
        (set(), Status.BLOCKED),
        ({APP_STORE_ACCOUNT}, Status.CHANGE),
        ({ICLOUD_ACCOUNT}, Status.BLOCKED),
    ],
)
def test_the_app_store_gate_needs_the_sign_in(signed_in, expected):
    text = """
[[defaults]]
domain = "org.example.Recipes"
key = "Servings"
value = 4
gates = ["app-store"]
roles = ["owner"]
"""
    machine = Machine(
        name="lab",
        roles=("desktop",),
        transport="ssh",
        host="lab",
        accounts=(Account("alice", ("owner",)),),
    )
    mac = FakeMac(signed_in=signed_in)
    outcomes = plan_machine(
        machine,
        mac,
        Facts(mac),
        load_records([("test.toml", text)], RECORD_KINDS),
        bundled_roles(),
    )
    assert [outcome.status for outcome in outcomes] == [expected]


@pytest.mark.parametrize(
    ("displays", "expected"),
    [
        (["spdisplays_internal"], Status.SKIPPED),
        (["spdisplays_internal", None], Status.CHANGE),
        ([None], Status.CHANGE),
    ],
)
def test_the_external_display_condition(displays, expected):
    text = """
[[defaults]]
domain = "org.example.Recipes"
key = "Servings"
value = 4
when = ["external-display"]
roles = ["owner"]
"""
    machine = Machine(
        name="lab",
        roles=("desktop",),
        transport="ssh",
        host="lab",
        accounts=(Account("alice", ("owner",)),),
    )
    mac = FakeMac(displays=displays)
    outcomes = plan_machine(
        machine,
        mac,
        Facts(mac),
        load_records([("test.toml", text)], RECORD_KINDS),
        bundled_roles(),
    )
    assert [outcome.status for outcome in outcomes] == [expected]


@macos_only
def test_basics_name_the_account_and_the_version():
    basics = Facts(LocalTarget("local")).basics()
    assert basics["whoami"]
    assert basics["macos-version"].split(".")[0].isdigit()
    assert basics["home"].startswith("/")
