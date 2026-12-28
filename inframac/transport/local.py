"""Run commands on the controller itself."""

from __future__ import annotations

import logging
import subprocess
import sys

from click_extra import run_cli

from .base import SUDO, CommandResult, Target

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence


class LocalTarget(Target):
    """The machine that runs inframac.

    Each command goes through {func}`click_extra.run_cli`, which logs its command
    line with the secrets masked, streams its output to the log, and stops it on
    timeout.
    """

    _sudo_asked: bool = False
    """Whether this target already asked for the `sudo` password."""

    def _execute(
        self,
        argv: Sequence[str],
        *,
        input: str | None,
        timeout: float | None,
        secrets: tuple[str, ...],
    ) -> CommandResult:
        if tuple(argv[:2]) == (SUDO, "-n"):
            self._ask_sudo_password()
        try:
            completed = run_cli(
                argv,
                input=input,
                timeout=timeout,
                secrets=secrets,
                label=self.name,
                command_level=logging.DEBUG,
            )
        except subprocess.TimeoutExpired as ex:
            return CommandResult(tuple(argv), None, _text(ex.output), _text(ex.stderr))
        return CommandResult(
            tuple(argv), completed.returncode, completed.stdout, completed.stderr or ""
        )

    def _ask_sudo_password(self) -> None:
        """Ask for the `sudo` password on the terminal before the first `sudo` command.

        {func}`~inframac.transport.base.escalate` calls `sudo -n`, which fails
        instead of prompting: without a cached password, each root read of a plan
        fails on its own. A run without a terminal, like one that a LaunchAgent
        starts, asks nothing, and its `sudo` commands fail as before.

        `-v` goes without `-E`: on macOS 27.3.1, the synopsis of `-v` in the
        manual page of `sudo` lists no `-E`. Reports on macOS 11 and 13 say that
        `sudo -E -v` asked for no password, and a hardening tool of 2026 says that
        `sudo` rejects the pair with its usage text and the exit code 1.
        """
        if self._sudo_asked:
            return
        self._sudo_asked = True
        cached = subprocess.run(
            [SUDO, "-n", "/usr/bin/true"], check=False, capture_output=True
        )
        if cached.returncode == 0 or not sys.stdin.isatty():
            return
        subprocess.run([SUDO, "-v"], check=False)


def _text(value: str | bytes | None) -> str:
    """The partial capture of a timed-out command, as text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("UTF-8", errors="replace")
    return value
