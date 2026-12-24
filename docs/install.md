# {octicon}`download` Installation

```{sidebar}
[![Packaging status](https://repology.org/badge/vertical-allrepos/python%3Ainframac.svg)](https://repology.org/project/python%3Ainframac/versions)
```

## Requirements

- A Mac on Apple silicon, with macOS 27, the version that the records target. inframac installs Homebrew in `/opt/homebrew`, the prefix that only Apple silicon uses, and a record that names a macOS version, like `>=27.2.1`, reports ➖ skipped on a Mac outside it.
- Python 3.11 or later. `uv` fetches one when the Mac has none.

```{warning}
The records of services name no version of macOS, so they also act on an older one. On macOS 15.8.1, a report says that a script turned off agents and daemons of Spotlight, Siri, Apple Intelligence and Photos, with other changes. After a restart, no app opened a window, until a reinstall of macOS. Of the 44 agents and 9 daemons that the script names, the `admin` and `guest` accounts turn off 43 agents, and a server the 9 daemons.
```

Two tutorials cover the rest of the setup. [Bootstrap a new Mac](tutorials/bootstrap.md) turns on Remote Login and full disk access for remote users, on a Mac that inframac reaches over SSH. [Set up a single-user Mac](tutorials/desktop.md) gives the terminal Full Disk Access, on a Mac that applies its own records.

## Quick start

Install inframac with [uv](https://docs.astral.sh/uv/getting-started/installation/), then check that the command answers:

```shell-session
$ uv tool install inframac
$ inframac --version
```

`uv` builds the package in an environment of its own, and links the command into the `PATH`.

Then continue with [Bootstrap a new Mac](tutorials/bootstrap.md), which takes a Mac from its box to the point where inframac takes over.

## Try it now

`uv` runs inframac in one command, without installation or a virtual environment:

`````{tab-set}

````{tab-item} Latest release
```shell-session
$ uvx inframac --help
```

The help screen below is rendered at build time from the code of this repository, so it always matches the latest commit. The [CLI page](cli.md) documents every command with its help screen.

```{click:run}
from inframac.cli.main import inframac
result = invoke(inframac, args=["--help"])
assert result.exit_code == 0
```
````

````{tab-item} Specific version
```shell-session
$ uvx inframac==0.4.0 --help
```
````

````{tab-item} Development version
```shell-session
$ uvx --from "inframac @ git+https://github.com/kdeldycke/inframac" -- inframac --help
```
````

`````

## Installation methods

`````{tab-set}
:orientation: vertical
````{tab-item} uv
[Install `uv`](https://docs.astral.sh/uv/getting-started/installation/), then install `inframac` system-wide with the [`uv tool`](https://docs.astral.sh/uv/guides/tools/#installing-tools) command:

```{code-block} shell-session
$ uv tool install inframac
```
````

````{tab-item} pip
Install the package and its dependencies with a simple `pip` call:

```{code-block} shell-session
$ python -m pip install inframac
```

If you have difficulties to use `pip`, see [`pip`'s own installation instructions](https://pip.pypa.io/en/stable/installation/).
````

````{tab-item} pipx
[`pipx`](https://pipx.pypa.io/stable/how-to/install-pipx.html) is a great way to install Python applications globally:

```{code-block} shell-session
$ pipx install inframac
```
````
`````

## Shell completion

`inframac` completes its commands and their options from the shell, through [Click's completion](https://click.palletsprojects.com/en/stable/shell-completion/).

`````{tab-set}
````{tab-item} Zsh
Add this to `~/.zshrc`:

```{code-block} zsh
eval "$(_INFRAMAC_COMPLETE=zsh_source inframac)"
```
````

````{tab-item} Bash
Add this to `~/.bashrc`, on Bash 4.4 or later: the 3.2 that macOS ships runs no completion.

```{code-block} bash
eval "$(_INFRAMAC_COMPLETE=bash_source inframac)"
```
````

````{tab-item} Fish
Write the completion to the folder that Fish reads:

```{code-block} shell-session
$ _INFRAMAC_COMPLETE=fish_source inframac > ~/.config/fish/completions/inframac.fish
```
````
`````

## Support envelope

The compatibility table below keeps the support envelope of its axis. These are obsolete, even where the table still shows them:

<!-- envelope python -->

- Python versions before `3.11` (2022-10-24)

<!-- envelope-end -->

## Python compatibility

Each cell holds one of three states:

- ✅: the release declares support for that Python.
- ❌: the `requires-python` of the release rules that Python out.
- `–`: the release neither claimed nor forbade that Python, usually because that Python was not out yet when the release declared its requirements.

<!-- matrix python -->

| ↓ `inframac` \\ Python → | `3.15` | `3.14` | `3.13` | `3.12` | `3.11` |
| :----------------------- | :----: | :----: | :----: | :----: | :----: |
| `0.x`                    |   ✅   |   ✅   |   ✅   |   ✅   |   ✅   |

<!-- matrix-end -->

```{todo}
Run `click-extra refresh-directives docs` after each release: the `update-docs` job of repomatic `8.6.0` skips a project without autodoc, so nothing refreshes the envelope and matrix regions above. Delete this item once the pin reaches repomatic `9.0.0`, whose `update-docs` job runs in every Sphinx project.
```

## Binaries

Standalone executables of the latest release are available as direct downloads for several platforms and architectures:

| Platform    | `arm64`                                                                                                                            | `x64`                                                                                                                          |
| :---------- | :--------------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------- |
| **Linux**   | [Download `inframac-linux-arm64.bin`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-linux-arm64.bin)     | [Download `inframac-linux-x64.bin`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-linux-x64.bin)     |
| **macOS**   | [Download `inframac-macos-arm64.bin`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-macos-arm64.bin)     | [Download `inframac-macos-x64.bin`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-macos-x64.bin)     |
| **Windows** | [Download `inframac-windows-arm64.exe`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-windows-arm64.exe) | [Download `inframac-windows-x64.exe`](https://github.com/kdeldycke/inframac/releases/latest/download/inframac-windows-x64.exe) |

The macOS `x64` build covers Intel Macs. The records leave them out: they install Homebrew in `/opt/homebrew`, the prefix that only Apple silicon uses, and they target macOS 27.

Binaries of all past releases, with their VirusTotal analyses, are cataloged on the [binaries page](binaries.md).

## Release verification

Every binary is signed with a [build provenance attestation](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations) at release time. After downloading one, verify it with the [`gh` CLI](https://cli.github.com):

```shell-session
$ gh attestation verify inframac-linux-x64.bin --repo kdeldycke/inframac --signer-repo kdeldycke/repomatic
```

`--signer-repo kdeldycke/repomatic` is required because the release runs from [repomatic](https://github.com/kdeldycke/repomatic)'s reusable release workflow, whose signing identity is `kdeldycke/repomatic`.

The PyPI distributions carry their own [PEP 740](https://peps.python.org/pep-0740/) attestations, visible and verifiable on the [PyPI project page](https://pypi.org/project/inframac/).
