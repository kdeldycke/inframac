"""A machine that answers the commands of the engine from memory.

It keeps `defaults` domains, folders and installed packages in dictionaries, so
the tests of the engine run on any platform, with no `defaults` and no SSH.
"""

from __future__ import annotations

import json
import plistlib
from dataclasses import dataclass, field

from inframatic.engine.facts import MPM, TCC_DATABASE
from inframatic.transport.base import CommandResult, Target, check_argv


def parse_typed(arguments: list[str]) -> object:
    """The value that `defaults write` arguments set."""
    if len(arguments) == 1:
        document = f'<plist version="1.0">{arguments[0]}</plist>'
        return plistlib.loads(document.encode("UTF-8"))
    flag, text = arguments
    return {
        "-bool": lambda: text == "true",
        "-int": lambda: int(text),
        "-float": lambda: float(text),
        "-string": lambda: text,
    }[flag]()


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
            case (path, *options) if path == MPM and options[-1] == "installed":
                return ok(
                    json.dumps({
                        manager: {"packages": [{"id": package} for package in packages]}
                        for manager, packages in self.installed.items()
                    })
                )
            case ("/usr/bin/killall", _):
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
