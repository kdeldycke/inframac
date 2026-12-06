# {octicon}`command-palette` CLI

## Commands

| Command                                                 | What it does                                                                                                                                                                                     |
| :------------------------------------------------------ | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`inframatic bootstrap HOST`](#inframatic-bootstrap)    | Prepares a machine whose Remote Login is on: pins its host key, installs the key of the controller and the `sudo` rule with the account's password, then the key-only `sshd` file and the names. |
| [`inframatic apply [HOST]...`](#inframatic-apply)       | Applies the roles of each machine and of its accounts, then reads each change back. `--dry-run` prints the plan and changes nothing.                                                             |
| [`inframatic check [HOST]...`](#inframatic-check)       | Compares each machine with its records and changes nothing. Exits with `1` when a record drifts.                                                                                                 |
| [`inframatic facts HOST`](#inframatic-facts)            | Prints the facts that the records test: macOS version, FileVault, SIP, full disk access, Command Line Tools, Homebrew and mpm.                                                                   |
| [`inframatic reboot HOST`](#inframatic-reboot)          | Restarts a machine, unlocks FileVault over SSH, then waits for macOS to run.                                                                                                                     |
| [`inframatic unlock HOST`](#inframatic-unlock)          | Unlocks FileVault over SSH on a machine that started by itself, like after a power cut.                                                                                                          |
| [`inframatic update HOST`](#inframatic-update)          | Lists the updates that a machine can install, and installs them with `--install`, for a server that updates by hand.                                                                             |
| [`inframatic versions [HOST]`](#inframatic-versions)    | Prints the versions of inframatic, of its dependencies and of the tools that it calls, on the controller and on HOST. The table holds no name or address: paste it in a bug report.              |
| [`inframatic capture HOST`](#inframatic-capture)        | Lists the keys of the domains that the records name, which no record names or whose value differs, on a reference machine.                                                                       |
| [`inframatic learn HOST`](#inframatic-learn)            | Exports the domains, waits for a change made by hand, then prints the keys that it set as records.                                                                                               |
| [`inframatic services HOST`](#inframatic-services)      | Lists each service that runs on a machine, by family of the catalog of services, with its memory. `--update` adds the services that the catalog lacks.                                           |
| [`inframatic lint-services`](#inframatic-lint-services) | Compares the services that this Mac ships with the catalog. `--save` and `--load` carry a scan of another version of macOS.                                                                      |
| [`inframatic lint-records`](#inframatic-lint-records)   | Checks the records against this Mac: domains that differ from the bundle ID of their app, conflicts, sandboxed domains without the `full-disk-access` gate, and keys no binary carries.          |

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

## Help screens

```{click:tree} inframatic
:no-table:
from inframatic.cli.main import inframatic
```
