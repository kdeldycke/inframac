# Changelog

## [`0.4.1.dev0` (unreleased)](https://github.com/kdeldycke/inframac/compare/v0.4.0...main)

> [!WARNING]
> This version is **not released yet** and is under active development.

## [`0.4.0` (2026-12-24)](https://github.com/kdeldycke/inframac/compare/v0.3.0...v0.4.0)

- **Breaking:** Retire the record `defaults:com.apple.Spotlight:orderedItems`, which macOS 27.2.1 ignores, for its successor `defaults:com.apple.Spotlight:EnabledPreferenceRules`. Update each `skip` and `after` pattern that names the old ID.
- **Breaking:** Rename the records `defaults:com.apple.Safari:*` to `defaults:com.apple.Safari/com.apple.Safari:*`, which write in the container of Safari. Update each `skip` and `after` pattern that names one of them.
- **Breaking:** Keep the entries that changed in the last 30 days in a `sweep` record. Add `age = 0` to a sweep of a machine file that must delete every match.
- **Breaking:** Rename the `role` key of the services of the catalog to `description`. Rename the key in a catalog folder that `--catalog` names.
- **Breaking:** Retire the record `defaults:com.apple.controlcenter@current-host:AirplayReceiverEnabled`, which macOS 27.3.1 ignores, for its successor `defaults:com.apple.airplay:AirPlayReceiverEnabled`. Update each `skip` and `after` pattern that names the old ID.
- Retire a record that a test proved wrong with the new `retired`, `successor` and `tested` keys, and run retired records again with `revive` in a machine file.
- Add a form to report the result of a test of a retired record on another version of macOS.
- Add a settings report form, for the output of the `capture` line that the page of each file of records gives, and of the `learn` line of the records page.
- Add `--save`, `--load` and `--update` to `lint-records`, and note in the reports of `check` and `apply` each record whose key no scanned binary of the macOS of the machine carries.
- Add the `nvram` record kind, which sets a variable of the firmware.
- Add `age`, `folders`, `keep` and `closed` to `sweep` records, which delete old files or whole folders, like the `node_modules` of old projects.
- Add `launch` to `container` records, `seed` to `defaults` records, `group` to `screen-sharing-connection` records and `password` to `time-machine-destination` records.
- Let two merged `defaults` records set different keys of one dictionary, like the icon view and the list view of Finder.
- Run `apply` and `check` on this Mac with no inventory when `--only` selects records.
- Run `capture` and `learn` on this Mac when no HOST and no inventory are given, with no account or host name in their output.
- Print the fingerprint of the host key that `bootstrap` pins, and whether its SSH session has full disk access.
- Draw the logo of inframac when `inframac --version` prints in color.
- Show `system` as the account of a record of the whole machine, like a daemon, in the report and on the status page.
- Add a *macOS default* fact to the page of each service: on, off, or set by a feature flag, from the new `disabled` and `disabled-flags` keys of the catalog.
- Scan macOS 27.3.1 into the catalog of services, which adds three agents to the Bluetooth and Siri families.
- Apply the `app-extension` records of every account, not only the one of the connection.
- Turn off the startup chime of each server, and App Nap for the apps of its `admin` account.
- Keep `mobileassetd` on in each server, which brings the trust store, revoked keys and time zone data between macOS updates.
- Turn off Live Text and AirDrop in Finder in the `admin` and `guest` accounts.
- Turn off the three agents that macOS 27.3.1 adds in the `admin` and `guest` accounts: AirPlay Receiver, `agentmanagerd` and `siriusergroundingd`.
- Show the columns Name, Date Added and Size in the list views of Finder, in every account.
- Turn `lockdownmoded` on again in the `admin` and `guest` accounts, so that an administrator can turn Lockdown Mode on.
- Set the privacy settings of Safari, and turn off the telemetry of Fork and AdGuard, in every account.
- Turn off the telemetry of Wrangler in every account of each desktop.
- Delete the entries of the caches of Helium and Safari, and the crash reports, that changed more than 30 days ago, in every account.
- Open the sidebar of Safari on its bookmarks in the `owner` account of each desktop.
- In the `owner` account of each workstation, allow the notifications of Secretive, keep the transcripts of Claude Code 10 years, and remove SwiftBar from the login items, where `mpm.app` replaces it.
- Retire the records `defaults:/Library/Preferences/com.apple.SoftwareUpdate:AutomaticallyInstallAppUpdates` and `service:com.apple.diagnosticextensionsd`, which have no effect on macOS 27.2.1.
- Fix `account remove`, which left the account in the access lists of Remote Login and Screen Sharing.
- Fix `account remove` and `account lock` on macOS 27.3.1, for an account with no session since the last restart.
- Fix the Safari settings of each new account, which the first start of Safari dropped.
- Fix `apply`, which left a service loaded when it turned off a service that did not run, so a client could start it.
- Fix the `container` records of each account but the one of the connection, which failed to open their app.
- Fix `screen-sharing-connection` records, which failed on a list that holds a connection that never reached its Mac.
- Fix the wallpaper of each new `admin` and `guest` account, and of each new `owner` account of a workstation, which `WallpaperAgent` replaced with the default one at the first login.
- Fix the icon views of Finder in the `owner` accounts of workstations, which showed small text and no previews in windows, and lost their settings on the desktop.
- Fix `apply` and `account add`, which failed when the key agent of the controller signed no test connection after a change as root.
- Fix `update --install`, which failed on a laptop with the `server` role, waited too long after a restart or a failed update, hid its error, and kept the woken daemons on.
- Fix `reboot` and `unlock`, which blamed the password when no `sshd` answered after an unlock that worked, like behind the block-all firewall of Lockdown Mode.
- Fix `sweep` records, which reported a folder in sync when `find` could not open an entry of it: that is now an error.
- Fix the reports of `sweep` and `no-acl` records, which counted one entry as `1 entries`.
- Fix `json` records, which replaced a symbolic link with a copy of its file to change a value: that is now an error.
- Fix the page of each service whose daemon and agent share a paragraph of notes, which showed it twice.
- Add one-line commands that run on this Mac to the pages of the services and the records, and an *On for* fact to each service that a role turns on.
- Open each record section of the pages of records with its roles, its lines on GitHub and, once retired, its release, successor and tests.
- Open the features of the readme with the memory that a server frees, and the privacy settings of a single-user laptop.
- Add descriptions and notes to the services of the accessibility, analytics, audio and video, Bluetooth, Calendar, core, developer tools, device management, disk, display, Game Center, Home, iCloud, iPhone, location, Messages and Music families.
- Add descriptions and notes to the services of the notification, Other, printing, Safari, Screen Time, session apps, Siri, software update, Spotlight, System Settings, text input, Touch ID, UNIX, VPN, Wallet and Wi-Fi families.
- Add notes to the records of Activity Monitor, the App Store, Apple Intelligence, the battery, Calendar, ClamAV, Claude Code, the displays, the Dock, Finder, the general settings, GnuPG, Helium, iCloud, IINA, input, Mail and the menu bar.
- Add notes to the records of Messages, the machine names, onboarding, the packages, Photos, Safari, the screen saver, the screenshots, security, the servers, Spotlight, telemetry, Terminal, TextEdit and Time Machine.
- Add notes and open tests to the benchmark, CLI, configuration, design and services pages, and to the server tutorial.
- List 42 more projects as read in the benchmark.

## [`0.3.0` (2026-12-23)](https://github.com/kdeldycke/inframac/compare/v0.2.0...v0.3.0)

> [!NOTE]
> `0.3.0` is available on [🐍 PyPI](https://pypi.org/project/inframac/0.3.0/) and [🐙 GitHub](https://github.com/kdeldycke/inframac/releases/tag/v0.3.0).

- **Breaking:** Rename the profile of the onboarding panes to *New account onboarding*, with the identifier `inframac.onboarding`. Remove the old *Setup panes of new accounts* profile from each server, then install the new one.
- **Breaking:** Rename the identifiers of the Apple Intelligence profile and of the `clamdscan` and `protonvpn-relaunch` LaunchAgents to `inframac.apple-intelligence`, `inframac.clamdscan` and `inframac.protonvpn-relaunch`. Remove the old profile from each server and the old agents from each desktop, then apply.
- **Breaking:** Move the records of Amethyst, Stats, ProtonVPN and the other apps of the new `workstation.toml` package file to the new `workstation` role. Set `roles = ["workstation"]` in the machine file of each Mac that keeps them.
- **Breaking:** Remove the records `defaults:com.apple.finder:AppleShowAllFiles`, `defaults:/Library/Preferences/com.apple.timezone.auto:Active`, `power:all:powermode` and `login-item:/Applications/SwiftBar.app`. Update each `skip` and `after` pattern of a machine file that names one of them, or an old ID of a renamed record.
- Add the `workstation` machine role, which includes `desktop` and installs the apps and tools of its `workstation.toml` package file.
- Add the `lulu-rule` record kind, which adds a rule of the LuLu firewall for a signed program once, and allow the network helper of Helium on each workstation.
- Add the `homebrew-tap` record kind, which adds a tap and trusts the formulae and casks of it that it names, and install mpm.app and pinentry-touchid on each workstation.
- Set IINA, the quota warnings of CodexBar, the icon and column views of Finder, and the network checks of Stats on each workstation.
- Set the sleep of each workstation and of its display, keep Remote Login and Screen Sharing off there, and use Touch ID for `sudo`.
- Set Aerial as the wallpaper and the screen saver of the `owner` account of each workstation, with its settings, and set the Dock of a new `owner` account there.
- Report the privacy accesses that the apps of a workstation wait for, and seed the configuration of freshclam there.
- Add the `inframac account` commands, whose `add`, `lock`, `unlock` and `remove` each change one account of a machine in one run, through a block of its machine file.
- Add `ssh-keys` and `locked` to the accounts of machine files, and the `authorized-keys` record kind, which writes the SSH keys of a guest.
- Add the `tailscale-share` record kind, which shares a machine with the tailnet login of a guest through the Tailscale API.
- Add the `tailnet-lock-node` record kind, which signs a device of a guest from the controller, and signs it again when its signature lacks the rotation key.
- Add the `safari-bookmark` record kind, which adds a bookmark to the Favorites of Safari while Safari is closed.
- Make `account add --wait` wait for the first login of an account that never logged in, then set again its Dock and the other records that this login overwrites.
- Show a spinner with the elapsed time while `account add --wait` waits for the guest, then keep a line with the result of each wait.
- Print a message for the new guest at the end of `account add`, and again on demand with the new `account message` command.
- Make `account add` ask again for a password longer than 63 bytes, which the login of Screen Sharing cannot carry.
- Give each run its own SSH master connection, so that a run that ends no longer cuts the commands of another run on the same machine.
- Add the `guest-page` key to machine files: the page that the message to a guest sends them to, which a record names as `{guest-page}`.
- Make Safari open the landing page of a server, the `guest-page` of its machine file, in each new window of every account.
- Turn off the automatic brightness of the external screens of desktops, with the new `display` record kind.
- Set desktops to High Power Mode on the charger, like servers, and keep desktops without High Power Mode out of Low Power Mode.
- Add the `time-zone` record kind, which turns the automatic time zone of macOS on or off through `timed`, and turn it off on servers.
- Add the `location-service` record kind, which turns a System Service of Location Services on or off, and turn off the location of Mac Analytics.
- Serve the read-only status page of `tailscale web` on `localhost:8088` in each admin session of a server.
- Make that status page and the status page of inframac the Safari favorites of each admin account of a server, in place of the favorites that Safari ships.
- Add Safari to the Dock of each admin account of a server, to open the status pages of its favorites.
- Turn press-and-hold off and set the fast key repeat in every account, not only in the `owner` account.
- Remove the items that sat in the Trash for 30 days, in every account.
- Show the notification banners in the `admin` and `guest` accounts, with `donotdisturbd` on again.
- Stop the CPU loop of Quick Look on audio files in the `admin` and `guest` accounts, with `translationd` on again.
- Hide the Caps Lock bubble of the text cursor on servers from the next restart, with the `redesigned_text_cursor` feature flag.
- Write the report of each machine to a status page in the home folder of the account that runs inframac: `apply` by default, `check` with `--page`.
- Put an emoji before each status of the status page, and link the ID of each record of inframac to its documentation.
- Put the same emoji before each status of the terminal table, and before each count of the summary line that ends a run.
- Sort the records of each status by machine, account and record ID, in the terminal table and on the status page.
- Name the machine of a one-machine run, and the account of the `account` commands, once on the summary line, in place of their columns in terminal tables.
- List the records to act on first on the status page, and fit its table to the width of the window.
- Add `once` and `closed` to `file` records, to write a file only where it is absent, and to wait while the app that writes it runs.
- Add the `privacy` record kind, which reports an access of Privacy & Security blocked until someone grants it at the screen.
- Add 11 restriction keys to the Apple Intelligence profile of servers: 4 of Apple Intelligence, and 7 for the advertising identifier, News, Game Center, Spotlight, dictation and translation.
- Turn off the transcription of Notes in the Apple Intelligence profile of servers, with the `allowNotesTranscription` restriction key.
- Add the `screen-sharing-connection` record kind, which adds a Mac to the connection list of Screen Sharing 7.1, with its name and account.
- Add the `status-page` table to machine files, whose steps the status page of the machine shows above its report.
- Add the `remote-access-account` record kind, which lets an account in, or keeps it out, through the access list of Remote Login or Screen Sharing.
- Turn the Touch ID daemon back on for servers, so each account that enrolls a finger can use Touch ID at the screen.
- Make `reboot` and `update --install` refuse to restart a machine when the controller does not reach the address of its FileVault unlock.
- Make the Pull sheet of Fork rebase instead of merge.
- Turn off *Automatically rearrange Spaces based on most recent use* for each account, so the apps in full screen keep their order.
- Turn on the Adaptive Dark Mode of Safari, which darkens the websites that have no dark appearance of their own.
- Turn on the Global Privacy Control of Safari, which asks every website to not sell or share personal data.
- Turn off the Private Click Measurement of Safari, which reports ad clicks to websites outside the reach of content blockers.
- Turn on the advanced tracking and fingerprinting protection of Safari 27.3 in all browsing, not only in Private Browsing.
- Turn the AutoFill of passwords in Safari back on for the `owner` account of desktops, and drop the Proton Pass button from its toolbar.
- Add the `app-extension` record kind, which switches an app extension on or off, and turn on Proton Pass AutoFill for the `owner` of workstations.
- Show hidden files in Finder and in the Open and Save dialogs of each account, with the global `AppleShowAllFiles` key.
- Open `mpm.app` at login for the `owner` account of workstations, in place of SwiftBar.
- Keep the menu bar position of `mpm.app` from `0.3.0` on, whose bundle identifier is now `run.mpm.app`.
- Add `absent` to `login-item` records, which removes the login item of an app, even one that a deleted app left.
- Make `apply --no-sudo` skip each record that writes as root without reading it, and list what it skips in a dry run too.
- Show the reason of a failed root read in the report, like a `sudo` that asks for a password, in place of an absent file for the `file` records of root.
- Add the `chromium-extension` record kind, which installs an extension in Helium from the CRX of a pinned release zip, or of the Chrome Web Store with `webstore`, and `pack-extension`, which signs that zip with the key of each extension.
- Set Helium `0.23.1.1` for every account of desktops: services and crash reports off, Global Privacy Control on, no prompt for the default browser.
- Set the Incognito access, the toolbar pin, the storage and the uBlock Origin lists of Helium extensions, which `check` reads while Helium runs.
- Install Consent-O-Matic `1.1.5` in Helium for every account of desktops, allowed in Incognito windows.
- Install Claude from the Chrome Web Store in Helium for the owner account of desktops, allowed in Incognito windows, with no prompt for tab groups.
- Make Helium delete the site data of each site at quit and block third-party cookies, for every account of desktops: the owner keeps claude.ai.
- Pin the uBlock Origin that Helium bundles, so `check` reports each change of its defaults and rules, and keep its 9 standard lists on.
- Install Helium on desktops, from the new `desktop.toml` package file of the `desktop` role.
- Upgrade each package that is older than its version in its package file, like Helium, which does not update itself with its services off.
- Keep UTM `5.0.9` running after its last window closes, and let its full screen guests fill the area beside the camera housing, on workstations.
- Turn off Vulkan and DirectX for the QEMU guests of UTM `5.0.9` on workstations, and swap their Command and Option keys.
- Let two `json` records set different keys of one file, like a machine file that keeps one more site signed in to Helium.
- Show only the keys that a `json` record sets in reports, not the whole objects that hold them.
- Make `learn` wait for the key press when its records go to a file, and stop with an error when stdin is not a terminal.
- Fix service and update checks that treated a registered but stopped `launchd` job as running.
- Fix the view link of the page of each service and of each file of records, which returned 404.
- Fix the crash of `login-item` records when System Events lists a login item with a null path.
- Correct the versions of macOS from which the Apple Intelligence restriction keys apply, to match the schema of Apple.
- Fix the sessions of 5 services, which their pages listed as the keys of a condition on a feature flag.
- Fix the Apple Pay check of Safari, which stayed allowed on macOS 27.3: its checkbox reads a newer key.
- Fix the new accounts that started with the services of a deleted account off: each takes a user ID that launchd keeps no overrides for.
- Fix `check` and the dry runs, which reported each record of an account that the machine lacks as an error, not as blocked.
- Fix Finder in each `admin` and `guest` session, which used about 65% of a core: keep the File Provider agent on for these accounts.
- Fix the reads of a file as another account, which failed on the `getcwd` error of the shell when the home folder of the connection is at mode 700.
- Fix the first login of a new account on a server, which stopped at its wallpaper: keep the `mbusertrampoline` daemon and the `mbuseragent` agent of Setup Assistant on.
- Show what each role gets on the roles page, feature by feature: its apps, privacy, security, interface, services, remote access, updates and power.
- Give each record kind of the configuration page an anchor of its own.
- Mark a role that keeps a service off with 🛑, and one that keeps it on with 🔒, on the services page.
- Mark a role that applies a record with ✔️ on the record pages, apart from the ✅ of the `ok` status.
- Highlight the row and the column under the pointer in the role tables of the services, records and roles pages.
- Name the roles that apply each record on its record page, each with its emoji and a link to the roles page.
- Mark the *Off for* field of each service page with 🛑, and link each of its roles to the roles page, after its emoji.
- Link each value of the *Starts* field of a service page to its definition, which names the `launchd` keys behind it.
- Show the terms of code as code in the notes of the records and services, like mSCP rules, keys, daemons and paths, and list values one per line.
- Add the mSCP rules page, which counts the rules of each baseline of mSCP `release_27.1` that the records apply or decline, by role and by section.
- List on the services page the services that a feature flag keeps off, and those that `launchd` starts whatever their override.
- End the page of each service with a link to the new service report form, which opens an issue with that service filled in.
- Title each record on the page of its file with its ID, whose anchor stays the same when the file gets more records.
- Document the optional Screen Recording access of SSH on servers, for screenshots over SSH.
- Document how a third party reaches the desktop of a server through a Tailscale share and Screen Sharing.
- Document how a server keeps Touch ID, and how to enroll or delete a finger at its screen.
- Document a prefix of your own for the launchd jobs and profiles of machine files, apart from the `inframac.` prefix of the records.
- Document the charger that a laptop server needs, and what macOS 27.3 does when the load exceeds it.
- Note what `tailspin`, `revisiond`, `coresymbolicationd` and `logd` keep on the disk, and that macOS 27.2.1 leaves `tailspin` off.
- Note how macOS resets the advertising identifier, how a beta sends analytics, and what the restrictions of Game Center and News leave running.
- Note how a Siri language other than that of the Mac frees the models of Apple Intelligence, and what keeps them on the disk.
- Note that macOS 27.2.1 opens the setup of Continuity Camera as soon as an iPhone comes near.
- List Recents in Finder among the costs of the Spotlight family, as macOS 27.2.1 builds it from a Spotlight search.
- Note where macOS 27.2.1 keeps the login items, the recent items and the shared icon cache, and what `lsregister`, `tmutil` and `purge` do.
- Note that SIP protects the downloads of the Command Line Tools in `/Library/Updates`, but not the earlier versions of documents.
- Note where macOS 27.2.1 keeps the Trash, the crash reports, the iPhone backups, the databases of iCloud Drive and the folder of each account in `/private/var/folders`.
- Note that `purge` needs root, what `dscacheutil -flushcache` empties, and how `aslmanager` expires the store of the Apple System Log.
- Note how SIP marks the paths that it protects, and that a `no-acl` record on a home folder clears the deny lists that macOS sets there.
- Give a role to `com.apple.AMPDevicesAgent`, which syncs and backs up iPhones and iPads.
- Note that the firewall of macOS 27.3 asks about `remotepairingd.xpc`, and about an app whose flow `mDNSResponder` handles, unless it allows signed software by itself.
- Note where macOS 27.3 keeps the personal knowledge graph, and that macOS turns its views back on at each restart.
- Note the key that chooses between Siri AI and Siri Classic, which the binaries of macOS 27.3 carry.
- Note the other features that use the foundation models, and the asset set that their download needs on macOS 27.3.
- Note that the Games app can open when a game controller connects, on macOS 27.3.
- Note that `diskutil apfs purgePurgeable`, which cleaners run, does not exist on macOS 27.3, and where the local snapshots of Time Machine sit.
- Note how an app gets into the Full Disk Access list, and that a new signature clears its grants of Privacy & Security.
- Note that an app signed again ad hoc after a cleanup can stop opening, and the error that dyld then logs.
- Note how a deleted iCloud cache slows Finder, and how `fileproviderctl` checks and repairs the files of a provider.
- Note where macOS 27.3 keeps the aerial wallpapers, the models of Apple Intelligence, the definitions of XProtect and the icon caches of each account.
- Note the wording of the block-all mode of the firewall, why `lsregister` fails in the cask sandbox of Homebrew 7, and when Gatekeeper calls an app damaged.
- Note that a process with full disk access reads the system TCC database without root, on macOS 27.3.
- Note that UTM `5.0.9` ignores its *Running VMs on quit* setting while the `NoQuitConfirmation` record is on.
- Note that Music shows `An unknown error occurred (-9405)` at launch on a server, where the audio services are off.
- Note that no binary of macOS 27.3.1 carries `DSDontWriteUSBStores`, so no key keeps `.DS_Store` off a USB volume.
- Note that Gatekeeper blocks an app whose Developer ID certificate was revoked, with `CSSMERR_TP_CERT_REVOKED` and no XProtect detection.
- Note that Safari 27.2 asks once to confirm the file of the status page, at the first click on its favorite.
- Add the Screen Sharing agent `com.apple.screensharing.liveactivityextra`, which macOS 27.2.1 ships, to the catalog.
- Document macOS menu bar ownership, spacing and autohide behavior, WindowServer screen capture behavior and the Shazam item restriction in the catalog and records.
- Document the macOS 27 Protection Override behavior, and correct the agent start conditions in the catalog.
- Document macOS 27 menu bar reports for status items and assessment assertions.
- Document that a rejected preference write can look successful on macOS 27.3.
- Document a Control Center preference container mismatch on macOS 27.3.1.
- Move the list of the projects read, with their versions, from the benchmark page to `docs/assets/projects-read.csv`.
- Pin the evidence links of a compared project to its newest release, and compare how it and inframac stop the personal knowledge graph.
- Add 8 projects to the read list and the excluded projects of the benchmark page: 5 that manage or hide menu bar items, and 3 developer tools.

## [`0.2.0` (2026-12-18)](https://github.com/kdeldycke/inframac/compare/v0.1.1...v0.2.0)

> [!NOTE]
> `0.2.0` is available on [🐍 PyPI](https://pypi.org/project/inframac/0.2.0/) and [🐙 GitHub](https://github.com/kdeldycke/inframac/releases/tag/v0.2.0).

- Turn off the features of Apple Intelligence on servers with a configuration profile, which holds while SIP is on.
- Write a table that merges key by key, with `-dict-add`, so a change cannot drop the keys of a dictionary that a record does not name.
- Show the Stats CPU, GPU and RAM modules as a line chart and a mini widget, merged in one menu bar item.
- Refresh the order of the menu bar icons, and add the icons of LuLu, Oversight, Tailscale, Claude Desktop and `mpm.app`.
- Keep the fast-user-switcher icon out of the menu bar of an `owner` account.
- Turn off the launch animation of the Dock for the `admin` and `guest` accounts.
- Give 39 more services a role and correct 5 others, mostly from the manual pages of macOS 27.2.1.
- License the project under the GNU General Public License v2 or later, and add a license page.
- Fix the Windows binary, which stopped at start with `ModuleNotFoundError: No module named 'pwd'`.
- Install `inframac` from PyPI in the quick starts, and document its Python matrix, its binaries and its release attestation.
- Add a binaries page that lists the binaries of each release, with their VirusTotal analyses.
- Document the configuration file, and add a contributing page with the development commands.
- Add a sitemap and `robots.txt`, so a crawler reaches every page of the site.
- Take the colors of the 404 page from the logo, and add links to the installation and search pages.
- Link the bare URLs of record comments on the record pages.
- Warn on the installation page that the records of services also act on an older macOS, where a report says a similar set broke the windows of apps.
- Warn in the server tutorial that the built-in screen of a MacBook server stays black, since the role turns `corebrightnessd` off, and show how to light it.
- Add the one-time switch of Screen Sharing in System Settings to the prerequisites of the server tutorial.
- Note in the server tutorial that Reduced Security turns SIP back on, and that iPhone and iPad apps need Full or Reduced Security.
- Note in the server tutorial that macOS 27.2.1 removes a downloaded profile 8 minutes after you open it.
- List on the services page the labels that setup scripts name but macOS 27.2.1 lacks, and the property lists whose label differs from their name.
- Note how macOS deletes the models of Apple Intelligence, why only a profile blocks their downloads, and how each block acts on a macOS update.
- Note where macOS keeps the eligibility for Apple Intelligence, the country of the Mac and the state of Siri, and how `eligibilityd` decides.
- Note where the services of Apple Intelligence log, and a report that Apple Pay stops while SIP is off.
- Note that a service of `mdmclient` lists the profiles of the system with no root, and which declaration turns off Visual Intelligence.
- Note the folders of Biome and Trial, why Notification Center stays on, and reports of what breaks without `contactsd`, `donotdisturbd`, `translationd` or `AirPlayXPCHelper`.
- Note where `assetsubscriptiond` keeps its subscriptions, and that launchd runs a job again after a non-zero exit.
- Note how `spctl`, the Gatekeeper prompts and `atsutil` behave on macOS 27.2.1, which also ignores the row and column keys of Launchpad.
- Note that the Spotlight pane of macOS 27.2.1 opens with the string values of the `owner` record, where a report says 27.0.1 crashed.
- Add the projects read to the benchmark page, with the version read of each, and pin the evidence links of each compared project to that version.

## [`0.1.1` (2026-12-08)](https://github.com/kdeldycke/inframac/compare/v0.1.0...v0.1.1)

> [!NOTE]
> `0.1.1` is available on [🐍 PyPI](https://pypi.org/project/inframac/0.1.1/) and [🐙 GitHub](https://github.com/kdeldycke/inframac/releases/tag/v0.1.1).

- Publish the first release to PyPI: the release of `0.1.0` stopped before its upload.
- Keep the opt-out of Mac analytics: write its consent version, without which macOS deletes the opt-out to ask again.
- Ask for the `sudo` password before the first root read of a local run, without which each root read of the plan failed.
- Add an installation page, which covers the requirements, the development version and the shell completion, then points at the bootstrap tutorial.
- Point the Quick start of the readme at the development version, and give the readme the PyPI badges, the installation page and the docs links.
- Add an emoji to the project description.

## [`0.1.0` (2026-12-08)](https://github.com/kdeldycke/inframac/commits/v0.1.0)

> [!WARNING]
> `0.1.0` is **not available** on 🐍 PyPI.

- Add the `apply`, `check` and `facts` commands, which set up macOS machines from records over SSH or locally, then check them for drift.
- List every record in the table of `apply`, `bootstrap` and `check`, with the records that drift, fail or wait on a step done by hand last.
- Wrap the long values and notes of the report table to the width of the terminal.
- Add the `--skip PATTERN` option to `apply` and `check`, which leaves out the records whose ID matches the glob.
- Add the `skip` key of machine files, which leaves out records of the package, so that a record of the machine file can set the same key.
- Add the `--machine-role` and `--account` options to `apply` and `check`, which set up this Mac without an inventory.
- Add the `versions` command, which prints the versions of inframac and of the tools that it calls, and a bug report form that asks for them.
- Block the `defaults` records of sandboxed apps, like Safari, in a run without full disk access, where macOS hides their values.
- Add the records of the weekly ClamAV scan and of the Proton VPN relaunch at login: each a script, and the LaunchAgent that starts it.
- Show System Settings and the utilities of an administrator in the Dock of the admin account on servers, with no screen saver.
- Save the screenshots and screen recordings of every account to its Downloads folder, not to its Desktop.
- Turn off the interface sounds and the volume feedback of every account, and silence the alerts of the admin and guest accounts.
- Stop servers at the login window after the FileVault unlock, so that no session of their account runs.
- Add the `service` record kind, which turns a launchd service of the system or of an account on or off.
- Add the `spotlight` record kind, which turns the indexing of every volume on or off, and turn Spotlight off on servers.
- Add the `sysctl` record kind, which sets a kernel setting now and at each startup, like the share of memory that the GPU can wire.
- Add the `favorite-server` record kind, which adds a server to the Connect to Server window of Finder, like the share that Time Machine backs up to.
- Give every `admin` and `guest` account a black wallpaper, no widgets, no animation, reduced transparency, and no app that reopens at login.
- Turn the display of servers off after 1 minute without input.
- Add the `charging` record kind, which sets the charge limit of the battery and turns optimized battery charging on or off.
- Stop charging the battery of every Mac at 80%, with optimized battery charging on.
- Set the energy mode of servers to High Power on the charger, and to Automatic on battery and on every desktop.
- Keep servers without High Power Mode out of Low Power Mode, on the charger and on battery.
- End each GUI session of a server idle for 2 hours, of any account, and close its SSH sessions with no traffic for 2 hours.
- Add the `tailscale-serve` record kind, which serves a file or a folder of the machine to its tailnet over HTTP.
- Let a `file` record of a machine file take its content from a file of the controller, with the `source` key.
- Add the `profile` record kind, which checks a configuration profile of the system and waits for someone to install it at the screen.
- Skip the setup panes at the first login of a new account on servers, once their configuration profile is installed.
- Set the system language to English, its formats to English (Europe) and its keyboard layout to ABC, for the accounts with no settings of their own and the keyboard of the login window.
- Keep the keyboard light of servers off, with a script that a LaunchDaemon runs at each start and every 10 minutes.
- Read the domain of a `root = true` defaults record as root, and require `root = true` for a domain under `/var/root`.
- Make the login window repeat keys as fast as the `owner` account.
- Add tutorials for a server, a single-user Mac and a CI machine, and compare a server with SIP on and off.
- Add a tutorial that takes a new Mac from Setup Assistant to the point where inframac takes over.
- Document why inframac has an engine of its own, the tools it was compared with, what a CI image needs, and the open work.
- Start the readme with the one-line setup of a server and of a laptop, then the machine file that tunes each one.
- Add a design page, with a diagram of the TOML files, the CLI and the commands that it calls on each Mac.
- Add a roles page: the policy of each role, a diagram of their inheritance, and the records that each role applies, by kind.
- Add a CLI page with the help screen of each command, and a configuration page for the inventory and the records.
- Add the changelog and the dependency graph to the documentation, with edit links on each page and a copy button on each command.
- Add a logo to the readme and the documentation, with a favicon and a card for social previews.
- Turn off 180 daemons on servers and 365 agents in every `admin` and `guest` account: the services of macOS that they do not need.
- Report, in `lint-records`, each record of a sandboxed app that lacks the `full-disk-access` gate.
- Report two records of one key as a conflict in `lint-records` only when one account of one machine holds both, like a desktop and a server value.
- Add records for 443 macOS settings, with their roles and mSCP rules, and for the base packages, which mpm installs with a cooldown.
- Add the `merge` key of `defaults` records, which sets only the keys of a dictionary, or of the tables of an array, that the record names, like those of a toolbar.
- Add the `item` key of `defaults` records, which merges a value into one table of an array, like the notification settings of one app.
- Add the `once`, `encoding` and `suffix-of` keys of `defaults` records: a value set only where none exists, a JSON or property list blob, and per-account keys.
- Accept a preferences file path that starts with `{home}` as the `domain` of a `defaults` record, like a file in a group container.
- Accept `{macos-version}` in a string value of a `defaults` record, for the version of macOS on the machine.
- Add the `file`, `remote-access` and `power` records, and the `server` role: key-only SSH, a `sudo` rule, Screen Sharing and no sleep.
- Add the `command-line-tools`, `homebrew` and `formula` records: each Mac gets the Command Line Tools, a pinned Homebrew release and mpm before its packages.
- Add the `reboot` and `unlock` commands, which unlock FileVault over SSH with a password from the controller's keychain.
- Mask each secret of a command in the output that the report shows, as the log already does.
- Add the `app-store` and `icloud` checks, which gate a record on the sign-in of its account.
- Add the `external-display` check, for the records of the hardware of a display.
- Add the `after` key, which runs a record after the records of its kind that it names.
- Add the `value-file` key of `defaults` records, for a value that TOML cannot hold, like the Terminal profile it imports.
- Add the `link`, `line` and `sweep` records, for symbolic links, lines of a file and folders to clear.
- Add the `network-service` and `network-order` records, which find a network service by its name or its MAC address.
- Add the `capture`, `learn` and `lint-records` commands, which compare a machine with the records, turn a change made by hand into records, and check the records.
- Use the bundle ID of the App Store, Spotlight and Terminal as their domain, in its case.
- Add the `keychain`, `json`, `login-item`, `no-acl` and `checkout` records, with the login items, the Claude settings and the dotfiles check.
- Read records from a machine file of the inventory, which apply to that machine alone, for the values that must stay private.
- Add the `machine-name` records, which name each Mac after its file in the inventory, on the network, at the screen and for file sharing.
- Add the `authorization` records, which keep the screen unlock rule that Touch ID needs and lock the system-wide panes of System Settings.
- Add the `time-machine`, `time-machine-destination` and `time-machine-exclusion` records, for automatic backups, network shares and fixed-path exclusions.
- Add the `tailscale` record, which runs `tailscaled` on a server and reports a node that is not logged in.
- Open a new connection after a change as root on a remote machine, and fail the run when the change refuses new connections.
- Add the `bootstrap` command, which pins the host key of a new machine, installs the controller's key and the `sudo` rule with the account's password, then the key-only `sshd` file and the names.
- Add the `closed` key of `defaults` records, which waits for a process of the account that writes its domain back from memory, like the daemon of a device driver.
- Refuse a `defaults` record with `root = true` whose domain is not the path of a file.
- Report a change that ends blocked on a step done by hand, like the login of a Tailscale node, as blocked, not failed.
- Skip a `power` record whose setting the Mac lacks, like the wake for network access of a virtual machine.
- Create the missing folder of a `file` or `json` record, like `~/.local/bin` in a new account.
- Keep the mode, owner and group of a file that a `defaults` record writes as root, so that the account of the connection can read it back.
- Add the `enabled` and `wifi-power` keys of `network-service` records, which turn a service or a Wi-Fi radio on or off.
- Turn off the Wi-Fi and Thunderbolt Bridge services and the Wi-Fi radio of servers, so that no account joins a nearby network.
- Add the `account` record kind, which creates each account of the machine file that the Mac lacks, then applies its records in the same run.
- Add the `full-name` key of the accounts of a machine file, the name that the login window shows.
- Turn off the automatic download and install of updates on servers, whose owner installs them by hand.
- Add the `update` command, which lists the updates that a machine can install, and installs them with `--install`.
- Add a catalog of the 953 services of macOS 15 to 27 in 38 families, with what starts each one, and its page in the docs.
- Add a page for each service of the catalog, with its facts, the notes below its table, and a warning where SIP keeps it on.
- Note on the page of a service what it does, what breaks without it, and the memory it held on a server.
- Mark on the services page the roles that turn each service on or off, in a column per role, under the emoji of the role.
- Add a records page, and a page for each file of records with the notes and the TOML of each record, and the roles that apply it.
- Add the `services` command, which lists the services that run on a machine by family, with their memory.
- Add the `lint-services` command, which compares the services of a Mac with the catalog, and a weekly scan of the macOS runners.
- Make the home folder of the admin account of servers private, as those of the guests.
- Turn off the background services of consumer features in each guest session of a server too.
- Stop servers from reopening at login the apps left open at the last logout.
- Add the `filevault-user` record kind, and take the guests of servers out of FileVault, so that only an administrator unlocks the disk.
- Show only System Settings in the Dock and hide the desktop widgets of the guests of servers too.
- Turn off the notifications of Tips for the admin account and the guests of servers.
- Turn off the services of Wallet, location and Find My, Messages, FaceTime and Continuity, Contacts and the other personal data apps, and Home on servers.
- Add a benchmark page that compares inframac with 12 tools that set up or check Macs, with the evidence of each cell.
- Turn off the guest access to the SMB shares of every Mac, as the mSCP rule `system_settings_guest_access_smb_disable` asks.
- Note which services macOS 27.2.1 ships off, and the defaults of its guest access, screen lock and printer sharing.
- Turn off the analytics of Homebrew for every account of every Mac, in `/etc/homebrew/brew.env`.

## [`0.0.1` (2026-12-08)](https://github.com/kdeldycke/inframac/commits/812a86b)

> [!CAUTION]
> `0.0.1` has been [yanked from PyPI](https://pypi.org/project/inframac/0.0.1/): Placeholder while fixing the next release.

- Hold the name on PyPI with a placeholder that installs nothing.
