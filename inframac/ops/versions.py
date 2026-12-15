"""The versions of inframac and of the tools that it calls, for a bug report.

Most commands that the records call ship with macOS and print no version of
their own: the version and the build of macOS stand for them. {data}`TOOLS`
lists the others, each with the command that prints its version, and all of
them run in one round trip.

The report holds no name, no account and no address, so that it can go in a
public bug report. A command that fails shows its exit code, never its output,
which can name a path of an account.

`git` is left out: on a Mac without the Command Line Tools, it starts their
installer, and their version stands for it.
"""

from __future__ import annotations

import platform
import re
from importlib.metadata import PackageNotFoundError, requires, version
from typing import Final

from ..engine.facts import MPM
from .network import TAILSCALE
from .packages import BREW

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable

    from ..transport.base import CommandResult, Target


ABSENT: Final = "absent"
"""The version of a tool that the Mac lacks."""

NOT_FOUND: Final = 127
"""The exit code of the shell for a command that does not exist."""

CLT_PACKAGE: Final = "com.apple.pkg.CLTools_Executables"
"""The receipt of the Command Line Tools."""


def _macos(output: str) -> str:
    """`27.2.1 (26B8132)`, from the output of `sw_vers`."""
    fields = dict(re.findall(r"^(\w+):\s*(\S+)", output, flags=re.MULTILINE))
    return f"{fields.get('ProductVersion', '?')} ({fields.get('BuildVersion', '?')})"


def _after(prefix: str) -> Callable[[str], str]:
    """The first line that starts with `prefix`, without it."""

    def parse(output: str) -> str:
        for line in output.splitlines():
            if line.startswith(prefix):
                return line.removeprefix(prefix).strip()
        return output.strip().partition("\n")[0]

    return parse


TOOLS: Final[tuple[tuple[str, tuple[str, ...], Callable[[str], str]], ...]] = (
    ("macOS", ("/usr/bin/sw_vers",), _macos),
    ("Architecture", ("/usr/bin/uname", "-m"), _after("")),
    ("OpenSSH", ("/usr/bin/ssh", "-V"), _after("")),
    ("sudo", ("/usr/bin/sudo", "-V"), _after("Sudo version ")),
    (
        "Command Line Tools",
        ("/usr/sbin/pkgutil", f"--pkg-info={CLT_PACKAGE}"),
        _after("version: "),
    ),
    ("Homebrew", (BREW, "--version"), _after("Homebrew ")),
    ("mpm", (MPM, "--version"), _after("mpm, version ")),
    ("Tailscale", (TAILSCALE, "version"), _after("")),
)
"""Each tool, the command that prints its version, and the parser of its output."""


def _reading(result: CommandResult, parse: Callable[[str], str]) -> str:
    """The version that `result` prints, or why it prints none."""
    if result.timed_out:
        return "timed out"
    if result.returncode == NOT_FOUND or (
        not result.ok and "No receipt" in result.stdout
    ):
        return ABSENT
    if not result.ok:
        return f"exit code {result.returncode}"
    return parse(result.stdout) or "?"


def read(target: Target) -> dict[str, str]:
    """The version of each tool of {data}`TOOLS` on `target`, by its label."""
    results = target.run_batch([argv for _, argv, _ in TOOLS])
    return {
        label: _reading(result, parse)
        for (label, _, parse), result in zip(TOOLS, results, strict=True)
    }


def runtime(own_version: str) -> list[tuple[str, str]]:
    """The versions of inframac, Python and the dependencies of inframac.

    :param own_version: the version of inframac, as `--version` prints it.
    """
    rows: list[tuple[str, str]] = [
        ("inframac", own_version),
        ("Python", f"{platform.python_version()} ({platform.python_implementation()})"),
    ]
    for requirement in requires("inframac") or ():
        if "extra ==" in requirement:
            continue
        name = re.split(r"[\s<>=!~;\[(]", requirement, maxsplit=1)[0]
        try:
            rows.append((name, version(name)))
        except PackageNotFoundError:
            rows.append((name, ABSENT))
    return rows
