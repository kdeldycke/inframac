"""Link, line and sweep records, against a Mac in memory."""

from __future__ import annotations

import re
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.engine.run import bundled_records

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
        ages={f"{folder}/bread.crumb": 40, f"{folder}/shelf/cake.crumb": 40},
    )
    assert [outcome.status for outcome in apply(mac, SWEEP)] == [Status.APPLIED]
    assert sorted(mac.files) == [f"{folder}/bread.loaf", f"{folder}/shelf/cake.crumb"]
    sweep = next(call for call in mac.calls if call.argv[0] == "/usr/bin/find")
    assert "-xdev" in sweep.argv


@pytest.mark.parametrize(("crumbs", "current"), [(1, "1 entry"), (2, "2 entries")])
def test_a_sweep_counts_its_matches(crumbs, current):
    folder = f"{HOME}/Library/Pantry"
    names = [f"{folder}/bread{number}.crumb" for number in range(crumbs)]
    mac = FakeMac(
        folders={folder},
        files={name: FakeFile(content="") for name in names},
        ages=dict.fromkeys(names, 40),
    )
    (outcome,) = plan(mac, SWEEP)
    assert (outcome.status, outcome.current) == (Status.CHANGE, current)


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
        ages={f"{folder}/bread.crumb": 40},
    )
    text = SWEEP.replace("depth = 1\n", "")
    (outcome,) = plan(mac, text)
    assert outcome.status == Status.ERROR
    assert outcome.note == f"find: {folder}/shelf: Operation not permitted"
    assert [outcome.status for outcome in apply(mac, text)] == [Status.ERROR]
    assert f"{folder}/bread.crumb" in mac.files
    # At depth 1, find never opens the folder.
    assert statuses(mac, SWEEP) == [Status.CHANGE]


@pytest.mark.parametrize(
    ("age", "kept"),
    [
        ("", ["bread.crumb", "bun.crumb", "toast.crumb"]),
        ("age = 7\n", ["bread.crumb", "bun.crumb"]),
        ("age = 0\n", []),
    ],
)
def test_a_sweep_deletes_the_matches_older_than_its_age(age, kept):
    """30 days by default: a younger entry stays, and `age = 0` takes them all."""
    folder = f"{HOME}/Library/Pantry"
    mac = FakeMac(
        folders={folder},
        files={
            f"{folder}/{name}": FakeFile(content="")
            for name in ("bread.crumb", "bun.crumb", "toast.crumb", "cake.crumb")
        },
        ages={
            f"{folder}/bun.crumb": 7,
            f"{folder}/toast.crumb": 30,
            f"{folder}/cake.crumb": 31,
        },
    )
    text = SWEEP.replace("depth = 1\n", age)
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert sorted(mac.files) == [f"{folder}/{name}" for name in kept]
    assert statuses(mac, text) == [Status.OK]


def test_a_sweep_leaves_the_folders_and_what_keep_names():
    folder = f"{HOME}/Library/Pantry"
    shelf = f"{folder}/shelf"
    jar = f"{folder}/jar"
    mac = FakeMac(
        folders={folder, shelf, jar},
        files={f"{shelf}/cake.crumb": FakeFile(content=""), f"{jar}/honey": FakeFile()},
        ages={shelf: 90, f"{shelf}/cake.crumb": 90, jar: 90, f"{jar}/honey": 90},
    )
    text = SWEEP.replace('name = "*.crumb"\ndepth = 1\n', 'keep = ["jar"]\n')
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert sorted(mac.files) == [f"{jar}/honey"]
    assert {shelf, jar} <= mac.folders


FOLDERS = """
[[sweep]]
path = "{home}"
name = "crumbs"
folders = true
keep = ["Library", ".*"]
roles = ["owner"]
"""


def test_a_sweep_of_folders_deletes_each_old_match_whole_and_never_enters_one():
    """A young folder of that name stays with all it holds, even an old folder
    of that name inside it, like the `node_modules` folders of a project."""
    old = f"{HOME}/kitchen/crumbs"
    young = f"{HOME}/bakery/crumbs"
    nested = f"{young}/rye/crumbs"
    kept = f"{HOME}/.pantry/crumbs"
    mac = FakeMac(
        folders={
            HOME,
            f"{HOME}/kitchen",
            old,
            f"{old}/rye",
            f"{HOME}/bakery",
            young,
            f"{young}/rye",
            nested,
            f"{HOME}/.pantry",
            kept,
            f"{HOME}/Library",
            f"{HOME}/Library/crumbs",
        },
        files={
            f"{old}/rye/flour": FakeFile(),
            f"{nested}/flour": FakeFile(),
            f"{kept}/flour": FakeFile(),
            f"{HOME}/kitchen/crumbs.txt": FakeFile(),
        },
        ages={
            old: 40,
            nested: 40,
            kept: 40,
            f"{HOME}/Library/crumbs": 40,
            f"{HOME}/kitchen/crumbs.txt": 40,
        },
    )
    assert [outcome.status for outcome in apply(mac, FOLDERS)] == [Status.APPLIED]
    assert old not in mac.folders
    assert f"{old}/rye" not in mac.folders
    assert sorted(mac.files) == [
        f"{kept}/flour",
        f"{young}/rye/crumbs/flour",
        f"{HOME}/kitchen/crumbs.txt",
    ]
    assert {young, nested, kept, f"{HOME}/Library/crumbs"} <= mac.folders
    remove = next(call for call in mac.calls if "-exec" in call.argv)
    assert remove.argv[-8:] == ("-exec", "/bin/rm", "-r", "-f", "-x", "--", "{}", "+")
    assert statuses(mac, FOLDERS) == [Status.OK]


def test_a_sweep_waits_until_the_processes_of_its_closed_quit():
    folder = f"{HOME}/Library/Pantry"
    mac = FakeMac(
        folders={folder},
        files={f"{folder}/bread.crumb": FakeFile(content="")},
        ages={f"{folder}/bread.crumb": 40},
        running={"Baker"},
    )
    text = SWEEP + 'closed = ["Baker"]\n'
    (outcome,) = plan(mac, text)
    assert outcome.status == Status.BLOCKED
    assert outcome.note == f"Quit Baker: it writes in {folder}."
    mac.running.clear()
    assert [outcome.status for outcome in apply(mac, text)] == [Status.APPLIED]
    assert not mac.files


def test_a_sweep_waits_for_a_process_whose_name_holds_a_dot():
    """A dot of a pattern of `pgrep` matches itself too."""
    folder = f"{HOME}/Library/Pantry"
    mac = FakeMac(
        folders={folder},
        files={f"{folder}/bread.crumb": FakeFile(content="")},
        ages={f"{folder}/bread.crumb": 40},
        running={"baker.example"},
    )
    (outcome,) = plan(mac, SWEEP + 'closed = ["baker.example"]\n')
    assert outcome.status is Status.BLOCKED
    assert outcome.note == f"Quit baker.example: it writes in {folder}."


@pytest.mark.parametrize("age", ["-1", "true", "'30'"])
def test_a_sweep_refuses_an_age_that_is_not_a_number_of_days(age):
    with pytest.raises(RecordError, match="age must be a number of days"):
        records(SWEEP + f"age = {age}\n")


def test_the_sweeps_of_the_configuration_page_make_a_machine_file():
    """The example skips a sweep of the package, then adds sweeps of its own."""
    page = Path(__file__).parents[1] / "docs" / "configuration.md"
    blocks = re.findall(
        r"^```toml\n(.*?)^```$",
        page.read_text(encoding="UTF-8"),
        re.MULTILINE | re.DOTALL,
    )
    (block,) = [block for block in blocks if 'name = "node_modules"' in block]
    skip, _, sweeps = block.partition("\n\n")
    (pattern,) = tomllib.loads(skip)["skip"]
    assert [
        record.id for record in bundled_records() if fnmatchcase(record.id, pattern)
    ] == [pattern]
    assert [record.kind for record in records(sweeps)] == ["sweep"] * 4
