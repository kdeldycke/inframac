# {octicon}`light-bulb` Design

inframac reads records from TOML files, and compares each one with a Mac through the commands that macOS and the Command Line Tools ship. It installs no agent on the Mac: the controller runs each command through `ssh`, or itself for a local machine, then reads each change back.

```mermaid
flowchart TB
    subgraph toml["TOML files"]
        records["Records and roles<br/>bundled in the package"]
        inventory["Inventory<br/>one file per machine"]
        records ~~~ inventory
    end
    cli["inframac<br/>plan, apply, read back"]
    subgraph controller["On the controller"]
        ssh["Transport<br/><code class='literal'>ssh</code>"]
        secrets["Secrets<br/><code class='literal'>security</code>"]
    end
    subgraph mac["On each Mac"]
        root["Root<br/><code class='literal'>sudo#nbsp;-n</code>"]
        facts["Facts<br/><code class='literal'>sw_vers</code>, <code class='literal'>fdesetup</code>, <code class='literal'>csrutil</code>, <code class='literal'>dscl</code>"]
        preferences["Preferences<br/><code class='literal'>defaults</code>, <code class='literal'>plutil</code>"]
        services["Services<br/><code class='literal'>launchctl</code>"]
        settings["Settings<br/><code class='literal'>pmset</code>, <code class='literal'>sysctl</code>, <code class='literal'>scutil</code>, <code class='literal'>networksetup</code>"]
        packages["Packages<br/><code class='literal'>softwareupdate</code>, <code class='literal'>installer</code>, <code class='literal'>brew</code>, <code class='literal'>mpm</code>"]
        files["Files<br/><code class='literal'>sh</code>, <code class='literal'>cat</code>, <code class='literal'>stat</code>, <code class='literal'>chmod</code>, <code class='literal'>chown</code>"]
        session["Apps and session<br/><code class='literal'>osascript</code>, <code class='literal'>open</code>, <code class='literal'>xcrun#nbsp;swift</code>"]
        %% Invisible links set the groups in two rows of four.
        root ~~~ facts ~~~ preferences ~~~ services
        settings ~~~ packages ~~~ files ~~~ session
    end
    toml --> cli
    cli --> controller
    ssh --> mac
```

## Commands

Each group of the diagram calls these commands, by their absolute path:

| Group            | Commands                                                                                                                                               | What for                                                                                                                                               |
| :--------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Transport        | `ssh`                                                                                                                                                  | Reach a Mac. A local machine runs the same commands without it.                                                                                        |
| Secrets          | `security`                                                                                                                                             | Read the passwords that the inventory names, from the login keychain of the controller.                                                                |
| Root             | `sudo -n`                                                                                                                                              | Run a step as root, or as another account. A prompt fails the step at once.                                                                            |
| Facts            | `sw_vers`, `id`, `printenv`, `stat`, `fdesetup`, `csrutil`, `xcode-select`, `head`, `sqlite3`, `dscl`, `dsmemberutil`, `ipconfig`, `ps`                | The facts that gates and conditions test, like the macOS version, FileVault, SIP, full disk access, sign-ins, accounts and addresses.                  |
| Preferences      | `defaults`, `plutil`, `killall`                                                                                                                        | Read and write preferences domains, then restart the app that holds them.                                                                              |
| Services         | `launchctl`                                                                                                                                            | Turn services on or off, and run a script in the session of an account.                                                                                |
| Settings         | `pmset`, `sysctl`, `scutil`, `networksetup`, `tmutil`, `profiles`, `security`, `visudo`, `sysadminctl`, `dseditgroup`, `pwpolicy`, `pkill`, `shutdown` | Power, kernel, names, network services, Time Machine, profiles, rights, the `sudo` rule, accounts, their lock and their remote access, restarts.       |
| Packages         | `softwareupdate`, `xprotect`, `curl`, `shasum`, `base64`, `tail`, `installer`, `brew`, `mpm`                                                           | The Command Line Tools, Homebrew from its checked installer package, the packages, and the CRX of a Chromium extension.                                |
| Files            | `sh`, `cat`, `stat`, `chmod`, `chown`, `mv`, `find`, `readlink`, `ls`, `git`, `xattr`, `codesign`                                                      | Write a file through a checked temporary file, set modes and owners, sweep folders, check a checkout, read the quarantine and the signature of an app. |
| Apps and session | `osascript`, `open`, `pgrep`, `xcrun swift`, `system_profiler`, `python3`                                                                              | Login items, the first launch of a sandboxed app, the favorite servers of Finder, displays, Chromium extensions.                                       |

`lint-records` also runs `strings` on the controller, to look for each key in the binaries of macOS, and `pack-extension` runs `openssl` there, to sign the zip of an extension release.

Most of these commands ship with macOS, and its version and build stand for theirs. `inframac versions HOST` prints them, with the version of each tool that has one of its own, like `ssh`, `sudo`, Homebrew and mpm.

Some of the commands that ship with macOS take no long option. On macOS 27.3.1, `/bin/mkdir --parents` and `/bin/mv --force` exit 64 with `illegal option -- -`, and a report on macOS 11.6.1 says the same of `rm --force --recursive`. So the scripts of inframac give these commands their short options, like `-p` and `-f`. A dotfiles repository of 2026 gives `install` the options `--owner=root --group=root --mode=0755`, which `/usr/bin/install` refuses the same way. The short form `-g root` fails too, with `install: unknown group root` and the exit code 1: on macOS, the group of ID 0 is `wheel`.

Two options that reports call GNU-only work on macOS 27.3.1. There, `/usr/bin/readlink -f /tmp` prints `/private/tmp`, and a report dates `-f` from macOS 12.3. `/bin/date +%s%N` prints the time in nanoseconds, and the manual page of `date` says that FreeBSD 14.1 added `%N`. In 6 runs, its last three digits were 0 each time, so its precision is a microsecond. A report of July 2025, from a CI runner of macOS, says that its `date` took no `%N`, and a report of August 2026 says that the `date` of macOS 14 and earlier prints the `N` as it is.

A dotfiles repository of 2026 times the start of zsh with `date +%s%3N`, which GNU `date` prints in milliseconds. On macOS 27.3.1, `/bin/date +%s%3N` prints the seconds, then `3N`. The repository uses the `gdate` of Homebrew in place of `date` when it finds one. It also says that macOS has no `sort -V`, but `/usr/bin/sort -V` puts `1.10` after `1.9` there. It passes `-r` to `xargs`, which GNU `xargs` needs to run nothing on an empty input. The manual page of `xargs` says that `-r` does nothing on macOS, where `xargs` never runs its command on an empty input.

Two other options that reports call GNU-only fail on macOS 27.3.1. `/bin/date -d @0` stops with `/bin/date: illegal option -- d` and the exit code 1. `/usr/bin/du -h --max-depth=1` stops with `` du: unrecognized option `--max-depth=1' `` and the exit code 64, and `/usr/bin/du -h -d 1` sets the same depth. `/usr/bin/du -b` stops too, with `du: invalid option -- b` and the exit code 64. In the `du` of uutils-coreutils 0.13.0, `-b` gives the apparent size in bytes, as its help says: `du -sbh` printed `5` for a file of 5 bytes. The `du` of macOS gives the apparent size with `-A`, in blocks of 512 bytes: for that file, `du -sAh` printed `512B`, and `du -sh` printed `4.0K`, the space on the disk. A dotfiles repository of 2021 to 2025 tests `du -b /dev/null`, and gives `du` the options `-sh` when the test fails.

A setup engine of December 2026 says that the `find`, `install` and `mv` of macOS lack `-printf`, `-D` and `-T`. On macOS 27.3.1, `/usr/bin/find {folder} -maxdepth 0 -printf %y` stops with `find: -printf: unknown primary or operator` and the exit code 1. `/bin/mv -T` stops with `/bin/mv: illegal option -- T` and the exit code 64. GNU `install -D` creates the missing folders of its target. `/usr/bin/install` takes `-D` with a folder, which it removes from the start of each file name in the log that `-M` writes. Its manual page says that this option does not change where the files go. So `/usr/bin/install -D -m 644 -- {file} {target}` reads `-m` as that folder, and stops with `` install: target directory `{target}' does not exist `` and the exit code 64. In place of `find -printf %y`, `/usr/bin/stat -f %p` prints the type and the mode of a path in octal, and of a link itself: `100644` for a file, `120755` for a link and `40755` for a folder.

A report of 2019 says that macOS has no `tac`, and gives `tail -r` in its place. On macOS 27.3.1, `/usr/bin` holds no `tac`, and `/usr/bin/tail -r` printed the lines of its input in reverse order.

A dotfiles repository of December 2026 says that macOS refuses to rename a folder that the process cannot write. On an Intel runner of GitHub under macOS 15, its rename of a folder of mode 555 to a new name in the same parent folder failed with `permission denied`. On macOS 27.3.1, the same rename worked, and a move of that folder to another parent folder failed with `Permission denied`, the error 13.

A setup script of 2022 tests whether a list holds a name with `printf '%s\0'` and `grep -q -F -x -z`. On macOS 27.3.1, `/usr/bin/grep` is BSD grep 2.6.0. Its `-z` reads lines that end in a NUL byte, as in GNU `grep`, but its `-Z` reads compressed input, like `zgrep`. There, `--null` prints the NUL byte after each file name that GNU `grep -Z` prints.

The engine runs its scripts with `/bin/sh`. On macOS 27.3.1, the manual page of `sh` says that it runs bash, dash or zsh, as the link `/private/var/select/sh` names. That link names `/bin/bash`, which `sh` runs in POSIX mode. In that mode, the `echo` of `/bin/bash` takes no option and reads backslash escapes, like `\t`: `/bin/sh -c 'echo -n x'` prints `-n x` and a new line. A report of 2016 says that `echo -n` did not work on OS X. So the scripts of inframac print a password or a line of a file with `printf '%s'`, which prints a backslash as it is.

In POSIX mode, `/bin/bash` 3.2.57 also refuses process substitution. On macOS 27.3.1, `/bin/sh -c 'cat < <(echo fruit)'` stops with `` syntax error near unexpected token `<' `` and the exit code 2. `/bin/bash -c` runs the same command and prints `fruit`. On that version, `sh` sets `BASH_VERSION` to `3.2.57(1)-release`, and `shopt -qo posix` exits 0 in `sh` and 1 in `bash`. A report on macOS 26.6 shows the same error for `sh {script}`, which ignores the `#!` line of the script. The scripts of inframac use no process substitution.

## A run

1. Load the records and the roles of the package, then the inventory, whose machine files add records of their own.
2. Keep the records of the roles of each machine and of each of its accounts.
3. Read the facts of each machine, in one round trip.
4. Resolve each record: ✅ ok, 🔄 change, ✋ blocked on a step done by hand, ➖ skipped, or ❗ error. `check` stops here.
5. `apply` runs the steps of each change, then resolves the changed records again: 🔧 applied, ✋ blocked on a step done by hand, or ❌ failed.

## Why an engine of its own

inframac runs its own engine on the `ssh` binary of the system, built on click-extra. pyinfra `3.11.2`, the closest tool, falls short of it, as its source shows with paramiko `5.1.0` against OpenSSH `10.6p2` on macOS:

- Its transport is paramiko, not the `ssh` binary. A configuration with `CanonicalizeHostname yes` and no `CanonicalDomains` raises `KeyError: 'canonicaldomains'` at [the paramiko parser](https://github.com/paramiko/paramiko/blob/0e9ccb91e0f9a68f2587233d523ad7fe46e730fe/paramiko/config.py#L230-L241), which [paramiko/paramiko#2338](https://github.com/paramiko/paramiko/pull/2338) proposes to fix. With `CanonicalDomains`, paramiko replaces `HostName` with the canonical alias.
- `StrictHostKeyChecking yes` never applies, since [pyinfra passes its own `accept-new`](https://github.com/pyinfra-dev/pyinfra/blob/57489ec6cede20e1ea4c1f0994bf57d8c32d7c90/src/pyinfra/connectors/sshuserclient/client.py#L155-L164). It ignores `HostKeyAlias`, and skips the `@revoked` lines of `known_hosts`.
- [Its configuration parser](https://github.com/pyinfra-dev/pyinfra/blob/57489ec6cede20e1ea4c1f0994bf57d8c32d7c90/src/pyinfra/connectors/sshuserclient/config.py#L65-L125) ignores `IdentitiesOnly`, so paramiko offers each key of the agent, and each offer is one signing request to a key of the Secure Enclave. It also ignores `KexAlgorithms`, `HostKeyAlgorithms`, `Ciphers` and `ControlMaster`, and `Match exec` always fails.
- `--dry` checks each operation against the state before any of them runs, so a change that depends on an earlier one goes unreported.
- An upload writes its target in place, so a failed transfer leaves a truncated file, and a `sudo` password goes into the command string.
- Its macOS support is brew, `launchctl` start and stop, `sw_vers` and `chflags`.
- It is 21,064 lines of code, pulls 34 packages, gevent, paramiko, cryptography and pydantic among them, and its CLI patches the whole process with gevent.

So the engine of inframac:

- runs the system `ssh`, which applies the SSH configuration as written;
- chains its dry run, so that each record sees the changes that the records before it plan;
- writes each file to a temporary path on the machine, then renames it;
- keeps secrets off the command lines, and masks them in the command lines that it logs;
- reads back each write, so that a second run reports no change.

## Other tools

| Tool                                                            | What fits                                                                                                                                                                                                             | What does not                                                                                                                                                                                                                         |
| :-------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Ansible (ansible-core `2.22.1`)                                 | The `osx_defaults`, brew, mas and `launchd` modules, and a check mode.                                                                                                                                                | YAML, no diff mode, and Python 3.9 or later on each machine, which a new Mac has only after the Command Line Tools.                                                                                                                   |
| nix-darwin and home-manager                                     | Typed defaults, `launchd`, and rollback.                                                                                                                                                                              | [Never deletes a defaults key](https://github.com/nix-darwin/nix-darwin/blob/1722c669c27ac41528d73e4933f4bbede026f34b/modules/system/defaults-write.nix#L9) that the configuration drops, and activates as root for one primary user. |
| chezmoi `2.74.2`                                                | Templates per machine, [Proton Pass](https://github.com/twpayne/chezmoi/blob/v2.74.2/assets/chezmoi.io/docs/user-guide/password-managers/proton-pass.md) since `2.69.0`, and `verify`, which exits with `1` on drift. | Files only, with no model of defaults. `chezmoi ssh` runs on the machine, so each machine needs its own login to the password manager.                                                                                                |
| dotdrop, yadm, dotbot, Stow, rcm, dotter, rotz, comtrya, mackup | File links and templates.                                                                                                                                                                                             | No remote runs. comtrya writes defaults without reading them back.                                                                                                                                                                    |
| Apple Business, with ADE and an MDM                             | The only way to skip Setup Assistant on hardware, and to grant privacy permissions ahead (PPPC).                                                                                                                      | An organization to verify, and Lockdown Mode blocks new enrollments.                                                                                                                                                                  |

mpm is the only tool here with a [cooldown](https://mpm.run/cooldown.html) on the age of a package, for uv, pip, npm and others. brew and cask cannot enforce one ([Homebrew/brew#21129](https://github.com/Homebrew/brew/issues/21129)), so the `packages` records install them without it.

The [benchmark](benchmark.md) grades inframac and twelve other tools against each feature, with the evidence of each grade.

## Open work

```{todo}
Generate a baseline per machine role from the mSCP rules of `release_27.1`, with its `--check` and `--fix` script, in place of the rules that the records copy by hand.
```

On macOS 27.2.1 with SIP off, a privacy permission that root writes with `sqlite3` to `/Library/Application Support/com.apple.TCC/TCC.db` applies at once, with no restart of `tccd`. An Accessibility row for `/usr/libexec/sshd-keygen-wrapper`, which macOS holds responsible for the commands of an SSH session, let a tool started over SSH read the windows of a session and type in it. Right after the row went to deny, `AXIsProcessTrusted()` answered `false` in that tool, and `true` right after the row went back to allow. A report says that on macOS 12, Remote Management did not work until `tccd` restarted, though `/Library/Application Support/com.apple.TCC/TCC.db` held the two permissions of `com.apple.screensharing.agent`: `kTCCServicePostEvent` and `kTCCServiceScreenCapture`. On macOS 27.3.1 with SIP on, root read that database with `sqlite3`, but its write of a row failed with `Error in 2nd command line argument: attempt to write a readonly database`. The same write worked with `csrutil enable --without fs`. Reports on macOS 10.12, the first version where SIP kept root from that database, give the error of the `sqlite3` module of Python: `OperationalError: attempt to write a readonly database`. They write the database from another startup volume, as an imaging does, or with SIP off. One of them says that the install of macOS protected the folder once, from `rootless.conf`. So a copy of the folder made in recoveryOS, put in place of the original, stayed writable with SIP on until the next update of macOS. On macOS 27.3.1, `/System/Library/Sandbox/rootless.conf` does not name that folder, and neither the folder nor the database carries the `restricted` flag that `/usr/libexec` carries.

```{todo}
A `tcc` record kind: test each privacy permission with the action that it protects, open its pane of System Settings, wait, then test again. macOS 27 keeps apps from the TCC database ([release notes](https://developer.apple.com/documentation/macos-release-notes/macos-27-release-notes)), and SIP keeps root from it too: write it only with the file system protections of SIP off. To take a permission back, name the app. On macOS 27.2.1, the manual page of `tccutil` says that `tccutil reset {service}` resets the decisions of every app, and `tccutil reset {service} {bundle ID}` those of that app alone.
```

```{todo}
On a test Mac with macOS 27.3, deny the camera to an app at its prompt. Then, from a process with full disk access, set `auth_value` to 2 in the row of that app in the database of the account, as a script of 2021 did on macOS 10.14 to 11. If the app then gets the camera with no prompt, let a `privacy` record allow an access of an account: see the docstring of `inframac/ops/privacy.py`. Run the same test with an edited copy of the database, put in place of the original with `cp`, as a TCC editor of 2026 says.
```

In an upgrade, Homebrew 7.0.22 keeps the folder of an app only when the terminal has App Management or full disk access, and otherwise deletes the folder, which can cost the app its settings: see the docstring of `inframac/ops/packages.py`.

```{todo}
On a test Mac with the `workstation` role and macOS 27.3, raise the version of a cask in `workstation.toml` whose app ran once, then run `apply` over SSH. If Homebrew deletes the folder of the app, and the app loses its notification settings, add a `privacy` record of `SystemPolicyAppBundles` for `/usr/libexec/sshd-keygen-wrapper`.
```

```{todo}
On a test Mac with the `workstation` role and macOS 27.3, uninstall `mullvad-vpn`, a cask that installs a `.pkg`, then run `apply` over SSH. A setup playbook of 2026 for macOS 26 says that the terminal needs App Management to install such a cask, like Cloudflare WARP, Zoom or Teams. If the install fails, add a `privacy` record of `SystemPolicyAppBundles` for `/usr/libexec/sshd-keygen-wrapper`.
```

On macOS 27.3.1, System Settings declares the `x-apple.systempreferences` URL scheme. Each of its panes is an extension in `/System/Library/ExtensionKit/Extensions`. In the `Info.plist` of each extension, `allowsXAppleSystemPreferencesURLScheme` of `SettingsExtensionAttributes` lets a URL open the pane. `legacyBundleIdentifier` names the preference pane that it replaces, or an array of them. Of the 53 extensions, all but the HomeKit list of Privacy & Security let a URL open them. The pane of Privacy & Security, `com.apple.settings.PrivacySecurity.extension`, replaces `com.apple.preference.security`. Its `TCCServiceList.plist` maps the anchor of a list, the part of the URL after `?`, to its TCC service, like `Privacy_ListenEvent` to `kTCCServiceListenEvent`. Its binary carries other anchors, like `Privacy_ScreenCapture`. A setup script of 2026 opens App Management with the anchor `Privacy_AppBundles`, which `TCCServiceList.plist` maps to `kTCCServiceSystemPolicyAppBundles`. It opens Developer Tools with `Privacy_DevTools`, which the binary carries: `TCCServiceList.plist` gives no anchor to this list. On a laptop under macOS 27.3.1, each of these two anchors opened its list, for the account at the screen. In the `en.lproj` folder of 24 of the 53 extensions, a `.searchTerms` file lists the keys that the search of System Settings finds, each with a title and the words that it matches. That of Privacy & Security lists 34 keys, like the anchor `Privacy_AllFiles`, with the title *Allow applications to access all user files*. A setup of 2026 opens each key of these files as an anchor: no test checked that each one opens its part of the pane. A report says that on macOS 14.2, the account at the screen opened the list of Full Disk Access with `open 'x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles'`. The report adds that the command can fail when root runs it, as an MDM does. A report on macOS 15 opens that list with the ID of the extension in place of that of the pane: `x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_AllFiles`. On macOS 27.3.1, both URLs showed the row of Full Disk Access in the main list of the pane, but did not open its list. There, `TCCServiceList.plist` holds two entries for that service: one with the anchor `Privacy_AllFiles`, and one with the class `TCCServiceSystemPolicyAllFiles` and no anchor. A report of 2026 for macOS 15 and later opens Analytics & Improvements with the anchor `Privacy_Analytics`, and Location Services with `Privacy_LocationServices`: on macOS 27.3.1, the binary of the pane of Privacy & Security carries both, and each opened its part of the pane. A setup engine of 2026 opens the list of Local Network with the anchor `Privacy_LocalNetwork`. On macOS 27.3.1, no system binary carries that anchor, and the search keys of the pane do not list it: `TCCServiceList.plist` gives that list the class `PrivacyLocalNetworkService` and no anchor. The same report opens the settings of the firewall with `x-apple.systempreferences:com.apple.Network-Settings.extension?Firewall`. A setup script of 2026 says that `com.apple.Network-Firewall` opens nothing from macOS 13, and opens `com.apple.Network-Settings.extension` in its place. It also opens Bluetooth with `x-apple.systempreferences:com.apple.Bluetooth`. On macOS 27.3.1, no extension has either ID, as its own or as the pane that it replaces: the pane of Bluetooth is `com.apple.BluetoothSettings`, which replaces `com.apple.preferences.Bluetooth`. A setup script of 2025 opens Login Items & Extensions with `x-apple.systempreferences:com.apple.LoginItems-Settings.extension`, so that the person allows a DriverKit driver under *Driver Extensions*: on macOS 27.3.1, it is the bundle ID of `LoginItems.appex`. A setup of 2026 for macOS 14 and later opens *Driver Extensions* with `x-apple.systempreferences:com.apple.preference.security?Privacy_DriverExtension` instead, and says that the first grant of the driver of Karabiner-Elements there needs a restart: no test checked it. On macOS 27.3.1, no system binary carries the anchor `Privacy_DriverExtension`. Another report, which names no version of macOS, says that no anchor opens a category of Login Items & Extensions, like its network extensions. A preferences app of 2026 opens Accessibility with `x-apple.systempreferences:com.apple.Accessibility`, Battery with `com.apple.Battery`, Mission Control with `com.apple.preference.expose` and the settings of the App Store with `com.apple.preferences.appstore`. On macOS 27.3.1, no extension has any of these four IDs, as its own or as a pane that it replaces. The pane of Accessibility is `com.apple.Accessibility-Settings.extension`, which replaces `com.apple.preference.universalaccess`. That of Battery, `com.apple.Battery-Settings.extension`, replaces `com.apple.preference.battery` and `com.apple.preferences.EnergySaverPrefPane`. The same app opens Siri with `com.apple.preference.speech`. On macOS 27.3.1, the extensions of Siri and of Spotlight both replace that ID and `com.apple.preference.spotlight`, and the extensions of Network and of Wi-Fi both replace `com.apple.preference.network`. There, a URL with `com.apple.preference.speech` or `com.apple.preference.spotlight` opened Siri, and one with `com.apple.preference.network` opened Network. A menu bar app of October 2026 opens the Displays pane, where Night Shift is set, with `x-apple.systempreferences:com.apple.Displays-Settings.extension`: on macOS 27.3.1, it is the bundle ID of `DisplaysExt.appex`.

On macOS 27.3.1, `/System/Library/PreferencePanes` still holds 40 `.prefPane` folders. The `Info.plist` of System Settings declares the `prefPane` extension as a document type that it views. Of these folders, 30 are empty, like `Sound.prefPane`. A setup script of 2024 opens the Sound pane with `open /System/Library/PreferencePanes/Sound.prefpane`. The binary of System Settings carries the names of 34 of these folders, like `Trackpad.prefPane`, but not `Sound.prefPane`. On a laptop under macOS 27.3.1, `open` of each of these two folders, as the account at the screen, opened its pane. A report on a beta of macOS 13.0 says that `SoftwareUpdate.prefPane` was gone there, and that an app that opened it got `The file can't be found`. Reports of September 2022 open Software Update with `open 'x-apple.systempreferences:com.apple.preferences.softwareupdate'` on macOS 11 to 13, or with an `open` of `/System/Library/CoreServices/Software Update.app` on macOS 12.5.1 and on a beta of macOS 13, and an app of 2026 still opens that app. On macOS 27.3.1, `SoftwareUpdate.prefPane` is one of the empty folders. Of the 53 extensions, 33 name their old folder in `legacyPrefPaneBundleName`: that of Software Update, `com.apple.Software-Update-Settings.extension`, names `SoftwareUpdate.prefPane` there, and `com.apple.preferences.softwareupdate` in `legacyBundleIdentifier`. `Software Update.app` has the bundle ID `com.apple.SoftwareUpdate` and sets `LSUIElement`, so it shows no icon in the Dock.

On macOS 27.3.1, the binary of System Settings also carries `/Library/PreferencePanes` and `~/Library/PreferencePanes`, the folders of the panes of other vendors. On a laptop under that version, the first was empty, and the second did not exist. The binary also carries `LSMinimumSystemVersion`, the text of an alert that a pane needs a later version of macOS, and log messages like `Attempted to initialize a preference pane bundle without an identifier`. A setup framework of 2016 to 2026 installs a pane of another vendor with a copy of its `.prefPane` folder to `/Library/PreferencePanes`, as root. No test checked that System Settings lists such a pane.

On macOS 27.3.1, the scripting dictionary of System Settings gives the app a `current pane` that a script can set, and a `reveal` command that opens a pane or an anchor of a pane. Each `pane` has an `id`, a `name` and `anchor` elements. A setup tool of 2020 for macOS 10.15 opens a pane of System Preferences by its name, with `current pane`. There, the name of the Mission Control pane holds a line break: `Mission\nControl`. No test checked the names of the panes of macOS 27.3.1.

On a laptop under macOS 27.3.1, `open 'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture'`, run as the account at the screen through `launchctl asuser` and `sudo -u`, opened the list of Screen & System Audio Recording. The same URL with `com.apple.settings.PrivacySecurity.extension` did too, and so did the anchors `Privacy_Automation` and `Privacy_ListenEvent`. So the note of a blocked `privacy` or `login-item` record gives the command that opens its list.

```{todo}
Give the command that opens the pane in the other notes that name a pane of System Settings. On a laptop under macOS 27.3.1, `open` of `x-apple.systempreferences:` and the ID of an extension, as the account at the screen, opened its pane: `com.apple.Sharing-Settings.extension` for General > Sharing, `com.apple.Users-Groups-Settings.extension` for Users & Groups, `com.apple.Time-Machine-Settings.extension` for General > Time Machine, and `com.apple.Profiles-Settings.extension` for General > Device Management. These notes sit in six modules: first decide where their URLs live.
```

On macOS 27.3.1, the strings of the pane of Privacy & Security hold the list name *System & App Protection Override*, and give the name *Accessibility* to a list that shows only the apps with an Accessibility designation, like screen readers. Its binary also logs `Device Control and Data Access: cancelled adding an app, because the pane isn't on screen`. A setup script of 2026 for macOS 27.0.1 grants the Accessibility access in *Device Control and Data Access*. Reports put that access under *System & App Protection Override* from macOS 27.3: see [`com.apple.accessibility.AXVisualSupportAgent`](services/com.apple.accessibility.AXVisualSupportAgent.md). In the English strings of the pane, the key `ACCESSIBILITY` gives the name *System & App Protection Override*, and `ACCESSIBILITY_APPS` the name *Accessibility*. The binary of the pane carries the anchors `Privacy_Accessibility` and `Privacy_AccessibilityApps`. A setup of 2026 for macOS 14 and later opens the list of the Accessibility access with `Privacy_Accessibility`. On a laptop under macOS 27.3.1, that anchor opened *System & App Protection Override*, and `Privacy_AccessibilityApps` opened *Accessibility*. There, a program with an allowed `kTCCServiceAccessibility` row in the system database showed in *System & App Protection Override*, with *Control your entire Mac and all apps*, and *Accessibility* stayed empty. So the note of a blocked `privacy` record of the service `Accessibility` names *System & App Protection Override*.

On macOS 27.3.1, the strings of the pane of Privacy & Security also hold a title for many lists, like Camera, which says that a change applies to an app that runs only once the app quits: `“%@” will not have access to your camera until it is quit.` when its switch turns on, and `“%@” will have access to your camera until it is quit.` when it turns off. For Full Disk Access, an alert offers to quit the app: `Quit and Reopen “%@” to Allow Full Disk Access`, with `To finish turning on Full Disk Access, quit and reopen the app.` and the buttons *Quit Now* and *Quit Later*. A setup script of 2026 opens the list of Full Disk Access last, after Accessibility, App Management and Developer Tools, as a quit of the terminal stops the script that runs in it.

A profile can also turn panes of System Settings off. The device management reference of macOS 27.3 marks the `com.apple.systempreferences` payload as deprecated from macOS 13. That version added its `DisabledSystemSettings` key, which lists the extensions to turn off, but no extension of Privacy & Security. Without that key, macOS maps each pane of the older `DisabledPreferencePanes` key to the extensions whose content was all in that pane. A report on macOS 10.11 turns off three panes so: `com.apple.preferences.icloud`, `com.apple.preferences.internetaccounts` and `com.apple.preferences.configurationprofiles`. The reference says that macOS no longer supports `com.apple.preferences.icloud` from macOS 10.15. On macOS 27.3.1, System Settings carries both keys and the two other IDs, but not `com.apple.preferences.icloud`. A report on macOS 10.12 also turns off `com.apple.prefs.backup`, the pane of Time Machine. On macOS 27.3.1, the extension `com.apple.Time-Machine-Settings.extension` names that pane as its `legacyBundleIdentifier`.

A setup script of 2020 lists the IDs of 29 panes of System Preferences, to hide them with `HiddenPreferencePanes` of `com.apple.systempreferences`. On macOS 27.3.1, 24 of these IDs are in the `legacyBundleIdentifier` of an extension of System Settings. The 5 others are those of Energy Saver, Extensions, Mission Control, Parental Controls and iCloud, like `com.apple.preference.expose` for Mission Control. No system binary of that version carries `HiddenPreferencePanes`, so that write changes nothing.

```{todo}
Apply a `time-machine-destination` record with a `password` to a share of another Mac or of a NAS, then check that a backup starts. On macOS 27.2.1, `tmutil` failed on a share of the Mac itself, which `mount_smbfs` mounted: it printed `Failed to open session. (error 65)`, and `NetAuthSysAgent` logged `GetServerInfo failed 65`.
```

```{todo}
When a `profile` record finds its profile missing while Lockdown Mode is on, name Lockdown Mode in its note. On macOS 27.3.1, the install then fails with `Lockdown Mode prevented the installation of this profile.` A gate cannot do it: a gate needs a fact to be true, and it would also block a profile that is already installed. First make the `lockdown-mode` fact see Lockdown Mode that another account turned on. The fact reads `LDMGlobalEnabled` as the connection account, and macOS writes that key only for the account that turns Lockdown Mode on.
```

```{todo}
Test on macOS 27 whether a standard account can remove a profile of the system, installed by hand for a `profile` record, in System Settings > General > Device Management. If it can, set `PayloadRemovalDisallowed` to `true` in the profiles of the records: the device management reference of macOS 27.3 says that macOS then asks for an administrator before it removes the profile.
```

```{todo}
Evaluate a record that deletes the models of Apple Intelligence, which the profile of the `server` role leaves on the disk. The `ResetAssetSets` operation of [`com.apple.assetsubscriptiond`](services/com.apple.assetsubscriptiond.md) deletes them: a report says that `osascript -l JavaScript` passes the check of signature of macOS 27.3, and that a Core ML model on the Neural Engine still runs without the models. macOS can then download them again. The download block of [`com.apple.mobileassetd`](services/com.apple.mobileassetd.md) keeps them away, with one key per asset type: `com.apple.MobileAsset.UAF.FM.GenerativeModels`, `com.apple.MobileAsset.UAF.FM.Visual`, `com.apple.MobileAsset.UAF.FM.CodeLM`, `com.apple.MobileAsset.UAF.Photos.MagicCleanup` and `com.apple.MobileAsset.UAF.Photos.SpatialPhotosRelive`. A block on a closed local port holds each macOS update for up to two hours of awake time: see `INSTALL_TIMEOUT` in `inframac/ops/updates.py`. A block on a missing folder of Apple's download server fails within seconds, a report says. On a server, such a block did not act across the update from macOS 27.2.1 to 27.3.1, which brought no new model: before a record uses it, test it across an update that brings new models, with the notes of `mobileassetd`. Another report describes a delete by hand, with SIP off, on a beta of macOS 27. It says that macOS downloads a set again unless the delete also takes its manifests in `manifests/` and `manifests/staged/` of `AssetsV2`, its entry in `locks/com.apple.UnifiedAssetFramework/`, and the rows of its clients in the database of `assetsubscriptiond`, which root can edit with SIP on. The same report keeps `com.apple.MobileAsset.UAF.FM.GenerativeModels`, the largest set, away with an empty folder in its place, locked with the `schg` and `uchg` flags. A third report frees the models with SIP on and no private service, on a beta of macOS 27.2: a Siri language other than that of the Mac makes Apple Intelligence not eligible, `mobileassetd` then drops its locks within seconds and logs `AUTO-LOCKER ENTRY_REMOVE`, and a purge of its `CacheDelete` service deletes the models. The notes of [`com.apple.eligibilityd`](services/com.apple.eligibilityd.md) give the write that changes the Siri language. That report says that the language held across an update, and that the subscriptions of a deleted account keep the models. On a `server` of macOS 27.2.1, the records turn off `eligibilityd` and `assetsubscriptiond`: a new Siri language changed no answer, as the files of `eligibilityd` kept the answers of its last run. There, `locks/com.apple.UnifiedAssetFramework/` held no entry for `com.apple.MobileAsset.UAF.FM.GenerativeModels`, and its 11 GB stayed on the disk.
```

```{todo}
On a test Mac with an update of macOS to install, put `/usr/bin/env NSUnbufferedIO=YES` in front of the `softwareupdate` that `install` of `inframac/ops/updates.py` runs, then run `update --install`. If the update installs as before, keep that change, so that the output of a run that `INSTALL_TIMEOUT` stops holds the lines that `softwareupdate` printed: see the docstring of that module.
```

```{todo}
Read a `password` reference from Proton Pass through `pass-cli`, beside the keychain. Proton Pass CLI `2.8.0` gives an unattended run a [personal access token](https://github.com/protonpass/pass-cli/blob/2.8.0/docs/public/docs/commands/personal-access-token.md), which always expires.
```

```{todo}
meta-package-manager `8.4.0` keeps the comments of the file that `dump --update-version` edits. The package file `inframac/data/packages/base.toml` pins `8.3.1`, which drops them: the cooldown holds the pin back until `8.4.0` is old enough. Once the file pins `8.4.0` or later, delete the sentence on the comments from the docstring of `inframac/ops/packages.py`.
```

```{todo}
On a desktop where Helium was installed by hand, without Homebrew, run `apply` with the `packages` record that names `desktop.toml`. If `mpm restore` stops with `It seems there is already an App at`, make the change take over the app with `--adopt`, or report the app as a step done by hand: see the docstring of `inframac/ops/packages.py`.
```

```{todo}
On a desktop that holds a version of Helium older than the one of `desktop.toml`, run `apply` with the `packages` record that names that file. A report says that an upgrade of a cask marked `auto_updates` stops with `It seems there is already an App at`. If `mpm upgrade` stops so, make the change upgrade such a cask with `--force`: see the docstring of `inframac/ops/packages.py`.
```

```{todo}
On a test Mac, move to the Trash the app of a cask that a `packages` record installs, then run `check` on that record. Homebrew 7.0.22 still lists such a cask, like one whose install a Ctrl-C stopped: see the docstring of `inframac/ops/packages.py`. If `check` finds no change to make, make the check also find the app of each cask, and make the change run `brew reinstall --cask` on a cask whose app is missing.
```

```{todo}
On a test Mac with the `workstation` role whose `owner` account does not run `brew`, open Terminal in the `owner` account, and read whether the Monokai Soda profile shows its font, `SauceCodeProNF`. The cask `font-sauce-code-pro-nerd-font` puts its fonts in `~/Library/Fonts` of the account that runs `brew`: see the docstring of `inframac/ops/packages.py`. If the profile lacks the font, make the `packages` record of `workstation.toml` put the fonts in `/Library/Fonts`, with `--fontdir=/Library/Fonts` in `HOMEBREW_CASK_OPTS`.
```

```{todo}
On a test Mac, export `XDG_CONFIG_HOME` from the `~/.zshrc` of an account, apply the `homebrew-tap` records over SSH to that account, then run `brew trust` in Terminal. Homebrew 7.0.22 keeps the trust in `$XDG_CONFIG_HOME/homebrew/trust.json` when that variable is set, and in `~/.homebrew/trust.json` when it is not: see the docstring of `inframac/ops/packages.py`. A command over SSH runs in a zsh that reads `~/.zshenv` alone. If Terminal lists none of the packages that the records trust, make the records trust them in the file that the shells of the account read.
```

```{todo}
On a test Mac, add a `homebrew-tap` record that names one formula of its tap, where that formula depends on another formula of the same tap, then install it with a `formula` record. Homebrew 7.0.22 loads no dependency from a tap that the account does not trust: see the docstring of `inframac/ops/packages.py`. If `apply` stops with `Refusing to load formula`, make the record also trust the formulae of its tap that each named formula depends on.
```

```{todo}
Once a Magic Keyboard with Touch ID is at hand, test its Touch ID on its cable, on a server with SIP off. The records keep `bluetoothd` off there, and the Apple Platform Security guide does not say whether the cable carries the Touch ID data. Write the result in the server tutorial: a Mac mini or a Mac Studio has no sensor of its own.
```

```{todo}
Evaluate an app that quits each app with no window left, like SwiftQuit, for the `owner` account of desktops. On macOS, Helium and most other apps keep running after their last window closes, and hold their memory, while the records of `helium.toml` rely on a quit of Helium to delete its site data. Read its source at a release past the cooldown, and list the privacy permissions that it asks for, before a record installs it.
```

```{todo}
Evaluate an MDM server for workstations, like a self-hosted one, which a Mac joins with one approval at its screen. Its profiles would then allow what a person approves by hand today: the system extension and the network filter of LuLu, and the privacy permissions of the apps of a workstation, like Full Disk Access for BlockBlock and KnockKnock, and Accessibility for Amethyst and MonitorControl. Apple's specifications mark the [System Extensions](https://github.com/apple/device-management/blob/4247d8083a5d86f9e10df303ba5f60d7e5f48f3c/mdm/profiles/com.apple.system-extension-policy.yaml) and the [Privacy Preferences Policy Control](https://github.com/apple/device-management/blob/4247d8083a5d86f9e10df303ba5f60d7e5f48f3c/mdm/profiles/com.apple.TCC.configuration-profile-policy.yaml) payloads `allowmanualinstall: false`: no profile installed by hand carries them. On macOS 27.3.1, the XPC services of the ConfigurationProfiles framework that install these two payloads, and those of kernel extensions and managed login items, carry `The profile must originate from a user approved MDM server.` and `The profile must be a system profile. User profiles are not supported.` The reference of macOS 27.3 deprecates the Accessibility key of the privacy payload from macOS 27.0. macOS then shows a notification for each app that the key names: see the docstring of `inframac/ops/privacy.py`. The server reaches each Mac through the push service of Apple, with a push certificate that lasts a year. Guides of 2019 and 2021 renew it with the same Apple Account: a new certificate has a new topic, and each Mac must then enroll again. The portal of Apple for push certificates takes a request that a vendor certificate signed, which the MDM CSR option of the Apple Developer site gives. Replies of 2023 to 2025 say that Apple adds this option to a paid developer account on request, and that the vendor certificate also lasts a year. A Mac enrolled by hand can remove its enrollment: see [`com.apple.ManagedClient.enroll`](services/com.apple.ManagedClient.enroll.md).
```

```{todo}
Evaluate whether to merge the macOS capture code of [kdeldycke/mpm-app](https://github.com/kdeldycke/mpm-app) with `tools/screen.py` and `tools/first_login.py`, then to make them one `inframac` command. Both inframac tools capture the screen of another Mac over Screen Sharing, at half size. mpm-app photographs its own session with `screencapture`, in light and dark appearance. It raises a 2x virtual display over a 1x screen, and opens menus with `AXPress` or a real `CGEvent`. It closes the privacy alerts and crops each picture to its window. It keeps the committed picture when a new one differs by noise only. Each capture workflow of mpm-app would then call a pinned `inframac` in one line, through the `local` transport. mpm-app would keep only its own setup, like the stand-in `mpm` and the fixture of packages. The screenshot scripts of [mpm](https://github.com/kdeldycke/meta-package-manager/blob/0f37dcf5e82c46392bc63c4426363518cf95e59e/docs/cli_screenshots_update.py) and [mdedup](https://github.com/kdeldycke/mail-deduplicate/blob/24c8c5ea3b0f829bc266b89daf0f47fe7a7af2f4/docs/cli_screenshots_update.py) call [`click-extra screenshot`](https://kdeldycke.github.io/click-extra/screenshots.html) in the same way, for their terminal screenshots and animations.
```

```{todo}
Evaluate a scan of Apple's restore images (IPSW) for the versions of macOS that no GitHub-hosted runner has, like `14` and older. Each image holds the system binaries of its version, and a Linux runner can download it. First, test whether a Linux runner can read the system volume and the shared cache of an image. `inframac lint-records --save` reads the binaries and the version of the running Mac: to scan an image, it needs an option that names the root folder of the extracted image. Then a temporary workflow saves one scan per image, and `inframac lint-records --load … --update` merges the scans into `inframac/data/keys.toml`. Delete the workflow after the merge.
```

```{todo}
On a test Mac where `mdutil -s /System/Volumes/Data` prints `Index is read-only.`, run `check` with a `spotlight` record that sets `indexing = true`, then look for a new file with `mdfind`. A report says that Spotlight indexes no new file in that state: see the docstring of `inframac/ops/spotlight.py`. If `check` finds no change to make while `mdfind` finds no new file, make the record read the Data volume too, and count that answer as off.
```

```{todo}
On a test Mac with macOS 27.3 and SIP on, add a folder of the home to `Exclusions` of `/System/Volumes/Data/.Spotlight-V100/VolumeConfiguration.plist` as root, and restart `mds`. Then write a file into the folder, and look for it with `mdfind -onlyin` 60 seconds later. Run `mdutil -E /`, and read the list again. Write the results in the docstring of `inframac/ops/spotlight.py`.
```

```{todo}
On a test Mac with macOS 27.3, apply a `no-acl` record to a folder that holds an ACL, and a named pipe in a subfolder. If the change waits until `--timeout` stops it, as `chmod -R -N` waited in a scratch folder of a laptop under macOS 27.3.1, make the change clear the list of each entry with a `chmod -N` of its own, a folder before what it holds, like `find {folder} -exec /bin/chmod -N {} ';'`: see the docstring of `inframac/ops/paths.py`.
```

```{todo}
Evaluate a `sysctl` record that writes one line of `/etc/sysctl.conf` in place of its LaunchDaemon. On macOS 27.3.1, the startup sets the names of that file: see the docstring of `inframac/ops/sysctl.py`.
```

```{todo}
On a Mac of macOS 15, list the Command Line Tools that `softwareupdate --list` offers. If the list holds both forms of label that the docstring of `inframac/ops/packages.py` names, make the `command-line-tools` record pick the newest tools by the version after the last hyphen of the label: `sort -V` puts the older form last.
```

```{todo}
Update a test Mac with the Command Line Tools to a new major version of macOS, then check whether `xcode-select -p`, which the `command-line-tools` check reads, still succeeds. A report says that such an update usually deletes the tools: see the docstring of `inframac/ops/packages.py`. If it succeeds, make the check also test for `/Library/Developer/CommandLineTools/usr/lib/libxcrun.dylib`. A setup says that the tools 14.3.1 stayed after updates to macOS 26.7.1, where Homebrew 7.0.22 builds from source only with the tools 26 or later. If the tools stay, also make the check compare the version of their receipt with the major version of macOS, and install the newest tools when it is lower.
```

```{todo}
On a test Mac under a macOS below 27, select Xcode with no Command Line Tools, run `check` on the `command-line-tools` record, then build a formula from source with `brew install --build-from-source`. `xcode-select -p`, which the check reads, then prints the folder of Xcode. Homebrew 7.0.22 stops such a build with `Xcode alone is not sufficient on` and the name of the macOS: see the docstring of `inframac/ops/packages.py`. If the check passes while the build stops, make the check test for `/Library/Developer/CommandLineTools/usr/bin/clang`, as Homebrew does. Run the test again on macOS 27 once Homebrew knows the SDK of macOS 28.
```

```{todo}
On a test Mac of macOS 27, paste in Terminal a command copied in Safari, with and without the Command Line Tools in `/Library/Developer`, after you delete the key `LastTerminalStartTime` of `com.apple.Terminal`. A report says that, on macOS 26.4, Terminal shows no *Paste Blocked* alert while `/Library/Developer` exists: see the note of [`com.apple.security.xprotectd`](services/com.apple.security.xprotectd.md). If so, the `command-line-tools` record of the `base` role keeps the alert off on each Mac: say so in its note. Also read what `UserAcknowledgedPasteWarning`, another key of `com.apple.Terminal` that the binary of Terminal carries, changes.
```

On macOS 27.3.1, the manual page of `curl` says that it reads a default config file, like `~/.curlrc`, even when `--config` names another file, unless `-q`, or `--disable`, is its first option. The engine runs `/usr/bin/curl` with no `-q`: to download the installer package of Homebrew and the files of a Chromium extension, to read the answer of the Chrome Web Store about an extension, and to call the API of Tailscale from the controller. A dotfiles repository of 2021 to 2025 sets `user-agent`, `ipv4`, `connect-timeout`, `retry` and `progress-bar` in its `.curlrc`, and passes `--disable` first in one alias. The same manual page advises against `--retry-all-errors` in that file, as a retry can then send or receive the same data twice.

On a server under macOS 27.3.1, a `~/.curlrc` that held `write-out = "%{http_code}\n"` in an `owner` account made `curl` print `200` after the answer of the Chrome Web Store, behind its closing `</gupdate>` tag. A `chromium-extension` record with `webstore = true` still read the newest version in that answer, then installed it in that account.

A report that names no version of macOS says that macOS creates each home folder with mode 700. The discussion of the mSCP rule `os_home_folders_secure` says that, by default, each account can list the top of the home folder of another account. On macOS 27.3.1, `inframac account add` created each home folder with mode 700, and a standard account could not list the home folder of an `admin` account. On a desktop under the same version, two home folders had mode 700, with the ACL `group:everyone deny delete`. So no record applies that rule.

```{todo}
Read the [release notes of macOS](https://developer.apple.com/documentation/macos-release-notes) and the security content of each update of macOS that the [Apple security releases](https://support.apple.com/en-us/100100) page lists. Write each fact that they give about a service, a setting or a record into the catalog, the records and the docs, with its version of macOS. Then read the notes of each new version of macOS when it ships.
```
