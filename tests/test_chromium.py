"""Chromium extension records: the CRX3 header, the record and its scripts."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import sqlite3
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from click_extra import deep_merge

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.engine.run import bundled_records
from inframac.ops.chromium import (
    CHECK_SCRIPT,
    CRX_MAGIC,
    CRX_VERSION,
    HELIUM,
    INSTALL_SCRIPT,
    OPENSSL,
    PYTHON,
    READ_SCRIPT,
    UBLOCK,
    WEBSTORE_INSTALL_SCRIPT,
    WRITE_SCRIPT,
    ChromiumExtensionRecord,
    _field,
    _fields,
    bundle_differences,
    crx_header,
    extension_id,
    header_extension,
    newest_version,
    pack,
    signed_data,
    signing_payload,
)
from inframac.ops.defaults import holds_value
from inframac.ops.files import JsonRecord

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

macos_only = pytest.mark.skipif(
    sys.platform != "darwin", reason="Runs the tools of macOS."
)

KEY = b"a public key of the weather station"
"""Bytes that stand for a public key: the header only hashes them."""

ARCHIVE = b"PK\x03\x04 the zip of the weather extension"

FOLDER = "/Users/alice/Library/Application Support/net.imput.helium/External Extensions"

URL = "https://example.org/weather/{version}/weather.zip"


def record_text(
    archive: bytes = ARCHIVE, version: str = "1.2.3", key: bytes = KEY
) -> str:
    header = base64.b64encode(crx_header(key, b"a signature")).decode("ascii")
    return f"""
[[chromium-extension]]
extension = "{extension_id(key)}"
version = "{version}"
url = "{URL}"
sha256 = "{hashlib.sha256(archive).hexdigest()}"
header = "{header}"
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("public_key", "expected"),
    [
        (b"test", "jpignaibiiemhngfjkcpokkamffknabf"),
        (b"_", "ncocknphbhhlhkikpnnlmbcnbgdempcd"),
    ],
)
def test_the_extension_id_follows_the_test_vectors_of_chromium(public_key, expected):
    """The vectors of `components/crx_file/id_util_unittest.cc` in Chromium."""
    assert extension_id(public_key) == expected


def test_a_header_declares_the_id_of_its_key():
    header = crx_header(KEY, b"a signature")
    assert header[:4] == CRX_MAGIC
    assert struct.unpack("<II", header[4:12]) == (CRX_VERSION, len(header) - 12)
    assert header_extension(header) == extension_id(KEY)


def test_a_header_whose_key_gives_another_id_is_refused():
    proof = _field(1, KEY) + _field(2, b"a signature")
    message = _field(2, proof) + _field(10000, signed_data(b"another key"))
    header = CRX_MAGIC + struct.pack("<II", CRX_VERSION, len(message)) + message
    with pytest.raises(ValueError, match="no key of the header gives"):
        header_extension(header)


@pytest.mark.parametrize(
    ("header", "problem"),
    [
        (b"PK\x03\x04" + bytes(8), "does not start like a CRX"),
        (CRX_MAGIC + struct.pack("<II", 2, 0), "CRX version 2"),
        (CRX_MAGIC + struct.pack("<II", 3, 9), "size that the header declares"),
        (crx_header(KEY, b"sun PK\x05\x06 rain"), "zip end record"),
    ],
)
def test_a_malformed_header_is_refused(header, problem):
    with pytest.raises(ValueError, match=problem):
        header_extension(header)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            lambda text: text.replace('version = "1.2.3"', 'version = "1.2.3-rc"'),
            "version",
        ),
        (lambda text: text.replace("https://", "http://"), "https://"),
        (
            lambda text: text.replace(extension_id(KEY), extension_id(b"other")),
            "the header is for the extension",
        ),
        (lambda text: text.replace('header = "', 'header = "*'), "not base64"),
    ],
)
def test_a_record_that_does_not_hold_together_does_not_load(change, problem):
    with pytest.raises(RecordError, match=problem):
        records(change(record_text()))


def test_an_extension_goes_in_once_then_holds():
    mac = FakeMac(downloads={URL.replace("{version}", "1.2.3"): ARCHIVE})
    outcomes = plan(mac, record_text())
    assert (outcomes[0].status, outcomes[0].current) == (Status.CHANGE, "absent")
    assert [outcome.status for outcome in apply(mac, record_text())] == [Status.APPLIED]
    crx = mac.blobs[f"{FOLDER}/{extension_id(KEY)}.crx"]
    assert crx == crx_header(KEY, b"a signature") + ARCHIVE
    assert mac.files[f"{FOLDER}/{extension_id(KEY)}.json"].content == (
        f'{{"external_crx": "{extension_id(KEY)}.crx", "external_version": "1.2.3"}}\n'
    )
    assert [outcome.status for outcome in plan(mac, record_text())] == [Status.OK]


def test_a_new_release_replaces_the_extension():
    newer = ARCHIVE + b" with snow"
    mac = FakeMac(
        downloads={
            URL.replace("{version}", "1.2.3"): ARCHIVE,
            URL.replace("{version}", "1.3.0"): newer,
        }
    )
    apply(mac, record_text())
    outcomes = plan(mac, record_text(newer, "1.3.0"))
    assert (outcomes[0].status, outcomes[0].current) == (
        Status.CHANGE,
        "1.2.3, CRX present",
    )
    assert [outcome.status for outcome in apply(mac, record_text(newer, "1.3.0"))] == [
        Status.APPLIED
    ]


def test_a_download_with_another_digest_fails():
    mac = FakeMac(downloads={URL.replace("{version}", "1.2.3"): b"a tampered zip"})
    assert [outcome.status for outcome in apply(mac, record_text())] == [Status.FAILED]
    assert not mac.blobs


@macos_only
def test_pack_signs_a_crx_that_openssl_checks(tmp_path):
    private_key = subprocess.run(
        [OPENSSL, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
        capture_output=True,
        check=True,
    ).stdout
    packed = pack(ARCHIVE, private_key)
    header = base64.b64decode(packed.header)
    assert packed.sha256 == hashlib.sha256(ARCHIVE).hexdigest()
    assert header_extension(header) == packed.extension
    public_key = subprocess.run(
        [OPENSSL, "pkey", "-pubout", "-outform", "DER"],
        input=private_key,
        capture_output=True,
        check=True,
    ).stdout
    proofs = [payload for number, payload in _fields(header[12:]) if number == 2]
    signature = dict(_fields(proofs[0]))[2]
    assert dict(_fields(proofs[0]))[1] == public_key
    (tmp_path / "payload").write_bytes(
        signing_payload(signed_data(public_key), ARCHIVE)
    )
    (tmp_path / "signature").write_bytes(signature)
    (tmp_path / "public.pem").write_bytes(
        subprocess.run(
            [OPENSSL, "pkey", "-pubout"],
            input=private_key,
            capture_output=True,
            check=True,
        ).stdout
    )
    checked = subprocess.run(
        [
            OPENSSL,
            "dgst",
            "-sha256",
            "-verify",
            str(tmp_path / "public.pem"),
            "-signature",
            str(tmp_path / "signature"),
            str(tmp_path / "payload"),
        ],
        capture_output=True,
        check=False,
    )
    assert checked.returncode == 0, checked.stderr


@macos_only
def test_the_scripts_write_a_crx_that_they_read_back(tmp_path):
    """The real scripts, with a zip that `curl` reads from a file URL."""
    archive = tmp_path / "weather.zip"
    archive.write_bytes(ARCHIVE)
    folder = tmp_path / "External Extensions"
    header = crx_header(KEY, b"a signature")
    extension = extension_id(KEY)
    subprocess.run(
        [
            "/bin/sh",
            "-c",
            INSTALL_SCRIPT,
            "inframac",
            archive.as_uri(),
            hashlib.sha256(ARCHIVE).hexdigest(),
            str(folder),
            extension,
            "1.2.3",
            base64.b64encode(header).decode("ascii"),
        ],
        check=True,
    )
    assert sorted(path.name for path in folder.iterdir()) == [
        f"{extension}.crx",
        f"{extension}.json",
    ]
    assert (folder / f"{extension}.crx").read_bytes() == header + ARCHIVE
    (record,) = records(record_text())
    assert (folder / f"{extension}.json").read_text(
        encoding="UTF-8"
    ) == record.json_text()
    checked = subprocess.run(
        [
            "/bin/sh",
            "-c",
            CHECK_SCRIPT,
            "inframac",
            str(folder / f"{extension}.crx"),
            str(len(header)),
        ],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=True,
    )
    lines = checked.stdout.splitlines()
    assert lines[0] == base64.b64encode(header).decode("ascii")
    assert lines[1].split()[0] == hashlib.sha256(ARCHIVE).hexdigest()


@macos_only
def test_the_install_script_refuses_a_zip_with_another_digest(tmp_path):
    archive = tmp_path / "weather.zip"
    archive.write_bytes(ARCHIVE)
    folder = tmp_path / "External Extensions"
    result = subprocess.run(
        [
            "/bin/sh",
            "-c",
            INSTALL_SCRIPT,
            "inframac",
            archive.as_uri(),
            "0" * 64,
            str(folder),
            extension_id(KEY),
            "1.2.3",
            base64.b64encode(crx_header(KEY, b"a signature")).decode("ascii"),
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert list(folder.iterdir()) == []


SWITCHES = """
enabled = true
incognito = true
pinned = true

[chromium-extension.storage]
forecastSeen = true
"""

PROFILE = "/Users/alice/Library/Application Support/net.imput.helium"


def settings_text(archive: bytes = ARCHIVE, version: str = "1.2.3") -> str:
    return record_text(archive, version).replace(
        'roles = ["owner"]\n', 'roles = ["owner"]\n' + SWITCHES
    )


def settings_mac(**fields) -> FakeMac:
    return FakeMac(
        downloads={URL.replace("{version}", "1.2.3"): ARCHIVE},
        command_line_tools=True,
        **fields,
    )


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            ("forecastSeen = true", "forecastSeen = 2026-12-21T10:00:00"),
            "storage takes strings",
        ),
        (("enabled = true\n", ""), "storage and ublock.lists need enabled = true"),
    ],
)
def test_a_wrong_storage_table_does_not_load(change, problem):
    with pytest.raises(RecordError, match=problem):
        records(settings_text().replace(*change))


def test_the_switches_and_storage_go_in_once_helium_installs_the_extension():
    mac = settings_mac()
    outcomes = plan(mac, settings_text())
    assert (outcomes[0].status, outcomes[0].current) == (
        Status.CHANGE,
        "absent; differs: not installed",
    )
    install, session = outcomes[0].steps
    assert install.argv[2] == INSTALL_SCRIPT
    assert session.root and session.input == WRITE_SCRIPT
    assert session.argv[-3:] == (
        PROFILE,
        extension_id(KEY),
        json.dumps(
            {
                "enabled": True,
                "incognito": True,
                "pinned": True,
                "storage": {"forecastSeen": True},
            },
            sort_keys=True,
        ),
    )
    assert [outcome.status for outcome in apply(mac, settings_text())] == [
        Status.APPLIED
    ]
    state = mac.helium[extension_id(KEY)]
    assert (state["enabled"], state["incognito"], state["pinned"]) == (True,) * 3
    assert state["storage"] == {"forecastSeen": True}
    assert [outcome.status for outcome in plan(mac, settings_text())] == [Status.OK]


def test_a_storage_value_changed_by_hand_shows_and_goes_back():
    mac = settings_mac()
    apply(mac, settings_text())
    mac.helium[extension_id(KEY)]["storage"]["forecastSeen"] = False
    outcomes = plan(mac, settings_text())
    assert (outcomes[0].status, outcomes[0].current) == (
        Status.CHANGE,
        "1.2.3; differs: storage.forecastSeen",
    )
    assert len(outcomes[0].steps) == 1
    assert [outcome.status for outcome in apply(mac, settings_text())] == [
        Status.APPLIED
    ]
    assert mac.helium[extension_id(KEY)]["storage"] == {"forecastSeen": True}


@pytest.mark.parametrize(
    ("fields", "note"),
    [
        ({"running_as": {"alice": {"Helium"}}}, "Quit Helium"),
        ({"console": "bob"}, "gui-session"),
        ({"helium_app": False}, "Install Helium"),
        ({"helium_quarantine": "0181;6b2a2181;Homebrew Cask;"}, "Open Helium once"),
    ],
)
def test_a_change_of_the_switches_waits_for_what_it_needs(fields, note):
    mac = settings_mac(**fields)
    outcomes = plan(mac, settings_text())
    assert outcomes[0].status == Status.BLOCKED
    assert note in outcomes[0].note
    assert outcomes[0].current == "absent; differs: not installed"


def test_a_change_starts_a_helium_that_gatekeeper_approved():
    mac = settings_mac(helium_quarantine="01c1;6b2a2181;Homebrew Cask;")
    outcomes = plan(mac, settings_text())
    assert outcomes[0].status == Status.CHANGE


def test_the_switches_wait_for_the_command_line_tools():
    mac = settings_mac()
    mac.command_line_tools = False
    outcomes = plan(mac, settings_text())
    assert outcomes[0].status == Status.BLOCKED
    assert "command-line-tools" in outcomes[0].note


BUNDLE = {
    "version": "1.77.4",
    "defaults": ["easylist", "helium-unbreak", "plowe-0"],
    "rules": ["*$permissions=browsing-topics=(),badfilter", "search.example##dialog"],
}
"""The uBlock Origin of a Helium, as the read script prints it."""

UBLOCK_RECORD = f"""
[[chromium-extension]]
extension = "{UBLOCK}"
builtin = true
version = "1.77.4"
enabled = true
roles = ["owner"]

[chromium-extension.ublock]
defaults = ["plowe-0", "helium-unbreak", "easylist"]
lists = ["easylist", "plowe-0", "user-filters"]
rules = ["search.example##dialog", "*$permissions=browsing-topics=(),badfilter"]
"""


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (
            UBLOCK_RECORD.replace("builtin = true", "builtin = true\nwebstore = true"),
            "builtin = true takes no url",
        ),
        (
            UBLOCK_RECORD.replace(UBLOCK, "jpignaibiiemhngfjkcpokkamffknabf"),
            "Helium bundles uBlock Origin alone",
        ),
        (
            UBLOCK_RECORD.replace('version = "1.77.4"\n', ""),
            "needs the version of the bundle",
        ),
        (
            UBLOCK_RECORD.replace("lists = [", "colors = []\nlists = ["),
            "ublock holds unknown keys colors",
        ),
        (
            UBLOCK_RECORD.replace('"user-filters"', '"User filters"'),
            "takes the keys of filter lists",
        ),
        (
            record_text() + '\n[chromium-extension.ublock]\nlists = ["easylist"]\n',
            "ublock needs builtin = true",
        ),
    ],
)
def test_a_wrong_ublock_record_does_not_load(text, problem):
    with pytest.raises(RecordError, match=problem):
        records(text)


def test_the_ublock_origin_of_helium_takes_its_lists():
    mac = settings_mac(ublock_bundle=BUNDLE)
    outcomes = plan(mac, UBLOCK_RECORD)
    assert (outcomes[0].status, outcomes[0].current) == (
        Status.CHANGE,
        "1.77.4; differs: not loaded",
    )
    (session,) = outcomes[0].steps
    assert json.loads(session.argv[-1]) == {
        "enabled": True,
        "ublock": ["easylist", "plowe-0", "user-filters"],
    }
    assert [outcome.status for outcome in apply(mac, UBLOCK_RECORD)] == [Status.APPLIED]
    assert [outcome.status for outcome in plan(mac, UBLOCK_RECORD)] == [Status.OK]
    mac.helium[UBLOCK]["selected"].append("helium-unbreak")
    outcomes = plan(mac, UBLOCK_RECORD)
    assert (outcomes[0].status, outcomes[0].current) == (
        Status.CHANGE,
        "1.77.4; differs: ublock.lists",
    )


@pytest.mark.parametrize(
    ("fields", "current"),
    [
        (
            {"ublock_bundle": {**BUNDLE, "version": "1.78.0"}},
            "1.78.0; differs: version",
        ),
        (
            {
                "ublock_bundle": {
                    **BUNDLE,
                    "rules": [*BUNDLE["rules"], "*$ping,badfilter"],
                }
            },
            "1.77.4; differs: ublock.rules",
        ),
        (
            {"ublock_bundle": {**BUNDLE, "defaults": ["easylist"]}},
            "1.77.4; differs: ublock.defaults",
        ),
        ({"ublock_bundle": None}, "unknown; differs: bundle unreadable"),
    ],
)
def test_a_new_bundle_of_helium_stops_the_record_for_a_review(fields, current):
    outcomes = plan(settings_mac(**fields), UBLOCK_RECORD)
    assert (outcomes[0].status, outcomes[0].current) == (Status.BLOCKED, current)
    assert "review" in outcomes[0].note
    assert outcomes[0].steps == ()


def test_the_ublock_origin_of_helium_needs_helium():
    outcomes = plan(settings_mac(helium_app=False, ublock_bundle=BUNDLE), UBLOCK_RECORD)
    assert outcomes[0].status == Status.BLOCKED
    assert "Install Helium" in outcomes[0].note


EXTENSION_FILES = {
    "manifest.json": json.dumps({
        "manifest_version": 3,
        "name": "Weather",
        "version": "1.0",
        "action": {},
        "options_page": "options.html",
        "permissions": ["storage"],
    }),
    "options.html": "<!doctype html><title>Weather</title>\n",
}
"""An extension with an options page, where a change writes its storage."""


def run_scripts(
    profile: Path,
    extension: str,
    payload: dict[str, Any],
    options: dict[str, Any],
) -> dict[str, Any]:
    """Run the write script, then the read script, on a profile of the real Helium."""
    written = subprocess.run(
        [
            PYTHON,
            "-I",
            "-c",
            WRITE_SCRIPT,
            str(profile),
            extension,
            json.dumps(payload),
            "--mock-keychain",
        ],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        timeout=300,
        check=False,
    )
    assert written.returncode == 0, written.stderr
    read = subprocess.run(
        [PYTHON, "-I", "-c", READ_SCRIPT, str(profile), extension, json.dumps(options)],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=True,
    )
    return json.loads(read.stdout)


@pytest.mark.once
@macos_only
def test_a_real_helium_takes_the_switches_and_the_storage(tmp_path):
    """Install a small extension, set it through DevTools, then read it back.

    It runs the real Helium of /Applications on a new profile, with a fake
    keychain, and reads the LevelDB database that Helium wrote.
    """
    if not Path(HELIUM).exists() or not Path(PYTHON).exists():
        pytest.skip("Needs Helium and the Command Line Tools.")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, content in EXTENSION_FILES.items():
            bundle.writestr(name, content)
    private_key = subprocess.run(
        [OPENSSL, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
        capture_output=True,
        check=True,
    ).stdout
    packed = pack(archive.getvalue(), private_key)
    profile = tmp_path / "Helium"
    folder = profile / "External Extensions"
    folder.mkdir(parents=True)
    (folder / f"{packed.extension}.crx").write_bytes(
        base64.b64decode(packed.header) + archive.getvalue()
    )
    (folder / f"{packed.extension}.json").write_text(
        f'{{"external_crx": "{packed.extension}.crx", "external_version": "1.0"}}\n',
        encoding="UTF-8",
    )
    state = run_scripts(
        profile,
        packed.extension,
        {
            "enabled": True,
            "incognito": True,
            "pinned": True,
            "storage": {"forecastSeen": True},
        },
        {"storage": ["forecastSeen"], "ublock": False},
    )
    assert (state["enabled"], state["incognito"], state["pinned"]) == (True,) * 3
    assert state["storage"] == {"forecastSeen": True}


@pytest.mark.once
@macos_only
def test_a_real_helium_takes_the_lists_of_its_ublock_origin(tmp_path):
    """Set the lists of the uBlock Origin of Helium, then read them and the bundle.

    It runs the real Helium of /Applications on a new profile, where its services
    are off: uBlock Origin compiles the lists that Helium bundles, with no request
    to the network. The bundle must hold what the record pins.
    """
    if not Path(HELIUM).exists() or not Path(PYTHON).exists():
        pytest.skip("Needs Helium and the Command Line Tools.")
    (record,) = [
        record
        for record in bundled_records()
        if isinstance(record, ChromiumExtensionRecord) and record.builtin
    ]
    lists = (record.ublock or {})["lists"]
    state = run_scripts(
        tmp_path / "Helium",
        UBLOCK,
        {"enabled": True, "incognito": True, "pinned": True, "ublock": lists},
        {"storage": [], "ublock": True},
    )
    assert (state["enabled"], state["incognito"], state["pinned"]) == (True,) * 3
    assert sorted(state["ublock"]["selected"]) == sorted(lists)
    bundle = state["ublock"]["bundle"]
    assert bundle_differences(record.version, record.ublock or {}, bundle) == []


@pytest.mark.once
@macos_only
def test_a_real_helium_deletes_the_cookies_of_other_sites_at_quit(tmp_path):
    """Helium keeps the cookies of claude.ai and deletes the others when it quits.

    It writes the values of the bundled records of the `owner` account into the
    `Preferences` file of a new profile, as on a Mac where Helium never ran, sets
    a cookie on two sites through DevTools, quits, then reads the cookie database.
    """
    if not Path(HELIUM).exists():
        pytest.skip("Needs Helium.")
    values: dict[str, Any] = {}
    for record in bundled_records():
        if (
            isinstance(record, JsonRecord)
            and record.path.endswith("/net.imput.helium/Default/Preferences")
            and "owner" in record.roles
        ):
            values = deep_merge(values, record.values)
    assert "profile" in values
    profile = tmp_path / "Helium"
    preferences = profile / "Default" / "Preferences"
    preferences.parent.mkdir(parents=True)
    preferences.write_text(json.dumps(values), encoding="UTF-8")
    script: dict[str, Any] = {"__name__": "write_script"}
    exec(WRITE_SCRIPT, script)
    session = script["Session"](str(profile), True)
    expires = int(time.time()) + 24 * 3600
    cookies = [
        {
            "name": "fig",
            "value": "1",
            "url": f"https://{host}/",
            "secure": True,
            "expires": expires,
        }
        for host in ("claude.ai", "orchard.example")
    ]
    try:
        session.send("Storage.setCookies", {"cookies": cookies})
    finally:
        assert session.close() == 0
    database = f"file:{profile / 'Default' / 'Cookies'}?mode=ro"
    with contextlib.closing(sqlite3.connect(database, uri=True)) as connection:
        hosts = connection.execute("SELECT DISTINCT host_key FROM cookies").fetchall()
    assert hosts == [("claude.ai",)]
    assert holds_value(json.loads(preferences.read_text(encoding="UTF-8")), values)


def write_script_names() -> dict[str, Any]:
    """The names that the write script defines, without its `main()`."""
    script: dict[str, Any] = {"__name__": "write_script"}
    exec(WRITE_SCRIPT, script)
    return script


def test_the_write_script_waits_again_after_a_call_that_times_out():
    session = object.__new__(write_script_names()["Session"])
    answers = iter([TimeoutError("Helium did not answer in time."), "complete"])

    def evaluate(page, expression, timeout=60):
        answer = next(answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    session.evaluate = evaluate
    assert session.wait_for("page", "document.readyState", 30) == "complete"


def test_the_write_script_starts_helium_with_no_code_signing_clone(monkeypatch):
    script = write_script_names()
    started = []

    def popen(arguments, **_):
        started.append(arguments)

    monkeypatch.setattr(script["subprocess"], "Popen", popen)
    session = script["Session"]("profile", True)
    os.close(session.command_write)
    os.close(session.result_read)
    ((program, *switches),) = started
    assert program == HELIUM
    assert "--disable-features=MacAppCodeSignClone" in switches


WEBSTORE_ID = "jpignaibiiemhngfjkcpokkamffknabf"
"""An extension ID for a record of the Chrome Web Store."""

WEBSTORE_RECORD = f"""
[[chromium-extension]]
extension = "{WEBSTORE_ID}"
webstore = true
roles = ["owner"]
"""


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (
            WEBSTORE_RECORD.replace(
                "webstore = true", 'webstore = true\nversion = "1.0"'
            ),
            "webstore = true takes no version",
        ),
        (WEBSTORE_RECORD.replace("webstore = true\n", ""), "missing keys header"),
    ],
)
def test_a_record_takes_a_pinned_zip_or_the_web_store(text, problem):
    with pytest.raises(RecordError, match=problem):
        records(text)


@pytest.mark.parametrize(
    ("answer", "version"),
    [
        (
            (
                '<gupdate><app appid="x" status="ok"><updatecheck codebase="https://x"'
                ' status="ok" version="1.0.120"/></app></gupdate>'
            ),
            "1.0.120",
        ),
        ('<updatecheck _esbAllowlist="false" status="noupdate"/>', None),
        ("", None),
    ],
)
def test_the_newest_version_comes_from_an_answer_with_the_ok_status(answer, version):
    assert newest_version(answer) == version


def test_a_web_store_extension_follows_the_newest_build():
    mac = FakeMac(webstore={WEBSTORE_ID: ("1.0", b"a CRX of the sun")})
    outcomes = plan(mac, WEBSTORE_RECORD)
    assert (outcomes[0].status, outcomes[0].desired) == (Status.CHANGE, "1.0")
    (step,) = outcomes[0].steps
    assert "response=redirect" in step.argv[4]
    assert "prodversion=159.0.8154.58" in step.argv[4]
    assert [outcome.status for outcome in apply(mac, WEBSTORE_RECORD)] == [
        Status.APPLIED
    ]
    assert [outcome.status for outcome in plan(mac, WEBSTORE_RECORD)] == [Status.OK]
    mac.webstore[WEBSTORE_ID] = ("1.1", b"a CRX of the snow")
    outcomes = plan(mac, WEBSTORE_RECORD)
    assert (outcomes[0].status, outcomes[0].current, outcomes[0].desired) == (
        Status.CHANGE,
        "1.0, CRX present",
        "1.1",
    )
    assert [outcome.status for outcome in apply(mac, WEBSTORE_RECORD)] == [
        Status.APPLIED
    ]
    assert mac.blobs[f"{FOLDER}/{WEBSTORE_ID}.crx"] == b"a CRX of the snow"


def test_a_web_store_extension_keeps_its_build_when_the_store_does_not_answer():
    mac = FakeMac(webstore={WEBSTORE_ID: ("1.0", b"a CRX of the sun")})
    apply(mac, WEBSTORE_RECORD)
    mac.webstore.clear()
    assert [outcome.status for outcome in plan(mac, WEBSTORE_RECORD)] == [Status.OK]


@pytest.mark.parametrize(
    ("fields", "status"),
    [({}, Status.ERROR), ({"helium_app": False}, Status.BLOCKED)],
)
def test_a_web_store_extension_needs_an_answer_and_helium(fields, status):
    mac = FakeMac(**fields)
    assert [outcome.status for outcome in plan(mac, WEBSTORE_RECORD)] == [status]


@macos_only
def test_the_web_store_script_reads_the_version_of_the_crx(tmp_path):
    """The real script, with a CRX that `curl` reads from a file URL."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("manifest.json", json.dumps({"version": "2.4.1"}))
    crx = tmp_path / "weather.crx"
    crx.write_bytes(crx_header(KEY, b"a signature") + archive.getvalue())
    folder = tmp_path / "External Extensions"
    subprocess.run(
        [
            "/bin/sh",
            "-c",
            WEBSTORE_INSTALL_SCRIPT,
            "inframac",
            crx.as_uri(),
            str(folder),
            WEBSTORE_ID,
        ],
        check=True,
    )
    assert (folder / f"{WEBSTORE_ID}.crx").read_bytes() == crx.read_bytes()
    assert json.loads((folder / f"{WEBSTORE_ID}.json").read_text(encoding="UTF-8")) == {
        "external_crx": f"{WEBSTORE_ID}.crx",
        "external_version": "2.4.1",
    }


def test_every_extension_of_the_package_runs_in_incognito():
    """The rule of `AGENTS.md`: each browser extension runs in private browsing."""
    extensions = [
        record
        for record in bundled_records()
        if isinstance(record, ChromiumExtensionRecord)
    ]
    assert extensions
    assert [record.id for record in extensions if record.incognito is not True] == []
