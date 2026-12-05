# inframatic

[![Unittests status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframatic/tests.yaml?branch=main&label=%F0%9F%94%AC%20Tests)](https://github.com/kdeldycke/inframatic/actions/workflows/tests.yaml?query=branch%3Amain) [![Documentation status](https://img.shields.io/github/actions/workflow/status/kdeldycke/inframatic/docs.yaml?branch=main&label=%F0%9F%93%9A%20Docs)](https://github.com/kdeldycke/inframatic/actions/workflows/docs.yaml?query=branch%3Amain)

inframatic sets up macOS machines and accounts, then checks them for drift. One controller applies the settings to each machine over SSH, or to itself. Settings are records: the CLI writes each one, then reads it back.

## Features

- Roles for machines (`desktop`, `server`, `ci`) and for accounts (`owner`, `admin`, `guest`), with bundled records for macOS settings, packages, services, files and login items.
- `check` reports the drift of a machine and never writes, so a scheduled run cannot change it.
- `apply` reads each change back. A record that waits on a step done by hand, like a profile that macOS installs only at the screen, reports blocked.
- FileVault unlock over SSH after a restart, with the password from the keychain of the controller.
- `learn` turns a setting changed by hand into a record.
- A private inventory: one TOML file per machine, outside any public repository.

## Quick start

1. inframatic has no release on PyPI yet. Install it from GitHub with [uv](https://docs.astral.sh/uv/):

   ```shell-session
   $ uv tool install git+https://github.com/kdeldycke/inframatic
   ```

2. Describe this Mac in an inventory folder, like `~/inventory/orchard-mac.toml`, with the name of your account:

   ```toml
   roles = ["desktop"]
   transport = "local"

   [[accounts]]
   name = "alice"
   roles = ["owner"]
   ```

3. Compare the Mac with its records. `check` changes nothing:

   ```shell-session
   $ inframatic --inventory ~/inventory check orchard-mac
   ```

4. Print the plan, then apply it. `--only` and `--skip` take globs on the record IDs, to apply part of the records:

   ```shell-session
   $ inframatic --inventory ~/inventory apply --dry-run orchard-mac
   $ inframatic --inventory ~/inventory apply orchard-mac
   ```

To set up a Mac over SSH, follow the [server tutorial](https://inframatic.run/tutorials/server).

## Documentation

The [full documentation](https://inframatic.run) holds:

- the [commands](https://inframatic.run/#commands), the [inventory](https://inframatic.run/#inventory) and the [kinds of records](https://inframatic.run/#records);
- the tutorials for a [server](https://inframatic.run/tutorials/server), a [single-user Mac](https://inframatic.run/tutorials/desktop) and a [CI machine](https://inframatic.run/tutorials/ci).
