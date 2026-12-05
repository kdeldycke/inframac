# Changelog

## [`0.1.0.dev0` (unreleased)](https://github.com/kdeldycke/inframatic/compare/main...main)

> [!WARNING]
> This version is **not released yet** and is under active development.

- Add the `apply`, `check` and `facts` commands, which set up macOS machines from records over SSH or locally, then check them for drift.
- List every record in the table of `apply`, `bootstrap` and `check`, with the records that drift, fail or wait on a step done by hand last.
- Wrap the long values and notes of the report table to the width of the terminal.
- Add the `--skip PATTERN` option to `apply` and `check`, which leaves out the records whose ID matches the glob.
- Block the `defaults` records of sandboxed apps, like Safari, in a run without full disk access, where macOS hides their values.
- Add the records of the weekly ClamAV scan and of the Proton VPN relaunch at login: each a script, and the LaunchAgent that starts it.
- Empty the Dock, hide the desktop widgets and turn off the screen saver of the admin account on servers.
- Save the screenshots and screen recordings of every account to its Downloads folder, not to its Desktop.
- Turn off the interface sounds and the volume feedback of every account, and silence the alerts of the admin and guest accounts.
- Stop servers at the login window after the FileVault unlock, so that no session of their account runs.
- Add the `service` record kind, which turns a launchd service of the system or of an account on or off.
- Add the `sysctl` record kind, which sets a kernel setting now and at each startup, like the share of memory that the GPU can wire.
- Add the `favorite-server` record kind, which adds a server to the Connect to Server window of Finder, like the share that Time Machine backs up to.
- Add the `profile` record kind, which checks a configuration profile of the system and waits for someone to install it at the screen.
- Skip the setup panes at the first login of a new account on servers, once their configuration profile is installed.
- Add tutorials for a server, a single-user Mac and a CI machine, and compare a server with SIP on and off.
- Add a design page, with a diagram of the TOML files, the CLI and the commands that it calls on each Mac.
- Turn off 17 background services of consumer features, like Siri and the analysis of photos, for the admin account of servers.
- Turn off 51 system daemons of consumer features on servers, like Find My, the camera, audio and Bluetooth.
- Report, in `lint-records`, each record of a sandboxed app that lacks the `full-disk-access` gate.
- Report two records of one key as a conflict in `lint-records` only when one account of one machine holds both, like a desktop and a server value.
- Add records for 443 macOS settings, with their roles and mSCP rules, and for the base packages, which mpm installs with a cooldown.
- Add the `merge` key of `defaults` records, which sets only the keys of a dictionary that the record names, like those of a toolbar.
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
- Add the `closed` key of `defaults` records, which waits for a process that writes its domain back from memory, like the daemon of a device driver.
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
- Add a catalog of the 922 services of macOS 27.2.1 in 36 families, with what starts each one, and its page in the docs.
- Add the `services` command, which lists the services that run on a machine by family, with their memory.
- Add the `lint-services` command, which compares the services of a Mac with the catalog, and a weekly scan of the macOS runners.
