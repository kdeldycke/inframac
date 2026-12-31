# {octicon}`stack` Set up a server

A server runs headless: you reach it over SSH and Screen Sharing, and macOS leaves its memory to the work it serves, like a language model. This page sets up a server from a fresh install of macOS, with the `server` machine role and an account of the `admin` role.

## Before you start

- A Mac with macOS 27 and a controller, prepared as [Bootstrap a new Mac](bootstrap.md) says: an administrator account, FileVault and Remote Login on the Mac, an SSH key and two `Host` aliases on the controller. With FileVault on, the Mac starts locked, and inframac unlocks it over SSH.
- An inventory folder on the controller, that the configuration file or `INFRAMAC_INVENTORY` names.
- Screen Sharing turned on once at the screen of the Mac, in System Settings > General > Sharing. On macOS 27.2.1, that switch lets the Screen Sharing agent capture the screen and control the mouse and keyboard. The role turns Screen Sharing on with `launchctl`, which gives the agent neither permission. The `kickstart` tool of Remote Management does not give them either. On macOS 27.3.1, `kickstart -activate` only reads the two permissions, and prints a line for each missing one, like `Screen recording might be disabled. Screen Sharing or Remote Management must be enabled from System Settings or via MDM.` Without the switch, Screen Sharing accepts the password, then refuses the session: `Screen Sharing is not permitted on "orchard-mac". Disable and re-enable Screen Sharing or Remote Management in System Settings before trying again.` To fix it, turn Screen Sharing off, then on, at the screen. Until then, `check` reports the `remote-access:screen-sharing` record ✋ blocked.

## Steps

1. Add a machine file to the inventory, like `orchard-mac.toml`:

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

2. Put the password of the account in the login keychain of the controller. The command asks for it, so it stays out of the shell history:

   ```shell-session
   $ security add-generic-password -U -a "$USER" -s orchard-mac-alice -w
   ```

3. Prepare the Mac, then apply its records:

   ```shell-session
   $ inframac bootstrap orchard-mac
   $ inframac apply orchard-mac
   ```

4. Restart the Mac once, to test the unlock over SSH:

   ```shell-session
   $ inframac reboot orchard-mac
   ```

5. Compare the Mac with its records:

   ```shell-session
   $ inframac check orchard-mac
   ```

## What the server role sets

| Area       | Records                                                                                                                                                                                                                                                                                                                                                                                                                 |
| :--------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Access     | SSH with keys only and no SSH login of root, the `sudo` rule of the account that the controller connects as, Remote Login and Screen Sharing.                                                                                                                                                                                                                                                                           |
| Power      | No sleep and no disk sleep on the charger, a wake for network access, and the display off after 1 minute without input. No App Nap for the apps of the `admin` account, which it slows once the display is off.                                                                                                                                                                                                         |
| Sound      | No startup chime. With `coreaudiod` off while SIP is off, macOS lists no output device, so no sound plays.                                                                                                                                                                                                                                                                                                              |
| Network    | Tailscale, from its Homebrew formula, logged in to its tailnet. No Wi-Fi and no Thunderbolt Bridge: only Ethernet. A read-only status page of Tailscale on `localhost:8088`, in each admin session, as a favorite of Safari.                                                                                                                                                                                            |
| Accounts   | The accounts of the machine file, created when missing, a private home folder for each account, no guest in FileVault, and no onboarding panes at the first login of a new account.                                                                                                                                                                                                                                     |
| Updates    | No automatic download or install of macOS, of its data files or of the apps: see below. macOS still installs its Background Security Improvements by itself.                                                                                                                                                                                                                                                            |
| Console    | The login window after the FileVault unlock, so that no account logs in and no agent of a session starts.                                                                                                                                                                                                                                                                                                               |
| Desktop    | A black wallpaper and no widgets for the `admin` account and the guests, and no screen saver for `admin`. The Dock of `admin` holds System Settings, Terminal, Activity Monitor, Console, System Information, Disk Utility, Keychain Access and Safari, and that of a guest System Settings alone. No app reopens at login, and Tips posts no notification.                                                             |
| Sessions   | Each GUI session idle for 2 hours ends, of any account, and an SSH session with no traffic for 2 hours closes: see below.                                                                                                                                                                                                                                                                                               |
| Background | No Spotlight index. Daemons, and agents in the sessions of the `admin` account and the guests: more than half of the background services of macOS, each one that the [policy](../roles.md#policy) does not keep, from most families. The [roles page](../roles.md) counts their records. Most of them stay on while SIP is on: see below. A profile turns off the features of Apple Intelligence, also while SIP is on. |

The `base` role, which `server` includes, adds the names of the machine, the packages, the security settings, and a charge limit of 80% with optimized battery charging. It also sets High Power Mode on the charger, and Automatic on battery, so that the battery lasts through a power cut. A Mac without High Power Mode stays out of Low Power Mode. Time Machine and the settings that name a person, a device or a network go in the machine file.

From the command line, a standard account can power the Wi-Fi radio on again, but not the Wi-Fi service: `networksetup` answers `Command requires admin privileges`.

```{todo}
- Check whether a standard account in a Screen Sharing session can turn Wi-Fi back on, from Control Center and from System Settings. Then turn Bluetooth off, if a standard account cannot turn it back on.
- Add a firewall record with stealth mode to the role, with an allow rule for `tailscaled` and each other program that takes connections and that the firewall does not allow by itself. On macOS 27.2.1, stealth mode kept `sshd` and Screen Sharing open. At the login window, the firewall held the connections to the other programs until an account logged in and answered. A question that nobody answered became a block rule at logout. A rule for one Go program from Homebrew would allow them all: see [`com.apple.alf`](../services/com.apple.alf.md).
- Log a server in to the tailnet with an auth key from the keychain of the controller, so that the `tailscale` record needs no login page. With Tailnet Lock on, a signing node must sign the new node too.
- Test the boot argument `serverperfmode=1`, which a report says gives more resources to server apps. The source of the kernel of macOS 15.6 and 26 raises the limits of a Mac with 16 GB or more. On a Mac with Apple silicon and 32 GB, `kern.maxproc` goes from 8000 to 10000, and `kern.ipc.somaxconn` from 128 to 2048. The docstring of `inframac/ops/nvram.py` lists the other limits. Compare what `sysctl -a` prints before and after, with SIP on and off. Run the test on a Mac with Apple silicon: a server setup script for macOS 15.7.3 says that Apple supports the argument on Intel Macs only. On macOS 27.3.1, the kernel has `kern.serverperfmode`, which read 0 on a Mac with no boot arguments. A report says that `nvram` refused the write as root in a VM of macOS 10.15: `nvram: Error setting variable - 'boot-args': (iokit/common) not permitted`.
- Test whether larger TCP buffers help a server. Set `net.inet.tcp.autorcvbufmax` and `net.inet.tcp.autosndbufmax` above their 4194304 of macOS 27.3.1. Compare the throughput of one transfer over a link with a long delay, before and after. A server setup script for macOS 15.7.3 raises them, with `kern.ipc.maxsockbuf`, and says that larger buffers keep more data in flight. If they help, add a `sysctl` record of the server role for them.
- Test `autorestart` at 1 on a desktop server, like a Mac mini. The manual page of `pmset` of macOS 27.3.1 describes it as an automatic restart on power loss. Cut the power, then check that the Mac starts again, and that `inframac unlock` unlocks FileVault over SSH. Then add a `power` record of the server role for it. On a laptop under macOS 27.3.1, `pmset -g cap` lists no `autorestart`. A report on macOS 26.4.1 says that a Mac Studio with `autorestart` at 1 started again 53 seconds after a cut of power, then waited at the FileVault login window. The same manual page lists `autorestartatconnect`, an automatic restart on power connect, which `pmset -g cap` of that laptop does not list either. A tool of December 2026 says that, on a Mac mini of 2024 or later, `autorestart` at 1 starts the Mac after a cut of power but not after a clean shutdown, that `autorestartatconnect` at 1 starts it after both, and that it sets `autorestart` to 0. It names the setting *Start up when power is connected* of the Energy settings. Test both keys, and set the one that starts the Mac after both.
- Test `systemsetup -setrestartfreeze on` on a server. The manual page of `systemsetup` of macOS 27.3.1 says that it makes the server restart after the system freezes. Read the state before and after with `systemsetup -getrestartfreeze`, which needs root. A setup script of 2022 says that `systemsetup` can print `Error:-99` and still make the change. A setup script of April 2025 comments out this command, with the note `Error -99`.
- Test whether an empty `DesktopPicture` in `/Library/Preferences/com.apple.loginwindow` lowers the memory that macOS uses at the login window. A report that names no version of macOS says that it takes the picture off the login window.
```

## Updates by hand

A server installs no update by itself, apart from the Background Security Improvements, the small security fixes that Apple publishes between two updates of macOS: see the [App Store records](../records/app-store.md). Every week or month, review what is pending, then install it when the downtime suits:

```shell-session
$ inframac update orchard-mac
$ inframac update orchard-mac --install
```

The service records of a server stop `cloudd`, through which XProtect gets its data, and `nfcd`, which an update of macOS needs on a laptop: `update` starts them for the run, then turns them off again. They keep `mobileassetd` on, without which `softwareupdate --list` leaves out the updates of macOS. It also brings the trust store, a list of revoked keys, the kernel extensions that macOS refuses and the time zone data, which macOS asks for on a schedule of its own. An update that restarts the Mac takes the password of the account on stdin. On macOS 27.2.1, that restart unlocked FileVault by itself: `update` unlocks over SSH, as `reboot` does, only when the `sshd` before the unlock answers.

The update of a server from macOS 27.2.1 to 27.3.1 reset no record: each change that `check` found after it was older than the update.

A report says that the upgrade of a laptop from macOS 26.7.3 to 27.2.1 kept the line of Touch ID in `/etc/pam.d/sudo_local`, while `/etc/pam.d/sudo` came new with the system. It also kept the firewall and its stealth mode, `LSQuarantine` at 0, the submission of diagnostics off, the automatic download of updates off, the override that turns off a third-party agent, and a shell added to `/etc/shells`.

A report on macOS 26.7 says that `softwareupdate --list` listed the upgrade to macOS 27 like any other update, and that `softwareupdate -ia` started its download: see the docstring of `inframac/ops/updates.py`. `update --install` runs `softwareupdate --install --all`.

```{todo}
On a test Mac whose `softwareupdate --list` lists an upgrade to the next major version of macOS, run `inframac update` with no `--install`, and read whether its table lists the upgrade. If it does, make `update --install` install by label only the updates of the installed major version, and name each upgrade that it leaves out. The product key of an upgrade in `RecommendedUpdates` ends with `_major`: see the docstring of `inframac/ops/updates.py`.
```

On a server under macOS 27.3.1, the catalogs of `PKITrustStore`, `PKITrustSupplementals`, `AppleKeyServicesCRL2`, `KextDenyList` and `TimeZoneUpdate` in `/System/Library/AssetsV2` each got a new date within 16 hours after `mobileassetd` went back on.

## At the console

With FileVault on, the first screen after a restart unlocks the disk, and looks like the login window. A server then stops at the real login window, instead of logging the account in: at the console, log in twice. The agents of a session, like Siri's, start only when someone logs in, through Screen Sharing for example.

```{warning}
On a MacBook, the built-in screen goes black when the login window starts, and no key lights it again. The role turns `corebrightnessd` off, and WindowServer then logs `Display 1, no brightness handler registered`: nothing sets the brightness of the screen. The server keeps running and answers over SSH. A black screen is not a crash: check the server over SSH before you force a restart.
```

To light the screen for a step at the console, start `corebrightnessd` again over SSH. On macOS 27.2.1, the screen lights without a restart. The next `apply` turns the daemon off again:

```shell-session
$ sudo launchctl enable system/com.apple.corebrightnessd
$ sudo launchctl bootstrap system /System/Library/LaunchDaemons/com.apple.corebrightnessd.plist
```

To read the state of Tailscale at the console, like after the server joins a new network, open this page in Safari. A LaunchAgent of each admin account serves it read-only, to that Mac only:

```text
http://localhost:8088
```

When `apply` adds the agent, macOS shows the *App Background Activity* notice: "tailscale" can run in the background. The notice names the program of the agent, not its label.

The Safari of each admin account has two favorites: this page, and the status page of inframac, with the report of the last `apply`. `apply` writes that page in the home folder of the account it connects as: see [Status page](../cli.md#status-page). The role writes the bookmarks of Safari where the account has none yet: an account whose Safari already saved its own bookmarks keeps them. Pin the tab of a page by hand: no record sets it.

At the first click on the favorite of the status page, Safari 27.2 of macOS 27.2.1 asks to confirm the file that it loads: click *Confirm*. Safari keeps that access for the path of the page, also after a later run writes the page again.

A report of December 2026 says that, on a Mac behind an IP-KVM, Keyboard Setup Assistant opens at the first login, as macOS does not know the keyboard of the KVM. Its Quit button is dimmed, and the keyboard works while its window stays open.

On macOS 27.3.1, `loginwindow` opens no Keyboard Setup Assistant while `disableKeyboardSetupAssistant` of `/Library/Preferences/com.apple.loginwindow` is true: its code then logs `preference set to disable keyboard setup assistant`. macOS keeps the type of each keyboard that it knows in `keyboardtype` of `/Library/Preferences/com.apple.keyboardtype`. On a laptop under that version, that dictionary held `50475-1133-0` at 40, with the product ID and the vendor ID of the keyboard. A report of December 2026 on macOS 27.2.1 adds such an entry for its own keyboard, so that the assistant stays closed.

```{todo}
On a server whose keyboard macOS does not know, like that of an IP-KVM, set `disableKeyboardSetupAssistant` of `/Library/Preferences/com.apple.loginwindow` to true, delete the entry of that keyboard from `/Library/Preferences/com.apple.keyboardtype`, and restart. If Keyboard Setup Assistant stays closed, add a `defaults` record for that key to the `server` role.
```

## Touch ID

A server keeps Touch ID on, for the password prompts at its screen, like the install of a profile. No account has a finger until someone enrolls one at the Mac, and the enrollment asks for the password of that account. The onboarding profile skips the Touch ID pane of the first login.

A finger acts only at the sensor of the Mac: it unlocks the screen and answers the administrator prompts. It never acts over SSH or Screen Sharing. macOS still asks for the password at the first login after a restart, which unlocks FileVault, after 48 hours without an unlock, and to add or delete a finger. An account holds up to 3 fingers, and a Mac up to 5.

The Touch ID & Password pane of System Settings needs the `com.apple.commerce` agent, which the records turn off in the sessions of the `admin` account and the guests. Without it, on macOS 27.2.1, the pane dims its Touch ID settings and shows each one off, while `bioutil -r` still reads them as set, and an enrolled finger still unlocks the screen. With SIP on, `launchd` loads the agent whatever its override: skip steps 3 and 6.

To add or delete a finger of an account:

1. On a MacBook, light the built-in screen: see [At the console](#at-the-console).

2. Log in to the account at the screen.

3. Over SSH, turn the agent on in the session of the account, by its user ID:

   ```shell-session
   $ id -u alice
   501
   $ sudo launchctl enable gui/501/com.apple.commerce
   $ sudo launchctl bootstrap gui/501 /System/Library/LaunchAgents/com.apple.commerce.plist
   ```

4. Quit System Settings if it runs, then open System Settings > Touch ID & Password.

5. To add a finger, click Add Fingerprint, type the password of the account, then follow the instructions on the screen. To delete a finger, click it, type the password, click Unlock, then click Delete.

6. Turn the agent off again, as the next `apply` does:

   ```shell-session
   $ sudo launchctl disable gui/501/com.apple.commerce
   $ sudo launchctl bootout gui/501/com.apple.commerce
   ```

To count the fingers of each account over SSH:

```shell-session
$ sudo bioutil -c -s
```

`bioutil` reads the fingers from `biometrickitd`. On macOS 27.2.1, while that daemon is off, it prints `There are no biometric templates in the system.`, even for a Mac with an enrolled finger.

A Mac with no sensor of its own, like a Mac mini or a Mac Studio, needs a Magic Keyboard with Touch ID. The role keeps Bluetooth off, for its wireless attack surface, so the keyboard stays on its cable. Whether Touch ID works through the cable is untested: see [Open work](../design.md#open-work).

## Screenshots over SSH

An agent at the controller can capture the screen of a server with `screencapture`, once SSH may record the screen. This step is optional. An SSH login of the controller account already has full disk access and root: the step adds a view of the screen. macOS grants it only at the screen:

1. In System Settings > Privacy & Security > Screen & System Audio Recording, click + below the list, then authenticate.

2. Press Shift-Command-G, type this path, press Return, then click Open:

   ```text
   /usr/libexec/sshd-keygen-wrapper
   ```

3. Turn on the switch of `sshd-keygen-wrapper`.

Then add this record to the machine file, so that `check` reports it ✋ blocked when the access goes away:

```toml
[[privacy]]
service = "ScreenCapture"
client = "/usr/libexec/sshd-keygen-wrapper"
roles = ["server"]
```

On macOS 27.2.1:

- The first capture shows a prompt that names `screencapture`, which asks to bypass the private window picker. The capture does not wait for an answer, and macOS shows the prompt again 30 days later.
- A purple dot shows at the right end of the menu bar while captures run.
- The password prompt of an administrator does not show in the captures.

## Idle sessions

Every 10 minutes, the LaunchDaemon `inframac.idle-logout` ends each GUI session idle for 2 hours, of any account, administrators included, with `launchctl bootout gui/UID`. The work that its apps did not save is lost. `launchd` loads the LaunchDaemon at the next restart.

- The session at the screen is idle since the last input of its keyboard or mouse.
- A session in the background, behind the one at the screen, is idle since the daemon first saw it there.
- A Screen Sharing connection counts as input in every session, since the daemon cannot tell which session it drives.

Then the daemon ends the services of macOS that each account with no GUI session keeps, with `launchctl bootout user/UID`. On macOS 27.3.1, an ended session left about 20 of them, with 85 to 284 MB in three tests. The daemon keeps them while the account runs any other process, like an SSH session, which would lose these services.

To see what the daemon would do now, run its script with `-n`:

```shell-session
$ sudo '/Library/Application Support/inframac/idle-logout' -n
```

An SSH session closes after 2 hours with no traffic. A command that prints nothing for that long loses its session too.

## New account onboarding

At the first login of each new account, macOS runs its onboarding: panes like Apple Account, Siri and Screen Time. The server role skips them with an empty `.skipbuddy` file in the home folder of each account: on macOS 27.3.1, Setup Assistant then does not start. The file must be there before the first login. So add a new account to the machine file and apply the records first, as `inframac account add` does.

A configuration profile skips the panes of an account that logs in before its records apply, and macOS installs a profile only at the screen. The server role puts the profile on the Mac, and `check` reports its `profile` record ✋ blocked until you install it:

1. Log in to the admin account, at the screen or through Screen Sharing, then open the profile:

   ```shell-session
   $ open '/Library/Application Support/New account onboarding.mobileconfig'
   ```

   macOS shows the *Profile Downloaded* notice. Its OK button only closes the notice: the profile is not installed yet.

   ![The Profile Downloaded notice, with its OK button.](../assets/profile-0-notice.png)

2. In System Settings > General > Device Management, double-click the profile under Downloaded. On macOS 27.2.1, macOS removes the profile from Downloaded 8 minutes after you open it. If Downloaded does not show, open the file again.

   ![The profile under Downloaded, not installed yet.](../assets/profile-1-downloaded.png)

3. Click Install.

   ![The details of the profile, with its onboarding setting.](../assets/profile-2-review.png)

4. macOS does not know the author of the profile: click Install again.

   ![The question about the author of the profile.](../assets/profile-3-unknown-author.png)

5. Use Touch ID, or click Use Password and type the password of the admin account.

   ![The request for administrator access.](../assets/profile-4-administrator.png)

The profile then shows under Device:

![The installed profile, with its one setting.](../assets/profile-5-installed.png)

No profile skips the Age Range pane: a `defaults` record of each account does.

## Apple Intelligence

A second profile turns off the features of Apple Intelligence, like Siri, Writing Tools and the summaries. It also restricts the advertising identifier, News, Game Center and the internet results of Spotlight, and keeps dictation and translation on the Mac. Unlike the service records, it holds while SIP is on. The server role puts it on the Mac, and `check` reports its `profile` record ✋ blocked until you install it. Install it as the steps above say, from its own file:

```shell-session
$ open '/Library/Application Support/Apple Intelligence off.mobileconfig'
```

The profile leaves the models on the disk and blocks no download: a download blocked on a closed local port holds each macOS update for up to 2 hours of awake time. No key of a profile turns off Visual Intelligence, Siri AI or the natural-language editing of Calendar. The role keeps Siri AI and Visual Intelligence off through their feature flags. These hold while SIP is on too: see [SIP on or off](#sip-on-or-off).

## Guest accounts

A guest logs in to a standard account. `inframac account add` writes the account to the machine file, then creates it and applies its records, in one run:

```shell-session
$ inframac account add orchard-mac bob --full-name 'Bob Apple' --ssh-key 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOrangeTreeInTheGardenOfTheBakery00000000 bob@laptop'
```

- The command asks for the password of the new account at a hidden prompt. Screen Sharing asks for that password, while SSH takes the keys alone. The machine file keeps no password. The prompt asks again for a password longer than 63 bytes: Apple's login of Screen Sharing carries 63 at most, and the TigerVNC viewer refuses a longer one with *Password is too long*.
- The run creates the account, writes its keys to its `~/.ssh/authorized_keys`, and lets it in through Remote Login and Screen Sharing, all before its first login. `--no-remote-login` or `--no-screen-sharing` keeps it out of one of them.
- Give the role `guest` or `admin` to each account that people reach over Screen Sharing. On macOS 27.3.1, a viewer that leaves an account with all the services of macOS cuts the viewers of the other accounts. These two roles turn off [the service behind it](../services/com.apple.liveactivitiesd.md).
- Run `add` again to change the account: an option that you leave out keeps its value.
- The first login of an account resets its Dock to the apps of macOS, and the swipe of three fingers of an `owner` account. With `--wait`, `add` waits for that login while the account has never logged in, on a later run too, then sets the records of the account again. Without it, run `add` again after that login.
- For a new account, the run prints a message to send to the guest. It tells them how to reach the account: through the page of the [`guest-page`](../configuration.md#inventory) key of the machine file, or else through the steps of SSH and Screen Sharing. It holds no password: send that on another channel.

The command writes the account and the records of its access in one block of the machine file, between two marker lines: see [Inventory](../configuration.md#inventory). `check` then reports the drift of the account like that of any other record. Four more commands act on the account in one run each:

| Command                                    | What it does                                                                                                                                                                                                      |
| :----------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `inframac account message orchard-mac bob` | Prints the message to the guest again, from the block of the account.                                                                                                                                             |
| `inframac account lock orchard-mac bob`    | Disables the password, takes the account out of the access lists, ends its session and stops its processes, its SSH sessions included. Its files and its share stay.                                              |
| `inframac account unlock orchard-mac bob`  | Enables the password, and lets the account in again.                                                                                                                                                              |
| `inframac account remove orchard-mac bob`  | Revokes the share, takes the account out of the access lists, deletes the account and its home folder, then deletes its block. It asks you to type the name of the account first. `--keep-home` keeps the folder. |

On macOS 27.2.1, a locked account logs in neither at the screen nor over Screen Sharing, and `sshd` closes the connection of its SSH keys too. The new account gets no [secure token](https://support.apple.com/guide/deployment/use-secure-and-bootstrap-tokens-dep24dbdcf9e/web), so it cannot unlock FileVault at startup. The processes of a guest reach the tailnet as the server does: limit what the server reaches in the policy of the tailnet.

```{todo}
Make `account remove` delete what stays of the account after `sysadminctl -deleteUser`. On a server under macOS 27.3.1, these stayed after `account remove`:

- The folder of the account in `/Library/Managed Preferences`, which holds the settings of its profiles. Check whether a new account with the same name reads them.
- The folder of the account in `/var/db/Wallpapers`, named by its `GeneratedUID`.
- The profiles of the account, which `profiles list -all` still lists under its name. `profiles remove -identifier {identifier} -user {name}` refuses an account with no session, with `UID: {uid} is not logged in`. `profiles sync -type configuration` removes the profiles of each deleted account, and prints `{n} profiles were removed for unknown users.`
- The lookups of deleted accounts by daemons. In the 90 seconds of the first login of a new account, `dasd` and `backgroundtaskmanagementd` failed 43 and 31 lookups of a user ID with `getpwuid`, and `loginwindow` and `powerd` failed 40 and 17 lookups of a name with `getpwnam`. Check whether they cost time, like those of the daemon of preferences.
```

## Desktop access for a third party

A person outside the tailnet, like a relative, can reach a guest account of a server over SSH and Screen Sharing, from macOS, Windows or Linux. Tailscale [shares the server](https://tailscale.com/kb/1084/sharing) with a tailnet of their own. The share reaches the server and nothing else, and the server cannot open a connection to their devices.

Before the first share, store a personal API access token of your tailnet in the login keychain of the controller. Make it on the [Keys page](https://console.tailscale.com/admin/settings/keys) of the admin console. It expires after 90 days at most, and the API refuses to create a share with the token of an OAuth client:

```shell-session
$ security add-generic-password -U -a "$USER" -s inframac-tailscale-api -w
```

1. The third party installs Tailscale and signs in to a tailnet of their own, with MagicDNS on. They send you an SSH public key, the line of a `.pub` file, like the `~/.ssh/id_ed25519.pub` that `ssh-keygen -t ed25519` writes. With [Tailnet Lock](https://tailscale.com/kb/1226/tailnet-lock) on in your tailnet, they also send what `tailscale lock status --json` prints on their device.

2. Add the account, share the server with their login, and give the keys of their device:

   ```shell-session
   $ inframac account add orchard-mac bob --ssh-key 'ssh-ed25519 AAAA… bob@laptop' --share bob@example.com --node-key 'nodekey:… tlpub:…' --wait 60
   ```

   `--node-key` takes the node key then the rotation key, the `NodeKey` and the `PublicKey` of that JSON, or the JSON itself. Tailscale emails the invite to the login. A share out of a locked tailnet works only for a signed node, and the server lists the node of the third party only once they accept the share. With `--wait`, the run waits up to that many minutes, then signs the node from the controller as soon as the server lists it. Without it, run the same command again once they accept.

3. The third party accepts the invite from the email. To accept it, they must be an owner or an admin of their tailnet, like the owner of a new personal tailnet. Each invite works once, and an unused one expires after 30 days.

4. They connect to the full name of the server, like `orchard-mac.tail1234.ts.net`: a shared machine answers to no shorter name.

   - SSH: `ssh bob@orchard-mac.tail1234.ts.net`.
   - Screen Sharing from a Mac: in Screen Sharing, Connection > New Connection, with the full name as the Server Address, the account as the Username, and Standard as the Screen Sharing Type. From macOS 27.3 to a server on macOS 27.2.1 at its login window, a High Performance connection failed: `This Mac was unable to start a High Performance connection to “orchard-mac”. Change the screen sharing type to standard and try again.`
   - Screen Sharing from Windows or Linux: the viewer of [TigerVNC](https://tigervnc.org) 1.14.0 or later, with the full name as the server, then the account and its password. Release 1.14.0 added Apple's Diffie-Hellman login, security type 30, which sends the account and its password. On macOS 27.2.1, a server at its login window shows that window in the viewer: they log in there again with the same account. While another account holds the console, Screen Sharing logs them in to a virtual session of their own, and the console stays with that account. Older releases, like the 1.13.1 of Ubuntu 24.04, lack it. TigerVNC [publishes](https://sourceforge.net/projects/tigervnc/files/stable/) a viewer for Windows that needs no install, and builds for Linux.

The policy of the tailnet that owns the server applies to the users who accept the share. A grant from `autogroup:shared` to the server, on `tcp:22` and `tcp:5900` only, limits them to SSH and Screen Sharing. Name the server in the grant by a host alias: in [tailscale/tailscale#14445](https://github.com/tailscale/tailscale/issues/14445), a rule from `autogroup:shared` to a tag did not reach the shared users.

Anyone who holds the link of an invite can accept it. The `tailscale-share` record reports an invite that another login accepted as ❗ error: revoke it on the [Machines page](https://console.tailscale.com/admin/machines). To pause the access, `inframac account lock` the account. To end it, `inframac account remove` it: the third party loses the server as soon as the share is revoked.

## Charger of a laptop server

A laptop server needs a charger that covers its sustained load. The battery then stays at the charge limit of 80%, and carries the server through a power cut.

With a smaller charger, a Mac on macOS 27.3 takes the rest of the load from the battery. Near 6%, the Mac cuts its load to the power of the charger, and the battery stays at 5 to 6%. The server keeps running, but its battery no longer carries it through a power cut.

A MacBook Pro in High Power Mode showed this under a median load of 126 W:

| Charger                         | Power to the Mac | Battery                                                        |
| :------------------------------ | ---------------: | :------------------------------------------------------------- |
| 96W, through USB-C              |             76 W | From 80% to 6% in 84 minutes, then 5 to 6%, at a load of 70 W. |
| 140W, through MagSafe 3 at 28 V |            131 W | Charges from 7%, under load.                                   |

To compare a charger with the load, read the `Wattage` that `pmset -g ac` prints, and the `SystemLoad` in the `PowerTelemetryData` that `ioreg -rn AppleSmartBattery` prints, in milliwatts.

The same output also shows the wear of the battery. On macOS 27.3.1, it lists `CycleCount` at the top level, and the capacities in mAh only in `BatteryData`, like `DesignCapacity` and `NominalChargeCapacity`. At the top level, `MaxCapacity` and `CurrentCapacity` count in percent, and no key gives the temperature of the battery. A script of 2026 also reads `DesignCycleCount9C` at the top level, and `DailyMaxSoc` and the temperatures of `LifetimeData` in `BatteryData`: on a laptop under macOS 27.3.1, the output held none of them. On that laptop, `system_profiler SPPowerDataType -json` gave the condition of the battery, `Good`, in `sppower_battery_health`, with the maximum capacity in percent and the cycle count. The script says that System Settings shows that condition as *Normal*. Without `-json`, the same command printed `Condition: Normal`, beside `Cycle Count` and `Maximum Capacity`. It also printed the power of the charger as `Wattage (W)`, the number that `pmset -g ac` prints. A dotfiles repository of 2026 reads `Wattage (W)`, `Cycle Count` and `Maximum Capacity` from that output, once `pmset -g batt` names `AC Power`.

A report on macOS 11 says that `MaxCapacity` counts in percent on a Mac with Apple silicon, where it counted in mAh on an Intel Mac. A report on macOS 12 reads the mAh on both in `AppleRawMaxCapacity` and `AppleRawCurrentCapacity`. A report on macOS 27.2 says that these two keys and `DesignCapacity` left the top level for `BatteryData`. It adds that the description of the battery that `IOPSCopyPowerSourcesInfo` of IOKit gives lost its `BatteryHealth` key. On a laptop under macOS 27.3.1, the two keys were only in `BatteryData`, beside `FullChargeCapacity` and `RemainingCapacity`, and that description held no `BatteryHealth` key.

## Memory for a language model

On Apple Silicon, the GPU shares the memory of the Mac, and macOS limits the share that it can wire. With the default, `0`, macOS chooses that share itself. A `sysctl` record in the machine file sets it, now and at each startup:

```toml
[[sysctl]]
name = "iogpu.wired_limit_mb"
value = 59392
roles = ["server"]
```

Set it to the memory of the Mac minus what macOS uses at the login window, plus a margin. The table below gives what macOS used on a server of 32 GB, with SIP on and with SIP off. On a Mac of 64 GB, 58 GB leaves 6 GB to macOS.

## SIP on or off

Servers and their `admin` and `guest` accounts turn off more than half of the background services of macOS 27.2.1, and Spotlight. `launchd` keeps them off only while the file system protections of System Integrity Protection are off, apart from 12 daemons and 3 agents that its `RemovableServices` lists, whose records apply with SIP on too. With SIP on, it loads them at each startup whatever their override, and their records report ✋ blocked, which a drift check does not count as a change. Feature flags keep two of them off with SIP on too: Siri AI and Visual Intelligence. On macOS 27.3.1, `csrutil enable --without fs` turns SIP on apart from these protections, and `launchd` then keeps the services off, as with SIP off. A LaunchDaemon that writes the overrides again at each startup does not help: `launchd` refuses to stop a service that it loaded. A kill does not help either: on macOS 27.2.1, 34 of the 56 daemons that root killed ran again within 10 seconds, and `launchd` starts the others at the next call of a client. Whether to run a server with SIP off is a policy choice. Apple advises to turn SIP off [only for a short time](https://developer.apple.com/documentation/security/disabling-and-enabling-system-integrity-protection).

The values below come from the server role of inframac `0.4.0.dev0`, which turned off 177 daemons, and 359 agents in the `admin` account. The Mac was a laptop with 32 GB, under macOS 27.3.1, with SIP off. For the SIP on column, the overrides of the role were cleared on the same Mac, except those that `RemovableServices` lists, which `launchd` keeps with SIP on.

Memory in use is the anonymous memory that is not purgeable, plus the wired and the compressed memory, from `vm_stat`. On a Mac with Apple silicon under macOS 27.3.1, `vm_stat` counts pages of 16384 bytes, as its first line prints. A status line of 2025 for tmux multiplies these counts by 4096, so on such a Mac it shows a quarter of the memory. The memory of the processes is the sum of their physical footprints, from `footprint -a`. Each value is the mean of the samples 10 to 20 minutes after the startup, or 10 to 15 minutes after the login of the `admin` account. That account ran the same servers in both columns. Its session began 24 minutes after the startup with SIP on, and 69 minutes after it with SIP off.

|                                                      | SIP on  | SIP off |
| :--------------------------------------------------- | :-----: | :-----: |
| Memory in use, at the login window                   | 3.8 GB  | 2.4 GB  |
| Memory of all processes, at the login window         | 1.79 GB | 1.35 GB |
| Processes, at the login window                       |   271   |   161   |
| Memory in use, in a session                          | 11.5 GB | 3.1 GB  |
| Memory of the processes of the account, in a session | 3.07 GB | 0.97 GB |
| Processes of the account, in a session               |   420   |   70    |

On the same Mac under macOS 27.3.1, one sample 12 minutes after a startup with SIP on counted 271 processes at the login window, and 3.2 GB of memory in use. With `csrutil enable --without fs` and the records of the role, it counted 168 processes and 2.3 GB. 12 minutes after the login of an `admin` account made for the test, which ran no server, the account ran 370 processes with SIP on, 64 with `--without fs`, and 63 with SIP off.

At the login window with SIP on, `audiomxd` and `configd` also use about 1.2 cores without a pause. A loop of macOS 27.2.1 and 27.3.1 causes it, and stops only while an account is logged in at the screen: see [`com.apple.audiomxd`](../services/com.apple.audiomxd.md). On the same Mac, 12 minutes after a startup, the load average over one minute was 2.2 with SIP on, and 1.1 with `--without fs` and the records of the role.

The column `--without fs` comes from `csrutil status` and `bputil -d` under `csrutil enable --without fs`, and from tests as root: a write to `TCC.db` and to `/Library/Apple` worked. So did a read of the Documents and Desktop folders of an account, by a `launchd` daemon without full disk access.

|                                                                                 |    SIP on     |   `--without fs`    |       SIP off       |
| :------------------------------------------------------------------------------ | :-----------: | :-----------------: | :-----------------: |
| The services stay off                                                           |      ❌       |         ✅          |         ✅          |
| Startup security                                                                | Full Security | Permissive Security | Permissive Security |
| The Mac starts only a macOS that Apple signed                                   |      ✅       |         ❌          |         ❌          |
| The Mac loads only the kernel extensions of macOS                               |      ✅       |         ✅          |         ❌          |
| Root cannot change the protected files of macOS, like the rules of XProtect     |      ✅       |         ❌          |         ❌          |
| Root without full disk access cannot read the Documents folder of an account    |      ✅       |         ❌          |      untested       |
| Root cannot attach a debugger to the processes of macOS, like the window server |      ✅       |         ✅          |         ❌          |
| The system volume stays sealed                                                  |      ✅       |         ✅          |         ✅          |
| SSH, Screen Sharing and Tailscale work                                          |      ✅       |         ✅          |         ✅          |
| `softwareupdate --list` lists the updates of macOS, outside `inframac update`   |      ✅       |      untested       |         ❌          |

SIP came with OS X 10.11, also under the name rootless, which its files and attributes still use. On macOS 27.2.1, SIP keeps root from changing a path whose flags hold `restricted`, which `ls -lO` lists, like `/Library/Apple` and `/Library/Updates`. Some of these paths also carry the attribute `com.apple.rootless`, like `/Library/Updates`, with the value `SoftwareUpdate`. The attribute also sits on folders without that flag, like the two-letter folders of `/private/var/folders`, with the value `folders`. An account cannot set it on its own file: `xattr -w com.apple.rootless` fails with `Operation not permitted`, where another attribute works. A report says that SIP keeps root from deleting the content of `/System/Library/Caches`. On macOS 27.3.1, `/System/Library/Sandbox/rootless.conf` marks that folder with `*`, as it marks `/usr/local` and `/Users`, which SIP does not protect. In that folder, only `com.apple.kext.caches` carried `restricted`. A setup guide of 2016 for OS X 10.11 turned SIP off to create `/usr/local`, cleared its `restricted` flag with `chflags norestricted`, then turned SIP on again. On macOS 27.3.1, `ls -ldO` lists `/usr` with `restricted,hidden`, and `/usr/local` with `sunlnk` alone. With SIP on, it lists `restricted` on `/System/Library/LaunchDaemons` too, and no flag on `/Library/LaunchDaemons`, where a `sysctl` record writes its LaunchDaemon. A server setup script for macOS 15.7.3 says that a write to `/Library/LaunchDaemons` may need SIP off.

A copy of the data volume must keep that attribute. A report of December 2026 on macOS 27.2.1 says that macOS protects a private folder of a service in two steps: it writes the class of the folder in `com.apple.rootless`, then sets the `datavault` flag. No process can open a folder that has the flag alone, not even its own service, and `nsurlsessiond` then exited at each start. After a copy with `pax`, which lost the attribute, `usbmuxd` started 106 times in one run of the system. It started once after the report wrote the attribute back.

The system volume stays read-only with SIP off, as macOS starts from a sealed snapshot of it. On macOS 27.3.1, `diskutil info /` lists that snapshot with `Sealed: Yes` and `Volume Read-Only: Yes (read-only mount flag set)`. A report says that with the file system protection of SIP off, a write as root to `/System/Library/CoreServices/SystemAppearance.bundle/Contents/Resources` fails with `Read-only file system`, on macOS 12.4. On the same Mac, `sudo mount -uw /` failed with `mount_apfs: volume could not be mounted: Permission denied`. On macOS 27.3.1, the asset catalogs of that folder, like `Aqua.car` and `DarkAqua.car`, carry the renditions `WindowFrame_WindowShapeEdges`, which the same report says shape the corners of the windows. The usage of `csrutil` on macOS 27.3.1 lists `csrutil authenticated-root disable`, which only recoveryOS runs, to allow a start from a system snapshot that is not sealed. On the same version, the manual page of `bless` says that `--create-snapshot` makes a new root snapshot of a system volume, which the Mac starts from at its next startup. Setup scripts run it after a change to a system volume mounted with write access. `--last-sealed-snapshot` goes back to the last signed snapshot, and turns the authenticated root volume on again.

On a laptop under macOS 27.3.1, `/` and the other files of the sealed snapshot that `stat -f %SB` read, like the kernel, had the same birth time. `BuildID` in `/System/Library/CoreServices/SystemVersion.plist` is a UUID of version 1, which holds that time too. `softwareupdate --history` lists the install of that version days later. So the birth time of `/` dates the build of the installed version. A dotfiles repository of 2026 shows it as the age of macOS, with `stat -f %B /`.

A setup script of 2017 starts a LaunchDaemon that runs `mount -vuwo noatime /` at each startup, so that `/` stops recording when each file was last read. Like `mount -uw /` above, it remounts `/` with write access. On a Mac under macOS 27.3.1, `mount` lists `noatime` for `/System/Volumes/VM` and `/System/Volumes/xarts` alone: the Data volume, which holds the files of the accounts, mounts without it. No test checked a remount of the Data volume with `noatime`.

On a desktop with SIP on under macOS 27.3.1, `system_profiler SPiBridgeDataType` printed the startup security in its `Boot Policy`, like `Secure Boot: Full Security`, `System Integrity Protection: Enabled` and `Signed System Volume: Enabled`. `csrutil authenticated-root status` printed `Authenticated Root status: enabled`.

Reports on macOS 26.3 and 27.0.1 say that, on a Mac with Apple silicon, `system_profiler SPiBridgeDataType` gives these values in the language of the user, also in the `ibridge_secure_boot` key of its `-json` output: `Sécurité maximale` in French in place of `Full Security`. A report of 2018 shows the same on an Intel Mac with a T1 chip: `Model Name: Apple T1 puce` in French, in place of `Apple T1 chip`. A script that compares them with English text then fails. One report says that the XPC service `AppleSiliconDiscovery` makes the translation, and does not follow the language of the process that runs `system_profiler`. On macOS 27.3.1, that service and the translations, a `Localizable.loctable` of 42 languages, sit in `/System/Library/SystemProfiler/SPiBridgeReporter.spreporter`.

On a Mac with Apple silicon under macOS 27.3.1, `nvram 94b73556-2197-4702-82a8-3e1337dafbfb:AppleSecureBootPolicy` failed with `(iokit/common) data was not found`. A report on macOS 15 reads the Secure Boot setting of an Intel Mac in that variable, with `%02` for Full Security, `%01` for Medium Security and `%00` for No Security, and says that a Mac with Apple silicon or an older Mac has none. The same report reads the firmware password with `firmwarepasswd -check` on an Intel Mac, and in the output of `bputil -d` on Apple silicon. On macOS 27.3.1, `firmwarepasswd` stops with `This tool must be run as root.` in another account, and `bputil` carries no `Firmware Password` string.

A report of 2018 set the firmware password of an Intel Mac with `sudo firmwarepasswd -setpasswd`. Then `firmwarepasswd -mode` printed `Mode: command` and `Option roms not allowed`, in place of `Mode: none` and `Option roms allowed`. After `-setmode command -allow-oroms`, which the report says allows the option ROMs again, it still printed `Option roms not allowed`.

A report on OS X 10.11 found the EFI boot loader at `/System/Library/CoreServices/boot.efi`. On a Mac with Apple silicon under macOS 27.3.1, that file does not exist.

A report of 2018 checked the EFI firmware of Intel Macs with `/usr/libexec/firmwarecheckers/eficheck/eficheck --integrity-check`. On a MacBook Pro of 2016 or 2017, with a T1 chip, it printed `Primary allowlist version match found. No changes detected in primary hashes.` On a MacBook Pro of 2018, with a T2 chip, it failed with `ReadBinaryFromKernel: No matching services found. Either this system is not supported by eficheck, or you need to re-load the kext`. Apple answered a bug report that it had no plan to make it work there. On a Mac with Apple silicon under macOS 27.3.1, `/usr/libexec/firmwarecheckers` does not exist.

Reports say that iPhone and iPad apps open only under Full Security or Reduced Security: on macOS 27, none opened under Permissive Security. On a beta of macOS 15.1, such an app showed `To open this app, you’ll need to start up your Mac from macOS Recovery and change the Security Policy to Full Security or Reduced Security.` A report says that `csrutil enable --without debug`, which lets a debugger attach to the processes of macOS, also stops them, on macOS 15. A report says that `csrutil enable --without kext`, which turns off the check of the signature of kernel extensions, also stops them, on macOS 27.

Each change of SIP takes recoveryOS, at the Mac itself: no command changes it over SSH. Turning SIP back on resets the overrides, and the services start again. On macOS 27.3.1, `launchd` drops the overrides of the system at the next startup, and those of an account when it creates the domain of the account: at a login, or at a `check` of the records of the account.

On macOS 27.3.1, `csrutil enable --without fs` asks `Allow booting unsigned operating systems and any kernel extensions for OS "Macintosh HD"? [y/n]`, which sets Permissive Security. After the restart, `csrutil status` prints `unknown (Custom Configuration).`, then lists `Filesystem Protections: disabled` and the other protections enabled, like `Kext Signing`, `Debugging Restrictions` and `NVRAM Protections`, apart from `Apple Internal`. It ends with `This is an unsupported configuration, likely to break in the future and leave your machine in an unknown state.` `launchd` kept the overrides across two startups, `systemextensionsctl uninstall` still refused to run, and `nvram boot-args` took a write as root, as it does with SIP on. A report says that iPhone and iPad apps then stop opening, as under Permissive Security.

```{todo}
After the next update of macOS on a server with SIP off, or with `csrutil enable --without fs`, run `check` before `apply`, and read whether the records of services report a change. With `--without fs`, also read whether `softwareupdate --list` lists the update before `inframac update` runs. A report says that an update clears the overrides, on a beta of macOS 27, on a Mac with SIP on, where each startup drops them anyway.
```

### Risk by kind of server

SIP limits what root can do. It does not keep an account from becoming root, and with SIP on, root already reads the files of every account, apart from the folders that need a privacy permission, like Documents. SIP off adds two things to a compromise:

- Root can attach to the processes of macOS, like the window server, which draws the screen and receives the keystrokes of every session.
- Root can change the rules of XProtect, and the Mac loads any kernel extension, so a compromise is harder to find.

With `csrutil enable --without fs`, only the change of the rules of XProtect stays: `csrutil status` lists `Debugging Restrictions` and `Kext Signing` as enabled. Root can also write `TCC.db`, which holds the privacy permissions of every account. On macOS 27.3.1, a `launchd` daemon of root without full disk access also read the folders of an account that need a privacy permission, like Documents and Desktop.

So the risk of SIP off depends on who can become root, and on whose sessions root can then watch. On a server, the `sudo` rule gives root, with no password, to each process of the account that the controller connects as.

#### Several people log in

Keep SIP on. Each administrator becomes root with their password, so a stolen password or a malicious app in the session of any administrator gives root. With SIP off, the attacker then watches what the other people type and see. Each person who reads mail or browses the web on the server adds a way in.

SIP off fits only when each person trusts each administrator, and nobody uses the server as a desktop. Examples are a Mac that only serves an API, an MCP server or a language model, and a Mac that only hosts a website.

#### Other people log in with standard accounts

Every Mac has an administrator: here, only the account of the operator. SIP off is acceptable under two conditions:

- Each person trusts the operator, who reads their files as root with SIP on or off.
- The Mac installs each security update when Apple releases it.

A standard account cannot turn SIP off: recoveryOS asks for the password of an administrator. To become root, the account needs a flaw of macOS that raises its privileges. Apple fixes such flaws in its security updates, so the risk lasts while a known flaw stays open. With SIP off, that flaw also opens the sessions of the other people.

Keep SIP on when the accounts run code from people outside the team, like the jobs of a CI machine.

#### One administrator serves the network

SIP off is acceptable here: no other person has a session to watch. A client reaches only the services, like an HTTP server or a vLLM server, and a flaw in a service gives the client the account that runs it. An attacker who gets root from there reads the models and keys of the services, and stays through a LaunchDaemon, with SIP on or off: after such a compromise, erase the Mac in both cases. SIP off only makes the compromise harder to find.

Keep these conditions:

- Run each service as a standard account of its own. A service that runs as the administrator gives root to whoever takes it over, through the `sudo` rule.
- Let the services answer only on the tailnet, or check a key from each client.
- Run no browser, mail client or app from the internet in the session of the administrator.
- Install each security update when Apple releases it.

The gain is about 1.4 GB at the login window, about 4% of a Mac of 32 GB.

### Turn SIP off or on

1. Shut down the Mac.

2. Press and hold the power button until "Loading startup options" appears, then click Options and Continue.

3. Pick an administrator account and type its password.

4. Choose Utilities > Terminal, then run `csrutil disable`, `csrutil enable --without fs` or `csrutil enable`. Confirm, then type the account and its password when asked. After `csrutil disable`, leave the policy at Permissive Security: reports say that a switch to Reduced Security in Startup Security Utility turns SIP back on before the restart, on macOS 26.5 and on a beta of macOS 27.

5. After `csrutil enable`, answer `y` to `Raise security level to full boot security for OS "Macintosh HD"? [y/n]`: on macOS 27.3.1, the Mac then starts with Full Security. If the question does not show, choose Utilities > Startup Security Utility, select the startup disk, click Security Policy, then choose Full Security.

6. Restart the Mac, then unlock it: `inframac unlock orchard-mac`.

7. With SIP off or with `--without fs`, apply the records of the services again:

   ```shell-session
   $ inframac apply --only 'service:*' orchard-mac
   ```

On macOS 27.3.1, the usage text of `csrutil` says that `enable` and `disable` work only in recoveryOS. It also lists `clear`, which clears the existing configuration, with no such limit. A setup script of 2021 runs `sudo csrutil clear` in macOS to turn SIP on. A hardening tool of 2018 to 2020 runs it too, and says that the change applies at the next restart. Its author found that it worked on macOS 10.15, on a Mac with SIP off. No test checked what `clear` does in macOS on a Mac with Apple silicon.

On OS X 10.11, a startup from the recovery partition loads `BaseSystem.dmg`, a read-only disk image in its `com.apple.recovery.boot` folder. The installer holds a copy of that image. A script of 2016 turned SIP off on that version with no one at the Mac. A LaunchDaemon with `RunAtLoad`, added to a copy of the image, ran `csrutil disable` at each startup from that copy. A copy too large for the recovery partition fails with `Error (async): The new recovery partition would be too large (-69668)`. On macOS 27.3.1, `csrutil` carries the messages `The OS environment does not allow changing security configuration options.` and `Ensure that the system was booted into Recovery OS via the standard user action.`
