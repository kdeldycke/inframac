"""Record files, and the bundled data every role relies on."""

from __future__ import annotations

import ast
import plistlib
import subprocess
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

import pytest

from inframac.engine.lint import overlap
from inframac.engine.plan import Status
from inframac.engine.records import (
    Record,
    RecordError,
    load_records,
    macos_matches,
)
from inframac.engine.run import RECORD_KINDS, bundled_records, bundled_roles
from inframac.ops.containers import ContainerRecord
from inframac.ops.defaults import (
    DefaultsRecord,
    decode,
    encode,
    holds_value,
    parse_export,
    same_value,
    typed_value,
)
from inframac.ops.files import FileRecord
from inframac.ops.packages import PackagesRecord, package_file
from inframac.ops.profiles import ProfileRecord
from inframac.ops.services import ServiceRecord

from .fake_mac import FakeMac
from .test_engine import plan

KEY = "[[defaults]]\ndomain = 'a'\nkey = 'b'\n"
"""The start of a defaults record, which each bad record below completes."""

PREFIX = "inframac."
"""The start of each name that inframac gives to a profile, a payload or a job."""


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[[gardens]]\nroles = ['owner']", "unknown kind of record 'gardens'"),
        ("[[defaults]]\ndomain = 'a'\nkey = 'b'\nvalue = 1", "missing keys roles"),
        (
            KEY + "value = 1\nroles = ['owner']\ncolor = 'red'",
            "unknown keys color",
        ),
        (
            "[[defaults]]\ndomain = 'a'\nkey = 'b'\nroles = ['owner']",
            "either value or absent",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\ngates = ['moon']",
            "unknown checks moon",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nmacos = '~27'",
            "Cannot read the macOS range",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nrestart = ['Terminal']",
            "cannot restart Terminal",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nmerge = true",
            "merge = true needs a table or an array",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nitem = { name = 'Spices' }",
            "item needs a table of keys",
        ),
        (
            KEY + "value = { full = false }\nroles = ['owner']\nitem = {}",
            "item needs a table of keys",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nencoding = 'yaml'",
            "encoding 'yaml' is not one of",
        ),
        (
            KEY + "absent = true\nroles = ['owner']\nencoding = 'json'",
            "encoding needs a value",
        ),
        (
            KEY + "absent = true\nroles = ['owner']\nonce = true",
            "once = true needs a value",
        ),
        (
            KEY + "value = 1\nroles = ['owner']\nsuffix-of = ['Rain']",
            "suffix-of needs at least two keys",
        ),
        (
            "[[defaults]]\ndomain = 'x{home}'\nkey = 'b'\nvalue = 1\nroles = ['owner']",
            "can only start a domain",
        ),
        (
            (
                "[[defaults]]"
                "\ndomain = '/var/root/Library/Preferences/org.example.orchard'"
                "\nkey = 'b'\nvalue = 1\nroles = ['base']"
            ),
            "home folder of root needs root = true",
        ),
        (
            (
                "[[defaults]]"
                "\ndomain = '/private/var/root/Library/Preferences/org.example.orchard'"
                "\nkey = 'b'\nabsent = true\nroles = ['base']"
            ),
            "home folder of root needs root = true",
        ),
        (
            "[[defaults]]\ndomain = 'a'\nkey = 'b'\nvalue = 1\nroles = []",
            "at least one role",
        ),
        (
            (
                "[[login-item]]\napp = '/Applications/Weather.app'"
                "\nabsent = true\nhidden = true\nroles = ['owner']"
            ),
            "hidden needs a login item to open",
        ),
        (
            "[[defaults]]\ndomain = 'a'\nkey = 'b'\nvalue = 1\nroles = 'owner'",
            "must be an array",
        ),
        ("[[defaults]\n", "test.toml"),
    ],
)
def test_load_records_refuses_bad_records(text, message):
    with pytest.raises(RecordError, match=message):
        load_records([("test.toml", text)], RECORD_KINDS)


def test_load_records_keeps_the_order_and_names_each_source():
    records = load_records(
        [
            (
                "garden.toml",
                (
                    "[[defaults]]\ndomain = 'a'\nkey = 'b'\nvalue = 1\n"
                    "roles = ['owner']\n"
                    "[[defaults]]\ndomain = 'a'\nkey = 'c'\nabsent = true\n"
                    "roles = ['owner']\n"
                ),
            )
        ],
        RECORD_KINDS,
    )
    assert [(record.source, record.id) for record in records] == [
        ("garden.toml#defaults1", "defaults:a:b"),
        ("garden.toml#defaults2", "defaults:a:c"),
    ]


GARDEN = (
    "[[defaults]]\ndomain = 'org.example.weather'\nkey = 'Unit'\n"
    "value = 'celsius'\nroles = ['owner']\n"
    "[[defaults]]\ndomain = 'org.example.weather'\nkey = 'Radar'\nvalue = true\n"
    "roles = ['owner']\nafter = ['defaults:org.example.weather:Unit']\n"
)


def test_load_records_skips_records_of_the_files_only():
    """A document sets the key of a record that `skip` leaves out, in its place."""
    unit = {
        "domain": "org.example.weather",
        "key": "Unit",
        "value": "fahrenheit",
        "roles": ["owner"],
    }
    records = load_records(
        [("garden.toml", GARDEN)],
        RECORD_KINDS,
        [("orchard.toml", {"defaults": [unit]})],
        skip=["defaults:org.example.weather:Unit"],
    )
    assert [(record.source, record.id) for record in records] == [
        ("orchard.toml#defaults1", "defaults:org.example.weather:Unit"),
        ("garden.toml#defaults2", "defaults:org.example.weather:Radar"),
    ]


def test_load_records_refuses_a_skip_that_names_no_record():
    with pytest.raises(RecordError, match="names no record"):
        load_records(
            [("garden.toml", GARDEN)],
            RECORD_KINDS,
            skip=["defaults:org.example.recipes:"],
        )


@pytest.mark.parametrize(
    ("version", "spec", "expected"),
    [
        ("27.2.1", ">=27.2.1", True),
        ("27.2", ">=27.2.1", False),
        ("27", "==27.0.0", True),
        ("26.4", ">=26,<27", True),
        ("27.0", ">=26,<27", False),
        ("27.2.1", "!=27.2.1", False),
    ],
)
def test_macos_matches(version, spec, expected):
    assert macos_matches(version, spec) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, ["-bool", "true"]),
        (False, ["-bool", "false"]),
        (12, ["-int", "12"]),
        (0.5, ["-float", "0.5"]),
        ("~/Downloads", ["-string", "~/Downloads"]),
        (
            datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
            ["-date", "2026-01-02 03:04:05 +0000"],
        ),
        (
            ["Lisbon", 2],
            ["<array>\n\t<string>Lisbon</string>\n\t<integer>2</integer>\n</array>"],
        ),
    ],
)
def test_typed_value(value, expected):
    assert typed_value(value) == expected


@pytest.mark.parametrize(
    ("current", "desired", "expected"),
    [
        (True, True, True),
        (1, True, False),
        (1, 1.0, False),
        ("a", "a", True),
        (["a", {"b": 1}], ["a", {"b": 1}], True),
        (["a", {"b": 1}], ["a", {"b": True}], False),
        (
            datetime(2026, 1, 2, 3, 4, 5),
            datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
            True,
        ),
    ],
)
def test_same_value(current, desired, expected):
    assert same_value(current, desired) is expected


@pytest.mark.parametrize(
    ("current", "desired", "expected"),
    [
        ({"Days": 5, "Theme": "sunny"}, {"Days": 5}, True),
        ({"Days": 5}, {"Days": 5, "Theme": "sunny"}, False),
        ({"Days": 5}, {"Days": True}, False),
        ({"Map": {"Zoom": 2, "Pin": "Lisbon"}}, {"Map": {"Zoom": 2}}, True),
        ({"Cities": ["Lisbon", "Oslo"]}, {"Cities": ["Lisbon"]}, False),
        ([{"City": "Oslo", "Zoom": 2}], [{"City": "Oslo"}], True),
        ([{"City": "Oslo"}], [{"City": "Oslo", "Zoom": 2}], False),
        ([{"City": "Oslo"}, {"City": "Lisbon"}], [{"City": "Oslo"}], False),
        (["Oslo", "Lisbon"], ["Lisbon", "Oslo"], False),
        ("sunny", {"Days": 5}, False),
    ],
)
def test_holds_value(current, desired, expected):
    assert holds_value(current, desired) is expected


@pytest.mark.parametrize(
    ("value", "encoding"),
    [
        ({"Days": 5, "Unit": "celsius"}, "json"),
        ("sunny", "json"),
        (
            {"$top": {"root": {"CF$UID": 1}}, "$objects": ["$null", "Lisbon"]},
            "binary-plist",
        ),
    ],
)
def test_encode_then_decode_gives_the_value_back(value, encoding):
    assert decode(encode(value, encoding), encoding) == value


def test_binary_plist_encoding_writes_real_uids():
    """A keyed archive points to its objects by UID, which an app unarchives."""
    data = encode({"root": {"CF$UID": 1}}, "binary-plist")
    assert plistlib.loads(data) == {"root": plistlib.UID(1)}


def test_json_encoding_writes_compact_text():
    assert encode({"rawValue": 2}, "json") == b'{"rawValue":2}'


def test_parse_export_skips_what_comes_before_the_property_list():
    output = (
        'warning: something\n<?xml version="1.0" encoding="UTF-8"?>\n'
        '<plist version="1.0"><dict><key>Unit</key>'
        "<string>celsius</string></dict></plist>\n"
    )
    assert parse_export(output) == {"Unit": "celsius"}


def test_bundled_records_load():
    """Each bundled record file loads, with roles that roles.toml defines."""
    roles = bundled_roles()
    records = bundled_records()
    assert records
    for record in records:
        roles.expand(record.roles)


def test_no_account_holds_two_bundled_records_of_one_identity():
    """Records that set the same thing apply to roles that never meet."""
    roles = bundled_roles()
    seen: dict[tuple[object, ...], list[Record]] = {}
    for record in bundled_records():
        for identity in record.identities:
            for other in seen.get(identity, []):
                assert not overlap(other, record, roles), (
                    f"{record.source} repeats {other.source}"
                )
            seen.setdefault(identity, []).append(record)


@pytest.mark.parametrize("shell", ["/bin/sh", "/bin/zsh"])
def test_the_bundled_scripts_pass_the_syntax_check_of_their_shell(shell):
    """A script that a `file` record writes parses before any machine runs it."""
    scripts = [
        record
        for record in bundled_records()
        if isinstance(record, FileRecord)
        and (record.content or "").startswith(f"#!{shell}\n")
    ]
    assert scripts
    if not Path(shell).exists():
        pytest.skip(f"{shell} is missing on this machine.")
    for record in scripts:
        result = subprocess.run(
            [shell, "-n"],
            input=record.content,
            capture_output=True,
            text=True,
            encoding="UTF-8",
            check=False,
        )
        assert result.returncode == 0, f"{record.source}: {result.stderr}"


def test_the_bundled_python_scripts_parse_with_python_3_9():
    """A Python script of a `file` record parses with Python 3.9.

    That is the `/usr/bin/python3` of the Command Line Tools on macOS 27.2.1.
    """
    scripts = [
        record
        for record in bundled_records()
        if isinstance(record, FileRecord)
        and (record.content or "").startswith("#!/usr/bin/python3")
    ]
    assert scripts
    for record in scripts:
        assert record.content is not None
        ast.parse(record.content, filename=str(record.source), feature_version=(3, 9))


@pytest.mark.parametrize(
    ("label", "roles"),
    [
        ("com.apple.FileProvider", {"admin", "guest"}),
        ("com.apple.biometrickitd", {"server"}),
        ("com.apple.donotdisturbd", {"admin", "guest"}),
        ("com.apple.mbuseragent", {"admin", "guest"}),
        ("com.apple.mbusertrampoline", {"server"}),
        ("com.apple.translationd", {"admin", "guest"}),
    ],
)
def test_a_service_that_a_role_needs_back_keeps_a_record_that_turns_it_on(label, roles):
    """An earlier release turned these services off, and the roles need them.

    A deleted record clears no override: each account or machine that the
    earlier release set up keeps the service off. So the record stays, with
    `enabled = true`.
    """
    enabled_for = {
        role
        for record in bundled_records()
        if isinstance(record, ServiceRecord)
        and record.label == label
        and record.enabled
        for role in record.roles
    }
    assert enabled_for >= roles


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        # A daemon and an agent of one label live in separate launchd domains.
        (["server"], ["server", "admin", "guest"], False),
        (["server"], ["server"], True),
        (["server", "admin"], ["server", "guest"], False),
        (["server", "admin"], ["admin"], True),
    ],
)
def test_service_records_of_one_label_meet_in_one_domain(first, second, expected):
    record = '[[service]]\nlabel = "com.example.weatherd"\nenabled = false\n'
    text = "".join(f"{record}roles = {roles}\n" for roles in (first, second))
    one, two = load_records([("weather.toml", text)], RECORD_KINDS)
    assert overlap(one, two, bundled_roles()) is expected


def test_the_full_disk_access_gate_covers_whole_domains():
    """macOS hides a sandboxed domain whole, so each of its records needs the gate."""
    gated: dict[tuple[str | None, str], set[bool]] = {}
    for record in bundled_records():
        if isinstance(record, DefaultsRecord):
            key = (record.container, record.domain)
            gated.setdefault(key, set()).add("full-disk-access" in record.gates)
    assert [key for key, flags in gated.items() if len(flags) > 1] == []


def test_each_record_of_a_container_domain_writes_in_the_container():
    """The first start of an app keeps none of the keys written before its
    container existed, so each record of the domain of a container record
    names that container."""
    records = bundled_records()
    apps = {record.app for record in records if isinstance(record, ContainerRecord)}
    outside = [
        record.id
        for record in records
        if isinstance(record, DefaultsRecord)
        and record.domain in apps
        and record.container != record.domain
    ]
    assert outside == []


def test_every_bundled_package_file_has_a_record():
    """A package file no record names would never install."""
    named = {
        record.file
        for record in bundled_records()
        if isinstance(record, PackagesRecord)
    }
    bundled = {
        entry.name
        for entry in (files("inframac") / "data" / "packages").iterdir()
        if entry.name.endswith(".toml")
    }
    assert named == bundled
    for name in named:
        assert package_file(name)


def test_each_bundled_profile_names_the_profile_of_its_file():
    """A profile record checks the identifier and UUID of the profile it opens."""
    contents = {
        record.path: record.content
        for record in bundled_records()
        if isinstance(record, FileRecord) and record.content
    }
    profiles = [
        record for record in bundled_records() if isinstance(record, ProfileRecord)
    ]
    assert profiles
    for record in profiles:
        profile = plistlib.loads(contents[record.path].encode("UTF-8"))
        assert (profile["PayloadIdentifier"], profile["PayloadUUID"]) == (
            record.identifier,
            record.uuid,
        )


def test_each_bundled_profile_and_launchd_job_starts_with_inframac():
    """Each profile, payload and launchd job of the bundled records takes `PREFIX`.

    These names land on each Mac that runs inframac, so they name the tool, never a
    person. The file of a launchd job takes the name of its label.
    """
    names = []
    for record in bundled_records():
        if isinstance(record, ProfileRecord):
            names.append((record.source, record.identifier))
        if not (
            isinstance(record, FileRecord)
            and record.content
            and record.path.endswith((".mobileconfig", ".plist"))
        ):
            continue
        content = plistlib.loads(record.content.encode("UTF-8"))
        for payload in [content, *content.get("PayloadContent", [])]:
            if "PayloadIdentifier" in payload:
                names.append((record.source, payload["PayloadIdentifier"]))
        if "Label" in content:
            names.append((record.source, content["Label"]))
            assert Path(record.path).name == f"{content['Label']}.plist", record.source
    assert names
    outside = [(source, name) for source, name in names if not name.startswith(PREFIX)]
    assert outside == []


def test_a_change_waits_for_the_daemon_that_writes_the_domain_back():
    text = """
[[defaults]]
domain = "org.example.mouse"
key = "Speed"
value = 61
closed = ["MouseDaemon"]
roles = ["owner"]
"""
    mac = FakeMac(running={"MouseDaemon"})
    (outcome,) = plan(mac, text)
    assert outcome.status is Status.BLOCKED
    assert outcome.note == "Stop MouseDaemon: it writes org.example.mouse back itself."
    mac.running.clear()
    (outcome,) = plan(mac, text)
    assert outcome.status is Status.CHANGE
    # The daemon of another account writes another domain: it blocks nothing.
    mac.running_as["bob"] = {"MouseDaemon"}
    (outcome,) = plan(mac, text)
    assert outcome.status is Status.CHANGE
