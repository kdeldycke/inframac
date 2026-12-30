"""The contract every transport follows, and the checks every command passes.

A {class}`Target` runs an argv on one machine: as the account of the connection,
as root, or as another account. It never takes a shell string. A script or the
content of a file goes on stdin, so neither reaches a command line, where `ps`
and the logs would show it.

```{note}
Each argv starts with an absolute path under {data}`ALLOWED_PREFIXES`, which
{func}`check_argv` enforces. A target's `PATH` can put another binary first:
on a Mac with the uutils coreutils on its `PATH`, `chmod -N` fails and `mv`
prompts, and Homebrew's `tccutil` hides Apple's.
```
"""

from __future__ import annotations

import re
import shlex
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from secrets import token_hex
from typing import Final

from click_extra import mask_secrets

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from types import TracebackType
    from typing import Self


ACTIVATE_SETTINGS: Final = (
    "/System/Library/PrivateFrameworks/SystemAdministration.framework/Resources"
    "/activateSettings"
)
"""The program of macOS that gives the input settings of an account to the drivers
of the Mac: see {func}`inframac.engine.run.activate_settings`."""

ALLOWED_PREFIXES: Final = (
    "/bin/",
    "/opt/homebrew/bin/",
    "/sbin/",
    "/usr/bin/",
    "/usr/libexec/",
    "/usr/sbin/",
)
"""Folders the first element of an argv may come from.

The system folders, plus Homebrew's prefix on Apple silicon for `brew` and
`mpm`. A command from anywhere else, or named without its folder, is refused.
"""

ALLOWED_PROGRAMS: Final = frozenset({
    ACTIVATE_SETTINGS,
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
})
"""Programs outside {data}`ALLOWED_PREFIXES` that an argv may start with:
{data}`ACTIVATE_SETTINGS`, and the command of the Tailscale app, which signs nodes
on the controller."""

LAUNCHCTL: Final = "/bin/launchctl"
"""The `launchctl` of the system."""

SHELL: Final = "/bin/sh"
"""The shell that runs the scripts of the engine."""

SUDO: Final = "/usr/bin/sudo"
"""The `sudo` of the system, called with `-n` so that it fails instead of
prompting for a password. On the controller, the target asks for the password
before its first such call: see {func}`escalate`."""

SYSTEM_PATH: Final = "/usr/bin:/bin:/usr/sbin:/sbin"
"""The `PATH` each script of the engine sets first: the system folders alone."""


class UnsafeCommandError(ValueError):
    """An argv that the engine refuses to send."""


class TransportError(RuntimeError):
    """The transport could not reach the machine.

    A command that ran and failed is no transport error: its exit code says so.
    """


def check_argv(argv: Sequence[str]) -> None:
    """Refuse an argv that does not start with an allowed absolute path.

    :raises UnsafeCommandError: when `argv` is empty, or when its first element
        is not under one of the {data}`ALLOWED_PREFIXES`.
    """
    if not argv:
        msg = "Empty command."
        raise UnsafeCommandError(msg)
    program = argv[0]
    if program in ALLOWED_PROGRAMS:
        return
    if not program.startswith(ALLOWED_PREFIXES) or "/../" in program:
        msg = (
            f"{program!r} is not an absolute path under {', '.join(ALLOWED_PREFIXES)}."
        )
        raise UnsafeCommandError(msg)


def escalate(
    argv: Sequence[str], *, root: bool = False, account: str | None = None
) -> list[str]:
    """Wrap `argv` in `sudo` to run it as root, or as another account.

    `sudo` runs with `-n`, so a password prompt fails the command at once. A
    target reached over SSH needs a `sudo` rule with no password. On the
    controller, {class}`~inframac.transport.local.LocalTarget` asks for the
    password on the terminal before its first `sudo` command.

    A report says that `defaults`, run as another account while `HOME` still
    names the home folder of root, reads and writes neither the domain of that
    account nor the domain of root.

    :param root: run the command as root.
    :param account: run the command as this account, with its home folder as
        `HOME`. `None` keeps the account of the connection.
    :raises ValueError: when both `root` and `account` are set.
    """
    if root and account:
        msg = "A command runs either as root or as an account, not both."
        raise ValueError(msg)
    if root:
        return [SUDO, "-n", "--", *argv]
    if account:
        return [SUDO, "-n", "-u", account, "-H", "--", *argv]
    return list(argv)


def asuser(uid: int, account: str, argv: Sequence[str]) -> tuple[str, ...]:
    """The argv that runs `argv` as `account`, in the bootstrap of its user ID.

    `sudo -u` alone keeps the bootstrap of the caller, from which a command does
    not reach the services of another account, like its PlugInKit or its System
    Events. So `launchctl asuser` enters that bootstrap first. Only root can run
    the result.
    """
    return (LAUNCHCTL, "asuser", str(uid), SUDO, "-H", "-u", account, *argv)


@dataclass(frozen=True)
class CommandResult:
    """What a command left behind: its exit code and its captured output."""

    argv: tuple[str, ...]
    """The argv the target ran, `sudo` included."""

    returncode: int | None
    """The exit code, or `None` when the command timed out."""

    stdout: str
    """The captured standard output."""

    stderr: str
    """The captured standard error."""

    @property
    def ok(self) -> bool:
        """Whether the command exited with `0`."""
        return self.returncode == 0

    @property
    def timed_out(self) -> bool:
        """Whether the command outlived its timeout."""
        return self.returncode is None


class Target(ABC):
    """One machine that commands run on.

    Use it as a context manager: {meth}`open` runs before the first command and
    {meth}`close` after the last one. Both do nothing on the controller itself.
    """

    remote: bool = False
    """Whether a network connection carries the commands, which a change to the
    remote access of the machine can cut."""

    def __init__(self, name: str, *, timeout: float | None = None) -> None:
        """Name the target and set the default timeout of its commands.

        :param name: the name of the machine, which tags each log line of its
            commands.
        :param timeout: seconds before a command is stopped, unless the call
            gives its own. `None` waits forever.
        """
        self.name = name
        self.timeout = timeout

    # A transport that holds a connection overrides both: the others keep the
    # default, which does nothing.
    def open(self) -> None:  # noqa: B027
        """Get ready to run commands. Nothing to do by default."""

    def close(self) -> None:  # noqa: B027
        """Release what {meth}`open` took. Nothing to do by default."""

    def reconnect_problem(self) -> str | None:
        """Why a new connection to the target fails, or `None` when it works.

        A change to the remote access of a machine, like a hardening rule, can
        refuse new connections while the open one still works. Nothing to check
        on the controller itself.
        """
        return None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def run(
        self,
        argv: Sequence[str],
        *,
        root: bool = False,
        account: str | None = None,
        input: str | None = None,
        timeout: float | None = None,
        secrets: Iterable[str] = (),
    ) -> CommandResult:
        """Run `argv` on the target and return what it left behind.

        :param root: run as root, through `sudo -n`.
        :param account: run as this account, through `sudo -n -u`.
        :param input: text to write on the command's stdin. `None` gives it no
            stdin.
        :param timeout: seconds before the command is stopped. `None` takes the
            target's default.
        :param secrets: values to mask in the logged command line, the logged
            output and the output of the result, which the report can show.
        :raises UnsafeCommandError: when `argv` fails {func}`check_argv`.
        :raises TransportError: when the target cannot be reached.
        """
        check_argv(argv)
        hidden = tuple(secrets)
        result = self._execute(
            escalate(argv, root=root, account=account),
            input=input,
            timeout=self.timeout if timeout is None else timeout,
            secrets=hidden,
        )
        if not hidden:
            return result
        return replace(
            result,
            stdout=mask_secrets(result.stdout, hidden),
            stderr=mask_secrets(result.stderr, hidden),
        )

    def run_batch(
        self,
        commands: Sequence[Sequence[str]],
        *,
        root: bool = False,
        account: str | None = None,
        timeout: float | None = None,
    ) -> list[CommandResult]:
        """Run several argvs in one round trip, and return each one's result.

        The argvs become the lines of one script, sent on the stdin of
        {data}`SHELL`. Each line reads its stdin from `/dev/null`, since the rest
        of the script waits on the same stdin. After each line, the script
        prints a marker with the line's exit code, so each argv gets its own
        exit code and output. Standard error joins standard output.

        A command after one that killed the script gets no marker: its result
        carries `None` as exit code and no output. When the script runs no line,
        like when `sudo` refuses, the first command gets the failure of the
        script, and each command gets its standard error, which says why.

        :param root: run the whole script as root.
        :param account: run the whole script as this account.
        :param timeout: seconds before the whole script is stopped.
        """
        token = f"@@inframac-{token_hex(6)}"
        lines = [f"PATH={SYSTEM_PATH}; export PATH", "exec 2>&1"]
        if account:
            # The script starts in the folder of the connection, which another
            # account may not read, like a home folder at mode 700. Each command
            # would then print the `getcwd` error of the shell into its output.
            lines.insert(0, "cd / || exit 1")
        for index, argv in enumerate(commands):
            check_argv(argv)
            lines.extend((
                f"{shlex.join(argv)} </dev/null",
                f"printf '\\n{token} %s %s\\n' {index} \"$?\"",
            ))
        result = self.run(
            [SHELL, "-s"],
            root=root,
            account=account,
            input="\n".join(lines) + "\n",
            timeout=timeout,
        )
        pieces = re.split(rf"\n{re.escape(token)} (\d+) (\d+)\n", result.stdout)
        codes: dict[int, tuple[int, str]] = {}
        # The split alternates output, index and exit code: the output of a
        # command comes before its marker.
        for position in range(1, len(pieces) - 1, 3):
            index, code = int(pieces[position]), int(pieces[position + 1])
            codes[index] = (code, pieces[position - 1])
        results = []
        for index, argv in enumerate(commands):
            if index in codes:
                returncode, output = codes[index]
                results.append(CommandResult(tuple(argv), returncode, output, ""))
            else:
                results.append(CommandResult(tuple(argv), None, "", ""))
        if not codes and not result.ok:
            # The script never ran a line: sudo refused, or the shell failed. The
            # other commands keep `None`, so that no record reads the exit code
            # of sudo as its own, like a `1` that means a missing key.
            results = [replace(command, stderr=result.stderr) for command in results]
            results[0] = CommandResult(
                tuple(commands[0]), result.returncode, result.stdout, result.stderr
            )
        return results

    @abstractmethod
    def _execute(
        self,
        argv: Sequence[str],
        *,
        input: str | None,
        timeout: float | None,
        secrets: tuple[str, ...],
    ) -> CommandResult:
        """Run an argv that already passed the checks and the escalation."""
