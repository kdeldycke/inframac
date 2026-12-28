"""Chromium extension records: an extension of Helium, the browser built on Chromium.

```{code-block} toml
[[chromium-extension]]
extension = "mbabkkbpkphnkgnilnfhjkfmgahmohpe"
version = "2026.1210.1510"
url = "https://github.com/example/weather/releases/download/{version}/weather.zip"
sha256 = "9f2b4c6d8e0a1b3c5d7e9f1a2b4c6d8e0a1b3c5d7e9f1a2b4c6d8e0a1b3c5d7e"
header = "Q3IyNAMAAAA..."
enabled = true
incognito = true
pinned = true
roles = ["owner"]

[chromium-extension.storage]
forecastSeen = true
```

A change writes two files to the `External Extensions` folder of the data folder
of Helium, `{home}/Library/Application Support/net.imput.helium`:
`{extension}.crx`, and `{extension}.json`, which names the CRX and its version.
Helium reads the folder when it starts. It installs the CRX of a new extension,
and installs it again when the JSON file names a higher version.

A report of 2026 says that Helium uninstalls an extension at its next start once
its JSON file is gone, and then does not install it again from the folder.

The CRX is the zip of a release behind a fixed header. The header holds the
public key of a signing key, the signature of that exact zip, and the extension
ID that the key gives. So a change needs no key: it downloads the zip with
`curl`, checks it against `sha256`, then writes the header and the zip.
`inframac pack-extension` computes `extension`, `sha256` and `header` for each
new release, with {func}`pack` and the key of the extension in the controller's
login keychain. The key gives the ID: one key per extension, the same key from
one release to the next.

A record installs an extension in Helium `0.23.1.1`, built on Chromium
`159.0.8154.58`, in this way only:

- With its services off, as the records of `helium.toml` set them, Helium
  downloads no extension and checks no update: its
  [`helium_services_helpers.cc`](https://github.com/imputnet/helium/blob/e90dedf85ec38c4fdf6baf7374faedf627c8c736/chromium/components/helium_services/helium_services_helpers.cc#L126-L132)
  points the update URL of each extension at an address that never resolves.
- Chromium checks an external CRX as a CRX3 file that needs no proof of the Web
  Store, in [`verifier_formats.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/common/verifier_formats.cc#L32-L34),
  and only Google Chrome holds extensions to the store on macOS, in
  [`install_verifier.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/browser/install_verifier.cc#L68-L75).
  So Helium installs a CRX that any key signs.
- On macOS, Helium installs an external extension turned off, and asks to turn
  it on: "Another program on your computer added an extension that may change
  the way Helium works." Chromium has no switch to skip that step on macOS: see
  `prompt_for_external_extensions` in [`feature_switch.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/common/feature_switch.cc#L19-L27).

A policy can also install an extension, but Chromium reads its policies on macOS
through the preferences system, which a configuration profile sets, not from a
`policies/managed` folder of JSON files, as on Linux. A setup script of 2026 put
11 policies for Google Chrome in
`~/Library/Application Support/Google/Chrome/policies/managed/`, like
`HttpsOnlyMode` and `BlockThirdPartyCookies`. On macOS 15.7.4, Chrome applied
none of them: its `Local State` held `enterprise_mdm_mac` at 0, and no name of
these policies.

A setup script of 2026 writes 12 policies of Brave, another browser built on
Chromium, into the preferences of the account with
`defaults write com.brave.Browser`, like `MetricsReportingEnabled` at `false`.
Chromium `159.0.8154.112` reads such a value as a recommended policy, which the
person can change in the settings. Only a value that the managed preferences
force, like those of a profile, is a mandatory policy: see
[`policy_loader_mac.mm`](https://github.com/chromium/chromium/blob/159.0.8154.112/components/policy/core/common/policy_loader_mac.mm#L122-L135).
No test checked which of these policies Brave applies.

A setup script of 2018 copies a property list that sets
`IncognitoModeAvailability` to 1, the value that turns off Incognito windows, to
`/Library/Preferences/com.google.Chrome.plist`. Such a value is not forced
either, so Chromium reads it as a recommended policy. The definition of that
policy in Chromium `159.0.8154.112` does not list `can_be_recommended` in its
`features`: see
[`IncognitoModeAvailability.yaml`](https://github.com/chromium/chromium/blob/159.0.8154.112/components/policy/resources/templates/policy_definitions/Miscellaneous/IncognitoModeAvailability.yaml#L16-L27).
No test checked whether Chrome still opens Incognito windows with it.

`builtin = true` names an extension that Helium bundles, like its uBlock Origin:
a change installs nothing, and `version` pins the version of the bundle, which a
check reads from the `resources.pak` of Helium. The `ublock` table pins more of
it: the lists that uBlock Origin turns on by default, and the rules of the lists
of Helium itself. A check that finds another bundle, after an update of Helium,
reports it and changes nothing: review the new defaults and rules, then copy
them into the record.

`enabled`, `incognito` and `pinned` set the switches of the extension in
`helium://extensions`, `storage` sets keys of its `chrome.storage.local`, and
`ublock.lists` the lists that uBlock Origin uses. A check reads them from files,
at any time, and changes nothing: Helium keeps the switches in the JSON files
`Preferences` and `Secure Preferences` of the profile, and each extension keeps
its storage in a LevelDB database, which {data}`READ_SCRIPT` reads with the
`python3` of the Command Line Tools. A change starts Helium without a window,
then sets them through its DevTools protocol, with {data}`WRITE_SCRIPT`. Helium
writes the switches itself, with the signatures that it checks on
`Secure Preferences`, which no edit of the file could forge.

That change needs Helium closed, since a profile opens once, and the account
logged in at the screen: Helium reads the key of its signatures in the login
keychain. Helium allows DevTools on the default profile, which Google Chrome
refuses: see [`remote_debugging_server.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/chrome/browser/devtools/remote_debugging_server.cc#L168-L180).
A copy of the profile is no way around the first need: Chromium
`159.0.8154.112` resets each signed setting of a profile that moved to another
folder.

The change also waits until Gatekeeper approved Helium, which
{data}`QUARANTINE_APPROVED` marks. Homebrew installs each release with the
{data}`QUARANTINE` attribute, and Gatekeeper scans the bundle at its first start.
A start from Finder goes through Launch Services, which holds Helium suspended
until Gatekeeper answers, as macOS 27.2.1 shows. A start of the program itself,
as the change makes, runs Helium during the scan. Helium then links its program
into a code-signing clone, in `net.imput.helium.code_sign_clone` of the folder of
the account in `/private/var/folders`. On macOS 27.3, the scan reports that link
as an external hard link, and Gatekeeper calls Helium damaged.

So the change also starts Helium with `--disable-features=MacAppCodeSignClone`,
and Helium 0.23.4.1 then makes no clone: its program keeps one link. Without the
switch, a clone outlives a session that stops with SIGTERM, and its hard link
stays until someone deletes it.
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

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record
from ..transport.base import SUDO
from .defaults import running
from .favorite_servers import LAUNCHCTL
from .files import CAT
from .packages import SHA256_RE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


DATA_FOLDER: Final = "Library/Application Support/net.imput.helium"
"""The data folder of Helium, in a home folder."""

EXTERNAL_FOLDER: Final = f"{DATA_FOLDER}/External Extensions"
"""The folder of the external extensions of Helium, in a home folder."""

HELIUM_APP: Final = "/Applications/Helium.app"
"""The bundle of Helium, which the `helium-browser` cask installs."""

HELIUM: Final = f"{HELIUM_APP}/Contents/MacOS/Helium"
"""The program of Helium, which a change starts without a window."""

HELIUM_PROCESS: Final = "Helium"
"""The name of the process of Helium, which a change waits on."""

QUARANTINE: Final = "com.apple.quarantine"
"""The extended attribute that marks a download, which Gatekeeper reads."""

QUARANTINE_APPROVED: Final = 0x40
"""The flag of {data}`QUARANTINE` that Gatekeeper adds once a person opens the app
and clicks Open. On macOS 27.3, the attribute of a Helium from Homebrew starts
with `0181` before, and with `01c1` after."""

XATTR: Final = "/usr/bin/xattr"

PYTHON: Final = "/usr/bin/python3"
"""The Python of the Command Line Tools, which runs the scripts of the switches
and the settings. Without the Command Line Tools, macOS offers to install them
instead."""

SESSION_TIMEOUT: Final = 300.0
"""Seconds before a DevTools session of a change stops."""

UBLOCK: Final = "blockjmkbacgjkknlgpkjjiijinjdanf"
"""The extension ID of the uBlock Origin that Helium bundles."""

UBLOCK_KEYS: Final = ("defaults", "lists", "rules")
"""The keys of the `ublock` table of a record."""

LIST_RE: Final = re.compile(r"^[a-z0-9.-]+$")
"""The key of a filter list of uBlock Origin, like `easylist` or `plowe-0`."""

WEBSTORE_URL: Final = "https://clients2.google.com/service/update2/crx"
"""The update service of the Chrome Web Store, which serves the newest build of
an extension alone."""

WEBSTORE_QUERY: Final = (
    "?response={response}&acceptformat=crx3&prodversion={chromium}"
    "&x=id%3D{extension}%26installsource%3Dondemand%26uc"
)
"""The query of the update service: `updatecheck` answers with the newest
version, `redirect` with its CRX. `prodversion` names the version of Chromium,
which a build of the extension can require.

A report of 2026 says that Helium leaves `prodversion` out of the update
requests of its extensions, and that the service then answers `noupdate`."""

CHROMIUM_VERSION: Final = "CHROMIUM_VERSION"
"""Stands for the version of Chromium in the URL of {data}`WEBSTORE_CHECK_SCRIPT`,
which reads it on the machine."""

UPDATECHECK_RE: Final = re.compile(r"<updatecheck\b([^>]*)>")
"""The answer of the update service about one extension."""

ATTRIBUTE_RE: Final = re.compile(r'\b(status|version)="([^"]*)"')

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

WEBSTORE_CHECK_SCRIPT: Final = """\
crx=$1 url=$2
if [ -f "$crx" ]; then echo present; else echo absent; fi
framework="/Applications/Helium.app/Contents/Frameworks/Helium Framework.framework"
version=$(/usr/bin/readlink "$framework/Versions/Current" 2>/dev/null) || version=
case $version in '' | *[!0-9.]*) version= ;; esac
echo "$version"
if [ -n "$version" ]; then
  url=$(printf '%s' "$url" | /usr/bin/sed "s/CHROMIUM_VERSION/$version/")
  /usr/bin/curl --fail --silent --show-error --max-time 30 "$url" 2>/dev/null || true
fi
"""
"""Print whether the CRX of an extension is in the folder, the version of
Chromium that Helium runs, then the answer of the Chrome Web Store about the
extension, for that version of Chromium. Arguments: the CRX and the URL of the
update check, where `CHROMIUM_VERSION` stands for the version of Chromium. The
`Current` link of the framework of Helium names that version, like
`159.0.8154.58`: the version of the app is the one of Helium."""

WEBSTORE_INSTALL_SCRIPT: Final = """\
set -eu
url=$1 folder=$2 extension=$3
/bin/mkdir -p "$folder"
work=$(/usr/bin/mktemp -d "$folder/.inframac.XXXXXX")
trap '/bin/rm -rf "$work"' EXIT
/usr/bin/curl --fail --location --silent --show-error \\
  --output "$work/$extension.crx" "$url"
version=$(/usr/bin/unzip -p "$work/$extension.crx" manifest.json 2>/dev/null |
  /usr/bin/plutil -extract version raw -o - -)
case $version in
  '' | *[!0-9.]*)
    echo "The CRX of $extension holds no version." >&2
    exit 1
    ;;
esac
printf '{"external_crx": "%s.crx", "external_version": "%s"}\\n' \\
  "$extension" "$version" > "$work/$extension.json"
/bin/mv -f "$work/$extension.crx" "$folder/$extension.crx"
/bin/mv -f "$work/$extension.json" "$folder/$extension.json"
"""
"""Download the newest CRX that the Chrome Web Store serves, read its version from
its manifest, then write it and the JSON file that names it, the CRX first.
Arguments: the URL of the CRX, the folder and the extension ID. `unzip` reads
the zip after the header of the CRX, and warns about the header, so only the
version that it prints counts."""


READ_SCRIPT: Final = r'''
"""Print the state of an extension of a Helium profile as JSON, from its files.

Arguments: the data folder of Helium, the extension ID, and a JSON object of what
else to read: `storage` lists keys of the storage of the extension, and `ublock`
asks for the lists that uBlock Origin uses and for the bundle of Helium. LevelDB
keeps each value in its write-ahead logs or in its tables, compressed with snappy
or not: the newest sequence number of a key wins, and a deleted key has none.
The bundle comes from the `resources.pak` of Helium, of format 5, where each
file of uBlock Origin is a gzip stream.
"""

import gzip
import json
import os
import struct
import sys

HELIUM = "/Applications/Helium.app/Contents/MacOS/Helium"
PAK = (
    "/Applications/Helium.app/Contents/Frameworks/Helium Framework.framework"
    "/Versions/Current/Resources/resources.pak"
)
UBLOCK = "blockjmkbacgjkknlgpkjjiijinjdanf"
BLOCK = 32768


def varint(data, position):
    value = shift = 0
    while True:
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7


def snappy(data):
    size, position = varint(data, 0)
    out = bytearray()
    while position < len(data):
        tag = data[position]
        position += 1
        if tag & 3 == 0:
            length = tag >> 2
            if length >= 60:
                extra = length - 59
                length = int.from_bytes(data[position:position + extra], "little")
                position += extra
            out += data[position:position + length + 1]
            position += length + 1
            continue
        if tag & 3 == 1:
            length = ((tag >> 2) & 7) + 4
            offset = ((tag >> 5) << 8) | data[position]
            position += 1
        else:
            width = 2 if tag & 3 == 2 else 4
            length = (tag >> 2) + 1
            offset = int.from_bytes(data[position:position + width], "little")
            position += width
        start = len(out) - offset
        for index in range(length):
            out.append(out[start + index])
    if len(out) != size:
        raise ValueError("snappy block of the wrong size")
    return bytes(out)


def block_entries(block):
    restarts = struct.unpack_from("<I", block, len(block) - 4)[0]
    end = len(block) - 4 - 4 * restarts
    position, key = 0, b""
    while position < end:
        shared, position = varint(block, position)
        unshared, position = varint(block, position)
        size, position = varint(block, position)
        key = key[:shared] + block[position:position + unshared]
        position += unshared
        yield key, block[position:position + size]
        position += size


def read_block(data, handle):
    offset, position = varint(handle, 0)
    size, _ = varint(handle, position)
    raw = data[offset:offset + size]
    return snappy(raw) if data[offset + size] == 1 else raw


def table_entries(data):
    footer = data[-48:]
    _, position = varint(footer, 0)
    _, position = varint(footer, position)
    for _, handle in block_entries(read_block(data, footer[position:])):
        for internal, value in block_entries(read_block(data, handle)):
            trailer = int.from_bytes(internal[-8:], "little")
            yield internal[:-8], trailer >> 8, trailer & 0xFF, value


def batch_entries(batch):
    sequence = int.from_bytes(batch[:8], "little")
    count = int.from_bytes(batch[8:12], "little")
    position = 12
    for index in range(count):
        kind = batch[position]
        size, position = varint(batch, position + 1)
        key = batch[position:position + size]
        position += size
        value = b""
        if kind == 1:
            size, position = varint(batch, position)
            value = batch[position:position + size]
            position += size
        yield key, sequence + index, kind, value


def log_entries(data):
    record, position = b"", 0
    while position + 7 <= len(data):
        left = BLOCK - position % BLOCK
        if left < 7:
            position += left
            continue
        length, kind = struct.unpack_from("<HB", data, position + 4)
        if length == 0 and kind == 0:
            position += left
            continue
        chunk = data[position + 7:position + 7 + length]
        position += 7 + length
        record = chunk if kind in (1, 2) else record + chunk
        if kind in (1, 4):
            yield from batch_entries(record)
            record = b""


def newest(folder):
    """The newest value of each key of a LevelDB folder, from every file of it."""
    found = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith((".ldb", ".log")):
            continue
        try:
            with open(os.path.join(folder, name), "rb") as handle:
                data = handle.read()
            reader = table_entries if name.endswith(".ldb") else log_entries
            entries = list(reader(data))
        except (IndexError, OSError, ValueError, struct.error):
            continue
        for key, sequence, kind, value in entries:
            if key not in found or found[key][0] < sequence:
                found[key] = (sequence, kind, value)
    return {key: value for key, (_, kind, value) in found.items() if kind == 1}


def load(path):
    try:
        with open(path, encoding="UTF-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def stored(values, key):
    """The JSON value of `key` in a LevelDB folder of extension storage, or `None`."""
    raw = values.get(key.encode())
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def pak_resources(path):
    """Each resource of a pak file of format 5, with each gzip stream opened."""
    with open(path, "rb") as handle:
        data = handle.read()
    if struct.unpack_from("<I", data, 0)[0] != 5:
        return
    count = struct.unpack_from("<H", data, 8)[0]
    entries = [struct.unpack_from("<HI", data, 12 + 6 * index) for index in range(count + 1)]
    for (_, start), (_, end) in zip(entries, entries[1:]):
        raw = data[start:end]
        if raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except (EOFError, OSError):
                continue
        yield raw


def bundle():
    """The uBlock Origin of Helium: its version, its default lists, and the rules
    of the lists of Helium. `None` when the pak does not read."""
    found = {"version": None, "defaults": None, "rules": []}
    try:
        resources = list(pak_resources(PAK))
    except (OSError, struct.error):
        return None
    for raw in resources:
        if raw.startswith(b"! Title: Helium"):
            for line in raw.decode("utf-8", "replace").splitlines():
                if line.strip() and not line.startswith("!"):
                    found["rules"].append(line.strip())
            continue
        if not raw.lstrip().startswith(b"{") or (
            b'"manifest_version"' not in raw and b'"assets.json"' not in raw
        ):
            continue
        try:
            document = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(document, dict):
            continue
        if document.get("name") == "uBlock Origin" and "manifest_version" in document:
            found["version"] = document.get("version")
        elif "assets.json" in document and "ublock-filters" in document:
            found["defaults"] = sorted(
                key
                for key, asset in document.items()
                if isinstance(asset, dict)
                and asset.get("content") == "filters"
                and not asset.get("off")
                and not asset.get("lang")
            )
    found["rules"].sort()
    return found


def main():
    profile, extension = sys.argv[1], sys.argv[2]
    options = json.loads(sys.argv[3])
    default = os.path.join(profile, "Default")
    preferences = load(os.path.join(default, "Preferences"))
    secure = load(os.path.join(default, "Secure Preferences"))
    entry = {}
    for document in (preferences, secure):
        settings = document.get("extensions", {}).get("settings", {})
        if isinstance(settings, dict) and isinstance(settings.get(extension), dict):
            entry.update(settings[extension])
    manifest = entry.get("manifest") if isinstance(entry.get("manifest"), dict) else {}
    # Until the user changes them, Helium runs its uBlock Origin in Incognito
    # windows and pins it, with no value in the profile.
    incognito = entry.get("incognito")
    if incognito is None:
        incognito = extension == UBLOCK
    pinned = preferences.get("extensions", {}).get("pinned_extensions")
    if pinned is None:
        pinned = [UBLOCK]
    state = {
        "browser": os.access(HELIUM, os.X_OK),
        "version": manifest.get("version"),
        "enabled": bool(manifest) and not entry.get("disable_reasons"),
        "incognito": bool(incognito),
        "pinned": extension in pinned,
        "storage": None,
        "ublock": None,
    }
    keys = options.get("storage") or []
    if keys or options.get("ublock"):
        folder = os.path.join(default, "Local Extension Settings", extension)
        values = newest(folder) if os.path.isdir(folder) else {}
        if keys:
            state["storage"] = {
                key: stored(values, key) for key in keys if key.encode() in values
            }
        if options.get("ublock"):
            state["ublock"] = {
                "selected": stored(values, "selectedFilterLists"),
                "bundle": bundle(),
            }
    print(json.dumps(state))


if __name__ == "__main__":
    main()
'''
"""Print the state of an extension of a Helium profile as JSON, read from its
files alone. Arguments: the data folder, the extension ID, and a JSON object of
the storage keys and the uBlock Origin facts to read. It runs on the `python3` of
the Command Line Tools, so it keeps to Python 3.9."""

WRITE_SCRIPT: Final = r'''
"""Set an extension of a Helium profile through DevTools, without a window.

Arguments: the data folder of Helium, the extension ID, and the settings as a
JSON object with `enabled`, `incognito`, `pinned`, `storage` and `ublock`, each
optional. `--mock-keychain` after them runs Helium with a fake keychain, for a
test profile alone: a real profile then fails the checks of its signed settings,
and Helium resets them.
"""

import json
import os
import select
import subprocess
import sys
import time

HELIUM = "/Applications/Helium.app/Contents/MacOS/Helium"

STORAGE = "(values => chrome.storage.local.set(values).then(() => true))"

UBLOCK = """(async lists => {
  await vAPI.messaging.send('dashboard', {
    what: 'applyFilterListSelection',
    toSelect: lists,
  });
  await vAPI.messaging.send('dashboard', {what: 'reloadAllFilters'});
  return true;
})"""


class Session:
    """A DevTools session over the pipe of `--remote-debugging-pipe`."""

    def __init__(self, profile, mock_keychain):
        command_read, self.command_write = os.pipe()
        self.result_read, result_write = os.pipe()

        def wire():
            os.dup2(command_read, 3)
            os.dup2(result_write, 4)

        arguments = [
            HELIUM,
            "--headless=new",
            "--user-data-dir=" + profile,
            "--remote-debugging-pipe",
            "--no-first-run",
            "--no-default-browser-check",
            # No code-signing clone: see the docstring of the module.
            "--disable-features=MacAppCodeSignClone",
        ]
        if mock_keychain:
            arguments.append("--use-mock-keychain")
        arguments.append("about:blank")
        self.process = subprocess.Popen(
            arguments,
            pass_fds=(3, 4),
            preexec_fn=wire,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.close(command_read)
        os.close(result_write)
        self.buffer = b""
        self.last_id = 0

    def read(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\0" not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Helium did not answer in time.")
            ready, _, _ = select.select([self.result_read], [], [], left)
            if ready:
                chunk = os.read(self.result_read, 1 << 16)
                if not chunk:
                    raise EOFError("Helium closed its DevTools pipe.")
                self.buffer += chunk
        message, _, self.buffer = self.buffer.partition(b"\0")
        return json.loads(message)

    def send(self, method, params=None, session=None, timeout=60):
        self.last_id += 1
        message = {"id": self.last_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        os.write(self.command_write, json.dumps(message).encode() + b"\0")
        while True:
            reply = self.read(timeout)
            if reply.get("id") == self.last_id:
                if "error" in reply:
                    raise RuntimeError(method + ": " + json.dumps(reply["error"]))
                return reply["result"]

    def open(self, url):
        target = self.send("Target.createTarget", {"url": url})["targetId"]
        attached = self.send(
            "Target.attachToTarget", {"targetId": target, "flatten": True}
        )
        return attached["sessionId"]

    def evaluate(self, session, expression, timeout=60):
        result = self.send(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
            session,
            timeout,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            exception = details.get("exception", {})
            raise RuntimeError(str(exception.get("description") or details.get("text")))
        return result["result"].get("value")

    def wait_for(self, session, expression, timeout):
        deadline = time.monotonic() + timeout
        problem = "no answer"
        while time.monotonic() < deadline:
            try:
                value = self.evaluate(session, expression, 10)
            except (RuntimeError, TimeoutError) as error:
                # A page that works on something else can miss one call: on a
                # new profile, the dashboard of uBlock Origin compiles its lists.
                problem = str(error)
                value = None
            if value:
                return value
            time.sleep(0.5)
        raise TimeoutError(expression + " never held: " + problem)

    def close(self):
        try:
            self.send("Browser.close", timeout=20)
        except (EOFError, RuntimeError, TimeoutError, OSError):
            pass
        try:
            return self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            return self.process.wait()


def main():
    profile, extension = sys.argv[1], sys.argv[2]
    settings = json.loads(sys.argv[3])
    session = Session(profile, "--mock-keychain" in sys.argv[4:])
    try:
        page = session.open("chrome://extensions")
        session.wait_for(page, "typeof chrome.developerPrivate === 'object'", 30)
        name = json.dumps(extension)
        info = "chrome.developerPrivate.getExtensionInfo(" + name + ")"
        state = session.wait_for(page, info + ".then(i => i.state)", 120)
        if "enabled" in settings and (state == "ENABLED") != settings["enabled"]:
            enable = name + ", " + json.dumps(settings["enabled"])
            session.evaluate(page, "chrome.management.setEnabled(" + enable + ")")
        update = {}
        if "incognito" in settings:
            update["incognitoAccess"] = settings["incognito"]
        if "pinned" in settings:
            update["pinnedToToolbar"] = settings["pinned"]
        if update:
            update["extensionId"] = extension
            configure = "chrome.developerPrivate.updateExtensionConfiguration"
            session.evaluate(page, configure + "(" + json.dumps(update) + ")")
        if settings.get("storage") or settings.get("ublock"):
            url = session.evaluate(
                page, info + ".then(i => i.optionsPage ? i.optionsPage.url : '')"
            )
            if not url:
                raise RuntimeError("the extension has no options page to open")
            options = session.open(url)
            session.wait_for(options, "document.readyState === 'complete'", 60)
            if settings.get("storage"):
                values = json.dumps(settings["storage"])
                session.evaluate(options, STORAGE + "(" + values + ")")
            if settings.get("ublock"):
                ready = "typeof vAPI === 'object' && !!vAPI.messaging"
                session.wait_for(options, ready, 60)
                lists = json.dumps(settings["ublock"])
                session.evaluate(options, UBLOCK + "(" + lists + ")", 180)
    except (EOFError, OSError, RuntimeError, TimeoutError) as error:
        session.close()
        sys.exit("The DevTools session of Helium failed: " + str(error))
    session.close()


if __name__ == "__main__":
    main()
'''
"""Set the switches, the storage and the lists of uBlock Origin of an extension,
through the DevTools protocol of a Helium started without a window. Arguments:
the data folder, the extension ID, the settings as JSON, then `--mock-keychain`
for a test profile. It runs on the `python3` of the Command Line Tools, so it
keeps to Python 3.9.

The storage and the lists go through the options page of the extension, where
its own code runs: `chrome.storage.local.set` writes the keys that the record
names and leaves the others, and uBlock Origin takes the lists through the two
messages that its *Apply changes* button sends, then compiles them."""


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

    present: bool = False
    """Whether the CRX of a Chrome Web Store record is in the folder."""

    chromium: str | None = None
    """The version of Chromium that Helium runs, for a Chrome Web Store record.
    `None` when Helium is missing."""

    newest: str | None = None
    """The newest version that the Chrome Web Store serves. `None` when it did
    not answer."""

    @property
    def version(self) -> str | None:
        """The version that the JSON file names, or `None`."""
        try:
            pointer = json.loads(self.json_file or "")
        except ValueError:
            return None
        version = pointer.get("external_version") if isinstance(pointer, dict) else None
        return version if isinstance(version, str) else None

    def show(self) -> str:
        """A short form of the state, for the report."""
        if self.json_file is None:
            return "absent"
        crx = "present" if self.header is not None or self.present else "absent"
        return f"{self.version or 'unreadable JSON'}, CRX {crx}"


MISSING: Final = CrxState(None, None, None)
"""The state of an extension that the folder lacks."""


def _fact_key(scope: Scope, extension: str) -> tuple[Any, ...]:
    return ("chromium-extension", scope.account, extension)


def gatekeeper_approved(scope: Scope) -> bool:
    """Whether Gatekeeper lets a change start Helium, read once per run.

    A Helium with no {data}`QUARANTINE` attribute needs no approval, like a copy
    that a person built.
    """

    def read() -> bool:
        result = scope.target.run((XATTR, "-p", QUARANTINE, HELIUM_APP))
        if not result.ok:
            return True
        flags = result.stdout.split(";", 1)[0].strip()
        try:
            return bool(int(flags, 16) & QUARANTINE_APPROVED)
        except ValueError:
            return False

    return scope.facts.value(("gatekeeper", HELIUM_APP), read)


def _read_states(scope: Scope, records: Sequence[ChromiumExtensionRecord]) -> None:
    """Read the files of `records` in one round trip."""
    if not records:
        return
    commands: list[tuple[str, ...]] = []
    for record in records:
        path = f"{record.folder(scope)}/{record.extension}"
        if record.webstore:
            check = (
                "/bin/sh",
                "-c",
                WEBSTORE_CHECK_SCRIPT,
                "inframac",
                f"{path}.crx",
                record.webstore_url("updatecheck", CHROMIUM_VERSION),
            )
        else:
            check = (
                "/bin/sh",
                "-c",
                CHECK_SCRIPT,
                "inframac",
                f"{path}.crx",
                str(record.header_size),
            )
        commands.extend(((CAT, f"{path}.json"), check))
    results = scope.target.run_batch(commands, account=scope.run_as)
    for index, record in enumerate(records):
        cat, check = results[2 * index], results[2 * index + 1]
        json_file = cat.stdout if cat.ok else None
        lines = check.stdout.splitlines() if check.ok else []
        if record.webstore:
            state = CrxState(
                json_file=json_file,
                header=None,
                sha256=None,
                present=bool(lines) and lines[0] == "present",
                chromium=lines[1].strip() or None if len(lines) > 1 else None,
                newest=newest_version("\n".join(lines[2:])),
            )
        else:
            digest = lines[1].split() if len(lines) > 1 else []
            state = CrxState(
                json_file=json_file,
                header=lines[0].strip() if lines else None,
                sha256=digest[0] if digest else None,
            )
        scope.facts.store(_fact_key(scope, record.extension), state)


def newest_version(answer: str) -> str | None:
    """The version that an answer of the Chrome Web Store update service offers.

    `None` when the answer is empty, or names no build with the `ok` status.
    """
    for match in UPDATECHECK_RE.finditer(answer):
        attributes = dict(ATTRIBUTE_RE.findall(match.group(1)))
        version = str(attributes.get("version", ""))
        if attributes.get("status") == "ok" and VERSION_RE.match(version):
            return version
    return None


def storage_problem(storage: dict[str, Any]) -> str | None:
    """Why the `storage` table of a record is wrong, or `None` when it is right."""
    if not storage:
        return "storage needs at least one key."
    try:
        json.dumps(storage)
    except (TypeError, ValueError):
        return "storage takes strings, numbers, booleans, arrays and tables."
    return None


def ublock_problem(table: dict[str, Any]) -> str | None:
    """Why the `ublock` table of a record is wrong, or `None` when it is right."""
    unknown = sorted(set(table) - set(UBLOCK_KEYS))
    if unknown:
        return f"ublock holds unknown keys {', '.join(unknown)}."
    for name in ("defaults", "lists"):
        lists = table.get(name, [])
        if not isinstance(lists, list) or not all(
            isinstance(key, str) and LIST_RE.match(key) for key in lists
        ):
            return f"ublock.{name} takes the keys of filter lists, like easylist."
    rules = table.get("rules", [])
    if not isinstance(rules, list) or not all(
        isinstance(rule, str) and rule.strip() == rule and rule for rule in rules
    ):
        return "ublock.rules takes filter rules, one per item."
    return None


def bundle_differences(
    version: str | None, table: dict[str, Any], bundle: dict[str, Any] | None
) -> list[str]:
    """What the uBlock Origin of Helium bundles that a record did not pin.

    :param version: the version of uBlock Origin that the record pins.
    :param table: the `ublock` table of the record: its `defaults` and `rules`
        compare in any order.
    :param bundle: the version, the default lists and the rules of the lists of
        Helium, as {data}`READ_SCRIPT` reads them from the `resources.pak` of
        Helium. `None` when the pak did not read.
    """
    if bundle is None:
        return ["bundle unreadable"]
    found = [] if bundle.get("version") == version else ["version"]
    for name in ("defaults", "rules"):
        if name in table and set(bundle.get(name) or []) != set(table[name]):
            found.append(f"ublock.{name}")
    return found


def _settings_key(scope: Scope, extension: str) -> tuple[Any, ...]:
    return ("chromium-extension-settings", scope.account, extension)


def _read_settings(scope: Scope, records: Sequence[ChromiumExtensionRecord]) -> None:
    """Read the switches and the settings that `records` set, in one round trip.

    Without the Command Line Tools, no `python3` runs: each record holds `None`.
    """
    records = [record for record in records if record.manages_settings]
    if not records:
        return
    if CHECKS["command-line-tools"].test(scope) is not True:
        for record in records:
            scope.facts.store(_settings_key(scope, record.extension), None)
        return
    profile = f"{scope.home}/{DATA_FOLDER}"
    commands = [
        (
            PYTHON,
            "-I",
            "-c",
            READ_SCRIPT,
            profile,
            record.extension,
            json.dumps(
                {"storage": sorted(record.storage or {}), "ublock": record.builtin},
                sort_keys=True,
            ),
        )
        for record in records
    ]
    results = scope.target.run_batch(commands, account=scope.run_as)
    for record, result in zip(records, results, strict=True):
        try:
            state = json.loads(result.stdout) if result.ok else None
        except ValueError:
            state = None
        if not isinstance(state, dict):
            reason = result.stderr.strip().splitlines()[-1:] or ["no output"]
            state = {"error": f"python3 read no state of Helium: {reason[0]}"}
        scope.facts.store(_settings_key(scope, record.extension), state)


@dataclass(frozen=True, kw_only=True)
class ChromiumExtensionRecord(Record):
    """An extension of Helium: from a CRX of its external extensions, or its own."""

    kind: ClassVar[str] = "chromium-extension"

    extension: str
    """The extension ID: the one that the key of `header` gives, or the ID of the
    Chrome Web Store, or {data}`UBLOCK`."""

    version: str | None = None
    """The release, like `2026.1210.1510`. No job bumps it: update it by hand,
    with a release past the cooldown of `[tool.repomatic] minimum-release-age`,
    then run `inframac pack-extension` on its zip. With `builtin = true`, the
    version that the bundle of Helium holds."""

    url: str | None = None
    """The URL of the zip of the release. `{version}` stands for the version."""

    sha256: str | None = None
    """The SHA-256 digest of the zip."""

    header: str | None = None
    """The CRX3 header that `inframac pack-extension` prints for the zip, in
    base64."""

    webstore: bool = False
    """Install the newest build that the Chrome Web Store serves, with the ID and
    the signature of its publisher, in place of a pinned zip. The Web Store keeps
    no older build, so no cooldown applies: a record that sets it says why in its
    comment. A check asks the Web Store for its newest version, which tells
    Google the extension ID and the version of Chromium."""

    builtin: bool = False
    """The extension comes with Helium, which bundles {data}`UBLOCK` alone: a
    change installs nothing, and a check compares `version` and the pins of
    `ublock` with the bundle."""

    enabled: bool | None = None
    """Whether the extension is on. `true` also does what the *Enable Extension*
    button does for an extension that Helium installed turned off. `None` leaves
    the switch as it is."""

    incognito: bool | None = None
    """Whether the extension runs in Incognito windows. `None` leaves it as it
    is."""

    pinned: bool | None = None
    """Whether the button of the extension shows on the toolbar. `None` leaves it
    as it is."""

    storage: dict[str, Any] | None = None
    """Keys of the `chrome.storage.local` of the extension, with their values,
    like a flag that marks a welcome screen as seen. The keys left out keep
    their value."""

    ublock: dict[str, Any] | None = None
    """The uBlock Origin of Helium, with `builtin = true`: `lists`, the keys of
    the filter lists to use, as uBlock Origin sets them, and two pins of the
    bundle, `defaults`, the lists that it turns on by default, and `rules`, the
    rules of the lists of Helium itself. A check compares each in any order."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not EXTENSION_RE.match(self.extension):
            msg = f"extension {self.extension!r} is not 32 letters from a to p."
            raise ValueError(msg)
        pinned = {
            "version": self.version,
            "url": self.url,
            "sha256": self.sha256,
            "header": self.header,
        }
        if self.builtin:
            self._check_builtin(pinned)
        elif self.webstore:
            given = sorted(name for name, value in pinned.items() if value is not None)
            if given:
                msg = (
                    f"webstore = true takes no {', '.join(given)}: the Chrome Web"
                    " Store serves its newest build alone."
                )
                raise ValueError(msg)
        else:
            self._check_pinned(pinned)
        for problem in (
            storage_problem(self.storage) if self.storage is not None else None,
            ublock_problem(self.ublock) if self.ublock is not None else None,
        ):
            if problem:
                raise ValueError(problem)
        if self.ublock is not None and not self.builtin:
            msg = "ublock needs builtin = true: it sets the uBlock Origin of Helium."
            raise ValueError(msg)
        if (self.storage or (self.ublock or {}).get("lists")) and not self.enabled:
            msg = "storage and ublock.lists need enabled = true."
            raise ValueError(msg)

    def _check_builtin(self, pinned: dict[str, str | None]) -> None:
        """Refuse a builtin record that names a source, or that is not uBlock Origin.

        :raises ValueError: on the first wrong key.
        """
        if self.extension != UBLOCK:
            msg = f"builtin = true takes {UBLOCK}: Helium bundles uBlock Origin alone."
            raise ValueError(msg)
        given = sorted(
            name
            for name, value in pinned.items()
            if value is not None and name != "version"
        )
        if given or self.webstore:
            msg = (
                "builtin = true takes no url, sha256, header or webstore: Helium"
                " bundles the extension."
            )
            raise ValueError(msg)
        if not VERSION_RE.match(self.version or ""):
            msg = "builtin = true needs the version of the bundle, one to four numbers."
            raise ValueError(msg)

    def _check_pinned(self, pinned: dict[str, str | None]) -> None:
        """Refuse a pinned zip with a missing or malformed key.

        :raises ValueError: on the first wrong key.
        """
        missing = sorted(name for name, value in pinned.items() if value is None)
        if missing:
            msg = f"missing keys {', '.join(missing)}, or webstore = true."
            raise ValueError(msg)
        if not VERSION_RE.match(self.version or ""):
            msg = f"version {self.version!r} is not one to four numbers."
            raise ValueError(msg)
        if not (self.url or "").startswith("https://"):
            msg = f"url {self.url!r} does not start with https://."
            raise ValueError(msg)
        if not SHA256_RE.match(self.sha256 or ""):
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
            return base64.b64decode(self.header or "", validate=True)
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
        return (self.url or "").replace(VERSION_PLACEHOLDER, self.version or "")

    def webstore_url(self, response: str, chromium: str) -> str:
        """The URL of the update service of the Chrome Web Store for the extension.

        :param response: `updatecheck` for the newest version, or `redirect` for
            its CRX.
        :param chromium: the version of Chromium.
        """
        return WEBSTORE_URL + WEBSTORE_QUERY.format(
            response=response, chromium=chromium, extension=self.extension
        )

    @property
    def manages_settings(self) -> bool:
        """Whether the record reads the state of the extension in the profile.

        A builtin record always does, for the pins of its bundle.
        """
        return self.builtin or any(
            value is not None
            for value in (
                self.enabled,
                self.incognito,
                self.pinned,
                self.storage,
                self.ublock,
            )
        )

    def settings_payload(self) -> dict[str, Any]:
        """The switches and settings that {data}`WRITE_SCRIPT` sets.

        The ones that the record leaves out stay out.
        """
        values = {
            "enabled": self.enabled,
            "incognito": self.incognito,
            "pinned": self.pinned,
            "storage": self.storage,
            "ublock": (self.ublock or {}).get("lists"),
        }
        return {key: value for key, value in values.items() if value is not None}

    def setting_differences(self, state: dict[str, Any]) -> list[str]:
        """The switches and settings that differ from the state of the machine.

        :param state: the state that {data}`READ_SCRIPT` read.
        """
        if state.get("version") is None:
            return ["not loaded" if self.builtin else "not installed"]
        found = [
            name
            for name, value in (
                ("enabled", self.enabled),
                ("incognito", self.incognito),
                ("pinned", self.pinned),
            )
            if value is not None and state.get(name) is not value
        ]
        stored = state.get("storage") or {}
        found.extend(
            f"storage.{key}"
            for key, value in (self.storage or {}).items()
            if key not in stored or stored[key] != value
        )
        lists = (self.ublock or {}).get("lists")
        if lists is not None:
            selected = (state.get("ublock") or {}).get("selected")
            if not isinstance(selected, list) or set(selected) != set(lists):
                found.append("ublock.lists")
        return found

    def desired_text(self, version: str | None = None) -> str:
        """The version and the switches of the record, for the report.

        :param version: the version to show in place of `version`, like the newest
            one of the Chrome Web Store.
        """
        switches = [
            name if value else f"not {name}"
            for name, value in (
                ("enabled", self.enabled),
                ("incognito", self.incognito),
                ("pinned", self.pinned),
            )
            if value is not None
        ]
        switches.extend(
            name for name in ("storage", "ublock") if getattr(self, name) is not None
        )
        return ", ".join([version or self.version or "newest", *switches])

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
        """Read the files, the switches and the settings of `records`.

        Each takes one round trip for every record of `records`.
        """
        own = [
            record for record in records if isinstance(record, ChromiumExtensionRecord)
        ]
        _read_states(scope, [record for record in own if not record.builtin])
        _read_settings(scope, own)

    def _settings_block(self, scope: Scope, state: dict[str, Any]) -> str | None:
        """Why a change of the switches cannot run now, or `None` when it can."""
        if not state.get("browser"):
            return f"Install Helium: the change starts {HELIUM}."
        gate = CHECKS["gui-session"]
        if gate.test(scope) is not True:
            return f"{gate.name}: {gate.manual_step}"
        if not gatekeeper_approved(scope):
            return (
                "Open Helium once from Finder and click Open: Gatekeeper has not"
                " approved this copy yet, and a start without a window would make"
                " it call Helium damaged."
            )
        if running(scope, (HELIUM_PROCESS,)):
            return "Quit Helium: only one Helium at a time can open its profile."
        return None

    def _install(
        self, scope: Scope, files: CrxState
    ) -> tuple[str | None, bool, Step | None, str | None]:
        """Plan the files of the extension, from the state of the folder.

        :return: the version to show, whether the folder holds it, the step that
            writes it, and why that step cannot run, or `None` when it can.
        """
        if not self.webstore:
            canonical = base64.b64encode(self.header_bytes).decode("ascii")
            held = (
                files.json_file == self.json_text()
                and files.header == canonical
                and files.sha256 == self.sha256
            )
            step = Step(
                (
                    "/bin/sh",
                    "-c",
                    INSTALL_SCRIPT,
                    "inframac",
                    self.download_url,
                    self.sha256 or "",
                    self.folder(scope),
                    self.extension,
                    self.version or "",
                    canonical,
                ),
                account=scope.run_as,
                timeout=DOWNLOAD_TIMEOUT,
            )
            return self.version, held, step, None
        if files.chromium is None:
            return (
                None,
                False,
                None,
                (
                    "Install Helium: the Chrome Web Store serves a build for the"
                    " version of Chromium that it runs."
                ),
            )
        version = files.newest or files.version
        if version is None:
            return (
                None,
                False,
                None,
                "The Chrome Web Store did not answer with a build of the extension.",
            )
        held = files.present and files.version == version
        step = Step(
            (
                "/bin/sh",
                "-c",
                WEBSTORE_INSTALL_SCRIPT,
                "inframac",
                self.webstore_url("redirect", files.chromium),
                self.folder(scope),
                self.extension,
            ),
            account=scope.run_as,
            timeout=DOWNLOAD_TIMEOUT,
        )
        return version, held, step, None

    def _bundle_block(self, scope: Scope, state: dict[str, Any]) -> Outcome | None:
        """The outcome of a builtin record whose bundle differs, or `None`."""
        desired = self.desired_text()
        if not state.get("browser"):
            return scope.outcome(
                self,
                Status.BLOCKED,
                desired=desired,
                note="Install Helium: it bundles the extension.",
            )
        bundle = (state.get("ublock") or {}).get("bundle")
        pins = bundle_differences(self.version, self.ublock or {}, bundle)
        if not pins:
            return None
        found = (bundle or {}).get("version") or "unknown"
        return scope.outcome(
            self,
            Status.BLOCKED,
            current=f"{found}; differs: {', '.join(pins)}",
            desired=desired,
            note=(
                "Helium bundles another uBlock Origin: review its default lists and"
                " the rules of the lists of Helium, then copy them into the record."
            ),
        )

    def resolve(self, scope: Scope) -> Outcome:
        if self.builtin:
            files = MISSING
            version, held, install, problem = self.version, True, None, None
        else:
            key = _fact_key(scope, self.extension)
            if not scope.facts.known(key):
                _read_states(scope, [self])
            files = scope.facts.value(key, lambda: MISSING)
            version, held, install, problem = self._install(scope, files)
        desired = self.desired_text(version)
        if problem:
            status = Status.BLOCKED if files.chromium is None else Status.ERROR
            return scope.outcome(
                self, status, current=files.show(), desired=desired, note=problem
            )
        differences: list[str] = []
        state: dict[str, Any] = {}
        if self.manages_settings:
            settings_key = _settings_key(scope, self.extension)
            if not scope.facts.known(settings_key):
                _read_settings(scope, [self])
            read = scope.facts.value(settings_key, lambda: None)
            if read is None:
                gate = CHECKS["command-line-tools"]
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    desired=desired,
                    note=f"{gate.name}: {gate.manual_step}",
                )
            if "error" in read:
                return scope.outcome(self, Status.ERROR, note=str(read["error"]))
            state = read
            if self.builtin:
                blocked = self._bundle_block(scope, state)
                if blocked is not None:
                    return blocked
            differences = self.setting_differences(state)
        if held and not differences:
            return scope.outcome(self, Status.OK, current=desired, desired=desired)
        current = (version or "") if held else files.show()
        if differences:
            current = f"{current}; differs: {', '.join(differences)}"
        steps: list[Step] = [] if held or install is None else [install]
        if differences:
            blocked = self._settings_block(scope, state)
            if blocked:
                return scope.outcome(
                    self, Status.BLOCKED, current=current, desired=desired, note=blocked
                )
            account = scope.account or scope.connection_account
            if account is None:
                return scope.outcome(self, Status.ERROR, note="Unknown account.")
            steps.append(
                Step(
                    (
                        LAUNCHCTL,
                        "asuser",
                        str(scope.facts.uid(account)),
                        SUDO,
                        "-H",
                        "-u",
                        account,
                        PYTHON,
                        "-I",
                        "-",
                        f"{scope.home}/{DATA_FOLDER}",
                        self.extension,
                        json.dumps(self.settings_payload(), sort_keys=True),
                    ),
                    root=True,
                    input=WRITE_SCRIPT,
                    timeout=SESSION_TIMEOUT,
                )
            )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=tuple(steps)
        )
