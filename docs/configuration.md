# {octicon}`sliders` Configuration

## Configuration file

The configuration file holds the defaults of the commands. inframac reads the first file that it can parse in `~/Library/Application Support/inframac/`, like `config.toml`, and each key of its `[inframac]` table takes the name of an option:

```toml
[inframac]
inventory = "~/inventory"
```

A command-line option wins over its environment variable, and both win over the key of the file. `--config` reads another file, a glob pattern of files or a URL, and `--no-config` reads none. `--validate-config` reports a file that it cannot parse, and exits:

```shell-session
$ inframac --validate-config ~/Library/Application\ Support/inframac/config.toml
```

The [configuration discovery page](https://kdeldycke.github.io/click-extra/config-discovery.html) of click-extra documents the search path and the supported formats.

## Inventory

The inventory is a folder of TOML files, one per machine, kept outside any public repository. Pass it with `--inventory`, the `INFRAMAC_INVENTORY` variable, or the `inventory` key of the configuration file.

```toml
roles = ["server"]
transport = "ssh"
host = "orchard-mac"

[[accounts]]
name = "alice"
roles = ["admin"]
password = "keychain:orchard-mac-alice"

[unlock]
host = "orchard-mac-unlock"
password = "keychain:orchard-mac-alice"
```

`host` is a `Host` alias of the controller's SSH configuration: the transport runs `/usr/bin/ssh`, which applies that configuration as written. `transport = "local"` marks the controller itself.

On macOS 27.3.1, the crypto policy of macOS makes `/usr/bin/ssh` take a key exchange that is not post-quantum. A `KexAlgorithms` line in the SSH configuration changes it: see [`com.openssh.sshd`](services/com.openssh.sshd.md).

```{todo}
Support the `ssh` of Homebrew beside `/usr/bin/ssh`, and test the two on a controller that has both:

- Probe each client with `ssh -V`. On macOS 27.3.1, `/usr/bin/ssh` prints `OpenSSH_10.6p1, LibreSSL 3.3.6`, and `/opt/homebrew/bin/ssh` prints `OpenSSH_10.6p2, OpenSSL 4.1.1 1 Dec 2026`.
- Run the client with the most recent version.
- When that client fails, run the other one, and log the client that each run used. On macOS 27.3.1, the client of Homebrew stops on a `UseKeychain` line with `Bad configuration option: usekeychain`, where `/usr/bin/ssh` accepts it. `ssh -G` finds that failure with exit code 255, and opens no connection.
```

The `password` of an account names its password in the controller's login keychain. `bootstrap` types it for the first connection and the first `sudo`, through `SSH_ASKPASS` and the stdin of `sudo -S`: the password never enters a command line or a log. An `account` record creates a missing account with it, on the stdin of `sysadminctl`, and with its `full-name`, the name that the login window shows.

`ssh-keys` lists the public keys that log in to the account over SSH, one line of a `.pub` file each: the `authorized-keys` record of a guest writes them to its `~/.ssh/authorized_keys`, and no other key logs in. `locked = true` disables the password of the account, so it logs in neither at the screen nor over SSH, with a key or not. The [`account` commands](tutorials/server.md#guest-accounts) write these keys for you, in a block of the machine file:

```toml
# >>> inframac account bob
# Written by the inframac account commands: change it with them.
[[accounts]]
name = "bob"
full-name = "Bob Apple"
roles = ["guest"]
ssh-keys = [
  "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOrangeTreeInTheGardenOfTheBakery00000000 bob@laptop",
]
locked = false

[[remote-access-account]]
service = "remote-login"
account = "bob"
allowed = true
roles = ["server"]
# <<< inframac account bob
```

They change that block alone, between its two marker lines, and keep the rest of the file as it is.

The `unlock` table serves `reboot` and `unlock`. macOS 26 and later run an `sshd` before FileVault unlocks the volume, and a password login there unlocks it (`man apple_ssh_and_filevault`). Apple's [Intro to FileVault](https://support.apple.com/guide/deployment/intro-to-filevault-dep82064ec40/web) says that this works on a Mac with Apple silicon, when Remote Login is on and a network connection is available. `host` is the SSH alias of that `sshd`, which takes passwords only. `password` names the password of its account in the controller's login keychain, as `keychain:SERVICE` or `keychain:SERVICE/ACCOUNT`: `ssh` reads it through `SSH_ASKPASS`, so the password never enters a command line or a log. Before a restart, `reboot` and `update --install` open a connection to the address of that alias, where the `sshd` of the running system listens too. They refuse the restart when nothing answers: from that network, the unlock could not reach the Mac, and FileVault would keep it locked.

On macOS 27.3.1, the manual page of `fdesetup` says that `fdesetup authrestart`, as root on the Mac, restarts it and skips the unlock of the next startup. It asks for a password that unlocks the volume, works only where `fdesetup supportsauthrestart` prints `true`, and keeps a copy of the unlock key in memory, and on some Macs in the System Management Controller, until that startup.

The same manual page says that `-delayminutes` delays the restart by a number of minutes, with `0` for at once and `-1` for never. A report of 2016 proposes `-1` so that a later restart by the usual means skips the unlock: no test checked it. With `-inputplist`, `fdesetup` reads the `Username` and `Password` keys of a property list on its standard input. A report on macOS 10.13 with APFS says that `fdesetup authrestart -inputplist` failed with `Error: Unable to restart (error = -54).` when the list held the personal recovery key in `Password` and no `Username`, and worked with the name and the password of an account.

A report on macOS 26.0.1 shows the messages of the `sshd` before the unlock. Before its `Password:` prompt, it printed `This system is locked. To unlock it, use a local account name and password. Once successfully unlocked, you will be able to connect normally.` After the password, it printed `System successfully unlocked. You may now use SSH to authenticate normally.`, refused the login and closed the connection. A later report on macOS 26 shows an `sshd` that gave its version as `OpenSSH_10.2`, with the `Password:` prompt alone. Another report says that the Mac did not always print the message of success before that `sshd` stopped answering. `unlock` reads the result from the probes that follow the login, and ignores the output of `ssh`.

On a laptop under macOS 27.3.1 with Remote Login on, the `sshd` before the unlock presented the host keys of the running system: `ssh-keyscan` read the same ED25519, ECDSA and RSA keys there as in `/etc/ssh` once the Mac started. `/System/Volumes/Preboot/{UUID}/var/db/sshd/` held the same public keys, beside the private keys in `.enc` files. On a desktop with macOS 27.3.1 and Remote Login off, the Preboot volume held no such folder.

A `status-page` table puts steps above the report on the [status page](cli.md#status-page) of the machine, for someone at its screen, like the steps of [Desktop access for a third party](tutorials/server.md#desktop-access-for-a-third-party). `title` is the heading of the steps, and `steps` lists them in order. Text between backticks shows as code:

```toml
[status-page]
title = "Before you leave"
steps = [
  "Water the basil on the desk.",
  "Lock the door with the `brass` key.",
]
```

A `guest-page` key names the web page that the guests of the machine follow, like a page that the machine serves to its tailnet. The message that `inframac account add` prints for a new guest sends them there, in place of the steps of SSH and Screen Sharing. On a server, Safari also opens it in each new window, for every account: a record names it as `{guest-page}`. Like `host`, it goes above the first table of the file:

```toml
guest-page = "http://orchard-mac.tail1234.ts.net:8080/"
```

A machine file can also hold records, as arrays of tables like `[[defaults]]`, which apply to that machine alone, on top of the records of the package. A value that names a person, a device or a network stays there, out of the public records:

```toml
[[defaults]]
domain = "/Library/Preferences/com.apple.loginwindow"
key = "LoginwindowText"
value = "Found this Mac? Call the bakery."
root = true
roles = ["base"]
```

Name each `launchd` job and each profile that a machine file adds with a prefix of your own, like `com.alice.` for the files of Alice. Name the file of a LaunchAgent after its label. The records of the package keep the `inframac.` prefix for theirs. A name alone then tells which jobs and profiles are yours: in `launchctl list`, in `sudo profiles list`, and in the Record column of the report.

`skip` leaves out records of the package, by glob patterns of the IDs that the Record column of the report shows, like `--skip`. The machine then keeps the value it has, or takes the value of a record of the machine file for the same key. Here, the Dock of the `owner` account goes back to the default of macOS, which shows it at all times:

```toml
skip = ["defaults:com.apple.dock:autohide"]

[[defaults]]
domain = "com.apple.dock"
key = "autohide"
absent = true
roles = ["owner"]
restart = ["Dock"]
```

A pattern that names no record of the package is an error, and the machine does not run. A pattern that names only [retired records](#records) prints a warning, and the machine runs. It is an error when a successor replaces one of them: name the successor instead.

`revive` runs retired records of the package again, by the same patterns, like on a Mac whose version of macOS still reads their keys. The report adds the release that retired each one, and the results of its tests. A pattern that names no retired record is an error:

```toml
revive = [
  "defaults:/Library/Preferences/com.apple.SoftwareUpdate:AutomaticallyInstallAppUpdates",
]
```

## Roles

Each machine and each account takes roles, which pick its records and how far they go: see [Roles](roles.md).

## Records

A record holds one piece of desired state. The records ship with the package, in `inframac/data/records/`:

```toml
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]
```

```{container} wrap-code
(kind-account)=
[`account`](#kind-account)
: An account of the machine file, of the kind its roles give: a missing one is created with its password.

(kind-filevault-user)=
[`filevault-user`](#kind-filevault-user)
: An account that unlocks FileVault at startup: a record takes one out, never in.

(kind-command-line-tools)=
[`command-line-tools`](#kind-command-line-tools)
: The newest Command Line Tools that `softwareupdate` offers.

(kind-homebrew)=
[`homebrew`](#kind-homebrew)
: Homebrew, from the installer package of a pinned release, checked against its SHA-256.

(kind-homebrew-tap)=
[`homebrew-tap`](#kind-homebrew-tap)
: A tap of Homebrew outside the official ones, and the formulae and casks of it that Homebrew trusts.

(kind-formula)=
[`formula`](#kind-formula)
: One Homebrew formula, like mpm.

(kind-packages)=
[`packages`](#kind-packages)
: The packages of an mpm file, installed or upgraded to their version at least, with a cooldown on their release age.

(kind-file)=
[`file`](#kind-file)
: The content, mode and owner of a file, written through a checked temporary file. A machine file can name a `source` on the controller.

(kind-line)=
[`line`](#kind-line)
: A line that a file holds, appended after a final newline.

(kind-link)=
[`link`](#kind-link)
: A symbolic link to a path, or to the one match of a pattern, replaced in one rename.

(kind-sweep)=
[`sweep`](#kind-sweep)
: A folder that holds no file older than its `age`, 30 days by default, whose name matches a pattern. With `folders = true`, it holds no such folder. The walk stays on its volume.

(kind-no-acl)=
[`no-acl`](#kind-no-acl)
: A folder whose tree holds no access control list, like data restored from Time Machine.

(kind-remote-access)=
[`remote-access`](#kind-remote-access)
: Remote Login or Screen Sharing, on or off.

(kind-remote-access-account)=
[`remote-access-account`](#kind-remote-access-account)
: An account that Remote Login or Screen Sharing lets in, or keeps out, through the access list of the service.

(kind-authorized-keys)=
[`authorized-keys`](#kind-authorized-keys)
: The SSH keys that log in to a guest: the `ssh-keys` of its account in the machine file.

(kind-spotlight)=
[`spotlight`](#kind-spotlight)
: Whether Spotlight indexes the volumes of the machine, through `mdutil` on all of them.

(kind-service)=
[`service`](#kind-service)
: A `launchd` service of the system or of an account, on or off: disabled, then stopped. A macOS service stays ✋ blocked while SIP is on.

(kind-machine-name)=
[`machine-name`](#kind-machine-name)
: One name of the machine, which defaults to its name in the inventory.

(kind-authorization)=
[`authorization`](#kind-authorization)
: A right of the authorization database: a rule by name, or keys of its definition.

(kind-profile)=
[`profile`](#kind-profile)
: A configuration profile of the system: a missing one waits for someone to install it at the screen.

(kind-privacy)=
[`privacy`](#kind-privacy)
: An access of Privacy & Security, like Screen Recording: a missing one waits for someone to grant it at the screen.

(kind-power)=
[`power`](#kind-power)
: One `pmset` setting that the Mac has, for the charger, the battery, or both.

(kind-charging)=
[`charging`](#kind-charging)
: The charge limit of the battery, from 80% to 100%, or whether optimized battery charging is on.

(kind-display)=
[`display`](#kind-display)
: The automatic brightness of the screens that have a light sensor: the external ones, or the built-in one.

(kind-location-service)=
[`location-service`](#kind-location-service)
: Whether a System Service of Location Services may use the location, like Mac Analytics.

(kind-time-zone)=
[`time-zone`](#kind-time-zone)
: Whether macOS sets the time zone from the location of the Mac, through `timed`.

(kind-sysctl)=
[`sysctl`](#kind-sysctl)
: A kernel setting, set now with `sysctl -w`, and at each startup by a LaunchDaemon.

(kind-nvram)=
[`nvram`](#kind-nvram)
: A variable of the firmware, like the one that turns off the startup chime, which lasts across restarts.

(kind-time-machine)=
[`time-machine`](#kind-time-machine)
: Whether Time Machine backs up on its own.

(kind-time-machine-destination)=
[`time-machine-destination`](#kind-time-machine-destination)
: A network share that Time Machine backs up to: a missing one goes in with the password of the share from the keychain, or waits for System Settings to add it.

(kind-time-machine-exclusion)=
[`time-machine-exclusion`](#kind-time-machine-exclusion)
: A fixed path that backups leave out, even before it exists.

(kind-network-service)=
[`network-service`](#kind-network-service)
: Whether services are on, their DNS servers, search domains and routes, and the power of Wi-Fi, found by name or MAC address.

(kind-network-order)=
[`network-order`](#kind-network-order)
: The order of the network services.

(kind-tailscale)=
[`tailscale`](#kind-tailscale)
: The `tailscaled` system service of the Homebrew formula, logged in to its tailnet.

(kind-tailscale-serve)=
[`tailscale-serve`](#kind-tailscale-serve)
: A file or a folder that `tailscaled` serves to the tailnet over HTTP.

(kind-tailscale-share)=
[`tailscale-share`](#kind-tailscale-share)
: The machine, shared with the tailnet login of a guest through the Tailscale API: an invite that the guest accepts.

(kind-tailnet-lock-node)=
[`tailnet-lock-node`](#kind-tailnet-lock-node)
: A device of a guest, signed from the controller for Tailnet Lock, once the machine lists it as locked out.

(kind-keychain)=
[`keychain`](#kind-keychain)
: A generic password of the login keychain, from the keychain of the controller.

(kind-container)=
[`container`](#kind-container)
: The container of a sandboxed app: the app opens once in the background, then quits. With `launch = false`, the record creates the preferences folder alone, which the app takes at its first start.

(kind-defaults)=
[`defaults`](#kind-defaults)
: One key of a preferences domain, or of a domain inside an app container.

(kind-json)=
[`json`](#kind-json)
: Keys of a JSON file, set without touching the others.

(kind-chromium-extension)=
[`chromium-extension`](#kind-chromium-extension)
: An extension of Helium, from a pinned zip, the Chrome Web Store or Helium itself, with its switches, storage and uBlock Origin lists.

(kind-app-extension)=
[`app-extension`](#kind-app-extension)
: The switch of an app extension in System Settings for an account, like the AutoFill of a password manager.

(kind-login-item)=
[`login-item`](#kind-login-item)
: An app that opens when the account logs in, or one whose login item goes, like one that a deleted app left.

(kind-favorite-server)=
[`favorite-server`](#kind-favorite-server)
: A server in the Connect to Server window of Finder: a missing one waits for the account to log in at the screen.

(kind-safari-bookmark)=
[`safari-bookmark`](#kind-safari-bookmark)
: A bookmark in the Favorites of Safari, with its title: a missing one waits until Safari quits, as Safari writes its bookmarks itself.

(kind-screen-sharing-connection)=
[`screen-sharing-connection`](#kind-screen-sharing-connection)
: A Mac in the connection list of Screen Sharing, with its name, the account to sign in with, and a group of the sidebar to list it in.

(kind-lulu-rule)=
[`lulu-rule`](#kind-lulu-rule)
: A rule of the LuLu firewall that allows or blocks a signed program, added once: a rule that the person changes in LuLu stays.

(kind-checkout)=
[`checkout`](#kind-checkout)
: A git checkout that a run must leave as it found it.
```

The kinds run in that order: the accounts come first, then the Command Line Tools, Homebrew and mpm before the packages they install, the files of the system go in before the services that read them, the first launch of an app creates its container, then the settings go in. Every record takes these keys:

| Key         | Meaning                                                                                        |
| :---------- | :--------------------------------------------------------------------------------------------- |
| `roles`     | The roles that apply the record.                                                               |
| `when`      | Facts that must hold, or the record is ➖ skipped.                                             |
| `gates`     | Facts that must hold, or the record is ✋ blocked and the report names the step to do by hand. |
| `macos`     | The macOS versions the record applies to, like `>=27.2.1`.                                     |
| `mscp`      | The mSCP rule the record implements, like `os_bonjour_disable`.                                |
| `root`      | Write as root, like a key of `/Library/Preferences/`.                                          |
| `after`     | IDs of records of the same kind that run before this one, as patterns.                         |
| `retired`   | The release of inframac that retired the record, like `0.4.0`: no run applies it.              |
| `successor` | The ID of the record that replaces a retired record.                                           |
| `tested`    | The result of each test of the record on a Mac, by macOS version: `works` or `ignored`.        |

Two records that set the same key on the same account are an error. Two merged `defaults` records can share a key when their tables name different keys, like the icon view and the list view of `StandardViewSettings` in `com.apple.finder`. A merged record can also take a `seed` table: the write adds its keys where the domain lacks them, like the dates that an app stamps at each use. The record never compares their values.

A record that a test on a Mac revised stays in its file, retired, with the results of its tests. The record keeps its ID and its notes, so a later test on another version of macOS can check it again, and a machine file can run it again with `revive`:

```toml
[[defaults]]
domain = "org.example.weather"
key = "Radar"
value = true
roles = ["owner"]
retired = "0.4.0"
tested = { "27.2.1" = "ignored" }
```

[`inframac/data/keys.toml`](https://github.com/kdeldycke/inframac/blob/main/inframac/data/keys.toml) lists the keys of the `defaults` records of Apple domains that a scan judged, retired records included. For each key, it gives the versions of macOS whose system binaries carry it, and the versions whose binaries lack it. A key that the binaries lack is likely gone from that version, so `check` and `apply` add a note to each record of such a key, which names the scanned version nearest to the macOS of the machine. A record that deletes its key gets no note. On macOS 27.3.1, the binaries lack `AutomaticallyInstallAppUpdates`, the key of the retired records of the App Store. To scan another version of macOS, run `inframac lint-records --save keys.json` on a Mac with the Command Line Tools. The file holds no path, account or host name. `lint-records --load keys.json --update`, in a checkout of inframac, merges it into `keys.toml`.

On macOS 27.2.1, `cfprefsd` rejects the write of a sandboxed app outside its container, like a key of the global domain: it logs that such a write "requires user-preference-write or file-write-data sandbox access". `CFPreferencesAppSynchronize` then returns false, but the getter of that app still returns the unsaved value. A fresh process reads what `cfprefsd` saved, so a record reads its domain with `defaults export`, in a new process.

A domain in a group container takes its full path, like `{home}/Library/Group Containers/group.com.apple.controlcenter/Library/Preferences/group.com.apple.controlcenter`. On macOS 27.2.1, Control Center holds that group in its `com.apple.security.application-groups` entitlement, and keeps `trackedApplications` in the group container. `defaults` holds no such entitlement: given the name `group.com.apple.controlcenter` alone, it reads and writes `~/Library/Preferences/group.com.apple.controlcenter.plist`, which holds none of these keys. A preferences tool of March 2024 says that its reads through `UserDefaults` do not reach the preferences of a sandboxed app in its container either. On a server under macOS 27.3.1, `defaults write com.apple.TextEdit` wrote into the container of TextEdit, once the app had made it. A process with no sandbox then read nil for that key, through `UserDefaults` and through `CFPreferencesCopyAppValue`.

`defaults` also takes the name of an app in place of a domain, with `-app`, as its manual page says. On macOS 27.3.1, in a process with full disk access, `defaults read -app Safari`, `defaults read com.apple.Safari` and a read through the path of the file in the container of Safari printed the same keys. `-app` also found the apps of `/System/Applications` and of its `Utilities` folder, like TextEdit and Activity Monitor. For Finder and Archive Utility, which sit in `/System/Library/CoreServices`, it printed an error like `Error: Couldn't find an application named "Finder"; defaults unchanged`. A report on macOS 10.14 says that `defaults read -app Safari` printed the keys of `~/Library/Preferences/com.apple.Safari.plist`, which Safari no longer read. A reply says that `-app` finds only the apps of `/Applications` and `~/Applications`, or linked there, and another that it does not find Finder. Other reports on that version say that `defaults` read and wrote the containers of Safari and Mail once the terminal app had full disk access. Without it, `ls` in `~/Library/Containers/com.apple.mail` printed `ls: cannot open directory '.': Operation not permitted`.

The manual page of `defaults` names the global domain `NSGlobalDomain`, `-g` or `-globalDomain`, and the records name it `NSGlobalDomain`. On macOS 27.3.1, `defaults` also takes `kCFPreferencesAnyApplication`, a name that some setup scripts write. It exports the same property list, and an error of `defaults read -g` names the domain `kCFPreferencesAnyApplication`. It also reads the global domain through `.GlobalPreferences`, the name of its file, which a setup script of 2023 writes: `defaults read .GlobalPreferences AppleKeyboardUIMode` printed the value of `defaults read -g AppleKeyboardUIMode`. On a server under macOS 27.3.1, a write through that name reached the global domain. On macOS 27.3.1, the binary of `defaults` also carries `Apple Global Domain`, the name that a dotfiles repository of 2022 gives the global domain: `defaults read "Apple Global Domain" AppleLocale` printed the value of `defaults read -g AppleLocale`. A write through that name also reached the global domain. A report of December 2025 on macOS 15.7.1 shows that `defaults read` with no domain prints the global domain under that name. Through the preferences API of CoreFoundation, the global domain is `kCFPreferencesAnyApplication`. A setup engine of September 2026 says that this API takes `NSGlobalDomain` as the ID of an app like any other. Its write through that ID went to `~/Library/Preferences/NSGlobalDomain.plist`, and no global setting took effect. On a server under macOS 27.3.1, `CFPreferencesSetAppValue` with the ID `NSGlobalDomain` also wrote that file. `defaults read -g` did not find the key.

On macOS 27.3.1, `defaults` matches `NSGlobalDomain`, `-g`, `-globalDomain`, `kCFPreferencesAnyApplication` and `Apple Global Domain` with their case. `defaults read NSGlobalDOmain AppleShowAllExtensions` printed `Error: Domain 'NSGlobalDOmain' not found.` and exited with 1, where the read through `NSGlobalDomain` printed the value. `nsglobaldomain`, `-G`, `-globaldomain`, `kcfpreferencesanyapplication` and `apple global domain` failed in the same way. `.globalpreferences` read the global domain, like `.GlobalPreferences`. A setup playbook of 2017 wrote `AppleShowAllExtensions` through `NSGlobalDOmain`, and fixed the case two days later. On a server under macOS 27.3.1, `defaults write NSGlobalDOmain` exited with 0 and wrote a new file, `NSGlobalDOmain.plist`. `defaults read -g` did not find the key.

On macOS 27.3.1, `defaults read com.apple.symbolichotkeys.plist` printed the same dictionary as `defaults read com.apple.symbolichotkeys`. The manual page of `defaults` says only that a domain given as a path can end in `.plist` or not. A setup script of 2023 writes `AppleSymbolicHotKeys` through the name with `.plist`. In 2020, another setup script wrote `ActivityAdvertisingAllowed` and `ActivityReceivingAllowed` with `-currentHost` through `com.apple.coreservices.useractivityd.plist`. Its fix for a Handoff box that stayed off in the General pane drops the `.plist` from that name. On a server under macOS 27.3.1, a write through a name with `.plist` reached the file of the name without it. This held with and without `-currentHost`.

On macOS 27.3.1, the manual page of `defaults` also warns that a later major release limits the command to the domains of preferences, and moves the tools for other property lists to another program. A setup script of 2025 reads the version of each app that it installs with `defaults read` of the `Info.plist` of the app, for the key `CFBundleShortVersionString`. On that version, such a read of the `Info.plist` of TextEdit printed `1.21`. So did `plutil -extract CFBundleShortVersionString raw -o - {path}`, and the manual page of `plutil` dates the `raw` format from macOS 12.

On macOS 27.3.1, `defaults -currentHost write` with a path added the host UUID to the name of the file, also in a scratch folder not named `ByHost`. It first dropped a `.plist` at the end of the path, so `org.example.pear.plist` became `org.example.pear.{uuid}.plist`. Without `-currentHost`, it added no host UUID, also in a scratch folder named `ByHost` under `Library/Preferences`, and a path that ends in `.plist` got no second `.plist`. A setup script of 2022 writes four keys of Control Center, like `BatteryShowPercentage`, through `~/Library/Preferences/ByHost/com.apple.controlcenter.plist`, with no `-currentHost`. On a server under macOS 27.3.1, such a write in the `ByHost` folder of the account added the host UUID to the name of the file. `defaults -currentHost read` then read the key. Reports on OS X 10.9 say that, in that folder, a write through `~/Library/Preferences/ByHost/com.apple.systemuiserver` with no `-currentHost` made `com.apple.systemuiserver.{uuid}.plist`. A glob of the shell, `com.apple.systemuiserver.*`, that matched no file reached `defaults` as it was, and made `com.apple.systemuiserver.*.{uuid}.plist`. A report of 2014 shows `Could not write domain` for each file of a loop over that glob. Its `ByHost` folder was a link to a folder that a sync app shared, and the name of each file held two host UUIDs, three times each.

On a Mac under macOS 27.3.1, the name of each file of `~/Library/Preferences/ByHost` carried the `IOPlatformUUID` that `ioreg -rd1 -c IOPlatformExpertDevice` prints. A login script of 2019 uses the last 12 digits of that UUID, in lowercase, when the UUID starts with `00000000-0000-1000-8000-`. No test checked that rule.

Without `-currentHost`, `defaults` reads and writes the domain of any host. With it, `defaults` reads and writes the domain of the current host. Its manual page puts the flag before the verb, like `defaults -currentHost read`. On macOS 27.3.1, `defaults` took the flag after the verb as the name of a domain: `defaults read -currentHost com.apple.screensaver idleTime` printed `Error: Domain '-currentHost' not found.` and exited with 1. Apple's [guide to the preference domains](https://developer.apple.com/library/archive/documentation/CoreFoundation/Conceptual/CFPreferences/Concepts/PreferenceDomains.html) lists the domains in the order that `CFPreferencesCopyAppValue` searches them until it finds a key. The domain of the current host comes before the domain of any host. So where both hold a key, an app that reads it this way gets the value of the current host. A setup engine of April 2026, which names no version of macOS, says that the Dock reads the domain of the current host first. It says that a write to the domain of any host has no effect on the Dock while the domain of the current host holds the key. It also says that `defaults` and System Settings write the keys of the Dock to the domain of any host. On a laptop under macOS 27.3.1, with `autohide` at `true` in the domain of any host and at `false` in the domain of the current host, the Dock stayed in view, and System Settings showed *Automatically hide and show the Dock* on. So a record of a domain of any host, by name, also reads the domain of the current host. Where that domain holds the key at another value, the record is a change, and `apply` deletes the key there. On that laptop, once `apply` deleted the key and started the Dock again, the Dock hid.

In a comment of November 2025, which names no version of macOS, that engine also says that the Dock writes its preferences when it quits. It says that a key that another process writes while the Dock runs is then lost. So that engine stops the Dock with `SIGKILL` before it saves the new keys. A record with `restart = ["Dock"]` writes its key while the Dock runs, then runs `killall Dock`, which sends `SIGTERM`. A report of April 2026 hid the Dock with `defaults write com.apple.dock autohide -bool true`, then `killall Dock`. On a laptop under macOS 27.3.1, a drag of the divider of the Dock set `tilesize` to `128.0`. `apply` of `defaults:com.apple.dock:tilesize` then wrote `52.0` while the Dock ran, and started the Dock again: once the Dock ran again, the key held `52.0`, not the size of the drag.

In the SDK of macOS 27.3, `NSUserDefaults.h` also lists the domains in the order that an app searches them for a key. It puts first the managed preferences, which a configuration profile or a device management server sets. An app cannot write these keys, and `objectIsForcedForKey:` returns `YES` for each of them: the header asks the app to turn off the controls that change such a key. On macOS 27.3.1, `defaults` does not read the managed preferences through the name of a domain. Where those of an account held `limitWebProxies` of `com.apple.familycontrols.contentfilter`, `defaults read` of that domain printed `Error: Domain 'com.apple.familycontrols.contentfilter' not found.`, and `defaults export` printed an empty dictionary. `NSUserDefaults` read the key, and `objectIsForcedForKey:` returned `YES`. Through the path of the file, in the folder of the account under `/Library/Managed Preferences`, `defaults read` printed the key. So `check` does not see a key that the managed preferences force, and the app reads that value, whatever value a record writes.

On a Mac under macOS 27.3.1, `defaults read com.apple.Dock tilesize` and `defaults read com.apple.dock tilesize` gave the same value, and `~/Library/Preferences` held the file in lowercase, `com.apple.dock.plist`. In the same way, the records name `com.apple.AppStore` and setup scripts `com.apple.appstore`: both names read the keys of `com.apple.appstore.plist`. A setup script of 2026 says that macOS ignored its write of `FXPreferredViewStyle` through `com.apple.Finder`, and moves the write to `com.apple.finder`. Another setup script of 2026 says the same of `com.apple.terminal`: a write through that name succeeds, and Terminal does not read it. It writes `com.apple.Terminal`, and on a laptop under macOS 27.3.1, `~/Library/Preferences` held `com.apple.Terminal.plist`. A list of `defaults` commands says the same of `com.apple.safari` from macOS 13, and writes `com.apple.Safari` from August 2023. A cleaner of December 2026 says the same of `com.apple.spotlight`: while Spotlight holds `com.apple.Spotlight`, a read through the lowercase name finds none of its rules, and a write through it reaches the file but not Spotlight. On a laptop under macOS 27.3.1, while no process named `Spotlight` ran, `defaults read com.apple.spotlight` printed the same 103 lines as `defaults read com.apple.Spotlight`. A report on macOS 26.5 read the rules of Spotlight through the lowercase name. A report on OS X 10.8 says that a write of `AppleShowAllFiles` or `CreateDesktop` through `com.apple.Finder` reached Finder at random after `killall Finder`, unless about 30 seconds passed between the write and the restart. A reply says that a write through `com.apple.finder` fixed it. An answer of Apple to the report of that bug says that the build 13A603 of OS X 10.9 fixes it. On a laptop under macOS 27.3.1, whose volume ignores case, a write of `FXPreferredViewStyle` at `clmv` through `com.apple.Finder` reached `com.apple.finder.plist`, and both names read `clmv`. Once Finder started again, a new folder opened in column view. After a write of `icnv` through `com.apple.finder` and a restart, the next new folder opened in icon view. No test checked a Mac whose volume is case-sensitive.

On macOS 27.3.1, `defaults` reads the same domain in the session of an account when `HOME` names another folder. With `HOME` and `CFFIXED_USER_HOME` set to an empty folder, `defaults read com.apple.dock` printed the same keys as without them. In 2018, for macOS 10.14, a setup script added `sudo` to its write of `reduceTransparency` in `com.apple.universalaccess`. Under `sudo`, `defaults` runs as root. So that write does not go to the domain of the account, even where `sudo` keeps the `HOME` of the account. A preferences tool says in notes of May 2018 that a write under `sudo` through the name `com.apple.PowerManagement` did not change the file of that domain in `/Library/Preferences`, and that a write through the path of the file did. On a server under macOS 27.3.1, `defaults read` under `sudo` did not find a domain of the account, also with `HOME` set to the home of the account. It read `com.apple.PowerManagement` through the path of its file in `/Library/Preferences`, not through the name. No test checked where a write under `sudo` goes.

On macOS 27.3.1, the manual page of `defaults` says that a value with no type flag is a string. So `defaults write com.apple.desktopservices DSDontWriteNetworkStores true`, as some setup scripts write it, stores the string `true`, and `check` reports it as a change from the boolean of the record. A test on macOS 27.3.1 read string values from a scratch property list with `CFPreferencesGetAppBooleanValue` and with the `boolForKey:` method of `NSUserDefaults`. Both calls read `true`, `YES` and `1` as true, and `false`, `NO` and `0` as false, in upper or lower case, like `TRUE` or `yes`. They read the other strings of the test, like `2`, `y` and `pear`, as false, and `CFPreferencesGetAppBooleanValue` reported them as not valid. On a server under macOS 27.3.1, the Dock stayed in view after a restart with `autohide` as the string `true` or `YES`. It hid with the boolean. No test checked the other apps of macOS.

On macOS 27.3.1, `defaults read {domain} {key}` prints a boolean as `1` or `0`, but after `-bool`, `defaults write` takes only `true`, `false`, `yes` or `no`, in upper or lower case, like `TRUE`: `-bool 1` and `-bool on` printed the usage of `defaults`, with `-bool[ean] (true | false | yes | no)`, and exited with 255. A dotfiles repository of 2026 turns each `1` and `0` that it reads into `true` and `false` before such a write. It also says that `defaults read` escapes the characters outside ASCII and the backslashes of a string, like `caf\351` for `café`. On macOS 27.3.1, `defaults read` of one key printed such a string as UTF-8 text, with its backslash, with no locale, with `LC_ALL=C` and with `LANG=en_US.UTF-8`. The read of the whole domain printed `caf\U00e9` and `a\\b`, and `defaults export` kept both strings as they are. A dump of 2020 of `defaults read` with no domain, which prints every domain, shows a quotation mark in a string as `\\"` and a new line as `\\n`, with two backslashes. Reports of September 2026 say that a tool that parses this output fails on macOS 27, and its fix of November 2026 says that the output writes a quotation mark as `\"` there. On a server under macOS 27.3.1, `defaults read` with no domain printed a quotation mark as `\"` and a new line as `\n`, with one backslash. The read of one domain printed them the same way.

On a laptop under macOS 27.3.1, `defaults read` of one key printed the integer `1` and the boolean `true` the same way, as `1`. The keys were `KeyRepeat` and `AppleShowAllExtensions` of `NSGlobalDomain`, which records set to these values. `defaults read-type {domain} {key}` printed `Type is integer` for the first key and `Type is boolean` for the second. `defaults read -g` printed the date of `NSLinguisticDataAssetsRequestTime` in quotation marks, like a string, as `"2026-12-29 13:00:51 +0000"`. The read of that key alone printed it with no quotation marks, and `read-type` printed `Type is date`. The binary of `defaults` carries eight type names after `Type is`: `string`, `data`, `float`, `integer`, `boolean`, `date`, `array` and `dictionary`. For a key or a domain that does not exist, `read-type` printed the same error as `defaults read`, and exited with 1. `check` reads the types in the property list that `defaults export` prints, so it reports the integer `1` as a change from a record that holds `true`. On macOS 27.3.1, `defaults write` of a number or a boolean equal to the number of the domain kept the type of the domain: `-bool true` over the integer `1` left the integer, and `-float 52.0` over the integer `52` left the integer. So `apply` deletes such a key before it writes the value of the record. On that laptop, `plutil -p` of a scratch property list printed an integer 1 as `1` and a boolean as `true`, and its manual page says that the format of `-p` is not stable and not designed for machine parsing. A cleaner of December 2026 says that `plutil -p` of macOS 15 printed a boolean as `1`.

On macOS 27.3.1, `defaults read` prints a data value of 24 bytes or less in full, in hexadecimal. Of a longer value, it prints only the length, the first 16 bytes and the last 8 bytes, like `{length = 40, bytes = 0x00010203 04050607 08090a0b 0c0d0e0f ... 20212223 24252627 }`. `defaults export`, which `check` reads, prints the whole value, in base64. A dump of `defaults read` of 2020 shows the same form. So two outputs of `defaults read` show no difference for a change of a long data value that keeps its length, its first 16 bytes and its last 8 bytes. The manual page of `plutil` says that `plutil -extract {key} raw` prints a data value in base64 too.

On macOS 27.3.1, `plutil -convert json` refuses a data value. For a property list with one data value, it printed `<stdin>: Invalid object in plist for JSON format` and exited with 1. It converted the same list with a string in place of the data. Its manual page says that a date is not supported in JSON either. On a laptop under that version, `plutil -extract persistent-apps json` failed with the same error on the output of `defaults export com.apple.dock -`, as the `book` key of each tile of the Dock holds data. With `xml1` in place of `json`, it printed the array.

A setup tool of 2026 saves no domain that holds no key, as it says that `defaults export` of a domain that does not exist prints an empty dictionary and exits with 0. On macOS 27.3.1, `defaults export {domain} -` of such a domain printed `<dict/>` and exited with 0. `defaults read {domain}` printed `Error: Domain '{domain}' not found.` and exited with 1.

On macOS 27.3.1, `defaults write` reads a value in parentheses or braces as a property list in the old text format, in which each number is a string. Its manual page gives `'(255, 0, 0)'` as an array of the strings 255, 0 and 0. A value of `'({ HIDKeyboardModifierMappingDst = 2; HIDKeyboardModifierMappingSrc = 0; })'` stored the strings `2` and `0`. The same array in XML, with `<integer>2</integer>`, stored integers, and `'()'` stored an empty array. A setup script of 2016 writes three values in the text format: a mapping of Caps Lock, an input source and the entry 60 of `AppleSymbolicHotKeys`. Through `-dict-add`, that entry stored `enabled` and its `parameters` as strings. On a Mac under that version, the entry 60 that macOS wrote held a boolean and integers. On a server under macOS 27.3.1, the entry 64, written with strings and `enabled = 0`, was still on after a new login. The entry 65, written in XML with the boolean `false`, was off.

On macOS 27.3.1, `defaults write` with `-int` keeps the integer part of a decimal number, and stores 0 for a word, with exit status 0 in both cases. So a setup script of 2016 that writes `KeyRepeat` with `-int 0.02` sets it to 0. With `-float`, `defaults write` stores the nearest 32-bit float: for `0.02`, `defaults read` prints `0.02`, and `defaults export` prints `0.019999999552965164`. A preferences app of 2026 says that `defaults write` stores 0 for `-float 0,5`, a number with a decimal comma. On a server under macOS 27.3.1, `defaults write` stored 0 for `-float 0,5` and exited with 0. It stored 1 for `-float 1,5`. `check` and `apply` compare a record with the exact value that `defaults export` reads, so a float in a record takes its 32-bit value, like `0.0010000000474974513` for the `0.001` of `NSWindowResizeTime`.

On macOS 27.3.1, a type flag with two dashes stops the write: `defaults write {domain} {key} --int 0` prints `Error: Unexpected argument 0; leaving defaults unchanged.` and exits with 1. A setup script wrote the hot corners of the Dock this way from 2023 to 2026. A command with no domain takes the key as its domain, and the type flag as its key: from 2014 to 2026, a setup script ran `defaults write com.apple.sound.beep.feedback -int 0`. On macOS 27.3.1, such a command, with the path of a scratch file as its domain, stored the string `0` under the key `-int`. A report of April 2017 shows the error of a second value in such a command: `defaults -currentHost write dontAutoLoad -array` with three paths printed `Unexpected argument /System/Library/CoreServices/Menu Extras/Volume.menu; leaving defaults unchanged.` In the same way, a setup script of 2021 runs `defaults delete AppleInterfaceStyle` to go back to light mode: the manual page of `defaults` says that `delete` with a domain alone removes all the keys of that domain.

On macOS 27.3.1, `defaults delete` of a key that the domain lacks prints `Error: Could not find key '{key}' in domain '{domain}'.`, then `Defaults have not been changed.`, and exits with 1. For a domain that does not exist, the first line is `Error: Domain '{domain}' not found.` instead. `apply` runs `defaults delete` only for a key that the domain holds. In 2020, a setup script dropped its `defaults -currentHost delete -g AppleFontSmoothing`, which failed with `Domain (kCFPreferencesAnyApplication) not found.` A report on OS X 10.10.3 shows that line, then `Defaults have not been changed.`, for `defaults delete` of a key that the global domain lacked. On macOS 27.3.1, `defaults read` of a key that the domain lacks prints only `Error: Could not find key '{key}' in domain '{domain}'.`, and exits with 1. A report of May 2026, which names no version of macOS, quotes another message for such a read. After a line with the date and the process of `defaults`, the read prints `The domain/default pair of (com.apple.dock, autohide) does not exist`. A report of December 2016, on macOS 10.12, shows that message for a key of the global domain: `The domain/default pair of (kCFPreferencesAnyApplication, ApplePressAndHoldEnabled) does not exist`. A preferences app of November 2026 says that macOS 27 replaced that message with `Error: Could not find key '{key}' in domain '{domain}'.`, and with `Error: Domain '{domain}' not found.` for a domain that does not exist. It read both on macOS 27.2.1: no test checked an earlier version.

On macOS 27.3.1, `defaults write` takes a word that starts with a dash but names no type, like `-null` or a lone `-`, as a string value, and exits with 0. A word after that value stops the write, as after `--int`: `defaults write {domain} {key} -None None` prints `Error: Unexpected argument None; leaving defaults unchanged.` and exits with 1. An empty array takes `-array` with no word after it. A setup script of 2024 writes `persistent-apps` of the Dock with no type and no value from a template, in place of `-array`: by the version of its template engine, the command stores the string `-` or stops with that error. On a server under macOS 27.3.1, the Dock started again with no app of that list, and the key kept the string `-`.

On macOS 27.3.1, a type flag that takes a value, like `-int`, `-integer`, `-bool`, `-boolean`, `-float`, `-string`, `-data` or `-date`, prints the usage of `defaults` and exits with 255 when no word comes after it. The write then leaves the key as it was, and creates no file for a new domain. From 2021 to 2025, a setup script wrote `com.apple.trackpad.threeFingerTapGesture` of `NSGlobalDomain` with `-int`, and `Clicking` of `com.apple.driver.AppleBluetoothMultitouch.trackpad` with `-bool`, each with no word after the flag: neither line changed its key.

On macOS 27.3.1, the manual page of `defaults` says that `defaults write {domain} {plist}`, with the property list of a dictionary in place of the key and the value, erases the domain, then writes the keys of the dictionary. So a command with a key and no value takes the key as such a property list, which is not a dictionary. A report of November 2025 shows what it prints: a line with the date and the process of `defaults`, then `Rep argument is not a dictionary` and `Defaults have not been changed.` The binary of `defaults` of macOS 27.3.1 carries both messages.

On macOS 27.3.1, `defaults read` ignores the words after the key: `defaults read NSGlobalDomain com.apple.trackpad.scaling -float 4.0` printed the value of the key and exited with 0. A setup script of 2023 runs this command, and the same one for `com.apple.mouse.scaling`, to set the speed of the trackpad and of the mouse: it changes neither speed.

A setup script of 2021 writes the settings of an app with `defaults import {domain} {file}`, from a file in its repository that `defaults export {domain} {file}` saved. On macOS 27.3.1, the manual page of `defaults` says that `export` saves the domain as a binary property list, and that `import` writes the property list of the file to the domain. With `-` in place of the file, `export` prints the domain as an XML property list, and `import` reads a property list from the standard input. A setup script of August 2026 says that `import` replaces the whole domain. On macOS 27.3.1, with the path of a scratch file as its domain, `import` kept the keys that the file lacked, and replaced the values of the keys that both held. On a server under macOS 27.3.1, `import` into the domains of TextEdit and of the Dock also kept a key that the file lacked.

A backup tool of 2025 saves each domain that `defaults domains` lists, with `defaults export`. On macOS 27.3.1, the manual page of `defaults` says that `domains` prints the names of all the domains of the account. On a laptop under that version, the list named each property list of `~/Library/Preferences` but `.GlobalPreferences`, the file of the global domain. So such a backup leaves out the global domain. The list also named 90 domains with no file in that folder, like `com.apple.Preview`, `com.apple.weather.widget` and `group.com.apple.mail`. `learn` with no `--domain` exports `NSGlobalDomain` with the domains that `defaults domains` lists.

A setup script of 2019 quits System Preferences with `osascript` before its `defaults write` commands, so that an open pane does not override them. On macOS 27.3.1, the `Info.plist` of System Settings lists `System Preferences`, `System Settings`, `Preferences` and `Settings` in `CFBundleAlternateNames`, and sets `NSAppleScriptEnabled`. A setup script of 2023 still quits the app by the name System Preferences. On a server under macOS 27.3.1, `osascript` found System Settings by that name. Its `quit` closed the app, and did not start it when it was not open.

`apply` does not quit System Settings before it writes a `defaults` record. On a server under macOS 27.3.1, a new account held `mru-spaces` of `com.apple.dock` at `true`, and System Settings showed Desktop & Dock. `apply --only defaults:com.apple.dock:mru-spaces` wrote `false`, and the pane still showed *Automatically rearrange Spaces based on most recent use* as on, until another switch of the pane changed. After a quit of System Settings with Command-Q, the key kept `false`, with and without that change. On the same server, the open Appearance pane also kept its old state after writes of `AppleAccentColor` and `AppleInterfaceStyle`. A quit through `osascript` kept both keys. No test checked the other panes.

A dotfiles repository of November 2026, which names no version of macOS, says that some keys keep the last state that the person used, like the view style of Finder, the tab of Activity Monitor and the mode of the screenshot tool. Its daily dump of the domains showed these keys change with no change of a setting, so it stopped tracking 13 of them: `FXPreferredViewStyle`, `FXPreferredSearchViewStyle`, `FXArrangeGroupViewBy`, `FXPreferredGroupBy`, `ShowSidebar` and `ShowPreviewPane` of `com.apple.finder`, `ShowCategory` and `SelectedTab` of `com.apple.ActivityMonitor`, `ShowSidebarInNewWindows` of `com.apple.Safari`, `style` of `com.apple.screencapture`, `GloballyEnabled` and `AutoHide` of `com.apple.WindowManager`, and `VoiceTriggerUserEnabled` of `com.apple.Siri`. A record of such a key drifts in `check` each time the person changes that state, and `apply` sets it back. A `defaults` record with `once = true` sets its value only where the domain holds none, then leaves the key to the app. On a server under macOS 27.3.1, a new account changed three of these keys with the state of its apps. Command-1 in a Finder window wrote `icnv` to `FXPreferredViewStyle` at once, and View > System Processes of Activity Monitor wrote 103 to `ShowCategory` at once. View > Show Sidebar made Safari write `true` to `ShowSidebarInNewWindows` within 15 seconds. So the `owner` records of these three keys have `once = true`.

A `sweep` record deletes what an app leaves behind, by age: the entries that changed more than 30 days ago, or more than its `age`, and every match with `age = 0`. `closed` names the processes that write in its folder, and `keep` the entries that it leaves whole. With `folders = true`, it deletes whole folders, each with what it holds, and never walks into one. The records of the package delete the old entries of the caches of Helium and Safari, and the old crash reports. A machine file changes the age of one of them with `skip` and a record of its own. A scan of the whole home folder deletes from the projects of the account, so no record of the package does it: a machine file adds it where it belongs, like on a Mac where guests come and go. There, `keep` leaves `Library`, which holds the data of the apps, and the hidden folders, where tools keep packages of their own, like the extensions of an editor:

```toml
skip = ["sweep:{home}/Library/Caches/net.imput.helium:*"]

[[sweep]]
path = "{home}/Library/Caches/net.imput.helium"
age = 0
closed = ["Helium"]
roles = ["owner", "admin", "guest"]

[[sweep]]
path = "{home}"
name = ".DS_Store"
keep = ["Library"]
gates = ["full-disk-access"]
roles = ["guest"]

[[sweep]]
path = "{home}"
name = "node_modules"
folders = true
keep = ["Library", ".*"]
gates = ["full-disk-access"]
roles = ["guest"]

[[sweep]]
path = "{home}"
name = "__pycache__"
folders = true
keep = ["Library", ".*"]
gates = ["full-disk-access"]
roles = ["guest"]
```

A folder that the account cannot read makes a scan of the home folder an error, which deletes nothing: add that folder to its `keep`.

No record cleans the data that an app keeps outside its caches:

- The cookie jar of Safari: a report says that on macOS 26.6.2, Safari drops the whole jar at its next start when a rewrite loses the trailer of `Cookies.binarycookies`.
- The history file of Safari: a report says that the history comes back from another device while iCloud syncs Safari.
- The folders of `~/Library/Mobile Documents`: a dotfiles repository of August 2026 says that the delete of the folder of an app that is gone also deletes its data in iCloud, on every device.
- The SQLite databases of apps: a row delete depends on the schema of each version of the app.
- Deleted files and free space: APFS writes each change to a new block, so an overwrite does not reach the old blocks, and FileVault keeps them encrypted.

A `keychain` record hands its command to `security -i`, which reads one command per line on macOS 27.3.1: see the docstring of `inframac/ops/keychain.py`. The record reports ❗ error while the login keychain of its account is locked, as it is over SSH until the account unlocks it. It also reports ❗ error for a password that holds a newline, which `security -i` would cut.
