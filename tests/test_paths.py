"""Link, line and sweep records, against a Mac in memory."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError

from .fake_mac import FakeFile, FakeMac
from .test_engine import apply, plan, records

HOME = "/Users/alice"


def statuses(mac: FakeMac, text: str) -> list[Status]:
    return [outcome.status for outcome in plan(mac, text)]


LINK = """
[[link]]
path = "{home}/Pantry"
target = "{home}/Library/CloudStorage/Pantry-*"
roles = ["owner"]
"""


def test_a_link_to_the_one_match_of_its_pattern():
    mac = FakeMac(folders={f"{HOME}/Library/CloudStorage/Pantry-alice@example.com"})
    assert [outcome.status for outcome in apply(mac, LINK)] == [Status.APPLIED]
    assert mac.links == {
        f"{HOME}/Pantry": f"{HOME}/Library/CloudStorage/Pantry-alice@example.com"
    }
    assert statuses(mac, LINK) == [Status.OK]


@pytest.mark.parametrize("matches", [0, 2])
def test_a_link_pattern_must_match_one_path(matches):
    folders = {f"{HOME}/Library/CloudStorage/Pantry-{n}" for n in range(matches)}
    outcomes = plan(FakeMac(folders=folders), LINK)
    assert outcomes[0].status is Status.BLOCKED
    assert f"matches {matches} paths" in outcomes[0].note


def test_a_link_replaces_another_link_but_never_a_folder():
    target = f"{HOME}/Library/CloudStorage/Pantry-x"
    mac = FakeMac(folders={target}, links={f"{HOME}/Pantry": "/elsewhere"})
    assert statuses(mac, LINK) == [Status.CHANGE]
    mac = FakeMac(folders={target, f"{HOME}/Pantry"})
    outcomes = plan(mac, LINK)
    assert outcomes[0].status is Status.ERROR
    assert "not a link" in outcomes[0].note


def test_only_the_last_part_of_a_target_is_a_pattern():
    text = LINK.replace("CloudStorage/Pantry-*", "Cloud*/Pantry")
    with pytest.raises(RecordError, match="only the last part"):
        records(text)


LINE = """
[[line]]
path = "/etc/shells"
line = "/opt/homebrew/bin/zsh"
root = true
roles = ["base"]
"""


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("/bin/zsh\n", "/bin/zsh\n/opt/homebrew/bin/zsh\n"),
        ("/bin/zsh", "/bin/zsh\n/opt/homebrew/bin/zsh\n"),
        ("", "/opt/homebrew/bin/zsh\n"),
    ],
)
def test_a_line_goes_after_a_final_newline(content, expected):
    mac = FakeMac(files={"/etc/shells": FakeFile(content=content)})
    assert [outcome.status for outcome in apply(mac, LINE)] == [Status.APPLIED]
    assert mac.files["/etc/shells"].content == expected
    assert statuses(mac, LINE) == [Status.OK]


SWEEP = """
[[sweep]]
path = "{home}/Library/Pantry"
name = "*.crumb"
depth = 1
roles = ["owner"]
"""


def test_a_sweep_deletes_the_matches_at_its_depth_alone():
    folder = f"{HOME}/Library/Pantry"
    mac = FakeMac(
        folders={folder},
        files={
            f"{folder}/bread.crumb": FakeFile(content=""),
            f"{folder}/bread.loaf": FakeFile(content=""),
            f"{folder}/shelf/cake.crumb": FakeFile(content=""),
        },
    )
    assert [outcome.status for outcome in apply(mac, SWEEP)] == [Status.APPLIED]
    assert sorted(mac.files) == [f"{folder}/bread.loaf", f"{folder}/shelf/cake.crumb"]
    sweep = next(call for call in mac.calls if call.argv[0] == "/usr/bin/find")
    assert "-xdev" in sweep.argv


def test_a_sweep_of_a_missing_folder_is_in_sync():
    assert statuses(FakeMac(), SWEEP) == [Status.OK]


def test_a_sweep_that_cannot_open_a_folder_is_an_error():
    """`find` lists what it reads, then fails on a folder that refuses access:
    that folder may hold matches, so the sweep deletes nothing."""
    folder = f"{HOME}/Library/Pantry"
    mac = FakeMac(
        folders={folder, f"{folder}/shelf"},
        files={f"{folder}/bread.crumb": FakeFile(content="")},
        refused={f"{folder}/shelf"},
    )
    text = SWEEP.replace("depth = 1\n", "")
    (outcome,) = plan(mac, text)
    assert outcome.status == Status.ERROR
    assert outcome.note == f"find: {folder}/shelf: Operation not permitted"
    assert [outcome.status for outcome in apply(mac, text)] == [Status.ERROR]
    assert f"{folder}/bread.crumb" in mac.files
    # At depth 1, find never opens the folder.
    assert statuses(mac, SWEEP) == [Status.CHANGE]
