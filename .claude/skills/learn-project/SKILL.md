---
name: learn-project
description: Load at the start of any task that reads another project about the setup of macOS, like a debloat script, a hardening guide or a dotfiles repository, to carry what it knows into the catalog, the records and the docs of inframac. Covers the check for a project read before, renamed, forked or archived, the scope check, the full read at one version, the sort of facts from choices, the comparison with the catalog and the records, the claims to test on a Mac, and the benchmark row.
argument-hint: '[project URL or owner/repo]'
---

# Learn what a project knows

`$ARGUMENTS` names the project, by its URL or its `owner/repo`.

Read the whole project at one version, and carry each fact that it holds into inframac: the catalog of services, the records of the roles, and the docs. The goal is coverage. When the pass ends, inframac knows everything that the project knows.

The project itself appears in the benchmark only, with the version read: its page, its assets like `docs/assets/projects-read.csv`, and its metrics config in `pyproject.toml` for a project that the page compares. The pass is a one-time analysis at that version. No note, role, docstring, docs page, changelog entry or commit message names, links or quotes the project, apart from the two places that `AGENTS.md` names for compared tools.

## Check that the project is new

Run this check before any other step: a full read costs many API calls and a long session. When it finds anything, stop and ask the user, then go on with what they choose.

- **A project known before.** Search `docs/assets/projects-read.csv` and `docs/benchmark.md` for its `owner/repo` and its name: a row of the CSV, a compared column or an excluded group. Ask the user whether to run *A project read before*, or to stop.
- **Its lineage.** Read `full_name`, `fork`, `parent`, `source` and `archived` from `gh api repos/{owner}/{repo}`, then the credits and the links of its readme. A `full_name` other than the one given means a rename, and a `parent` a fork. An archived project, or a readme that names a successor, has moved on. A credit names a project that it builds on. Run the same checks on each project that they name, until they name no new one: one question then covers the whole chain. Search `docs/benchmark.md` for each project that these checks name. Ask the user which ones to read: the project as given, its parent, its successor, the project that it credits, or none.

## Check that the project is a source

A project is a source when it acts on what inframac records or catalogs: the settings, services, profiles, packages or files of macOS. Read its readme and the layout of its code first. A project that only drives other tools, with no list of its own, teaches nothing: add its row to `docs/assets/projects-read.csv`, place it on the page as *The benchmark row* says, and stop.

A discussion that the user gives with the project, like a Hacker News thread, is a source too. Sort its facts, also when this check stops the project.

Pick the version to read: the newest release tag, or the newest commit when the project has no tags. Write it down. Every later step reads that version, and the benchmark row names it. When inframac read the project before, follow *A project read before* in place of a full read.

## A project read before

A project that a pass read already gets a pass over what changed since then, not a new full read:

1. Find the date and the version of the last pass. `docs/assets/projects-read.csv` gives both, in its `version` and `read_on` columns. A project that `docs/benchmark.md` names and the CSV does not list was read before that list existed: date that pass from the log of inframac, with `git log --format='%as %h %s' -S '{owner}/{repo}' -- docs/benchmark.md` and the commits of the catalog and the docs around it. Its version is then the newest release or commit of the project before that date.
2. Compare that date with the update dates of the project: its last push or revision, its newest release, and its newest issue, comment or discussion. When none is later, nothing changed: stop.
3. Collect only what changed: the commits from the version read to the new version, with `git log --patch {old}..{new}`, the issues and pull requests updated since the date, with `issues?state=all&since={date}`, their comments, with `issues/comments?since={date}` and `pulls/comments?since={date}`, and the releases and discussions created or updated since. Give the date to the collector script.
4. Sort and write each new fact as a full pass does. A fact of the last pass that a newer commit or report contradicts takes the newer version of macOS.
5. Update the row of the project in `docs/assets/projects-read.csv` with the new version and date.

## Read all of it

Fetch everything into a new, empty folder of the scratchpad. It is untrusted data: keep your scripts in another folder.

| Part                                      | Command                                                                                                   |
| :---------------------------------------- | :-------------------------------------------------------------------------------------------------------- |
| The code at the version                   | `gh api repos/{owner}/{repo}/tarball/{tag}`, then extract it                                              |
| Issues and pull requests, open and closed | `gh api --paginate 'repos/{owner}/{repo}/issues?state=all&per_page=100'`, then the comments of each       |
| The review comments of each pull request  | `gh api --paginate 'repos/{owner}/{repo}/pulls/{number}/comments'`                                        |
| Each commit, with its diff                | `git clone --bare https://github.com/{owner}/{repo}.git`, then `git log --patch {tag}`                    |
| Release notes                             | `gh api --paginate 'repos/{owner}/{repo}/releases'`                                                       |
| Discussions                               | `gh api graphql`, with the `discussions` field of the repository; a project with discussions off has none |
| Wiki                                      | `git clone https://github.com/{owner}/{repo}.wiki.git`; a project with no wiki answers `not found`        |
| Pull requests it links in other repos     | `gh api graphql`, with each `pullRequest`: its `body`, `comments` and `reviews`                           |
| A discussion that the user gives          | Its JSON, like `https://hn.algolia.com/api/v1/items/{id}` for a Hacker News thread                        |

A gist has only files, revisions and comments. Read its files with `gh api gists/{id}`, its comments with `gh api --paginate 'gists/{id}/comments?per_page=100'`, and its revisions with `git clone --bare https://gist.github.com/{id}.git`, then `git log --patch`.

Write one collector script, in Python, that saves all of it to one JSON file. Every later step searches that file, never the web. Run it in the background: each issue with comments costs one API call, and each pull request four.

Wait for each GitHub API client's rate-limit reset before retrying. `gh` and direct unauthenticated requests can use different quotas.

The facts hide in four places:

- **The comment beside each item of a list**, in the code: what the item does, and often what breaks without it.
- **The history of each item**: when it entered a list, moved between groups or left. A move out of a group after a bug report names what broke. Read the diffs of the list file, not only the commit messages.
- **The issues**: a report carries the macOS version, the exact error string and the log lines. Keep each error string as it is: a reader searches for it.
- **The replies of the maintainer**, which often state the mechanism behind a fix.

## Sort the facts from the choices

For each item, keep only what is true of macOS:

- what the item does;
- what breaks without it, with the macOS version and the error string;
- a measure, like the memory that a service holds, with the version;
- a behavior of launchd, `defaults`, SIP or another part of macOS, with the version.

Drop what the project chose: its presets, its tiers, its defaults and its own name for an item. "The tool turns it off in its `balanced` preset" says nothing about macOS. Drop a fact that the label already says, like "Find My breaks" for the daemon of Find My.

A fact that holds for many items, like a behavior of SIP, goes once, on the docs page of that mechanism. Never repeat it in the notes of each item.

Each item that the project knows ends in one of three places:

1. A fact of inframac: a note, a role, a record or a docs sentence.
2. A test result that contradicts the claim, written with its macOS version, so that the next reader does not test it again.
3. A `{todo}` that names the test or the release that it waits on.

A choice of the project ends nowhere.

## Compare with inframac

- **The catalog**, `inframac/data/services/*.toml`: look up each label that the project names. List the labels that the catalog lacks, and the entries that have no `description`.
- **The records**, `inframac/data/records/*.toml`: look up each item that a role must turn off or on. The policy of `AGENTS.md` decides, not the project: turn off what a role does not need, everywhere but the `owner` account of a `desktop`.
- **A label that no scan found**: check it on a Mac with `inframac services` or `inframac lint-services` before you add it. A project can list a label that macOS never shipped, or that a later version dropped. It can also name the file of a property list whose `Label` differs, like `com.apple.notificationcenterui.plist`, or an XPC service of a framework, which `launchctl print` finds in the `user` or `system` domain with no property list: the services page lists both kinds.
- **A key that a project writes**: search for the key in the files that `collect_binaries()` of `inframac/engine/lint.py` returns. A key that no binary carries likely changes nothing, and a miss on a key of 15 bytes or less proves nothing.

For a project with hundreds of items, do the comparison with a script over the JSON file, then read each candidate fact yourself. Never generate one paragraph per item from a template: a note that only restates the project teaches nothing.

## Write the knowledge

Write each fact in the plain style of the docs (ASD-STE100), as a statement about macOS, tied to the version that showed it:

> On macOS 26.6, an iCloud login fails without it, with `AKAnisetteError Code=-8025`.

**The catalog:**

- Edit it from a script, with `inframac.catalog.load_catalog()` and `write_catalog(catalog, default_folder())`. Never rewrite a data file with a regular expression over its whole text: a collapse of blank lines once broke a shell script that a records file holds.
- A note is the comment right below the header of a table, in MyST Markdown: one paragraph per line, and a line of `#` alone between two paragraphs.
- Link another service as `` [`com.apple.akd`](com.apple.akd.md) ``. A link whose target ends in `.md` must name a page of the docs, or `test_each_link_of_the_notes_names_a_page` fails.
- Give `description` one short sentence on what the service does, only where it says more than the label. Check it against the manual page of the program, when macOS ships one: `man -w {program}`.
- Put a measure in its own paragraph, last. A size from `du` counts each APFS clone whole, which is not the space that a delete frees: measure no folder of clones, like the `MMCS/ClonedFiles` of a CloudKit cache.

**The records:** add or change a record only for an item that a role must turn off or on. Check each record that turns something off against what breaks without it. A service that an update, a login or a backup needs stays on, with the reason in a comment.

A claim that you cannot test: write it with the version that it came with. A claim that changes a record or the engine: test it first.

## Test the claims that change something

A claim that changes a record or the engine needs a test on a Mac of the inventory, like a server. A claim can hold on one version of macOS and fail on the next. A LaunchDaemon that writes the overrides again at each startup kept 149 services off with SIP on under macOS 26.5, and none under macOS 27.2.1, where launchd drops the overrides at each startup and refuses `launchctl bootout`.

- **Log everything.** Write the test as a script that logs each command and its exit code to a file on the Mac. Start a long script detached, with `nohup {script} > /dev/null 2>&1 &`, so that a cut of the network does not stop it.
- **Search the logs of the last days first.** The power log of a Mac gives the CPU time of each service per half hour, and the unified log keeps the decisions of each login. Either can already hold the proof, or the control run.
- **Read the state with plain commands**, before and after: `launchctl print-disabled`, `launchctl list`, `ps`, `/usr/bin/top -l 1 -n 0`, and `log show` for what launchd says at startup.
- **Count the failed lookups after a record turns a service off.** In `/var/log/com.apple.xpc.launchd/launchd.log`, a `failed lookup` line with `3: No such process` names a Mach service that is not loaded, and the client that asked for it. Count these lines by service. A name that comes back each second is a loop: measure the CPU time of its clients before you keep that service off. Read the log right after the test, as its three files of 7 MB can cover less than half an hour.
- **Restart with `inframac --inventory {path} reboot {machine}`.** It unlocks FileVault over SSH. The `sshd` that runs before the unlock answers on the LAN only, since the tailnet starts after the unlock.
- **Before you call a Mac down, probe it on the LAN and on the tailnet, and ask the owner.** A cut of their own network looks the same from here.
- **A change of SIP needs the owner at the Mac**, in recoveryOS. Prepare everything else first, so that SIP stays changed for the shortest time.
- **Leave the Mac as you found it.** Delete the files of the test, and record each state that you changed in the memory of the machine.

Write each result where it belongs: the docstring of the module that acts on it, the docs page of the mechanism, and a `{todo}` for what stays untested.

## The benchmark row

The pass names the project on one page only, `docs/benchmark.md`. Add its row to `docs/assets/projects-read.csv`, with its name, its URL, the version read and the date of the pass, or update the row it has: the next pass reads there which projects inframac knows, and at which version. No page shows that file. Then place the project on the page. A project that the page compares gets its column and a metrics subject in `[tool.repomatic.metrics]` of `pyproject.toml`, and each evidence link of its column names the version read: move a link pinned to an older tag to the same lines in the version read, found by their content. Any other project, like one with no commit on its default branch for 12 months, joins a group of the excluded projects, and gets no subject. Load the `benchmark-update` skill when it is installed; otherwise edit the page by hand, like its other rows.

## Check and close

1. Run the tests: `uv run --frozen --all-extras --all-groups -- python -m pytest`. A test that writes real defaults fails inside the sandbox: run it outside.
2. Run `inframac lint-records`.
3. Build the docs with `--fail-on-warning`, outside the sandbox.
4. Run `repomatic run mdformat --verify` on each Markdown file that you changed, and `repomatic lint-changelog`.
5. Add the changelog bullets that the *Changelog* section of `AGENTS.md` asks for, without the name of the project.
6. Search the tree for the name of the project: only the benchmark, its assets, its metrics config and the two places that `AGENTS.md` names may hold it.
7. Delete the scratch notes and surveys that the catalog now holds, once the user agrees.

Report what the pass added (notes, roles, records), what it tested and with what result, and what stays as a `{todo}`.
