"""Tailnet records: the share of a machine with a guest, and the signature of
the guest's devices.

```{code-block} toml
[[tailscale-share]]
account = "bob"
login = "bob@example.com"
roles = ["server"]

[[tailnet-lock-node]]
account = "bob"
node-key = "nodekey:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
rotation-key = "tlpub:fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
roles = ["server"]
```

A `tailscale-share` record shares the machine with the tailnet login of a guest:
Tailscale emails a device invite to that address, and the guest accepts it in
a tailnet of their own. [A share](https://tailscale.com/kb/1084/sharing) gives
the guest that machine and nothing else, and the machine cannot open a
connection to the guest's devices. The record reads the invites of the machine
through the Tailscale API from the controller, with a personal API access token
that `token` names in the keychain of the controller. Make the token on the Keys
page of the admin console, then store it:

```shell-session
$ security add-generic-password -U -a "$USER" -s inframac-tailscale-api -w
```

The API creates no invite with a token of an OAuth client, since a share
belongs to a user, and a personal token expires after 90 days at most. Until
the guest accepts the invite, the record is blocked. An invite accepted by
another login than the record's is an error: anyone who holds the link of an
invite can accept it.

A `tailnet-lock-node` record signs one device of a guest from the controller,
with `tailscale lock sign`, when [Tailnet Lock](https://tailscale.com/kb/1226/tailnet-lock)
is on: a share out of a locked tailnet works only for the nodes it signed. The
guest reads both keys on their device, with `tailscale lock status --json`:
`NodeKey` is the node key, and `PublicKey` the rotation key, which signs the
next node keys of the device, so a new login of the device needs no new
signature. The record trusts the key that the guest gives, not the
coordination server: it signs the node once the machine lists it as locked out,
after the guest accepted the share, and it is blocked until then. A node that
the machine lists as signed, with a signature that lacks the rotation key of
the record, is signed again with that key.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..secrets import SecretReference
from .network import TAILSCALE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Mapping

    from ..engine.plan import Outcome, Scope


API: Final = "https://api.tailscale.com/api/v2"
"""The base URL of the Tailscale API."""

TOKEN: Final = "keychain:inframac-tailscale-api"
"""Where the personal API access token lives, in the keychain of the controller."""

CURL: Final = "/usr/bin/curl"

CONTROLLER_TAILSCALE: Final = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
"""The command of the Tailscale app on the controller, a signing node.

The installer package of the standalone app 1.106.3 installs `Tailscale.app`
alone, so no `tailscale` command reaches `PATH`. The script
`InstallTailscaleCLI.scpt`, in the resources of the app, writes
`/usr/local/bin/tailscale` with the rights of an administrator: a shell script
that runs this binary.
"""

LOGIN_RE: Final = re.compile(r"^[^\s@]+@[^\s@]+$")
"""A tailnet login that an invite can go to: an email address."""

NODE_KEY_RE: Final = re.compile(r"^nodekey:[0-9a-f]{64}$")

NO_ROTATION_KEY: Final = "tlpub:" + "0" * 64
"""The `WrappingPublicKey` of a signature made without a rotation key, as
`tailscale lock status --json` shows it."""

NOT_RUNNING: Final = (
    "tailscaled does not answer: apply the tailscale record first, then run again."
)
"""The note of a record that needs the Tailscale daemon of the machine."""

ROTATION_KEY_RE: Final = re.compile(r"^tlpub:[0-9a-f]{64}$")

REFUSED: Final = frozenset({401, 403})
"""The HTTP codes of a token that the API refuses: expired, revoked or not an
API access token."""


class TailnetError(LookupError):
    """A call to the Tailscale API that failed."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def fetch(method: str, path: str, token: str, body: Any = None) -> Any:
    """Call the Tailscale API, and return the JSON of its answer.

    :param path: the path under {data}`API`, like `/device/{id}/device-invites`.
    :raises TailnetError: on an HTTP error or a network failure.
    """
    data = None if body is None else json.dumps(body).encode("UTF-8")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        API + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode("UTF-8")
    except urllib.error.HTTPError as ex:
        detail = ex.read().decode("UTF-8", errors="replace").strip()[:200]
        msg = f"The Tailscale API answered {ex.code} to {method} {path}: {detail}"
        raise TailnetError(msg, ex.code) from None
    except (urllib.error.URLError, TimeoutError) as ex:
        msg = f"Cannot reach the Tailscale API: {getattr(ex, 'reason', ex)}"
        raise TailnetError(msg) from None
    return json.loads(text) if text.strip() else None


def token_note(reference: str) -> str:
    """How to make and store the API access token that `reference` names."""
    service = SecretReference.parse(reference).service
    return (
        "Make a personal API access token on the Keys page of the Tailscale admin"
        " console, then store it on the controller with"
        f' `security add-generic-password -U -a "$USER" -s {service} -w`.'
    )


def invite_login(invite: Mapping[str, Any]) -> str:
    """The login that accepted an invite, or an empty string."""
    return str((invite.get("acceptedBy") or {}).get("loginName") or "")


def _status(scope: Scope, *args: str) -> dict[str, Any] | None:
    """The JSON of a `tailscale` command on the machine, read once per run."""

    def read() -> dict[str, Any] | None:
        result = scope.target.run((TAILSCALE, *args, "--json"))
        try:
            value = json.loads(result.stdout) if result.ok else None
        except ValueError:
            value = None
        return value if isinstance(value, dict) else None

    return scope.facts.value(("tailscale", *args), read)


@dataclass(frozen=True, kw_only=True)
class TailscaleShareRecord(Record):
    """The machine, shared with the tailnet login of the owner of an account."""

    kind: ClassVar[str] = "tailscale-share"

    account: str
    """The account of the guest on the machine, which names the record."""

    login: str
    """The tailnet login of the guest: the email that the invite goes to."""

    token: str = TOKEN
    """The reference to the personal API access token, in the keychain of the
    controller."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not LOGIN_RE.match(self.login):
            msg = f"login {self.login!r} is not an email address."
            raise ValueError(msg)
        SecretReference.parse(self.token)

    def held_by_accounts(self, axes: Mapping[str, str]) -> bool:
        """The share belongs to the machine: the record names the account."""
        return False

    def names(self, account: str) -> bool:
        return self.account == account

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("tailscale-share", self.account)

    @property
    def id(self) -> str:
        return f"tailscale-share:{self.account}"

    def resolve(self, scope: Scope) -> Outcome:
        desired = f"shared with {self.login}"
        if scope.account is not None:
            return scope.outcome(
                self,
                Status.ERROR,
                note="A tailscale-share record names machine roles only.",
            )
        status = _status(scope, "status")
        node = (status or {}).get("Self") or {}
        if not node.get("ID"):
            return scope.outcome(
                self, Status.BLOCKED, desired=desired, note=NOT_RUNNING
            )
        try:
            token = SecretReference.parse(self.token).reveal()
        except LookupError as ex:
            return scope.outcome(
                self,
                Status.BLOCKED,
                desired=desired,
                note=f"{ex} {token_note(self.token)}",
            )
        path = f"/device/{node['ID']}/device-invites"
        try:
            invites = fetch("GET", path, token) or []
        except TailnetError as ex:
            if ex.status in REFUSED:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    desired=desired,
                    note=f"{ex} {token_note(self.token)}",
                )
            raise
        login = self.login.casefold()
        mine = [
            invite
            for invite in invites
            if str(invite.get("email") or "").casefold() == login
            or invite_login(invite).casefold() == login
        ]
        others = sorted({
            invite_login(invite)
            for invite in mine
            if invite.get("accepted") and invite_login(invite).casefold() != login
        })
        if others:
            return scope.outcome(
                self,
                Status.ERROR,
                current=f"accepted by {', '.join(others)}",
                desired=desired,
                note=f"The invite sent to {self.login} was accepted by"
                f" {', '.join(others)}: revoke it on the Machines page of the"
                " admin console.",
            )
        if any(invite.get("accepted") for invite in mine):
            return scope.outcome(
                self, Status.OK, current=f"accepted by {self.login}", desired=desired
            )
        if mine:
            sent = str(mine[0].get("lastEmailSentAt") or mine[0].get("created") or "")
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="invite sent",
                desired=desired,
                note=f"Tailscale emailed the invite to {self.login}"
                f"{' on ' + _day(sent) if sent else ''}: the guest accepts it"
                " from that email.",
            )
        body = json.dumps([{"email": self.login}])
        step = Step(
            (
                CURL,
                "--silent",
                "--show-error",
                "--fail-with-body",
                "--max-time",
                "60",
                "--config",
                "-",
                "--request",
                "POST",
                "--header",
                "Content-Type: application/json",
                "--data",
                body,
                API + path,
            ),
            input=f'header = "Authorization: Bearer {token}"\n',
            secrets=(token,),
            controller=True,
        )
        return scope.outcome(
            self, Status.CHANGE, current="not shared", desired=desired, steps=(step,)
        )


def _day(timestamp: str) -> str:
    """The date of an API timestamp, like `2026-12-21`."""
    try:
        return datetime.fromisoformat(timestamp).date().isoformat()
    except ValueError:
        return timestamp


@dataclass(frozen=True, kw_only=True)
class TailnetLockNodeRecord(Record):
    """A device of the owner of an account, signed for Tailnet Lock."""

    kind: ClassVar[str] = "tailnet-lock-node"

    account: str
    """The account of the guest on the machine, which names the record."""

    node_key: str
    """The node key of the device, like `nodekey:0123…`."""

    rotation_key: str | None = None
    """The tailnet-lock key of the device, like `tlpub:0123…`, which signs its
    next node keys."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not NODE_KEY_RE.match(self.node_key):
            msg = f"node-key {self.node_key!r} is not like nodekey:{'0' * 8}…"
            raise ValueError(msg)
        if self.rotation_key is not None and not ROTATION_KEY_RE.match(
            self.rotation_key
        ):
            msg = f"rotation-key {self.rotation_key!r} is not like tlpub:{'0' * 8}…"
            raise ValueError(msg)

    def held_by_accounts(self, axes: Mapping[str, str]) -> bool:
        """The signature belongs to the tailnet: the record names the account."""
        return False

    def names(self, account: str) -> bool:
        return self.account == account

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("tailnet-lock-node", self.node_key)

    @property
    def id(self) -> str:
        return f"tailnet-lock-node:{self.account}:{self.node_key[8:16]}"

    def resolve(self, scope: Scope) -> Outcome:
        if scope.account is not None:
            return scope.outcome(
                self,
                Status.ERROR,
                note="A tailnet-lock-node record names machine roles only.",
            )
        status = _status(scope, "lock", "status")
        if status is None:
            return scope.outcome(
                self, Status.BLOCKED, desired="signed", note=NOT_RUNNING
            )
        if not status.get("Enabled"):
            return scope.outcome(
                self,
                Status.SKIPPED,
                note="Tailnet Lock is off: the node needs no signature.",
            )
        visible = {
            peer.get("NodeKey"): peer for peer in status.get("VisiblePeers") or ()
        }
        filtered = {peer.get("NodeKey") for peer in status.get("FilteredPeers") or ()}
        current = "locked out"
        if self.node_key in visible:
            signature = visible[self.node_key].get("NodeKeySignature") or {}
            wraps = signature.get("WrappingPublicKey")
            if not self.rotation_key or wraps in (None, self.rotation_key):
                return scope.outcome(
                    self, Status.OK, current="signed", desired="signed"
                )
            current = (
                "signed without its rotation key"
                if wraps == NO_ROTATION_KEY
                else "signed with another rotation key"
            )
        elif self.node_key not in filtered:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="not seen",
                desired="signed",
                note=f"{scope.machine} lists no node with this key yet: once the"
                f" owner of {self.account} accepts the share, run again to sign it.",
            )
        argv = (
            CONTROLLER_TAILSCALE,
            "lock",
            "sign",
            self.node_key,
            *((self.rotation_key,) if self.rotation_key else ()),
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current,
            desired="signed",
            steps=(Step(argv, controller=True),),
        )
