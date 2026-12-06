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

Most of these commands ship with macOS, and its version and build stand for theirs. `inframatic versions HOST` prints them, with the version of each tool that has one of its own, like `ssh`, `sudo`, Homebrew and mpm.

## A run

1. Load the records and the roles of the package, then the inventory, whose machine files add records of their own.
2. Keep the records of the roles of each machine and of each of its accounts.
3. Read the facts of each machine, in one round trip.
4. Resolve each record: ok, change, blocked on a step done by hand, skipped, or error. `check` stops here.
5. `apply` runs the steps of each change, then resolves the changed records again: applied, blocked on a step done by hand, or failed.
