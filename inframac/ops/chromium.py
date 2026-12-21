"""Chromium extension records: an extension that Chromium installs from a CRX file.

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
new release, with {func}`pack` and the key of the extension in the controller's
login keychain. The key gives the ID: one key per extension, the same key from
one release to the next.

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
  `159.0.8154.112` shows *Action Required* next to its menu button until the
  extension is enabled. Chromium has no switch to skip that step on macOS: see
  `prompt_for_external_extensions` in [`feature_switch.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/extensions/common/feature_switch.cc#L19-L27).

`enabled`, `incognito` and `pinned` set the switches of the extension in
`chrome://extensions`, and `ubol` the settings of uBlock Origin Lite. A check
reads them from files, at any time, and changes nothing: Chromium keeps the
switches in the JSON files `Preferences` and `Secure Preferences` of the profile,
and uBlock Origin Lite keeps its settings in its LevelDB database, which
{data}`READ_SCRIPT` reads with the `python3` of the Command Line Tools. A change
starts Chromium without a window, then sets them through its DevTools protocol,
with {data}`WRITE_SCRIPT`. Chromium writes the switches itself, with the
signatures that it checks on `Secure Preferences`, which no edit of the file
could forge.

That change needs Chromium closed, since a profile opens once, and the account
logged in at the screen: Chromium reads the key of its signatures in the login
keychain. ungoogled-chromium allows DevTools on the default profile, which Google
Chrome refuses: see [`remote_debugging_server.cc`](https://github.com/chromium/chromium/blob/159.0.8154.112/chrome/browser/devtools/remote_debugging_server.cc#L168-L180).
A copy of the profile is no way around the first need: version `159.0.8154.112`
resets each signed setting of a profile that moved to another folder.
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

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


DATA_FOLDER: Final = "Library/Application Support/Chromium"
"""The data folder of Chromium, in a home folder."""

EXTERNAL_FOLDER: Final = f"{DATA_FOLDER}/External Extensions"
"""The folder of the external extensions of Chromium, in a home folder."""

CHROMIUM: Final = "/Applications/Chromium.app/Contents/MacOS/Chromium"
"""The program of Chromium, which a change starts without a window."""

CHROMIUM_PROCESS: Final = "Chromium"
"""The name of the process of Chromium, which a change waits on."""

PYTHON: Final = "/usr/bin/python3"
"""The Python of the Command Line Tools, which runs the scripts of the switches
and the settings. Without the Command Line Tools, macOS offers to install them
instead."""

SESSION_TIMEOUT: Final = 300.0
"""Seconds before a DevTools session of a change stops."""

UBOL_FLAGS: Final = (
    "autoReload",
    "developerMode",
    "popupBlockMode",
    "showBlockedCount",
    "strictBlockMode",
)
"""The switches of uBlock Origin Lite, by the keys of its backup file."""

UBOL_MODES: Final = ("none", "basic", "optimal", "complete")
"""The filtering modes of uBlock Origin Lite, each with the sites that use it.
`all-urls` stands for every site, so its mode is the default one."""

RULESET_RE: Final = re.compile(r"^[+-][a-z0-9-]+$")
"""A list of uBlock Origin Lite to add or remove, like `+easylist`."""

WEBSTORE_URL: Final = "https://clients2.google.com/service/update2/crx"
"""The update service of the Chrome Web Store, which serves the newest build of
an extension alone."""

WEBSTORE_QUERY: Final = (
    "?response={response}&acceptformat=crx3&prodversion={chromium}"
    "&x=id%3D{extension}%26installsource%3Dondemand%26uc"
)
"""The query of the update service: `updatecheck` answers with the newest
version, `redirect` with its CRX. `prodversion` names the version of Chromium,
which a build of the extension can require."""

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

WEBSTORE_CHECK_SCRIPT: Final = """\
crx=$1 url=$2
if [ -f "$crx" ]; then echo present; else echo absent; fi
plist=/Applications/Chromium.app/Contents/Info.plist
key=CFBundleShortVersionString
version=$(/usr/bin/plutil -extract "$key" raw "$plist" 2>/dev/null) || version=
echo "$version"
if [ -n "$version" ]; then
  url=$(printf '%s' "$url" | /usr/bin/sed "s/CHROMIUM_VERSION/$version/")
  /usr/bin/curl --fail --silent --show-error --max-time 30 "$url" 2>/dev/null || true
fi
"""
"""Print whether the CRX of an extension is in the folder, the version of
Chromium, then the answer of the Chrome Web Store about the extension, for that
version of Chromium. Arguments: the CRX and the URL of the update check, where
`CHROMIUM_VERSION` stands for the version of Chromium."""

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
"""Print the state of an extension of a Chromium profile as JSON, from its files.

Arguments: the data folder of Chromium, the extension ID, and `1` to also read the
settings that uBlock Origin Lite keeps in its LevelDB database. LevelDB keeps
each value in its write-ahead logs or in its tables, compressed with snappy or
not: the newest sequence number of a key wins, and a deleted key has none.
"""

import json
import os
import struct
import sys

CHROMIUM = "/Applications/Chromium.app/Contents/MacOS/Chromium"
BLOCK = 32768
UBOL_KEYS = ("rulesetConfig", "filteringModeDetails", "defaultRulesetIds")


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


def main():
    profile, extension, with_ubol = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
    default = os.path.join(profile, "Default")
    preferences = load(os.path.join(default, "Preferences"))
    secure = load(os.path.join(default, "Secure Preferences"))
    entry = {}
    for document in (preferences, secure):
        settings = document.get("extensions", {}).get("settings", {})
        if isinstance(settings, dict) and isinstance(settings.get(extension), dict):
            entry.update(settings[extension])
    manifest = entry.get("manifest") if isinstance(entry.get("manifest"), dict) else {}
    pinned = preferences.get("extensions", {}).get("pinned_extensions") or []
    state = {
        "chromium": os.access(CHROMIUM, os.X_OK),
        "version": manifest.get("version"),
        "enabled": bool(manifest) and not entry.get("disable_reasons"),
        "incognito": bool(entry.get("incognito")),
        "pinned": extension in pinned,
        "ubol": None,
    }
    if with_ubol:
        folder = os.path.join(default, "Local Extension Settings", extension)
        values = newest(folder) if os.path.isdir(folder) else {}
        ubol = {}
        for key in UBOL_KEYS:
            raw = values.get(key.encode())
            if raw is None:
                continue
            try:
                ubol[key] = json.loads(raw)
            except ValueError:
                continue
        state["ubol"] = ubol
    print(json.dumps(state))


if __name__ == "__main__":
    main()
'''
"""Print the state of an extension of a Chromium profile as JSON, read from its
files alone. Arguments: the data folder, the extension ID, and `1` to also read
the settings of uBlock Origin Lite. It runs on the `python3` of the Command Line
Tools, so it keeps to Python 3.9."""

WRITE_SCRIPT: Final = r'''
"""Set an extension of a Chromium profile through DevTools, without a window.

Arguments: the data folder of Chromium, the extension ID, and the settings as a
JSON object with `enabled`, `incognito`, `pinned` and `ubol`, each optional.
`--mock-keychain` after them runs Chromium with a fake keychain, for a test
profile alone: a real profile then fails the checks of its signed settings, and
Chromium resets them.
"""

import json
import os
import select
import subprocess
import sys
import time

CHROMIUM = "/Applications/Chromium.app/Contents/MacOS/Chromium"

UBOL = """(async settings => {
  const ext = await import('/js/ext.js');
  const flags = {
    autoReload: 'setAutoReload',
    developerMode: 'setDeveloperMode',
    popupBlockMode: 'setPopupBlockMode',
    showBlockedCount: 'setShowBlockedCount',
    strictBlockMode: 'setStrictBlockMode',
  };
  for (const [key, what] of Object.entries(flags)) {
    if (key in settings) {
      await ext.sendMessage({what, state: settings[key]});
    }
  }
  if (settings.rulesets) {
    const defaults = await ext.sendMessage({what: 'getDefaultConfig'});
    const enabled = new Set(defaults.rulesets);
    for (const token of settings.rulesets) {
      if (token[0] === '+') {
        enabled.add(token.slice(1));
      } else {
        enabled.delete(token.slice(1));
      }
    }
    await ext.sendMessage({
      what: 'applyRulesets',
      enabledRulesets: Array.from(enabled),
    });
  }
  if (settings.filteringModes) {
    await ext.sendMessage({
      what: 'setFilteringModeDetails',
      modes: settings.filteringModes,
    });
  }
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
            CHROMIUM,
            "--headless=new",
            "--user-data-dir=" + profile,
            "--remote-debugging-pipe",
            "--no-first-run",
            "--no-default-browser-check",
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
                raise TimeoutError("Chromium did not answer in time.")
            ready, _, _ = select.select([self.result_read], [], [], left)
            if ready:
                chunk = os.read(self.result_read, 1 << 16)
                if not chunk:
                    raise EOFError("Chromium closed its DevTools pipe.")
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
            except RuntimeError as error:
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
        if settings.get("ubol"):
            url = "chrome-extension://" + extension + "/dashboard.html"
            dashboard = session.open(url)
            session.wait_for(dashboard, "document.readyState === 'complete'", 60)
            values = json.dumps(settings["ubol"])
            session.evaluate(dashboard, UBOL + "(" + values + ")", 120)
    except (EOFError, OSError, RuntimeError, TimeoutError) as error:
        session.close()
        sys.exit("The DevTools session of Chromium failed: " + str(error))
    session.close()


if __name__ == "__main__":
    main()
'''
"""Set the switches of an extension and the settings of uBlock Origin Lite
through the DevTools protocol of a Chromium started without a window. Arguments:
the data folder, the extension ID, the settings as JSON, then `--mock-keychain`
for a test profile. It runs on the `python3` of the Command Line Tools, so it
keeps to Python 3.9.

uBlock Origin Lite takes each setting through a message of its own, the ones its
dashboard sends, so the settings that a record leaves out keep their value, and
so do the custom filters. Its *Restore* would reset them all."""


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
    """The version of Chromium, for a Chrome Web Store record. `None` when
    Chromium is missing."""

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


def ubol_problem(settings: dict[str, Any]) -> str | None:
    """Why the `ubol` table of a record is wrong, or `None` when it is right."""
    unknown = sorted(set(settings) - {*UBOL_FLAGS, "filteringModes", "rulesets"})
    if unknown:
        return f"ubol holds unknown keys {', '.join(unknown)}."
    for flag in UBOL_FLAGS:
        if flag in settings and not isinstance(settings[flag], bool):
            return f"ubol.{flag} must be true or false."
    rulesets = settings.get("rulesets", [])
    if not isinstance(rulesets, list) or not all(
        isinstance(token, str) and RULESET_RE.match(token) for token in rulesets
    ):
        return "ubol.rulesets takes lists to add or remove, like +easylist."
    modes = settings.get("filteringModes", {})
    if (
        not isinstance(modes, dict)
        or set(modes) - set(UBOL_MODES)
        or not all(
            isinstance(sites, list) and all(isinstance(site, str) for site in sites)
            for sites in modes.values()
        )
    ):
        return f"ubol.filteringModes maps {', '.join(UBOL_MODES)} to lists of sites."
    return None


def ubol_differences(
    desired: dict[str, Any], stored: dict[str, Any] | None
) -> list[str]:
    """The keys of `desired` whose value differs in the settings of uBlock Origin Lite.

    `rulesets` adds lists to the default lists of uBlock Origin Lite and removes
    lists from them, as its backup file does: it compares with the lists that
    uBlock Origin Lite enables, in any order. Each mode of `filteringModes`
    compares its sites in any order too.

    :param desired: the `ubol` table of a record.
    :param stored: the `rulesetConfig`, `filteringModeDetails` and
        `defaultRulesetIds` values of its database, as {data}`READ_SCRIPT` reads
        them.
    """
    stored = stored or {}
    config = stored.get("rulesetConfig")
    config = config if isinstance(config, dict) else {}
    found = [
        f"ubol.{flag}"
        for flag in UBOL_FLAGS
        if flag in desired and config.get(flag) != desired[flag]
    ]
    if "rulesets" in desired:
        defaults = stored.get("defaultRulesetIds")
        enabled = config.get("enabledRulesets")
        if not isinstance(defaults, list) or not isinstance(enabled, list):
            found.append("ubol.rulesets")
        else:
            wanted = set(defaults)
            for token in desired["rulesets"]:
                if token.startswith("+"):
                    wanted.add(token[1:])
                else:
                    wanted.discard(token[1:])
            if wanted != set(enabled):
                found.append("ubol.rulesets")
    if "filteringModes" in desired:
        modes = stored.get("filteringModeDetails")
        modes = modes if isinstance(modes, dict) else {}
        if any(
            set(desired["filteringModes"].get(mode, [])) != set(modes.get(mode) or [])
            for mode in UBOL_MODES
        ):
            found.append("ubol.filteringModes")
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
            "1" if record.ubol is not None else "0",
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
            state = {"error": f"python3 read no state of Chromium: {reason[0]}"}
        scope.facts.store(_settings_key(scope, record.extension), state)


@dataclass(frozen=True, kw_only=True)
class ChromiumExtensionRecord(Record):
    """An extension that Chromium installs from a CRX of its external extensions."""

    kind: ClassVar[str] = "chromium-extension"

    extension: str
    """The extension ID: the one that the key of `header` gives, or the ID of the
    Chrome Web Store."""

    version: str | None = None
    """The release, like `2026.1210.1510`. No job bumps it: update it by hand,
    with a release past the cooldown of `[tool.repomatic] minimum-release-age`,
    then run `inframac pack-extension` on its zip."""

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

    enabled: bool | None = None
    """Whether the extension is on. `true` also does what the *Action Required*
    button does for an extension that Chromium installed turned off. `None`
    leaves the switch as it is."""

    incognito: bool | None = None
    """Whether the extension runs in Incognito windows. `None` leaves it as it
    is."""

    pinned: bool | None = None
    """Whether the button of the extension shows on the toolbar. `None` leaves it
    as it is."""

    ubol: dict[str, Any] | None = None
    """Settings of uBlock Origin Lite, with the keys and values of the file that
    its *Back up* button saves: `autoReload`, `developerMode`, `popupBlockMode`,
    `showBlockedCount`, `strictBlockMode`, `rulesets` and `filteringModes`. Each
    key left out keeps its value, and so do the custom filters. It needs
    `enabled = true`: the dashboard of a disabled extension does not open."""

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
        if self.webstore:
            given = sorted(name for name, value in pinned.items() if value is not None)
            if given:
                msg = (
                    f"webstore = true takes no {', '.join(given)}: the Chrome Web"
                    " Store serves its newest build alone."
                )
                raise ValueError(msg)
        else:
            self._check_pinned(pinned)
        if self.ubol is not None:
            problem = ubol_problem(self.ubol)
            if problem:
                raise ValueError(problem)
            if self.enabled is not True:
                msg = "ubol needs enabled = true."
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
        """Whether the record sets a switch of the extension or its settings."""
        return any(
            value is not None
            for value in (self.enabled, self.incognito, self.pinned, self.ubol)
        )

    def settings_payload(self) -> dict[str, Any]:
        """The switches and settings that {data}`WRITE_SCRIPT` sets.

        The ones that the record leaves out stay out.
        """
        values = {
            "enabled": self.enabled,
            "incognito": self.incognito,
            "pinned": self.pinned,
            "ubol": self.ubol,
        }
        return {key: value for key, value in values.items() if value is not None}

    def setting_differences(self, state: dict[str, Any]) -> list[str]:
        """The switches and settings that differ from the state of the machine.

        :param state: the state that {data}`READ_SCRIPT` read.
        """
        if state.get("version") is None:
            return ["not installed"]
        found = [
            name
            for name, value in (
                ("enabled", self.enabled),
                ("incognito", self.incognito),
                ("pinned", self.pinned),
            )
            if value is not None and state.get(name) is not value
        ]
        if self.ubol is not None:
            found.extend(ubol_differences(self.ubol, state.get("ubol")))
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
        if self.ubol is not None:
            switches.append("ubol")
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
        _read_states(scope, own)
        _read_settings(scope, own)

    def _settings_block(self, scope: Scope, state: dict[str, Any]) -> str | None:
        """Why a change of the switches cannot run now, or `None` when it can."""
        if not state.get("chromium"):
            return f"Install Chromium: the change starts {CHROMIUM}."
        gate = CHECKS["gui-session"]
        if gate.test(scope) is not True:
            return f"{gate.name}: {gate.manual_step}"
        user = scope.account or scope.connection_account
        if running(scope, (CHROMIUM_PROCESS,), scope.run_as, user=user):
            return "Quit Chromium: only one Chromium at a time can open its profile."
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
                    "Install Chromium: the Chrome Web Store serves a build for"
                    " its version."
                ),
            )
        version = files.newest or files.version
        if version is None:
            return (
                None,
                False,
                None,
                ("The Chrome Web Store did not answer with a build of the extension."),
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

    def resolve(self, scope: Scope) -> Outcome:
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
