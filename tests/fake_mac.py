"""A machine that answers the commands of the engine from memory.

It keeps `defaults` domains, folders, files, services, power settings and
installed packages in dictionaries, so the tests of the engine run on any
platform, with no `defaults` and no SSH.
"""

from __future__ import annotations

import base64
import hashlib
import json
import plistlib
import posixpath
import shlex
import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

from inframac.engine.facts import ACTIVE_ACCOUNTS_QUERY, MPM, TCC_DATABASE
from inframac.ops import chromium, containers, favorite_servers, safari_bookmarks
from inframac.ops.defaults import EXISTING_SCRIPT, KEEP_MODE_SCRIPT, SAFARI_INFO
from inframac.ops.display import AUTO_BRIGHTNESS_SCRIPT, SCREENS_SCRIPT
from inframac.ops.files import STAT_FORMAT, WRITE_SCRIPT
from inframac.ops.keychain import DIGEST_SCRIPT, digest
from inframac.ops.location_services import (
    AUTHORIZE_SCRIPT,
    CLIENTS,
    client_key,
)
from inframac.ops.location_services import (
    SERVICES as LOCATION_SERVICES,
)
from inframac.ops.login_items import ADD_SCRIPT, DELETE_SCRIPT, READ_SCRIPT
from inframac.ops.lulu import PREFERENCES as LULU_PREFERENCES
from inframac.ops.lulu import RULES as LULU_RULES
from inframac.ops.lulu import WRITE_SCRIPT as LULU_WRITE_SCRIPT
from inframac.ops.packages import (
    APP_INFO,
    BREW,
    COMMAND_LINE_TOOLS_SCRIPT,
    HOMEBREW_SCRIPT,
    SYNC_SCRIPT,
    UPGRADE_SCRIPT,
)
from inframac.ops.paths import APPEND_SCRIPT, GLOB_SCRIPT, LINK_SCRIPT
from inframac.ops.privacy import QUERY as PRIVACY_QUERY
from inframac.ops.remote_access import SERVICES
from inframac.ops.services import ROOTLESS_PLIST, WAIT_SCRIPT
from inframac.ops.system import CHARGING_READ_SCRIPT, CHARGING_WRITE_SCRIPT
from inframac.ops.time_machine import PREFERENCES as TIME_MACHINE
from inframac.ops.time_zone import AUTOMATIC_READ_SCRIPT, AUTOMATIC_WRITE_SCRIPT
from inframac.transport import base
from inframac.transport.base import CommandResult, Target, check_argv

PLIST_LABELS = {plist: label for label, plist in SERVICES.values()}


TYPED_FLAGS = frozenset({"-bool", "-data", "-int", "-float", "-string"})
"""The flags that `defaults write` takes the value of in the next argument."""


def parse_typed(arguments: list[str]) -> object:
    """The value that `defaults write` arguments set."""
    if arguments[:1] == ["-array"]:
        return [parse_typed([item]) for item in arguments[1:]]
    if len(arguments) == 1:
        document = f'<plist version="1.0">{arguments[0]}</plist>'
        return plistlib.loads(document.encode("UTF-8"))
    flag, text = arguments
    return {
        "-bool": lambda: text == "true",
        "-data": lambda: bytes.fromhex(text),
        "-int": lambda: int(text),
        "-float": lambda: float(text),
        "-string": lambda: text,
    }[flag]()


def parse_dict_add(arguments: list[str]) -> dict[str, object]:
    """The keys and values that `-dict-add` arguments set.

    Each value is typed by the flag before it, or is a property list on its
    own, like the fragment of a nested table.
    """
    added: dict[str, object] = {}
    rest = list(arguments)
    while rest:
        name = rest.pop(0)
        if rest and rest[0] in TYPED_FLAGS:
            added[name] = parse_typed(rest[:2])
            del rest[:2]
        else:
            added[name] = parse_typed(rest[:1])
            del rest[:1]
    return added


@dataclass
class FakeFile:
    """A path of the fake machine."""

    content: str | None = None
    mode: str = "644"
    owner: str = "root"
    group: str = "wheel"
    kind: str = "Regular File"


FAVORITE_SERVERS = "com.apple.LSSharedFileList.FavoriteServers.sfl4"


def profiles_listing(profiles: dict[str, str]) -> str:
    """The profiles of the system, as `profiles show -output stdout-xml` lists them."""
    levels = {
        "_computerlevel": [
            {"ProfileIdentifier": identifier, "ProfileUUID": uuid}
            for identifier, uuid in profiles.items()
        ]
    }
    return plistlib.dumps(levels if profiles else {}).decode("UTF-8")


def favorite_servers_archive(names: list[str]) -> str:
    """A list of favorite servers, archived the way `sharedfilelistd` does, as XML."""
    objects: list[Any] = ["$null"]

    def ref(value: Any) -> dict[str, int]:
        objects.append(value)
        return {"CF$UID": len(objects) - 1}

    dictionary = ref({
        "$classes": ["NSDictionary", "NSObject"],
        "$classname": "NSDictionary",
    })
    array = ref({"$classes": ["NSArray", "NSObject"], "$classname": "NSArray"})

    def table(pairs: dict[str, dict[str, int]]) -> dict[str, int]:
        return ref({
            "$class": dictionary,
            "NS.keys": [ref(key) for key in pairs],
            "NS.objects": list(pairs.values()),
        })

    items = [
        table({
            "visibility": ref(0),
            "CustomItemProperties": table({}),
            "Name": ref(name),
            "Bookmark": ref(b"book"),
            "uuid": ref(f"6F1C9E52-3B8A-4D27-9C5E-{index:012X}"),
        })
        for index, name in enumerate(names)
    ]
    root = table({
        "items": ref({"$class": array, "NS.objects": items}),
        "properties": table({
            "com.apple.LSSharedFileList.ForceTemplateIcons": ref(False)
        }),
    })
    archive = {
        "$archiver": "NSKeyedArchiver",
        "$objects": objects,
        "$top": {"root": root},
        "$version": 100000,
    }
    return plistlib.dumps(archive, fmt=plistlib.FMT_XML).decode()


@dataclass
class Call:
    """A command the fake machine answered."""

    argv: tuple[str, ...]
    root: bool
    account: str | None
    input: str | None = None


@dataclass
class FakeMac(Target):
    """A Mac in memory."""

    machine: str = "lab"
    user: str = "alice"
    safari: str = "22626.1.20"
    """The `CFBundleVersion` of Safari."""

    version: str = "27.2.1"
    console: str = "alice"
    """The account at the screen, or `root` for the login window."""
    virtual_sessions: set[str] = field(default_factory=set)
    """Accounts with a virtual session of Screen Sharing."""
    domains: dict[str, dict] = field(default_factory=dict)
    host_domains: dict[str, dict] = field(default_factory=dict)
    """The domains of the current host, which `defaults -currentHost` reads and
    writes."""
    folders: set[str] = field(default_factory=set)
    refused: set[str] = field(default_factory=set)
    """Folders that `find` cannot open, like a folder that TCC protects."""
    ages: dict[str, int] = field(default_factory=dict)
    """The days since the last change of some files and folders, as `find -mtime`
    counts them. The others changed today."""
    executables: set[str] = field(default_factory=lambda: {MPM})
    installed: dict[str, list[str]] = field(default_factory=dict)
    package_versions: dict[str, dict[str, str]] = field(default_factory=dict)
    """The version that `mpm installed` lists for some installed packages, by
    manager. A package missing from it lists none."""
    offered: dict[str, dict[str, str]] = field(default_factory=dict)
    """The newest version that each manager offers for some packages, by manager:
    the version that `mpm upgrade` and `mpm restore` install."""
    cached: dict[str, dict[str, str]] = field(default_factory=dict)
    """The versions that a manager's cached catalog holds, by manager: `mpm`
    installs them in place of the offered ones until a sync of the manager."""
    synced: set[str] = field(default_factory=set)
    """The managers that `mpm sync` refreshed."""
    cask_apps: dict[str, str] = field(default_factory=dict)
    """The path of the app of some casks, which `brew info` gives in `target`.
    The app is there while `folders` holds its `Contents/Info.plist`."""
    files: dict[str, FakeFile] = field(default_factory=dict)
    refuse_validation: bool = False
    disabled: dict[str, bool] = field(default_factory=dict)
    loaded: set[str] = field(default_factory=set)
    sip: bool | None = None
    """Whether System Integrity Protection is on, as `csrutil status` says.
    `None` leaves the command unanswered."""
    removable_services: set[str] = field(default_factory=set)
    """The labels that the `RemovableServices` of launchd lists. Empty leaves
    `plutil` unanswered."""
    power: dict[str, dict[str, str]] = field(
        default_factory=lambda: {"AC Power": {"sleep": "1", "womp": "0"}}
    )
    sysctls: dict[str, str] = field(default_factory=dict)
    """The kernel settings that `sysctl` reads and writes, by name."""
    nvram: dict[str, str] = field(default_factory=dict)
    """The variables of the firmware that `nvram` reads and writes, by name."""
    charge_limit: int | None = None
    """The charge limit of the battery in percent, 100 when it is off. `None` for
    a PowerUIAgent that supports no charge limit."""
    optimized_charging: bool | None = None
    """Whether optimized battery charging is on. `None` for a PowerUIAgent that
    supports none, like one the client cannot reach."""
    charging_client: bool = True
    """Whether this macOS has the client of PowerUIAgent."""
    spotlight: bool | None = True
    """Whether Spotlight indexes the volumes. `None` stops `mds`, which then
    answers no `mdutil`."""
    spotlight_rebuilding: bool = False
    """Whether the index rebuilds, when `mdutil -s` says neither on nor off."""
    remote: bool = False
    command_line_tools: bool = False
    formulae: set[str] = field(default_factory=set)
    formula_aliases: dict[str, str] = field(default_factory=dict)
    """The formula that each alias names, like `python@3.15` for `python`."""
    homebrew_owner: str | None = None
    signed_in: set[str] = field(default_factory=set)
    """The types of the accounts the user signed in to, like iCloud's."""
    links: dict[str, str] = field(default_factory=dict)
    """Symbolic links, by path, with their targets."""
    services: list[dict] = field(default_factory=list)
    """Network services in order: a name, a device, a MAC and their settings."""
    displays: list[str] = field(default_factory=lambda: ["spdisplays_internal"])
    """The connection type of each display."""
    screens: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {"id": 1, "builtIn": True, "sensor": True, "autoBrightness": True}
        ]
    )
    """The screens that `NSScreen` lists, as the script of the `display` records
    prints them."""
    app_extensions: dict[str, str] = field(default_factory=dict)
    """The election of each app extension that an app holds, by bundle
    identifier: the first character of its line of `pluginkit -m`, `+`, `-` or a
    space. Like PlugInKit, the fake answers the account of the connection, and
    another account through `launchctl asuser` as root, but not through `sudo -u`
    alone."""
    automatic_time_zone: bool = False
    """Whether `timed` sets the time zone from the location. Like `timed`, the
    fake takes a change of it from root only."""
    location_clients: dict[str, dict[str, Any]] | None = field(
        default_factory=lambda: {
            client_key(service): {} for service in LOCATION_SERVICES
        }
    )
    """The entries of `clients.plist` of `locationd`, by key, or `None` when the
    file is missing. Each System Service has an entry with no switch set."""
    keychain: dict[tuple[str, str], str] = field(default_factory=dict)
    """Generic passwords, by service and account."""
    keychain_locked: bool = False
    """Whether the login keychain is locked, as over SSH before an unlock."""
    login_items: list[str] = field(default_factory=list)
    """The paths of the login items."""
    pathless_login_items: list[str] = field(default_factory=list)
    """The names of the login items that System Events lists with no path."""
    favorite_servers: list[str] | None = None
    """The names of the favorite servers of Finder, or `None` before the list exists."""
    automation: bool = True
    """Whether the commands may control System Events."""
    running: set[str] = field(default_factory=set)
    """The names of the processes that run, for every account."""
    running_as: dict[str, set[str]] = field(default_factory=dict)
    """The names of the processes that run as one account, by account."""
    acls: dict[str, int] = field(default_factory=dict)
    """The number of ACL entries of each folder."""
    git_status: dict[str, list[str]] = field(default_factory=dict)
    """The lines of `git status --porcelain` of each checkout."""
    names: dict[str, str] = field(default_factory=dict)
    """The names that `scutil` holds, like `ComputerName`."""
    rights: dict[str, dict] = field(default_factory=dict)
    """The definitions of the authorization database, by right."""
    grants: dict[tuple[str, str], str] | None = None
    """The `auth_value` of each row of the system TCC database, by service and
    client. `None` leaves its query unanswered."""
    profiles: dict[str, str] = field(default_factory=dict)
    """The configuration profiles of the system: the UUID of each, by identifier."""
    tailnet: str | None = None
    """The `BackendState` of `tailscaled`, or `None` when it does not answer."""
    serve: dict = field(default_factory=dict)
    """The serve configuration of `tailscaled`, as `tailscale serve status --json`
    prints it."""
    backup_urls: list[str] = field(default_factory=list)
    """The URLs of the network destinations of Time Machine."""
    users: dict[str, bool] | None = None
    """The accounts of the machine, each mapped to whether it is an administrator.
    `None` answers that every account exists."""
    uids: dict[str, int] = field(default_factory=dict)
    """The user ID of each account, as `dscl . -list /Users UniqueID` lists them.
    `sysadminctl -addUser` adds the account that it creates."""
    created: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    """The full name and the stdin of each account that `sysadminctl` created."""
    locked_users: set[str] = field(default_factory=set)
    """The accounts whose password `pwpolicy -disableuser` disabled."""
    tailnet_node: str = "nOrchard1CNTRL"
    """The stable node ID of the machine in its tailnet, `Self.ID` of the status."""
    tailnet_name: str = "orchard-mac.tail1234.ts.net."
    """The full name of the machine in its tailnet, `Self.DNSName` of the status,
    with the final dot that Tailscale writes."""
    tailnet_lock: dict[str, Any] | None = None
    """What `tailscale lock status --json` prints, or `None` when it fails."""
    access_lists: dict[str, set[str]] = field(
        default_factory=lambda: {
            "com.apple.access_screensharing": set(),
            "com.apple.access_ssh": set(),
        }
    )
    """The direct members of each access list of remote access, by group. A group
    missing from it does not exist, and each group that exists holds the
    administrators, as a nested group."""
    shares: dict[str, str] = field(default_factory=dict)
    """The group of the share of the Public folder of each account, by account.
    As on macOS 27.3.1, `sysadminctl -deleteUser` removes the share and keeps the
    group, which `dscl . -delete` deletes. The `GeneratedUID` of a group is its
    name with the prefix `ID-`."""
    software: list[str] = field(default_factory=list)
    """The update lines that `softwareupdate --list` prints, each a label line and
    a details line."""
    xprotect: tuple[int, int] = (5377, 5377)
    """The installed version of XProtect, then the version that iCloud offers."""
    installs: list[tuple[tuple[str, ...], str | None]] = field(default_factory=list)
    """The argv and the stdin of each `softwareupdate --install`."""
    filevault_users: list[str] = field(default_factory=list)
    """The accounts that unlock FileVault at startup. FileVault is on when one does."""
    downloads: dict[str, bytes] = field(default_factory=dict)
    """The bytes that `curl` fetches, by URL."""
    blobs: dict[str, bytes] = field(default_factory=dict)
    """The files of bytes, like a CRX, by path."""
    helium_app: bool = True
    """Whether Helium is in /Applications."""
    helium_quarantine: str | None = None
    """The `com.apple.quarantine` attribute of Helium, or `None` when it has none."""
    helium: dict[str, dict[str, Any]] = field(default_factory=dict)
    """The extensions of the Helium profile, by ID: their version, their switches,
    their storage under `storage`, and the lists of uBlock Origin under
    `selected`."""
    ublock_bundle: dict[str, Any] | None = None
    """The uBlock Origin that Helium bundles: its version, its default lists and
    the rules of the lists of Helium, as the read script prints them."""
    webstore: dict[str, tuple[str, bytes]] = field(default_factory=dict)
    """The newest build that the Chrome Web Store serves, by extension ID: its
    version and its CRX."""
    taps: dict[str, str | None] = field(default_factory=dict)
    """The taps of Homebrew, by name, with the URL of a tap that has one of its
    own."""
    trusted: dict[str, set[str]] = field(
        default_factory=lambda: {"formulae": set(), "casks": set()}
    )
    """The packages that Homebrew trusts, by kind, as `brew trust --json=v1`
    lists them."""
    lulu_rules: bytes | None = None
    """The rules file of LuLu, a binary keyed archive, or `None` before LuLu
    ever started."""
    lulu_profile: str | None = None
    """The folder of the active profile of LuLu, or `None` for no profile."""
    lulu_restarts: int = 0
    """How many times a change stopped the extension of LuLu."""
    signatures: dict[str, str] = field(default_factory=dict)
    """What `codesign -dv --verbose=2` prints on stderr for each signed program,
    by path."""
    refuse_sudo: bool = False
    """Whether `sudo` refuses each batch as root, like a run with no password."""
    outputs: dict[tuple[str, ...], tuple[int, str]] = field(default_factory=dict)
    """The exit code and the output of each command that no other field models,
    by argv."""
    ignore_writes: bool = False
    calls: list[Call] = field(default_factory=list)
    round_trips: int = 0

    def __post_init__(self) -> None:
        super().__init__(self.machine)

    def _execute(self, argv, *, input, timeout, secrets):
        raise AssertionError("The fake answers run() and run_batch() itself.")

    def run(
        self, argv, *, root=False, account=None, input=None, timeout=None, secrets=()
    ):
        check_argv(argv)
        self.round_trips += 1
        return self._answer(tuple(argv), root, account, input)

    def run_batch(self, commands, *, root=False, account=None, timeout=None):
        self.round_trips += 1
        if root and self.refuse_sudo:
            # Like `Target.run_batch` when `sudo` refuses: no command runs.
            refusal = "sudo: a password is required\n"
            return [
                CommandResult(tuple(argv), 1 if index == 0 else None, "", refusal)
                for index, argv in enumerate(commands)
            ]
        results = []
        for argv in commands:
            check_argv(argv)
            results.append(self._answer(tuple(argv), root, account, None))
        return results

    def _catalog(self, manager: str, package: str) -> str | None:
        """The version that mpm installs: the cached one until a sync."""
        cached = self.cached.get(manager, {}).get(package)
        if cached and manager not in self.synced:
            return cached
        return self.offered.get(manager, {}).get(package)

    def _console_users(self) -> str:
        """The property list of `ioreg` with `IOConsoleUsers`."""
        console = {
            "kCGSSessionUserNameKey": self.console,
            "kCGSSessionOnConsoleKey": True,
            "kCGSessionLoginDoneKey": self.console != "root",
        }
        virtual = [
            {
                "kCGSSessionUserNameKey": account,
                "kCGSSessionOnConsoleKey": False,
                "kCGSessionLoginDoneKey": True,
            }
            for account in sorted(self.virtual_sessions)
        ]
        root = {"IOConsoleUsers": [console, *virtual]}
        return plistlib.dumps(root).decode()

    def _pluginkit(
        self, argv: tuple[str, ...], arguments: tuple[str, ...]
    ) -> CommandResult:
        """Answer `pluginkit -m -i` and `pluginkit -e` from the elections."""
        match arguments:
            case ("-m", "-i", extension) if extension in self.app_extensions:
                line = f"{self.app_extensions[extension]}    {extension}(1.2.0)\n"
                return CommandResult(argv, 0, line, "")
            case ("-e", election, "-i", extension) if extension in self.app_extensions:
                self.app_extensions[extension] = {
                    "use": "+",
                    "ignore": "-",
                    "default": " ",
                }[election]
        return CommandResult(argv, 0, "", "")

    def _answer(
        self,
        argv: tuple[str, ...],
        root: bool,
        account: str | None,
        input: str | None,
    ) -> CommandResult:
        self.calls.append(Call(argv, root, account, input))

        def ok(output: str = "") -> CommandResult:
            return CommandResult(argv, 0, output, "")

        failure = CommandResult(argv, 1, "", "")
        if argv in self.outputs:
            code, output = self.outputs[argv]
            return CommandResult(argv, code, output, "")
        answer = (
            self._paths(argv, input)
            or self._network(argv)
            or self._operations(argv, input, account)
        )
        if answer is not None:
            return answer
        match argv:
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script) if (
                script == AUTOMATIC_READ_SCRIPT
            ):
                return ok("true\n" if self.automatic_time_zone else "false\n")
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script, value) if (
                script == AUTOMATIC_WRITE_SCRIPT
            ):
                if root:
                    self.automatic_time_zone = value == "true"
                return ok()
            case ("/usr/bin/pluginkit", *arguments) if not root:
                if account is not None:
                    return CommandResult(argv, 1, "match: Connection interrupted\n", "")
                return self._pluginkit(argv, tuple(arguments))
            case (
                "/bin/launchctl",
                "asuser",
                _,
                "/usr/bin/sudo",
                "-H",
                "-u",
                _,
                "/usr/bin/pluginkit",
                *arguments,
            ) if root:
                return self._pluginkit(argv, tuple(arguments))
            case (
                "/bin/launchctl",
                "asuser",
                _,
                "/usr/bin/sudo",
                "-H",
                "-u",
                _,
                "/usr/bin/osascript",
                *arguments,
            ) if root:
                # System Events answers in the session of the account alone.
                return self._answer(
                    ("/usr/bin/osascript", *arguments), False, None, input
                )
            case ("/usr/bin/plutil", "-convert", "xml1", "-o", "-", path) if (
                path == CLIENTS
            ):
                if not root or self.location_clients is None:
                    return CommandResult(argv, 1, f"{path}: file does not exist", "")
                return ok(plistlib.dumps(self.location_clients).decode("UTF-8"))
            case (
                "/usr/bin/osascript",
                "-l",
                "JavaScript",
                "-e",
                script,
                path,
                key,
                value,
            ) if script == AUTHORIZE_SCRIPT:
                clients = self.location_clients
                if not root or not clients or key not in clients:
                    return failure
                clients[key]["Authorized"] = value == "true"
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _, *command) if (
                script == KEEP_MODE_SCRIPT
            ):
                return self._answer(tuple(command), root, account, input)
            case ("/bin/sh", "-c", script, "inframac") if (
                script == COMMAND_LINE_TOOLS_SCRIPT
            ):
                self.command_line_tools = True
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _, _, owner) if (
                script == HOMEBREW_SCRIPT
            ):
                self.executables.add(BREW)
                self.homebrew_owner = owner
                return ok()
            case (
                "/bin/sh",
                "-c",
                script,
                "inframac",
                url,
                digest,
                folder,
                extension,
                version,
                header,
            ) if script == chromium.INSTALL_SCRIPT:
                archive = self.downloads.get(url)
                if archive is None or hashlib.sha256(archive).hexdigest() != digest:
                    return failure
                crx = base64.b64decode(header) + archive
                self._place_crx(folder, extension, version, crx, account)
                return ok()
            case (python, "-I", "-c", script, _, extension, options) if (
                python == chromium.PYTHON and script == chromium.READ_SCRIPT
            ):
                wanted = json.loads(options)
                state = self.helium.get(extension, {})
                storage = state.get("storage", {})
                return ok(
                    json.dumps({
                        "browser": self.helium_app,
                        "version": state.get("version"),
                        "enabled": state.get("enabled", False),
                        "incognito": state.get("incognito", False),
                        "pinned": state.get("pinned", False),
                        "storage": {
                            key: storage[key]
                            for key in wanted["storage"]
                            if key in storage
                        }
                        if wanted["storage"]
                        else None,
                        "ublock": {
                            "selected": state.get("selected"),
                            "bundle": self.ublock_bundle,
                        }
                        if wanted["ublock"]
                        else None,
                    })
                )
            case (
                launchctl,
                "asuser",
                _,
                _,
                "-H",
                "-u",
                _,
                python,
                "-I",
                "-",
                profile,
                extension,
                payload,
            ) if (
                launchctl == base.LAUNCHCTL
                and python == chromium.PYTHON
                and input == chromium.WRITE_SCRIPT
                and root
            ):
                return self._write_helium(profile, extension, json.loads(payload))
            case ("/bin/sh", "-c", script, "inframac", crx, url) if (
                script == chromium.WEBSTORE_CHECK_SCRIPT
            ):
                lines = ["present" if crx in self.blobs else "absent"]
                lines.append("159.0.8154.58" if self.helium_app else "")
                extension = url.partition("x=id%3D")[2][:32]
                if self.helium_app and extension in self.webstore:
                    version = self.webstore[extension][0]
                    lines.append(
                        f'<gupdate><app appid="{extension}" status="ok"><updatecheck'
                        f' status="ok" version="{version}"/></app></gupdate>'
                    )
                return ok("\n".join(lines) + "\n")
            case ("/bin/sh", "-c", script, "inframac", url, folder, extension) if (
                script == chromium.WEBSTORE_INSTALL_SCRIPT
            ):
                if extension not in self.webstore or "prodversion=159" not in url:
                    return failure
                version, crx = self.webstore[extension]
                self._place_crx(folder, extension, version, crx, account)
                return ok()
            case ("/bin/sh", "-c", script, "inframac", crx, size) if (
                script == chromium.CHECK_SCRIPT
            ):
                blob = self.blobs.get(crx)
                if blob is None:
                    return failure
                head = base64.b64encode(blob[: int(size)]).decode("ascii")
                return ok(
                    f"{head}\n{hashlib.sha256(blob[int(size) :]).hexdigest()}  -\n"
                )
            case ("/usr/bin/xcode-select", "-p"):
                if not self.command_line_tools:
                    return failure
                return ok("/Library/Developer/CommandLineTools\n")
            case (program, "tap") if program == BREW:
                return ok("".join(f"{name}\n" for name in sorted(self.taps)))
            case (program, "trust", "--json=v1") if program == BREW:
                document = {kind: sorted(names) for kind, names in self.trusted.items()}
                return ok(json.dumps({"taps": [], **document, "commands": []}))
            case (
                "/usr/bin/env",
                "HOMEBREW_NO_AUTO_UPDATE=1",
                program,
                "tap",
                name,
                *url,
            ) if program == BREW:
                self.taps[name.lower()] = url[0] if url else None
                return ok()
            case (program, "trust", flag, target) if program == BREW and flag in {
                "--formula",
                "--cask",
            }:
                # Homebrew 7.0.22 files the trust of a package of a tap with a URL
                # of its own under that URL.
                tap, _, package = target.rpartition("/")
                url = self.taps.get(tap.lower())
                kind = "formulae" if flag == "--formula" else "casks"
                self.trusted[kind].add(f"{url}/{package}" if url else target)
                return ok()
            case (program, "list", "--formula", "-1") if program == BREW:
                return ok("".join(f"{name}\n" for name in sorted(self.formulae)))
            case (program, "list", "--formula", name) if program == BREW:
                # Homebrew names each keg after its formula, and takes an alias
                # or a full name for it.
                keg = self.formula_aliases.get(name, name.rpartition("/")[2])
                return ok() if keg in self.formulae else failure
            case (program, "install", "--formula", name) if program == BREW:
                self.formulae.add(name)
                self.executables.add(f"/opt/homebrew/bin/{name}")
                if name == "meta-package-manager":
                    self.executables.add(MPM)
                # `mpm installed` then lists the formula, at the version that the
                # catalog of Homebrew held.
                listed = self.installed.setdefault("brew", [])
                if name not in listed:
                    listed.append(name)
                if version := self._catalog("brew", name):
                    self.package_versions.setdefault("brew", {})[name] = version
                return ok()
            case (
                "/bin/sh",
                "-c",
                script,
                "inframac",
                _,
                path,
                mode,
                owners,
                *check,
            ) if script == WRITE_SCRIPT:
                if check and self.refuse_validation:
                    return failure
                writer = ("root", "wheel") if root else (account or self.user, "staff")
                old = self.files.get(path, FakeFile(owner=writer[0], group=writer[1]))
                owner, _, group = owners.partition(":")
                self.files[path] = FakeFile(
                    input, mode, owner or old.owner, group or old.group
                )
                return ok()
            case ("/usr/bin/stat", "-f", form, path) if form == STAT_FORMAT:
                entry = self.files.get(path)
                if entry is None:
                    # A batch joins the standard error of each command to its output.
                    return CommandResult(
                        argv, 1, f"stat: {path}: stat: No such file or directory\n", ""
                    )
                return ok(f"{entry.kind}|{entry.mode}|{entry.owner}|{entry.group}\n")
            case ("/bin/cat", path):
                entry = self.files.get(self.links.get(path, path))
                if entry is None or entry.content is None:
                    return failure
                return ok(entry.content)
            case ("/bin/chmod", mode, path) if path in self.files:
                self.files[path].mode = mode
                return ok()
            case ("/usr/sbin/chown", owners, path) if path in self.files:
                owner, _, group = owners.partition(":")
                self.files[path].owner = owner or self.files[path].owner
                self.files[path].group = group or self.files[path].group
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _) if script == WAIT_SCRIPT:
                return ok()
            case (
                "/usr/bin/xattr",
                "-p",
                "com.apple.quarantine",
                "/Applications/Helium.app",
            ):
                if self.helium_quarantine is None:
                    return CommandResult(
                        argv,
                        1,
                        "",
                        "xattr: /Applications/Helium.app: No such xattr:"
                        " com.apple.quarantine\n",
                    )
                return ok(f"{self.helium_quarantine}\n")
            case ("/usr/bin/csrutil", "status") if self.sip is not None:
                state = "enabled" if self.sip else "disabled"
                return ok(f"System Integrity Protection status: {state}.\n")
            case ("/usr/bin/plutil", "-extract", "RemovableServices", *_, path) if (
                path == ROOTLESS_PLIST and self.removable_services
            ):
                listed = dict.fromkeys(sorted(self.removable_services), True)
                return ok(json.dumps(listed))
            case ("/bin/launchctl", "print-disabled", domain):
                # A service of the system goes by its label, one of a GUI
                # session by its whole target, like `gui/501/{label}`.
                prefix = "" if domain == "system" else f"{domain}/"
                lines = [
                    f'\t\t"{label.removeprefix(prefix)}" => '
                    f"{'disabled' if off else 'enabled'}"
                    for label, off in self.disabled.items()
                    if (label.startswith(prefix) if prefix else "/" not in label)
                ]
                return ok("disabled services = {\n" + "\n".join(lines) + "\n}\n")
            case ("/bin/launchctl", "print", service):
                if service.removeprefix("system/") in self.loaded:
                    return ok("\tstate = running\n")
                return failure
            case ("/bin/launchctl", "enable" | "disable" as verb, service):
                self.disabled[service.removeprefix("system/")] = verb == "disable"
                return ok()
            case ("/bin/launchctl", "bootstrap", "system", plist):
                self.loaded.add(
                    PLIST_LABELS.get(
                        plist, posixpath.basename(plist).removesuffix(".plist")
                    )
                )
                return ok()
            case ("/usr/sbin/softwareupdate", "--list"):
                listing = "".join(self.software) or "No new software available.\n"
                return ok(
                    f"Software Update Tool\n\nFinding available software\n{listing}"
                )
            case ("/usr/sbin/softwareupdate", "--install", "--all", *_):
                self.installs.append((argv, input))
                self.software = []
                return ok()
            case ("/usr/bin/fdesetup", "isactive") if self.filevault_users:
                return ok("true\n")
            case ("/usr/bin/fdesetup", "list"):
                return ok(
                    "".join(f"{name},UUID-{name}\n" for name in self.filevault_users)
                )
            case ("/usr/bin/fdesetup", "remove", "-user", name):
                self.filevault_users.remove(name)
                return ok()
            case ("/usr/bin/xprotect", "version"):
                return ok(f"Version: {self.xprotect[0]} Installed: 2026-12-04\n")
            case ("/usr/bin/xprotect", "check"):
                return ok(
                    f"Current update: date: 2026-11-20 version: {self.xprotect[1]}\n"
                )
            case ("/usr/bin/xprotect", "update"):
                self.xprotect = (self.xprotect[1], self.xprotect[1])
                return ok()
            case ("/bin/launchctl", "bootout", service):
                self.loaded.discard(service.removeprefix("system/"))
                return ok()
            case ("/bin/launchctl", "kickstart", "-k", _):
                return ok()
            case ("/usr/sbin/spctl", "developer-mode", "enable-terminal") if (
                self.grants is not None
            ):
                # Like `spctl`, the fake keeps the switch of a row that exists.
                key = ("kTCCServiceDeveloperTool", "com.apple.Terminal")
                self.grants.setdefault(key, "0")
                return ok()
            case _ if argv == PRIVACY_QUERY and self.grants is not None:
                return ok(
                    "".join(
                        f"{service}|{client}|{value}\n"
                        for (service, client), value in self.grants.items()
                    )
                )
            case ("/usr/sbin/nvram", assignment) if "=" in assignment:
                name, _, value = assignment.partition("=")
                self.nvram[name] = value
                return ok()
            case ("/usr/sbin/nvram", name) if name in self.nvram:
                return ok(f"{name}\t{self.nvram[name]}\n")
            case ("/usr/sbin/nvram", name):
                return CommandResult(
                    argv,
                    1,
                    "",
                    f"nvram: Error getting variable - '{name}':"
                    " (iokit/common) data was not found\n",
                )
            case ("/usr/sbin/sysctl", "-n", name) if name in self.sysctls:
                return ok(f"{self.sysctls[name]}\n")
            case ("/usr/sbin/sysctl", "-w", assignment) if "=" in assignment:
                name, _, value = assignment.partition("=")
                self.sysctls[name] = value
                return ok(f"{name}: {value}\n")
            case ("/usr/bin/mdutil", *_) if self.spotlight is None:
                return CommandResult(argv, 1, "Spotlight server is disabled.\n", "")
            case ("/usr/bin/mdutil", "-s", volume) if self.spotlight_rebuilding:
                return ok(f"{volume}:\n\tError: unexpected indexing state.\n")
            case ("/usr/bin/mdutil", "-s", volume):
                state = (
                    "Indexing enabled. "
                    if self.spotlight
                    else "Indexing and searching disabled."
                )
                return ok(f"{volume}:\n\t{state}\n")
            case ("/usr/bin/mdutil", "-a", "-d"):
                self.spotlight = False
                self.spotlight_rebuilding = False
                return ok()
            case ("/usr/bin/mdutil", "-a", "-i", "on"):
                self.spotlight = True
                return ok()
            case ("/usr/bin/mdutil", "-a", "-E"):
                return ok()
            case ("/usr/bin/pmset", "-g", "custom"):
                return ok(
                    "".join(
                        f"{name}:\n"
                        + "".join(
                            f" {key:<20} {value}\n" for key, value in settings.items()
                        )
                        for name, settings in self.power.items()
                    )
                )
            case ("/usr/bin/pmset", flag, setting, value):
                names = {"-c": ["AC Power"], "-b": ["Battery Power"]}.get(
                    flag, list(self.power)
                )
                for name in names:
                    if name in self.power:
                        self.power[name][setting] = value
                return ok()
            case ("/usr/bin/id", "-un"):
                return ok(f"{self.user}\n")
            case ("/usr/bin/printenv", "HOME"):
                return ok(f"/Users/{self.user}\n")
            case ("/usr/bin/sw_vers", "-productVersion"):
                return ok(f"{self.version}\n")
            case ("/usr/sbin/ioreg", "-n", "Root", "-d1", "-a"):
                return ok(self._console_users())
            case ("/usr/bin/head", "-c", "1", path) if path == TCC_DATABASE:
                return ok()
            case ("/usr/bin/sqlite3", "-readonly", _, query) if (
                query == ACTIVE_ACCOUNTS_QUERY
            ):
                return ok("".join(f"{kind}\n" for kind in sorted(self.signed_in)))
            case ("/usr/bin/dscl", ".", "-list", "/Users", "UniqueID"):
                listed = "".join(f"{name} {uid}\n" for name, uid in self.uids.items())
                return ok(listed)
            case ("/usr/bin/dscl", ".", "-read", user_path, _) if (
                self.users is not None
                and user_path.rsplit("/", 1)[-1] not in self.users
            ):
                return failure
            case ("/usr/bin/dscl", ".", "-read", user_path, "NFSHomeDirectory"):
                return ok(f"NFSHomeDirectory: /Users/{user_path.rsplit('/', 1)[-1]}\n")
            case ("/usr/bin/dscl", ".", "-read", _, "UniqueID"):
                return ok("UniqueID: 501\n")
            case (
                "/usr/bin/dsmemberutil",
                "checkmembership",
                "-U",
                name,
                "-G",
                "admin",
            ):
                admin = self.users is None or self.users.get(name, False)
                return ok(f"user is {'' if admin else 'not '}a member of the group\n")
            case ("/usr/bin/dsmemberutil", "checkmembership", "-U", name, "-G", group):
                if self.users is not None and name not in self.users:
                    return CommandResult(argv, 7, "User not found\n", "")
                if group not in self.access_lists:
                    return CommandResult(argv, 7, "Group not found\n", "")
                member = (
                    self.users is None
                    or self.users.get(name, False)
                    or name in self.access_lists[group]
                )
                return ok(f"user is {'' if member else 'not '}a member of the group\n")
            case ("/usr/bin/dscl", "-plist", ".", "-read", path, "GroupMembership"):
                group = path.removeprefix("/Groups/")
                if group not in self.access_lists:
                    return CommandResult(
                        argv,
                        56,
                        "",
                        "<dscl_cmd> DS Error: -14136 (eDSRecordNotFound)\n",
                    )
                members = sorted(self.access_lists[group])
                listing = {"dsAttrTypeStandard:GroupMembership": members}
                return ok(plistlib.dumps(listing if members else {}).decode("UTF-8"))
            case ("/usr/bin/dscl", "-plist", ".", "-readall", "/SharePoints", *_):
                records = [
                    {
                        "dsAttrTypeNative:directory_path": [f"/Users/{account}/Public"],
                        "dsAttrTypeNative:sharepoint_group_id": [f"ID-{group}"],
                    }
                    for account, group in self.shares.items()
                    if self.users is None or account in self.users
                ]
                return ok(plistlib.dumps(records).decode("UTF-8"))
            case (
                "/usr/bin/dscl",
                "-plist",
                ".",
                "-readall",
                "/Groups",
                "GeneratedUID",
            ):
                records = [
                    {
                        "dsAttrTypeStandard:GeneratedUID": [f"ID-{group}"],
                        "dsAttrTypeStandard:RecordName": [group],
                    }
                    for group in self.shares.values()
                ]
                return ok(plistlib.dumps(records).decode("UTF-8"))
            case ("/usr/bin/dscl", ".", "-delete", path) if root and (
                path.removeprefix("/Groups/") in self.shares.values()
            ):
                group = path.removeprefix("/Groups/")
                self.shares = {
                    account: kept
                    for account, kept in self.shares.items()
                    if kept != group
                }
                return ok()
            case (
                "/usr/sbin/dseditgroup",
                "-o",
                "edit",
                flag,
                name,
                "-t",
                "user",
                group,
            ) if root and group in self.access_lists:
                if flag == "-a":
                    self.access_lists[group].add(name)
                else:
                    self.access_lists[group].discard(name)
                return ok()
            case ("/usr/bin/dsmemberutil", "flushcache") if root:
                return ok()
            case ("/usr/bin/pwpolicy", "-u", name, "-authentication-allowed"):
                if self.users is not None and name not in self.users:
                    return CommandResult(
                        argv, 1, f"Error: user <{name}> not found\n", ""
                    )
                if name in self.locked_users:
                    return ok(
                        f"User <{name}> is not allowed to authenticate: Credential"
                        " verification failed because account is disabled.\n"
                    )
                return ok(f"Policy allows user <{name}> to authenticate\n")
            case ("/usr/bin/pwpolicy", "-u", name, "-disableuser") if root:
                self.locked_users.add(name)
                return ok(f"Disabling account for user <{name}>\n")
            case ("/usr/bin/pwpolicy", "-u", name, "-enableuser") if root:
                self.locked_users.discard(name)
                return ok(f"Enabling account for user <{name}>\n")
            case ("/usr/bin/pkill", "-u", _) if root:
                # pkill exits 1 when no process matches.
                return failure
            case ("/usr/sbin/sysadminctl", "-deleteUser", name, *_) if root:
                if self.users is not None:
                    self.users.pop(name, None)
                return ok()
            case ("/usr/sbin/sysadminctl", "-addUser", name, *options):
                # sysadminctl gives the lowest free user ID from 501, when -UID
                # names none.
                if "-UID" in options:
                    uid = int(options[options.index("-UID") + 1])
                else:
                    uid = 501
                    while uid in self.uids.values():
                        uid += 1
                self.users = {**(self.users or {}), name: "-admin" in options}
                self.uids[name] = uid
                self.created[name] = (options[options.index("-fullName") + 1], input)
                return ok()
            case ("/bin/sh", "-c", script, "inframac", host, domain, key, *pairs) if (
                script == EXISTING_SCRIPT
            ):
                items = [
                    item
                    for path, item in zip(pairs[::2], pairs[1::2], strict=True)
                    if not path or path.rstrip("/") in self.folders | self.executables
                ]
                prefix = (host,) if host else ()
                command = ("/usr/bin/defaults", *prefix, "write", domain, key)
                return self._answer((*command, "-array", *items), root, account, input)
            case ("/usr/bin/defaults", "read", domain, "CFBundleVersion") if (
                domain == SAFARI_INFO
            ):
                return ok(f"{self.safari}\n") if self.safari else failure
            case ("/usr/bin/defaults", "-currentHost", *arguments):
                return self._defaults(argv, arguments, self.host_domains)
            case ("/usr/bin/defaults", *arguments):
                return self._defaults(argv, arguments, self.domains)
            case ("/bin/test", "-d" | "-e", path):
                return ok() if path in self.folders else failure
            case (
                "/usr/bin/env",
                _,
                program,
                "info",
                "--cask",
                "--json=v2",
                *casks,
            ) if program == BREW:
                return ok(
                    json.dumps({
                        "casks": [
                            {
                                "token": cask,
                                "artifacts": [
                                    {
                                        "app": [posixpath.basename(path)],
                                        "target": path,
                                    }
                                    for path in (self.cask_apps.get(cask),)
                                    if path
                                ],
                            }
                            for cask in casks
                        ]
                    })
                )
            case (
                "/usr/bin/env",
                _,
                "HOMEBREW_NO_AUTO_UPDATE=1",
                program,
                "install",
                "--cask",
                "--adopt",
                *casks,
            ) if program == BREW:
                self.installed.setdefault("cask", []).extend(casks)
                return ok()
            case (
                "/usr/bin/env",
                _,
                "HOMEBREW_NO_AUTO_UPDATE=1",
                program,
                "reinstall",
                "--cask",
                *casks,
            ) if program == BREW:
                self.folders.update(
                    f"{self.cask_apps[cask]}/{APP_INFO}"
                    for cask in casks
                    if cask in self.cask_apps
                )
                return ok()
            case ("/bin/test", "-x", path):
                return ok() if path in self.executables else failure
            case ("/bin/mkdir", "-p", path):
                self.folders.add(path)
                return ok()
            case ("/bin/sh", "-c", script, "inframac", *managers) if (
                script == SYNC_SCRIPT
            ):
                self.synced.update(managers)
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _, _, manager, *packages) if (
                script == UPGRADE_SCRIPT
            ):
                versions = self.package_versions.setdefault(manager, {})
                for package in packages:
                    versions[package] = self._catalog(manager, package) or versions.get(
                        package, ""
                    )
                # The upgrade of mpm runs inside mpm. Like Homebrew with its
                # cleanup on, it deletes the mpm that runs unless the script
                # names it in `HOMEBREW_NO_CLEANUP_FORMULAE`, and that mpm fails
                # at its next import.
                given = argv[2]
                if (
                    manager == "brew"
                    and "meta-package-manager" in packages
                    and "HOMEBREW_NO_CLEANUP_FORMULAE=meta-package-manager" not in given
                ):
                    self.executables.discard(MPM)
                    return CommandResult(
                        argv,
                        1,
                        "",
                        "Error: rounded-outline output requires an optional"
                        " dependency.",
                    )
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _, _, data, _) | (
                base.LAUNCHCTL,
                "asuser",
                _,
                base.SUDO,
                "-H",
                "-u",
                _,
                "/bin/sh",
                "-c",
                script,
                "inframac",
                _,
                _,
                data,
                _,
            ) if script == containers.LAUNCH_SCRIPT and account is None:
                # The launch script of a container record. Like macOS 27.2.1,
                # the fake opens no app for a script that runs through `sudo -u`
                # alone: the script of another account runs through
                # `launchctl asuser`, as root.
                self.folders.update({
                    data,
                    f"{data}/Library",
                    f"{data}/Library/Preferences",
                })
                return ok()
            case ("/bin/sh", "-c", _, "inframac", _, _):
                # The restore script of a packages record.
                for manager, packages in _restored(input or "").items():
                    self.installed.setdefault(manager, []).extend(packages)
                    for package in packages:
                        if version := self._catalog(manager, package):
                            versions = self.package_versions.setdefault(manager, {})
                            versions[package] = version
                return ok()
            case ("/usr/bin/env", setting, path, *options) if (
                setting.startswith("PATH=/opt/homebrew/bin:")
                and path == MPM
                and options[-1] == "installed"
            ):
                versions = self.package_versions
                return ok(
                    json.dumps({
                        manager: {
                            "packages": [
                                {
                                    "id": package,
                                    "installed_version": versions.get(manager, {}).get(
                                        package
                                    ),
                                }
                                for package in packages
                            ]
                        }
                        for manager, packages in self.installed.items()
                    })
                )
            case ("/usr/bin/security", "authorizationdb", "read", right):
                if right not in self.rights:
                    return CommandResult(argv, 1, "NO (-60005)\n", "")
                document = plistlib.dumps(self.rights[right]).decode("UTF-8")
                return ok(document + "YES (0)\n")
            case ("/usr/bin/security", "authorizationdb", "write", right, *rule):
                if rule:
                    self.rights[right] = {"class": "rule", "rule": rule}
                else:
                    self.rights[right] = plistlib.loads((input or "").encode("UTF-8"))
                return ok("YES (0)\n")
            case ("/usr/bin/profiles", "show", "-output", "stdout-xml"):
                return ok(profiles_listing(self.profiles if root else {}))
            case (program, "services", "start", "tailscale") if program == BREW:
                if "homebrew.mxcl.tailscale" in self.loaded:
                    # Homebrew 7.0.24 leaves a service under its old label.
                    return ok("a service label migration is pending.\n")
                self.loaded.add("sh.brew.tailscale")
                self.tailnet = self.tailnet or "NeedsLogin"
                return ok()
            case ("/opt/homebrew/bin/tailscale", "status", "--json"):
                if self.tailnet is None:
                    return failure
                return ok(
                    json.dumps({
                        "BackendState": self.tailnet,
                        "Self": {"ID": self.tailnet_node, "DNSName": self.tailnet_name},
                    })
                )
            case ("/opt/homebrew/bin/tailscale", "lock", "status", "--json"):
                if self.tailnet is None or self.tailnet_lock is None:
                    return failure
                return ok(json.dumps(self.tailnet_lock))
            case ("/opt/homebrew/bin/tailscale", "serve", "status", "--json"):
                if self.tailnet is None:
                    return failure
                return ok(json.dumps(self.serve))
            case ("/opt/homebrew/bin/tailscale", "serve", "--bg", "--yes", http, path):
                if not root or self.tailnet is None:
                    return failure
                port = http.removeprefix("--http=")
                self.serve.setdefault("TCP", {})[port] = {"HTTP": True}
                self.serve.setdefault("Web", {})[
                    f"orchard-mac.example.ts.net:{port}"
                ] = {"Handlers": {"/": {"Path": path}}}
                return ok()
            case ("/usr/bin/tmutil", "destinationinfo", "-X"):
                destinations = [
                    {"Kind": "Network", "URL": url} for url in self.backup_urls
                ]
                return ok(
                    plistlib.dumps({"Destinations": destinations}).decode("UTF-8")
                )
            case ("/usr/bin/tmutil", "enable" | "disable" as verb):
                preferences = self.domains.setdefault(TIME_MACHINE, {})
                preferences["AutoBackup"] = int(verb == "enable")
                return ok()
            case ("/usr/bin/tmutil", "setdestination", "-a", "-p", url):
                # tmutil reads the password on stdin, and exits 1 on none.
                if not root or not (input or "").strip():
                    return failure
                self.backup_urls.append(url)
                return ok()
            case ("/usr/bin/tmutil", "addexclusion", "-p", path):
                preferences = self.domains.setdefault(TIME_MACHINE, {})
                preferences.setdefault("SkipPaths", []).append(path)
                return ok()
            case ("/usr/sbin/scutil", "--get", name):
                if name not in self.names:
                    return CommandResult(argv, 1, f"{name}: not set\n", "")
                return ok(f"{self.names[name]}\n")
            case ("/usr/sbin/scutil", "--set", name, value):
                self.names[name] = value
                return ok()
            case (
                ("/usr/bin/killall", _)
                | ("/sbin/shutdown", "-r", "now")
                | (base.ACTIVATE_SETTINGS, "-u")
            ):
                return ok()
        return failure

    def _defaults(
        self, argv: tuple[str, ...], arguments: list[str], domains: dict[str, dict]
    ) -> CommandResult:
        """Answer `defaults export`, `write` and `delete` from `domains`."""

        def ok(output: str = "") -> CommandResult:
            return CommandResult(argv, 0, output, "")

        failure = CommandResult(argv, 1, "", "")
        match arguments:
            case ["export", domain, "-"]:
                stored = domains.get(self._domain(domain), {})
                return ok(plistlib.dumps(stored).decode("UTF-8"))
            case ["write", domain, key, "-dict-add", *value]:
                stored = domains.setdefault(self._domain(domain), {})
                if key in stored and not isinstance(stored[key], dict):
                    return failure
                if not self.ignore_writes:
                    merged = {**stored.get(key, {}), **parse_dict_add(value)}
                    # Like `defaults`, keep a value that equals the new one,
                    # whatever the type of each number in it.
                    if key not in stored or stored[key] != merged:
                        stored[key] = merged
                return ok()
            case ["write", domain, key, *value]:
                if self.ignore_writes:
                    return ok()
                stored = domains.setdefault(self._domain(domain), {})
                new = parse_typed(value)
                if key not in stored or stored[key] != new:
                    stored[key] = new
                return ok()
            case ["delete", domain, key]:
                domains.get(self._domain(domain), {}).pop(key, None)
                return ok()
        return failure

    def _place_crx(
        self,
        folder: str,
        extension: str,
        version: str,
        crx: bytes,
        account: str | None,
    ) -> None:
        """Write a CRX and the file that points Helium to it, as both installs do."""
        self.folders.add(folder)
        self.blobs[f"{folder}/{extension}.crx"] = crx
        pointer = {"external_crx": f"{extension}.crx", "external_version": version}
        self.files[f"{folder}/{extension}.json"] = FakeFile(
            json.dumps(pointer) + "\n", owner=account or self.user, group="staff"
        )

    def _write_helium(
        self, profile: str, extension: str, settings: dict[str, Any]
    ) -> CommandResult:
        """Do what the DevTools session of a change does.

        It installs the extension that the folder names, or loads the uBlock Origin
        of the bundle, then sets its switches, its storage and its lists.
        """
        argv = ("python3", "-I", "-", profile, extension)
        state = self.helium.setdefault(extension, {})
        if extension == chromium.UBLOCK:
            state["version"] = (self.ublock_bundle or {}).get("version")
        else:
            pointer = self.files.get(
                f"{profile}/External Extensions/{extension}.json", FakeFile()
            )
            if pointer.content is None:
                return CommandResult(argv, 1, "", "No such extension found.")
            state["version"] = json.loads(pointer.content)["external_version"]
        for key in ("enabled", "incognito", "pinned"):
            if key in settings:
                state[key] = settings[key]
        if "storage" in settings:
            state.setdefault("storage", {}).update(settings["storage"])
        if "ublock" in settings:
            state["selected"] = list(settings["ublock"])
        return CommandResult(argv, 0, "", "")

    def _paths(self, argv: tuple[str, ...], input: str | None) -> CommandResult | None:
        """Answer the commands of the link, line and sweep records."""

        def ok(output: str = "") -> CommandResult:
            return CommandResult(argv, 0, output, "")

        match argv:
            case ("/bin/sh", "-c", script, "inframac", folder, pattern) if (
                script == GLOB_SCRIPT
            ):
                names = sorted({*self.folders, *self.files})
                return ok(
                    "".join(
                        f"{path}\n"
                        for path in names
                        if posixpath.dirname(path) == folder
                        and fnmatchcase(posixpath.basename(path), pattern)
                    )
                )
            case ("/bin/sh", "-c", script, "inframac", _, path, target) if (
                script == LINK_SCRIPT
            ):
                self.links[path] = target
                return ok()
            case ("/bin/sh", "-c", script, "inframac", path, line) if (
                script == APPEND_SCRIPT
            ):
                entry = self.files.setdefault(path, FakeFile(content=""))
                text = entry.content or ""
                if text and not text.endswith("\n"):
                    text += "\n"
                entry.content = text + line + "\n"
                return ok()
            case ("/usr/bin/stat", "-f", "%HT", path):
                if path in self.links:
                    return ok("Symbolic Link\n")
                if path in self.files:
                    return ok(f"{self.files[path].kind}\n")
                if path in self.folders:
                    return ok("Directory\n")
                return CommandResult(argv, 1, "", "")
            case ("/usr/bin/readlink", path) if path in self.links:
                return ok(f"{self.links[path]}\n")
            case ("/usr/bin/find", "-P", root, "-xdev", "-mindepth", "1", *rest):
                return self._find(argv, root, list(rest))
            case ("/usr/sbin/system_profiler", "-json", "SPDisplaysDataType"):
                displays = [
                    {"spdisplays_connection_type": kind} if kind else {}
                    for kind in self.displays
                ]
                return ok(
                    json.dumps({"SPDisplaysDataType": [{"spdisplays_ndrvs": displays}]})
                )
        return None

    def _find(self, argv: tuple[str, ...], root: str, rest: list[str]) -> CommandResult:
        """Answer the `find` of a sweep record: its walk, its tests and its action."""
        if root not in self.folders:
            return CommandResult(
                argv, 1, "", f"find: {root}: No such file or directory\n"
            )
        depth = 99
        if rest[:1] == ["-maxdepth"]:
            depth = int(rest[1])
            del rest[:2]
        keep: list[str] = []
        if rest[:1] == ["("]:
            end = rest.index(")")
            keep = [rest[i + 1] for i in range(end) if rest[i] == "-name"]
            assert rest[end + 1 : end + 3] == ["-prune", "-o"]
            del rest[: end + 3]
        folders = rest[:2] == ["-type", "d"]
        assert folders or rest[:3] == ["!", "-type", "d"]
        del rest[: 2 if folders else 3]
        assert rest[0] == "-name"
        name = rest[1]
        del rest[:2]
        if folders:
            assert rest[0] == "-prune"
            del rest[:1]
        age = None
        if rest[:1] == ["-mtime"]:
            age = int(rest[1].removeprefix("+"))
            del rest[:2]
        found: list[str] = []
        pruned: list[str] = []
        errors = ""
        for path in sorted(
            entry
            for entry in {*self.files, *self.folders}
            if entry.startswith(root + "/")
        ):
            level = path[len(root) + 1 :].count("/") + 1
            if level > depth or any(path.startswith(folder + "/") for folder in pruned):
                continue
            base = posixpath.basename(path)
            folder = path in self.folders
            old = age is None or self.ages.get(path, 0) > age
            if any(fnmatchcase(base, pattern) for pattern in keep):
                pruned.append(path)
                continue
            if folders and folder and fnmatchcase(base, name):
                pruned.append(path)
                if old:
                    found.append(path)
                continue
            if not folders and not folder and fnmatchcase(base, name) and old:
                found.append(path)
            # find opens a folder only above its maximum depth.
            if folder and path in self.refused and level < depth:
                errors += f"find: {path}: Operation not permitted\n"
                pruned.append(path)
        code = 1 if errors else 0
        match rest:
            case ["-print"]:
                output = "".join(f"{path}\n" for path in found)
                return CommandResult(argv, code, output, errors)
            case ["-exec", "/bin/rm", "-f", "--", "{}", "+"] if not folders:
                for path in found:
                    del self.files[path]
            case ["-exec", "/bin/rm", "-r", "-f", "-x", "--", "{}", "+"] if folders:
                for path in found:
                    for entry in [*self.files, *self.folders]:
                        if entry == path or entry.startswith(path + "/"):
                            self.files.pop(entry, None)
                            self.folders.discard(entry)
            case _:
                raise AssertionError(f"unexpected action {rest}")
        return CommandResult(argv, code, "", errors)

    def _operations(
        self, argv: tuple[str, ...], input: str | None, account: str | None
    ) -> CommandResult | None:
        """Answer the keychain, login item, JSON, ACL and checkout commands."""

        def ok(output: str = "") -> CommandResult:
            return CommandResult(argv, 0, output, "")

        match argv:
            case (
                "/usr/bin/plutil",
                "-extract",
                "currentProfile",
                "raw",
                "-o",
                "-",
                path,
            ) if path == LULU_PREFERENCES:
                if self.lulu_profile is None:
                    return CommandResult(argv, 1, "", "No value at that key path.\n")
                return ok(f"{self.lulu_profile}\n")
            case ("/usr/bin/base64", "-i", path) if path == LULU_RULES:
                if self.lulu_rules is None:
                    return CommandResult(argv, 1, "", f"base64: {path}: No such file\n")
                return ok(base64.b64encode(self.lulu_rules).decode() + "\n")
            case ("/usr/bin/codesign", "-dv", "--verbose=2", path):
                if path not in self.signatures:
                    return CommandResult(argv, 1, "", f"{path}: No such file\n")
                return CommandResult(argv, 0, "", self.signatures[path])
            case ("/bin/sh", "-c", script, "inframac", path) if (
                script == LULU_WRITE_SCRIPT and path == LULU_RULES
            ):
                self.lulu_rules = base64.b64decode(input or "")
                self.lulu_restarts += 1
                return ok()
            case ("/bin/sh", "-c", script, "inframac", service, account) if (
                script == DIGEST_SCRIPT
            ):
                secret = self.keychain.get((service, account))
                if secret is None:
                    return ok("absent\n")
                if self.keychain_locked:
                    return ok("error 36\n")
                return ok(f"{digest(secret)}  -\n")
            case ("/usr/bin/security", "-i"):
                words = shlex.split(input or "")
                assert words[:2] == ["add-generic-password", "-U"]
                options = dict(zip(words[2::2], words[3::2], strict=True))
                self.keychain[options["-s"], options["-a"]] = options["-w"]
                return ok()
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script, *_) if (
                script in {READ_SCRIPT, ADD_SCRIPT, DELETE_SCRIPT}
                and account is not None
            ):
                # Outside the session of the account, System Events gets nothing.
                refusal = "Error: Parameter is missing. (-1701)"
                return CommandResult(argv, 1, refusal, "")
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script) if (
                script == READ_SCRIPT
            ):
                if not self.automation:
                    return CommandResult(argv, 1, "Not authorized (-1743)", "")
                return ok(
                    json.dumps([
                        *(
                            [posixpath.basename(path)[:-4], path]
                            for path in self.login_items
                        ),
                        *([name, None] for name in self.pathless_login_items),
                    ])
                )
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script, app, _) if (
                script == ADD_SCRIPT
            ):
                self.login_items.append(app)
                return ok()
            case (
                "/usr/bin/osascript",
                "-l",
                "JavaScript",
                "-e",
                script,
                app,
                name,
            ) if script == DELETE_SCRIPT:
                self.login_items = [path for path in self.login_items if path != app]
                self.pathless_login_items = [
                    item for item in self.pathless_login_items if item != name
                ]
                return ok()
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script) if (
                script == CHARGING_READ_SCRIPT
            ):
                return ok(json.dumps(self._charging_answer()))
            case (
                "/usr/bin/osascript",
                "-l",
                "JavaScript",
                "-e",
                script,
                setting,
                value,
            ) if script == CHARGING_WRITE_SCRIPT:
                if setting == "limit":
                    self.charge_limit = int(value)
                else:
                    self.optimized_charging = value == "true"
                return ok()
            case ("/usr/bin/osascript", "-l", "JavaScript", "-e", script) if (
                script == SCREENS_SCRIPT
            ):
                return ok(json.dumps(self.screens))
            case (
                "/usr/bin/osascript",
                "-l",
                "JavaScript",
                "-e",
                script,
                screens,
                value,
            ) if script == AUTO_BRIGHTNESS_SCRIPT:
                for screen in self.screens:
                    if screen["sensor"] and screen["builtIn"] == (
                        screens == "built-in"
                    ):
                        screen["autoBrightness"] = value == "true"
                return ok()
            case ("/bin/test", "-f", path) if path.endswith(FAVORITE_SERVERS):
                if self.favorite_servers is None:
                    return CommandResult(argv, 1, "", "")
                return ok()
            case (favorite_servers.PLUTIL, "-convert", "xml1", "-o", "-", path) if (
                path.endswith(FAVORITE_SERVERS) and self.favorite_servers is not None
            ):
                return ok(favorite_servers_archive(self.favorite_servers))
            case (
                base.LAUNCHCTL,
                "asuser",
                _,
                base.SUDO,
                "-H",
                "-u",
                _,
                favorite_servers.XCRUN,
                "swift",
                "-",
                url,
            ) if input == favorite_servers.ADD_SCRIPT:
                self.favorite_servers = [*(self.favorite_servers or []), url]
                return ok()
            case ("/bin/sh", "-c", script, "inframac", _, _) if (
                script == favorite_servers.WAIT_SCRIPT
            ):
                return ok()
            case (safari_bookmarks.PLUTIL, "-convert", "xml1", "-o", "-", path) if (
                path.endswith("/Library/Safari/Bookmarks.plist")
            ):
                entry = self.files.get(path)
                if entry is None or entry.content is None:
                    return CommandResult(argv, 1, "", f"{path}: file does not exist\n")
                return ok(entry.content)
            case ("/usr/bin/stat", "-f", "%Lp", path) if path in self.files:
                return ok(f"{self.files[path].mode}\n")
            case ("/usr/bin/pgrep", "-x", name):
                found = name in self.running or any(
                    name in names for names in self.running_as.values()
                )
                return ok() if found else CommandResult(argv, 1, "", "")
            case ("/usr/bin/pgrep", "-x", "-u", user, name):
                found = name in self.running or name in self.running_as.get(user, set())
                return ok() if found else CommandResult(argv, 1, "", "")
            case ("/bin/ls", "-lde", path) if path in self.folders:
                entries = "".join(
                    f" {n}: group:everyone deny write\n"
                    for n in range(self.acls.get(path, 0))
                )
                return ok(f"drwxr-xr-x+ 2 alice staff 64 {path}\n{entries}")
            case ("/usr/bin/find", path, *rest) if "/bin/chmod" in rest:
                self.acls.pop(path, None)
                return ok()
            case ("/usr/bin/git", "-C", path, "status", "--porcelain") if (
                path in self.git_status
            ):
                return ok("".join(f"{line}\n" for line in self.git_status[path]))
        return None

    def _network(self, argv: tuple[str, ...]) -> CommandResult | None:
        """Answer `networksetup` from the list of services."""

        def ok(output: str = "") -> CommandResult:
            return CommandResult(argv, 0, output, "")

        by_name = {service["name"]: service for service in self.services}
        by_device = {service["device"]: service for service in self.services}
        match argv:
            case ("/usr/sbin/networksetup", "-listnetworkserviceorder"):
                return ok(
                    "An asterisk (*) denotes that a network service is disabled.\n"
                    + "".join(
                        f"({number if service.get('enabled', True) else '*'})"
                        f" {service['name']}\n"
                        f"(Hardware Port: {service['name']},"
                        f" Device: {service['device']})\n\n"
                        for number, service in enumerate(self.services, 1)
                    )
                )
            case (
                "/usr/sbin/networksetup",
                "-setnetworkserviceenabled",
                name,
                state,
            ) if name in by_name:
                by_name[name]["enabled"] = state == "on"
                return ok()
            case ("/usr/sbin/networksetup", "-getairportpower", device):
                power = by_device.get(device, {}).get("power")
                if power is None:
                    return CommandResult(
                        argv, 10, f"{device} is not a Wi-Fi interface.\n", ""
                    )
                return ok(f"Wi-Fi Power ({device}): {power}\n")
            case ("/usr/sbin/networksetup", "-setairportpower", device, state) if (
                by_device.get(device, {}).get("power") is not None
            ):
                by_device[device]["power"] = state.capitalize()
                return ok()
            case ("/usr/sbin/ipconfig", "getifaddr", device):
                address = by_device.get(device, {}).get("address")
                if address is None:
                    return CommandResult(argv, 1, "", "")
                return ok(f"{address}\n")
            case ("/usr/sbin/networksetup", "-listallhardwareports"):
                return ok(
                    "".join(
                        f"\nHardware Port: {service['name']}"
                        f"\nDevice: {service['device']}"
                        f"\nEthernet Address: {service['mac']}\n"
                        for service in self.services
                        if service["device"]
                    )
                )
            case ("/usr/sbin/networksetup", verb, name) if (
                verb.startswith("-get") and name in by_name
            ):
                values = by_name[name].get(verb.removeprefix("-get"), [])
                if not values:
                    return ok(f"There aren't any values set on {name}.\n")
                return ok("".join(f"{value}\n" for value in values))
            case ("/usr/sbin/networksetup", verb, name, *values) if (
                verb.startswith("-set") and name in by_name
            ):
                setting = verb.removeprefix("-set")
                if setting == "additionalroutes":
                    by_name[name][setting] = [
                        " ".join(values[i : i + 3]) for i in range(0, len(values), 3)
                    ]
                else:
                    by_name[name][setting] = [] if values == ["Empty"] else list(values)
                return ok()
            case ("/usr/sbin/networksetup", "-ordernetworkservices", *names):
                self.services = [by_name[name] for name in names]
                return ok()
        return None

    def _charging_answer(self) -> dict[str, dict[str, Any]]:
        """What the client of PowerUIAgent answers.

        A limit that is off answers status `0`, and the limit it held last.
        """
        if not self.charging_client:
            return {"limit": {"supported": None}, "optimized": {"supported": None}}
        limit: dict[str, Any] = {"supported": self.charge_limit is not None}
        if self.charge_limit is not None:
            off = self.charge_limit == 100
            limit |= {
                "status": 0 if off else 1,
                "percent": 80 if off else self.charge_limit,
            }
        optimized: dict[str, Any] = {"supported": self.optimized_charging is not None}
        if self.optimized_charging is not None:
            optimized["status"] = int(self.optimized_charging)
        return {"limit": limit, "optimized": optimized}

    @staticmethod
    def _domain(domain: str) -> str:
        """Domains of the global domain share one name, like `defaults` does."""
        return {"-g": "NSGlobalDomain"}.get(domain, domain)


def _restored(text: str) -> dict[str, list[str]]:
    """The packages of a restore file the engine sent."""
    return {
        manager: list(packages) for manager, packages in tomllib.loads(text).items()
    }
