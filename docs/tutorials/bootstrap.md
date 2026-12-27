# {octicon}`rocket` Bootstrap a new Mac

A new Mac starts with Setup Assistant, which runs by hand: without device management, Apple offers no supported way to skip it. This page takes a Mac from its box to the point where inframac takes over, in about ten minutes.

## At the Mac

1. Connect the Mac to the network by Ethernet: the `server` role turns Wi-Fi off. Keep the lid of a MacBook open, since a closed MacBook with no display sleeps.

2. If the Mac shows Activate Mac, click Next once the cable is in. A Mac with Apple silicon cannot finish Setup Assistant offline. A reinstall guide of 2026 for macOS 26 says that the button can stay grey for a few minutes while the Mac activates, and that Setup Assistant skips its Wi-Fi screen once the cable gives the Mac a network.

3. In Setup Assistant, make these choices:

   | Screen                                          | Choice                                                                                       |
   | :---------------------------------------------- | :------------------------------------------------------------------------------------------- |
   | Migration Assistant                             | Skip it.                                                                                     |
   | Apple Account                                   | Set Up Later, then Skip.                                                                     |
   | Account                                         | Create the administrator, with a new password. Keep the password in a password manager.      |
   | FileVault                                       | Turn it on, with a recovery key. Keep the key in a password manager.                         |
   | Location Services, Analytics, Siri, Screen Time | Leave them off.                                                                              |
   | Touch ID                                        | Optional. A finger enrolled here also works on a server: see [Touch ID](server.md#touch-id). |
   | Time Zone                                       | Pick yours.                                                                                  |

4. In System Settings > General > Sharing, turn on Remote Login. In its (i) panel, turn on Allow full disk access for remote users, and allow access for administrators only. Without full disk access, macOS hides the preferences of the sandboxed apps from SSH logins, and their records report ✋ blocked. `inframac bootstrap` tells whether its SSH session has full disk access.

5. Reserve the address of the Mac in your router, so that it stays the same.

6. Optional: to check the host key of the Mac at the first connection, print its fingerprint in Terminal. `inframac bootstrap` prints the fingerprint that the controller pins, which must be the same:

   ```shell-session
   $ ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
   ```

## On the controller

The controller is the Mac that runs inframac, like your laptop.

1. Install inframac as the [installation page](../install.md) describes.

2. Give the controller an SSH key, if it has none. A key of the Secure Enclave, like one that Secretive keeps, never leaves the controller.

3. Add two `Host` aliases to `~/.ssh/config`, with the address of the Mac and its administrator. The second one reaches the `sshd` that unlocks FileVault after a restart, which takes the password only (`man apple_ssh_and_filevault`):

   ```text
   Host orchard-mac
       HostName 192.0.2.10
       User alice

   Host orchard-mac-unlock
       HostName 192.0.2.10
       User alice
       PubkeyAuthentication no
   ```

4. Continue with [Set up a server](server.md): the machine file, the password in the keychain, then `inframac bootstrap`, which installs the key of the controller and the `sudo` rule.

A setup script of 2026 says that from macOS 15, an app needs the Local Network access to reach an address of the local network, and that a terminal app without it fails to reach a Mac there with `No route to host`. It also says that the list of System Settings shows a new app only after System Settings starts again. No test checked it with inframac.

```{todo}
Test whether the `sshd` that unlocks FileVault answers over Wi-Fi: users report that only Ethernet is up before the unlock.
```

## A Mac that sets itself up

A Mac can also apply its own records, with no controller and no SSH, like a laptop. After Setup Assistant, in your account, install uv, then inframac. Open a new terminal after the first command, so that the shell finds `uv`:

```shell-session
$ curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install inframac as the [installation page](../install.md) describes, and run the one-line setup of the [readme](https://github.com/kdeldycke/inframac#quick-start), or follow [Set up a single-user Mac](desktop.md).
