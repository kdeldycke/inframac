"""Lint the records against the controller: dead keys, domains and conflicts.

`lint-records` reads the system of the Mac it runs on, which should run the
macOS version that the records target:

- A key of an Apple domain that no system binary carries is likely gone: Apple's
  apps and frameworks store their preference keys as literal strings. `strings`
  finds them, and {func}`keys_in_code` finds a key of 15 bytes or less that
  Swift builds in the instructions that use it. It is a warning, since a binary
  that `lint-records` does not scan can read the key. A third-party app can
  build its keys at run time, so its keys are not checked, nor the keys that
  AppKit builds, like `NSStatusItem Visible …`, nor those of an app that is not
  installed, which a domain in camel case names. On macOS 27.2.1, no system
  binary carries the domains `com.apple.liquidglass`, `com.apple.LiveText`,
  `com.apple.VKCImageAnalyzer` and `com.apple.iCloudServices`, nor the keys
  `VKCImageAnalysisEnabled`, `disable-text-detection`,
  `NSAllowCloudDocumentSync` and `NSAllowCloudKeychainSync`, which setup scripts
  write to turn off Liquid Glass, Live Text, Visual Look Up and iCloud. The
  binaries carry `AppleLiveTextEnabled`, and `allowCloudDocumentSync`, a key of
  configuration profiles. On macOS 27.3.1, no scanned binary holds `Show24Hour`
  of `com.apple.menuextra.clock` or `disableHotPlug` of `com.apple.ImageCapture`
  in a form that the scan reads, and no test checked whether macOS reads them.
- A domain that differs only in case from the bundle ID of an installed app
  splits its keys between two names, and hides conflicts from the engine.
- Two records that set the same key of the same domain, whatever the case of
  the domain, conflict when one account of one machine can hold both. A
  machine holds one machine role and an account one account role, each with the
  roles it includes: a record of desktops and a record of servers never meet.
- macOS hides the domain of a sandboxed app, and one in a group container,
  from a process without full disk access, which then reads it as empty. A
  record of such a domain names the `full-disk-access` gate, so a run without
  that access reports it blocked, not changed. An app is sandboxed when it has
  a container in the home folder of the account that runs `lint-records`.

The scan of the keys also gives a file to merge on another Mac, for the keys of
every record, retired records included. `lint-records --save` writes the version
and the build of macOS, and whether a system binary carries each key: `null`
when the scan cannot tell. The file holds no path, account or host name, so a
report can attach it. `lint-records --load` merges such files, and `--update`
writes the result to `inframac/data/keys.toml`. That file lists for each key the
versions of macOS whose binaries carry it, and the versions whose binaries lack
it. A key that the binaries of an older version carry, and those of the version
that retired its record lack, likely worked on that older version. The file
lists versions, not a range from the first to the last: a scan looks only for
the keys of the records of its release, so a range would count a version that
never looked for a key among those that lack it.
"""

from __future__ import annotations

import glob
import json
import logging
import plistlib
import re
import subprocess
import tomllib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Final

from ..catalog import VERSION_RE, version_key
from ..ops.defaults import DefaultsRecord
from .macho import SMALL_STRING_BYTES, small_strings
from .plan import covers
from .run import bundled_roles

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence

    from .plan import Roles
    from .records import Record


APPLE_DOMAIN_RE: Final = re.compile(
    r"^(com\.apple\.|NSGlobalDomain$|\.GlobalPreferences)"
)
"""The domains whose keys a system binary must carry."""

APP_GLOBS: Final = (
    "/Applications/*.app",
    "/System/Applications/*.app",
    "/System/Applications/Utilities/*.app",
    "/System/Cryptexes/App/System/Applications/*.app",
    "/System/Library/CoreServices/*.app",
)
"""The folders of the apps whose bundle IDs name their domains."""

FRAMEWORK_GLOBS: Final = (
    "/System/Library/Frameworks/*.framework",
    "/System/Library/Frameworks/*.framework/Frameworks/*.framework",
    "/System/Library/PrivateFrameworks/*.framework",
    "/System/Library/PrivateFrameworks/*.framework/Frameworks/*.framework",
)
"""The frameworks of the system, and those that an umbrella framework holds. A
folder at the top of a framework, like `Support`, links to the folder of its
current version."""

PLUGIN_GLOBS: Final = (
    "/System/Library/*/*.bundle",
    "/System/Library/*/*.plugin",
    "/System/Library/CoreServices/*/*.bundle",
)
"""The plugin bundles of the system, like those of `SecurityAgentPlugins`."""

BINARY_GLOBS: Final = (
    *(f"{folder}/Contents/MacOS/*" for folder in (*APP_GLOBS, *PLUGIN_GLOBS)),
    "/System/Library/ExtensionKit/Extensions/*.appex/Contents/MacOS/*",
    *(f"{folder}/Support/*" for folder in FRAMEWORK_GLOBS),
    *(f"{folder}/XPCServices/*.xpc/Contents/MacOS/*" for folder in FRAMEWORK_GLOBS),
    *(f"{folder}/Resources/*.app/Contents/MacOS/*" for folder in FRAMEWORK_GLOBS),
    "/usr/libexec/*",
    "/usr/sbin/*",
    "/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld/dyld_shared_cache_arm64e*",
)
"""The binaries that read preferences: the executables of the apps, of the
extensions of the system, like the panes of System Settings, of the plugin
bundles, of the frameworks and of the daemons, and the shared cache, which
holds the libraries of the frameworks. The x86_64 cache repeats the same
strings.

On macOS 27.3.1, no other of these binaries carries these keys: the Keyboard
pane of System Settings carries `InitialKeyRepeat_Level_Saved`, `mds`, in the
`Support` folder of `Metadata.framework`, carries `ExternalVolumesIgnore`, and
the `loginwindow` plugin of `SecurityAgentPlugins` carries
`DisableFDEAutoLogin`."""

RESOURCE_GLOBS: Final = tuple(f"{folder}/Resources/*" for folder in FRAMEWORK_GLOBS)
"""The resources of the frameworks, of which the scan reads the Mach-O files
alone. On macOS 27.3.1, `SkyLight.framework` keeps `WindowServer` there."""

MACHO_MAGICS: Final = frozenset((
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
))
"""The first 4 bytes of a Mach-O file: 64-bit, 32-bit or universal."""

COMPOSED_KEY_RE: Final = re.compile(
    r"^(NSStatusItem (Visible|VisibleCC|Preferred Position) |NSToolbar Configuration"
    r" |ExtensionsToolbarConfiguration |NSWindow Frame )"
)
"""The keys that AppKit builds from a name, which no binary holds whole."""

APP_DOMAIN_RE: Final = re.compile(r"^com\.apple\.[A-Z][A-Za-z]*$")
"""A domain in camel case, which names an app rather than a framework."""

EXCLUDED_SUFFIXES: Final = (".map", ".atlas", ".metallib")
"""Files that hold no string of a key: the layout files of the shared cache, and
the Metal libraries of the frameworks, Mach-O files of code for the GPU."""

KEYS_FILE: Final = "keys.toml"
"""The file of the package data that lists the versions of macOS whose binaries
carry each key."""

KEYS_HEADER: Final = """\
# The keys of Apple domains that the records name, and the versions of macOS
# whose system binaries carry each one, or not. `inframac lint-records --update`
# writes this file: see inframac/engine/lint.py.
"""

STRINGS: Final = "/usr/bin/strings"
"""The `strings` of the Command Line Tools.

On macOS 27.3.1, it is the same file as `/usr/bin/git`, a stub that runs the tool
of the Command Line Tools: see {data}`~inframac.engine.facts.BASIC_FACTS`.
"""

STRINGS_MIN_BYTES: Final = 4
"""The shortest string that `strings` prints."""

SW_VERS: Final = "/usr/bin/sw_vers"
"""The tool that prints the version and the build of macOS."""

FULL_DISK_ACCESS: Final = "full-disk-access"
"""The gate of the records that macOS hides without full disk access."""

GROUP_CONTAINERS: Final = "{home}/Library/Group Containers/"
"""The start of a domain in a group container, which macOS guards like the
container of an app."""


@dataclass(frozen=True)
class Finding:
    """A problem of a record."""

    source: str
    """Where the record comes from, like `finder.toml#defaults3`."""

    record: str
    """The ID of the record."""

    problem: str

    warning: bool = False
    """Whether the finding can be wrong, and fails nothing."""


@dataclass(frozen=True)
class KeyScan:
    """Whether the system binaries of one version of macOS carry each key."""

    version: str
    """The version of macOS, like `27.2.1`."""

    build: str
    """The build of macOS, like `26C91`."""

    keys: dict[str, bool | None]
    """Whether a system binary carries each key: `None` when the scan cannot
    tell, as {func}`judged` says."""


def bare_domain(record: DefaultsRecord) -> str:
    """The name of the domain of a record, without a path."""
    return record.domain.rsplit("/", 1)[-1].removesuffix(".plist")


def apple_key(record: DefaultsRecord) -> bool:
    """Whether a system binary holds the whole key of a record.

    The domain is one of Apple, and the key is neither completed by a suffix
    nor built by AppKit.
    """
    return bool(
        APPLE_DOMAIN_RE.match(bare_domain(record))
        and not record.suffix_of
        and not COMPOSED_KEY_RE.match(record.key)
    )


def judged(record: DefaultsRecord, by_lower: Mapping[str, str]) -> bool:
    """Whether a scan of this Mac can tell that no binary carries the key.

    `strings` skips a key under {data}`STRINGS_MIN_BYTES`, and the scan reads no
    binary of an app that is not installed.

    :param by_lower: the bundle IDs of the installed apps, by their lower case.
    """
    domain = bare_domain(record)
    return len(record.key.encode("UTF-8")) >= STRINGS_MIN_BYTES and (
        not APP_DOMAIN_RE.match(domain) or domain.lower() in by_lower
    )


def scanned_keys(records: Iterable[Record]) -> set[str]:
    """The keys that a key scan looks for: see {func}`apple_key`."""
    return {
        record.key
        for record in records
        if isinstance(record, DefaultsRecord) and apple_key(record)
    }


def installed_bundle_ids(globs: Sequence[str] = APP_GLOBS) -> set[str]:
    """The bundle IDs of the apps installed on this Mac."""
    found: set[str] = set()
    for pattern in globs:
        for bundle in glob.glob(pattern):
            try:
                with (Path(bundle) / "Contents" / "Info.plist").open("rb") as handle:
                    identifier = plistlib.load(handle).get("CFBundleIdentifier")
            except (OSError, ValueError):
                continue
            if isinstance(identifier, str):
                found.add(identifier)
    return found


def app_containers() -> set[str]:
    """The bundle IDs of the apps that have a container in the home folder."""
    folder = Path.home() / "Library" / "Containers"
    return {entry.name for entry in folder.iterdir()} if folder.is_dir() else set()


def collect_binaries(
    globs: Sequence[str] = BINARY_GLOBS, resources: Sequence[str] = RESOURCE_GLOBS
) -> list[Path]:
    """The binaries to scan.

    The scan leaves out empty files and the files of {data}`EXCLUDED_SUFFIXES`.
    A file that `resources` matches counts only when it is a Mach-O file. A
    binary that macOS keeps from being read, like `/usr/sbin/weakpass_edit`, is
    left out too: before Python 3.14, `Path.is_file()` raises `PermissionError`
    on it.
    """
    found = set()
    for patterns, macho_only in ((globs, False), (resources, True)):
        for pattern in patterns:
            for hit in glob.glob(pattern):
                path = Path(hit)
                if path.suffix in EXCLUDED_SUFFIXES:
                    continue
                try:
                    if (
                        path.is_file()
                        and path.stat().st_size
                        and (not macho_only or is_macho(path))
                    ):
                        found.add(path)
                except OSError:
                    continue
    return sorted(found)


def is_macho(path: Path) -> bool:
    """Whether `path` starts like a Mach-O file."""
    with path.open("rb") as handle:
        return handle.read(4) in MACHO_MAGICS


def keys_in_binary(path: Path, keys: set[str]) -> set[str]:
    """The keys that `path` holds as a standalone string.

    `strings -arch all` reads every slice of a universal binary: without it,
    `strings` reads the slice of the host only, and misses keys.
    """
    found: set[str] = set()
    with subprocess.Popen(
        [STRINGS, "-a", "-arch", "all", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="UTF-8",
        errors="replace",
    ) as process:
        assert process.stdout is not None
        for line in process.stdout:
            candidate = line.rstrip("\n")
            if candidate in keys:
                found.add(candidate)
    return found


def keys_in_code(path: Path, keys: set[str]) -> set[str]:
    """The keys that the arm64 code of `path` builds as small strings.

    Only a key of {data}`~inframac.engine.macho.SMALL_STRING_BYTES` or less can be
    one: see {mod}`inframac.engine.macho`.
    """
    texts = {key.encode("UTF-8"): key for key in keys}
    short = {
        text: key for text, key in texts.items() if len(text) <= SMALL_STRING_BYTES
    }
    if not short:
        return set()
    found = small_strings(path, {len(text) for text in short})
    return {short[text] for text in found & short.keys()}


def scan_keys(keys: set[str], binaries: Sequence[Path]) -> set[str]:
    """The keys that at least one of `binaries` carries.

    In each binary, `strings` looks for the keys, then {func}`keys_in_code` for
    the short keys that `strings` did not find.
    """
    carried: set[str] = set()
    for index, path in enumerate(binaries, 1):
        carried |= keys_in_binary(path, keys - carried)
        carried |= keys_in_code(path, keys - carried)
        logging.info(f"Scanned {index}/{len(binaries)} binaries.")
        if carried == keys:
            break
    return carried


def key_scan(
    records: Iterable[Record],
    scan: Callable[[set[str]], set[str]],
    bundle_ids: set[str] | None = None,
) -> dict[str, bool | None]:
    """Whether a system binary carries each key of {func}`scanned_keys`.

    A key that a binary carries is `True`, even when {func}`judged` says no
    for it. A key that no binary carries is `False`, or `None` when no record of
    the key is judged.

    :param scan: maps keys to those that a system binary carries.
    :param bundle_ids: the bundle IDs of the installed apps. `None` reads them.
    """
    installed = installed_bundle_ids() if bundle_ids is None else bundle_ids
    by_lower = {identifier.lower(): identifier for identifier in installed}
    sure: dict[str, bool] = {}
    for record in records:
        if isinstance(record, DefaultsRecord) and apple_key(record):
            sure[record.key] = sure.get(record.key, False) or judged(record, by_lower)
    carried = scan(set(sure))
    return {
        key: True if key in carried else (False if sure[key] else None)
        for key in sorted(sure)
    }


def macos_build() -> tuple[str, str]:
    """The version and the build of macOS on this Mac.

    :raises ValueError: when `sw_vers` prints no version.
    """
    version, build = (
        subprocess.run(
            [SW_VERS, flag],
            capture_output=True,
            check=False,
            text=True,
            encoding="UTF-8",
        ).stdout.strip()
        for flag in ("-productVersion", "-buildVersion")
    )
    if not VERSION_RE.match(version):
        msg = f"{SW_VERS} printed no version of macOS."
        raise ValueError(msg)
    return version, build


def scan_this_mac(records: Iterable[Record]) -> KeyScan:
    """The key scan of the system binaries of this Mac.

    :raises ValueError: when `sw_vers` prints no version, or `strings` does not
        run: the scan would then find no key, and record each one as missing.
    """
    version, build = macos_build()
    probe = subprocess.run(
        [STRINGS, "-a", "-arch", "all", SW_VERS], capture_output=True, check=False
    )
    if probe.returncode:
        msg = f"{STRINGS} does not run: install the Command Line Tools."
        raise ValueError(msg)
    binaries = collect_binaries()
    logging.info(f"Scanning {len(binaries)} binaries.")
    return KeyScan(
        version, build, key_scan(records, lambda keys: scan_keys(keys, binaries))
    )


def dump_key_scan(scan: KeyScan) -> str:
    """A key scan as JSON, to merge on another Mac."""
    return json.dumps(
        {"version": scan.version, "build": scan.build, "keys": scan.keys}, indent=1
    )


def load_key_scan(text: str) -> KeyScan:
    """A key scan that {func}`dump_key_scan` wrote.

    :raises ValueError: on text that is no such scan.
    """
    data = json.loads(text)
    keys = data.get("keys") if isinstance(data, dict) else None
    if not (
        isinstance(data, dict)
        and isinstance(data.get("version"), str)
        and VERSION_RE.match(data["version"])
        and isinstance(data.get("build", ""), str)
        and isinstance(keys, dict)
        and all(value is None or isinstance(value, bool) for value in keys.values())
    ):
        msg = "A key scan holds a version of macOS, and true, false or null per key."
        raise ValueError(msg)
    return KeyScan(data["version"], data.get("build", ""), dict(keys))


def default_keys_file() -> Path:
    """The file of the keys in the package."""
    return Path(str(files("inframac") / "data" / KEYS_FILE))


def load_key_history(path: Path) -> dict[str, dict[str, bool]]:
    """Whether the binaries of each version of macOS carry a key, by key.

    A file that does not exist holds no key.

    :raises ValueError: on a file that does not load.
    """
    if not path.exists():
        return {}
    history: dict[str, dict[str, bool]] = {}
    for key, lists in tomllib.loads(path.read_text(encoding="UTF-8")).items():
        if not isinstance(lists, dict) or set(lists) - {"carried", "missing"}:
            msg = f"{path.name}: {key} holds the arrays carried and missing only."
            raise ValueError(msg)
        versions: dict[str, bool] = {}
        for name, carried in (("carried", True), ("missing", False)):
            listed = lists.get(name, [])
            if not isinstance(listed, list) or not all(
                isinstance(version, str) and VERSION_RE.match(version)
                for version in listed
            ):
                msg = (
                    f"{path.name}: {key}.{name} must be an array of versions of"
                    " macOS, like 27.2.1."
                )
                raise ValueError(msg)
            versions.update(dict.fromkeys(listed, carried))
        history[key] = versions
    return history


def dump_key_history(history: Mapping[str, Mapping[str, bool]]) -> str:
    """The text of the file of the keys, one key per line, in key order."""
    lines = [KEYS_HEADER.rstrip("\n")]
    for key in sorted(history, key=lambda key: (key.lower(), key)):
        versions = history[key]
        arrays = []
        for name, carried in (("carried", True), ("missing", False)):
            listed = sorted(
                (version for version, found in versions.items() if found == carried),
                key=version_key,
            )
            if listed:
                arrays.append(f"{name} = {json.dumps(listed)}")
        if arrays:
            quoted = json.dumps(key, ensure_ascii=False)
            lines.append(f"{quoted} = {{ {', '.join(arrays)} }}")
    return "\n".join(lines) + "\n"


def nearest(versions: Iterable[str], version: str) -> str | None:
    """The version of `versions` nearest to `version`: itself, the one below, else
    the one above."""
    key = version_key(version)
    below = [other for other in versions if version_key(other) <= key]
    if below:
        return max(below, key=version_key)
    above = [other for other in versions if version_key(other) > key]
    return min(above, key=version_key) if above else None


@cache
def bundled_key_history() -> dict[str, dict[str, bool]]:
    """The history of the keys of the package, read once: see {func}`key_note`."""
    return load_key_history(default_keys_file())


def key_note(
    record: Record, version: str, history: Mapping[str, Mapping[str, bool]]
) -> str:
    """The note of a record whose key no scanned binary of macOS `version` carries.

    The scan is the one of `history` nearest to `version`, as {func}`nearest`
    picks it, and the note names its version. A record of another vendor, a key
    that no scan judged, and a version that is not one of macOS get no note. Nor
    does a record that deletes its key, like a key that macOS no longer reads.
    """
    if (
        not isinstance(record, DefaultsRecord)
        or record.absent
        or not apple_key(record)
        or not VERSION_RE.match(version)
    ):
        return ""
    versions = history.get(record.key, {})
    scanned = nearest(versions, version)
    if scanned is None or versions[scanned]:
        return ""
    return f"No scanned binary of macOS {scanned} carries this key."


def merge_keys(
    history: Mapping[str, Mapping[str, bool]], scan: KeyScan, known: Collection[str]
) -> tuple[dict[str, dict[str, bool]], list[list[str]]]:
    """The history of the keys with what a key scan found, and a row per change.

    Only the keys of `known` count: a scan from another release of inframac can
    name keys that no record names. A key that the scan cannot judge changes
    nothing. A row names each key whose result differs from the version that
    the history holds nearest to the scan, as {func}`nearest` picks it. A key
    that the history lacks gets a row when no binary carries it.

    :return: the new history, and rows of key and change.
    """
    merged = {key: dict(versions) for key, versions in history.items()}
    rows: list[list[str]] = []
    for key, found in sorted(scan.keys.items()):
        if found is None or key not in known:
            continue
        versions = merged.setdefault(key, {})
        word = "carried" if found else "missing"
        before = nearest(versions, scan.version)
        if before is None:
            if not found:
                rows.append([key, word])
        elif versions[before] is not found:
            was = "carried" if versions[before] else "missing"
            rows.append([key, f"{word}, {was} on {before}"])
        versions[scan.version] = found
    return merged, rows


def overlap(first: Record, second: Record, roles: Roles) -> bool:
    """Whether one account of one machine can hold both records.

    On each axis, a record that names no role applies to every role. A machine
    holds one machine role, and an account one account role, each with the
    roles it includes: the records meet when one such role brings a role of each.
    A record that only the machine holds never meets one of its accounts.
    """
    by_accounts = {record.held_by_accounts(roles.axes) for record in (first, second)}
    if len(by_accounts) > 1:
        return False
    for axis in ("machine", "account"):
        named = [
            {role for role in record.roles if roles.axes.get(role) == axis}
            for record in (first, second)
        ]
        if not all(named):
            continue
        held = (
            roles.expand([role])
            for role, role_axis in roles.axes.items()
            if role_axis == axis
        )
        if not any(all(own & roles_held for own in named) for roles_held in held):
            return False
    return True


def lint(
    records: Sequence[Record],
    *,
    scan: Callable[[set[str]], set[str]] | None = None,
    bundle_ids: set[str] | None = None,
    containers: set[str] | None = None,
    roles: Roles | None = None,
) -> list[Finding]:
    """The findings of the bundled records.

    :param scan: maps keys to those a system binary carries. `None` skips the
        check of dead keys.
    :param bundle_ids: the bundle IDs of the installed apps. `None` reads them.
    :param containers: the bundle IDs of the apps with a container. `None` reads
        them.
    :param roles: the roles the records name. `None` reads the bundled ones.
    """
    defaults = [record for record in records if isinstance(record, DefaultsRecord)]
    findings: list[Finding] = []

    installed = installed_bundle_ids() if bundle_ids is None else bundle_ids
    by_lower = {identifier.lower(): identifier for identifier in installed}
    if scan is not None:
        apple = [
            record
            for record in defaults
            if apple_key(record) and not record.absent and judged(record, by_lower)
        ]
        carried = scan({record.key for record in apple})
        findings.extend(
            Finding(
                record.source,
                record.id,
                "No scanned binary carries this key.",
                warning=True,
            )
            for record in apple
            if record.key not in carried
        )

    for record in defaults:
        domain = record.container or bare_domain(record)
        known = by_lower.get(domain.lower())
        if known is not None and known != domain:
            findings.append(
                Finding(
                    record.source,
                    record.id,
                    f"The installed app names its domain {known}, not {domain}.",
                )
            )

    sandboxed = app_containers() if containers is None else containers
    findings.extend(
        Finding(
            record.source,
            record.id,
            f"macOS hides this domain without full disk access: name the"
            f" {FULL_DISK_ACCESS} gate.",
        )
        for record in defaults
        if record.container is None
        and FULL_DISK_ACCESS not in record.gates
        and (record.domain in sandboxed or record.domain.startswith(GROUP_CONTAINERS))
    )

    if roles is None:
        roles = bundled_roles()
    # The keys of a table that merged records write, or the item they pick: see
    # `DefaultsRecord.identities`, whose first five parts name the key.
    seen: dict[tuple[object, ...], list[tuple[DefaultsRecord, list[tuple]]]] = {}
    for record in defaults:
        identity = (
            (record.container or "").lower(),
            record.domain.lower(),
            record.current_host,
            record.key_name,
        )
        parts = [thing[5:] for thing in record.identities]
        earlier = seen.setdefault(identity, [])
        for other, other_parts in earlier:
            meet = any(covers(a, b) for a in parts for b in other_parts)
            if meet and overlap(other, record, roles):
                findings.append(
                    Finding(record.source, record.id, f"Conflicts with {other.source}.")
                )
                break
        earlier.append((record, parts))
    return findings
