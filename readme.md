<p align="center">
  <a href="https://inframatic.run">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/kdeldycke/inframatic/main/docs/assets/logo-banner-dark.png">
      <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/kdeldycke/inframatic/main/docs/assets/logo-banner-light.png">
      <img src="https://raw.githubusercontent.com/kdeldycke/inframatic/main/docs/assets/logo-banner-light.png" alt="inframatic">
    </picture>
  </a>
</p>

[![Unittests status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframatic/tests.yaml?branch=main&label=%F0%9F%94%AC%20Tests)](https://github.com/kdeldycke/inframatic/actions/workflows/tests.yaml?query=branch%3Amain) [![Documentation status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframatic/docs.yaml?branch=main&label=%F0%9F%93%9A%20Docs)](https://github.com/kdeldycke/inframatic/actions/workflows/docs.yaml?query=branch%3Amain)

inframatic sets up macOS machines and accounts, then checks them for drift. One controller applies the settings to each machine over SSH, or to itself. Settings are records: the CLI writes each one, then reads it back.

## Features

- [Roles](https://inframatic.run/roles) for machines (`desktop`, `server`, `ci`) and for accounts (`owner`, `admin`, `guest`), with bundled records for macOS settings, packages, services, files and login items.
- Every role but the `owner` of a `desktop` turns off what it does not need, like 180 daemons and Spotlight on a server, and 366 agents in each `admin` and `guest` account.
- `check` reports the drift of a machine and never writes, so a scheduled run cannot change it.
- `apply` reads each change back. A record that waits on a step done by hand, like a profile that macOS installs only at the screen, reports blocked.
- FileVault unlock over SSH after a restart, with the password from the keychain of the controller.
- `learn` turns a setting changed by hand into a record.
- A private inventory: one TOML file per machine, outside any public repository.

## Quick start

Install inframatic with [uv](https://docs.astral.sh/uv/):

```shell-session
$ uv tool install inframatic
```

### A Mac used as a server

To create your administrator account on a server, run this on the Mac, in the account that [Setup Assistant](https://inframatic.run/tutorials/bootstrap) created:

```shell-session
$ inframatic apply --machine-role server --account alice=admin
```

`apply` asks for the password of `alice` and creates the account. Then it strips the Mac down to a server:

- no sleep on the charger, the display off after 1 minute, and no automatic updates;
- SSH with keys only, and `sudo` with no password for the account that runs inframatic;
- a black desktop, with System Settings and the utilities of an administrator in the Dock, like Terminal and Activity Monitor;
- Wi-Fi off: connect the Mac by Ethernet first;
- Spotlight off: open the apps from Finder > Applications;
- the background services that a server does not need off, like those of Siri, Wallet, Find My, Messages and Home.

> [!NOTE]
> The services stay off only while System Integrity Protection (SIP) is off. With SIP on, launchd starts them again at each startup, and their records report blocked. Turning SIP off takes recoveryOS, at the Mac, and is a choice of policy: see [SIP on or off](https://inframatic.run/tutorials/server#sip-on-or-off).

Add `--dry-run` to print the plan first. The [server tutorial](https://inframatic.run/tutorials/server#what-the-server-role-sets) lists every change.

For more control, describe the Mac in a machine file of an inventory folder, like `~/inventory/orchard-mac.toml`, whose name the Mac then takes. Its records add to those of the roles, like a larger share of memory for the GPU, to run a language model on a Mac of 64 GB:

```toml
roles = ["server"]
transport = "local"

[[accounts]]
name = "alice"
roles = ["admin"]

[[sysctl]]
name = "iogpu.wired_limit_mb"
value = 59392
roles = ["server"]
```

```shell-session
$ inframatic --inventory ~/inventory apply orchard-mac
```

### A single-user laptop

To tune the laptop that you use every day, run this in your own account, here `alice`:

```shell-session
$ inframatic apply --machine-role desktop --account alice=owner
```

`apply` installs the Command Line Tools, Homebrew and a few packages, then sets more than 400 settings of macOS and of its apps, like Finder, the Dock and Safari. It also removes the DNS servers set by hand. Add `--dry-run` to print the plan first, and see the [desktop tutorial](https://inframatic.run/tutorials/desktop) for the permissions that the terminal needs.

These settings are opinionated. To turn one off, describe the laptop in a machine file, like `~/inventory/orchard-laptop.toml`, and list the ID of its record in `skip`. Here, the Dock goes back to the default of macOS, and stops hiding:

```toml
roles = ["desktop"]
transport = "local"
skip = ["defaults:com.apple.dock:autohide"]

[[accounts]]
name = "alice"
roles = ["owner"]

[[defaults]]
domain = "com.apple.dock"
key = "autohide"
absent = true
roles = ["owner"]
restart = ["Dock"]
```

```shell-session
$ inframatic --inventory ~/inventory apply orchard-laptop
```

## Other uses

These are the two most common uses. inframatic also sets up:

- a Mac mini, a Mac Studio or a MacBook on its charger, that your laptop reaches over SSH, and unlocks over SSH after each restart: see the [server tutorial](https://inframatic.run/tutorials/server);
- a server that installs updates [only when you choose](https://inframatic.run/tutorials/server#updates-by-hand);
- a server with [SIP off](https://inframatic.run/tutorials/server#sip-on-or-off), where 546 background services stay off and leave their memory to the work;
- a Mac shared with [guest accounts](https://inframatic.run/tutorials/server#guest-accounts), whose sessions end after 2 hours idle;
- a [CI machine](https://inframatic.run/tutorials/ci), for builds and tests;
- a desktop that [checks itself for drift](https://inframatic.run/tutorials/desktop#a-daily-drift-check) each day.

## Documentation

The [full documentation](https://inframatic.run) holds the [commands](https://inframatic.run/cli), the [inventory](https://inframatic.run/configuration#inventory), the [roles](https://inframatic.run/roles) and the [kinds of records](https://inframatic.run/configuration#records).
