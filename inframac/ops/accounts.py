"""Account records: the accounts of a machine file, on the machine.

```{code-block} toml
[[account]]
admin = false
root = true
roles = ["guest"]
```

An `account` record applies to each account of the machine file that holds one
of its roles. A missing account is created with `sysadminctl`, with the
password that the `password` of its machine file names in the keychain of the
controller, or that `apply --account` asks for, on stdin. `sysadminctl` then
gives it no secure token: the account cannot unlock FileVault at startup, nor
install macOS updates. `full-name` in the machine file sets the name that the
login window shows.

On macOS 27.2.1 with FileVault on, the one global account policy,
`com.apple.defaultpasswordpolicy.fde`, asks for a password of four characters or
more. `pwpolicy -getaccountpolicies` prints it, and
`pwpolicy -clearaccountpolicies` deletes the global policies.

`apply` creates the missing accounts first, then plans the other records again,
so the records of a new account apply in the same run, before its first login.
`check` reports them blocked until the account exists.

An account that exists keeps its kind: one that is an administrator where the
record wants a standard account, or the reverse, is blocked, for a change in
System Settings. No record deletes an account: `sudo sysadminctl -deleteUser
{name}` does, by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


DSCL: Final = "/usr/bin/dscl"

DSMEMBERUTIL: Final = "/usr/bin/dsmemberutil"

SYSADMINCTL: Final = "/usr/sbin/sysadminctl"

ADMIN_GROUP: Final = "admin"
"""The group of the administrators of a Mac."""

MEMBER: Final = "user is a member of the group"
"""What `dsmemberutil checkmembership` prints for a member."""

NOT_MEMBER: Final = "user is not a member of the group"
"""What `dsmemberutil checkmembership` prints for an account outside the group."""


@dataclass(frozen=True, kw_only=True)
class AccountRecord(Record):
    """An account of the machine file, of the kind its roles give."""

    kind: ClassVar[str] = "account"

    opens_scope: ClassVar[bool] = True

    admin: bool
    """Whether the account is an administrator of the machine."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.root:
            msg = "sysadminctl creates an account as root: add root = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("account",)

    @property
    def id(self) -> str:
        return f"account:{self.wanted}"

    @property
    def wanted(self) -> str:
        """The kind of account, for the report."""
        return "admin" if self.admin else "standard"

    def resolve(self, scope: Scope) -> Outcome:
        name = scope.account
        if name is None:
            return scope.outcome(
                self, Status.ERROR, note="An account record names account roles."
            )
        exists, membership = scope.target.run_batch([
            (DSCL, ".", "-read", f"/Users/{name}", "UniqueID"),
            (DSMEMBERUTIL, "checkmembership", "-U", name, "-G", ADMIN_GROUP),
        ])
        if exists.ok:
            if NOT_MEMBER in membership.stdout:
                current = "standard"
            elif MEMBER in membership.stdout:
                current = "admin"
            else:
                return scope.outcome(
                    self,
                    Status.ERROR,
                    note=f"dsmemberutil did not tell whether {name} is an"
                    f" administrator: {membership.stdout.strip()[:200]}",
                )
            if current == self.wanted:
                return scope.outcome(
                    self, Status.OK, current=current, desired=self.wanted
                )
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=current,
                desired=self.wanted,
                note=f"Make {name} a {self.wanted} account in System Settings >"
                " Users & Groups: a record never changes the kind of an account.",
            )
        entry = next(
            (
                account
                for account in (scope.inventory.accounts if scope.inventory else ())
                if account.name == name
            ),
            None,
        )
        if entry is None or entry.password is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=self.wanted,
                note=f"Name the password of {name} in its machine file, like"
                ' password = "keychain:SERVICE": the record creates the account'
                " with it.",
            )
        try:
            secret = entry.password.reveal()
        except LookupError as ex:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=self.wanted,
                note=str(ex),
            )
        # The other records of the account wait for it: see `plan.resolve()`.
        scope.facts.planned[("account", name)] = True
        argv = (
            SYSADMINCTL,
            "-addUser",
            name,
            "-fullName",
            entry.full_name or name,
            "-password",
            "-",
            *(("-admin",) if self.admin else ()),
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current="absent",
            desired=self.wanted,
            steps=(Step(argv, root=True, input=f"{secret}\n", secrets=(secret,)),),
        )
