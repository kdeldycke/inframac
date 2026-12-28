"""Secrets: references to the stores of the controller, never their values.

The inventory names a secret by a reference. `keychain:{service}` is the generic
password of `{service}` in the login keychain of the controller, and
`keychain:{service}/{account}` also matches the account of the item.

A value never goes into an argv, a log line or a file of a repository. For an
SSH password, {func}`askpass_program` writes a program that `ssh` runs to read
the password from the keychain itself, so the value does not pass through
inframac at all. The first read can show a dialog of the keychain on the
controller, which asks to let `security` use the item.

`apply --account` takes the password of an account that the Mac lacks from a
hidden prompt instead, as a {class}`TypedSecret` that lives in memory for one
run.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator


SECURITY: Final = "/usr/bin/security"
"""The keychain tool of the system."""

REFERENCE_RE: Final = re.compile(
    r"^keychain:(?P<service>[A-Za-z0-9_.@+-]+)(?:/(?P<account>[A-Za-z0-9_.@+-]+))?$"
)
"""A reference to a generic password of the login keychain."""

PRINT_PASSWORD: Final = """\
line=$(printf '%s\\n' "$out" | /usr/bin/sed -n 's/^password: //p')
case $line in
0x*) hex=${line%%" "*}; printf '%s' "${hex#0x}" | /usr/bin/xxd -r -p ;;
*) line=${line#\\"}; printf '%s' "${line%\\"}" ;;
esac
echo
"""
"""Print the password of `$out`, the standard error of `find-generic-password -g`,
and a newline: see {data}`LOOKUP_SCRIPT`."""

LOOKUP_SCRIPT: Final = (
    """\
out=$("$0" find-generic-password "$@" -g 2>&1 >/dev/null) || exit
"""
    + PRINT_PASSWORD
)
"""Print the generic password that its arguments find, and a newline: `$0` is
`security`.

On macOS 27.3.1, `security find-generic-password -w` prints a password as hex
once it holds a byte outside printable ASCII, like an accented letter, a tab or
a newline, whatever the locale. It prints `deadbeef` as is, so its output
alone cannot tell the two forms apart. With `-g`, the `password:` line on
standard error starts with `0x` and the hex for the first form, and holds the
quoted text alone for the second. The script decodes the hex with `xxd -r -p`,
and exits with the code of `security`, like 44 for a missing item."""


@dataclass(frozen=True)
class SecretReference:
    """Where a secret lives."""

    service: str
    """The service of the keychain item."""

    account: str | None = None
    """The account of the keychain item, when several items share a service."""

    @classmethod
    def parse(cls, text: str) -> SecretReference:
        """Read a reference, like `keychain:lab-admin`.

        :raises ValueError: on a reference to an unknown store, or a malformed
            one.
        """
        match = REFERENCE_RE.match(text)
        if match is None:
            msg = (
                f"secret reference {text!r} is not keychain:SERVICE or"
                " keychain:SERVICE/ACCOUNT."
            )
            raise ValueError(msg)
        return cls(match["service"], match["account"])

    def lookup_argv(self) -> list[str]:
        """The command that prints the secret, through {data}`LOOKUP_SCRIPT`."""
        argv = ["/bin/sh", "-c", LOOKUP_SCRIPT, SECURITY, "-s", self.service]
        if self.account:
            argv.extend(("-a", self.account))
        return argv

    def reveal(self) -> str:
        """Read the secret from the keychain of the controller.

        The value goes to no log: the caller passes it to a command as a
        secret, which masks it. It is read as bytes: the text mode of
        `subprocess` would turn a carriage return into a newline.

        :raises LookupError: when the keychain holds no such item.
        """
        result = subprocess.run(self.lookup_argv(), capture_output=True, check=False)
        if result.returncode:
            msg = f"The keychain of the controller holds no {self}: add it there."
            raise LookupError(msg)
        return result.stdout.decode("UTF-8").removesuffix("\n")

    def __str__(self) -> str:
        suffix = f"/{self.account}" if self.account else ""
        return f"keychain:{self.service}{suffix}"


@dataclass(frozen=True)
class TypedSecret:
    """The password of a new account, typed at a hidden prompt of `apply`."""

    account: str
    """The account that the password is for."""

    value: str | None = field(default=None, repr=False)
    """The password. `None` in a run that asks for none, like `check`."""

    def reveal(self) -> str:
        """The password.

        :raises LookupError: in a run that asked for no password.
        """
        if self.value is None:
            msg = f"apply asks for the password of {self.account}, then creates it."
            raise LookupError(msg)
        return self.value

    def __str__(self) -> str:
        return f"the password typed for {self.account}"


@contextmanager
def askpass_program(reference: SecretReference) -> Generator[Path]:
    """A program for `SSH_ASKPASS` that prints the secret of `reference`.

    It lives in a temporary folder that only the user of the controller can
    read, and holds the lookup command, not the secret.
    """
    with tempfile.TemporaryDirectory(prefix="inframac-askpass-") as folder:
        program = Path(folder) / "askpass"
        program.write_text(
            f"#!/bin/sh\nexec {shlex.join(reference.lookup_argv())}\n",
            encoding="UTF-8",
        )
        program.chmod(0o700)
        yield program
