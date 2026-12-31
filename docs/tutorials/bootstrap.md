# {octicon}`rocket` Bootstrap a new Mac

A new Mac starts with Setup Assistant, which runs by hand: without device management, Apple offers no supported way to skip it. This page takes a Mac from its box to the point where inframac takes over, in about ten minutes.

## At the Mac

1. Connect the Mac to the network by Ethernet: the `server` role turns Wi-Fi off. Keep the lid of a MacBook open, since a closed MacBook with no display sleeps.

2. If the Mac shows Activate Mac, click Next once the cable is in. A Mac with Apple silicon cannot finish Setup Assistant offline. A reinstall guide of 2026 for macOS 26 says that the button can stay grey for a few minutes while the Mac activates, and that Setup Assistant skips its Wi-Fi screen once the cable gives the Mac a network. To read the log while a screen of Setup Assistant fails, press Control-Option-Command-C, which opens Console. Control-Option-Command-T opens Terminal. On macOS 27.3.1, the menu of Setup Assistant binds both keys, and a guide of 2018 uses them.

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

A setup script of 2026 says that from macOS 15, an app needs the Local Network access to reach an address of the local network, and that a terminal app without it fails to reach a Mac there with `No route to host`. It also says that the list of System Settings shows a new app only after System Settings starts again. A report on macOS 27 says that `arp -an` and the routing socket gave an empty ARP table to a program whose parent process was Python, while the TCP connections of that program worked. On a server under macOS 27.3.1, `arp -an` printed the full ARP table when a shell or Apple's `/usr/bin/python3` started it. A program with an ad hoc signature got an empty table from it, with exit code 0. This held when the program started `arp` directly, or through a shell or Python. That program read the full table through the routing socket, but a child of it with the same signature read an empty one. In each case, a TCP connection to the address of the Mac itself on the local network worked. No test checked the access of a terminal app to another Mac, or the list of System Settings.

Apple's [Intro to FileVault](https://support.apple.com/guide/deployment/intro-to-filevault-dep82064ec40/web) says that the unlock over SSH needs a network connection, and links to the FileVault network requirements of [Platform Single Sign-on for Mac](https://support.apple.com/guide/deployment/platform-sso-for-mac-dep7bbb05313/web). These say that macOS connects before the data volume is available, so the Mac must reach the identity provider without a VPN, a network relay or 802.1X authentication. A tool of 2026 says that before the unlock, the Mac joins an Ethernet network with no authentication, or a Wi-Fi network that it joined before, open or with WPA2 Personal. It also says that the `.local` name of the Mac no longer resolves there: see [`com.openssh.sshd`](../services/com.openssh.sshd.md).

On a laptop under macOS 27.3.1, the `sshd` before the unlock answered over Wi-Fi, on a network that the laptop had joined before. The laptop used its private Wi-Fi address for that network, the same MAC address as the running system, so a reservation in the router holds before the unlock too. Its `.local` name resolved from another Mac of the network. The unlock alias can name either one: the address that you reserved is the one that does not depend on Bonjour.

## A Mac that sets itself up

A Mac can also apply its own records, with no controller and no SSH, like a laptop. After Setup Assistant, in your account, install uv, then inframac. Open a new terminal after the first command, so that the shell finds `uv`:

```shell-session
$ curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install inframac as the [installation page](../install.md) describes, and run the one-line setup of the [readme](https://github.com/kdeldycke/inframac#quick-start), or follow [Set up a single-user Mac](desktop.md).
