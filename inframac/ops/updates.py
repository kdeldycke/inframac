"""Updates by hand: list the pending updates of a machine, then install them.

The `server` role turns off the automatic download and install of macOS, of its
data files and of the apps. Its owner runs `inframac update` every week or month
instead, after a review of what is pending, which leaves time to assess the risk
and to plan the downtime, and holds each update back like a cooldown. The
Background Security Improvements of macOS stay on, as Apple gives them in no other
way before the next update: see `SplatEnabled` in
`inframac/data/records/app-store.toml`.

The service records of a server stop daemons that the updates need, like
`cloudd`, through which XProtect gets its data. A run starts those of
{data}`UPDATE_SERVICES` that are off, lists or installs the updates, then turns
them off again. An update that restarts the machine ends with the unlock of
FileVault over SSH, as `reboot` does, and the daemons go off once macOS runs.

softwareupdated keeps the updates of its last scan in `RecommendedUpdates` of
`/Library/Preferences/com.apple.SoftwareUpdate.plist`, which any account reads
with no request to Apple, on macOS 27.2.1. A report of 2026 for macOS 15 and
later reads the date of the last check from `LastSuccessfulDate` in that file,
and the name of each update from its `Display Name`, which can hold a no-break
space.

A deployment tool of 2026 reads each update from the keys `Product Key`,
`Identifier`, `Display Name` and `Display Version` of an item of
`RecommendedUpdates`. It reads `MobileSoftwareUpdate` at true as an update that
restarts the Mac, and says that from macOS 11, such an update does not download
to `/Library/Updates`. In its examples of 2024, from a Mac under macOS 13, the
product key of the update to 13.6.9 is `MSU_UPDATE_22G830_patch_13.6.9_minor`,
and that of the upgrade to 14.6.1 is `MSU_UPDATE_23G93_patch_14.6.1_major`. The
key of each update of macOS starts with `MSU_UPDATE_`, and that of an upgrade
to a new major version ends with `_major`. A report on macOS 12.0.1 shows the
key `MSU_UPDATE_21C52_patch_12.1`, with no such end. On a laptop under macOS
27.3.1, the keys of the updates to 27.2.1, 27.3 and 27.3.1 ended with `_minor`.
From macOS 26, the tool reads this file in place of `softwareupdate --list`:
see the notes of `com.apple.softwareupdated`.

In December 2026, a tracker of the updates of Apple gives two keys for each
build of an update, one with `_patch_` and one with `_full_`, like
`MSU_UPDATE_26C91_patch_27.3.1_minor` and `MSU_UPDATE_26C91_full_27.3.1_minor`.
It gives the same keys with `_major` for the upgrade from the major version
before, and keys that end with `_rsr` for a Background Security Improvement,
like `MSU_UPDATE_25D771280a_patch_26.3.1_rsr`. It says that these keys come from
what Apple does, not from a document of Apple.

Software Update refuses to install while the Mac waits to boot another snapshot
of its system volume: `A snapshot is currently set to boot that is not the
currently booted snapshot. Reboot to boot to the new snapshot to allow
installation to this volume.` A report from macOS 26.5 says that a restart
clears it, or else `sudo bless --mount / --last-sealed-snapshot --setBoot` and
a restart, after which `diskutil info /` reads `Sealed: Yes`.

On macOS 27.3.1, the manual page of `softwareupdate` says that `--restart` quits
the apps, logs out and restarts when the user who runs it is logged in, and
forces a restart, if one is needed, when that user is not. It gives `--force` as
an option of `--restart` alone, which then always forces the restart. A setup
script of 2022 runs `softwareupdate --all --force --install`, with no
`--restart`: no test checked what `--force` does there.

The same manual page says that each command but `--list` needs the
authentication of an administrator, and that an administrator gets a prompt for
the password when needed. A dotfiles repository of 2023 runs
`sudo softwareupdate -i -a`, and says, like its version of 2017, that it
installs the updates of the Mac App Store. The manual page calls
`softwareupdate` the system software update tool, and names no App Store.

A report on a laptop under macOS 26.7 says that `softwareupdate --list` listed
the upgrade to the next major version like any other update:
`* Label: macOS 27-26A428`, then
`Title: macOS 27, Version: 27, Size: 11728377KiB, Recommended: YES, Action: restart,`.
`softwareupdate -ia`, with no `sudo`, logged
`Non-interactive authorization succeeded`. It then started the download of that
upgrade, 26,464,573,437 bytes, and asked for no password. The download belongs
to `softwareupdated`: it went on after the command ended, until a cancel in
System Settings, which `/var/log/install.log` records as
`Canceling in-progress updates`. The same report says that Safari and the
Command Line Tools had updates at version 27.0 on macOS 26.7, so a version above
that of macOS does not mark an upgrade of macOS. {func}`install` runs
`softwareupdate --install --all`: no test checked whether it installs such an
upgrade.

A report on an Intel Mac under macOS 12.6.1, in December 2022, shows
`softwareupdate --list --all` list the upgrade `macOS Ventura 13.1-22C65` after
the update `macOS Monterey 12.6.2-21G320`. A download of the upgrade by its
label made macOS prepare it, and the next restart installed it, whatever its
reason. *Update Now* in the Software Update pane prepared the update to 12.6.2
instead. A report of October 2022 says that from macOS 12.3, Software Update
offers the upgrade to macOS 13 as a delta update, like a minor update, and that
a Mac enrolled in an MDM got that offer only 30 days after the release, once.

On macOS 27.3.1, the manual page of `softwareupdate` says that
`--fetch-full-installer` installs the newest recommended installer of macOS,
that `--full-installer-version` picks its version, and that `--launch-installer`
opens it once downloaded. A report of February 2022 on macOS 11.6 says that once
an installer of the next major version sits in `/Applications`, Software Update
stops offering the updates of macOS 11. A report of October 2022 says that once
such a download starts, the Software Update pane offers the full installer in
place of the delta update, and that only an administrator can run that
installer. A report of February 2023 shows the download stop on a disk with too
little space: `Scanning for 13.2 installer`, then
`Install failed with error: Your disk does not have enough free space`.

On macOS 27.3.1, the manual page of `softwareupdate` also lists
`--list-full-installers`, which lists the available installers of macOS. A
setup framework of 2016 to 2026 writes such an installer to a USB drive that a
Mac can start from. It runs `createinstallmedia`, from the `Contents/Resources`
folder of the installer app, as root, with `--volume`, `--downloadassets` and
`--nointeraction`. Up to the installer of macOS 10.13, it gave the path of the
app with `--applicationpath` in place of `--downloadassets`. Its readme of 2026
asks for a drive of 8 GB or more, formatted as Mac OS Extended (Journaled) with
a GUID Partition Map. It says that when the install from the drive fails,
recoveryOS installs again the last version of macOS that the Mac ran: on Apple
silicon, the power button opens recoveryOS at startup. It also says that a DNS
filter of the network, like Pi-hole, can keep the installer from finding an
internet connection, and turns the filter off for an upgrade: it names no host
and no error. No test checked these steps on macOS 27.

Reports from macOS 10.15.6 to 12.2 say that the scans and the downloads of
`softwareupdate` were not reliable. On macOS 12, four runs of
`softwareupdate --list --verbose --all` within a minute printed
`No new software available.`, then `macOS Monterey 12.2-21D49`, then
`No new software available.` twice. Another report on macOS 12 says that
`softwareupdate --list --no-scan`, right after a scan that listed
`macOS Monterey 12.4-21F79`, printed `No new software available.` A download
with `softwareupdate -da` could stop at a line like
`Downloading macOS Monterey 12.1` and never end: see the notes of
`com.apple.SoftwareUpdateNotificationManager`. The release notes of the fourth
beta of macOS 12.3 say
`Resolves an issue where software update scans may become unresponsive.` On
macOS 12, the size of an update read like `Size: 1892345K`, where macOS 26.7
wrote `KiB`. {func}`pending` runs `softwareupdate --list` with its scan, and
reads one run only.

A report of March 2021 on macOS 11 says that `softwareupdate --download --all`,
run with no `sudo`, also installed an update that needs apps to quit, like Pro
Video Formats. It printed `Attempting to quit apps:` with the bundle ID of each
app, then `Waiting for user to quit any relevant apps`, quit them, and then
forced a logout and a restart. A `man` page open in a terminal kept the restart
from happening. The release notes of the third beta of macOS 11.4 say
`Resolves an issue where softwareupdate -da would automatically install updates.`

A deployment tool of 2020 says that on Macs with a T2 chip under macOS 10.14
and 10.15, an install of a macOS update or a Security Update by
`softwareupdate` could hang, or leave the Mac in *Boot Recovery Utility* at its
next startup. The Software Update pane installed the same updates with no such
problem. A report on Apple silicon under macOS 11.1 says that each
`softwareupdate -da` or `softwareupdate -i {label}` that root ran asked for the
credentials of a user, in a prompt at the screen. A report on macOS 10.14.3
says that while a profile deferred the updates with
`ManagedDeferredInstallDelay` of `com.apple.SoftwareUpdate`, `softwareupdate`
still offered the update to 10.14.4, and its install failed.

A report on Apple silicon under macOS 12.0.1 shows `startosinstall`, the
installer of an upgrade, fail without the password of a volume owner:
`Error: failed to authorize for installation. Provide a password with --stdinpass or --passprompt.`,
then the exit code 7. `diskutil apfs listUsers / -plist` lists the users of the
volume in its `Users` array. On a laptop under macOS 27.3.1 with FileVault on,
it ran without root, and each item held `APFSCryptoUserUUID`,
`APFSCryptoUserType` and `VolumeOwner`: two items of the type
`LocalOpenDirectory`, whose `APFSCryptoUserUUID` is the `GeneratedUID` of a
local account, and one of the type `PersonalRecovery`, all three with
`VolumeOwner` true. A report says that on Apple silicon, this list holds the
local accounts with FileVault off too.

A script of 2018 erases a Mac under macOS 10.13 or later and installs macOS
again, from an installer of macOS 10.13.4 or later on an external disk. In an
administrator account, it runs the `startosinstall` of that installer with
`sudo`, `--agreetolicense`, `--nointeraction`, `--eraseinstall`,
`--newvolumename "Macintosh HD"`, and one `--installpackage {path}` for each
package to install after macOS. It says that the disk must stay connected until
the install ends. Its readme says that `createinstallmedia` takes none of these
options, so the disk is not a startup disk.

On macOS 27.3.1, `softwareupdate` keeps the lines of its standard output in a
buffer when that output is a pipe. In a test, `softwareupdate --list` wrote
`Software Update Tool` and `Finding available software` into a pipe only as it
exited, after `No new software available.` on standard error. With
`NSUnbufferedIO=YES` in its environment, it wrote these two lines at once, and
the third one as it exited, 19 seconds later. A setup tool of 2020 sets that
variable so that the lines of `softwareupdate` show while it runs. A technical
note of Apple, last revised in 2010, says that Foundation then writes the
standard output with no buffer. It adds that standard error has no buffer by
default. The shared cache of macOS 27.3.1 carries `NSUnbufferedIO` beside
`NSZombieEnabled`. {func}`install` sets no such variable, and runs
`softwareupdate` with no terminal.

On macOS 27.3.1, `softwareupdate --help` lists `--agree-to-license` among its
general options, as
`Agree to the software license agreement without user interaction.` Its manual
page names that option only with `--install-rosetta`, and the binary carries
the prompt `Type A and press return to agree` beside the messages of the
install of Rosetta 2. A setup tool of December 2026 runs
`softwareupdate -ia --agree-to-license`: no test checked what the option
changes for an install of updates.

A report of June 2022 on macOS 12 follows an install in the log, with
`log stream --style compact --predicate 'subsystem == "com.apple.SoftwareUpdateMacController" AND eventMessage CONTAINS[c] "reported progress"'`.
The lines of `softwareupdated` read like
`[SUMacControllerProgressManager] Reported progress (inter): phase:PREPARING_UPDATE stalled:NO portionComplete:0.985610 estimatedTimeRemaining:300.000000`,
then `(end): phase:PREPARED`, then `phase:COMPLETED`. Reports of 2022 and 2023
name the phases `DOWNLOADING`, `ACCEPTED`, `PREFLIGHT_WAKEUP`,
`PREFLIGHT_PREREQUISITE`, `PREFLIGHT_PERSONALIZE`, `PREFLIGHT_FDR_RECOVERY`,
`READY` and `PREPARED_COMMITTING_STASH` too. A scan logs
`Scan reported progress` the same way, with the phases `SOFTWARE_UPDATE` and
`BRIDGE_OS_SOFTWARE_UPDATE`, in a report on macOS 12.3.1. The shared cache of
macOS 27.3.1 carries `SUMacControllerProgressManager`. In the report of June
2022, `softwareupdate --download --all`, for an update that was already
downloaded, printed `Downloading macOS Monterey 12.4`, then
`Downloaded: macOS Monterey 12.4`, within seconds.

On macOS 27.3.1, `softwareupdate --help` gives two options for Apple silicon
only: `--user`, `Local username to authenticate as an owner.`, and
`--stdinpass`, `Password to authenticate as an owner.` Reports from macOS 14.4
to 15.4 show `softwareupdate --download {label}` print `Downloaded: {title}`,
then `Failed to authenticate`. A report of August 2024 on Apple silicon under
macOS 14.5 got these lines from a standard account that passed its own name to
`--user` and an empty password to `--stdinpass`. Under a passcode profile with
`maxFailedAttempts`, each such run counted as a failed login, and the account
locked at the limit. The maintainer of a deployment tool found that such a
download worked on macOS 14.5 until a command read the password policy with
`pwpolicy`, and that macOS 14.4.1 had no such failure. A report of September
2024 saw no more lockouts on macOS 14.7. That report reads the count of failed
logins with `dscl . readpl /Users/{name} accountPolicyData failedLoginCount`. On
macOS 27.3.1, an account read its own count that way without root:
`failedLoginCount: 0`. Reports of April 2025 say that the install of macOS 15.4
failed on some Macs with M1 and M3 chips, through `softwareupdate` and System
Settings alike, with `Failed to authenticate` after the download, and that macOS
15.4.1 installed.

`softwareupdate --download {label}` with a label that macOS no longer offers
printed `{label}: No such update`, then `No updates are available.`, in a report
of December 2022 on macOS 13.1. Reports of 2026 say that a label goes this way
once Apple replaces a minor update with a newer one. On Intel Macs under macOS
12.7.4 and 13.6.9, the output of `softwareupdate` started with a line like
`softwareupdate[7785:60530] XType: Using static font registry.` A report of
December 2026 shows the install of an update to macOS 27.3, prepared on macOS
27.2.1 with a download of 7 GB, stop with
`Not enough free disk space: a total of 17.48 GB is required.` The
`softwareupdate` of macOS 27.3.1 carries `%s: No such update` and
`Not enough free disk space: a total of %s is required.`

A report of March 2026 on macOS 26.3 says that while a profile deferred the
minor updates by 3 days, `softwareupdate --list` printed
`No new software available.`, and did not list the update to 26.3.1.
`/usr/libexec/mdmclient AvailableOSUpdates` listed each update with a
`DeferredUntil` date, beside keys like `Build`, `DownloadSize`,
`HumanReadableName` and `AllowsInstallLater`, in a report of October 2023 on
macOS 13.6. Reports on macOS 15.2 and 15.3 show the keys `IsCritical`,
`IsFirmwareUpdate`, `IsSecurityResponse`, `ProductKey`,
`RequiresBootstrapToken`, `RestartRequired` and `SupplementalBuildVersion` too.
A report of October 2025 on macOS 15.6.1 shows that it listed only the newest
update of each major version, 15.7.1 and 26.1, both deferred, while
`softwareupdate --list` offered 15.7, whose deferral had ended. A report of
November 2024 on macOS 15, under a profile that deferred the minor updates by 2
days, shows the `DeferredUntil` of the update to 15.1 move from November 1 to
November 3 over those 2 days. A report of August 2026 on a beta of macOS 27
shows `mdmclient AvailableOSUpdates` stop with
`[ERROR] Unrecognized command: AvailableOSUpdates`. On macOS 27.3.1, `mdmclient`
carries `Unrecognized command: %@`, and of the binaries that inframac scans,
only `dmd` and the shared cache carry `AvailableOSUpdates`. The device
management reference of macOS 27.3 says that macOS 27.0 removed that command of
device management: see the notes of `com.apple.softwareupdated`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from .filevault import Timeouts
from .launchd import service_is_running
from .remote_access import DISABLED_RE, DISABLED_WORDS, LAUNCHCTL

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..inventory import Machine
    from ..transport.base import CommandResult, Target


SOFTWAREUPDATE: Final = "/usr/sbin/softwareupdate"

XPROTECT: Final = "/usr/bin/xprotect"

UPDATE_SERVICES: Final = (
    "com.apple.cloudd",
    "com.apple.mobileassetd",
    "com.apple.nfcd",
)
"""The system daemons that the updates need, and that a server can have off:
XProtect gets its data through CloudKit, which the service records of a server
stop, and macOS its assets through `mobileassetd`, which they keep on.

On a laptop under macOS 27.2.1, an update of macOS also needed
`nfcd`, which the service records of a server stop. Without it, the update
service failed to look up `com.apple.nfcd.hwmanager`, and the update stopped
before its download with `SUMacControllerErrorPreflightPersonalizeFailed=7723`
and `failed to copy firmware identity`.

On macOS 27.2.1 with SIP off, `softwareupdate --list` lists an update of macOS
only while `mobileassetd` runs: with it stopped, the list held the Command Line
Tools and left out the pending macOS 27.3.1, with no error. `xprotect check`
fails with `XProtectUpdateError Code=11` while `cloudd` is stopped, and works
again with `cloudd` alone."""

INSTALL_TIMEOUT: Final = 4 * 3600.0
"""Seconds before an install stops: a macOS update downloads and prepares
gigabytes.

From macOS 27.0.1 to 27.2, Software Update also staged 170 optional assets after
the update itself and before the install, 13.7 GB with the models of Apple
Intelligence. A download that keeps retrying, like one blocked on a closed local
port, holds the staging for up to 7201 seconds of awake time, then the log says
`stageDownloadGroups timed out after 7201 Secs` and the update installs without the
asset. A report shows the download of the update to 27.2.1, 18.76 GiB, stopped at 25.66%
while a profile blocked the models, until the profile went away."""

RESTART_TIMEOUTS: Final = Timeouts(stop=900.0, locked=3600.0, running=1200.0)
"""The waits after an update that restarts the machine, which installs before
the `sshd` of the unlock answers."""

LABEL_RE: Final = re.compile(r"^\* Label: (?P<label>.+)$", re.MULTILINE)
"""An update in the output of `softwareupdate --list`.

A setup script of 2016 reads `No new software` in the output of
`softwareupdate -l` as the sign that no update waits. The binary of
`softwareupdate` of macOS 27.3.1 carries `No new software available.` On a
laptop under that version with no update to install, `softwareupdate --list`
printed that line on standard error, after `Software Update Tool` and
`Finding available software` on standard output, and exited with 0. A setup
script of 2021 joins the two streams to find that line, as the batch of
{func}`pending` does."""

DETAILS_RE: Final = re.compile(r"^\tTitle: (?P<details>.+)$", re.MULTILINE)
"""The line under the label of an update, with its title, version and action."""

XPROTECT_INSTALLED_RE: Final = re.compile(r"^Version: (\d+)", re.MULTILINE)
"""The installed version that `xprotect version` prints."""

XPROTECT_AVAILABLE_RE: Final = re.compile(r"version: (\d+)")
"""The version of the update that `xprotect check` offers."""


@dataclass(frozen=True)
class Update:
    """An update that a machine can install."""

    kind: str
    """`macOS` for what `softwareupdate` installs, or `XProtect`."""

    name: str
    """The label that `softwareupdate` takes, or `XProtect`."""

    version: str

    restart: bool
    """Whether the install restarts the machine."""


def parse_list(output: str) -> list[Update]:
    """The updates that `softwareupdate --list` printed."""
    updates = []
    labels = list(LABEL_RE.finditer(output))
    for index, match in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(output)
        details = DETAILS_RE.search(output, match.end(), end)
        fields = {}
        if details:
            for part in details["details"].split(","):
                key, _, value = part.strip().partition(": ")
                fields[key] = value
        updates.append(
            Update(
                "macOS",
                match["label"].strip(),
                fields.get("Version", ""),
                fields.get("Action") == "restart",
            )
        )
    return updates


def parse_xprotect(version: str, check: str) -> Update | None:
    """The XProtect update that `xprotect check` offers over the installed one."""
    installed = XPROTECT_INSTALLED_RE.search(version)
    available = XPROTECT_AVAILABLE_RE.search(check)
    if installed is None or available is None:
        return None
    if int(available.group(1)) <= int(installed.group(1)):
        return None
    return Update("XProtect", "XProtect", available.group(1), restart=False)


def asleep(target: Target) -> list[str]:
    """The daemons of {data}`UPDATE_SERVICES` that are off: disabled, not running."""
    disabled, *loaded = target.run_batch(
        [
            (LAUNCHCTL, "print-disabled", "system"),
            *((LAUNCHCTL, "print", f"system/{label}") for label in UPDATE_SERVICES),
        ],
        root=True,
    )
    overrides = {
        label: DISABLED_WORDS.get(word.lower())
        for label, word in DISABLED_RE.findall(disabled.stdout)
    }
    return [
        label
        for label, result in zip(UPDATE_SERVICES, loaded, strict=True)
        if overrides.get(label) and not service_is_running(result)
    ]


def wake(target: Target, labels: Sequence[str]) -> None:
    """Enable and load the daemons of `labels` for the run."""
    if labels:
        target.run_batch(
            [
                argv
                for label in labels
                for argv in (
                    (LAUNCHCTL, "enable", f"system/{label}"),
                    (
                        LAUNCHCTL,
                        "bootstrap",
                        "system",
                        f"/System/Library/LaunchDaemons/{label}.plist",
                    ),
                )
            ],
            root=True,
        )


def rest(target: Target, labels: Sequence[str]) -> None:
    """Disable and stop the daemons of `labels` again, as their records want."""
    if labels:
        target.run_batch(
            [
                argv
                for label in labels
                for argv in (
                    (LAUNCHCTL, "disable", f"system/{label}"),
                    (LAUNCHCTL, "bootout", f"system/{label}"),
                )
            ],
            root=True,
        )


def pending(target: Target) -> list[Update]:
    """The updates that the machine can install now, in one round trip.

    :raises LookupError: when `softwareupdate` cannot list them.
    """
    listing, version, check = target.run_batch(
        [
            (SOFTWAREUPDATE, "--list"),
            (XPROTECT, "version"),
            (XPROTECT, "check"),
        ],
        root=True,
    )
    if not listing.ok:
        msg = f"softwareupdate --list failed: {listing.stdout.strip()[-300:]}"
        raise LookupError(msg)
    updates = parse_list(listing.stdout)
    xprotect = parse_xprotect(version.stdout, check.stdout)
    return [*updates, xprotect] if xprotect else updates


def owner_password(machine: Machine, account: str) -> str:
    """The password of `account`, a volume owner, from the keychain of the controller.

    It comes from the account in the machine file, or else from its `unlock`
    table.

    :raises LookupError: when the machine file names no password, or the
        keychain holds none.
    """
    reference = next(
        (entry.password for entry in machine.accounts if entry.name == account),
        None,
    ) or (machine.unlock.password if machine.unlock else None)
    if reference is None:
        msg = (
            f"Name the password of {account} in the machine file: an update that"
            " restarts the Mac needs it."
        )
        raise LookupError(msg)
    return reference.reveal()


def install(
    target: Target, updates: Sequence[Update], account: str, password: str | None
) -> list[CommandResult]:
    """Install `updates`: XProtect first, then the rest with `softwareupdate`.

    An update that restarts the machine needs the password of a volume owner on
    Apple silicon, on the stdin of `softwareupdate`, and the machine restarts
    once the install ends.

    :raises ValueError: when an update restarts the machine and `password` is
        `None`.
    """
    results = []
    if any(update.kind == "XProtect" for update in updates):
        results.append(target.run((XPROTECT, "update"), root=True))
    macos = [update for update in updates if update.kind == "macOS"]
    if not macos:
        return results
    restarts = any(update.restart for update in macos)
    if restarts and password is None:
        msg = (
            f"Name the password of {account} in the machine file: an update that"
            " restarts the Mac needs it."
        )
        raise ValueError(msg)
    argv: tuple[str, ...] = (SOFTWAREUPDATE, "--install", "--all")
    if restarts:
        argv += ("--restart", "--user", account, "--stdinpass")
    results.append(
        target.run(
            argv,
            root=True,
            input=f"{password}\n" if restarts else None,
            timeout=INSTALL_TIMEOUT,
            secrets=(password,) if password else (),
        )
    )
    return results
