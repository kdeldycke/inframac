"""The probes of the basic facts, run on this machine."""

from __future__ import annotations

import subprocess
import sys

import pytest

from inframatic.engine.facts import BASIC_FACTS, TCC_DATABASE, Facts
from inframatic.transport.local import LocalTarget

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
def test_basics_name_the_account_and_the_version():
    basics = Facts(LocalTarget("local")).basics()
    assert basics["whoami"]
    assert basics["macos-version"].split(".")[0].isdigit()
    assert basics["home"].startswith("/")
