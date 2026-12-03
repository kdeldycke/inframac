"""A machine that answers the commands of the engine from memory.

It keeps `defaults` domains, folders, files, services, power settings and
installed packages in dictionaries, so the tests of the engine run on any
platform, with no `defaults` and no SSH.
"""

from __future__ import annotations

import json
import plistlib
from dataclasses import dataclass, field

from inframatic.engine.facts import ACTIVE_ACCOUNTS_QUERY, MPM, TCC_DATABASE
from inframatic.ops.files import STAT_FORMAT, WRITE_SCRIPT
from inframatic.ops.packages import BREW, COMMAND_LINE_TOOLS_SCRIPT, HOMEBREW_SCRIPT
from inframatic.ops.remote_access import SERVICES
from inframatic.transport.base import CommandResult, Target, check_argv

PLIST_LABELS = {plist: label for label, plist in SERVICES.values()}


def parse_typed(arguments: list[str]) -> object:
    """The value that `defaults write` arguments set."""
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


@dataclass
class FakeFile:
    """A path of the fake machine."""

    content: str | None = None
    mode: str = "644"
    owner: str = "root"
    group: str = "wheel"
    kind: str = "Regular File"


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
    version: str = "27.2.1"
    console: str = "alice"
    domains: dict[str, dict] = field(default_factory=dict)
    folders: set[str] = field(default_factory=set)
    executables: set[str] = field(default_factory=lambda: {MPM})
    installed: dict[str, list[str]] = field(default_factory=dict)
    files: dict[str, FakeFile] = field(default_factory=dict)
    refuse_validation: bool = False
    disabled: dict[str, bool] = field(default_factory=dict)
    loaded: set[str] = field(default_factory=set)
    power: dict[str, dict[str, str]] = field(
        default_factory=lambda: {"AC Power": {"sleep": "1", "womp": "0"}}
    )
    remote: bool = False
    command_line_tools: bool = False
    formulae: set[str] = field(default_factory=set)
    homebrew_owner: str | None = None
    signed_in: set[str] = field(default_factory=set)
    """The types of the accounts the user signed in to, like iCloud's."""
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
        results = []
        for argv in commands:
            check_argv(argv)
            results.append(self._answer(tuple(argv), root, account, None))
        return results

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
        home = f"/Users/{account or self.user}"
        match argv:
            case ("/bin/sh", "-c", script, "inframatic") if (
                script == COMMAND_LINE_TOOLS_SCRIPT
            ):
                self.command_line_tools = True
                return ok()
            case ("/bin/sh", "-c", script, "inframatic", _, _, owner) if (
                script == HOMEBREW_SCRIPT
            ):
                self.executables.add(BREW)
                self.homebrew_owner = owner
                return ok()
            case ("/usr/bin/xcode-select", "-p"):
                if not self.command_line_tools:
                    return failure
                return ok("/Library/Developer/CommandLineTools\n")
            case (program, "list", "--formula", "-1") if program == BREW:
                return ok("".join(f"{name}\n" for name in sorted(self.formulae)))
            case (program, "install", "--formula", name) if program == BREW:
                self.formulae.add(name)
                if name == "meta-package-manager":
                    self.executables.add(MPM)
                return ok()
            case (
                "/bin/sh",
                "-c",
                script,
                "inframatic",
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
                    return failure
                return ok(f"{entry.kind}|{entry.mode}|{entry.owner}|{entry.group}\n")
            case ("/bin/cat", path):
                entry = self.files.get(path)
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
            case ("/bin/launchctl", "print-disabled", "system"):
                lines = [
                    f'\t\t"{label}" => {"disabled" if off else "enabled"}'
                    for label, off in self.disabled.items()
                ]
                return ok("disabled services = {\n" + "\n".join(lines) + "\n}\n")
            case ("/bin/launchctl", "print", service):
                return (
                    ok() if service.removeprefix("system/") in self.loaded else failure
                )
            case ("/bin/launchctl", "enable" | "disable" as verb, service):
                self.disabled[service.removeprefix("system/")] = verb == "disable"
                return ok()
            case ("/bin/launchctl", "bootstrap", "system", plist):
                self.loaded.add(PLIST_LABELS[plist])
                return ok()
            case ("/bin/launchctl", "bootout", service):
                self.loaded.discard(service.removeprefix("system/"))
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
            case ("/usr/bin/stat", "-f", "%Su", "/dev/console"):
                return ok(f"{self.console}\n")
            case ("/usr/bin/head", "-c", "1", path) if path == TCC_DATABASE:
                return ok()
            case ("/usr/bin/sqlite3", "-readonly", _, query) if (
                query == ACTIVE_ACCOUNTS_QUERY
            ):
                return ok("".join(f"{kind}\n" for kind in sorted(self.signed_in)))
            case ("/usr/bin/dscl", ".", "-read", user_path, "NFSHomeDirectory"):
                return ok(f"NFSHomeDirectory: /Users/{user_path.rsplit('/', 1)[-1]}\n")
            case ("/usr/bin/defaults", "export", domain, "-"):
                stored = self.domains.get(self._domain(domain, home), {})
                return ok(plistlib.dumps(stored).decode("UTF-8"))
            case ("/usr/bin/defaults", "write", domain, key, *value):
                if not self.ignore_writes:
                    self.domains.setdefault(self._domain(domain, home), {})[key] = (
                        parse_typed(list(value))
                    )
                return ok()
            case ("/usr/bin/defaults", "delete", domain, key):
                self.domains.get(self._domain(domain, home), {}).pop(key, None)
                return ok()
            case ("/bin/test", "-d", path):
                return ok() if path in self.folders else failure
            case ("/bin/test", "-x", path):
                return ok() if path in self.executables else failure
            case ("/bin/mkdir", "-p", path):
                self.folders.add(path)
                return ok()
            case ("/bin/sh", "-c", _, "inframatic", _, _, data, _):
                # The launch script of a container record.
                self.folders.update({
                    data,
                    f"{data}/Library",
                    f"{data}/Library/Preferences",
                })
                return ok()
            case ("/bin/sh", "-c", _, "inframatic", _, _):
                # The restore script of a packages record.
                for manager, packages in _restored(input or "").items():
                    self.installed.setdefault(manager, []).extend(packages)
                return ok()
            case ("/usr/bin/env", setting, path, *options) if (
                setting.startswith("PATH=/opt/homebrew/bin:")
                and path == MPM
                and options[-1] == "installed"
            ):
                return ok(
                    json.dumps({
                        manager: {"packages": [{"id": package} for package in packages]}
                        for manager, packages in self.installed.items()
                    })
                )
            case ("/usr/bin/killall", _) | ("/sbin/shutdown", "-r", "now"):
                return ok()
        return failure

    @staticmethod
    def _domain(domain: str, home: str) -> str:
        """Domains of the global domain share one name, like `defaults` does."""
        return {"-g": "NSGlobalDomain"}.get(domain, domain)


def _restored(text: str) -> dict[str, list[str]]:
    """The packages of a restore file the engine sent."""
    import tomllib  # noqa: PLC0415

    return {
        manager: list(packages) for manager, packages in tomllib.loads(text).items()
    }
