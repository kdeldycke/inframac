# Changelog

## [`0.1.0.dev0` (unreleased)](https://github.com/kdeldycke/inframatic/compare/main...main)

> [!WARNING]
> This version is **not released yet** and is under active development.

- Add the `apply`, `check` and `facts` commands, which set up macOS machines from records over SSH or locally, then check them for drift.
- Add records for 431 macOS settings, with their roles and mSCP rules, and for the base packages, which mpm installs with a cooldown.
- Add the `merge` key of `defaults` records, which sets only the keys of a dictionary that the record names, like those of a toolbar.
- Add the `file`, `remote-access` and `power` records, and the `server` role: key-only SSH, a `sudo` rule, Screen Sharing and no sleep.
- Add the `command-line-tools`, `homebrew` and `formula` records: each Mac gets the Command Line Tools, a pinned Homebrew release and mpm before its packages.
- Add the `reboot` and `unlock` commands, which unlock FileVault over SSH with a password from the controller's keychain.
