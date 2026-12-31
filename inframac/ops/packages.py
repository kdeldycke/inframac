"""Package records: the Command Line Tools, Homebrew, its taps, formulae and mpm
files.

```{code-block} toml
[[command-line-tools]]
roles = ["base"]

[[homebrew]]
version = "7.0.16"
sha256 = "577808c0d0102681ff2aa196d4b27ce64d6a07e32b44cfbad2a2a490c85a4e37"
roles = ["base"]

[[homebrew-tap]]
name = "orchard/tap"
formulae = ["cider"]
roles = ["workstation"]

[[formula]]
name = "meta-package-manager"
roles = ["base"]

[[packages]]
file = "base.toml"
roles = ["base"]
```

They run in that order, and each one unblocks the next in the same run: the
dry run counts a tool that a record before it installs.

`command-line-tools` installs the newest Command Line Tools that
`softwareupdate` offers. `homebrew` installs the signed installer package of a
Homebrew release, which the machine downloads from GitHub and checks against
`sha256` before it opens it. The package installs Homebrew for `account`, by
default the account of the connection. `formula` installs one formula with
`brew`, which never runs as root.

Homebrew 7.0.22 stops a command that root runs with
`Running Homebrew as root is extremely dangerous and no longer supported.`,
the error that a report of 2017 shows too. Root can still run `brew services`,
`brew --prefix` and `brew setup-sandbox`, and two commands that run another
command as an account: `brew as-brew-user`, as the owner of `HOMEBREW_PREFIX`,
and `brew as-console-user`, as the account at the screen. Their help says that,
through `sudo`, they trust the owner of the prefix with root: that owner can
change `brew` and the code that it loads before the switch of accounts.

`homebrew-tap` adds a tap outside the official ones with `brew tap`, from `url`
when its repository is not named `homebrew-{name}`. It then trusts the formulae
and casks of the tap that it names, with `brew trust`: Homebrew 7.0.22 loads no
formula, cask or external command of a tap that it does not trust. The record
trusts no command: a setup script of 2026 runs
`brew trust --command domt4/autoupdate/autoupdate` before `brew autoupdate`,
which that tap adds. Homebrew keeps that trust for each account, in
`~/.homebrew/trust.json`, or in
`$XDG_CONFIG_HOME/homebrew/trust.json` when `XDG_CONFIG_HOME` is set, as
`brew trust --help` says. It files a package under the tap and its name, like
`orchard/tap/cider`, or, for a tap with a URL of its own, under that URL and
the name. The facts are the output of `brew tap` and of `brew trust --json=v1`.

A step over SSH runs in the login shell of the account of the connection,
which reads `~/.zshenv` alone, and a step as another account runs through
`sudo`, with no shell. On a server under macOS 27.3.1 with Homebrew 7.0.24, an
account exported `XDG_CONFIG_HOME` from its `~/.zshrc`, and a `homebrew-tap`
record trusted a formula for it in `~/.homebrew/trust.json`. An interactive
login zsh, like the one of Terminal, then listed no trust, while a zsh that
reads `~/.zshenv` alone listed the formula. With the export in `~/.zshenv`,
both read `~/.config/homebrew/trust.json`. So an account that sets
`XDG_CONFIG_HOME` sets it in `~/.zshenv`, for the records to trust in the file
of its Terminal. The records start no interactive shell to read the variable
from `~/.zshrc`: that shell would run the startup files of the account at each
`check`. On the same server, `brew trust` as an account that did not
own the prefix wrote the trust, then exited with 1, as it could not lock the
download of the API data in `/opt/homebrew/var/homebrew/locks`.

In Homebrew 7.0.22, `brew install`, `brew reinstall` and `brew upgrade` load
a formula of a tap that the account does not trust when the command names it
in full. A dependency of that formula from the same tap gets no such
exception: its load stops the command with an error that starts with
`Refusing to load formula`. A setup of 2026 says that a Brewfile stopped this
way on a dependency, with an empty trust store, until the line of each
formula held `trusted: true`.

On a server under macOS 27.3.1 with Homebrew 7.0.24, a `homebrew-tap` record
of `mongodb/brew` trusted `mongodb-community@7.0` alone. That formula names
`mongodb-database-tools` as a dependency by its short name, and
`homebrew/core` holds no formula of that name. A `formula` record of
`mongodb/brew/mongodb-community@7.0` then failed with
`Refusing to load formula mongodb/brew/mongodb-database-tools from untrusted tap mongodb/brew.`,
before any download, and `brew deps` of it stopped with the same error. Once
the record also named `mongodb-database-tools`, `brew deps` listed the whole
tree, and `brew install --dry-run` planned the install. So a `homebrew-tap`
record names in `formulae` each formula of its tap that a named formula
depends on, then each formula that these depend on in turn. `brew info --json=v2`
of a trusted formula gives the names of its dependencies, with no load of them.

The source of Homebrew 7.0.22 shows that these three commands first add the
formula, or a cask that they name in full, to the trust of the account. They
then print `Trusted formula` or `Trusted cask`, and the full name. With a
terminal on stdin and stdout, they first ask
`Do you want to proceed with the trust change? [y/n]`, and `n` stops them with
the exit code 1. With no terminal, or with `--no-ask`, they add the trust with
no question. `brew install` and `brew upgrade` add none with `--dry-run`.

A setup script of 2020 runs `brew tap mongodb/brew`, then
`brew install mongodb-community`, with the short name of the formula. In the
same source, `brew tap` adds no trust, and these commands add none for a short
name. So that install stops with
`Refusing to load formula mongodb/brew/mongodb-community from untrusted tap mongodb/brew.`
No test checked it.

A setup script of 2026 trusts each of its taps whole, with commands like
`brew trust orchard/tap`, before it installs their formulae. In Homebrew
7.0.22, `brew trust` reads a name with one slash as a tap. Homebrew checks the
trust of a tap by its name or its URL when it loads a package, so that trust
also covers each dependency from the tap, and each package that the tap adds
later.

A setup script of October 2026 does the same before `brew bundle`, for each
tap that its Brewfile names in a `tap` line or in the full name of a package.
It says that `brew bundle` otherwise stalled after
`Installing {tap}/{formula}`, on the first formula of a tap that the account
did not trust, and that `brew trust` prints nothing. The source of Homebrew
7.0.22 shows that `brew bundle` sets `HOMEBREW_NO_ASK`, which acts as
`--no-ask` on the commands that it runs. It also shows that `brew trust` adds
a tap that `brew tap` has not added yet, then prints `Trusted tap:` and the
name of the tap. No test checked the stall.

A setup script of August 2026 trusts only the formula that its Brewfile takes
from a tap, with `brew trust --formula hashicorp/tap/terraform`, before
`brew bundle install`. It says that Homebrew needs that trust before Bundle
reads such a formula. In Homebrew 7.0.22, `brew bundle` finds an installed
formula of a tap by its folder in the Cellar, with no load. Its check for an
outdated formula loads it: for a formula that the account does not trust, it
prints `Cannot check whether {formula} is outdated because its tap is not trusted.`
and gives the `brew trust --formula` command that trusts it.

A setup script of May 2026 takes `terraform` from `hashicorp/tap` too, and
says that `homebrew/core` no longer holds it. That tap holds
`Formula/terraform.rb`. `homebrew/core` kept 1.5.7, the last release before
the license of Terraform changed to BUSL. It deprecated the formula from
2024-04-04, disabled it from 2025-04-12, and removed it on 2026-04-13. On
macOS 27.3.1, `brew info terraform` of Homebrew 7.0.22 printed
`Error: No available formula with the name "terraform". Did you mean terraformer, terraform-ls or terrahour?`

A setup of 2017 also installs `consul`, `nomad`, `packer` and `vault` from
`homebrew/core`, and a setup script of 2023 installs `packer`. `homebrew/core`
kept each one at a release under the MPL-2.0 license, like `packer` 1.9.4, and
took no release under BUSL. It disabled `nomad`, `packer` and `vault` from
2024-09-27, and removed them on 2025-09-28. It disabled `consul` from
2025-02-19, then moved it to `homebrew/cask` on 2025-03-04, as a cask that
downloads the binary of HashiCorp. On macOS 27.3.1, with Homebrew 7.0.22,
`brew info --formula packer` printed an error that starts with
`Error: No available formula with the name "packer".`, and
`brew install --dry-run consul` printed `Would install 1 cask:`, then
`consul`. `hashicorp/tap` holds a formula of each of the four.

A dotfiles repository of 2026 holds a Brewfile whose `tap` lines carry
`trusted: true`. In Homebrew 7.0.22, `brew bundle` adds the trust of each such
option before it loads any package. `brew bundle dump` writes that option on
the line of each tap that the account trusts whole. For a tap of which the
account trusts some packages alone, it writes their names under `trusted:`, in
a hash with the keys `formulae`, `casks` and `commands`.

For each change, Homebrew locks the file `trust.json.lock`, which it creates in
the same folder. A setup of 2026 links that folder to its dotfiles repository,
so the repository holds an empty `trust.json.lock`.

A setup script of September 2026 says that on 2026-08-22, `trusted: true` on a
`tap` line had no effect. It says that `brew bundle install` then skipped each
formula of a tap that the account did not trust, with no error, and exited
with 0. So the script trusts each tap of its Brewfile with `brew trust --tap`
before `brew bundle install`, and runs `brew bundle check` after it. No test
checked these claims. In the source of Homebrew 6.0.18, the newest release on
that day, `brew bundle install` already adds the trust of that option before it
loads any package. In the source of 7.0.22, `brew bundle install` skips no line
for the trust of its tap. It exits with 1 when a line fails, after it prints
`` `brew bundle` failed! `` and the number of these lines.

A setup script of August 2026 says that on 2026-08-12, a run on a new Mac
failed on its Brewfile line `brew "heroku/brew/heroku"`, which names a formula
of a tap in full, as the account did not trust that tap. It then added
`trusted: true` to that line, and to no `tap` line. Homebrew 6.0.17 was the
newest release on that day. No test checked it.

A Brewfile of 2020 writes each of its 148 formulae with no quotes, like
`brew ninja`. Homebrew 7.0.22 reads a Brewfile as Ruby code. On macOS 27.3.1,
`brew bundle list --all` stopped at such a line with
`Error: Invalid Brewfile: undefined local variable or method 'ninja' for an instance of Homebrew::Bundle::Dsl`,
and exited with 1. With `brew "ninja"`, it listed the formula. In the source of
that release, `brew bundle install` reads the whole file before it installs a
package, so such a line stops it before any install: no test ran it.

A setup script of December 2026 says that, on macOS 27.2, the first `brew tap`
of a tap stopped with `Tapping docker/tap has failed!`, then
`Error: Invalid cask (Linux on Intel x86_64)`: Homebrew checks each cask of a
new tap, and one cask lacked the stanzas of Linux. The clone of the tap stayed,
and a second `brew tap` exited with 0. So the script runs `brew tap` once more
after a failure. No test checked it.

A setup script of September 2026 runs `brew trust --tap` on each tap before
`brew tap`. It says that `brew tap` loads each formula of a new tap to check
it, and fails with `invalid syntax in tap!` on a tap that the account does not
trust. In the source of Homebrew 7.0.0 and 7.0.1, both of 2026-09-13,
`brew tap` loads each formula and cask of a new tap. A package of a tap that
the account does not trust does not load, so `brew tap` removes the clone and
stops with `Cannot tap {tap}: invalid syntax in tap!`. Up to 6.0.22, `brew tap`
checks a new tap only with `--eval-all`. From 7.0.2, of 2026-09-15, it loads
only the packages that the account trusts. So the tap step of a `homebrew-tap`
record, which comes before its trust steps, fails only with 7.0.0 and 7.0.1. No
test ran these two releases.

Homebrew 7.0.22 deprecates `HOMEBREW_REQUIRE_TAP_TRUST`, which made it check
that trust before the check became the default. It also deprecates
`HOMEBREW_NO_REQUIRE_TAP_TRUST`, which turns the check off, and says that a
later release removes that variable. The check became the default in Homebrew
6.0.0, of June 2026: Homebrew 5.1.15, the first release with this trust,
checked it only with `HOMEBREW_REQUIRE_TAP_TRUST` set.

In the source of Homebrew 7.0.22, a request to the API of GitHub takes its
token from `HOMEBREW_GITHUB_API_TOKEN`, then from
`gh auth token --hostname github.com`, then from the keychain through
`git credential-osxkeychain`, when the password there has the form of a
GitHub token. A setup engine of November 2026 says that the download code of
a tap for a private GitHub repository can read only that variable.
`brew bundle install` then stops with
`Environmental variable HOMEBREW_GITHUB_API_TOKEN is required` while only
`gh` holds the token. No test checked it.

A setup script of 2026 runs `brew tap homebrew/cask-fonts` before it installs a
font. Homebrew 7.0.22 lists that tap among its deprecated official taps, and
`brew tap` stops on it with the error
`homebrew/cask-fonts was deprecated. This tap is now empty and all its contents were either deleted or migrated.`
The font casks, like `font-sauce-code-pro-nerd-font`, are in `homebrew/cask`.
A setup guide runs `brew tap homebrew/cask-drivers` before it installs the
software of a mouse, and `brew tap` stops on that tap the same way.
Homebrew 7.0.22 also lists `homebrew/bundle` and `homebrew/services` among
these taps, and `brew tap` stops on both. Their commands, `brew bundle` and
`brew services`, are part of Homebrew itself. `brew bundle dump` writes a `tap`
line for each tap of the Mac, so a Brewfile of 2026 from a Mac that still had
both taps lists them. The list also holds `homebrew/cask-versions`: the casks of
other versions of an app, like `firefox@beta`, are in `homebrew/cask`. It also
holds `homebrew/command-not-found`, which a setup script of 2026 dropped:
Homebrew itself holds its commands, `brew command-not-found-init` and
`brew which-formula`.

A setup guide of 2023 taps `homebrew/cask-versions` for the casks
`firefox-developer-edition` and `google-chrome-dev`. Homebrew 7.0.22 knows
neither name: `brew info --cask` fails on each one with
`Error: Cask '{name}' is unavailable: No Cask with this name exists.`
The two apps are the casks `firefox@developer-edition` and `google-chrome@dev`.
A setup script of 2022 taps `homebrew/cask-versions` for the cask `zulu11`,
which Homebrew 7.0.22 does not know either. The cask of Azul Zulu 11 is
`zulu@11`.

A setup script of 2020 names the cask of Firefox Developer Edition in full, as
`homebrew/cask-versions/firefox-developer-edition`, in one
`brew install --cask` with `google-chrome`. The source of Homebrew 7.0.22
shows that `brew install` with no `--dry-run` first taps the tap of each
package that it names in full. So that command stops with the error of
`brew tap` on that tap, and installs neither cask. No test checked it. A drift
checker of November 2026 says that `brew info` also taps the tap of a package
named in full. On macOS 27.3.1, `brew info` of Homebrew 7.0.22 tapped nothing.
On a package of a tap that was not tapped, it failed with
`This command requires the tap {tap}.`

A Brewfile of 2021 taps `homebrew/autoupdate`, for `brew autoupdate`. Homebrew
7.0.22 does not list that tap among its deprecated official taps. On 2026-12-26,
the GitHub API answered for `Homebrew/homebrew-autoupdate`, the repository of
that tap, with `DomT4/homebrew-autoupdate`, the repository of
`domt4/autoupdate`, whose last push was in December 2026.

A setup script of 2022 to 2025 runs `brew tap facebook/fb`, then
`brew install idb-companion`. On 2026-12-27, the GitHub API answered for
`facebook/homebrew-fb`, the repository of that tap, with `meta/homebrew-fb`,
which still holds that formula. Its readme gives the commands
`brew tap meta/fb` and `brew trust meta/fb`. The source of Homebrew 7.0.22
shows what happens when `git` prints `redirecting to` and a URL during
`brew tap` or `brew update`. Homebrew moves the tap to the name of that URL,
unless a tap of that name exists. It then removes the trust of the old name
and of each of its packages, and prints `Redirected tap {old} to tap {new}`.
It refuses some of these moves, like a new name for an official tap or for a
tap whose remote is not on GitHub, with
`Refusing automatic redirect from {old} to {url}.` No test tapped
`facebook/fb`.

A dotfiles repository of 2024 installs skhd, a hotkey daemon, with
`brew install koekeishiya/formulae/skhd`. On 2026-12-27, the GitHub API
answered for `koekeishiya/homebrew-formulae`, the repository of that tap, with
`asmvik/homebrew-formulae`, which still holds that formula. The readme of skhd
gives `brew install asmvik/formulae/skhd`. No test tapped
`koekeishiya/formulae`. A setup playbook of August 2026 taps both names: it
installs skhd from `koekeishiya/formulae`, and yabai, a window manager, from
`asmvik/formulae`. It says that the formulae of yabai in the two taps collide,
so it installs yabai from the second one alone: no test checked it.

On 2026-12-27, that formula was for skhd 0.3.9, and it signs the build ad hoc,
with `codesign -fs -`. A dotfiles repository of 2026 says that skhd needs the
Accessibility access, and a start of its service with `skhd --start-service`,
and that `brew` does neither. It says that without that access, skhd runs and
acts on none of its hotkeys. The source of skhd 0.3.9 shows that at each
start, it calls `AXIsProcessTrustedWithOptions` with
`kAXTrustedCheckOptionPrompt`. Without the access, it then prints
`skhd: must be run with accessibility access! abort..` and exits with 0. The
launch agent that `skhd --start-service` writes, `com.koekeishiya.skhd`, sets
`SuccessfulExit` to `false` and `Crashed` to `true` in `KeepAlive`. The manual
page of `launchd.plist` of macOS 27.3.1 says that `launchd` then starts the
job again only after an exit with a status other than 0, or after a crash. So
the agent stays stopped, and the line is in `/tmp/skhd_{account}.err.log`, its
standard error. No test checked it.

A setup playbook of 2020 taps `adoptopenjdk/openjdk`, for its casks
`adoptopenjdk8` and `adoptopenjdk11`. On 2026-12-27, the GitHub API answered
for `AdoptOpenJDK/homebrew-openjdk`, the repository of that tap, with an
archived repository. Its readme says that the tap gets no update after
2021-08-01, and names the `temurin` casks of Homebrew in its place. Homebrew
7.0.22 holds these casks in `homebrew/cask`, like `temurin@8` and
`temurin@21`. A setup guide of 2021 taps `homebrew/cask-versions` for the cask
`temurin8`, which Homebrew 7.0.22 does not know. The cask of Temurin 8 is
`temurin@8`, which installs its Intel build, 8u514. On a Mac with Apple silicon
and no Rosetta 2, the caveats of that cask say that it needs Rosetta 2.

In Homebrew 7.0.22, `brew tap homebrew/core` stops with
`Tapping homebrew/core is no longer typically necessary.`, and
`brew tap homebrew/cask` with the same line for that tap, unless `--force` or
`HOMEBREW_NO_INSTALL_FROM_API` is set. On a Mac that lacks a tap on which
`brew tap` stops, `brew bundle install` counts the `tap` line of that tap as a
dependency that failed to install: it installs the other lines, then reports
the failure.

A dotfiles repository of August 2026 says that one line of its Brewfile that
named no package stopped `brew bundle` before any install. Bundle first ran one
`brew fetch` on each package to install. Its failure printed
`` `brew bundle` failed! Failed to fetch `` with the names of all these
packages, then `Error: No available formula with the name` and the bad name. A
cask that `homebrew/cask` no longer held stopped each run the same way. The log
of Homebrew shows that this fetch came with 5.0.8, and left with 6.0.20. In the
source of Homebrew 7.0.22, `brew bundle install` puts each formula and cask
that it can load, with no option of its own, in one `brew install`, then
installs each other line alone: a line that names no package fails alone, and
the other lines install. It then prints
`` `brew bundle` failed! {n} Brewfile dependencies failed to install ``, and
exits with 1.

A Brewfile of 2018 taps `caskroom/cask`, `caskroom/fonts` and two other taps of
the user `caskroom`. Homebrew 7.0.22 stops on each one with the tap that
replaced it, like `caskroom/fonts was moved. Tap homebrew/cask-fonts instead.`
The same Brewfile taps `homebrew/dupes`, `homebrew/fuse` and `homebrew/science`,
and in 2019 `homebrew/versions` in place of `caskroom/versions`: Homebrew 7.0.22
lists these four among its deprecated taps, and `brew tap` stops on each one. In
2019, the Brewfile also taps `homebrew/eid` and `homebrew/fonts`, which that
list does not hold, and which name no repository on GitHub: no test ran
`brew tap` on them.

That Brewfile of 2018 also gives `args: ['with-default-names']` to the formulae
`grep` and `make`. `brew bundle install` passes each item of `args` to
`brew install --formula` as an option, with `--` before it. In Homebrew 7.0.22,
`brew info` lists no option for either formula, and
`brew install --formula grep --with-default-names` stops with
`Error: invalid option: --with-default-names`. Each formula puts its tool in
`PATH` with a `g` before the name, like `gmake`, and its caveats give its
`libexec/gnubin` folder, which holds the tool under the plain name.

The Brewfile of a setup script of August 2018 taps `caskroom/cask` and
`phinze/homebrew-cask`, the first repository of Homebrew Cask. In the source of
Homebrew 7.0.22, `brew tap` stops on the second one with
`phinze/cask was moved. Tap homebrew/cask instead.`

On macOS 27.3.1, the `make` of the Command Line Tools 27.3 is GNU Make 3.81. A
setup script of November 2026 installs the `make` formula 4.4.1 of Homebrew
7.0.22, and changes no `PATH`. So with that setup, `make` still runs GNU Make
3.81, and `gmake` runs 4.4.1.

A setup script of 2018 gives `brew install` the options `--without-node` for
`yarn` and `--with-override-system-vi` for `vim`. Homebrew 7.0.22 stops on each
the same way, with `Error: invalid option:` and the option, before it installs
anything. Both options asked for what these formulae now do by default. The
`yarn` formula 1.22.22 needs `node` only for its test, and its caveats ask for
`brew install node`. The `vim` formula 9.2.1590 links `vi` to its `vim`, so `vi`
runs the vim of Homebrew when `/opt/homebrew/bin` comes before `/usr/bin` in
`PATH`.

A setup script of 2023 to 2025 gives `brew install` the same option for `vim`,
and `--with-iri` for `wget`. The `wget` formula 1.25.0 has no option either.
Its `wget` links `libidn2`, and carries `+iri` in its list of features, so it
has the IRI support that the option asked for.

A setup script of 2017 and 2018 gives `brew install` the option
`--with-default-names` for `gnu-sed`, and `--with-webp` for `imagemagick`. It
also gives the two options above for `vim` and `wget`. Homebrew 7.0.24 lists no
option for `gnu-sed` and `imagemagick` either. Its `brew install` stops on each
of the four options, with `Error: invalid option:` and the option. The `gnu-sed`
formula 4.10 installs its tool as `gsed`, and its caveats give the
`libexec/gnubin` folder that holds `sed`. The `imagemagick` formula 7.1.2-39
depends on `webp`. On macOS 27.3.1, `magick -version` lists `webp` among its
delegates. `magick -list format` gives WebP as a format that it reads and
writes. So it has the WebP support that the option asked for.

In Homebrew 7.0.22, the caveats of the `nvm` formula 0.42.0 say that the nvm
project does not support nvm installed with Homebrew. They also say that while
`NVM_DIR` names the folder of the formula in the Cellar, an upgrade or a
reinstall of the formula deletes each version of Node.js that nvm installed.
So they set `NVM_DIR` to `~/.nvm`, a folder to create first. A setup guide of
2026 follows these caveats.

A Brewfile of 2021 skips some formulae and casks on Apple silicon, with a test
of `arm64e` in `RUBY_PLATFORM`. On a Mac with Apple silicon under macOS 27.3.1,
`brew bundle list` of Homebrew 7.0.22 read a Brewfile with `RUBY_PLATFORM` at
`arm64-darwin20`, the platform of its portable Ruby 4.0.10: that test is false
there. `/usr/bin/ruby` gives `universal.arm64e-darwin26` on the same Mac. A
Brewfile of 2026 keeps a line for macOS only with `if OS.mac?` at its end. On
macOS 27.3.1, `brew bundle list --all` of Homebrew 7.0.22 listed the lines that
end with `if OS.mac?`, and left out those that end with `if OS.linux?`.

In Homebrew 7.0.22, `brew bundle dump` also writes the trust of the account,
and `brew bundle install` trusts what these lines name before it loads any
package of the Brewfile. A tap that the account trusts whole gets
`trusted: true` on its `tap` line, and the lines of its packages get none. A
formula or a cask that the account trusts by name gets `trusted: true` on its
own line. `brew bundle install` trusts such a line only when it names the
package in full, like `brew "orchard/tap/cider", trusted: true`, and ignores
the option on a short name. A formula, cask or command of the tap that the
account trusts, and that the dump lists on no line of its own, goes on the
`tap` line, like `tap "orchard/tap", trusted: { casks: ["cider"] }`. That
option takes the keys `formulae`, `casks` and `commands`, or their singular
forms, and `brew bundle install` stops on any other key with
`Unsupported trusted keys`.

In Homebrew 7.0.22, `brew bundle cleanup --force` first replaces the trust of
the account with the trust that the `trusted` options of the Brewfile give, as
its help says. So a Brewfile with no such option leaves no trust, and a trust
that a `homebrew-tap` record added is gone when the Brewfile lacks it. The
cleanup then uninstalls the casks and formulae that the Brewfile does not keep,
untaps the other taps, and uninstalls the items of the other package managers.
Without `--force`, it lists these changes. When its input and its output are
both a terminal, it then asks
`Do you want to proceed with the cleanup? [y/n]`. There, `y` makes the
changes, the reset of the trust included, and `n` exits with 1. Otherwise, it
exits with 1 when it would remove a package. A setup script of July 2026
previews these changes with `brew bundle cleanup --dry-run`. In the source of
Homebrew 7.0.22, no subcommand of `brew bundle` has that option, and the
command stops at an unknown option after it prints its usage, as with
`--no-lock` below. No test ran it.

A setup script of October 2026 says that the untap of a tap that still had
installed formulae then failed, as the account no longer trusted the tap. So
it trusts and untaps each such tap first, with `brew untap --force`, which
uninstalls each formula and cask of the tap before the untap. In November
2026, it also trusts each tap of its Brewfile before the cleanup. The source
of Homebrew 7.0.22 shows that the cleanup loads each formula that it keeps, to
find the taps to keep, and does not catch the `Refusing to load formula` error
of a tap that the account does not trust. No test checked the two failures.

With `mas` installed and at least one `mas` line in the Brewfile, the cleanup
also uninstalls each App Store app that the Brewfile lacks, with
`mas uninstall`. `--no-mas`, or `HOMEBREW_BUNDLE_CLEANUP_NO_MAS`, keeps them.

A report on Homebrew 6.0.21 says that `brew bundle dump` leaves out the
formulae of third-party taps, like `oven-sh/bun/bun`, which stay installed.
With Homebrew 7.0.22 on macOS 27.3.1, the dump listed the formula of a
third-party tap that the Mac had.

A report of March 2026 says that a setup tool failed to install `bun`, as
Homebrew found no package of that name. The reply says that `homebrew/core`
had moved bun to the `oven-sh/bun` tap, and the tool then changed to
`oven-sh/bun/bun`. The history of `homebrew/core` shows `bun` first as a new
formula of 2026-05-27, at version 1.3.14.

In Homebrew 7.0.22, `brew bundle dump` writes the description of each package
as a comment above its line, unless `--no-describe` or
`HOMEBREW_BUNDLE_NO_DESCRIBE` is set. A setup of 2026 says that Homebrew 7.0.9
stopped `brew bundle dump --describe` with
``Error: Calling the `--describe` switch is disabled! Use the default behaviour instead.``
The same setup met a formula of an unmaintained tap that Homebrew 7 refused to
load, with ``Calling `depends_on :macos` with `depends_on macos:` is disabled!``:
Homebrew 7.0.22 takes a version of macOS beside `depends_on :macos` only inside
an `on_macos` block.

On macOS 27.3.1, `brew bundle dump` of Homebrew 7.0.22 also wrote a `vscode`
line for each extension of Visual Studio Code, and a `uv` line for each tool of
uv. Its help gives an option that leaves out each kind of line, like
`--no-vscode`, `--no-uv`, `--no-go`, `--no-cargo` and `--no-npm`, and a variable
for each, like `HOMEBREW_BUNDLE_DUMP_NO_VSCODE`.

In the source of Homebrew 7.0.22, `brew bundle install` looks for `npm` in the
`PATH` of the shell, but runs it with the `PATH` of Homebrew, to which it adds
the `opt/node/bin` folder of the prefix alone. Inside a command of Homebrew
7.0.22 on macOS 27.3.1, that `PATH` held the shims of Homebrew, `/usr/bin`,
`/bin`, `/usr/sbin` and `/sbin`. The `npm` script of the `node` formula 26.15.1
starts with `#!/usr/bin/env node`, and the `node@24` formula 24.24.0 is
keg-only. A restore script of May 2026 says that each `npm` line of its Brewfile
failed with `env: node: No such file or directory`, until it put the
`opt/node@24/bin` folder first in `PATH`. In that source, the `PATH` of the
shell does not reach `npm`: no test checked it.

In the source of Homebrew 7.0.22, `brew bundle dump` adds
`restart_service: :changed` to the line of each formula whose service runs,
unless `--no-restart` is set. `brew bundle install` starts the service of a
formula whose line sets `restart_service`, when that service does not run. It
restarts the service after it installs, upgrades or reinstalls the formula. With
`restart_service: :always`, it restarts the service at each run. So `true` acts
as `:changed`.

A dotfiles repository of 2018 to 2023 installs its `~/.Brewfile` with
`brew bundle --global`. In the source of Homebrew 7.0.22, that option reads
the file that `HOMEBREW_BUNDLE_FILE_GLOBAL` names. Without that variable, it
reads the `Brewfile` of `~/.homebrew`, or of `$XDG_CONFIG_HOME/homebrew` when
`XDG_CONFIG_HOME` is set, and `~/.Brewfile` when that folder holds none.

A setup of 2021 to 2025 ignores `Brewfile*.lock.json` in its Git repository.
Until 2024-11-26, after a run that installed each item, `brew bundle` wrote a
lock file beside the Brewfile, named after it with `.lock.json` added, like
`Brewfile.work.lock.json`. `--no-lock` or `HOMEBREW_BUNDLE_NO_LOCK` stopped
that write. On that date, a change of Homebrew Bundle removed the lock file,
and kept `--no-lock` as a hidden option that did nothing. In Homebrew 7.0.22,
no code reads `HOMEBREW_BUNDLE_NO_LOCK`, and `brew bundle check --no-lock`
printed the usage of `brew bundle`, then `Error: invalid option: --no-lock`,
and exited with 1. A setup script of 2022 to 2026 still gives `--no-lock` to
each `brew bundle` that installs its packages, which reads a heredoc through
`--file=/dev/stdin`. With Homebrew 7.0.22 on macOS 27.3.1,
`brew bundle --no-lock`, with no subcommand, stopped the same way. So that
script installs none of these packages.

On macOS 27.2.1, Software Update downloads the packages of the Command Line
Tools to `/Library/Updates`, in a folder named after the product key of the
update, which `index.plist` lists. The folder carries the `restricted` flag of
SIP, so root cannot delete it while SIP is on.

A report says that from Xcode 26, `softwareupdate --list` names the tools like
`Command Line Tools for Xcode 26.0-26.0`, where earlier releases wrote
`Command Line Tools for Xcode-16.4`. On a beta of macOS 26, it also listed
`Command Line Tools beta   for Xcode-26`, with three spaces after `beta`. The
`sort -V` of macOS 27.3.1 puts `Command Line Tools for Xcode-16.4` after
`Command Line Tools for Xcode 26.0-26.0`: from a list that holds both forms, the
script installs the older tools.

A setup script of 2016 takes the label of the tools from the line that starts
with `* Command Line Tools`. On macOS 27.3.1, the binary of `softwareupdate`
carries `* Label: %s`, the format of the line of each update. That pattern
matches no such line.

A report of September 2026 on macOS 26.6 says that `xcode-select --install`
let Software Update install three packages of the tools in the same second,
26.5, 27.0 and 26.6, into the one folder `/Library/Developer/CommandLineTools`.
A Swift build then stopped with `dyld[...]: Symbol not found`, or with
`error: SessionFailedError(error: Could not initialize build system)`. The
report finds such a mix in the `DTXcode` value of the `Info.plist` files of the
frameworks in `usr/lib/swift/pm` and `usr/lib/swift/host`, like `2700` for
Xcode 27.0: more than one major version there means a mix. On a laptop under
macOS 27.3.1, with the tools 27.3, all 53 of these files held `2730`. Another
report of September 2026 says that on macOS 26, `brew doctor` of Homebrew 7
expects the clang of the tools 27.0, and reports the tools 26.6 as outdated.

A report of 2023 says that a major update of macOS usually deletes the Command
Line Tools, while `/Library/Receipts/InstallHistory.plist` still lists their
install. That report tells installed tools apart by
`/Library/Developer/CommandLineTools/usr/lib/libxcrun.dylib`. To get the beta
tools on a beta of macOS, another report of 2023 creates the file
`/Library/Developer/CommandLineTools/.beta` before the install. On macOS
27.3.1, neither the shared cache nor the installer of the Command Line Tools
carries that path.

A dotfiles repository of December 2026 says that after an upgrade of macOS
deleted the tools, `xcode-select -p` still printed their folder and exited
with 0. So it counts the tools as installed only when the `usr/bin/git` of
that folder is a program. It also runs `git`, which it says exits with 69
while the license of Xcode waits for approval: no test checked that code. On
a server under macOS 27.3.1, `xcode-select -p` exited with 0 only while the
folder held `usr/lib/libxcrun.dylib`, the file that the report of 2023 above
reads.

Homebrew 7.0.22 counts the tools as installed when
`/Library/Developer/CommandLineTools/usr/bin/clang` exists. Like
`inframac/ops/versions.py`, it reads their version in the receipt
`com.apple.pkg.CLTools_Executables`, with `pkgutil --pkg-info`.
On macOS 27.3.1, that command printed `version: 27.3.0.0.1796019205` for the
Command Line Tools 27.3. A setup script of 2020 fixes a missing receipt of the
tools: it deletes `/Library/Developer/CommandLineTools`, then runs
`xcode-select --install` again. In a report of September 2025, `brew doctor`
gives the same fix after
`Warning: No Cask quarantine support available: Swift compilation failed.`,
a warning that it relates to a broken or incompatible install of the tools.
From 2022 to 2026, a dotfiles repository deleted the folder that
`xcode-select -print-path` prints, in place of that path. The manual page of
`xcode-select` of macOS 27.3.1 says that the developer directory of an Xcode is
its `Contents/Developer` folder: while an Xcode is selected, that command
deletes this folder of Xcode, and not the tools.

Homebrew 7.0.22 stops a build from source with
`Your Command Line Tools are too outdated.` when the version of that receipt
is below a minimum: from macOS 26, the major version of macOS, like `27.0.0`
on macOS 27, and `16.0.0` on macOS 15. A setup of 2026 says that a Mac kept
the tools 14.3.1 after updates of macOS to 26.7.1, and that Homebrew 7 found
them too old to install a formula: the setup installed the tools for
Xcode 27.0.

A report of November 2022 says that at the release of macOS 13, the newest
Command Line Tools, those of Xcode 14.0.1, held no SDK of macOS 13, so that a
setup with Homebrew failed on it. As a fix, it deleted
`/Library/Developer/CommandLineTools`, then installed the tools of a release
candidate of Xcode 14.1, which the developer site of Apple gives only after a
login with an Apple ID. The tools of Xcode 14.1 came out a day later.

Homebrew 7.0.22 also stops a build from source when Xcode is installed and the
tools are not. It does so on a macOS below 27, the major version of the newest
SDK that it knows. Its error names the macOS, like
`Xcode alone is not sufficient on Sequoia.` on macOS 15. A report on
macOS 10.12.6 shows this error for each formula of a Brewfile, `git`
included: `Error: Xcode alone is not sufficient on Sierra.`, then
`Install the Command Line Tools:` and `xcode-select --install` on the next
lines. A setup of 2026 says that Homebrew needs the tools beside Xcode on an
Intel Mac under macOS 15. On an Intel Mac, the install of each formula, from a
bottle too, stops with `No developer tools installed.` when neither Xcode nor
the tools are installed. The source says that `codesign` needs them there:
Homebrew signs again each program whose signature the relocation of a bottle
breaks.

On macOS 27.3.1, the Command Line Tools hold no `xcodebuild`. With them and no
Xcode, `/usr/bin/xcodebuild` exits 1 with an error that starts with
`xcode-select: error: tool 'xcodebuild' requires Xcode`. So a setup step that
runs `xcodebuild -license accept` after the install of the tools needs Xcode.
A report on OS X 10.11.6 says that Homebrew did not install while an installed
Xcode waited for the approval of its license. A report of September 2025 shows
the error of `brew upgrade` in that state:
`Error: You have not agreed to the Xcode license. Please resolve this by running:`,
then `sudo xcodebuild -license accept` on the next line. A report on OS X 10.9
shows the installer of Homebrew on a new Mac: it printed
`Agreeing to the Xcode/iOS license requires admin privileges, please re-run as root via sudo.`,
then stopped with `Error: Failure while executing: git init`.
`sudo xcodebuild -license` fixed it.

On macOS 27.3.1, with the Command Line Tools and no Xcode, `/usr/include` does
not exist, and `xcrun --show-sdk-path` prints
`/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk`. That folder is a link to
`MacOSX27.3.sdk`, whose `usr/include` holds the C headers, like `stdio.h`. Setup
scripts add the `usr/include` folder of the SDK to `CFLAGS` with `-I`, after the
output of `xcrun --show-sdk-path`. A setup script of 2016 counts the tools as
missing while `/usr/include/iconv.h` does not exist. On macOS 27.3.1, the
tools keep that header in the `usr/include` of each SDK. The check then fails
with the tools in place.

A report on OS X 10.11 quotes a caveat of the `openssl` formula of Homebrew:
`Apple has deprecated use of OpenSSL in favor of its own TLS and crypto libraries`.
It says that the `puma` gem failed to build while that formula was not linked.
On macOS 27.3.1, the SDK of the Command Line Tools 27.3 holds
`usr/include/CommonCrypto`, the headers of the crypto library of Apple, and no
`usr/include/openssl` folder.

A setup script of 2019 installs `macOS_SDK_headers_for_macOS_10.14.pkg`, from
the `Packages` folder of the Command Line Tools, with `installer`, so that
`asdf` can build Python. A setup guide of 2019 says that on macOS 10.14, an
install of the tools sometimes left out headers, so that a build stopped with
`fatal error: 'stdio.h' file not found`, and installs the same package as the
fix. On macOS 27.3.1, the Command Line Tools 27.3 hold no `Packages` folder:
`/Library/Developer/CommandLineTools` holds only `Library`, `SDKs` and `usr`.

On a laptop under macOS 27.3.1, the Command Line Tools 27.3 held two SDKs. The
receipt `com.apple.pkg.CLTools_SDK_macOS_NMOS` holds `MacOSX27.3.sdk` and the
link `MacOSX27.sdk`, and `com.apple.pkg.CLTools_SDK_macOS_LMOS` holds
`MacOSX26.5.sdk` and the link `MacOSX26.sdk`. `com.apple.pkg.CLTools_macOS_SDK`
holds the link `MacOSX.sdk`, to the newest SDK. `pkgutil --pkgs` still listed
the receipts of the SDKs of macOS 11 to 14, whose folders were gone. A setup of
2022 to 2025 names the link of one major version in the include paths of its
C++ tools, like `MacOSX15.sdk`, which these tools do not hold. It also linked
with `-Wl,-ld_classic`, for the older linker, from 2023 to 2025. With the
Command Line Tools 27.3, `ld` prints
`ld: warning: -ld_classic is no longer supported and will be ignored`, and
links the program, while its manual page still describes the option.

On macOS 27.3.1, the manual page of `xcrun` says that it takes the SDK from
`SDKROOT` when that variable is set, else the newest SDK, and that it sets
`SDKROOT` to the path of that SDK for a developer tool that it runs, like
clang. With `SDKROOT` unset, `/usr/bin/clang` built a C program that includes
`stdio.h`. With `SDKROOT` at an SDK that the tools do not hold, like
`MacOSX11.1.sdk`, clang stopped with `fatal error: 'stdio.h' file not found`,
after `clang: error: Failed to open property list` on the `SDKSettings.plist`
of that SDK. `xcrun --show-sdk-path` printed that path, and exited 0. A
dotfiles repository of 2020 set `SDKROOT` to an SDK of Xcode, and moved it from
`MacOSX10.15.sdk` to `MacOSX11.0.sdk`, then to `MacOSX11.1.sdk`. From 2021, it
sets the link `MacOSX.sdk` of the Command Line Tools, and says that Rust, pyenv
and other build tools need the variable: no test checked that claim.

The `sys/unistd.h` of the SDK of macOS 27.3 declares `pipe2` and `dup3` as
available from macOS 27.0, and that of the SDK of macOS 26.5 declares neither. A
setup script of 2026 says that on macOS 26.7 with Xcode 27.0, whose SDK is that
of macOS 27, the Python that pyenv built called both functions with no check of
the version of macOS. It crashed in `os.pipe()`, and so in each subprocess, like
`ensurepip`. The script then builds with `SDKROOT` at the SDK of the running
macOS in the Command Line Tools, like `MacOSX26.sdk`, and with
`CC=/usr/bin/clang`, a path, which keeps the build of pyenv from adding an
`-isysroot` of its own.

A setup script of 2019 builds an R package that uses OpenMP with the clang of
the `llvm` formula of Homebrew, which it gives `-fopenmp` in the `CC` of
`~/.R/Makevars`. On macOS 27.3.1, the clang of the Command Line Tools 27.3,
Apple clang 21.0.0, stops on that option with
`clang: error: unsupported option '-fopenmp'`. With `-Xpreprocessor -fopenmp`,
it stops at `#include <omp.h>` with `fatal error: 'omp.h' file not found`: the
tools hold no `omp.h` and no OpenMP runtime. In Homebrew 7.0.22, the `llvm`
formula 23.1.8 builds the `openmp` runtime beside its clang, and the `libomp`
formula holds that runtime alone, keg-only, since it can override the headers of
GCC and break builds.

`file` names a file of `inframac/data/packages/`, in the format that
`mpm snapshot` writes. The fact is the output of `mpm installed`, for the
managers the file names. The change runs `mpm restore` on the packages the
machine lacks, with a cooldown on their release age: a package version must be
older than `period` to install. brew and cask cannot enforce a cooldown: the
`best-effort` policy installs their packages without it.

The version of a package in the file is the lowest one that the machine keeps.
For a package that is older, the change runs `mpm upgrade`, which installs the
newest version that its manager offers. mpm runs `brew` with
`HOMEBREW_NO_AUTO_UPDATE`: without a sync, a restore or an upgrade installs the
version that its cached Homebrew API knows, which can be older than the one of
the file. So the change first runs `mpm sync` for the Homebrew managers that it
installs or upgrades from. mpm 8.4.0 has no `sync` for `mas` and `vscode`, and
for them `mpm sync` exits with 2 and `No manager selected.`.

A `formula` record installs its formula before that sync, from a catalog that
can be older than the file, like on a runner of GitHub Actions, whose image sets
`HOMEBREW_NO_AUTO_UPDATE`. So the change also upgrades each package of the file
that such a record installs in the same run.

An upgrade of mpm runs inside mpm. With the cleanup of Homebrew on, `brew upgrade`
then deletes the files of the mpm that runs, and that mpm fails at its next import,
which `click-extra` reports as a missing optional dependency. So the upgrade script
names mpm in `HOMEBREW_NO_CLEANUP_FORMULAE`: Homebrew keeps the old version until a
later cleanup. The runner image of GitHub Actions sets `HOMEBREW_NO_INSTALL_CLEANUP`,
which turns the cleanup off there, so the deploy jobs of `tests.yaml` set it back on.

On Homebrew 7.0.21, a cask that the command
names upgrades even with `auto_updates`. On Homebrew 7.0.22, a plain
`brew upgrade` upgrades such a cask only when the version of its app bundle is
older than the one of the tap, and never with
`HOMEBREW_NO_UPGRADE_AUTO_UPDATES_CASKS` set. So a new version in a file, past
the cooldown, updates an app like Helium, which turns its own updater off with
its services. When the read-back finds the
package still older, it reports the version that the machine reached. A report
of July 2026 says that an upgrade of a cask marked `auto_updates` fails with
`It seems there is already an App at`. Homebrew does not uninstall the old
version of such a cask, then refuses to write over its app, and reverts. The
report adds that `--force` makes Homebrew replace the app. On a server under
macOS 27.3.1 with Homebrew 7.0.24, the app of `helium-browser` 0.23.3.1 and a
Caskroom record of that version, `mpm upgrade` reached 0.23.4.1 with no such
error: Homebrew backed up the old app in the Caskroom, removed it, then moved the
new one in. So the upgrade passes no `--force`. In Homebrew 7.0.22,
`brew upgrade --greedy`, or `HOMEBREW_UPGRADE_GREEDY`, also upgrades the casks
with `version :latest`, and the casks marked `auto_updates` that a plain upgrade
skips. A shell alias of 2023 gives `-g`, its short form, to
`brew upgrade --cask`. A setup guide of November 2026 says that `brew pin`
does not work on casks, and upgrades the formulae and the casks apart.
`brew pin` takes casks from Homebrew 5.1.12. The help of `brew pin` in Homebrew
7.0.22 says that a pinned cask marked `auto_updates` can still update itself
outside Homebrew. A setup script of August 2026 says that
`brew upgrade --greedy` once put Discord, whose cask is marked `auto_updates`,
into a loop of updates that needed a reset. No test checked it.

The source of Homebrew 7.0.22 shows how `--greedy` finds that a cask with
`version :latest` is outdated. `brew outdated` and `brew upgrade` download the
installer of the cask again. They compare its SHA-256 with the one that the
install saved in the `.metadata` folder of the cask. `--greedy-latest` does the
same for these casks alone, and so does `brew upgrade` with the name of the
cask. `HOMEBREW_UPGRADE_GREEDY_CASKS` names the casks that both commands check
as if `--greedy` was given. `--greedy-auto-updates` adds only the casks marked
`auto_updates`, and checks them with no download. mpm 8.4.0 passes none of
these options.

On Homebrew 7.0.22, `brew install --cask` stops when `/Applications` already
holds the app of the cask, like an app installed by hand. Its error starts with
`It seems there is already an App at`. Homebrew downloads and unpacks the cask
before it looks for the app there. With `--adopt`, Homebrew takes over that app
if its bundle versions match those of the cask, or with no check for a cask
marked `auto_updates`. `--force` replaces the app. mpm 8.4.0 installs a cask
with neither option. On a server under macOS 27.3.1 with Homebrew 7.0.24,
`mpm restore` stopped with
`Error: helium-browser: It seems there is already an App at '/Applications/Helium.app'.`
for a Helium that Homebrew did not list. So the record installs a cask whose app
is already at the `target` that `brew info` gives with
`brew install --cask --adopt`, outside mpm.

A dotfiles repository of 2026 says that an adoption failed with `chmod` and
`Operation not permitted`, on an app whose files Homebrew could not change. In
Homebrew 7.0.22, after a move or an adoption, Homebrew runs `chmod -- u+rw` on
the app when the cask gives it another name than the one in the download. It
then adds the name in the download to the attribute
`com.apple.metadata:kMDItemAlternateNames` of the app. No test checked the
failure.

A font cask meets the same check in the folder of its fonts. A dotfiles
repository of August 2026 says that a cask of a font failed at each run, as the
`~/Library/Fonts` folder held older files of the same font, put there by hand in
2024, which Homebrew did not adopt. It also says that an older copy of a font
can register the same family as the cask, and that macOS then picks one of the
two by itself. No test checked these claims. The source of Homebrew 7.0.22 shows
the errors of the check. Without `--adopt`, it stops with
`It seems there is already a Font at` and the path of the file. With `--adopt`,
it compares the two files with `diff`, as a font holds no `Info.plist`, and
stops with
`It seems the existing Font is different from the one being installed.` when
they differ. `brew bundle install` gives `--adopt` to each cask that it
installs, unless `--force` is set.

The same repository says that on macOS 14.4.1, a cask that needs macOS 15
failed at each run with
`Error: {cask}: {cask}: This cask does not run on macOS versions older than Sequoia.`
`brew info --json=v2 --cask {cask}` gives that need in `depends_on.macos`: on
macOS 27.3.1, Homebrew 7.0.22 printed `{">=": ["15"]}` there for such a cask.

In Homebrew 7.0.22, a cask whose artifact is an installer package runs
`/usr/sbin/installer` as root, through `sudo`. `sudo` then asks for the password
of the account, unless it has cached credentials or a rule with no password.
With `SUDO_ASKPASS` set, Homebrew adds `-A`, so that `sudo` runs that program
for the password. Of the casks of the package files, `adguard` and `mullvad-vpn`
hold such a package, and `blockblock` runs its installer app through `sudo`. A
setup playbook of 2018 marks the `gpg-suite` cask, which holds such a package,
as one that asks for the password. The casks `xquartz`, `zerotier-one`,
`basictex` and `virtualbox` hold such a package too. A setup playbook of 2025
passes the password to them, after a run with no terminal stopped with
`sudo: a terminal is required to read the password; either use the -S option to read from standard input or configure an askpass helper`.
A setup playbook of June 2026 turns on Touch ID for `sudo` before its first
`brew bundle`, so that the `sudo` of these casks asks for a fingerprint and
needs no terminal: no test checked it.
A setup guide of 2023 warns that its casks can ask for the password. Of these,
`google-drive`, `zoom` and `git-credential-manager` hold such a package.
On a target that inframac reaches over SSH, the restore runs `brew` as the
account of the connection, whose `sudo` rule asks for no password.

The source of Homebrew 7.0.22 shows that a run of `brew` checks `sudo` before
its first command through it: it runs `sudo --reset-timestamp`, which drops
the cached credentials, then `sudo -n -k -l`. So a `sudo -v` in the same
terminal before `brew` does not spare the password. `HOMEBREW_SUDO_CHECKED`
at 1, a variable that the manual page of `brew` does not list, skips that
check. A setup script of November 2026 sets it after its own `sudo`, so that
its cached credentials still count: no test checked it.

On macOS 27.3.1, the manual page of `installer` says that `-target` also takes a
domain that `installer -dominfo` lists for the package, like
`CurrentUserHomeDirectory`, and that `-applyChoiceChangesXML` changes the
choices of the package before the install. A dotfiles repository of 2026
installs the package of the AWS CLI with `-target CurrentUserHomeDirectory`, and
a choice that sets its location to `~/.local`, with no `sudo`. No test checked a
package of a cask that way.

On macOS 27.3.1, the manual page of `pkgbuild` says that `BundleIsRelocatable`,
in the component property list of a package, makes the installer search for an
app that the person moved, and update it at its new place. It adds that the key
is false by default in a package that `pkgbuild` builds on macOS 27 or later.
So a package built on an older macOS, like that of a cask, can update a copy of
its app outside `/Applications`.

In Homebrew 7.0.22, `bin/brew` reads only the lines of a `brew.env` file that
set a `HOMEBREW_` variable, `SUDO_ASKPASS` or a proxy variable. It then starts
Homebrew with a fixed list of variables and each `HOMEBREW_` variable, but
leaves out each variable whose value is empty. So a `SUDO_ASKPASS=` line with
no value, in the `brew.env` of the account, hides from Homebrew a `SUDO_ASKPASS`
that the session sets, and `sudo` asks for the password in the terminal. A
dotfiles repository of 2026 writes that line.

A setup tool of 2026 points `SUDO_ASKPASS` at a script that reads the password
from a Unix socket. It says that the variable that held the path of the socket
did not reach that script under `brew`. So the script gave an empty password,
and the install of a cask with an installer package, like `karabiner-elements`,
failed. The tool writes the path into the script instead.

In Homebrew 7.0.22, a cask whose artifact is a manual installer installs no
app: `brew install --cask` puts the installer in the Caskroom, then prints that
the cask `only provides a manual installer`, with the `open` command that runs
it. No cask of the package files has one. The `backblaze` cask 10.0.4.1082 has
one, and is marked `auto_updates`. A dotfiles repository of 2026 upgrades that
app from the disk image that `brew fetch --cask backblaze` downloads: it runs
the `bzinstall_mate` program of the installer app as root, with
`--silentUpgrade`.

A setup script of 2020 installs the `battle-net` cask, 2.0.0.4232 in Homebrew
7.0.22, whose artifact is a manual installer too. On Apple silicon with no
Rosetta 2, its caveats say that it is built for Intel macOS.

In Homebrew 7.0.22, the `dotnet-sdk` cask 11.0.101 installs its package in
`/usr/local/share/dotnet`, and links the `dotnet` command of that folder to
`/opt/homebrew/bin/dotnet`. The `powershell` formula 7.7.1 depends on the
`dotnet` formula, which is not keg-only, so Homebrew links its `dotnet` command
to the same path. Neither package declares a conflict with the other. A setup
script of 2026 installs no `powershell` when another package holds that link.
No test checked which of the two installs fails.

In Homebrew 7.0.22, the `corepack` formula 0.37.0 declares conflicts with
`pnpm`, `yarn` and `hadoop`, which install commands of the same names, like
`pnpm`, `pnpx` and `yarn`. In the source of that release, `brew install` stops
with `Cannot install {formula} because conflicting formulae are installed.`
while a formula that conflicts with it is linked, unless `--force` or
`--skip-link` is given. Before `brew bundle install` installs or upgrades the
formula of a line, it unlinks each installed formula that conflicts with it.
It installs the formula of a line that sets `link: false` with `--skip-link`,
and unlinks it when it is linked. With no `link` option, it links each formula
that is not keg-only. A Brewfile of 2026 listed `pnpm` beside `corepack`,
whose line set `link: false`.

A Brewfile of August 2026 lists the formulae `yq` and `python-yq`, with no
option. In Homebrew 7.0.22, both install a `yq` command, and each declares a
conflict with the other. In the source of that release, `brew bundle install`
keeps out of its one `brew install` each formula that conflicts with an
installed formula, or with a formula that the Brewfile installs. It installs
these lines alone, in the order of the Brewfile. On a Mac with neither formula,
the line of `yq` installs and links `yq`. The line of `python-yq` then unlinks
`yq`, and installs and links `python-yq`. At a later run that upgrades neither
formula, the line of `yq` finds its formula installed but not linked, and runs
`brew link yq`. That command stops on the links of `python-yq`, with an error
that starts with `Could not symlink`. `brew bundle install` then counts that
line as failed, and exits with 1. No test checked it.

A Brewfile of September 2026 sets `link: false` on the `ruby` formula, so that
its `ruby` does not run in place of `/usr/bin/ruby`. In Homebrew 7.0.22, the
`ruby` formula 4.0.10 is not keg-only, so `brew bundle install` links it when
its line has no `link` option. The `.zshrc` beside that Brewfile puts the
`opt/ruby/bin` folder of the prefix first in `PATH`.

In the source of Homebrew 7.0.22, `brew bundle install` sets the link of each
formula of its Brewfile at each run, even one that it does not install or
upgrade. Unless the line sets `link`, it unlinks a keg-only formula that is
linked, like after a `brew link --force` by hand. For `link: true`, it links a
keg-only formula with `brew link --force`, and it adds `--overwrite` for
`link: :overwrite`. Its one `brew install` leaves out each `brew` or `cask`
line that sets an option other than `trusted`: it installs these lines alone,
after that command. A setup script of September 2026 sets `link: :overwrite` on
the line of the keg-only `php@8.2`, so that its `php` command replaces the one
of the `php` formula. In Homebrew 7.0.22, the `composer` formula 2.11.4 depends
on `php`, so the one `brew install` installs and links `php` first. The script
says that `link: true` fails there, on the links of `php`: no test checked it.

In Homebrew 7.0.22, the `postgresql@17` formula 17.12 is keg-only, as an
alternate version of another formula: Homebrew does not link its commands into
`/opt/homebrew/bin` under their own names. Its caveats say that it creates a
database cluster in `/opt/homebrew/var/postgresql@17`. After the install, the
source of the formula links each of its commands into `/opt/homebrew/bin` with
the suffix `-17`, like `psql-17`. A setup playbook of 2026 installs that formula
and changes no `PATH`. macOS 27.3.1 ships no `psql`, so with that setup, the
shell finds `psql-17`, and no `psql`. No test installed the formula.

A dotfiles repository of 2026 installs the `mysql-client` formula, and changes
no `PATH`. In Homebrew 7.0.22, `mysql-client` 26.10.0.1 is keg-only, as it
conflicts with the `mysql` formula, which also holds the client libraries.
macOS 27.3.1 ships no `mysql`, so with that setup, the shell finds no `mysql`
command. No test installed the formula.

A setup playbook of 2024 dropped the `rancher` cask, as it says that Rancher
Desktop conflicts with Docker Desktop, which it installs with the `docker`
cask. In Homebrew 7.0.22, the cask of Docker Desktop is `docker-desktop`, to
which a rename maps `docker`, and the `docker` formula installs the `docker`
command alone. The casks `rancher` and `docker-desktop` each declare a
conflict with the other. So `brew install` stops on one while the other is
installed, with an error like `Cask 'rancher' conflicts with 'docker-desktop'.`
The `docker-desktop` cask 4.103.0 links the `docker` command of the app to
`/usr/local/bin/docker` at install, with two credential helpers and
`kubectl.docker`. A setup script of August 2026 says that the command can still
need a first launch of Docker Desktop. A setup tool of 2019 to 2025 says that
the app installs its command-line tools at that launch, after its prompts:
while `docker compose version` fails, the tool opens the app and waits for the
person. No test checked these claims.

The `docker-desktop` cask 4.103.0 also links the `docker-compose` plugin of the
app to `/usr/local/cli-plugins/docker-compose`. On a Mac under macOS 27.3.1,
`/usr/local` belonged to `root`, with the mode `drwxr-xr-x`, and held no
`cli-plugins`. In the source of Homebrew 7.0.22, a cask creates the missing
folder of a link with `mkdir -p`, and runs that command and `ln` again through
`sudo` when they fail. A restore script of May 2026 says that
`brew bundle install` failed on this cask until it created that folder with
`sudo` and gave it to the account with `chown`. It says that Homebrew cannot ask
for the password of `sudo` there: no test checked it. A setup playbook of July
2026 says that the first install needs `sudo`, for the helper daemons of the
app. It also says that with the old name, `docker`, Homebrew deleted the app
when its version differed from that of the cask, and did not adopt it: no test
checked these claims.

On 2026-12-26, the API of Homebrew also mapped `cursor` to `grok-build-app`,
which installs `Grok Build.app`, and `amazon-q` to `kiro-cli`.

In Homebrew 7.0.22, the `handbrake-app` cask 1.12.0, which installs
`HandBrake.app`, lists `handbrake` as an old name, and
`brew info --cask handbrake` shows that cask. The `handbrake` formula 1.12.0
installs the `HandBrakeCLI` command, with no app. A web page of February 2026
that builds setup scripts still names the cask `handbrake`.

In Homebrew 7.0.22, the `tailscale-app` cask 1.106.7 lists `tailscale` as an
old name, and `brew info --cask tailscale` shows that cask. A setup playbook of
June 2026 moved to the new name. The cask installs the app of Tailscale with
the bundle ID `io.tailscale.ipn.macsys`, from an installer package, on macOS 13
or later. The `tailscale` formula holds the `tailscale` command and the
`tailscaled` daemon, which the `tailscale` record runs on a server.

In Homebrew 7.0.22, the `gcloud-cli` cask 596.0.2 lists `google-cloud-sdk` as
an old name, and `brew info --cask google-cloud-sdk` shows that cask. It keeps
the folder of the old name: it copies the SDK to
`/opt/homebrew/share/google-cloud-sdk`, and links `gcloud`, `gsutil`, `bq` and
two credential helpers from there into `/opt/homebrew/bin`. It runs the
`install.sh` of the SDK with `--usage-reporting false`, `--path-update false`
and `--bash-completion false`. It then runs `gcloud config virtualenv delete`
when `~/.config/gcloud/virtenv` exists, then `gcloud config virtualenv create`
and `enable`, with the Python of the `python@3.14` formula. Its caveats ask for
the `bin` folder of the SDK in `PATH` only for the components that `gcloud`
installs later. A setup script of May 2026 sources the `path.zsh.inc` and
`completion.zsh.inc` of the SDK from `~/.zshrc`, and also looks for them in
`share/gcloud-cli`, a folder that the cask does not create.

In Homebrew 7.0.22, the `realvnc-connect-viewer` cask 8.7.0 lists `vnc-viewer`
as an old name, so `brew info --cask vnc-viewer` shows that cask. A Brewfile of
November 2026 calls `vnc-viewer` deprecated. The same Brewfile says that the
`git-credential-manager` cask replaces `git-credential-manager-core`. In
Homebrew 7.0.22, `brew info --cask git-credential-manager-core` fails with
`Error: Cask 'git-credential-manager-core' is unavailable: No Cask with this name exists.`

A setup tool of December 2024 says that Homebrew moved from `pkg-config` to
`pkgconf`, and kept the old name as an alias. In Homebrew 7.0.22, `pkg-config`
and `pkgconfig` are aliases of the `pkgconf` formula 3.0.11.

In Homebrew 7.0.22, the `codex-app` cask, which installs `Codex.app`, is
deprecated from 2026-07-12, as it is discontinued. `brew info --cask codex-app`
prints `Deprecated because it is discontinued upstream.`, gives 2027-07-12 as
the estimated date of its disable, and names the `chatgpt` cask as its
replacement.

In the same release, the `codex` cask 0.180.0 installs the `codex` command and
its shell completions, and no app. Its description calls `codex` the coding
agent of OpenAI that runs in a terminal. A web page of February 2026 that
builds setup scripts offers that cask among its apps.

In Homebrew 7.0.22, the caveats of the `docker-compose` formula 5.8.1 say that
`docker` finds Compose, which the formula installs as a plugin of `docker`, only
once `~/.docker/config.json` lists `/opt/homebrew/lib/docker/cli-plugins` in
`cliPluginsExtraDirs`. A setup guide of 2026 follows these caveats, for
`docker compose` with the `docker` formula and Colima.

In the source of the Docker CLI 29.10.2, `docker` also looks for plugins in
`~/.docker/cli-plugins`, then in four folders of the system, among them
`/usr/local/lib/docker/cli-plugins`, where the formula puts the plugin on an
Intel Mac. It skips a link to a file that does not exist. A setup of 2022
links the command of the formula into `~/.docker/cli-plugins` through
`/usr/local/opt`: on a Mac with Apple silicon, where the prefix of Homebrew is
`/opt/homebrew`, that link names a missing file.

A setup script of 2023 installs the `docker-completion` and
`docker-compose-completion` formulae beside the `docker` cask. Homebrew
removed the second one on 2023-10-20. Homebrew 7.0.22 deprecates the first one
from 2026-05-31, as deprecated upstream, gives 2027-05-31 as the date of its
disable, and names the `docker` formula as its replacement. The source of that
formula 29.10.2 writes the completions of bash, zsh, fish and PowerShell with
`docker completion`. The `docker-desktop` cask 4.103.0 links the completions
of `docker` and `docker-compose` for bash, zsh and fish from the app.

A setup script of November 2026 stopped installing the `docker` formula beside
the `docker` cask. It says that Docker Desktop gives `docker` and
`docker compose` already, and that the formula blocks the cask. In Homebrew
7.0.22, the `docker-desktop` cask 4.103.0 and the `docker` formula 29.10.2 both
link a completion of bash at `/opt/homebrew/etc/bash_completion.d/docker`. In
the source of that release, a cask that finds there a link into the Cellar keeps
that link, prints a warning like
`It seems there is already a Bash Completion at '{target}' from formula docker; skipping link.`,
and goes on. No test installed both.

In Homebrew 7.0.22, the `stolendata-mpv` cask, which installs an `mpv.app`, is
disabled from 2026-09-01, as it `does not pass the macOS Gatekeeper check`. A
setup script of August 2026 calls that cask deprecated, and installs the `mpv`
formula in its place. It says that this formula gives the `mpv` command and
`libmpv`, and no app. The `qutebrowser` cask 3.7.0 is disabled from the same
date, for the same reason. Its `command_wrapper` stanza gives
`/opt/homebrew/bin/qutebrowser`, a script that runs the binary of the app. A
dotfiles repository of 2026 dropped that cask in October 2026, and starts the
app with `open -a qutebrowser` instead.

A dotfiles repository of 2024 installs the `alacritty` cask, and a Brewfile of
2023 in the same repository lists the `cool-retro-term` cask. Homebrew 7.0.22
disables both from the same date, for the same reason. On macOS 27.3.1,
`brew info --cask alacritty` printed
`Disabled because it does not pass the macOS Gatekeeper check. It was disabled on 2026-09-01.`
The source of that release shows that `brew install --cask alacritty` then
fails with
`Cask 'alacritty' has been disabled because it does not pass the macOS Gatekeeper check. It was disabled on 2026-09-01.`
The dry run of `brew install` lists the casks before that check, then stops:
`brew install --dry-run --cask alacritty` printed `Would install 1 cask:` and
the name, and exited with 0.

In Homebrew 7.0.22, the `rar` cask 7.23, which installs the `rar` and `unrar`
commands of RARLAB, is disabled from 2026-09-01 too, for the same reason. A
setup guide of November 2026 adds it to its casks.

In Homebrew 7.0.22, the `flameshot` cask 15.0.0, a screenshot tool, is
disabled from 2026-09-01 too, for the same reason. A Brewfile of January 2026
lists it.

In Homebrew 7.0.22, the `qbittorrent` cask 5.2.3, a BitTorrent client, is
disabled from 2026-09-01 too, for the same reason. A setup script of July 2026
tries it, and says that Homebrew deprecated it.

In Homebrew 7.0.22, the `openemu` cask 2.4.1, an emulator of game consoles, is
disabled from 2026-09-01 too, for the same reason. Its caveats say that it was
built for Intel Macs and needs Rosetta 2. A setup script of 2026 installed it in
August 2026, and dropped it in October 2026.

In Homebrew 7.0.22, the `macdown` cask 0.7.2, a Markdown editor, and the
`diffmerge` cask 4.2.1.1013, which compares and merges files, are disabled from
2026-09-01 too, for the same reason. The caveats of each say that it was built
for Intel Macs and needs Rosetta 2. A Brewfile of November 2026 keeps
`diffmerge` in a comment. It installs the `macdown-3000` cask 3000.0.9, which
has no such caveat, in place of `macdown`. Each of these two casks declares a
conflict with the other, and each links a `macdown` command into
`/opt/homebrew/bin`.

In Homebrew 7.0.22, the three casks of Wine, `wine-stable` 11.0_1,
`wine@devel` 11.16 and `wine@staging` 11.16, are disabled from 2026-09-01
too, for the same reason, and so is the `gstreamer-runtime` cask, on which
each of them depends. A setup script of March 2026 names `wine-stable` with
eight other formulae and casks in one `brew install`, under `set -e`. In the
source of that release, `brew install` still installs the other packages that
it names, then exits with 1, so such a script stops after that command.

A Brewfile of 2020 lists the casks `disk-inventory-x`, `makemkv`, `mark-text`,
`torrent-file-editor` and `unetbootin`. Homebrew 7.0.22 disables the five from
2026-09-01 too, for the same reason.

A setup script of 2022 to 2025 installs the `flipper` cask, a debugger of
mobile apps. Homebrew deprecated that cask from 2024-12-01 and disabled it from
2025-12-01, as its app is discontinued. It removed the cask on 2026-12-02, and
Homebrew 7.0.22 fails on the name with
`Error: Cask 'flipper' is unavailable: No Cask with this name exists.`

The same script installs `mitmproxy` with `brew install`, with neither
`--formula` nor `--cask`. Homebrew moved that package from `homebrew/core` to
`homebrew/cask` on 2023-11-03. On macOS 27.3.1, with Homebrew 7.0.22,
`brew install --dry-run mitmproxy` printed `Would install 1 cask:`, then
`mitmproxy`. The cask 12.3.2 depends on the arm64 architecture.

A Brewfile of January 2026 installs the Azure CLI with the line
`brew "azure-cli"`. Homebrew moved that package from `homebrew/core` to
`homebrew/cask` in October 2026. In Homebrew 7.0.22,
`brew install --dry-run --formula azure-cli` printed
`No available formula with the name "azure-cli"`, then
`It was migrated from homebrew/core to homebrew/cask.`, and exited with 1.
With no `--formula`, `brew install --dry-run azure-cli` printed
`Would install 1 cask:`, then `azure-cli`. In the source of that release,
`brew bundle install` installs the formula of a `brew` line with
`brew install --formula`, so that line fails: no test ran it. A Brewfile of
November 2026 lists `brew "mitmproxy"`, which fails the same way: on macOS
27.3.1, `brew install --dry-run --formula mitmproxy` printed
`No available formula with the name "mitmproxy"`, then
`It was migrated from homebrew/core to homebrew/cask.`, and exited with 1.

A Brewfile of December 2025 lists `brew "tldr"`. Homebrew deprecated the
`tldr` formula 1.6.1, a client written in C, from 2024-10-24, as
unmaintained. It disabled the formula from 2025-10-24, with `tlrc` as the
replacement, and removed it on 2026-10-25. On macOS 27.3.1,
`brew info --formula tldr` of Homebrew 7.0.22 printed
`Error: No available formula with the name "tldr". Did you mean tldx?`
The `tlrc` formula 1.13.1, the official client of the tldr pages, written in
Rust, installs the `tldr` command. The `tealdeer` formula 1.9.1 installs one
too, and each of the two declares a conflict with the other.

A dotfiles repository of 2026 lists the formulae `openssl@1.1`,
`postgresql@14` and `wordnet` in its Brewfile. Homebrew disabled `openssl@1.1`
from 2024-10-24, as unsupported upstream, and removed it on 2025-10-25. On
macOS 27.3.1, `brew info --formula openssl@1.1` of Homebrew 7.0.22 printed
`Error: No available formula with the name "openssl@1.1". Did you mean openssl@3.6, openssl@3.0, openssl@4 or openssl@3?`
Homebrew 7.0.22 disables `postgresql@14` from 2026-11-30, as unsupported
upstream. In the source of that release, a disabled formula fails alone, like
a disabled cask. `brew install` prints
`Error: postgresql@14 has been disabled because it is not supported upstream. It was disabled on 2026-11-30.`,
installs the other formulae that it names, then exits with 1. Homebrew 7.0.22
also deprecates `wordnet` from 2026-06-22, as unmaintained, and gives
2027-06-22 as the date of its disable. It still installs that formula, with a
warning.

A setup script of 2023 to 2025 installs the `git-flow` formula. Homebrew
deprecated `git-flow` 0.4.1 from 2025-12-19, as its upstream repository is
archived, and disabled it from 2026-12-19. On macOS 27.3.1,
`brew info --formula git-flow` of Homebrew 7.0.22 printed
`Disabled because it has an archived upstream repository. It was disabled on 2026-12-19.`,
and gave the `git-flow-next` formula as its replacement. The two formulae
install the same commands, and each declares a conflict with the other.

A Brewfile of August 2026 lists the `valgrind` formula. In Homebrew 7.0.22,
`valgrind` 3.28.1 requires Linux. On macOS 27.3.1,
`brew install --dry-run --formula valgrind` printed
`valgrind: Linux is required for this software.`, then
`Error: An unsatisfied requirement failed this build.`, and exited with 1.

A setup of 2026 lists the cask `aerospace` in its Brewfile, and no tap for
it. On 2026-12-26, the API of Homebrew held no cask of that name, and
Homebrew 7.0.22 fails on it with
`Error: Cask 'aerospace' is unavailable: No Cask with this name exists.`
The tap `nikitabobko/tap` holds the cask of AeroSpace.

A report of May 2026 that names no version of macOS says that `brew install`
failed with
`Error: Permission denied @ apply2files - /opt/homebrew/lib/python3.14/site-packages/__pycache__/typing_extensions.cpython-314.pyc`.
It blames an earlier `sudo` or `pip` run, which left files of root in
`/opt/homebrew/lib/python3.14` and `/opt/homebrew/Cellar/python@3.14`. The
report fixes it with a `chown` of these files, as root, to the account that runs
`brew`.

In Homebrew 7.0.22, `brew install` upgrades a named formula or cask that is
already installed but outdated, unless `HOMEBREW_NO_INSTALL_UPGRADE` is set. A
setup script of 2022 sets it, with `HOMEBREW_NO_AUTO_UPDATE`, before it installs
its formulae. The restore names only the packages that the machine lacks, so
this upgrade does not apply to it. The manual page of `brew` also says that
after it installs, upgrades or reinstalls formulae, Homebrew upgrades their
outdated dependants and reinstalls those with broken library links, unless
`HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK` is set. No test checked which formulae
a restore upgrades this way.

In Homebrew 7.0.22, `brew upgrade` fails on a formula that Homebrew did not
install. On macOS 27.3.1, `brew upgrade --dry-run --formula zip` printed
`Error: zip not installed` and exited with 1, as the `zip` of the Mac is
`/usr/bin/zip`. For a cask, the error is `Cask '{cask}' is not installed.` A
setup script of December 2026 says that `brew upgrade curl` stopped it under
`set -e`: it upgraded each package whose command `command -v` found, and macOS
provides `curl`. The change upgrades only the packages that the machine has.

From Homebrew 6.0.0, `brew install`, `brew upgrade` and `brew reinstall` print
their plan first. In Homebrew 7.0.22, they then ask for a confirmation only when
the plan holds a package that the command does not name, like a dependency,
when stdin and stdout are both a terminal, and when `HOMEBREW_NO_ASK` is not
set. A setup script of 2026 sets it. The change captures the output of mpm, so
the stdout of `brew` is no terminal there, and `brew` asks nothing. The option
`--yes`, also spelled `-y` and `--no-ask`, skips the confirmation too. The same
script sets `HOMEBREW_NO_INSTALL_CLEANUP`: without it, these three commands
clean up the formulae that they change, and all the formulae every 30 days, the
default of `HOMEBREW_CLEANUP_PERIODIC_FULL_DAYS`. A cleanup also deletes the
files of the cache that are older than 120 days, the default of
`HOMEBREW_CLEANUP_MAX_AGE_DAYS`. Homebrew 7.0.22 reads no
`HOMEBREW_INSTALL_CLEANUP`, which a shell profile of 2026 still sets: the
cleanup runs unless `HOMEBREW_NO_INSTALL_CLEANUP` is set.

A setup tool of 2026 runs up to four `brew install` commands at the same
time, each with one formula. In the source of Homebrew 7.0.22, an install
locks its formula and each formula that it depends on, installed or not. Each
lock is a `flock` on a file of `/opt/homebrew/var/homebrew/locks`, and the
install does not wait for a lock that another process holds. So a second
install that needs one of these formulae stops with an error like
``A `brew install {formula}` process has already locked /opt/homebrew/Cellar/{dependency}.``
That error names the command of the second install, not the command that
holds the lock. Only the lock of a download waits for another process, for 180
seconds at most. One `brew install` with several formulae installs them in
turn. No test ran two installs at once.

A setup script of 2020 has a last step that deletes `~/Library/Caches/Homebrew`,
after `brew cleanup`. The manual page of Homebrew 7.0.22 gives that folder as
the default of `HOMEBREW_CACHE`, the download cache, on macOS. The help of
`brew cleanup` says that `--scrub` keeps the downloads of the installed formulae
and casks. It says that `--prune=all` removes them too, and the files of
formulae and casks from the API, whatever their age.

In Homebrew 7.0.22, `brew cleanup` and `brew uninstall` also run the removal of
`brew autoremove`, unless `HOMEBREW_NO_AUTOREMOVE` is set: it uninstalls the
formulae that were installed only as dependencies, once no formula needs them.
`brew bundle install` marks each formula of its Brewfile as installed on
request, so that this removal keeps it. It also runs `brew upgrade` on each
outdated package of the Brewfile, unless `--no-upgrade` or
`HOMEBREW_BUNDLE_NO_UPGRADE` is set. The help of that option says that
`brew install` can still upgrade such a package when needed. A setup script of
August 2026 sets both variables, before its first `brew` command and in its
shell profile. Homebrew 7.0.22 reads `HOMEBREW_AUTOREMOVE`, which a shell
profile of 2024 to 2026 sets, only to print a warning from `brew uninstall` and
from each cleanup of all the formulae:
`Homebrew removes unused dependencies by default.`

In Homebrew 7.0.22, `brew bundle check` takes `--no-upgrade` too, and reads
`HOMEBREW_BUNDLE_NO_UPGRADE`. Without them, it reports each outdated package of
the Brewfile, like `Formula {name} needs to be installed or updated.`, and exits
with 1.

Homebrew 7.0.22 installs each artifact of a cask in its folder of
`Cask::Config::DEFAULT_DIRS`: an app in `/Applications`, but a font in
`~/Library/Fonts` of the account that runs `brew`. The `--fontdir` option, which
`HOMEBREW_CASK_OPTS` gives to each cask command, picks another folder. The base
record of `/etc/homebrew/brew.env` gives `--fontdir=/Library/Fonts`, so that
each account of the Mac finds the fonts: its comment holds the test. Of the
casks of the package files, only `font-sauce-code-pro-nerd-font` 3.5.1 installs
fonts: 42 files. The Monokai Soda profile of Terminal names the regular style of
its Mono variant, `SauceCodeProNFM`. On macOS 27.3.1, `/Library/Fonts` belongs
to root and to the group `admin`, with the mode `drwxrwxr-t`, so an
administrator writes there without `sudo`. The template of the data volume puts
one file there: `Arial Unicode.ttf`, a link to the copy in
`/System/Library/Fonts/Supplemental`.

A Mac that installed a font cask before that record keeps the fonts in the home
folder until the next upgrade of the cask. In the source of Homebrew 7.0.24, the
`config.json` file of a cask in the Caskroom holds the folders of its install.
An upgrade removes the old files from these folders, and puts the new files in
the folders of the current `HOMEBREW_CASK_OPTS`. No test checked such a Mac.

A setup script of 2026 for macOS 26.0.1 says that `NSFont` may not find a font
that a cask has just installed, until the account logs out and in, or opens Font
Book once. On a server under macOS 27.3.1, in a session open since before the
install, `NSFont` found the fonts of the cask in `/Library/Fonts` as soon as
`apply` ended, with no logout and no Font Book. A run of
`system_profiler SPFontsDataType` that started one minute later listed them.
Another setup script of 2026 says that on new installs of macOS 27.0,
`system_profiler SPFontsDataType` often listed none of the font files that a
cask had put in `~/Library/Fonts`, until the next login: its two runs on two new
virtual machines both showed it. That script then registers each file with
`CTFontManagerRegisterFontsForURL`, in the scope `kCTFontManagerScopeUser`, and
says that the list then shows the files within 30 seconds. It also says that the
call can answer that a file is registered already, while the list lacks the
file, and still loads it. In the SDK of macOS 27.3, that scope has the value of
`kCTFontManagerScopePersistent`, which keeps a font for each process of the
account, in this session and the next ones. A dotfiles repository of 2026 says
that `system_profiler SPFontsDataType` listed the fonts of a cask 14 seconds
after Homebrew put their files in `~/Library/Fonts`, and that macOS also reads
the fonts of a subfolder, like `~/Library/Fonts/Licensed`. On the server,
`NSFont` found a font 5 seconds after its copy into `~/Library/Fonts/Licensed`,
as fast as after a copy into `~/Library/Fonts`. No test timed the list of
`system_profiler`. On a laptop under macOS 27.3.1, that command took 8.8
seconds, and listed 274 font files.

The `--appdir` option picks the folder of the apps as `--fontdir` does. A setup
guide gives `--appdir=~/Applications` to each cask, for an account that is not
an administrator. On macOS 27.3.1, `/Applications` belongs to root and to the
group `admin`, with the mode `drwxrwxr-x`, so such an account cannot write
there. From 2022 to 2026, a setup gives `--appdir` a folder of the home of the
account to each cask, and `/Applications` to a few of them. It says that
1Password warns that it neither fills nor saves logins in browsers from another
folder, and in 2023, that Docker Desktop must be in `/Applications`. It also
copies the `op` command of 1Password to `/usr/local/bin`, as root, as it says
that the integration of the app with its command needs that path. No test
checked these claims.

A Brewfile passes such an option to each cask with a `cask_args` line, like
`cask_args appdir: '/Applications'` in a dotfiles repository of 2017 to 2023:
`/Applications` is the default folder. In the source of Homebrew 7.0.22, that
line applies to each `cask` line after it, and the `args` of a `cask` line win
over it.

`--require-sha` in `HOMEBREW_CASK_OPTS` makes Homebrew refuse each cask whose
`sha256` is `:no_check`. On macOS 27.3.1, with that variable,
`brew fetch --cask google-chrome` of Homebrew 7.0.22 stopped before any
download, with
`Error: Cask 'google-chrome' does not have a sha256 checksum defined.`
and the exit code 1. In the cask data that Homebrew downloaded on 2026-12-26,
2781 of the 7965 casks had no checksum, like `google-chrome`, `spotify` and
`google-drive`. Each cask of the package files has one. The source shows that
`--force` lifts the option for `brew install`, `brew upgrade` and
`brew reinstall` when it comes from `HOMEBREW_CASK_OPTS`. A dotfiles repository
of 2021 to 2025 exports it from `~/.zshenv`.

A dotfiles repository of 2023 to 2025 exports
`HOMEBREW_CASK_OPTS="--no-quarantine"`. In the source of Homebrew 7.0.22, the
cask commands read from that variable only the options with a value, like
`--appdir={folder}`, and the flags `--binaries`, `--no-binaries` and
`--require-sha`. They ignore each other flag, with no warning. So that variable
does not keep the quarantine attribute off the apps.

On a Mac under macOS 27.3.1, none of the 1215 programs of formulae that
`/opt/homebrew/bin` linked to carried `com.apple.quarantine`, while the binary
of the cask `claude-code` 2.1.352 in the Caskroom did. A `launchd` tool of July
2026 says that Gatekeeper blocked its binary once it moved from a formula to a
cask. Its cask deletes the attribute with `xattr -dr` after the install.

A setup script of 2024 installs Homebrew in `~/Applications/homebrew`, for an
account that is not an administrator. In Homebrew 7.0.22, a bottle whose cellar
is `:any` or `:any_skip_relocation` installs in any prefix. Homebrew patches the
paths of the other bottles in place, so it installs one only in a prefix and a
cellar that are no longer in bytes than those of the bottle, like
`/opt/homebrew` and `/opt/homebrew/Cellar`. Otherwise it builds the formula
from source, with a warning that starts with
`Building {formula} from source as the bottle needs:`. In a longer prefix,
`brew doctor` also reports `Your Homebrew's prefix is not /opt/homebrew.`

A report on macOS 15.4 says that, after that update, `dyld` stopped a program
that another package manager built, with `Library not loaded` and `SIGABRT`.
For the path of the library, `Reason: tried:` gave
`(duplicate LC_RPATH '@loader_path')`, and `dyld` also tried that path under
`/System/Volumes/Preboot/Cryptexes/OS`. Another build of the program started on
macOS 15.4.

A change of August 2026 to a Go project says that on macOS 26, `dyld` requires
an `LC_UUID` load command in each Mach-O binary. Go 1.22 and earlier build
binaries without it, so `go test` stopped with an abort trap on macOS 26. On
macOS 27.3.1, `/usr/lib/dyld` carries `missing LC_UUID load command`.

In an upgrade, Homebrew 7.0.22 puts the new contents of an app in its existing
folder, and keeps the folder: a comment of its source says that macOS takes an
app whose folder is deleted as uninstalled, and removes some of its data. It
does so only when it can write a test file, `.homebrew-write-test`, in the app,
which needs App Management or full disk access for the terminal. Otherwise it
deletes the folder. With `HOMEBREW_NO_APP_MANAGEMENT_PERMISSIONS_PROMPT` set,
it then warns that the app can lose settings, like its notifications and its
place in the Dock. On macOS 13 and later, an upgrade of an app that the account
does not own stops instead, with
`Cannot upgrade '{app}' because your terminal does not have App Management permissions.`
A setup script of 2026 asks the person to give App Management to the terminal,
to update the apps and to delete their quarantine attribute.

In an upgrade of a cask, Homebrew 7.0.22 first quits the running apps that the
`uninstall quit:` stanza of the cask names. It asks each app to quit with
JavaScript for Automation, and waits 10 seconds at most. Past that, it prints
`Application '{bundle ID}' did not quit.` and goes on. Without a graphical
session, it skips the quit with a warning. `--no-quit`, or
`HOMEBREW_NO_UPGRADE_QUIT_CASKS`, keeps the apps open. After the upgrade,
Homebrew opens again each app that it quit, with `open -b`, once
`lsregister -f` has registered the new app. The upgrade moves the old app back
into the folder of its version in the Caskroom, then renames that folder to
`{version}.upgrading`. When the upgrade fails, Homebrew puts the old version
back from that folder, and installs its app again.

In an upgrade of a cask, Homebrew 7.0.22 also runs the other `uninstall`
directives of the old version, like `launchctl`, `script` and `delete`. It
skips `signal`, unless the `on_upgrade` key of the stanza names it, and
`login_item`. The `launchctl` directive runs `launchctl remove` on each job
that it names and finds, then deletes the property list of the job from
`~/Library/LaunchAgents` and `~/Library/LaunchDaemons`, and with `sudo` from
the same folders of `/Library`. A name with `*` matches only the jobs that
`launchctl list` of the account shows with a PID, so a job that is loaded and
does not run stays. A `launchd` tool of November 2026 removes its jobs in the
`zap` stanza of its cask for that reason: Homebrew runs `zap` only for
`brew uninstall --zap`.

A report of May 2024 shows the `zap` of a cask from a terminal that had no full
disk access. Homebrew printed
`Error: Unable to remove some files. Please enable Full Disk Access for your terminal under System Settings → Privacy & Security → Full Disk Access.`
and then `Uninstalled 1 cask`.

In Homebrew 7.0.22, `brew install --cask` writes the install record of a cask,
in the `.metadata` folder of the cask in the Caskroom, before it moves the app
or runs the installer package. When a later step fails with an error, Homebrew
removes what it installed, then that record. A stop with Ctrl-C skips that
removal: Homebrew exits with the code 130, and keeps the record. Homebrew then
takes the cask as installed: `brew list --cask` lists it, and `brew install`
does not install it again. A cask stays listed too when a person deletes its
app. A setup tool of 2026 says that `brew reinstall --cask` installs the app of
such a cask again. mpm 8.4.0 reads the installed casks from `brew list --cask`.
On a server under macOS 27.3.1 with Homebrew 7.0.24, `check` found nothing to
change once the app of `helium-browser` had moved out of `/Applications`. So the
record reads the path of each app of a cask, which `brew info --cask --json=v2`
gives in `target`, and runs `brew reinstall --cask` on a cask whose app is gone.
On the same server, `check` also found nothing to change once the folder
`Helium.app` was empty, as `test -e` passed on that folder. So the record
tests the `Contents/Info.plist` of each app, which macOS needs to open it.

The restore runs with a configuration file of its own, so the configuration of
mpm on the machine does not change what a role installs.

`mpm restore` merges several files manager by manager, so each role can have a
file of its own.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS, HOMEBREW_PREFIX, MPM, planned_basic
from ..engine.plan import Status, Step
from ..engine.records import Record
from ..transport.base import SYSTEM_PATH

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


BREW: Final = f"{HOMEBREW_PREFIX}/bin/brew"
"""Where the Homebrew package installs `brew`."""

ACCOUNT_RE: Final = re.compile(r"^[a-z_][a-z0-9_.-]*$")
"""A short name of a macOS account."""

APP_INFO: Final = "Contents/Info.plist"
"""The file of an app bundle that tells it from an empty folder of the same name."""

SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
"""A SHA-256 digest, in lowercase hexadecimal digits."""

COMMAND_LINE_TOOLS_SCRIPT: Final = """\
set -eu
marker=/private/tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress
/usr/bin/touch "$marker"
trap '/bin/rm -f "$marker"' EXIT
label=$(/usr/sbin/softwareupdate --list 2>&1 |
  /usr/bin/sed -n 's/^[*] Label: \\(Command Line Tools.*\\)$/\\1/p' |
  /usr/bin/sort -V | /usr/bin/tail -n 1)
if [ -z "$label" ]; then
  echo "softwareupdate offers no Command Line Tools."
  exit 1
fi
/usr/sbin/softwareupdate --install "$label" --verbose
"""
"""Install the newest Command Line Tools: the marker file makes `softwareupdate`
list them, as `xcode-select --install` does. A report of August 2026 says that
`xcode-select --install` returns as soon as it opens its dialog, before the
tools are in place.

`softwareupdate` takes `--verbose` with no short form: on macOS 27.3.1, its help
lists no `-v`. Reports on macOS 10.12.6 and 10.14 say that `-v` fails with
`softwareupdate: invalid option -- v`.

A setup guide of 2021 runs `xcode-select install`, with no dashes. On macOS
27.3.1, that command fails with `xcode-select: error: invalid argument 'install'`,
prints the usage of `xcode-select`, and exits with 1. A setup script of 2020
types an em dash in place of the first dash of `--install`. That command fails
the same way, and the error quotes the argument as typed.

A setup script of 2026 says that over SSH, `xcode-select --install` fails with
`no install could be requested (perhaps no UI is present)`, as it asks the
window server for its dialog. It also says that the download often fails with
`PKDownloadError error 8`, in a virtual machine most of all, and that
`softwareupdate` can then print `Error downloading updates` and still exit with
0. This script then exits with 0 too, and the read-back of the record finds no
tools: it reports the record as failed, with
`Read back absent, not installed.`"""

HOMEBREW_SCRIPT: Final = """\
set -eu
url=$1 digest=$2 user=$3
work=$(/usr/bin/mktemp -d /private/tmp/inframac.XXXXXX)
choice=/var/tmp/.homebrew_pkg_user.plist
trap '/bin/rm -rf "$work" "$choice"' EXIT
/usr/bin/curl --fail --location --silent --show-error \\
  --output "$work/Homebrew.pkg" "$url"
printf '%s  %s\\n' "$digest" "$work/Homebrew.pkg" |
  /usr/bin/shasum -a 256 --check --status
/bin/rm -f "$choice"
(
  umask 077
  printf '%s\\n' '<?xml version="1.0" encoding="UTF-8"?>' \\
    '<plist version="1.0"><dict><key>HOMEBREW_PKG_USER</key>' \\
    "<string>$user</string>" '</dict></plist>' > "$choice"
)
/usr/sbin/installer -pkg "$work/Homebrew.pkg" -target /
"""
"""Download the installer package of Homebrew, check its digest, then install it
for an account. Arguments: the URL, the SHA-256 digest and the account.

The package installs Homebrew for the account at the screen, or for the account
that `/var/tmp/.homebrew_pkg_user.plist` names when root owns that file with
mode `600`: over SSH, no account is at the screen."""

HOMEBREW_URL: Final = (
    "https://github.com/Homebrew/brew/releases/download/{version}/Homebrew.pkg"
)

INSTALL_TIMEOUT: Final = 3600.0
"""Seconds before an install is stopped: the Command Line Tools weigh about a
gigabyte."""

FORMULA_FACTS: Final = {"meta-package-manager": "mpm"}
"""The basic fact that a formula makes true, for the records that wait on it."""


MPM_PATH: Final = f"{HOMEBREW_PREFIX}/bin:{HOMEBREW_PREFIX}/sbin:{SYSTEM_PATH}"
"""The `PATH` of mpm: it finds a package manager by its command, and an SSH
session that runs no login shell has no Homebrew folder in its `PATH`."""

RESTORE_SCRIPT: Final = f"""\
set -e
PATH={MPM_PATH}
export PATH
dir=$(/usr/bin/mktemp -d -t inframac)
trap '/bin/rm -rf "$dir"' EXIT
/bin/cat > "$dir/packages.toml"
printf '[mpm.cooldown]\\nperiod = "%s"\\npolicy = "%s"\\n' "$1" "$2" > "$dir/mpm.toml"
""" + (
    f'{MPM} --config "$dir/mpm.toml" --no-progress --no-color'
    ' --verbosity INFO restore "$dir/packages.toml"\n'
)
"""Restore the package file read from stdin, with a cooldown. Arguments: the
cooldown period and the cooldown policy."""

RESTORE_TIMEOUT: Final = 3600.0
"""Seconds before a restore is stopped: some casks download gigabytes."""

UPGRADE_SCRIPT: Final = f"""\
set -e
PATH={MPM_PATH}
export PATH
dir=$(/usr/bin/mktemp -d -t inframac)
trap '/bin/rm -rf "$dir"' EXIT
printf '[mpm.cooldown]\\nperiod = "%s"\\npolicy = "%s"\\n' "$1" "$2" > "$dir/mpm.toml"
manager=$3
shift 3
if [ "$manager" = brew ] && [ "$*" = meta-package-manager ]; then
  # Homebrew must keep the mpm that runs this upgrade.
  # HOMEBREW_NO_CLEANUP_FORMULAE spares it until a later cleanup.
  export HOMEBREW_NO_CLEANUP_FORMULAE=meta-package-manager
fi
""" + (
    f'{MPM} --config "$dir/mpm.toml" --no-progress --no-color --verbosity INFO'
    ' "--$manager" upgrade "$@"\n'
)
"""Upgrade some packages of one manager, with a cooldown. Arguments: the
cooldown period, the cooldown policy, the manager, then the packages."""

SYNC_SCRIPT: Final = f"""\
set -e
PATH={MPM_PATH}
export PATH
for manager; do
  {MPM} --no-progress --no-color --verbosity INFO "--$manager" sync
done
"""
"""Refresh the catalog of some managers. Arguments: the managers."""

SYNCED_MANAGERS: Final = ("brew", "cask")
"""The managers to sync before an install or an upgrade: mpm runs them on a
cached catalog."""

POLICIES: Final = frozenset({"best-effort", "enforce", "off"})
"""The cooldown policies of mpm."""


def package_file(name: str) -> dict[str, dict[str, str]]:
    """The packages of a bundled package file, by manager.

    :raises LookupError: when no such file is bundled, or it does not parse.
    """
    resource = files("inframac") / "data" / "packages" / name
    try:
        document = tomllib.loads(resource.read_text(encoding="UTF-8"))
    except (FileNotFoundError, tomllib.TOMLDecodeError) as ex:
        msg = f"Package file {name}: {ex}"
        raise LookupError(msg) from None
    return {
        manager: {str(package): str(version) for package, version in packages.items()}
        for manager, packages in document.items()
        if isinstance(packages, dict)
    }


def release_key(version: str) -> tuple[tuple[int, int, str], ...]:
    """A key that orders the versions of a package, like `0.23.4.1` after
    `0.23.1.1`.

    Each run of digits compares as a number, and each other run as text, so the
    versions of casks like `157.0.8103.78-1.1` or `2026-12-03` order too.
    """
    return tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part)
        for part in re.findall(r"\d+|\D+", version)
    )


def restore_file(packages: dict[str, dict[str, str]]) -> str:
    """A package file of mpm holding `packages`."""
    lines = []
    for manager, versions in packages.items():
        lines.append(f"[{manager}]")
        lines.extend(
            f"{json.dumps(package)} = {json.dumps(version)}"
            for package, version in sorted(versions.items())
        )
        lines.append("")
    return "\n".join(lines)


@dataclass(frozen=True, kw_only=True)
class PackagesRecord(Record):
    """A package file of mpm, installed on the machine."""

    kind: ClassVar[str] = "packages"

    file: str
    """The name of a file in `inframac/data/packages/`."""

    period: str = "1 week"
    """The minimum release age of a package version, as mpm reads a duration."""

    policy: str = "best-effort"
    """What mpm does with a manager that cannot enforce the cooldown."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.policy not in POLICIES:
            msg = f"policy must be one of {', '.join(sorted(POLICIES))}."
            raise ValueError(msg)
        if any(character in self.period for character in '"\\\n'):
            msg = "period holds a quote, a backslash or a new line."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("packages", self.file)

    @property
    def id(self) -> str:
        return f"packages:{self.file}"

    def _installed(
        self, scope: Scope, managers: list[str]
    ) -> dict[str, dict[str, str | None]]:
        """The installed packages of `managers`, each with its version, by manager."""

        def read() -> dict[str, dict[str, str | None]]:
            result = scope.target.run([
                "/usr/bin/env",
                f"PATH={MPM_PATH}",
                MPM,
                "--no-progress",
                "--no-color",
                "--no-summary",
                "--table-format",
                "json",
                *(f"--{manager}" for manager in managers),
                "installed",
            ])
            if not result.ok:
                msg = f"mpm installed failed: {result.stderr.strip()[-300:]}"
                raise LookupError(msg)
            document = json.loads(result.stdout or "{}")
            return {
                manager: {
                    package["id"]: package.get("installed_version")
                    for package in details.get("packages", ())
                }
                for manager, details in document.items()
            }

        return scope.facts.value(("packages", scope.account, tuple(managers)), read)

    def _apps(self, scope: Scope, casks: list[str]) -> dict[str, bool]:
        """Whether the app of each cask of `casks` is in place, for the casks
        whose app `brew info` names.

        Homebrew 7.0.24 gives in `target` the path of each artifact that it
        moves, like an app. An app is in place when it holds
        `Contents/Info.plist`: an empty folder at its path is not. A failure of
        `brew info`, like on a cask that Homebrew no longer knows, leaves every
        cask out.
        """
        if not casks:
            return {}
        result = scope.target.run([
            "/usr/bin/env",
            f"PATH={MPM_PATH}",
            BREW,
            "info",
            "--cask",
            "--json=v2",
            *casks,
        ])
        try:
            document = json.loads(result.stdout) if result.ok else {}
        except ValueError:
            document = {}
        apps = {
            str(cask.get("token")): {
                artifact["target"]
                for artifact in cask.get("artifacts", ())
                if isinstance(artifact, dict)
                and "app" in artifact
                and isinstance(artifact.get("target"), str)
            }
            for cask in document.get("casks", ())
        }
        paths = sorted(set().union(*apps.values()))
        if not paths:
            return {}
        tests = scope.target.run_batch([
            ("/bin/test", "-e", f"{path}/{APP_INFO}") for path in paths
        ])
        gone = {path for path, test in zip(paths, tests, strict=True) if not test.ok}
        return {cask: not targets & gone for cask, targets in apps.items() if targets}

    def resolve(self, scope: Scope) -> Outcome:
        gate = CHECKS["mpm"]
        if gate.test(scope) is not True:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{gate.name}: {gate.manual_step}"
            )
        wanted = package_file(self.file)
        # mpm that a record before this one installs has no packages to list yet.
        installed = (
            self._installed(scope, sorted(wanted))
            if scope.facts.basics().get("mpm")
            else {}
        )
        apps = self._apps(scope, sorted(wanted.get("cask", {})))
        missing: dict[str, dict[str, str]] = {}
        older: dict[str, dict[str, tuple[str, str]]] = {}
        # The casks of the file that Homebrew lists with no app.
        reinstall: set[str] = set()
        # The casks of the file that Homebrew does not list, with their app.
        adopt: set[str] = set()
        # The packages of the file that a formula record installs in this run.
        formulae: dict[str, str] = {}
        for manager, packages in wanted.items():
            planned = scope.facts.planned.get(("package", manager), set())
            found = installed.get(manager, {})
            for package, version in sorted(packages.items()):
                if package in planned:
                    if manager == "brew" and scope.facts.planned.get((
                        "formula",
                        package,
                    )):
                        formulae[package] = version
                    continue
                if manager == "cask" and package in apps:
                    if package not in found and apps[package]:
                        adopt.add(package)
                        continue
                    if package in found and not apps[package]:
                        reinstall.add(package)
                        continue
                if package not in found:
                    missing.setdefault(manager, {})[package] = version
                    continue
                have = found[package]
                if have and release_key(have) < release_key(version):
                    older.setdefault(manager, {})[package] = (have, version)
        total = sum(len(packages) for packages in wanted.values())
        # The version of the file for each package to upgrade, by manager.
        upgrades = {
            manager: {package: version for package, (_, version) in packages.items()}
            for manager, packages in older.items()
        }
        if formulae:
            upgrades.setdefault("brew", {}).update(formulae)
        if not missing and not upgrades and not reinstall and not adopt:
            return scope.outcome(
                self,
                Status.OK,
                current=f"{total} installed",
                desired=f"{total} installed",
            )
        for manager, packages in (*missing.items(), *older.items()):
            scope.facts.planned.setdefault(("package", manager), set()).update(packages)
        if reinstall or adopt:
            scope.facts.planned.setdefault(("package", "cask"), set()).update(
                reinstall | adopt
            )
        count = (
            total
            - sum(len(packages) for packages in missing.values())
            - len(reinstall)
            - len(adopt)
        )
        current = (
            f"{count} installed"
            + "".join(
                f", {package} ({manager}) at {have}"
                for manager, packages in older.items()
                for package, (have, _) in packages.items()
            )
            + "".join(
                f", {package} (cask) with no app" for package in sorted(reinstall)
            )
            + "".join(
                f", {package} (cask) installed by hand" for package in sorted(adopt)
            )
        )
        wishes = []
        steps = []
        synced = [
            name
            for name in SYNCED_MANAGERS
            if name in missing
            or name in upgrades
            or (name == "cask" and (reinstall or adopt))
        ]
        if synced:
            steps.append(
                Step(
                    ("/bin/sh", "-c", SYNC_SCRIPT, "inframac", *synced),
                    timeout=RESTORE_TIMEOUT,
                )
            )
        if missing:
            names = ", ".join(
                f"{package} ({manager})"
                for manager, packages in missing.items()
                for package in packages
            )
            wishes.append(f"install {names}")
            steps.append(
                Step(
                    (
                        "/bin/sh",
                        "-c",
                        RESTORE_SCRIPT,
                        "inframac",
                        self.period,
                        self.policy,
                    ),
                    input=restore_file(missing),
                    timeout=RESTORE_TIMEOUT,
                )
            )
        for verb, casks, options in (
            ("adopt", adopt, ("install", "--cask", "--adopt")),
            ("reinstall", reinstall, ("reinstall", "--cask")),
        ):
            if not casks:
                continue
            wishes.append(
                f"{verb} " + ", ".join(f"{cask} (cask)" for cask in sorted(casks))
            )
            steps.append(
                Step(
                    (
                        "/usr/bin/env",
                        f"PATH={MPM_PATH}",
                        "HOMEBREW_NO_AUTO_UPDATE=1",
                        BREW,
                        *options,
                        *sorted(casks),
                    ),
                    timeout=RESTORE_TIMEOUT,
                )
            )
        if upgrades:
            names = ", ".join(
                f"{package} ({manager}) to {version}"
                for manager, packages in upgrades.items()
                for package, version in packages.items()
            )
            wishes.append(f"upgrade {names}")
            steps.extend(
                Step(
                    (
                        "/bin/sh",
                        "-c",
                        UPGRADE_SCRIPT,
                        "inframac",
                        self.period,
                        self.policy,
                        manager,
                        *packages,
                    ),
                    timeout=RESTORE_TIMEOUT,
                )
                for manager, packages in upgrades.items()
            )
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current,
            desired="; ".join(wishes),
            steps=tuple(steps),
        )


@dataclass(frozen=True, kw_only=True)
class CommandLineToolsRecord(Record):
    """The Command Line Tools, which Homebrew needs."""

    kind: ClassVar[str] = "command-line-tools"

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("command-line-tools",)

    @property
    def id(self) -> str:
        return "command-line-tools"

    def resolve(self, scope: Scope) -> Outcome:
        if CHECKS["command-line-tools"].test(scope) is True:
            return scope.outcome(
                self, Status.OK, current="installed", desired="installed"
            )
        planned_basic(scope, "command-line-tools")
        step = Step(
            ("/bin/sh", "-c", COMMAND_LINE_TOOLS_SCRIPT, "inframac"),
            root=True,
            timeout=INSTALL_TIMEOUT,
        )
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="installed", steps=(step,)
        )


@dataclass(frozen=True, kw_only=True)
class HomebrewRecord(Record):
    """Homebrew, from the installer package of a release."""

    kind: ClassVar[str] = "homebrew"

    version: str
    """The release, like `7.0.16`. No job bumps it: update it by hand, with a
    release past the cooldown of `[tool.repomatic] minimum-release-age`."""

    sha256: str
    """The SHA-256 digest of the `Homebrew.pkg` asset of the release."""

    account: str | None = None
    """The account that owns Homebrew. `None` takes the account of the
    connection."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", self.version):
            msg = f"version {self.version!r} is not a release number."
            raise ValueError(msg)
        if not SHA256_RE.match(self.sha256):
            msg = "sha256 must be 64 lowercase hexadecimal digits."
            raise ValueError(msg)
        if self.account is not None and not ACCOUNT_RE.match(self.account):
            msg = f"account {self.account!r} is not an account name."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("homebrew",)

    @property
    def id(self) -> str:
        return "homebrew"

    def resolve(self, scope: Scope) -> Outcome:
        if CHECKS["homebrew"].test(scope) is True:
            return scope.outcome(
                self, Status.OK, current="installed", desired="installed"
            )
        account = self.account or scope.connection_account
        if account is None or not ACCOUNT_RE.match(account):
            return scope.outcome(
                self,
                Status.ERROR,
                note="Cannot tell the account to install Homebrew for.",
            )
        planned_basic(scope, "homebrew")
        step = Step(
            (
                "/bin/sh",
                "-c",
                HOMEBREW_SCRIPT,
                "inframac",
                HOMEBREW_URL.format(version=self.version),
                self.sha256,
                account,
            ),
            root=True,
            timeout=INSTALL_TIMEOUT,
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current="absent",
            desired=f"{self.version} for {account}",
            steps=(step,),
        )


TAP_RE: Final = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+$")
"""The name of a tap: its owner and its repository, like `orchard/tap`."""

PACKAGE_RE: Final = re.compile(r"^[a-z0-9][a-z0-9@+._-]*$")
"""The name of a formula or a cask in a tap."""


@dataclass(frozen=True, kw_only=True)
class HomebrewTapRecord(Record):
    """A tap of Homebrew outside the official ones, and the packages of it that
    Homebrew trusts."""

    kind: ClassVar[str] = "homebrew-tap"

    name: str
    """The tap, like `orchard/tap`, which `brew tap` clones from
    `https://github.com/orchard/homebrew-tap` with no `url`."""

    url: str | None = None
    """The Git URL of a tap whose repository is not named `homebrew-{name}`."""

    formulae: tuple[str, ...] = ()
    """The formulae of the tap that Homebrew trusts. They include each formula
    of the tap that another one depends on: the trust of a formula does not
    cover its dependencies."""

    casks: tuple[str, ...] = ()
    """The casks of the tap that Homebrew trusts."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not TAP_RE.fullmatch(self.name):
            msg = f"name {self.name!r} is not a tap, like orchard/tap."
            raise ValueError(msg)
        if self.url is not None and not self.url.startswith("https://"):
            msg = "url must start with https://."
            raise ValueError(msg)
        if not self.formulae and not self.casks:
            msg = "A tap needs a formula or a cask to trust."
            raise ValueError(msg)
        for package in (*self.formulae, *self.casks):
            if not PACKAGE_RE.fullmatch(package):
                msg = f"{package!r} is not the name of a formula or a cask."
                raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("homebrew-tap", self.name.lower())

    @property
    def id(self) -> str:
        return f"homebrew-tap:{self.name}"

    def _state(self, scope: Scope) -> tuple[set[str], dict[str, set[str]]]:
        """The taps of the account, and the packages that Homebrew trusts, by kind."""

        def read() -> tuple[set[str], dict[str, set[str]]]:
            if not scope.facts.basics().get("homebrew"):
                return set(), {}
            taps, trust = scope.target.run_batch([
                (BREW, "tap"),
                (BREW, "trust", "--json=v1"),
            ])
            tapped = (
                {line.strip().lower() for line in taps.stdout.splitlines()}
                if taps.ok
                else set()
            )
            try:
                document = json.loads(trust.stdout) if trust.ok else {}
            except json.JSONDecodeError:
                document = {}
            return tapped - {""}, {
                kind: {str(entry).lower() for entry in document.get(kind, ())}
                for kind in ("formulae", "casks")
            }

        return scope.facts.value(("homebrew-taps", scope.account), read)

    def _trust_names(self, package: str) -> set[str]:
        """The names under which Homebrew may file the trust of `package`."""
        names = {f"{self.name}/{package}".lower()}
        if self.url:
            remote = self.url.removesuffix(".git").rstrip("/")
            names.add(f"{remote}/{package}".lower())
        return names

    def resolve(self, scope: Scope) -> Outcome:
        gate = CHECKS["homebrew"]
        if gate.test(scope) is not True:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{gate.name}: {gate.manual_step}"
            )
        tapped, trusted = self._state(scope)
        wanted = [
            (flag, kind, package)
            for flag, kind, packages in (
                ("--formula", "formulae", self.formulae),
                ("--cask", "casks", self.casks),
            )
            for package in packages
        ]
        total = f"tapped, {len(wanted)} trusted"
        if scope.facts.planned.get(("homebrew-tap", self.name.lower())):
            return scope.outcome(self, Status.OK, current=total, desired=total)
        missing = self.name.lower() not in tapped
        untrusted = [
            (flag, package)
            for flag, kind, package in wanted
            if not self._trust_names(package) & trusted.get(kind, set())
        ]
        if not missing and not untrusted:
            return scope.outcome(self, Status.OK, current=total, desired=total)
        scope.facts.planned["homebrew-tap", self.name.lower()] = True
        steps: list[Step] = []
        if missing:
            steps.append(
                Step(
                    (
                        "/usr/bin/env",
                        "HOMEBREW_NO_AUTO_UPDATE=1",
                        BREW,
                        "tap",
                        self.name,
                        *((self.url,) if self.url else ()),
                    ),
                    account=scope.run_as,
                    timeout=INSTALL_TIMEOUT,
                )
            )
        steps.extend(
            Step((BREW, "trust", flag, f"{self.name}/{package}"), account=scope.run_as)
            for flag, package in untrusted
        )
        current = (
            "absent"
            if missing
            else "untrusted: " + ", ".join(package for _, package in untrusted)
        )
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=total, steps=tuple(steps)
        )


@dataclass(frozen=True, kw_only=True)
class FormulaRecord(Record):
    """One Homebrew formula, installed by `brew`."""

    kind: ClassVar[str] = "formula"

    name: str
    """The name of the formula, like `meta-package-manager`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not re.fullmatch(r"[a-z0-9][a-z0-9@+._/-]*", self.name):
            msg = f"name {self.name!r} is not a formula name."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("formula", self.name)

    @property
    def id(self) -> str:
        return f"formula:{self.name}"

    def _installed(self, scope: Scope) -> set[str]:
        def read() -> set[str]:
            if not scope.facts.basics().get("homebrew"):
                return set()
            result = scope.target.run_batch([(BREW, "list", "--formula", "-1")])[0]
            return set(result.stdout.split()) if result.ok else set()

        return scope.facts.value(("formulae", scope.account), read)

    def _held(self, scope: Scope) -> bool:
        """Whether Homebrew holds the formula, by its name, an alias or its full name.

        `brew list --formula -1` names each keg after its formula, so it lists
        neither an alias, like `python`, nor a full name, like
        `orchard/tap/cider`. On macOS 27.3.1, with Homebrew 7.0.22, that list
        alone gave a record of `python` and one of `homebrew/core/jq` as absent
        at each run, while `brew list --formula` of each name exited with 0. So
        a name that the list lacks gets that second check.
        """
        if self.name in self._installed(scope):
            return True
        if not scope.facts.basics().get("homebrew"):
            return False
        return scope.target.run_batch([(BREW, "list", "--formula", self.name)])[0].ok

    def resolve(self, scope: Scope) -> Outcome:
        gate = CHECKS["homebrew"]
        if gate.test(scope) is not True:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{gate.name}: {gate.manual_step}"
            )
        if self._held(scope) or scope.facts.planned.get((
            "formula",
            self.name,
        )):
            return scope.outcome(
                self, Status.OK, current="installed", desired="installed"
            )
        scope.facts.planned[("formula", self.name)] = True
        # A package file of mpm that names the formula finds it installed.
        scope.facts.planned.setdefault(("package", "brew"), set()).add(self.name)
        if self.name in FORMULA_FACTS:
            planned_basic(scope, FORMULA_FACTS[self.name])
        step = Step(
            (BREW, "install", "--formula", self.name),
            account=scope.run_as,
            timeout=INSTALL_TIMEOUT,
        )
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="installed", steps=(step,)
        )
