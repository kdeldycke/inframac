"""Run commands on the controller itself."""

from __future__ import annotations

import logging
import subprocess

from click_extra import run_cli

from .base import CommandResult, Target

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence


class LocalTarget(Target):
    """The machine that runs inframatic.

    Each command goes through {func}`click_extra.run_cli`, which logs its command
    line with the secrets masked, streams its output to the log, and stops it on
    timeout.
    """

    def _execute(
        self,
        argv: Sequence[str],
        *,
        input: str | None,
        timeout: float | None,
        secrets: tuple[str, ...],
    ) -> CommandResult:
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


def _text(value: str | bytes | None) -> str:
    """The partial capture of a timed-out command, as text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("UTF-8", errors="replace")
    return value
