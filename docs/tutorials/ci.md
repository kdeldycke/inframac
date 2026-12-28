# {octicon}`container` Set up a CI machine

A CI machine runs the builds and the tests of other projects. The `ci` machine role includes `server`, and no record names `ci` yet: a CI machine gets the records of a server, its headless console and its choice of SIP included.

## Steps

Follow [Set up a server](server.md), with `ci` as the role of the machine:

```toml
roles = ["ci"]
transport = "ssh"
host = "orchard-runner"
```

A build of a model or of a large project needs memory: see [Memory for a language model](server.md#memory-for-a-language-model) and [SIP on or off](server.md#sip-on-or-off).

## Images

Two builders of CI images of macOS show what an image needs:

- The [runner images of GitHub](https://github.com/actions/runner-images/blob/b5fe94923bb682f9054a06b78ec6cc91340aaf8d/images/macos/templates/macOS-26.arm64.anka.pkr.hcl): Packer, with the Anka builder, clones a base VM. Scripts then install the Command Line Tools and Homebrew, write the privacy permissions with `sqlite3` (SIP is off), set the automatic login through `/etc/kcpassword`, give `%admin` `sudo` with no password, and turn sleep and updates off. A toolset file pins each tool and each Xcode with its SHA-256. macOS 27 moved the TCC database of an account under `/private/var/containers/Data/ProtectedSystem` ([their script](https://github.com/actions/runner-images/blob/b5fe94923bb682f9054a06b78ec6cc91340aaf8d/images/macos/scripts/build/configure-tccdb-macos-27.sh)).
- The [templates of Cirrus Labs](https://github.com/cirruslabs/macos-image-templates/blob/d6a3774b296fb80aa42c2a4885d6eb364a909ffd/templates/vanilla-golden-gate.pkr.hcl): Packer with Tart, in layers pushed as OCI images: vanilla, base (SIP off, Homebrew, the runner, the privacy permissions) and Xcode.

A comment of December 2026, by a person who ran a farm of Macs for CI for about ten years, says that work with Xcode needs an account logged in at the screen. A program started over SSH can then join its desktop session. Full sessions of the Unity editor were the hardest case, and earlier the Simulator. The person never managed to drop the automatic login of the CI account.

A VM of macOS 27 on a host of macOS 27 needs no step by hand: `VZMacGuestProvisioningOptions` creates the account and turns Remote Login on at the first boot, through `tart run --provisioning-opts` from Tart `2.33.0`, or `utmctl start --provision-*` from UTM `5.0.8`. An account written into the data volume with `.AppleSetupDone` also skips Setup Assistant in a VM, but it has no secure token. Two installers of December 2026 write such an account for macOS 27.2.1 on hardware that is not a Mac, where it logs in at the screen and over SSH: nobody tested it on a Mac under macOS 27. `.AppleSetupDone` skips Setup Assistant at the first startup alone. At its first login, the account still gets the onboarding, unless its home folder holds a `.skipbuddy` file: see [New account onboarding](server.md#new-account-onboarding).

The limits:

- Two macOS VMs at a time per Mac, by the license ([section 2B(iii)](https://www.apple.com/legal/sla/docs/macOS27.pdf)) and by the kernel.
- Only Linux guests get nested virtualization, and the Mac App Store refuses a sign-in in a VM.
- A [self-hosted runner](https://docs.github.com/en/actions/reference/runners/self-hosted-runners) of a public repository runs the code of any pull request from a fork: require an approval for outside contributors, and keep the VMs away from the LAN.
- Tart is under the [FSL-1.1-ALv2 license](https://github.com/openai/tart/blob/a8d03d4a1ae34705e153a376437cee3b4f6c4f63/LICENSE): any use but a competing commercial service, and each version becomes Apache-2.0 two years after its release.

```{todo}
Add the records of the `ci` role, then build the images on a server, once one can host the virtual machines:

1. `tart create --from-ipsw`, then a first run with `--provisioning-opts`.
2. The `ci` role over SSH, with a `time-machine-exclusion` record for the disks of the VMs, in `~/.tart/vms`: a backup of running VM disks damaged two Linux guests.
3. The part for VMs only: SIP off in recoveryOS, the privacy permissions, the automatic login and the runner.
4. `tart push` to a registry. Each job clones the image, gets a just-in-time configuration of the runner from the GitHub API, runs once, and is deleted.

Then add a job that tests the roles in a fresh VM of macOS 27.
```
