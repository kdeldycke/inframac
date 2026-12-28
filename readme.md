<p align="center">
  <a href="https://inframac.run">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/kdeldycke/inframac/main/docs/assets/logo-banner-dark.png">
      <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/kdeldycke/inframac/main/docs/assets/logo-banner-light.png">
      <img src="https://raw.githubusercontent.com/kdeldycke/inframac/main/docs/assets/logo-banner-light.png" alt="inframac">
    </picture>
  </a>
</p>

[![Last release](https://img.shields.io/pypi/v/inframac.svg)](https://pypi.org/project/inframac/) [![Python versions](https://img.shields.io/pypi/pyversions/inframac.svg)](https://pypi.org/project/inframac/) [![Downloads](https://static.pepy.tech/badge/inframac/month)](https://pepy.tech/projects/inframac) [![Unittests status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframac/tests.yaml?branch=main&label=%F0%9F%94%AC%20Tests)](https://github.com/kdeldycke/inframac/actions/workflows/tests.yaml?query=branch%3Amain) [![Documentation status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframac/docs.yaml?branch=main&label=%F0%9F%93%9A%20Docs)](https://github.com/kdeldycke/inframac/actions/workflows/docs.yaml?query=branch%3Amain)

inframac sets up macOS machines and accounts, then checks them for drift. One controller applies the settings to each machine over SSH, or to itself. Settings are records: the CLI writes each one, then reads it back.

## Features

- More memory for the work: every role but the `owner` of a `desktop` turns off what it does not need. On a server, Spotlight and more than half of the background services of macOS go off, in the system and in each `admin` and `guest` account. With SIP off, the `server` role [frees 1.4 GB at the login window, and 2.1 GB in the processes of an `admin` session](https://inframac.run/tutorials/server#sip-on-or-off), under macOS 27.3.1.
- More privacy on a single-user laptop: Siri, personalized ads and Mac Analytics go off. Safari blocks cross-site tracking, sends Global Privacy Control and clears its history after 14 days. Helium comes with uBlock Origin and Consent-O-Matic, and deletes the site data when it quits.
- [Roles](https://inframac.run/roles) for machines (`desktop`, `workstation`, `server`, `ci`) and for accounts (`owner`, `admin`, `guest`), with bundled records for macOS settings, packages, services, files and login items.
- `check` reports the drift of a machine and changes no setting, so a scheduled run cannot change it.
- `apply` reads each change back. A record that waits on a step done by hand, like a profile that macOS installs only at the screen, reports ✋ blocked.
- FileVault unlock over SSH after a restart, with the password from the keychain of the controller.
- `learn` turns a setting changed by hand into a record.
- A private inventory: one TOML file per machine, outside any public repository.

## Quick start

Install inframac with [uv](https://docs.astral.sh/uv/), then check that the command answers:

```shell-session
$ uv tool install inframac
$ inframac --version
```

The [installation page](https://inframac.run/install) covers the requirements, the other installers and the shell completion.

### A Mac used as a server

To create your administrator account on a server, run this on the Mac, in the account that [Setup Assistant](https://inframac.run/tutorials/bootstrap) created:

```shell-session
$ inframac apply --machine-role server --account alice=admin
```

`apply` asks for the password of `alice` and creates the account. Then it strips the Mac down to a server:

- no sleep on the charger, the display off after 1 minute, and no automatic updates, apart from the Background Security Improvements;
- SSH with keys only, and `sudo` with no password for the account that runs inframac;
- a black desktop, with System Settings and the utilities of an administrator in the Dock, like Terminal and Activity Monitor;
- Wi-Fi off: connect the Mac by Ethernet first;
- Spotlight off: open the apps from Finder > Applications;
- the background services that a server does not need off, like those of Siri, Wallet, Find My, Messages and Home.

> [!NOTE]
> Most of these services stay off only while System Integrity Protection (SIP) is off. With SIP on, `launchd` starts them again at each startup, and their records report ✋ blocked. Turning SIP off takes recoveryOS, at the Mac, and is a choice of policy: see [SIP on or off](https://inframac.run/tutorials/server#sip-on-or-off).

Add `--dry-run` to print the plan first. The [server tutorial](https://inframac.run/tutorials/server#what-the-server-role-sets) lists every change.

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
$ inframac --inventory ~/inventory apply orchard-mac
```

### A single-user laptop

To tune the laptop that you use every day, run this in your own account, here `alice`:

```shell-session
$ inframac apply --machine-role desktop --account alice=owner
```

`apply` installs the Command Line Tools, Homebrew and a few packages, then sets more than 300 settings of macOS and of its apps, like Finder, the Dock and Safari. It also removes the DNS servers set by hand. Add `--dry-run` to print the plan first, and see the [desktop tutorial](https://inframac.run/tutorials/desktop) for the permissions that the terminal needs.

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
$ inframac --inventory ~/inventory apply orchard-laptop
```

## Other uses

These are the two most common uses. inframac also sets up:

- a Mac mini, a Mac Studio or a MacBook on its charger, that your laptop reaches over SSH, and unlocks over SSH after each restart: see the [server tutorial](https://inframac.run/tutorials/server);
- a server that installs updates [only when you choose](https://inframac.run/tutorials/server#updates-by-hand);
- a server with [SIP off](https://inframac.run/tutorials/server#sip-on-or-off), where more than half of the background services of macOS stay off and leave their memory to the work;
- a Mac shared with [guest accounts](https://inframac.run/tutorials/server#guest-accounts), whose sessions end after 2 hours idle;
- a [CI machine](https://inframac.run/tutorials/ci), for builds and tests;
- a desktop that [checks itself for drift](https://inframac.run/tutorials/desktop#a-daily-drift-check) each day.

## Documentation

The [full documentation](https://inframac.run/) covers:

- [Installation](https://inframac.run/install), the requirements, the installers and the shell completion
- [Tutorials](https://inframac.run/tutorials/bootstrap) for a new Mac, a server, a single-user Mac and a CI machine
- [CLI reference](https://inframac.run/cli) of every command, with its help screen
- [Inventory and records](https://inframac.run/configuration), the TOML files that describe a machine
- [Roles](https://inframac.run/roles), the policy that each machine and account follows
- [Design](https://inframac.run/design) of the engine, and why it has one of its own
- [Comparison](https://inframac.run/benchmark) with the other tools
- [Changelog](https://inframac.run/changelog)
- [Contribution guide](https://inframac.run/contributing), with the commands to run the tests and build the docs
