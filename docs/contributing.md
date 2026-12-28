# {octicon}`git-pull-request` Contributing

This page holds the commands and the rules to develop inframac. The repository follows the conventions of [repomatic](https://repomatic.net/), which keeps its workflows and its configuration.

## Development commands

### Run the tests

```shell-session
# Run all tests.
$ uv run --frozen --group test -- pytest

# Run one test file.
$ uv run --frozen --group test -- pytest tests/test_engine.py
```

### Build the documentation

```shell-session
$ uv run --frozen --group docs -- sphinx-build -b html --fail-on-warning docs docs/_build
```

This matches the Docs workflow, with the `--fail-on-warning` flag that `[tool.repomatic] sphinx.fail-on-warning` adds. `docs/conf.py` writes the pages of the services and of the records at each build, into folders that git ignores.

### Run the CLI

```shell-session
$ uv run -- inframac --help
```

## Conventions

[`AGENTS.md`](https://github.com/kdeldycke/inframac/blob/main/AGENTS.md) holds the rules that a change follows, like what each role may turn off. The repository is public, and so is its whole history: no host name, address, network, device brand, account name or path into a private folder enters it. Name a machine or an account by its role, or with a neutral example like `orchard-mac` and `alice`.

`repomatic` formats, lints and maintains the tree, with the configuration that the CI uses: [`repomatic run`](https://repomatic.net/tool-runner) calls the tools the workflows call.

Two pages of repomatic set rules for this repository too. The [dependency policy](https://repomatic.net/dependencies) covers the version floors and their comments, and the [commit message rules](https://repomatic.net/commit-messages) cover the subject of a commit.

## Report a bug

The [bug report form](https://github.com/kdeldycke/inframac/issues/new?template=bug-report.yml) asks for the output of `inframac --table-format github versions HOST`, where HOST is the machine of the bug. The table holds no name or address, so it can be pasted as it is.

## Report on a service

The [service report form](https://github.com/kdeldycke/inframac/issues/new?template=service-report.yml) adds or corrects a fact on the page of a service of macOS. The page of each service links to it, with the service filled in. The page of a service that a record names also gives the `check` line of that record, whose output tells the state of the service on a Mac.

## Report on a record

The [record report form](https://github.com/kdeldycke/inframac/issues/new?template=record-report.yml) tells what a record did on a version of macOS: `works` when macOS took its value, `ignored` when it did not. The section of each retired record links to it, with the record filled in. The form also takes the key scan of that Mac, which `inframac lint-records --save keys.json` writes: see [Records](configuration.md#records).

## Share the settings of a Mac

The [settings report form](https://github.com/kdeldycke/inframac/issues/new?template=settings-report.yml) takes what `capture` or `learn` prints on a Mac without an inventory. The page of each file of `defaults` records gives the `capture` line of its domains, and the [records](records.md) page gives the `learn` line for the settings of an app. Each link opens the form with its page filled in.

The output names no machine and no account: it shows the home folder as `{home}`, the account as `{account}` and the names of the Mac as `{machine}`. A value can still hold a private name or path: read the output before you post it.
