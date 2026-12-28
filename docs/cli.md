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

Without HOST and without an inventory, `capture` and `learn` read this Mac, for the account that runs, and `capture` compares it with the records of every role. Their output names no machine and no account, and shows the home folder as `{home}`, so it can go in a public issue: see [Contributing](contributing.md#share-the-settings-of-a-mac).

```shell-session
$ inframac capture --domain com.apple.dock
```

A setup script of 2022 says that `defaults read` with no domain, which reads every domain, can make macOS ask the terminal for access to Calendar or Contacts. `learn` with no `--domain` exports each domain that `defaults domains` lists: no test checked whether macOS asks then.

```{todo}
In an account that opened Calendar and Contacts, on a test Mac with macOS 27.3, run `inframac learn` with no `--domain` in Terminal, and note each access that macOS asks for. If macOS asks, leave the domain that makes it ask out of the domains that `learn` reads by default.
```

To find the keys of a setting, a setup of 2026 exports the domains twice, 3 seconds apart, before the change. It leaves out each value that changed between these two exports, and each key whose only change is a date. On a laptop under macOS 27.3.1, four exports of 13 domains, 20 seconds apart, with no change of a setting, differed in three keys: `NSLinguisticDataAssetsRequestTime` of the global domain, a date, and `DisplayInUseState` and `displaysLastCursorLocation` of `com.apple.universalaccess`. A second run of these exports found no change. `learn` prints each key that changed between its two exports.

The tests of a setup engine of 2026 found that on macOS 15, while nobody used the Mac, the daemons of macOS changed 53 domains of `~/Library/Preferences`: see [Services of macOS](services.md). On macOS 27.3.1, several of them hold a date or the build of macOS, not a setting. `com.apple.xpc.activity2` holds a date for each background activity: see [`com.apple.dasd`](services/com.apple.dasd.md). `com.apple.bluetoothuserd` holds `LastOSLaunchVersion`, and `com.apple.dataaccess.babysitter` holds `LastSystemVersion`, each a build. `com.apple.screencapture`, `com.apple.systemuiserver` and `com.apple.notificationcenterui` hold `last-analytics-stamp`, a date. The tests found that this key of `com.apple.screencapture` changed while nobody used the Mac.

```{todo}
On a test Mac with macOS 27.3, run `inframac learn --domain NSGlobalDomain --domain com.apple.universalaccess`. Move the pointer for a minute, but change no setting, then press a key. Run `inframac learn` with no `--domain` too, and press the key after five minutes with no app open. If `learn` prints keys, make it export the domains twice before it asks for the change, and leave out each key that changed between these two exports, and each key whose only change is a date.
```

A drift checker of November 2026 reads 25 domains, those of System Settings, the Dock, Finder and the menu bar. It reads them from one `defaults read` with no domain. It says that this command leaves out the settings of the current host: no test checked it. `learn` watches these settings only with `--current-host`, in place of the others.

The drift checker leaves out 17 keys by name. It says that macOS writes them there by itself, like counters and timestamps. It found them in one look at the keys of one Mac. It says that a pattern on the names would also leave out settings, like `FXLastSearchScope`. The Finder of macOS 27.3.1 carries that key. On a laptop under macOS 27.3.1, an account held 12 of the 17 keys. `defaults read-type` gave the `date` type for two of them only. `last-analytics-stamp` has the `float` type in each of the three domains above. It counts the seconds from 2001-01-01, the reference date of Core Foundation. `LastHeartbeatDateString.daily` holds a time in ISO 8601 as a string, and `mod-count` of `com.apple.dock` holds a counter. So a rule that leaves out each key whose only change is a date keeps them.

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

A report of May 2021 says that the Dock raises `mod-count` at a move of one of its icons, even one that changes nothing that matters, at a write of a script that changes none of its items, and when an upgrade of macOS adds apps to the Dock. A Dock library of 2019 to 2024 reads `mod-count`, `recent-apps` and `trash-full`, and never writes them. On a laptop under macOS 27.3.1, the domain of the Dock held the three keys, and the Dock carries them.

```{todo}
On a test Mac with macOS 27.3, run `inframac learn --domain com.apple.dock`, and change the size of the Dock. If `learn` prints `mod-count` beside `tilesize`, make `learn` leave out the keys of this table. Two exports before the change do not show a counter that changes only when a setting changes. In the same run, put a file in the empty Trash, and open an app that the Dock does not hold while the Dock shows recent apps: if `learn` prints `trash-full` or `recent-apps`, leave them out too.
```

A tool of 2026 that prints the `defaults` commands of a change exports the domains before and after it, like `learn`. It leaves out the domains and keys of the table below, and says that macOS changes them by itself. It names no version of macOS. It also leaves out a string in ISO 8601, like `2026-07-14T09:30:00Z`, when the name of its key ends in `date` or holds `timestamp`. It ignores the case of the name. On a laptop under macOS 27.3.1, that rule matched one key, `TreatmentStoreLastSynchronizationDate` of `com.apple.amsengagementd`. It missed `LastHeartbeatDateString.daily`, above, a string of the same form.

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

The rule on `_DKThrottledActivityLast_` misses 6 more dates of `com.apple.knowledge-agent`, whose names have no underscore after `Last`: see [`com.apple.knowledge-agent`](services/com.apple.knowledge-agent.md).

On that laptop, in use, two reads of the files of `~/Library/Preferences`, 30 minutes apart, found a change in two keys of the table, `ActivityBaseDates` and `SpacesDisplayConfiguration`. They also found a change in one key of each of 10 other domains of macOS, by type:

- `data`: a token of a change history, in four domains, like `CalContactsProviderHistoryToken` of `com.apple.calaccessd`;
- `date`: `OwnedDeviceLastPublishDate` of `com.apple.icloud.searchpartyuseragent`, and `next-checkIn-epoch` of `com.apple.NewDeviceOutreach`;
- `dictionary`: `SKDUserDefaultsRoot` of `com.apple.spotlightknowledged.pipeline` and of `TokenBucketRateLimiter`;
- `float`: `SELFIngestor` of `com.apple.appleintelligencereporting`;
- `integer`: `retryCount` of `diagnostics_agent`.

```{todo}
On a test Mac with macOS 27.3, run `inframac learn` with no `--domain`. Before you press the key, switch to another Space, open and close a window of TextEdit, and wait five minutes. If `learn` prints a key of the table or of the list above, leave that key out of what `learn` prints, unless it holds a choice of the person, like the input source in `AppleSelectedInputSources`.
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

```{todo}
On a Mac with macOS 27.3 or later, give the app that runs inframac, like Terminal, full disk access to some folders alone, then run `check`. If the TCC database opens there while the keys of a sandboxed app stay hidden, make the check read a file that only a full grant opens.
```

The `inframac` command that uv installs is a script. Reports on macOS 14, 15 and 26 say that TCC checks the interpreter of a script, and that a grant to the script does nothing. On macOS 27.3.1, the Python that uv 0.14.0 manages ran such a script as `bin/python3.13` in `~/.local/share/uv/python/cpython-3.13.18-macos-aarch64-none`, a folder named after its patch version. On that version, a Python of Homebrew or of the Command Line Tools ran a script in the program of its `Python.app`: see the docstring of `inframac/ops/privacy.py`. Reports say that a grant stops when an upgrade puts the program at a new path.

```{todo}
On a test Mac with macOS 27.3, run `check` from a LaunchAgent, and give full disk access to the Python that runs inframac. If the `full-disk-access` gate then passes, name that program in this section. Then install a newer patch version of that Python with uv, and write whether the gate still passes.
```

On macOS 27.3.1, TCC names the permission for the data of other apps `kTCCServiceSystemPolicyAppData`. Its request reads *would like to access data from other apps*, and its notice of a block sends the person to the *Files & Folders* settings. A setup script of 2026 says that on macOS 26, a process without full disk access got `Operation not permitted` for the `Preferences` folder in the container of Mail. It says that macOS refused that folder of other apps, like TextEdit and Passwords, only to a process that also lacked the permission for the data of other apps, and asked for that permission once. `defaults` then read such a domain in `~/Library/Preferences`, where the app does not look, or found no domain. A preferences app of 2026 says that without full disk access, such a read fails with `Could not read domain`. On macOS 27.3.1, no system binary carries that message. A report on macOS 14 got `PermissionError: [Errno 1] Operation not permitted` when a Python tool listed the `Library/Preferences` folder of `~/Library/Group Containers/com.apple.PreviewLegacySignaturesConversion`, a group container of Preview. No test checked these claims.

```{todo}
On a test Mac with macOS 27.3, list the `Preferences` folder in the container of TextEdit from a terminal app with no full disk access, and allow the request. Then run `check` from that app. If it reads the keys of TextEdit, gate the records of such apps on the permission for the data of other apps, and keep the `full-disk-access` gate for the records of Mail and Safari.
```

A report on macOS 27.0 says that `defaults write com.apple.universalaccess` fails with `Could not write domain com.apple.universalaccess` in a process without full disk access, and that a read of the domain works. A setup script of 2019 notes a problem on macOS 10.14 with its writes of the zoom keys of that domain. It then sets `closeViewScrollWheelToggle` with `PlistBuddy` in `~/Library/Preferences/com.apple.universalaccess.plist`, and writes `HIDScrollZoomModifierMask` in the domains of the trackpads instead. No test checked whether `PlistBuddy` can write that file without full disk access. A report on macOS 10.15 shows the line `Could not write domain com.apple.universalaccess; exiting` for each of five keys of that domain, like `closeViewZoomFollowsFocus`. A report on macOS 12.4 shows the same line for four keys. A report of 2022 says that these writes failed in the terminal of Visual Studio Code and worked in Terminal and iTerm2. A report of March 2023 says that full disk access for the terminal app made them work, and a report on macOS 10.14 says the same of `axShortcutExposedFeatures`, which it could read without that access. A setup script stopped writing four keys of that domain in April 2020, like `reduceTransparency`, in a commit that says that they do not work. The same script writes `reduceMotion` and `reduceTransparency` again from September 2024. Another setup stopped writing `reduceTransparency` in September 2022, as it says that the write fails with that error from macOS 11. It writes the key again from August 2024, with `reduceMotion`. A setup of June 2026 leaves `reduceMotion` out, as it says that the write failed with that error and stopped the rest of its run. Another setup script says in December 2026 that a terminal without full disk access could not write the keys of the zoom in that domain, like `closeViewZoomMode`: a read after the write found the old value. A setup script of November 2026 checks that access before its writes: it writes a key of its own to that domain, then deletes it. When the write fails, it opens the list of Full Disk Access with the anchor `Privacy_AllFiles`, then stops. The `defaults` records of that domain, like `reduceMotion`, name no gate.

On a server under macOS 27.3.1 with `csrutil enable --without fs`, a `launchd` daemon without full disk access wrote a key of that domain as an account. The same daemon also read the preferences of Safari in its container, which macOS otherwise hides from a process without that access. So that Mac cannot tell whether the write needs the access.

```{todo}
On macOS 27.3 with SIP on, write a key of `com.apple.universalaccess` from a process without full disk access. If the write fails, give the `defaults` records of that domain the `full-disk-access` gate.
```

A report on macOS 27.0 says that, without the Automation of System Events, `osascript` waits on a command to System Events, then fails with `-1712`, the timeout of an Apple event. A `login-item` record reports ✋ blocked on the refusal `-1743` alone, and ❗ error on another failure.

```{todo}
On macOS 27.3, run `check` from a `launchd` agent while nobody answers the request for the Automation of System Events. If `osascript` fails with `-1712`, report the `login-item` records ✋ blocked, as for `-1743`: see the docstring of `inframac/ops/login_items.py`.
```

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
