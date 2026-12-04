# Set up a CI machine

A CI machine runs the builds and the tests of other projects. The `ci` machine role includes `server`, and no record names `ci` yet: a CI machine gets the records of a server, its headless console and its choice of SIP included.

## Steps

Follow [Set up a server](server.md), with `ci` as the role of the machine:

```toml
roles = ["ci"]
transport = "ssh"
host = "orchard-runner"
```

A build of a model or of a large project needs memory: see [Memory for a language model](server.md#memory-for-a-language-model) and [SIP on or off](server.md#sip-on-or-off).

```{todo}
Add the records of the `ci` role, then a job that builds a fresh macOS 27 virtual machine and tests the roles in it. Do it once a server can host the virtual machines.
```
