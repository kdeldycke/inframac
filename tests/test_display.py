"""The `display` records: the automatic brightness of the screens."""

from __future__ import annotations

from importlib.resources import files
from typing import Any

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.inventory import Account
from inframac.ops.display import SCREENS_SCRIPT

from .fake_mac import FakeMac
from .test_engine import apply, machine, plan, records

DISPLAY = """
[[display]]
screens = "{screens}"
auto-brightness = {value}
roles = ["desktop", "owner"]
"""

READ = ("/usr/bin/osascript", "-l", "JavaScript", "-e", SCREENS_SCRIPT)
"""The command that lists the screens."""


def built_in() -> dict[str, Any]:
    """The screen of a laptop, with its automatic brightness on."""
    return {"id": 1, "builtIn": True, "sensor": True, "autoBrightness": True}


def external(
    screen_id: int = 5, *, sensor: bool = True, auto: bool = True
) -> dict[str, Any]:
    """An external screen, with a light sensor or without one."""
    screen: dict[str, Any] = {"id": screen_id, "builtIn": False, "sensor": sensor}
    if sensor:
        screen["autoBrightness"] = auto
    return screen


def test_a_display_record_turns_off_the_auto_brightness_of_external_screens():
    """The built-in screen, and a screen without a light sensor, stay as they are."""
    mac = FakeMac(screens=[built_in(), external(), external(6, sensor=False)])
    text = DISPLAY.format(screens="external", value="false")
    (outcome,) = apply(mac, text)
    assert outcome.status is Status.APPLIED
    assert [screen.get("autoBrightness") for screen in mac.screens] == [
        True,
        False,
        None,
    ]
    (outcome,) = plan(mac, text)
    assert (outcome.status, outcome.current) == (Status.OK, "off")


def test_a_display_record_runs_its_scripts_as_the_account():
    """`NSScreen` lists the screens of the session that runs the script."""
    mac = FakeMac(screens=[built_in(), external()])
    (outcome,) = plan(
        mac,
        DISPLAY.format(screens="external", value="false"),
        machine(Account("bob", ("owner",))),
    )
    (step,) = outcome.steps
    assert step.argv[-2:] == ("external", "false")
    assert (step.root, step.account) == (False, "bob")
    assert [call.account for call in mac.calls if call.argv == READ] == ["bob"]


def test_a_display_record_shows_each_state_of_its_screens():
    mac = FakeMac(screens=[external(5, auto=True), external(6, auto=False)])
    (outcome,) = plan(mac, DISPLAY.format(screens="external", value="false"))
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.CHANGE,
        "off, on",
        "off",
    )


@pytest.mark.parametrize(
    ("screens", "kind"),
    [
        ([built_in(), external(sensor=False)], "external"),
        ([external()], "built-in"),
    ],
)
def test_a_display_record_skips_screens_without_a_light_sensor(screens, kind):
    mac = FakeMac(screens=screens)
    (outcome,) = plan(mac, DISPLAY.format(screens=kind, value="false"))
    assert (outcome.status, outcome.note) == (
        Status.SKIPPED,
        f"No {kind} screen with a light sensor.",
    )


@pytest.mark.parametrize(
    ("code", "output", "note"),
    [
        (139, "", "The script of the screens exited with 139"),
        (0, "{}", "Cannot read the answer of the script of the screens"),
        (0, '[{"id": 5, "builtIn": false, "sensor": true}]', "Cannot read"),
        (0, "[]", "NSScreen lists no screen"),
    ],
)
def test_a_display_record_reports_a_script_that_fails(code, output, note):
    mac = FakeMac(outputs={READ: (code, output)})
    (outcome,) = plan(mac, DISPLAY.format(screens="external", value="false"))
    assert outcome.status is Status.ERROR
    assert outcome.note.startswith(note)


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('screens = "all"\nauto-brightness = false', "is not one of external"),
        ('screens = "external"\nauto-brightness = 0', "takes true or false"),
    ],
)
def test_a_display_record_refuses_bad_tables(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[display]]\n{table}\nroles = ["desktop", "owner"]\n')


@pytest.mark.parametrize(
    ("fields", "status"),
    [
        ({"displays": ["spdisplays_internal", None]}, Status.CHANGE),
        ({"displays": ["spdisplays_internal"]}, Status.SKIPPED),
        ({"displays": ["spdisplays_internal", None], "console": "bob"}, Status.BLOCKED),
    ],
)
def test_the_bundled_record_needs_an_external_screen_and_the_session(fields, status):
    """It acts on external screens only, from the session at the screen."""
    mac = FakeMac(screens=[built_in(), external()], **fields)
    text = (files("inframac") / "data" / "records" / "display.toml").read_text(
        encoding="UTF-8"
    )
    (outcome,) = plan(mac, text)
    assert outcome.status is status
    assert [step.argv[-2:] for step in outcome.steps] == (
        [("external", "false")] if status is Status.CHANGE else []
    )
