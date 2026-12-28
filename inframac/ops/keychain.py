"""Keychain records: a generic password in the login keychain of an account.

```{code-block} toml
[[keychain]]
service = "org.example.weather"
password = "keychain:weather-api"
roles = ["owner"]
```

The password comes from the keychain of the controller, through a secret
reference like the inventory's. It reaches the machine on the stdin of
`security -i`, never in an argv, and the log and the report show it masked.
The prompt of `security add-generic-password -w` would keep only the first 128
characters of it. The check compares SHA-256 digests, so the password never
comes back from the machine either.

On macOS 27.3.1, the manual page of `security` says that the app that creates
an item reads it with no warning, and that `-T ""` removes that access. The
check reads the password through `/usr/bin/security`, which wrote it. A setup
script of 2026 adds its items with `-T ""`, so that each later read asks the
person, `security` included. A screenshot of 2016 shows the dialog of such a
read: it names `security` and the item, and offers *Always Allow*, *Deny* and
*Allow*.

Another setup script of December 2026 says that an item that a program signed
with a self-signed certificate creates trusts that build only: the partition
list of the item names the code hash of the program. So
`security find-generic-password -w` shows a dialog for the password of such an
item, where it prints an item that `security` created, and a new build of the
program gets a refusal too. The script says that the data protection keychain
needs entitlements that such a program cannot have, so it uses the deprecated
`SecKeychain` calls of the file-based keychain. Over SSH, it says, an update of
such an item fails with `errSecAuthFailed`, as the login keychain is locked. No
test checked these claims.

On macOS 27.3.1, `security -i` reads one command per line: a quoted value ends
at a newline, and the rest of the value runs as the next command, which fails
with `security: unknown command`. The item then holds the text before the
newline, and `security -i` exits with 1. So the record reports an error for a
password that holds a newline, and writes nothing. An accented letter, a tab, a
carriage return or an emoji reaches the item unchanged.

`security find-generic-password -w` prints a password as hex once it holds a
byte outside printable ASCII: see {data}`inframac.secrets.LOOKUP_SCRIPT`.
`DIGEST_SCRIPT` hashes what it prints, so {func}`digest` hashes the same form.

On macOS 27.3.1, `security find-generic-password` exits with 44 for a missing
item, after `security: SecKeychainSearchCopyNext: The specified item could not
be found in the keychain.` on standard error. Over SSH, with the login keychain
of the account locked, it exits with 36 for an item that exists, and prints
nothing: a search without `-w` still lists the attributes of the item. A write
to that keychain then fails with `User interaction is not allowed.` and
`add-generic-password: returned -25308`. A setup script of 2026 reads 44 as a
missing item, and any other code as an error. So does `DIGEST_SCRIPT`, and
the record reports an error for any code but 44.

On macOS 27.3.1, `SecErrorMessages.loctable` of the Security framework holds
`The specified item could not be found in the keychain.` in each of its 44
localizations, 38 of them in another language than English. A setup engine of
December 2026 says that `security` prints this text in the language of the
Mac. No test checked that claim.

`security -i` exits with the status of its last command: 44 after such a
search, but 0 when a command that works follows it. A setup script of 2026 says
that `security -i` does not report a failed command reliably, and reads the
item back after each write. Each step of this record sends one command, so its
exit status is that of the write.

A report of 2026 says that, over SSH, `security export` of a private key fails
in `SecKeychainItemExport`, as user interaction is not allowed, even after
`security unlock-keychain` and `security set-key-partition-list`. Keychain
Access exported the key at the screen.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..secrets import SECURITY, SecretReference

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


DIGEST_SCRIPT: Final = """\
value=$(/usr/bin/security find-generic-password -s "$1" -a "$2" -w 2>/dev/null)
code=$?
if [ "$code" -eq 44 ]; then echo absent; exit 0; fi
if [ "$code" -ne 0 ]; then echo "error $code"; exit 0; fi
printf '%s\\n' "$value" | /usr/bin/shasum -a 256
"""
"""Print the SHA-256 digest of a password and its newline, `absent` for a
missing item, or `error {code}` for another exit code of `security`.

`printf` is a builtin of the shell, so the password stays out of every argv."""

LOCKED_CODE: Final = "36"
"""The exit code of `security` for a read that needs the keychain unlocked,
which it cannot ask for over SSH: `errSecInteractionNotAllowed`."""


def quote(text: str) -> str:
    """`text` as one argument of a command of `security -i`."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def printed(secret: str) -> str:
    """`secret` as `security find-generic-password -w` prints it: in hex once it
    holds a byte outside printable ASCII."""
    data = secret.encode("UTF-8")
    return secret if all(0x20 <= byte <= 0x7E for byte in data) else data.hex()


def digest(secret: str) -> str:
    """The SHA-256 digest that {data}`DIGEST_SCRIPT` prints for `secret`."""
    return hashlib.sha256((printed(secret) + "\n").encode("UTF-8")).hexdigest()


@dataclass(frozen=True, kw_only=True)
class KeychainRecord(Record):
    """A generic password in the login keychain of an account."""

    kind: ClassVar[str] = "keychain"

    service: str
    """The service of the item."""

    account: str | None = None
    """The account of the item. The account of the record by default."""

    password: str
    """The secret reference of the password on the controller, like
    `keychain:SERVICE` or `keychain:SERVICE/ACCOUNT`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        SecretReference.parse(self.password)
        if "\n" in self.service or (self.account and "\n" in self.account):
            msg = "service and account are one line each."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("keychain", self.service, self.account)

    @property
    def id(self) -> str:
        return f"keychain:{self.service}"

    def resolve(self, scope: Scope) -> Outcome:
        account = self.account or scope.account or scope.connection_account or ""
        key = ("keychain", scope.account, self.service, account)
        if scope.facts.planned.get(key):
            return scope.outcome(self, Status.OK, current="set", desired="set")
        try:
            secret = SecretReference.parse(self.password).reveal()
        except LookupError as ex:
            return scope.outcome(self, Status.ERROR, note=str(ex))
        if "\n" in secret:
            note = f"{self.password} holds a newline, where `security -i` cuts it."
            return scope.outcome(self, Status.ERROR, note=note)
        result = scope.target.run(
            ["/bin/sh", "-c", DIGEST_SCRIPT, "inframac", self.service, account],
            account=scope.run_as,
        )
        if not result.ok:
            output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
            return scope.outcome(
                self,
                Status.ERROR,
                note=f"The read of the item exited with {result.returncode}: {output}",
            )
        words = result.stdout.split()
        if words[:1] == ["error"]:
            code = words[1] if len(words) > 1 else "?"
            note = f"`security find-generic-password` exited with {code}."
            if code == LOCKED_CODE:
                note = f"The login keychain of {account} is locked: {note}"
            return scope.outcome(self, Status.ERROR, note=note)
        found = words[0] if words else ""
        if found == digest(secret):
            return scope.outcome(self, Status.OK, current="set", desired="set")
        scope.facts.planned[key] = True
        command = (
            f"add-generic-password -U -s {quote(self.service)} -a {quote(account)}"
            f" -w {quote(secret)}\n"
        )
        step = Step(
            (SECURITY, "-i"),
            account=scope.run_as,
            input=command,
            secrets=(secret,),
        )
        current = "absent" if found == "absent" else "differs"
        return scope.outcome(
            self, Status.CHANGE, current=current, desired="set", steps=(step,)
        )
