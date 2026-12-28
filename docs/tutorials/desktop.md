# {octicon}`device-desktop` Set up a single-user Mac

A single-user Mac is the controller itself: one owner uses it every day, and inframac applies its settings locally. This page sets one up with the `desktop` machine role and an account of the `owner` role.

## Before you start

- A Mac out of Setup Assistant, with inframac installed: see [Bootstrap a new Mac](bootstrap.md#a-mac-that-sets-itself-up).
- An inventory folder on the Mac, that the configuration file or `INFRAMAC_INVENTORY` names.
- Full Disk Access for the terminal that runs inframac, in System Settings > Privacy & Security > Full Disk Access. Without it, macOS hides the preferences of the sandboxed apps, like Safari, and their records report ✋ blocked.

## Steps

1. Add a machine file to the inventory, named after the Mac, like `orchard-laptop.toml`:

   ```toml
   roles = ["desktop"]
   transport = "local"

   [[accounts]]
   name = "alice"
   roles = ["owner"]
   ```

   For the full set of apps and tools, write `workstation` in place of `desktop`: see [Roles](../roles.md#workstation).

2. Compare the Mac with its records. `check` changes nothing:

   ```shell-session
   $ inframac check orchard-laptop
   ```

3. Apply the records. A change as root asks for the `sudo` password once, in the terminal:

   ```shell-session
   $ inframac apply orchard-laptop
   ```

On a `workstation`, the `login-item` records control System Events. At their first run, macOS asks whether the terminal may do so: allow it.

## Settings of your own

A setting that names a person, a device or a network goes in the machine file, out of the public records: see [Inventory](../configuration.md#inventory).

To turn off a setting of the package, like the Dock that hides itself, list its record in the `skip` key of the machine file. A record of the machine file can then set the key to another value.

To find the key that a setting writes, let `learn` watch its domain, change the setting by hand, then press a key:

```shell-session
$ inframac learn orchard-laptop --domain com.apple.dock
```

`learn` prints each key that changed as a record, but the keys that macOS writes by itself, like counters and times. Without `--domain`, it watches every domain of the account. A setting of the whole system, like those of Software Update, lives in a domain of `/Library/Preferences/`: name that domain with `--domain`.

## A daily drift check

A LaunchAgent can run `check` each day and open an alert window when the Mac drifts. Write it with two `file` records in the machine file: a script in `~/.local/bin`, then the LaunchAgent that starts it. `{home}` in their paths and content stands for the home folder of the account.

- Give the agent a label with a prefix of your own, like `com.alice.drift-check`, and name its file after that label. Its name then tells it apart from the `inframac.` agents of the package: see [Inventory](../configuration.md#inventory).
- Start the script itself, not a shell with the script inline: System Settings lists a background item under the name of the program that `launchd` starts.
- Start it with a shell that no other agent of the Mac starts. macOS gives each permission to that program, so each other job that starts it gets the permission too.
- Leave out, with `--skip`, the records that need a permission the agent lacks: see [Scheduled drift runs](../cli.md#scheduled-drift-runs).
- Open an alert window when `check` exits with a non-zero status: a report that only reaches a log file goes unread.
- Pass `--page`, so that the [status page](../cli.md#status-page) shows the report of the day.
