"""Run commands on a machine over the system `ssh`.

The transport calls `/usr/bin/ssh`, so the user's SSH configuration applies as
written: `HostKeyAlias`, `IdentitiesOnly`, `CanonicalizeHostname`, `Match exec`
and the `@revoked` lines of `known_hosts` included. The engine adds only what it
needs to run unattended: `BatchMode=yes`, and a control socket of its own.

```{note}
One master connection serves every command of a run. Each new connection to a
Secretive key is a signing request: at Protection Level Notify it shows a
notification, and at Require Authentication it waits for Touch ID. The engine
opens the masters one host at a time, since Secretive queues a second request
behind the first one's prompt.
```
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Final

from click_extra import format_cli_prompt, run_cli

from .base import CommandResult, Target, TransportError

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence


SSH: Final = "/usr/bin/ssh"
"""Apple's OpenSSH client. A Homebrew `ssh` earlier on the `PATH` is ignored."""

DEFAULT_CONTROL_DIR: Final = Path.home() / "Library" / "Caches" / "inframac" / "ssh"
"""Folder of the control sockets.

Each socket is named by `%C`, the hash of the connection, then by the ID of the
process, which keeps the path under the 104 bytes a Unix socket path may hold on
macOS. Two runs on the same machine at once each keep a master of their own: a
run that ends closes its master, and with it every command still running
through that master, which would fail with exit code 255.
"""

CONTROL_PERSIST: Final = "10m"
"""How long a master outlives its last command, in case a run dies before it
closes the master."""

OPEN_TIMEOUT: Final = 120.0
"""Seconds to wait for the master to authenticate: a Secretive key at Require
Authentication waits for Touch ID."""

RECONNECT_TIMEOUT: Final = 15
"""Seconds for a new connection to answer, when the engine tests one."""

TRANSPORT_EXIT_CODE: Final = 255
"""The exit code `ssh` uses for its own failures, like a refused connection."""

AGENT_REFUSAL_RE: Final = re.compile(
    r"^.*(?:agent refused operation|communication with agent failed).*$",
    re.MULTILINE,
)
"""A line of `ssh` that says the key agent of the controller signed nothing.

With a Secretive key at Require Authentication, a connection that nobody
approves with Touch ID fails with `sign_and_send_pubkey: signing failed for
ECDSA "{key}" from agent: agent refused operation`, then `Permission denied
(publickey).` The connection then stopped on the controller, before the machine
could accept or refuse the key."""


def agent_refusal(problem: str) -> str | None:
    """The line of `problem` that says the key agent refused to sign, if any.

    :param problem: what {meth}`SSHTarget.reconnect_problem` returned.
    """
    match = AGENT_REFUSAL_RE.search(problem)
    return match.group(0).strip() if match else None


class SSHTarget(Target):
    """A machine reached over SSH, by a `Host` alias of the user's SSH configuration."""

    remote = True

    def __init__(
        self,
        name: str,
        host: str,
        *,
        control_dir: Path = DEFAULT_CONTROL_DIR,
        timeout: float | None = None,
    ) -> None:
        """Name the target and the alias to reach it by.

        :param name: the name of the machine in the inventory.
        :param host: the `Host` alias, or the host name, that `ssh` connects to.
        :param control_dir: folder of the control socket.
        :param timeout: default timeout of each command, in seconds.
        """
        super().__init__(name, timeout=timeout)
        self.host = host
        self.control_dir = control_dir
        self.control_path = control_dir / f"%C-{os.getpid()}"

    def _options(self, master: str) -> list[str]:
        """The options of every `ssh` call, with `ControlMaster` set to `master`."""
        return [
            "-o",
            "BatchMode=yes",
            "-o",
            f"ControlMaster={master}",
            "-o",
            f"ControlPath={self.control_path}",
        ]

    def _control(self, operation: str) -> int:
        """Send a control command, like `check` or `exit`, to the master.

        :return: the exit code of `ssh`.
        """
        argv = [SSH, *self._options("no"), "-O", operation, "--", self.host]
        logging.debug(format_cli_prompt(argv))
        return subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=False,
        ).returncode

    def open(self) -> None:
        """Start the master connection, unless this process already started it.

        The master goes to the background once authenticated (`-f`). Its
        standard output and error point to a file, not to a pipe: a pipe that a
        background process keeps open would hold the caller until the master
        exits.

        :raises TransportError: when the master cannot connect or authenticate.
        """
        self.control_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self._control("check") == 0:
            logging.debug(f"{self.name}: reusing the master connection.")
            return
        argv = [
            SSH,
            *self._options("yes"),
            "-o",
            f"ControlPersist={CONTROL_PERSIST}",
            "-N",
            "-f",
            "--",
            self.host,
        ]
        logging.info(format_cli_prompt(argv))
        with tempfile.TemporaryFile(mode="w+", encoding="UTF-8") as errors:
            try:
                returncode = subprocess.run(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=errors,
                    timeout=OPEN_TIMEOUT,
                    check=False,
                ).returncode
            except subprocess.TimeoutExpired as ex:
                msg = f"{self.name}: no connection to {self.host} after {ex.timeout}s."
                raise TransportError(msg) from None
            errors.seek(0)
            message = errors.read().strip()
        if returncode != 0:
            msg = f"{self.name}: cannot connect to {self.host}: {message or returncode}"
            raise TransportError(msg)

    def close(self) -> None:
        """Stop the master connection."""
        self._control("exit")

    def reconnect_problem(self) -> str | None:
        """Open a connection of its own, past the master, and run `true`.

        :return: the error of `ssh`, or `None` when the connection works.
        """
        argv = [
            SSH,
            "-o",
            "BatchMode=yes",
            "-o",
            "ControlPath=none",
            "-o",
            f"ConnectTimeout={RECONNECT_TIMEOUT}",
            "-T",
            "--",
            self.host,
            "/usr/bin/true",
        ]
        logging.info(format_cli_prompt(argv))
        try:
            result = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="UTF-8",
                timeout=OPEN_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"no connection after {OPEN_TIMEOUT:.0f}s."
        if result.returncode == 0:
            return None
        return result.stderr.strip() or f"ssh exited with {result.returncode}."

    def _execute(
        self,
        argv: Sequence[str],
        *,
        input: str | None,
        timeout: float | None,
        secrets: tuple[str, ...],
    ) -> CommandResult:
        # The remote login shell parses the command as one string: each argument
        # is quoted, so it reaches the program as the single token it was.
        ssh_argv = [SSH, *self._options("no"), "-T", "--", self.host, shlex.join(argv)]
        try:
            completed = run_cli(
                ssh_argv,
                input=input,
                timeout=timeout,
                secrets=secrets,
                label=self.name,
                command_level=logging.DEBUG,
            )
        except subprocess.TimeoutExpired as ex:
            return CommandResult(tuple(argv), None, str(ex.output or ""), "")
        if completed.returncode == TRANSPORT_EXIT_CODE:
            msg = f"{self.name}: ssh failed: {(completed.stderr or '').strip()}"
            raise TransportError(msg)
        return CommandResult(
            tuple(argv), completed.returncode, completed.stdout, completed.stderr or ""
        )
