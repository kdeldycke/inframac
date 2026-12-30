# {octicon}`command-palette` CLI

## Commands

`check` changes no setting, so a scheduled drift run cannot change a machine, even with a wrong flag: with `--page`, it writes only the status page. `apply` and `check` take `--only PATTERN` and `--skip PATTERN`, globs on the record IDs, and `--role ROLE` to run part of the records.

Without an inventory, `--only` runs its records on this Mac. The Mac takes the machine roles that these records name, and the account that runs inframac takes their account roles. So one line checks a record, or sets it from a script, like a dotfile or a CI step:

```shell-session
$ inframac check --only service:com.apple.KeyboardAccessAgent
```

When records of one ID set the same thing for different roles, the run stops and names these roles. Keep the records of one role with `--role`, or choose the roles of this Mac with `--machine-role` and `--account`. The page of each record gives the options that its line needs.

`--machine-role ROLE` and `--account NAME=ROLE` describe this Mac to `apply` and `check` in place of an inventory, and run each record of these roles:

```shell-session
$ inframac apply --machine-role server --account alice=admin
```

`apply` asks for the password of each account that the Mac lacks, at a hidden prompt, then creates the account. The Mac keeps its names, which only a machine file sets.

Without HOST and without an inventory, `capture` and `learn` read this Mac, for the account that runs, and `capture` compares it with the records of every role. Their output names no machine and no account: it shows the home folder as `{home}`, the account as `{account}` and the names of the Mac as `{machine}`. So it can go in a public issue: see [Contributing](contributing.md#share-the-settings-of-a-mac).

```shell-session
$ inframac capture --domain com.apple.dock
```

A setup script of 2022 says that `defaults read` with no domain, which reads every domain, can make macOS ask the terminal for access to Calendar or Contacts. `learn` with no `--domain` exports each domain that `defaults domains` lists. On macOS 27.3.1, an account that had opened Calendar and Contacts ran it in Terminal, and macOS asked for no access.

macOS writes many keys of these domains by itself. So `learn` exports the domains twice, 3 seconds apart, before it asks for the change, and leaves out:

- each key that changed between these two exports,
- each key whose value differs only in dates,
- each key that macOS writes by itself, listed in `SELF_WRITTEN` of `inframac/ops/survey.py`.

It counts the keys that it leaves out on the standard error. It keeps each key that holds a choice of the person, like the input source in `AppleSelectedInputSources` or the position of a menu bar item in `NSStatusItem Preferred Position`.

On a laptop under macOS 27.3.1, four exports of 13 domains, 20 seconds apart, with no change of a setting, differed in three keys: `NSLinguisticDataAssetsRequestTime` of the global domain, a date, and `DisplayInUseState` and `displaysLastCursorLocation` of `com.apple.universalaccess`. A second run of these exports found no change.

The tests of a setup engine of 2026 found that on macOS 15, while nobody used the Mac, the daemons of macOS changed 53 domains of `~/Library/Preferences`: see [Services of macOS](services.md). On macOS 27.3.1, several of them hold a date or the build of macOS, not a setting. `com.apple.xpc.activity2` holds a date for each background activity: see [`com.apple.dasd`](services/com.apple.dasd.md). `com.apple.bluetoothuserd` holds `LastOSLaunchVersion`, and `com.apple.dataaccess.babysitter` holds `LastSystemVersion`, each a build. `com.apple.screencapture`, `com.apple.systemuiserver` and `com.apple.notificationcenterui` hold `last-analytics-stamp`, a date. The tests found that this key of `com.apple.screencapture` changed while nobody used the Mac.

On that laptop, `learn` with no change of a setting printed these keys:

- After a minute of pointer movement, with `--domain NSGlobalDomain --domain com.apple.universalaccess`: `DisplayInUseState`.
- After a switch of Space, a window of TextEdit opened and closed, and 5 minutes: 13 keys. They were two dates of `ContextStoreAgent`, `SKDUserDefaultsRoot` of `TokenBucketRateLimiter` and of `com.apple.spotlightknowledged.pipeline`, `ABMetaDataChangeCount` of `com.apple.AddressBook`, a count of `com.apple.DuetExpertCenter.AppPredictionExpert`, four keys of the cache of `com.apple.facetime.bag`, `SpacesDisplayConfiguration`, `displaysLastCursorLocation` and `ActivityBaseDates`.

`last-analytics-stamp` has the `float` type in the three domains that hold it: it counts the seconds from 2001-01-01, the reference date of Core Foundation. `LastHeartbeatDateString.daily` holds a time in ISO 8601 as a string, and `mod-count` of `com.apple.dock` holds a counter. So the rule on dates keeps them, and `learn` leaves them out by name. It leaves out each key of this table:

| Domain                     | Key                                         | Type on macOS 27.3.1 |
| :------------------------- | :------------------------------------------ | :------------------- |
| `NSGlobalDomain`           | `AKLastIDMSEnvironment`                     | `integer`            |
| `NSGlobalDomain`           | `AKLastLocale`                              | `string`             |
| `NSGlobalDomain`           | `NSLinguisticDataAssetsRequestLastInterval` | `float`              |
| `NSGlobalDomain`           | `NSLinguisticDataAssetsRequestTime`         | `date`               |
| `com.apple.Spotlight`      | `newFTECount`                               | not set              |
| `com.apple.Spotlight`      | `startTime`                                 | not set              |
| `com.apple.WindowManager`  | `LastHeartbeatDateString.daily`             | `string`             |
| `com.apple.controlcenter`  | `DarkModeControlLastReloadedTheme`          | `integer`            |
| `com.apple.controlcenter`  | `LastHeartbeatDateString.daily`             | `string`             |
| `com.apple.controlcenter`  | `LastPeriodicAnalyticsPostDate`             | `date`               |
| `com.apple.dock`           | `lastShowIndicatorTime`                     | not set              |
| `com.apple.dock`           | `mod-count`                                 | `integer`            |
| `com.apple.finder`         | `LastTrashState`                            | `boolean`            |
| `com.apple.finder`         | `PreferencesWindow.LastSelection`           | not set              |
| `com.apple.screencapture`  | `last-analytics-stamp`                      | `float`              |
| `com.apple.screencapture`  | `visual-intelligence-hint-count`            | not set              |
| `com.apple.systemuiserver` | `last-analytics-stamp`                      | `float`              |

A report of May 2021 says that the Dock raises `mod-count` at a move of one of its icons, even one that changes nothing that matters, at a write of a script that changes none of its items, and when an upgrade of macOS adds apps to the Dock. A Dock library of 2019 to 2024 reads `mod-count`, `recent-apps` and `trash-full`, and never writes them. On a laptop under macOS 27.3.1, after a change of the size of the Dock, a file put in the empty Trash and an app opened that the Dock did not hold, `learn --domain com.apple.dock` printed `mod-count`, `tilesize`, `trash-full`, and `persistent-apps` and `recent-apps` as data values. So `learn` also leaves out `recent-apps` and `trash-full`.

macOS also changes these keys by itself. `learn` leaves them out, but `AppleSelectedInputSources` and `NSStatusItem Preferred Position`, which hold choices:

| Domain                                                                    | Key                                                                      | On a laptop under macOS 27.3.1                                                                                                      |
| :------------------------------------------------------------------------ | :----------------------------------------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------- |
| `ContextStoreAgent`                                                       | each key                                                                 | 6 dates: see [`com.apple.ContextStoreAgent`](services/com.apple.ContextStoreAgent.md)                                               |
| `com.apple.xpc.activity2`                                                 | each key                                                                 | a date for each background activity: see [`com.apple.dasd`](services/com.apple.dasd.md)                                             |
| each name that starts with `com.apple.CloudSubscriptionFeatures.geoCache` | each key                                                                 | one domain, with 3 `data` keys: see [`com.apple.FeatureAccessAgent`](services/com.apple.FeatureAccessAgent.md)                      |
| any                                                                       | `ActivityBaseDates`                                                      | `dictionary`, in `com.apple.xpc.activity2` only                                                                                     |
| any                                                                       | `AppleSelectedInputSources`                                              | `array`, in `com.apple.HIToolbox` only: see [its record](records/menubar.md#defaults-com-apple-hitoolbox-appleselectedinputsources) |
| any                                                                       | `CloudKitAccountInfoCache`                                               | not set                                                                                                                             |
| any                                                                       | `AccountInfoValidationCounter`                                           | `integer`, in `com.apple.CloudKit` only                                                                                             |
| any                                                                       | `RTDefaultsSafetyCacheActiveSessionZoneCKSyncEngineMetadata`             | not set                                                                                                                             |
| any                                                                       | `RTDefaultsSafetyCacheActiveSessionZoneCKSyncEngineMetadataDate`         | not set                                                                                                                             |
| any                                                                       | each name that holds `_DKThrottledActivityLast_`                         | 15 dates, in `ContextStoreAgent` and `com.apple.knowledge-agent`                                                                    |
| `com.apple.controlcenter`                                                 | each name that starts with `NSStatusItem Preferred Position`             | not set, in any file of `~/Library/Preferences`: see [the menu bar records](records/menubar.md)                                     |
| `com.apple.DuetExpertCenter.MagicalMoments`                               | `lastPlayed`                                                             | `data`: see [`com.apple.duetexpertd`](services/com.apple.duetexpertd.md)                                                            |
| `com.apple.DuetExpertCenter.AppPredictionExpert`                          | each name that starts with `ATXUpdatePredictionsLoggerCountsDictionary-` | one `dictionary`                                                                                                                    |
| `com.apple.spaces`                                                        | `SpacesDisplayConfiguration`                                             | `dictionary`, the only key of the domain: see [the Dock records](records/dock.md)                                                   |
| `com.apple.dataaccess.babysitter`                                         | `RefreshingWaiters`                                                      | `dictionary`: see [`com.apple.dataaccess.dataaccessd`](services/com.apple.dataaccess.dataaccessd.md)                                |

A rule that takes a string as a date when the name of its key ends in `date` or holds `timestamp` matched one key on that laptop, `TreatmentStoreLastSynchronizationDate` of `com.apple.amsengagementd`, and missed `LastHeartbeatDateString.daily`.

The rule on `_DKThrottledActivityLast_` misses 6 more dates of `com.apple.knowledge-agent`, whose names have no underscore after `Last`: see [`com.apple.knowledge-agent`](services/com.apple.knowledge-agent.md). These are dates, so `learn` leaves them out too.

On that laptop, in use, two reads of the files of `~/Library/Preferences`, 30 minutes apart, found a change in two keys of the table, `ActivityBaseDates` and `SpacesDisplayConfiguration`. They also found a change in one key of each of 10 other domains of macOS, by type:

- `data`: a token of a change history, in four domains, like `CalContactsProviderHistoryToken` of `com.apple.calaccessd`;
- `date`: `OwnedDeviceLastPublishDate` of `com.apple.icloud.searchpartyuseragent`, and `next-checkIn-epoch` of `com.apple.NewDeviceOutreach`;
- `dictionary`: `SKDUserDefaultsRoot` of `com.apple.spotlightknowledged.pipeline` and of `TokenBucketRateLimiter`;
- `float`: `SELFIngestor` of `com.apple.appleintelligencereporting`;
- `integer`: `retryCount` of `diagnostics_agent`.

`learn` leaves out the dates, and each key that this list names.

A report of December 2025 lists more of what macOS 15.7.1 wrote in the background, on a new install. Its author found them with a tool that compares the output of `defaults read` each second. It names 86 whole domains of macOS, like `com.apple.madrid`, `com.apple.identityservicesd` and `com.apple.sharingd`, and keys of 23 other domains, like `FXRecentFolders` of `com.apple.finder`, `CacheTime` and `Date` of `com.apple.imessage.bag`, and `Offline Dictation Status` of `com.apple.assistant.support`. Three of these domains also hold settings that records set: `com.apple.controlcenter`, `com.apple.helpviewer` and `com.apple.WindowManager`. `learn` leaves out by name 3 of these domains and 5 of these keys.

```{todo}
On a test Mac with macOS 27.3 in use, run `learn` with no `--domain`, and press a key a day later with no change of a setting. Add to `SELF_WRITTEN` each key that it prints and that holds no choice.
```

### Scheduled drift runs

A `launchd` agent can run `check --table-format json` once a day. For the privacy controls of macOS, it is a new process: at its first run, macOS asks again for each permission that its records need. macOS gives each permission to the program that `launchd` starts, and each other job that starts the same program gets it too.

| Records                                                         | Permission                  |
| :-------------------------------------------------------------- | :-------------------------- |
| `login-item`                                                    | Automation of System Events |
| `container`, and the `defaults` records that name a `container` | Data of other apps          |
| All, when the inventory is in a folder that a cloud app syncs   | Files of that app           |
| The `defaults` records of a sandboxed app, like Safari          | Full disk access            |

To run without the first two, leave these records out: `--skip 'login-item:*' --skip 'container:*'`, plus `--skip 'defaults:{container}/*'` for each container that a `defaults` record names. Check them from your own terminal instead.

macOS hides the preferences of a sandboxed app from a process without full disk access, and asks nothing. So the records of such an app name the `full-disk-access` gate: a run without that access reports them ✋ blocked, not 🔄 change.

The check of that access opens the system TCC database, which the `privacy` records also read. The release notes of macOS 27 say that apps can no longer access that database directly, but a process with full disk access still opened it on macOS 27.3.1. For macOS 27.3, Apple also announced a grant of full disk access to some folders alone.

A Mac with `csrutil enable --without fs` does not enforce full disk access. On macOS 27.3.1, an SSH session whose responsible process had no grant, a second `sshd` that `launchd` started, read the TCC database and listed `~/Library/Safari` and `~/Library/Mail`. So the tests of this section need SIP on.

```{todo}
On a Mac with macOS 27.3 or later and SIP on, give the app that runs inframac, like Terminal, full disk access to some folders alone, then run `check`. If the TCC database opens there while the keys of a sandboxed app stay hidden, make the check read a file that only a full grant opens.
```

The `inframac` command that uv installs is a script. Reports on macOS 14, 15 and 26 say that TCC checks the interpreter of a script, and that a grant to the script does nothing. On macOS 27.3.1, the Python that uv 0.14.0 manages ran such a script as `bin/python3.13` in `~/.local/share/uv/python/cpython-3.13.18-macos-aarch64-none`, a folder named after its patch version. On that version, a Python of Homebrew or of the Command Line Tools ran a script in the program of its `Python.app`: see the docstring of `inframac/ops/privacy.py`. Reports say that a grant stops when an upgrade puts the program at a new path.

```{todo}
On a test Mac with macOS 27.3 and SIP on, run `check` from a LaunchAgent, and give full disk access to the Python that runs inframac. If the `full-disk-access` gate then passes, name that program in this section. Then install a newer patch version of that Python with uv, and write whether the gate still passes.
```

On macOS 27.3.1, TCC names the permission for the data of other apps `kTCCServiceSystemPolicyAppData`. Its request reads *would like to access data from other apps*, and its notice of a block sends the person to the *Files & Folders* settings. A setup script of 2026 says that on macOS 26, a process without full disk access got `Operation not permitted` for the `Preferences` folder in the container of Mail. It says that macOS refused that folder of other apps, like TextEdit and Passwords, only to a process that also lacked the permission for the data of other apps, and asked for that permission once. `defaults` then read such a domain in `~/Library/Preferences`, where the app does not look, or found no domain. A preferences app of 2026 says that without full disk access, such a read fails with `Could not read domain`. On macOS 27.3.1, no system binary carries that message. A report on macOS 14 got `PermissionError: [Errno 1] Operation not permitted` when a Python tool listed the `Library/Preferences` folder of `~/Library/Group Containers/com.apple.PreviewLegacySignaturesConversion`, a group container of Preview. No test checked these claims.

```{todo}
On a test Mac with macOS 27.3 and SIP on, list the `Preferences` folder in the container of TextEdit from a terminal app with no full disk access, and allow the request. Then run `check` from that app. If it reads the keys of TextEdit, gate the records of such apps on the permission for the data of other apps, and keep the `full-disk-access` gate for the records of Mail and Safari.
```

A report on macOS 27.0 says that `defaults write com.apple.universalaccess` fails with `Could not write domain com.apple.universalaccess` in a process without full disk access, and that a read of the domain works. A setup script of 2019 notes a problem on macOS 10.14 with its writes of the zoom keys of that domain. It then sets `closeViewScrollWheelToggle` with `PlistBuddy` in `~/Library/Preferences/com.apple.universalaccess.plist`, and writes `HIDScrollZoomModifierMask` in the domains of the trackpads instead. No test checked whether `PlistBuddy` can write that file without full disk access. A report on macOS 10.15 shows the line `Could not write domain com.apple.universalaccess; exiting` for each of five keys of that domain, like `closeViewZoomFollowsFocus`. A report on macOS 12.4 shows the same line for four keys. A report of 2022 says that these writes failed in the terminal of Visual Studio Code and worked in Terminal and iTerm2. A report of March 2023 says that full disk access for the terminal app made them work, and a report on macOS 10.14 says the same of `axShortcutExposedFeatures`, which it could read without that access. A setup script stopped writing four keys of that domain in April 2020, like `reduceTransparency`, in a commit that says that they do not work. The same script writes `reduceMotion` and `reduceTransparency` again from September 2024. Another setup stopped writing `reduceTransparency` in September 2022, as it says that the write fails with that error from macOS 11. It writes the key again from August 2024, with `reduceMotion`. A setup of June 2026 leaves `reduceMotion` out, as it says that the write failed with that error and stopped the rest of its run. Another setup script says in December 2026 that a terminal without full disk access could not write the keys of the zoom in that domain, like `closeViewZoomMode`: a read after the write found the old value. A setup script of November 2026 checks that access before its writes: it writes a key of its own to that domain, then deletes it. When the write fails, it opens the list of Full Disk Access with the anchor `Privacy_AllFiles`, then stops. The `defaults` records of that domain, like `reduceMotion`, name no gate.

On a server under macOS 27.3.1 with `csrutil enable --without fs`, a `launchd` daemon without full disk access wrote a key of that domain as an account. The same daemon also read the preferences of Safari in its container, which macOS otherwise hides from a process without that access. So that Mac cannot tell whether the write needs the access.

```{todo}
On macOS 27.3 with SIP on, write a key of `com.apple.universalaccess` from a process without full disk access. If the write fails, give the `defaults` records of that domain the `full-disk-access` gate.
```

On a laptop under macOS 27.3.1, while nobody answered the request for the Automation of System Events, `osascript` waited on a command to System Events, then failed after 120 seconds with `-1712`, the timeout of an Apple event. It did so over SSH and from a LaunchAgent. A `login-item` record reports ✋ blocked on this timeout and on the refusal `-1743`, and ❗ error on another failure.

Each run of `apply` and `check` prints a table of every record, then the count of each status. Long values and notes wrap to the width of the terminal. The records that drift, fail or wait on a step done by hand come last, next to the count. Within a status, the rows follow the machine, the account and the record ID. A record of the whole machine, like a daemon, shows `system` in place of an account, and comes before the records of the accounts. The formats that scripts read leave that account empty. A run on one machine names it once, on the line of the count, in place of its column, and the `account` commands do the same for their account. Each run also writes its full log to `~/Library/Logs/inframac/`.

Each status comes after its emoji: in the table, in the count, and on the [status page](#status-page). JSON, CSV and the other formats that scripts read keep the plain status, and every column:

| Status     | Meaning                                                           |
| :--------- | :---------------------------------------------------------------- |
| ✅ ok      | The machine holds the state of the record.                        |
| 🔄 change  | The machine differs from the record: the plan changes it.         |
| ✋ blocked | A gate of the record does not hold: a step remains to do by hand. |
| ➖ skipped | The record does not concern this machine or this account.         |
| ❗ error   | The record could not be planned.                                  |
| 🔧 applied | The change ran, and its read-back matches the record.             |
| ❌ failed  | The change did not run, or its read-back differs from the record. |

After a change as root on a machine reached over SSH, `apply` opens a new connection to it: a change that refuses new connections, like a hardening rule, fails the run while the open connection can still undo it. When the key agent of the controller signs nothing, like a Secretive key whose Touch ID prompt nobody answers, the report marks the test as blocked: the run did not test the connection, and does not fail.

### Status page

`apply`, and `check` with `--page`, write the report of each machine to a page on that machine, for someone at its screen:

```text
~/Library/Application Support/inframac/status.html
```

The page goes in the home folder of the account that inframac runs as: the account of the SSH connection, or your own account on this Mac. Only that account reads it, and no step needs root, so the LaunchAgent of a [daily drift check](tutorials/desktop.md#a-daily-drift-check) writes it too. A run with `--only` or `--role` covers part of the records: it writes no page, and the page of the last full run stays. The page of a run with `--skip` lists the patterns that it left out. An emoji comes before each status, and the ID of each record of inframac links to its section in this documentation. The records to act on come first, under the count. A `status-page` table of the machine file puts its steps above the report: see [Inventory](configuration.md#inventory). Open the page in Safari as a `file://` URL.

## Help screens

```{click:tree} inframac
from inframac.cli.main import inframac
```
