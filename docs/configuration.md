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

The `unlock` table serves `reboot` and `unlock`. macOS 26 and later run an `sshd` before FileVault unlocks the volume, and a password login there unlocks it (`man apple_ssh_and_filevault`). `host` is the SSH alias of that `sshd`, which takes passwords only. `password` names the password of its account in the controller's login keychain, as `keychain:SERVICE` or `keychain:SERVICE/ACCOUNT`: `ssh` reads it through `SSH_ASKPASS`, so the password never enters a command line or a log. Before a restart, `reboot` and `update --install` open a connection to the address of that alias, where the `sshd` of the running system listens too. They refuse the restart when nothing answers: from that network, the unlock could not reach the Mac, and FileVault would keep it locked.

A `status-page` table puts steps above the report on the [status page](cli.md#status-page) of the machine, for someone at its screen, like the steps of [Desktop access for a third party](tutorials/server.md#desktop-access-for-a-third-party). `title` is the heading of the steps, and `steps` lists them in order. Text between backticks shows as code:

```toml
[status-page]
title = "Before you leave"
steps = [
  "Water the basil on the desk.",
  "Lock the door with the `brass` key.",
]
```

A `guest-page` key names the web page that the guests of the machine follow, like a page that the machine serves to its tailnet. The message that `inframac account add` prints for a new guest sends them there, in place of the steps of SSH and Screen Sharing. Like `host`, it goes above the first table of the file:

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

A pattern that names no record of the package is an error, and the machine does not run.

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

| Kind                        | What it sets                                                                                                                           |
| :-------------------------- | :------------------------------------------------------------------------------------------------------------------------------------- |
| `account`                   | An account of the machine file, of the kind its roles give: a missing one is created with its password.                                |
| `filevault-user`            | An account that unlocks FileVault at startup: a record takes one out, never in.                                                        |
| `command-line-tools`        | The newest Command Line Tools that `softwareupdate` offers.                                                                            |
| `homebrew`                  | Homebrew, from the installer package of a pinned release, checked against its SHA-256.                                                 |
| `formula`                   | One Homebrew formula, like mpm.                                                                                                        |
| `packages`                  | The packages of an mpm file, installed or upgraded to their version at least, with a cooldown on their release age.                    |
| `file`                      | The content, mode and owner of a file, written through a checked temporary file. A machine file can name a `source` on the controller. |
| `line`                      | A line that a file holds, appended after a final newline.                                                                              |
| `link`                      | A symbolic link to a path, or to the one match of a pattern, replaced in one rename.                                                   |
| `sweep`                     | A folder that holds no entry whose name matches a pattern, walked on its own volume.                                                   |
| `no-acl`                    | A folder whose tree holds no access control list, like data restored from Time Machine.                                                |
| `remote-access`             | Remote Login or Screen Sharing, on or off.                                                                                             |
| `remote-access-account`     | An account that Remote Login or Screen Sharing lets in, or keeps out, through the access list of the service.                          |
| `authorized-keys`           | The SSH keys that log in to a guest: the `ssh-keys` of its account in the machine file.                                                |
| `spotlight`                 | Whether Spotlight indexes the volumes of the machine, through `mdutil` on all of them.                                                 |
| `service`                   | A launchd service of the system or of an account, on or off: disabled, then stopped. A macOS service stays ✋ blocked while SIP is on. |
| `machine-name`              | One name of the machine, which defaults to its name in the inventory.                                                                  |
| `authorization`             | A right of the authorization database: a rule by name, or keys of its definition.                                                      |
| `profile`                   | A configuration profile of the system: a missing one waits for someone to install it at the screen.                                    |
| `privacy`                   | An access of Privacy & Security, like Screen Recording: a missing one waits for someone to grant it at the screen.                     |
| `power`                     | One `pmset` setting that the Mac has, for the charger, the battery, or both.                                                           |
| `charging`                  | The charge limit of the battery, from 80% to 100%, or whether optimized battery charging is on.                                        |
| `display`                   | The automatic brightness of the screens that have a light sensor: the external ones, or the built-in one.                              |
| `location-service`          | Whether a System Service of Location Services may use the location, like Mac Analytics.                                                |
| `time-zone`                 | Whether macOS sets the time zone from the location of the Mac, through `timed`.                                                        |
| `sysctl`                    | A kernel setting, set now with `sysctl -w`, and at each startup by a LaunchDaemon.                                                     |
| `time-machine`              | Whether Time Machine backs up on its own.                                                                                              |
| `time-machine-destination`  | A network share that Time Machine backs up to: a missing one waits for System Settings to add it.                                      |
| `time-machine-exclusion`    | A fixed path that backups leave out, even before it exists.                                                                            |
| `network-service`           | Whether services are on, their DNS servers, search domains and routes, and the power of Wi-Fi, found by name or MAC address.           |
| `network-order`             | The order of the network services.                                                                                                     |
| `tailscale`                 | The `tailscaled` system service of the Homebrew formula, logged in to its tailnet.                                                     |
| `tailscale-serve`           | A file or a folder that `tailscaled` serves to the tailnet over HTTP.                                                                  |
| `tailscale-share`           | The machine, shared with the tailnet login of a guest through the Tailscale API: an invite that the guest accepts.                     |
| `tailnet-lock-node`         | A device of a guest, signed from the controller for Tailnet Lock, once the machine lists it as locked out.                             |
| `keychain`                  | A generic password of the login keychain, from the keychain of the controller.                                                         |
| `container`                 | The container of a sandboxed app: the app opens once in the background, then quits.                                                    |
| `defaults`                  | One key of a preferences domain, or of a domain inside an app container.                                                               |
| `json`                      | Keys of a JSON file, set without touching the others.                                                                                  |
| `chromium-extension`        | An extension of Helium, from a pinned zip, the Chrome Web Store or Helium itself, with its switches, storage and uBlock Origin lists.  |
| `login-item`                | An app that opens when the account logs in, or one whose login item goes, like one that a deleted app left.                            |
| `favorite-server`           | A server in the Connect to Server window of Finder: a missing one waits for the account to log in at the screen.                       |
| `screen-sharing-connection` | A Mac in the connection list of Screen Sharing, with its name and the account to sign in with.                                         |
| `checkout`                  | A git checkout that a run must leave as it found it.                                                                                   |

```{todo}
Add a `group` field to `screen-sharing-connection` records once a connection group of Screen Sharing 7.1 has been read: the app keeps its groups in `connectionGroups`, beside the connections, in a form not seen yet.
```

The kinds run in that order: the accounts come first, then the Command Line Tools, Homebrew and mpm before the packages they install, the files of the system go in before the services that read them, the first launch of an app creates its container, then the settings go in. Every record takes these keys:

| Key     | Meaning                                                                                     |
| :------ | :------------------------------------------------------------------------------------------ |
| `roles` | The roles that apply the record.                                                            |
| `when`  | Facts that must hold, or the record is skipped.                                             |
| `gates` | Facts that must hold, or the record is blocked and the report names the step to do by hand. |
| `macos` | The macOS versions the record applies to, like `>=27.2.1`.                                  |
| `mscp`  | The mSCP rule the record implements, like `os_bonjour_disable`.                             |
| `root`  | Write as root, like a key of `/Library/Preferences/`.                                       |
| `after` | IDs of records of the same kind that run before this one, as patterns.                      |

Two records that set the same key on the same account are an error.
