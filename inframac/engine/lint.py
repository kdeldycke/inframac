"""Lint the records against the controller: dead keys, domains and conflicts.

`lint-records` reads the system of the Mac it runs on, which should run the
macOS version that the records target:

- A key of an Apple domain that no system binary carries is likely gone: Apple's
  apps and frameworks store their preference keys as literal strings. It is a
  warning, since a binary that `lint-records` does not scan can read the key. A
  third-party app can build its keys at run time, so its keys are not checked,
  nor the keys that AppKit builds, like `NSStatusItem Visible …`, nor those of
  an app that is not installed, which a domain in camel case names. On macOS
  27.2.1, no system binary carries the domains `com.apple.liquidglass`,
  `com.apple.LiveText`, `com.apple.VKCImageAnalyzer` and
  `com.apple.iCloudServices`, nor the keys `VKCImageAnalysisEnabled`,
  `disable-text-detection`, `NSAllowCloudDocumentSync` and
  `NSAllowCloudKeychainSync`, which setup scripts write to turn off Liquid
  Glass, Live Text, Visual Look Up and iCloud. The binaries carry
  `AppleLiveTextEnabled`, and `allowCloudDocumentSync`, a key of configuration
  profiles.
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
"""

from __future__ import annotations

import glob
import logging
import plistlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ..ops.defaults import DefaultsRecord
from .run import bundled_roles

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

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

BINARY_GLOBS: Final = (
    *(f"{folder}/Contents/MacOS/*" for folder in APP_GLOBS),
    "/usr/libexec/*",
    "/usr/sbin/*",
    "/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld/dyld_shared_cache_arm64e*",
)
"""The binaries that read preferences: the executables of the apps and of the
daemons, and the shared cache, which holds every framework of the system. The
x86_64 cache repeats the same strings."""

COMPOSED_KEY_RE: Final = re.compile(
    r"^(NSStatusItem (Visible|VisibleCC|Preferred Position) |NSToolbar Configuration"
    r" |ExtensionsToolbarConfiguration |NSWindow Frame )"
)
"""The keys that AppKit builds from a name, which no binary holds whole."""

SMALL_STRING_BYTES: Final = 15
"""The longest key that the scan cannot judge.

Swift stores a string of up to 15 bytes inside the instructions that use it,
not in the string table that `strings` reads, and `strings` skips any string
under 4 bytes. A short key that no binary shows can still be read.
"""

APP_DOMAIN_RE: Final = re.compile(r"^com\.apple\.[A-Z][A-Za-z]*$")
"""A domain in camel case, which names an app rather than a framework."""

EXCLUDED_SUFFIXES: Final = (".map", ".atlas")
"""Layout files of the shared cache, which hold no string of a key."""

STRINGS: Final = "/usr/bin/strings"
"""The `strings` of the Command Line Tools."""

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


def bare_domain(record: DefaultsRecord) -> str:
    """The name of the domain of a record, without a path."""
    return record.domain.rsplit("/", 1)[-1].removesuffix(".plist")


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


def collect_binaries(globs: Sequence[str] = BINARY_GLOBS) -> list[Path]:
    """The binaries to scan, without empty files and cache layout files.

    A binary that macOS keeps from being read, like `/usr/sbin/weakpass_edit`,
    is left out: before Python 3.14, `Path.is_file()` raises `PermissionError`
    on it.
    """
    found = set()
    for pattern in globs:
        for hit in glob.glob(pattern):
            path = Path(hit)
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            try:
                if path.is_file() and path.stat().st_size:
                    found.add(path)
            except OSError:
                continue
    return sorted(found)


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


def scan_keys(keys: set[str], binaries: Sequence[Path]) -> set[str]:
    """The keys that at least one of `binaries` carries."""
    carried: set[str] = set()
    for index, path in enumerate(binaries, 1):
        carried |= keys_in_binary(path, keys - carried)
        logging.info(f"Scanned {index}/{len(binaries)} binaries.")
        if carried == keys:
            break
    return carried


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
            if APPLE_DOMAIN_RE.match(bare_domain(record))
            and not record.suffix_of
            and not record.absent
            and not COMPOSED_KEY_RE.match(record.key)
            and len(record.key.encode("UTF-8")) > SMALL_STRING_BYTES
            and (
                not APP_DOMAIN_RE.match(bare_domain(record))
                or bare_domain(record).lower() in by_lower
            )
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
    seen: dict[tuple[object, ...], list[DefaultsRecord]] = {}
    for record in defaults:
        identity = (
            (record.container or "").lower(),
            record.domain.lower(),
            record.current_host,
            record.key_name,
        )
        earlier = seen.setdefault(identity, [])
        for other in earlier:
            if overlap(other, record, roles):
                findings.append(
                    Finding(record.source, record.id, f"Conflicts with {other.source}.")
                )
                break
        earlier.append(record)
    return findings
