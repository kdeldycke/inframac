"""Chromium extension records: the CRX3 header, the record and its scripts."""

from __future__ import annotations

import base64
import hashlib
import struct
import subprocess
import sys

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.ops.chromium import (
    CHECK_SCRIPT,
    CRX_MAGIC,
    CRX_VERSION,
    INSTALL_SCRIPT,
    OPENSSL,
    _field,
    _fields,
    crx_header,
    extension_id,
    header_extension,
    pack,
    signed_data,
    signing_payload,
)

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

macos_only = pytest.mark.skipif(
    sys.platform != "darwin", reason="Runs the tools of macOS."
)

KEY = b"a public key of the weather station"
"""Bytes that stand for a public key: the header only hashes them."""

ARCHIVE = b"PK\x03\x04 the zip of the weather extension"

FOLDER = "/Users/alice/Library/Application Support/Chromium/External Extensions"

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
