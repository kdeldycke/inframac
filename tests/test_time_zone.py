"""The `time-zone` records: the automatic time zone that `timed` holds."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.ops.time_zone import AUTOMATIC_READ_SCRIPT, AUTOMATIC_WRITE_SCRIPT

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

TIME_ZONE = """
[[time-zone]]
automatic = {value}
root = true
roles = ["base"]
"""

READ = ("/usr/bin/osascript", "-l", "JavaScript", "-e", AUTOMATIC_READ_SCRIPT)
"""The command that reads the switch."""


@pytest.mark.parametrize("automatic", [True, False])
def test_a_time_zone_record_sets_the_switch_as_root(automatic):
    """`timed` takes the change from root only, and the read needs no root."""
    mac = FakeMac(automatic_time_zone=not automatic)
    text = TIME_ZONE.format(value=str(automatic).lower())
    (outcome,) = apply(mac, text)
    assert outcome.status is Status.APPLIED
    assert mac.automatic_time_zone is automatic
    writes = [call for call in mac.calls if AUTOMATIC_WRITE_SCRIPT in call.argv]
    assert [(call.root, call.argv[-1]) for call in writes] == [
        (True, str(automatic).lower())
    ]
    reads = [call for call in mac.calls if call.argv == READ]
    assert reads
    assert not any(call.root or call.account for call in reads)


def test_a_time_zone_record_that_holds_changes_nothing():
    mac = FakeMac(automatic_time_zone=True)
    (outcome,) = plan(mac, TIME_ZONE.format(value="true"))
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.OK,
        "on",
        "on",
    )


@pytest.mark.parametrize(
    ("answer", "note"),
    [
        ((1, "execution error: CoreTime"), "exited with 1: execution error: CoreTime"),
        ((0, "maybe\n"), "Cannot read the answer of the script of the time"),
    ],
)
def test_a_time_zone_record_reports_a_read_that_fails(answer, note):
    mac = FakeMac(outputs={READ: answer})
    (outcome,) = plan(mac, TIME_ZONE.format(value="false"))
    assert outcome.status is Status.ERROR
    assert note in outcome.note


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ("automatic = false", "add root = true"),
        ('automatic = "no"\nroot = true', "takes true or false"),
    ],
)
def test_a_time_zone_record_refuses_a_bad_table(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[time-zone]]\n{table}\nroles = ["base"]\n')
