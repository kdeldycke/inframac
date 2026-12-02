"""Packages records: a package file of mpm, installed on the machine.

```{code-block} toml
[[packages]]
file = "base.toml"
roles = ["base"]
```

`file` names a file of `inframatic/data/packages/`, in the format that
`mpm snapshot` writes. The fact is the output of `mpm installed`, for the
managers the file names. The change runs `mpm restore` on the packages the
machine lacks, with a cooldown on their release age: a package version must be
older than `period` to install. brew and cask cannot enforce a cooldown: the
`best-effort` policy installs their packages without it.

The restore runs with a configuration file of its own, so the configuration of
mpm on the machine does not change what a role installs.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS, MPM
from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


RESTORE_SCRIPT: Final = """\
set -e
dir=$(/usr/bin/mktemp -d -t inframatic)
trap '/bin/rm -rf "$dir"' EXIT
/bin/cat > "$dir/packages.toml"
printf '[mpm.cooldown]\\nperiod = "%s"\\npolicy = "%s"\\n' "$1" "$2" > "$dir/mpm.toml"
""" + (
    f'{MPM} --config "$dir/mpm.toml" --no-progress --no-color'
    ' --verbosity INFO restore "$dir/packages.toml"\n'
)
"""Restore the package file read from stdin, with a cooldown. Arguments: the
cooldown period and the cooldown policy."""

RESTORE_TIMEOUT: Final = 3600.0
"""Seconds before a restore is stopped: some casks download gigabytes."""

POLICIES: Final = frozenset({"best-effort", "enforce", "off"})
"""The cooldown policies of mpm."""


def package_file(name: str) -> dict[str, dict[str, str]]:
    """The packages of a bundled package file, by manager.

    :raises LookupError: when no such file is bundled, or it does not parse.
    """
    resource = files("inframatic") / "data" / "packages" / name
    try:
        document = tomllib.loads(resource.read_text(encoding="UTF-8"))
    except (FileNotFoundError, tomllib.TOMLDecodeError) as ex:
        msg = f"Package file {name}: {ex}"
        raise LookupError(msg) from None
    return {
        manager: {str(package): str(version) for package, version in packages.items()}
        for manager, packages in document.items()
        if isinstance(packages, dict)
    }


def restore_file(packages: dict[str, dict[str, str]]) -> str:
    """A package file of mpm holding `packages`."""
    lines = []
    for manager, versions in packages.items():
        lines.append(f"[{manager}]")
        lines.extend(
            f"{json.dumps(package)} = {json.dumps(version)}"
            for package, version in sorted(versions.items())
        )
        lines.append("")
    return "\n".join(lines)


@dataclass(frozen=True, kw_only=True)
class PackagesRecord(Record):
    """A package file of mpm, installed on the machine."""

    kind: ClassVar[str] = "packages"

    file: str
    """The name of a file in `inframatic/data/packages/`."""

    period: str = "1 week"
    """The minimum release age of a package version, as mpm reads a duration."""

    policy: str = "best-effort"
    """What mpm does with a manager that cannot enforce the cooldown."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.policy not in POLICIES:
            msg = f"policy must be one of {', '.join(sorted(POLICIES))}."
            raise ValueError(msg)
        if any(character in self.period for character in '"\\\n'):
            msg = "period holds a quote, a backslash or a new line."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("packages", self.file)

    @property
    def id(self) -> str:
        return f"packages:{self.file}"

    def _installed(self, scope: Scope, managers: list[str]) -> dict[str, set[str]]:
        """The installed packages of `managers`, by manager."""

        def read() -> dict[str, set[str]]:
            result = scope.target.run([
                MPM,
                "--no-progress",
                "--no-color",
                "--no-summary",
                "--table-format",
                "json",
                *(f"--{manager}" for manager in managers),
                "installed",
            ])
            if not result.ok:
                msg = f"mpm installed failed: {result.stderr.strip()[-300:]}"
                raise LookupError(msg)
            document = json.loads(result.stdout or "{}")
            return {
                manager: {package["id"] for package in details.get("packages", ())}
                for manager, details in document.items()
            }

        return scope.facts.value(("packages", scope.account, tuple(managers)), read)

    def resolve(self, scope: Scope) -> Outcome:
        gate = CHECKS["mpm"]
        if gate.test(scope) is not True:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{gate.name}: {gate.manual_step}"
            )
        wanted = package_file(self.file)
        installed = self._installed(scope, sorted(wanted))
        missing = {
            manager: {
                package: version
                for package, version in packages.items()
                if package not in installed.get(manager, set())
                and package not in scope.facts.planned.get(("package", manager), set())
            }
            for manager, packages in wanted.items()
        }
        missing = {
            manager: packages for manager, packages in missing.items() if packages
        }
        total = sum(len(packages) for packages in wanted.values())
        if not missing:
            return scope.outcome(
                self,
                Status.OK,
                current=f"{total} installed",
                desired=f"{total} installed",
            )
        for manager, packages in missing.items():
            scope.facts.planned.setdefault(("package", manager), set()).update(packages)
        names = ", ".join(
            f"{package} ({manager})"
            for manager, packages in missing.items()
            for package in sorted(packages)
        )
        step = Step(
            ("/bin/sh", "-c", RESTORE_SCRIPT, "inframatic", self.period, self.policy),
            input=restore_file(missing),
            timeout=RESTORE_TIMEOUT,
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=f"{total - sum(len(p) for p in missing.values())} installed",
            desired=f"install {names}",
            steps=(step,),
        )
