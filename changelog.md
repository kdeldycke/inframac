# Changelog

## [`0.1.0.dev0` (unreleased)](https://github.com/kdeldycke/inframatic/compare/main...main)

> [!WARNING]
> This version is **not released yet** and is under active development.

- Add the `apply`, `check` and `facts` commands, which set up macOS machines from records over SSH or locally, then check them for drift.
- Add records for 444 macOS settings, with their roles and mSCP rules, and for the base packages, which mpm installs with a cooldown.
- Add the `merge` key of `defaults` records, which sets only the keys of a dictionary that the record names, like those of a toolbar.
- Add the `once`, `encoding` and `suffix-of` keys of `defaults` records: a value set only where none exists, a JSON or property list blob, and per-account keys.
- Accept a preferences file path that starts with `{home}` as the `domain` of a `defaults` record, like a file in a group container.
- Add the `file`, `remote-access` and `power` records, and the `server` role: key-only SSH, a `sudo` rule, Screen Sharing and no sleep.
- Add the `command-line-tools`, `homebrew` and `formula` records: each Mac gets the Command Line Tools, a pinned Homebrew release and mpm before its packages.
- Add the `reboot` and `unlock` commands, which unlock FileVault over SSH with a password from the controller's keychain.
- Mask each secret of a command in the output that the report shows, as the log already does.
- Add the `app-store` and `icloud` checks, which gate a record on the sign-in of its account.
