"""The `inframatic` command line."""

from __future__ import annotations

import getpass
import subprocess
import sys

import pytest
from click import formatting

from inframatic.cli.main import inframatic
from inframatic.engine.plan import Outcome, Status
from inframatic.engine.records import load_records
from inframatic.engine.run import RECORD_KINDS, RunOptions, bundled_roles, run_machine
from inframatic.inventory import Account, Machine
from inframatic.transport.local import LocalTarget


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    folder = tmp_path / "inventory"
    folder.mkdir()
    (folder / "desk.toml").write_text(
        'transport = "local"\nroles = ["server"]\n', encoding="UTF-8"
    )
    monkeypatch.setenv("INFRAMATIC_INVENTORY", str(folder))
    return folder


@pytest.mark.once
def test_help_lists_the_commands(invoke):
    result = invoke(inframatic, "--help")
    assert result.exit_code == 0
    for name in ("apply", "check", "facts", "reboot", "unlock"):
        assert name in result.stdout


@pytest.mark.parametrize("command", ["apply", "check"])
def test_a_machine_command_needs_an_inventory(invoke, monkeypatch, command):
    monkeypatch.delenv("INFRAMATIC_INVENTORY", raising=False)
    result = invoke(inframatic, command)
    assert result.exit_code == 2
    assert "No inventory" in result.stderr


def test_an_unknown_host_is_a_usage_error(invoke, inventory):
    result = invoke(inframatic, "check", "meadow")
    assert result.exit_code == 2
    assert "Unknown machines: meadow" in result.stderr


@pytest.mark.parametrize("command", [("apply", "--dry-run"), ("check",)])
def test_skip_leaves_out_every_record(invoke, inventory, command):
    result = invoke(inframatic, *command, "--skip", "*")
    assert result.exit_code == 0
    assert "No record applies." in result.stderr


def test_check_with_no_record_selected(invoke, inventory):
    result = invoke(inframatic, "check", "--only", "nothing:*")
    assert result.exit_code == 0
    assert "No record applies." in result.stderr


def test_the_report_wraps_a_long_note_to_the_terminal(invoke, inventory, monkeypatch):
    """The note wraps within the terminal, which is wider than help screens.

    The test runner of Click forces help screens to 80 columns while a command
    runs, which a terminal never does: the run lifts it, and the runner puts it
    back at the end.
    """
    note = " ".join(["raspberry"] * 40)

    def run_machines(*args):
        formatting.FORCED_WIDTH = None
        return [Outcome(None, "desk", None, Status.BLOCKED, note=note)]

    monkeypatch.setattr("inframatic.cli.machines.run_machines", run_machines)
    monkeypatch.setenv("COLUMNS", "200")
    result = invoke(inframatic, "check", "desk")
    assert result.exit_code == 0
    widths = [len(line) for line in result.stdout.splitlines()]
    assert 80 < max(widths) <= 200
    assert len(widths) > 5


@pytest.mark.skipif(sys.platform != "darwin", reason="Runs the defaults of macOS.")
def test_a_local_round_trip_through_defaults(tmp_path):
    """Apply a key with the real `defaults`, check it again, change it by hand.

    A process that cfprefsd refuses, like one in a sandbox that denies its
    writes, gets an exit code of `0` and no change: the read-back then fails
    the apply.
    """
    domain = str(tmp_path / "org.example.orchard")
    records = load_records(
        [
            (
                "orchard.toml",
                (
                    f'[[defaults]]\ndomain = "{domain}"\nkey = "Apples"\n'
                    'value = 3\nroles = ["owner"]\n'
                ),
            )
        ],
        RECORD_KINDS,
    )
    user = getpass.getuser()
    machine = Machine(
        "desk", ("desktop",), "local", accounts=(Account(user, ("owner",)),)
    )
    target = LocalTarget("desk")

    def run(apply: bool):
        (outcome,) = run_machine(
            machine, target, records, bundled_roles(), RunOptions(apply=apply)
        )
        return outcome

    applied = run(apply=True)
    assert applied.status is Status.APPLIED, applied.note
    assert run(apply=False).status is Status.OK
    subprocess.run(
        ["/usr/bin/defaults", "write", domain, "Apples", "-int", "5"], check=True
    )
    drift = run(apply=False)
    assert (drift.status, drift.current, drift.desired) == (Status.CHANGE, "5", "3")
