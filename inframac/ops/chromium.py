"""Chromium extension records: an extension that Chromium installs from a CRX file.

```{code-block} toml
[[chromium-extension]]
extension = "mbabkkbpkphnkgnilnfhjkfmgahmohpe"
version = "2026.1210.1510"
url = "https://github.com/example/weather/releases/download/{version}/weather.zip"
sha256 = "9f2b4c6d8e0a1b3c5d7e9f1a2b4c6d8e0a1b3c5d7e9f1a2b4c6d8e0a1b3c5d7e"
header = "Q3IyNAMAAAA..."
roles = ["owner"]
```

A change writes two files to the `External Extensions` folder of the data folder
of Chromium, `{home}/Library/Application Support/Chromium`: `{extension}.crx`,
and `{extension}.json`, which names the CRX and its version. Chromium reads the
folder when it starts. It installs the CRX of a new extension, and installs it
again when the JSON file names a higher version.

The CRX is the zip of a release behind a fixed header. The header holds the
public key of a signing key, the signature of that exact zip, and the extension
ID that the key gives. So a change needs no key: it downloads the zip with
`curl`, checks it against `sha256`, then writes the header and the zip.
`inframac pack-extension` computes `extension`, `sha256` and `header` for each
new release, with {func}`pack` and the key of the controller's login keychain.
The same key gives the same ID from one release to the next.

A record can install an extension in ungoogled-chromium `159.0.8154.112` in this
way only:

- Its [`disable-webstore-urls.patch`](https://github.com/ungoogled-software/ungoogled-chromium/blob/159.0.8154.112-1/patches/core/ungoogled-chromium/disable-webstore-urls.patch)
  removes the loop of `ExtensionDownloader::DoStartAllPending` that starts each
  update check. So no extension downloads from an update URL, from the Chrome
  Web Store or from the `ExtensionSettings` and `ExtensionInstallForcelist`
  policies, and no installed extension updates itself.
- Chromium checks an external CRX as a CRX3 file that needs no proof of the Web
  Store, in [`verifier_formats.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/common/verifier_formats.cc#L32-L34),
  and only Google Chrome holds extensions to the store on macOS, in
  [`install_verifier.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/browser/install_verifier.cc#L68-L75).
  So Chromium installs a CRX that any key signs: version `159.0.8154.112`
  installed uBlock Origin Lite `2026.1210.1510`, signed so.
- On macOS, Chromium installs an external extension turned off, and version
  `159.0.8154.112` shows *Action Required* next to its menu button: enable the
  extension there once, in each profile. Chromium has no switch to skip that
  step on macOS: see `prompt_for_external_extensions`
  in [`feature_switch.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/common/feature_switch.cc#L19-L27).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from .files import CAT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


EXTERNAL_FOLDER: Final = "Library/Application Support/Chromium/External Extensions"
"""The folder of the external extensions of Chromium, in a home folder."""

SIGNING_KEY: Final = "keychain:inframac-chromium-extensions"
"""The default signing key of `pack-extension`: a private key in PEM, encoded in
base64, in the controller's login keychain."""

CRX_MAGIC: Final = b"Cr24"
"""The first bytes of a CRX file."""

CRX_VERSION: Final = 3
"""The version of the CRX format that Chromium reads."""

CRX_PREFIX_SIZE: Final = 12
"""The bytes before the header message: the magic, the version and the size."""

DOWNLOAD_TIMEOUT: Final = 600.0
"""Seconds before the download of a release stops."""

EXTENSION_RE: Final = re.compile(r"^[a-p]{32}$")
"""An extension ID: 32 letters from `a` to `p`."""

OPENSSL: Final = "/usr/bin/openssl"
"""The LibreSSL of macOS, on the controller."""

SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")

SIGNATURE_CONTEXT: Final = b"CRX3 SignedData\x00"
"""What the signature of a CRX3 file covers first, before its signed data."""

VERSION_PLACEHOLDER: Final = "{version}"
"""Stands for the version in a URL."""

VERSION_RE: Final = re.compile(r"^[0-9]+(\.[0-9]+){0,3}$")
"""An extension version: one to four numbers, as a manifest takes them."""

ZIP_TOKENS: Final = (b"PK\x05\x06", b"PK\x06\x06", b"PK\x06\x07")
"""The end records of a zip. Chromium refuses a CRX header that holds one."""

CHECK_SCRIPT: Final = """\
set -eu
crx=$1 size=$2
[ -f "$crx" ] || exit 1
/usr/bin/head -c "$size" "$crx" | /usr/bin/base64
/usr/bin/tail -c "+$((size + 1))" "$crx" | /usr/bin/shasum -a 256
"""
"""Print the header of a CRX in base64, then the SHA-256 digest of the zip after
it. Arguments: the CRX and the size of its header. Fails when the CRX is
missing."""

INSTALL_SCRIPT: Final = """\
set -eu
url=$1 digest=$2 folder=$3 extension=$4 version=$5 header=$6
/bin/mkdir -p "$folder"
work=$(/usr/bin/mktemp -d "$folder/.inframac.XXXXXX")
trap '/bin/rm -rf "$work"' EXIT
/usr/bin/curl --fail --location --silent --show-error \\
  --output "$work/archive.zip" "$url"
printf '%s  %s\\n' "$digest" "$work/archive.zip" |
  /usr/bin/shasum -a 256 --check --status
printf '%s' "$header" | /usr/bin/base64 --decode > "$work/$extension.crx"
/bin/cat "$work/archive.zip" >> "$work/$extension.crx"
printf '{"external_crx": "%s.crx", "external_version": "%s"}\\n' \\
  "$extension" "$version" > "$work/$extension.json"
/bin/mv -f "$work/$extension.crx" "$folder/$extension.crx"
/bin/mv -f "$work/$extension.json" "$folder/$extension.json"
"""
"""Download the zip of a release, check its digest, then write the CRX and the
JSON file that names it, the CRX first. Arguments: the URL, the SHA-256 digest
of the zip, the folder, the extension ID, the version and the header in base64.

The work folder sits in the folder of the extensions, so each rename stays on
one volume. Chromium reads only the `.json` files of the folder itself."""


def _varint(value: int) -> bytes:
    """An unsigned integer in the varint encoding of protobuf."""
    encoded = bytearray()
    while value > 0x7F:
        encoded.append(value & 0x7F | 0x80)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def _field(number: int, payload: bytes) -> bytes:
    """A length-delimited field of a protobuf message."""
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def _read_varint(data: bytes, position: int) -> tuple[int, int]:
    """The varint at `position`, and the position after it.

    :raises ValueError: when the data ends inside the varint.
    """
    value = shift = 0
    while True:
        if position >= len(data):
            msg = "the header ends inside a number."
            raise ValueError(msg)
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7


def _fields(data: bytes) -> list[tuple[int, bytes]]:
    """The fields of a protobuf message whose fields are all length-delimited.

    :raises ValueError: on another type of field, or a field longer than the
        data.
    """
    found: list[tuple[int, bytes]] = []
    position = 0
    while position < len(data):
        key, position = _read_varint(data, position)
        if key & 7 != 2:
            msg = f"field {key >> 3} of the header is not a string of bytes."
            raise ValueError(msg)
        size, position = _read_varint(data, position)
        end = position + size
        if end > len(data):
            msg = f"field {key >> 3} of the header runs past its end."
            raise ValueError(msg)
        found.append((key >> 3, data[position:end]))
        position = end
    return found


def _letters(crx_id: bytes) -> str:
    """An ID in binary, each hexadecimal digit written as a letter from `a` to `p`."""
    return "".join(chr(ord("a") + int(digit, 16)) for digit in crx_id.hex())


def extension_id(public_key: bytes) -> str:
    """The ID that Chromium gives the extension of a public key.

    It is the first 16 bytes of the SHA-256 digest of the key, as
    `crx_file::id_util::GenerateId` writes them.

    :param public_key: the key, as a `SubjectPublicKeyInfo` in DER.
    """
    return _letters(hashlib.sha256(public_key).digest()[:16])


def signed_data(public_key: bytes) -> bytes:
    """The `SignedData` message of a CRX3 file: the ID of the key, in binary."""
    return _field(1, hashlib.sha256(public_key).digest()[:16])


def signing_payload(signed: bytes, archive: bytes) -> bytes:
    """What the signature of a CRX3 file covers.

    :param signed: the `SignedData` message.
    :param archive: the zip that follows the header.
    """
    return SIGNATURE_CONTEXT + struct.pack("<I", len(signed)) + signed + archive


def crx_header(public_key: bytes, signature: bytes) -> bytes:
    """The bytes of a CRX3 file before its zip.

    :param public_key: the key, as a `SubjectPublicKeyInfo` in DER.
    :param signature: the SHA-256 with RSA signature of the payload that
        {func}`signing_payload` builds.
    """
    proof = _field(1, public_key) + _field(2, signature)
    message = _field(2, proof) + _field(10000, signed_data(public_key))
    return CRX_MAGIC + struct.pack("<II", CRX_VERSION, len(message)) + message


def header_extension(header: bytes) -> str:
    """The extension ID that a CRX3 header declares, once a key of it gives that ID.

    :raises ValueError: when the bytes are no CRX3 header, when a key of the header
        gives another ID, or when the header holds a zip end record.
    """
    if header[:4] != CRX_MAGIC or len(header) < CRX_PREFIX_SIZE:
        msg = "the header does not start like a CRX file."
        raise ValueError(msg)
    version, size = struct.unpack("<II", header[4:CRX_PREFIX_SIZE])
    if version != CRX_VERSION:
        msg = f"the header is of CRX version {version}, not {CRX_VERSION}."
        raise ValueError(msg)
    if size != len(header) - CRX_PREFIX_SIZE:
        msg = "the size that the header declares differs from its length."
        raise ValueError(msg)
    if any(token in header for token in ZIP_TOKENS):
        msg = "the header holds a zip end record, which Chromium refuses."
        raise ValueError(msg)
    keys: list[bytes] = []
    signed = None
    for number, payload in _fields(header[CRX_PREFIX_SIZE:]):
        if number == 2:
            keys.append(dict(_fields(payload)).get(1, b""))
        elif number == 10000:
            signed = payload
    crx_id = None if signed is None else dict(_fields(signed)).get(1)
    if crx_id is None or len(crx_id) != 16:
        msg = "the header declares no extension ID."
        raise ValueError(msg)
    declared = _letters(crx_id)
    if not any(extension_id(key) == declared for key in keys):
        msg = f"no key of the header gives the ID {declared}."
        raise ValueError(msg)
    return declared


@dataclass(frozen=True)
class Packed:
    """The keys of a `chromium-extension` record, for the zip of one release."""

    extension: str
    sha256: str
    header: str
    """The CRX3 header, in base64."""


def _openssl(arguments: Sequence[str], key: bytes) -> bytes:
    """Run `openssl` with the private key on its stdin, and return its output.

    :raises ValueError: when `openssl` fails, like on a key that it cannot read.
    """
    result = subprocess.run(
        [OPENSSL, *arguments], input=key, capture_output=True, check=False
    )
    if result.returncode:
        error = result.stderr.decode("UTF-8", "replace").strip().splitlines()
        msg = f"openssl {arguments[0]} failed: {error[-1] if error else 'no output'}"
        raise ValueError(msg)
    return result.stdout


def pack(archive: bytes, private_key: bytes) -> Packed:
    """Sign the zip of a release, and return the keys of its record.

    `openssl` reads the private key on its stdin, so the key reaches no file and
    no command line. The signature is checked against the public key before it
    goes into the header.

    :param archive: the bytes of the zip.
    :param private_key: the RSA private key, in PEM.
    :raises ValueError: when `openssl` cannot read the key, or when the
        signature does not check.
    """
    public_key = _openssl(("pkey", "-pubout", "-outform", "DER"), private_key)
    public_pem = _openssl(("pkey", "-pubout"), private_key)
    payload = signing_payload(signed_data(public_key), archive)
    with tempfile.TemporaryDirectory(prefix="inframac-") as folder:
        payload_file = Path(folder) / "payload"
        payload_file.write_bytes(payload)
        signature = _openssl(
            ("dgst", "-sha256", "-sign", "/dev/stdin", str(payload_file)),
            private_key,
        )
        key_file = Path(folder) / "public.pem"
        key_file.write_bytes(public_pem)
        signature_file = Path(folder) / "signature"
        signature_file.write_bytes(signature)
        checked = subprocess.run(
            [
                OPENSSL,
                "dgst",
                "-sha256",
                "-verify",
                str(key_file),
                "-signature",
                str(signature_file),
                str(payload_file),
            ],
            capture_output=True,
            check=False,
        )
    if checked.returncode:
        msg = "the signature of the zip does not check against its key."
        raise ValueError(msg)
    header = crx_header(public_key, signature)
    return Packed(
        extension=header_extension(header),
        sha256=hashlib.sha256(archive).hexdigest(),
        header=base64.b64encode(header).decode("ascii"),
    )


@dataclass(frozen=True)
class CrxState:
    """What the folder of the external extensions holds for one extension."""

    json_file: str | None
    """The text of the JSON file. `None` when the file is missing."""

    header: str | None
    """The header of the CRX, in base64. `None` when the CRX is missing."""

    sha256: str | None
    """The SHA-256 digest of the zip after the header."""

    def show(self) -> str:
        """A short form of the state, for the report."""
        if self.json_file is None:
            return "absent"
        try:
            version = json.loads(self.json_file).get("external_version")
        except (ValueError, AttributeError):
            version = None
        crx = "absent" if self.header is None else "present"
        return f"{version or 'unreadable JSON'}, CRX {crx}"


MISSING: Final = CrxState(None, None, None)
"""The state of an extension that the folder lacks."""


def _fact_key(scope: Scope, extension: str) -> tuple[Any, ...]:
    return ("chromium-extension", scope.account, extension)


def _read_states(scope: Scope, records: Sequence[ChromiumExtensionRecord]) -> None:
    """Read the files of `records` in one round trip."""
    if not records:
        return
    commands: list[tuple[str, ...]] = []
    for record in records:
        path = f"{record.folder(scope)}/{record.extension}"
        commands.extend((
            (CAT, f"{path}.json"),
            (
                "/bin/sh",
                "-c",
                CHECK_SCRIPT,
                "inframac",
                f"{path}.crx",
                str(record.header_size),
            ),
        ))
    results = scope.target.run_batch(commands, account=scope.run_as)
    for index, record in enumerate(records):
        cat, check = results[2 * index], results[2 * index + 1]
        lines = check.stdout.splitlines() if check.ok else []
        digest = lines[1].split() if len(lines) > 1 else []
        state = CrxState(
            json_file=cat.stdout if cat.ok else None,
            header=lines[0].strip() if lines else None,
            sha256=digest[0] if digest else None,
        )
        scope.facts.store(_fact_key(scope, record.extension), state)


@dataclass(frozen=True, kw_only=True)
class ChromiumExtensionRecord(Record):
    """An extension that Chromium installs from a CRX of its external extensions."""

    kind: ClassVar[str] = "chromium-extension"

    extension: str
    """The extension ID that the key of `header` gives."""

    version: str
    """The release, like `2026.1210.1510`. No job bumps it: update it by hand,
    with a release past the cooldown of `[tool.repomatic] minimum-release-age`,
    then run `inframac pack-extension` on its zip."""

    url: str
    """The URL of the zip of the release. `{version}` stands for the version."""

    sha256: str
    """The SHA-256 digest of the zip."""

    header: str
    """The CRX3 header that `inframac pack-extension` prints for the zip, in
    base64."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not EXTENSION_RE.match(self.extension):
            msg = f"extension {self.extension!r} is not 32 letters from a to p."
            raise ValueError(msg)
        if not VERSION_RE.match(self.version):
            msg = f"version {self.version!r} is not one to four numbers."
            raise ValueError(msg)
        if not self.url.startswith("https://"):
            msg = f"url {self.url!r} does not start with https://."
            raise ValueError(msg)
        if not SHA256_RE.match(self.sha256):
            msg = "sha256 must be 64 lowercase hexadecimal digits."
            raise ValueError(msg)
        declared = header_extension(self.header_bytes)
        if declared != self.extension:
            msg = f"the header is for the extension {declared}, not {self.extension}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("chromium-extension", self.extension)

    @property
    def id(self) -> str:
        return f"chromium-extension:{self.extension}"

    @property
    def header_bytes(self) -> bytes:
        """The header, decoded.

        :raises ValueError: when `header` is not base64.
        """
        try:
            return base64.b64decode(self.header, validate=True)
        except binascii.Error:
            msg = "the header is not base64."
            raise ValueError(msg) from None

    @property
    def header_size(self) -> int:
        """The size of the header in bytes, where the zip starts in the CRX."""
        return len(self.header_bytes)

    @property
    def download_url(self) -> str:
        """The URL, with its version."""
        return self.url.replace(VERSION_PLACEHOLDER, self.version)

    def folder(self, scope: Scope) -> str:
        """The folder of the external extensions of the account."""
        return f"{scope.home}/{EXTERNAL_FOLDER}"

    def json_text(self) -> str:
        """The JSON file that names the CRX and its version, as the change writes it."""
        return (
            f'{{"external_crx": "{self.extension}.crx",'
            f' "external_version": "{self.version}"}}\n'
        )

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read the files of every record of `records` in one round trip."""
        _read_states(
            scope,
            [
                record
                for record in records
                if isinstance(record, ChromiumExtensionRecord)
            ],
        )

    def resolve(self, scope: Scope) -> Outcome:
        key = _fact_key(scope, self.extension)
        if not scope.facts.known(key):
            _read_states(scope, [self])
        state = scope.facts.value(key, lambda: MISSING)
        canonical = base64.b64encode(self.header_bytes).decode("ascii")
        if (
            state.json_file == self.json_text()
            and state.header == canonical
            and state.sha256 == self.sha256
        ):
            return scope.outcome(
                self, Status.OK, current=self.version, desired=self.version
            )
        step = Step(
            (
                "/bin/sh",
                "-c",
                INSTALL_SCRIPT,
                "inframac",
                self.download_url,
                self.sha256,
                self.folder(scope),
                self.extension,
                self.version,
                canonical,
            ),
            account=scope.run_as,
            timeout=DOWNLOAD_TIMEOUT,
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=state.show(),
            desired=self.version,
            steps=(step,),
        )
