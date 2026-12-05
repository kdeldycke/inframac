# Design

inframatic reads records from TOML files, and compares each one with a Mac through the commands that macOS and the Command Line Tools ship. It installs no agent on the Mac: the controller runs each command through `ssh`, or itself for a local machine, then reads each change back.

```mermaid
flowchart TB
    subgraph toml["TOML files"]
        records["Records and roles<br/>bundled in the package"]
        inventory["Inventory<br/>one file per machine"]
        records ~~~ inventory
    end
    cli["inframatic<br/>plan, apply, read back"]
    subgraph controller["On the controller"]
        ssh["Transport<br/>ssh"]
        secrets["Secrets<br/>security"]
    end
    subgraph mac["On each Mac"]
        root["Root<br/>sudo -n"]
        facts["Facts<br/>sw_vers, fdesetup, csrutil, dscl"]
        preferences["Preferences<br/>defaults, plutil"]
        services["Services<br/>launchctl"]
        settings["Settings<br/>pmset, sysctl, scutil, networksetup"]
        packages["Packages<br/>softwareupdate, installer, brew, mpm"]
        files["Files<br/>sh, cat, stat, chmod, chown"]
        session["Apps and session<br/>osascript, open, xcrun swift"]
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

| Group            | Commands                                                                                                                                | What for                                                                                                                              |
| :--------------- | :-------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------ |
| Transport        | `ssh`                                                                                                                                   | Reach a Mac. A local machine runs the same commands without it.                                                                       |
| Secrets          | `security`                                                                                                                              | Read the passwords that the inventory names, from the login keychain of the controller.                                               |
| Root             | `sudo -n`                                                                                                                               | Run a step as root, or as another account. A prompt fails the step at once.                                                           |
| Facts            | `sw_vers`, `id`, `printenv`, `stat`, `fdesetup`, `csrutil`, `xcode-select`, `head`, `sqlite3`, `dscl`, `dsmemberutil`, `ipconfig`, `ps` | The facts that gates and conditions test, like the macOS version, FileVault, SIP, full disk access, sign-ins, accounts and addresses. |
| Preferences      | `defaults`, `plutil`, `killall`                                                                                                         | Read and write preferences domains, then restart the app that holds them.                                                             |
| Services         | `launchctl`                                                                                                                             | Turn services on or off, and run a script in the session of an account.                                                               |
| Settings         | `pmset`, `sysctl`, `scutil`, `networksetup`, `tmutil`, `profiles`, `security`, `visudo`, `sysadminctl`, `shutdown`                      | Power, kernel, names, network services, Time Machine, configuration profiles, rights, the `sudo` rule, accounts, restarts.            |
| Packages         | `softwareupdate`, `xprotect`, `curl`, `shasum`, `installer`, `brew`, `mpm`                                                              | The Command Line Tools, Homebrew from its checked installer package, then the packages.                                               |
| Files            | `sh`, `cat`, `stat`, `chmod`, `chown`, `mv`, `find`, `readlink`, `ls`, `git`                                                            | Write a file through a checked temporary file, set modes and owners, sweep folders, check a checkout.                                 |
| Apps and session | `osascript`, `open`, `pgrep`, `xcrun swift`, `system_profiler`                                                                          | Login items, the first launch of a sandboxed app, the favorite servers of Finder, displays.                                           |

`lint-records` also runs `strings` on the controller, to look for each key in the binaries of macOS.

## A run

1. Load the records and the roles of the package, then the inventory, whose machine files add records of their own.
2. Keep the records of the roles of each machine and of each of its accounts.
3. Read the facts of each machine, in one round trip.
4. Resolve each record: ok, change, blocked on a step done by hand, skipped, or error. `check` stops here.
5. `apply` runs the steps of each change, then resolves the changed records again: applied, blocked on a step done by hand, or failed.
