# Set up a server

A server runs headless: you reach it over SSH and Screen Sharing, and macOS leaves its memory to the work it serves, like a language model. This page sets up a server from a fresh install of macOS, with the `server` machine role and an account of the `admin` role.

## Before you start

- A Mac with macOS 27, set up in Setup Assistant with an administrator account.
- FileVault on. The Mac then starts locked, and inframatic unlocks it over SSH.
- Remote Login on, in System Settings > General > Sharing.
- On the controller: inframatic, an inventory folder that the configuration file or `INFRAMATIC_INVENTORY` names, and two `Host` aliases in its SSH configuration. The first reaches the Mac, the second the `sshd` that unlocks FileVault (`man apple_ssh_and_filevault`).

## Steps

1. Add a machine file to the inventory, like `orchard-mac.toml`:

   ```toml
   roles = ["server"]
   transport = "ssh"
   host = "orchard-mac"

   [[accounts]]
   name = "alice"
   roles = ["admin"]
   password = "keychain:orchard-mac-alice"

   [unlock]
   host = "orchard-mac-unlock"
   password = "keychain:orchard-mac-alice"
   ```

2. Put the password of the account in the login keychain of the controller. The command asks for it, so it stays out of the shell history:

   ```shell-session
   $ security add-generic-password -U -a "$USER" -s orchard-mac-alice -w
   ```

3. Prepare the Mac, then apply its records:

   ```shell-session
   $ inframatic bootstrap orchard-mac
   $ inframatic apply orchard-mac
   ```

4. Restart the Mac once, to test the unlock over SSH:

   ```shell-session
   $ inframatic reboot orchard-mac
   ```

5. Compare the Mac with its records:

   ```shell-session
   $ inframatic check orchard-mac
   ```

## What the server role sets

| Area       | Records                                                                                                                         |
| :--------- | :------------------------------------------------------------------------------------------------------------------------------ |
| Access     | SSH with keys only, the `sudo` rule of the account that the controller connects as, Remote Login and Screen Sharing.            |
| Power      | No sleep and no disk sleep on the charger, and a wake for network access.                                                       |
| Network    | Tailscale, from its Homebrew formula, logged in to its tailnet.                                                                 |
| Accounts   | A private home folder for each guest.                                                                                           |
| Console    | The login window after the FileVault unlock, so that no account logs in and no agent of a session starts.                       |
| Desktop    | An empty Dock, no widgets and no screen saver for the `admin` account, for a Screen Sharing session.                            |
| Background | 68 services of consumer features, like Siri, Find My, the camera, audio and Bluetooth. They stay on while SIP is on: see below. |

The `base` role, which `server` includes, adds the names of the machine, the packages and the security settings. Time Machine and the settings that name a person, a device or a network go in the machine file.

## At the console

With FileVault on, the first screen after a restart unlocks the disk, and looks like the login window. A server then stops at the real login window, instead of logging the account in: at the console, log in twice. The agents of a session, like Siri's, start only when someone logs in, through Screen Sharing for example.

## Memory for a language model

On Apple Silicon, the GPU shares the memory of the Mac, and macOS limits the share that it can wire. With the default, `0`, macOS chooses that share itself. A `sysctl` record in the machine file sets it, now and at each startup:

```toml
[[sysctl]]
name = "iogpu.wired_limit_mb"
value = 59392
roles = ["server"]
```

Set it to the memory of the Mac minus what macOS uses at the login window, plus a margin. The table below gives what macOS used on a server of 32 GB, with SIP on and with SIP off. On a Mac of 64 GB, 58 GB leaves 6 GB to macOS.

## SIP on or off

The server role turns off 68 background services of macOS. launchd keeps them off only while System Integrity Protection is off. With SIP on, it loads them at each startup whatever their override, and their records report blocked, which a drift check does not count as a change. Whether to run a server with SIP on is a policy choice.

On a MacBook Pro M1 Pro with 32 GB, under macOS 27.2.1, at the login window:

| At the login window     |  SIP on | SIP off |
| :---------------------- | ------: | ------: |
| Memory in use           |  4.1 GB |  3.4 GB |
| Memory of all processes | 2.24 GB | 1.56 GB |
| Processes               |     227 |     159 |
| The 68 service records  | blocked |     off |

In a session, like through Screen Sharing, the processes of the account took 5.8 GB with SIP on, and 4.2 GB with SIP off.

### What you gain with SIP off

- About 0.7 GB of memory at the login window, and about 1.6 GB more in a session: 51 daemons of the system and 17 agents of the session stay off.
- 68 fewer processes at the login window.

### What you lose with SIP off

- The startup security of the Mac drops to Permissive Security: the Mac can start an operating system that Apple did not sign, and load any kernel extension.
- Software that runs as root can attach to the processes of macOS, change the protected settings of the startup, and turn off the services of macOS. A compromise of the root account reaches further.
- Each change of SIP takes recoveryOS, at the Mac itself: no command changes it over SSH.

The system volume stays sealed either way, and Software Update keeps working. Turning SIP back on resets the overrides: the services start again at the next startup.

### Turn SIP off or on

1. Shut down the Mac.

2. Press and hold the power button until "Loading startup options" appears, then click Options and Continue.

3. Pick an administrator account and type its password.

4. Choose Utilities > Terminal, then run `csrutil disable` or `csrutil enable`. Confirm, then type the account and its password when asked.

5. After `csrutil enable`, choose Utilities > Startup Security Utility, select the startup disk, click Security Policy, then choose Full Security.

6. Restart the Mac, then unlock it: `inframatic unlock orchard-mac`.

7. With SIP off, apply the records of the services again:

   ```shell-session
   $ inframatic apply --only 'service:*' orchard-mac
   ```
