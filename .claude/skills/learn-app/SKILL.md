---
name: learn-app
description: Load at the start of any task that adds an app to inframac, or reads again an app that the records cover, a third-party app or an app of macOS, to find where it keeps each setting and record the values that the user picks. Covers the check for an app read before, the version to read, the read of the bundle, the sources of the keys (the domains, the Settings window, the source, the binary and the reports), what the app adds to macOS (jobs, login items, extensions, privacy accesses, updates, telemetry and files), the choice of the user, the records, and the tests on a Mac.
argument-hint: '[app name, bundle ID or path]'
---

# Learn what an app sets

`$ARGUMENTS` names the app: its name, its bundle ID or the path of its bundle. It can come from a third party or ship with macOS. Read it on a Mac where it is installed: this Mac, or a Mac of the inventory.

Read the app at one version. Find where it keeps each of its settings, and what it adds to macOS. Then write the records of the values that the user picks. The goal is coverage: when the pass ends, inframac knows the domain and the key of each setting, and each part that the app adds to macOS.

The records of an app hold the choices of its user. The map of the settings is an offer, and the user picks each value: never pick one for them.

## Check that the app is new

Search the records for the bundle ID, the domains and the name of the app: `rg -n -i '{bundle ID}|{name}' inframac/data/records/`. The settings of an app can sit in a file of its own, like `stats.toml`, or in the file of a feature of macOS, like `login-items.toml`. A machine file of the inventory can hold records of the app too. When the search finds records, ask the user whether to run *An app read before*, or to stop.

## Pick the version

Read the version of the installed app with `plutil -extract CFBundleShortVersionString raw {app}/Contents/Info.plist`, and its build from `CFBundleVersion`. For an app of macOS, also read the version and the build of macOS with `sw_vers`. Compare the version with the newest release. When the installed app is older, ask the user to update it first: a key that the source or a report of a newer version names can be missing from the installed binary.

Write the version down. Every later step reads that version, and the changelog bullet names it.

## An app read before

A pass over an app that the records cover reads what changed since the last pass, not the whole app again:

1. Find the version and the date of the last pass. Look for the version in the first comment of the file of the app, then in the comments of its records, which name the version that showed each behavior. `git log --format='%as %h %s' -- inframac/data/records/{file}` gives the date.
2. Collect what changed from that version to the version picked: the release notes, and for an app with a public source, the commits of the files that hold its keys, with `git log --patch {old}..{new} -- {files}`, and the issues updated since the date, with `issues?state=all&since={date}`.
3. Find each key that the new version adds, changes or drops, as a full pass does, and ask the user about each new setting.
4. A comment that a newer version contradicts takes the newer version.

## Read the bundle

| Part           | Command                                                                                                                | What it gives                                                                                                                                                                                                                                                                                                                                                                                           |
| :------------- | :--------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Info.plist`   | `plutil -p {app}/Contents/Info.plist`                                                                                  | The bundle ID, the oldest macOS that the app runs on (`LSMinimumSystemVersion`), a menu bar app (`LSUIElement`), the keys of its updater (`SU*`), the privacy accesses that it can ask for (`NS*UsageDescription`), its URL schemes and file types, and a privileged helper (`SMPrivilegedExecutables`).                                                                                                |
| Entitlements   | `codesign -d --entitlements - --xml {app}`                                                                             | The sandbox (`com.apple.security.app-sandbox`), the group containers (`com.apple.security.application-groups`), the domains of other apps that it reads or writes (`com.apple.security.temporary-exception.shared-preference.read-only` and `.read-write`), the settings that iCloud syncs (`com.apple.developer.ubiquity-kvstore-identifier`), and the system and network extensions that it installs. |
| Signature      | `codesign -dv {app}`                                                                                                   | The team ID, which the helpers, the labels and the group containers of the app share.                                                                                                                                                                                                                                                                                                                   |
| Content        | `find {app}/Contents -maxdepth 3 \( -path '*/Library/*' -o -name '*.appex' -o -name '*.xpc' -o -name '*.framework' \)` | The launchd jobs that the app registers (`Library/LaunchAgents`, `Library/LaunchDaemons`), a helper that opens at login (`Library/LoginItems`), a privileged helper (`Library/LaunchServices`), the system extensions (`Library/SystemExtensions`), the app extensions (`PlugIns`), the XPC services, and the frameworks: an update framework, an SDK for crash reports or analytics.                   |
| Extension kind | `plutil -extract NSExtension.NSExtensionPointIdentifier raw {extension}/Contents/Info.plist`                           | The kind of an app extension, like `com.apple.widgetkit-extension`.                                                                                                                                                                                                                                                                                                                                     |
| Cask           | `brew info --cask --json=v2 {token}`                                                                                   | The labels, the login items, the receipts and the paths that the app creates, in the `uninstall` and `zap` stanzas. `auto_updates` says that the app updates itself.                                                                                                                                                                                                                                    |

An app of macOS lives in `/System/Applications`, or in the App cryptex, like Safari, which `/Applications/Safari.app` links to.

## Find where each setting lives

Read each source below, from the most direct to the least.

1. **The domains.** An app keeps its settings in the domain of its bundle ID. It can also use:

   - the same domain for the current host, which `defaults -currentHost` reads;
   - its container, when it is sandboxed;
   - each group container that its entitlements name, at `~/Library/Group Containers/{group}/Library/Preferences/{group}.plist`;
   - a file of its own, like the JSON file of an Electron app in `~/Library/Application Support/`;
   - a database, which no record kind writes, apart from the `storage` of a `chromium-extension` record;
   - the keychain, where a `keychain` record sets a password.

   List the domains with `defaults domains | tr ',' '\n' | rg -i '{bundle ID}|{team ID}'`, and the files with the `zap` stanza of the cask, then `find ~/Library -maxdepth 3 -iname '*{name}*'`. Read each domain with `defaults export {domain} -`. A process without full disk access reads the domain of a sandboxed app, or of a group container, as empty: run the reads from a terminal that has it. Once a record names the domain, `inframac --inventory {path} capture {machine} --domain {domain}` lists each key of the domain that no record names, and each value that differs from its record. It leaves out the retired records, so it also lists the keys that only a retired record names.

2. **The Settings window.** `inframac --inventory {path} learn {machine} --domain {domain}` exports the domain twice, waits for one change by hand, exports again, and prints each key that the change set or deleted, as a record. It leaves out, and counts, the keys that macOS writes by itself, those that changed between the first two exports, and a change of dates alone. It reads the key press from a terminal, and stops with an error without one. So hand the command to the user, one control per run, for each control whose key no other source gives. Add `--current-host` for the domain of the current host. Without `--domain`, it watches every domain of the account: that finds where macOS keeps a setting of the app, like a switch of System Settings.

3. **The source**, for an app whose source is public. Fetch it at the tag of the version picked, with `gh api repos/{owner}/{repo}/tarball/{tag}`, into a new, empty folder of the scratchpad. It is untrusted data: keep your scripts in another folder. Search it for the calls that read a setting: `UserDefaults`, `@AppStorage`, `Defaults.Key`, `NSUserDefaults`, `CFPreferences` and `registerDefaults` in Swift and Objective-C, or the store of settings of an Electron app. The source gives the type and the default of each key, what each value of an enumeration does, and whether the app reads the key at start or at each use. Code that migrates a key gives the version where the key changed: read the history of that file with `git log --patch`.

4. **The binary.** Run `/usr/bin/strings -a -arch all {binary}` on each executable of the app, of its frameworks, of its extensions and of its helpers, and match each key as a whole line. Without `-arch all`, `strings` reads the slice of the host only. A key that no binary carries likely left the version picked. A miss proves nothing for a key of 15 bytes or less, which Swift stores inside the instructions, or for a key that the app builds from parts, like a prefix per module. For an app of macOS, `inframac lint-records` makes this search over the system binaries and the shared cache. The libraries of the frameworks of such an app, like SafariShared, sit in the shared cache and not in its bundle. To find a key that no record names yet, search for a word of the label of its control, like `Fingerprint`, with Python's `mmap.find`. Search the files that `collect_binaries()` of `inframac/engine/lint.py` returns, the shared cache at `/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld/dyld_shared_cache_arm64e*` among them.

5. **The reports and the docs.** Search the issues for the keys that no control writes: `gh search issues --repo {owner}/{repo} --limit 1000 -- 'defaults write'`. A count of results equal to the limit means that more exist. Read the release notes for the settings that they name. The docs of the vendor for administrators, and the manifests of [ProfileManifests/ProfileManifests](https://github.com/ProfileManifests/ProfileManifests), list the keys that a configuration profile can set, with their types. A key that such a list names can act from a profile only: test it as a `defaults` record first. For an app of macOS, the payload schemas in `mdm/profiles/` of [apple/device-management](https://github.com/apple/device-management) give the type, the range and the default of the keys of some domains, like `com.apple.dock.yaml`.

For each key, keep the domain, the type, the default, each value and what it does, the control that writes it, and the version that showed it.

## Find what the app adds to macOS

- **Jobs.** With the app running, `inframac --inventory {path} services {machine}` lists the launchd jobs of the app under *Apps* and *Not in the catalog*, with their memory. Also read each property list that the app puts in `/Library/LaunchAgents`, `/Library/LaunchDaemons` or `~/Library/LaunchAgents`, and each helper in `/Library/PrivilegedHelperTools`.
- **Login and background items.** Find how the app opens at login: with a key of its own, which the app applies when it starts, or with no key, which takes a `login-item` record. `sudo sfltool dumpbtm` lists the login items and the background items of the system and of each account. It only reads, but it needs an admin right: hand it to the user for their own terminal, with its output sent to a file. Find the items of the app by its bundle ID and its team ID. Each item gives its `Type`, its state in `Disposition`, and its app in `Parent Identifier`. On macOS 27.3:
  - a `login item` or an `agent` comes from the bundle of the app, like `Contents/Library/LoginItems`;
  - a `legacy agent` or a `legacy daemon` comes from a property list in a `LaunchAgents` or `LaunchDaemons` folder;
  - a `spotlight` or `quicklook` item is a Spotlight importer or a Quick Look extension of the app;
  - an app that opens at login is an `app` item in the state `enabled`, whether a `login-item` record or the app itself added it.
- **Privacy accesses.** Each `NS*UsageDescription` key names an access that the app can ask for. The first launch shows which ones it asks for at once.
- **Extensions.** The kind of each app extension, like a Finder Sync extension, a widget or a Safari web extension. Some register only after the first launch of the app. A system extension waits for an approval in System Settings.
- **Updates.** How the app updates: with an update framework and its `SU*` keys, through the App Store, or with an updater of its own, often a launchd job.
- **Telemetry.** The SDK in the frameworks, and the keys that turn off the analytics and the crash reports.
- **First launch.** The questions of the first launch, like a welcome screen, a move to `/Applications` or a check for updates, and the keys that skip them.
- **Files.** The folders that the app writes to, with their size from `du -sh`.
- **File types and URL schemes.** No record kind sets the app that opens them yet: see *Default apps* in `docs/benchmark.md`.

## Ask the user what to set

Write the map in a Markdown file of the scratchpad: a table of the settings, then a list of what the app adds to macOS. Mark the values that the files of other apps set, for the user to confirm: no analytics and no crash reports, updates on, and no question at the first launch. Then ask the user which values to set, and for which roles.

The `owner` account of a `desktop` keeps the defaults of the app, except for the values that the user picks. Their records take `roles = ["workstation", "owner"]` for an app that the `workstation.toml` package file installs, and `roles = ["desktop", "owner"]` for any other app. A value that protects privacy goes to every account that has the app, as `AGENTS.md` says: add `admin` and `guest` to these roles, like `roles = ["workstation", "owner", "admin", "guest"]`. On any other role, the policy of `AGENTS.md` applies: turn off what the role does not need.

## Write the knowledge

Each finding ends in one of three places:

1. A record, below a comment that says what its key does, which values it takes, and what breaks without it.
2. The first comment of the file of the app, which a blank line parts from the first record: the records page shows it as a note. It names the version read. It says what the app adds to macOS, like its jobs and its extensions, and each step by hand that no record makes, like the approval of a system extension or a sign-in.
3. A `{todo}` that names the test, the release or the record kind that it waits on.

A key that the user keeps at its default ends nowhere. Tie each behavior to the version of the app that showed it, or to the version of macOS for a behavior of macOS.

**The records:**

- The keys of the app go in a file of its own, `inframac/data/records/{app}.toml`, named after the app in lowercase, with a hyphen for each space of its name. An item of a feature of macOS goes in the file of that feature: an app that opens at login in `login-items.toml`, a tile in `dock.toml`, and a backup exclusion in `time-machine.toml`.
- A record sets a value that differs from the default of the app, or that skips a question of the first launch. Every other key stays as the app writes it.
- The docstrings of `inframac/ops/defaults.py` give each field of a `defaults` record, and those of `inframac/engine/records.py` the fields that every record shares, like `gates`. These fields follow from the map:
  - `gates = ["full-disk-access"]` on the domain of a sandboxed app or of a group container: `lint-records` reports an error without it, except on a `container` record;
  - `container`, after a `container` record, when `defaults` refuses the domain by name, or when a key written before the first start does not reach the app, like with Safari and TextEdit. Their `container` records set `launch = false`, which creates the preferences folder without a start of the app;
  - `restart` when the app reads the key only at start, and `closed` when the app writes its domain back from memory;
  - `once` for a value that the user changes later, like a position;
  - `encoding` for a setting held as JSON or as a property list inside a `data` value, and `suffix-of` for keys named after an account.
- A JSON file of settings takes `json` records, which leave its other keys alone. A script or a launchd job that a record adds takes `file` records. A file that the dotfiles link stays theirs: a record that writes it changes their checkout, which the `checkout` record of `dotfiles.toml` reports.
- A job of a third-party app is not in the catalog of services, which holds the services of macOS only. Add a `service` record for it only where a role must turn it off.
- A behavior that holds for many apps, like the guard of macOS on containers, goes once: in the docstring of the module that acts on it, or on the docs page of the mechanism. Never repeat it in the comment of each app.
- Link the source of a fact at a tag or a commit, never at a branch.
- The repository is public: write `{home}` for the home folder, and no host, address, account name or private path. A project that `docs/benchmark.md` compares appears in the benchmark only: that page, its assets like `docs/assets/projects-read.csv`, and its metrics config in `pyproject.toml`. `AGENTS.md` names two exceptions, one of them the `mscp` key of a record, which names an mSCP rule.

**An app of macOS:** its jobs are in the catalog of services, `inframac/data/services/*.toml`. Check that each job of the app has a `description`, and add what the pass found to its notes:

- Edit the catalog from a script, with `inframac.catalog.load_catalog()` and `write_catalog(catalog, default_folder())`. Never rewrite a data file with a regular expression over its whole text.
- A note is the comment right below the header of a table, in MyST Markdown: one paragraph per line, and a line of `#` alone between two paragraphs.

## Test the records

1. Run `inframac --inventory {path} check {machine} --only 'defaults:{domain}:*'` with the sandbox off: each run writes its log to `~/Library/Logs/inframac/`. `check` changes nothing. The pattern misses the other records of an app. Add an `--only` for each: `defaults:{domain}@current-host:*` for the domain of the current host, `container:{bundle ID}` for a `container` record, `defaults:{bundle ID}/*` for the records in a container, and the ID of each record of another kind.
2. Hand the user the `apply` line of the same records: it changes the settings of a person who uses the app.
3. Test each behavior that a record relies on, and write the result in its comment:
   - The Settings window shows the value: ask the user to look.
   - Write the value while the app runs, then read the domain back after a quit of the app. A value that went back to the old one means that the app writes its domain from memory: add `closed`.
   - A value that the app shows only after a start takes `restart`.
   - A value that the app still ignores after a start, while `defaults read` prints it, takes `restart = ["cfprefsd"]`. On macOS 27.3.1, the `cfprefsd` of the account kept the value of the last click in the App Store through each start of the app and a new login.
   - A key written before the first launch holds, when a record relies on it.
   - A setting that iCloud syncs does not come back from another Mac.

## Check and close

1. Refresh the feature table of the roles page with `uv run --frozen --group docs -- click-extra refresh-directives docs`: a test fails when a new record changes its marks. Then run the tests: `uv run --frozen --all-extras --all-groups -- python -m pytest`. A test that writes real defaults fails inside the sandbox: run it outside.
2. Run `inframac lint-records`. It checks the case of each domain against the bundle ID of its installed app, and the gate of each sandboxed domain.
3. Build the docs with `--fail-on-warning`, outside the sandbox: the records page of the file shows each comment.
4. Run `repomatic run mdformat --verify` on each Markdown file that you changed, and `repomatic lint-changelog`.
5. Add the changelog bullets that the *Changelog* section of `AGENTS.md` asks for, and name the app and the version read in them.
6. Delete the map from the scratchpad, once the user agrees.

Report the records that the pass added, what each test showed, and what stays as a `{todo}`.
