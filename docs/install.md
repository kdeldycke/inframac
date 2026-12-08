# {octicon}`download` Installation

## Requirements

- A Mac on Apple silicon. Intel Macs are out of scope: inframac installs Homebrew in `/opt/homebrew`, the prefix that only Apple silicon uses.
- macOS 27, the version that the records target. A record that names a macOS version, like `>=27.2.1`, reports skipped on a Mac outside it.
- Python 3.11 or later. `uv` fetches one when the Mac has none.

Two tutorials cover the rest of the setup. [Bootstrap a new Mac](tutorials/bootstrap.md) turns on Remote Login and full disk access for remote users, on a Mac that inframac reaches over SSH. [Set up a single-user Mac](tutorials/desktop.md) gives the terminal Full Disk Access, on a Mac that applies its own records.

## Quick start

No release has reached PyPI yet: the name `inframac` holds a placeholder, `0.0.1`, which installs no command. Install the development version from the repository with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```shell-session
$ uv tool install git+https://github.com/kdeldycke/inframac
```

`uv` builds the package in an environment of its own, and links the command into the `PATH`:

```shell-session
$ inframac --version
```

Then continue with [Bootstrap a new Mac](tutorials/bootstrap.md), which takes a Mac from its box to the point where inframac takes over.

## Try it now

`uv` runs inframac in one command, without installation or a virtual environment:

```shell-session
$ uvx --from git+https://github.com/kdeldycke/inframac -- inframac --help
```

The help screen below is rendered at build time from the code of this repository, so it always matches the latest commit. The [CLI page](cli.md) documents every command with its help screen.

```{click:run}
from inframac.cli.main import inframac
result = invoke(inframac, args=["--help"])
assert result.exit_code == 0
```

## Installation methods

Each installer below reads the repository, as the [Quick start](#quick-start) does, until a release reaches PyPI.

`````{tab-set}
:orientation: vertical
````{tab-item} uv
[Install `uv`](https://docs.astral.sh/uv/getting-started/installation/), then install `inframac` system-wide with the [`uv tool`](https://docs.astral.sh/uv/guides/tools/#installing-tools) command:

```{code-block} shell-session
$ uv tool install git+https://github.com/kdeldycke/inframac
```
````

````{tab-item} pip
Install the development version and its dependencies with a simple `pip` call:

```{code-block} shell-session
$ python -m pip install 'inframac @ git+https://github.com/kdeldycke/inframac'
```

If you have difficulties to use `pip`, see [`pip`'s own installation instructions](https://pip.pypa.io/en/stable/installation/).
````

````{tab-item} pipx
[`pipx`](https://pipx.pypa.io/stable/how-to/install-pipx.html) is a great way to install Python applications globally:

```{code-block} shell-session
$ pipx install git+https://github.com/kdeldycke/inframac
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

```{todo}
Once a release reaches PyPI, replace the `git+https://github.com/kdeldycke/inframac` of *Quick start*, of *Try it now*, of each tab of *Installation methods*, and of the Quick start of `readme.md` with `inframac`. Then add the sections that need a release to show: the Python compatibility matrix with its support envelope, the binaries table, and the `gh attestation verify` command. Add the Downloads badge of the readme once Pepy lists `inframac`: its badge URL answers 404 until then.
```
