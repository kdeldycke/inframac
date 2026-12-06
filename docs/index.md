# inframatic

inframatic sets up macOS machines and accounts, then checks them for drift. One controller applies the settings to each machine over SSH, or to itself. Settings are records: the CLI writes each one, then reads it back.

```{toctree}
:caption: Tutorials
:maxdepth: 1
tutorials/bootstrap
tutorials/server
tutorials/desktop
tutorials/ci
```

```{toctree}
:caption: Reference
:maxdepth: 1
design
services
```

```{toctree}
:hidden:
todolist
```

## Commands

| Command                      | What it does                                                                                                                                                                                     |
| :--------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `inframatic bootstrap HOST`  | Prepares a machine whose Remote Login is on: pins its host key, installs the key of the controller and the `sudo` rule with the account's password, then the key-only `sshd` file and the names. |
| `inframatic apply [HOST]...` | Applies the roles of each machine and of its accounts, then reads each change back. `--dry-run` prints the plan and changes nothing.                                                             |
| `inframatic check [HOST]...` | Compares each machine with its records and changes nothing. Exits with `1` when a record drifts.                                                                                                 |
| `inframatic facts HOST`      | Prints the facts that the records test: macOS version, FileVault, SIP, full disk access, Command Line Tools, Homebrew and mpm.                                                                   |
| `inframatic reboot HOST`     | Restarts a machine, unlocks FileVault over SSH, then waits for macOS to run.                                                                                                                     |
| `inframatic unlock HOST`     | Unlocks FileVault over SSH on a machine that started by itself, like after a power cut.                                                                                                          |
| `inframatic update HOST`     | Lists the updates that a machine can install, and installs them with `--install`, for a server that updates by hand.                                                                             |
| `inframatic versions [HOST]` | Prints the versions of inframatic, of its dependencies and of the tools that it calls, on the controller and on HOST. The table holds no name or address: paste it in a bug report.              |
| `inframatic capture HOST`    | Lists the keys of the domains that the records name, which no record names or whose value differs, on a reference machine.                                                                       |
| `inframatic learn HOST`      | Exports the domains, waits for a change made by hand, then prints the keys that it set as records.                                                                                               |
| `inframatic services HOST`   | Lists each service that runs on a machine, by family of the catalog of services, with its memory. `--update` adds the services that the catalog lacks.                                           |
| `inframatic lint-services`   | Compares the services that this Mac ships with the catalog. `--save` and `--load` carry a scan of another version of macOS.                                                                      |
| `inframatic lint-records`    | Checks the records against this Mac: domains that differ from the bundle ID of their app, conflicts, sandboxed domains without the `full-disk-access` gate, and keys no binary carries.          |

`check` never writes, so a scheduled drift run cannot change a machine, even with a wrong flag. `apply` and `check` take `--only PATTERN` and `--skip PATTERN`, globs on the record IDs, and `--role ROLE` to run part of the records.

Without an inventory, `--machine-role ROLE` and `--account NAME=ROLE` describe this Mac to `apply` and `check`:

```shell-session
$ inframatic apply --machine-role server --account alice=admin
```

`apply` asks for the password of each account that the Mac lacks, at a hidden prompt, then creates the account. The Mac keeps its names, which only a machine file sets.

### Scheduled drift runs

A launchd agent can run `check --table-format json` once a day. For the privacy controls of macOS, it is a new process: at its first run, macOS asks again for each permission that its records need. macOS gives each permission to the program that launchd starts, and each other job that starts the same program gets it too.

| Records                                                         | Permission                  |
| :-------------------------------------------------------------- | :-------------------------- |
| `login-item`                                                    | Automation of System Events |
| `container`, and the `defaults` records that name a `container` | Data of other apps          |
| All, when the inventory is in a folder that a cloud app syncs   | Files of that app           |
| The `defaults` records of a sandboxed app, like Safari          | Full disk access            |

To run without the first two, leave these records out: `--skip 'login-item:*' --skip 'container:*'`, plus `--skip 'defaults:{container}/*'` for each container that a `defaults` record names. Check them from your own terminal instead.

macOS hides the preferences of a sandboxed app from a process without full disk access, and asks nothing. So the records of such an app name the `full-disk-access` gate: a run without that access reports them blocked, not changed.

Each run of `apply` and `check` prints a table of every record, then the count of each status. Long values and notes wrap to the width of the terminal. The records that drift, fail or wait on a step done by hand come last, next to the count. Each run also writes its full log to `~/Library/Logs/inframatic/`.

After a change as root on a machine reached over SSH, `apply` opens a new connection to it: a change that refuses new connections, like a hardening rule, fails the run while the open connection can still undo it.

## Inventory

The inventory is a folder of TOML files, one per machine, kept outside any public repository. Pass it with `--inventory`, the `INFRAMATIC_INVENTORY` variable, or the `inventory` key of the configuration file.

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

The `unlock` table serves `reboot` and `unlock`. macOS 26 and later run an `sshd` before FileVault unlocks the volume, and a password login there unlocks it (`man apple_ssh_and_filevault`). `host` is the SSH alias of that `sshd`, which takes passwords only. `password` names the password of its account in the controller's login keychain, as `keychain:SERVICE` or `keychain:SERVICE/ACCOUNT`: `ssh` reads it through `SSH_ASKPASS`, so the password never enters a command line or a log.

A machine file can also hold records, as arrays of tables like `[[defaults]]`, which apply to that machine alone, on top of the records of the package. A value that names a person, a device or a network stays there, out of the public records:

```toml
[[defaults]]
domain = "/Library/Preferences/com.apple.loginwindow"
key = "LoginwindowText"
value = "Found this Mac? Call the bakery."
root = true
roles = ["base"]
```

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

Machine roles apply once per machine: `base`, `desktop` and `server`, which include `base`, and `ci`, which includes `server`. Account roles apply once per account: `owner`, `admin` and `guest`. A record that names both kinds applies to those accounts on those machines only, like the empty Dock of the `admin` account on a `server`.

| Role      | Axis    | For                                                                     |
| :-------- | :------ | :---------------------------------------------------------------------- |
| `base`    | machine | Every Mac: hardening, privacy, updates, Homebrew and the base packages. |
| `desktop` | machine | The Mac that its owner uses every day.                                  |
| `server`  | machine | A Mac that serves the network, headless.                                |
| `ci`      | machine | A Mac that runs builds and tests.                                       |
| `owner`   | account | The person who uses a desktop every day.                                |
| `admin`   | account | The administrator of a server.                                          |
| `guest`   | account | A standard account of a server, for a person who logs in at the screen. |

Pick the roles of a machine and of its accounts from this table:

% The table of the roles, from docs/conf.py.

## Records

A record holds one piece of desired state. The records ship with the package, in `inframatic/data/records/`:

```toml
[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["owner"]
```

| Kind                       | What it sets                                                                                                                           |
| :------------------------- | :------------------------------------------------------------------------------------------------------------------------------------- |
| `account`                  | An account of the machine file, of the kind its roles give: a missing one is created with its password.                                |
| `filevault-user`           | An account that unlocks FileVault at startup: a record takes one out, never in.                                                        |
| `command-line-tools`       | The newest Command Line Tools that `softwareupdate` offers.                                                                            |
| `homebrew`                 | Homebrew, from the installer package of a pinned release, checked against its SHA-256.                                                 |
| `formula`                  | One Homebrew formula, like mpm.                                                                                                        |
| `packages`                 | The packages of an mpm file, installed with a cooldown on their release age.                                                           |
| `file`                     | The content, mode and owner of a file, written through a checked temporary file. A machine file can name a `source` on the controller. |
| `line`                     | A line that a file holds, appended after a final newline.                                                                              |
| `link`                     | A symbolic link to a path, or to the one match of a pattern, replaced in one rename.                                                   |
| `sweep`                    | A folder that holds no entry whose name matches a pattern, walked on its own volume.                                                   |
| `no-acl`                   | A folder whose tree holds no access control list, like data restored from Time Machine.                                                |
| `remote-access`            | Remote Login or Screen Sharing, on or off.                                                                                             |
| `service`                  | A launchd service of the system or of an account, on or off: disabled, then stopped. A service of macOS stays blocked while SIP is on. |
| `machine-name`             | One name of the machine, which defaults to its name in the inventory.                                                                  |
| `authorization`            | A right of the authorization database: a rule by name, or keys of its definition.                                                      |
| `profile`                  | A configuration profile of the system: a missing one waits for someone to install it at the screen.                                    |
| `power`                    | One `pmset` setting that the Mac has, for the charger, the battery, or both.                                                           |
| `sysctl`                   | A kernel setting, set now with `sysctl -w`, and at each startup by a LaunchDaemon.                                                     |
| `time-machine`             | Whether Time Machine backs up on its own.                                                                                              |
| `time-machine-destination` | A network share that Time Machine backs up to: a missing one waits for System Settings to add it.                                      |
| `time-machine-exclusion`   | A fixed path that backups leave out, even before it exists.                                                                            |
| `network-service`          | Whether services are on, their DNS servers, search domains and routes, and the power of Wi-Fi, found by name or MAC address.           |
| `network-order`            | The order of the network services.                                                                                                     |
| `tailscale`                | The `tailscaled` system service of the Homebrew formula, logged in to its tailnet.                                                     |
| `tailscale-serve`          | A file or a folder that `tailscaled` serves to the tailnet over HTTP.                                                                  |
| `keychain`                 | A generic password of the login keychain, from the keychain of the controller.                                                         |
| `container`                | The container of a sandboxed app: the app opens once in the background, then quits.                                                    |
| `defaults`                 | One key of a preferences domain, or of a domain inside an app container.                                                               |
| `json`                     | Keys of a JSON file, set without touching the others.                                                                                  |
| `login-item`               | An app that opens when the account logs in.                                                                                            |
| `favorite-server`          | A server in the Connect to Server window of Finder: a missing one waits for the account to log in at the screen.                       |
| `checkout`                 | A git checkout that a run must leave as it found it.                                                                                   |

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
