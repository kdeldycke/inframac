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

`uuid` is the `PayloadUUID` of the profile. A new version of a profile takes a
new one, so the record tells the version it names from another one that the Mac
holds. A profile toolkit of 2026 once gave two certificates of one profile the
same `PayloadIdentifier` and `PayloadUUID`. macOS then kept only the last one,
with no error. No test checked that claim.

macOS refuses the whole of a profile installed by hand when it holds a key that
only a device management server may set. In the device management reference of
macOS 27.0, such keys of the restrictions payload are
`allowSafariPrivateBrowsing`, `allowSafariHistoryClearing`,
`allowRosettaUsageAwareness`, `forceBypassScreenCaptureAlert` and
`allowedExternalIntelligenceWorkspaceIDs`.

A `com.apple.ManagedClient.preferences` payload sets the keys of each domain
under `Forced`, or under `Set-Once`, which the device management reference of
macOS 27.3 calls one-time settings. On macOS 27.3.1, `ManagedClient` and
`mdmclient` carry `Set-Once`. A report on macOS 10.11 says that two profiles
that manage the same domain can conflict, and keeps the managed keys of each
domain in one profile. A report of 2024 that names no version of macOS says
that two profiles that set different keys of one domain both apply: macOS
merges their keys in the managed preferences of the domain. That report puts
no key in both profiles. A profile toolkit of 2026 says that macOS does not
reliably merge two profiles of one payload type. No test checked it. A report
of 2022 sets the keys of an app in a payload whose `PayloadType` is the domain
of the app, outside `com.apple.ManagedClient.preferences`.

A report of 2026 for macOS 26 shows a `com.apple.ManagedClient.preferences`
payload whose domains sit right under the payload, outside `PayloadContent`,
`Forced` and `mcx_preference_settings`. It says that macOS installs such a
profile with no error, but writes nothing to `/Library/Managed Preferences`, so
none of its keys apply. Another report of 2026 for macOS 26 says that a payload
for the global domain takes `.GlobalPreferences` as its `PayloadType`. With
`com.apple.GlobalPreferences`, macOS writes
`/Library/Managed Preferences/com.apple.GlobalPreferences.plist`, which a read
of the global domain does not see. On macOS 27.3.1, `ManagedClient` carries
`mcx_preference_settings` and `.GlobalPreferences`. A compliance tool of 2026
says that the password policy and FileVault apply only from their own payloads:
as managed preferences of a `com.apple.ManagedClient.preferences` payload,
their settings do not apply.

A profile installed by hand that sets `PayloadRemovalDisallowed` to `true` asks
for an administrator before macOS removes it, the device management reference
of macOS 27.3 says. With a `com.apple.profileRemovalPassword` payload, macOS
asks for the `RemovalPassword` of that payload instead. A report on macOS 10.12
puts both in each of its profiles of the system. On macOS 27.3.1, `mdmclient`
carries both keys.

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

from ..engine.plan import Status
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


PROFILES: Final = "/usr/bin/profiles"

SHOW: Final = (PROFILES, "show", "-output", "stdout-xml")
"""List the profiles as a property list. Only root sees those of the system."""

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
        return scope.outcome(
            self,
            Status.BLOCKED,
            current="absent" if found is None else "another version",
            desired="installed",
            note=(
                f"Open {self.path}, then install it in System Settings > General >"
                " Device Management."
            ),
        )
