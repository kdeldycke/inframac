"""Profile records: a configuration profile of the system, installed by hand.

```{code-block} toml
[[profile]]
identifier = "org.example.orchard"
uuid = "5D3A6F1C-2B47-4E8A-9C0D-7E1F2A3B4C5D"
path = "/Library/Application Support/Orchard.mobileconfig"
roles = ["server"]
```

macOS installs a configuration profile only at the screen, in System Settings >
General > Device Management: the `profiles` command lists the profiles of the
system, but no longer installs one. So the record never changes the Mac. It
reads the profiles of the system as root, and stays blocked until someone opens
the profile at `path` and installs it. A `file` record puts the profile there.

The manual page of `profiles` of macOS 27.3.1 says that from macOS 11.0, with
version 8.0 of the tool, `profiles` cannot install a configuration profile. Its
binary carries the message
`profiles tool no longer supports installs.  Use System Settings Profiles to add configuration profiles.`
A setup script of 2018, tested through macOS 10.14, installs each profile of a
folder with `profiles -I -F {path}`, and removes all of them with
`profiles -D`. A report on macOS 10.14.5 got
`profiles install for file:'{path}' and user:'root' returned 1 (The operation couldn’t be completed. (InternalError error 1.))`
from `profiles -I -F` on a profile file of 0 bytes. On macOS 27.3.1, the help
of `profiles` gives `profiles remove -all` to remove all the profiles of an
account or of the device, with `-forced` to confirm each request. The binary
still carries the older usage text, where `-D` deletes the configuration
profiles as root.

On a laptop under macOS 27.3.1, root removed profiles over SSH with no dialog:
one of the system with `profiles remove -identifier {identifier}`, and one of an
account with `-user {account}` added, while that account had a session. For an
account with no session, the second command failed with
`returned 2 (UID: {uid} is not logged in)`. When an account that is an
administrator ran the first command for its own profile, macOS asked for its
password at the screen.

`sysadminctl -deleteUser` keeps the profiles of the account, which
`profiles list -all` still lists under its name. On that laptop,
`profiles sync -type configuration` removed them for each deleted account, and
printed `{n} profiles were removed for unknown users.`

`uuid` is the `PayloadUUID` of the profile. A new version of a profile takes a
new one, so the record tells the version it names from another one that the Mac
holds. Each payload of a profile takes a `PayloadIdentifier` and a `PayloadUUID`
of its own. On macOS 27.3.1, System Settings refused a profile with one UUID in
two payloads: `Invalid profile: The PayloadUUID “{uuid}” is used more than once
in the profile.` It refused one identifier in two payloads with the same words
for `PayloadIdentifier`. A profile toolkit of 2026 once gave two certificates of
one profile the same two values. It says that macOS kept only the last one, with
no error.

macOS refuses the whole of a profile installed by hand when it holds a key that
only a device management server may set. In the device management reference of
macOS 27.0, such keys of the restrictions payload are
`allowSafariPrivateBrowsing`, `allowSafariHistoryClearing`,
`allowRosettaUsageAwareness`, `forceBypassScreenCaptureAlert` and
`allowedExternalIntelligenceWorkspaceIDs`. On macOS 27.3.1, a profile with
`allowSafariPrivateBrowsing` failed with `The 'Restrictions' payload could not be
installed. One or more keys in the payload must be installed from a Mobile Device
Management server.`, and its payload of preferences did not apply either.

A `com.apple.ManagedClient.preferences` payload sets the keys of each domain
under `Forced`, or under `Set-Once`, which the device management reference of
macOS 27.3 calls one-time settings. On a laptop under macOS 27.3.1, with keys of
`com.apple.Safari`:

- macOS wrote the `Forced` keys to the folder of the account under
  `/Library/Managed Preferences`. Safari followed them in place of the values
  that the account stored, and went back to these once the profile was gone.
- macOS wrote the `Set-Once` keys to the container of Safari, over the stored
  values. The account could then change them, and its change was still there after
  its next login. The keys stayed once the profile was gone.
- A profile whose `PayloadScope` is `System` did both within seconds for each
  account with an open session. It did both for a new account at its first login,
  before Safari first ran.

Two profiles can set keys of one domain. On macOS 27.3.1, both applied: macOS
merged their keys in one file, and a key in both took the value of the profile
installed last. A report on macOS 10.11 says that two profiles that manage the
same domain can conflict, and keeps the managed keys of each domain in one
profile. A profile toolkit of 2026 says that macOS does not reliably merge two
profiles of one payload type.

The shape of a payload of preferences decides whether its keys apply. On macOS
27.3.1:

- Under a `com.apple.ManagedClient.preferences` payload, a domain outside
  `PayloadContent`, `Forced` and `mcx_preference_settings` had no effect, and the
  profile installed with no error.
- A payload whose `PayloadType` is a domain, with the keys right under it, applied
  them to that domain.
- For the global domain, that type is `.GlobalPreferences`. With
  `com.apple.GlobalPreferences`, macOS wrote `com.apple.GlobalPreferences.plist`,
  which a read of the global domain does not see.

A compliance tool of 2026 says that the password policy and FileVault apply only
from their own payloads: as managed preferences of a
`com.apple.ManagedClient.preferences` payload, their settings do not apply.

A profile installed by hand that sets `PayloadRemovalDisallowed` to `true` asks
for an administrator before macOS removes it, the device management reference
of macOS 27.3 says. With a `com.apple.profileRemovalPassword` payload, macOS
asks for the `RemovalPassword` of that payload instead. A report on macOS 10.12
puts both in each of its profiles of the system. On macOS 27.3.1, `mdmclient`
carries both keys.

While Lockdown Mode is on, a profile still opens, and Device Management lists
it under *Downloaded*. On macOS 27.3.1, its install then failed with the alert
`Lockdown Mode prevented the installation of this profile.` So a record whose
profile is missing names Lockdown Mode in its note while the `lockdown-mode`
check holds. A gate would not do: it would also block a profile that is
already installed.

A report of 2022 signs a profile on macOS with
`security cms -S -N '{certificate}' -i {profile} -o {signed profile}`, where
`-N` names a certificate of the keychain, with its private key. On macOS
27.3.1, the manual page of `security` says that `cms -S` creates a CMS signed
message, and that `-N` names the certificate that signs it. No test checked how
System Settings shows a signed profile.
"""

from __future__ import annotations

import plistlib
import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


PROFILES: Final = "/usr/bin/profiles"

SHOW: Final = (PROFILES, "show", "-output", "stdout-xml")
"""List the profiles as a property list. Only root sees those of the system."""

LOCKDOWN_MODE: Final = CHECKS["lockdown-mode"]

UUID_RE: Final = re.compile(
    r"^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$"
)


def installed_profiles(output: str) -> dict[str, str]:
    """The UUID of each profile of the system, by identifier.

    :param output: what `profiles show -output stdout-xml` prints to root.
        Output that is no property list, like a sentence, holds no profile.
    :raises ValueError: when the output is a property list that does not load.
    """
    if not output.lstrip().startswith("<"):
        return {}
    listing = plistlib.loads(output.encode())
    return {
        profile["ProfileIdentifier"]: profile.get("ProfileUUID", "")
        for profile in listing.get("_computerlevel", [])
    }


@dataclass(frozen=True, kw_only=True)
class ProfileRecord(Record):
    """A configuration profile of the system, installed by hand at the screen."""

    kind: ClassVar[str] = "profile"

    identifier: str
    """The `PayloadIdentifier` of the profile, like `org.example.orchard`."""

    uuid: str
    """The `PayloadUUID` of the profile, which changes with each version."""

    path: str
    """Where a `file` record puts the profile on the Mac, to open it from there."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not UUID_RE.match(self.uuid):
            msg = f"uuid {self.uuid!r} must be an uppercase UUID."
            raise ValueError(msg)
        if not self.path.startswith("/"):
            msg = f"path {self.path!r} must be absolute."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("profile", self.identifier)

    @property
    def id(self) -> str:
        return f"profile:{self.identifier}"

    def resolve(self, scope: Scope) -> Outcome:
        result = scope.facts.value(
            ("profiles",), lambda: scope.target.run(SHOW, root=True)
        )
        if not result.ok:
            return scope.outcome(
                self,
                Status.ERROR,
                note=f"profiles show failed: {result.stderr.strip()}",
            )
        try:
            installed = installed_profiles(result.stdout)
        except ValueError as ex:
            return scope.outcome(
                self, Status.ERROR, note=f"profiles show printed no list: {ex}"
            )
        found = installed.get(self.identifier)
        if found == self.uuid:
            return scope.outcome(
                self, Status.OK, current="installed", desired="installed"
            )
        note = (
            f"Open {self.path}, then install it in System Settings > General >"
            " Device Management."
        )
        if LOCKDOWN_MODE.test(scope):
            note = (
                "Lockdown Mode is on, and macOS installs no profile while it is:"
                f" turn it off first. {note}"
            )
        return scope.outcome(
            self,
            Status.BLOCKED,
            current="absent" if found is None else "another version",
            desired="installed",
            note=note,
        )
