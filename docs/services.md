# {octicon}`server` Services of macOS

The roles turn off each service that their [policy](roles.md#policy) does not keep. Each family says what it does, and what turning it off costs.

```{python:render}
from inframac.pages import role_legend

print(role_legend())
```

Some services stay off until an override turns them on. On macOS 27.2.1, the property lists of 31 daemons and 1 agent set `Disabled`, like those of `com.apple.smbd`, `com.apple.AEServer` and `com.apple.tftpd`. `launchd` runs such a service only after `launchctl enable` writes an override for it, as for `com.openssh.sshd` once Remote Login is on. A record that turns one off pins that state.

On macOS 27.3.1, the manual page of `launchctl` says that `launchctl load -w` writes an override that turns a service on, and `launchctl unload -w` one that turns it off. Earlier versions wrote the `Disabled` key of the property list instead. A report on macOS 10.12 turned Screen Sharing and the Apache web server off with a write of `Disabled` in their property lists, in `/System/Library/LaunchDaemons`. On macOS 27.3.1, that folder is on the sealed system volume, which macOS mounts read-only. A script of 2020 for macOS 10.15 turned services off with a rename of their property lists, in that folder and in `/System/Library/LaunchAgents`. It ran from recoveryOS, as macOS 10.15 mounts the system volume read-only. A report of 2023 says that such scripts no longer work on newer versions of macOS. A setup guide of 2019 keeps a service from starting at startup with an edit of its property list: it deletes the `SuccessfulExit` condition, and sets `RunAtLoad` and `KeepAlive` to false. The manual page of `launchd.plist` says that with `KeepAlive` false, only demand starts the service.

A setup script of 2024 replaced `launchctl load -w` with `launchctl load`, then `launchctl enable` with the path of the property list. On macOS 27.3.1, the manual page of `launchctl` gives `enable` and `disable` a service target, like `gui/501/com.apple.example`, not a path. `launchctl print` with the path of a property list printed `Unrecognized target specifier.` and exited with 64: no test ran `enable` with a path.

A dotfiles repository of 2026 stops [`com.apple.smbd`](services/com.apple.smbd.md) with `launchctl bootout`, and [`com.openssh.sshd`](services/com.openssh.sshd.md) with `launchctl unload` and no `-w`. On macOS 27.3.1, the manual page of `launchctl` says that the state of `disable` persists across restarts. It says nothing of the kind for `bootout`, and no test checked whether the two services load again at the next startup.

A report of 2022 says that `bootstrap` and `bootout` came with OS X 10.10, and that `load` and `unload` became deprecated then. `launchctl help` of macOS 27.3.1 gives `bootout` and `disable` as the recommended alternatives to `unload`. The service records use these two. Its manual page says that a legacy subcommand like `unload` acts on the `system` domain when root runs it. A report says that, on macOS 14.4.1, `launchctl unload -w /System/Library/LaunchDaemons/com.apple.newsyslog.plist` printed `` Try running `launchctl bootout` as root for richer errors. `` after `Unload failed: 5: Input/output error`. A report that names no version of macOS got the same error as root for the path of an agent, after `Warning: Expecting a LaunchDaemons path since the command was ran as root. Got LaunchAgents instead.` A report of 2022 that names no version of macOS got the same error without root for the path of a daemon, [`org.cups.cupsd`](services/org.cups.cupsd.md), after `Warning: Expecting a LaunchAgents path since the command was ran as user. Got LaunchDaemons instead.` A report says that, on macOS 15, `launchctl load` of a LaunchDaemon of `/Library/LaunchDaemons` printed `Load failed: 5: Input/output error`. Its hint named `bootstrap` in place of `bootout`. On macOS 27.3.1, `launchctl` carries these messages, with `was run as` in place of `was ran as`. A setup script of August 2018 dropped two steps after its first run, with a comment that SIP made them fail. They ran `launchctl unload` and `load` on the property lists of the firewall, [`com.apple.alf`](services/com.apple.alf.md) and [`com.apple.alf.useragent`](services/com.apple.alf.useragent.md), and `launchctl unload -w` on that of [`com.apple.SubmitDiagInfo`](services/com.apple.SubmitDiagInfo.md).

On macOS 27.3.1, the manual page of `launchctl` also lists `start` and `stop` among the legacy subcommands. It says that `start` is for debugging and testing, to start an on-demand server by hand, and that after `stop`, `launchd` may start an on-demand job again at once if one of its criteria is met. A report of 2020 that names no version of macOS got `Not privileged to start service.` when an app in the App Sandbox ran `launchctl start` for an agent of `/Library/LaunchAgents`. The same command worked from Terminal. It also worked from the app once the app left the sandbox and the property list moved to `~/Library/LaunchAgents`. On macOS 27.3.1, `launchctl` carries that message.

On macOS 27.3.1, the manual page of `launchctl` also says that `load` and `unload` take folders of property lists, and exit with 0 unless their usage is wrong. A report on macOS 10.9 says that `launchctl unload -w /System/Library/LaunchDaemons/ com.apple.InternetSharing.plist` made the system unload itself: the space after the folder makes the folder a path of its own. On macOS 27.3.1, `launchctl error {code}` prints the text of an error code, like `113: Could not find specified service` and `119: Service is disabled`. On the same version, `launchctl print` finds a service only by the exact case of its label. `launchctl print gui/501/com.apple.finder` printed `Bad request.`, then `Could not find service "com.apple.finder" in domain for user gui: 501`, and exited with 113, where `gui/501/com.apple.Finder` printed the agent of Finder.

`launchctl help unload` of macOS 27.3.1 lists the options `-w`, `-S` and `-D`. It does not list `-F`, which `launchctl help load` gives to load a service whatever its disabled state. A setup of 2022 and a dotfiles repository of 2023 pass `-F` to `unload`: see [`com.apple.OSDUIHelper`](services/com.apple.OSDUIHelper.md) and [`com.apple.WindowManager.agent`](services/com.apple.WindowManager.agent.md). On that version, `launchctl unload -F` on a missing file printed the same error as `launchctl unload` without `-F`, and exited with 0. An unknown option, like `-Z`, printed the usage, and `launchctl` exited with 64.

A setup guide of 2014 says that `launchctl` printed `Dubious ownership on file` for a property list of `~/Library/LaunchAgents`, and gives a fix: root as the owner of the file, with the mode 644. On macOS 27.3.1, `launchctl`, `launchd` and the shared cache do not carry that message. `launchctl error 122` prints `122: Path had bad ownership/permissions`, and `launchd` carries the log line `Caller specified a plist with bad ownership/permissions: path = %s, caller = %s[%d]`. A report of 2018 got `{path}: Path had bad ownership/permissions` from `launchctl load -w` on a link of `~/Library/LaunchAgents`, where `{path}` was the file that the link named. A tool of 2016 says to read `/var/log/system.log` when a property list fails to load. On a laptop under macOS 27.3.1, that file held no line of `launchd` in 4 hours, while `log show --predicate 'process == "launchd"'` printed 505 lines for the last 2 minutes. `launchctl help load` says that `-F` no longer ignores the ownership and permissions of the property list, as it did in earlier versions of `launchd`. A report of 2016 says that an agent cannot serve on port 80, as a port under 1024 needs root, and that the same property list works as a daemon of `/Library/LaunchDaemons` that root owns. A report of June 2026 that names no version of macOS says that a daemon of `/Library/LaunchDaemons` failed to load while its property list belonged to an account and to the group `staff`, with the mode 644. The other daemons of that folder belonged to `root:wheel`. A report on macOS 13.2.1 got `NSCocoaErrorDomain Code=513`, with `NSPOSIXErrorDomain Code=13 "Permission denied"`, when an app outside the App Sandbox wrote a property list to `/Library/LaunchAgents`. On macOS 27.3.1, that folder and `/Library/LaunchDaemons` belong to `root:wheel`, with the mode 755, so only root can write in them. The `sysctl` records, and the `file` records of the daemons of a server, write their property lists as `root:wheel`, with the mode 644.

A `launchd` manager of December 2026 says that, on macOS 27, `launchd` refuses a property list that every account can write, and that `launchctl` then prints only `Input/output error`. It says that `launchd` also refuses the property list of an agent when its owner is neither root nor the account of the agent, and a property list of `/Library` when its owner is not root. It loads a property list that its group can write. The same manager says that `launchd` refuses a property list with no `Label`, with neither `Program` nor `ProgramArguments`, or with a `Program` that is not a full path, and that `launchctl bootstrap` then exits with 5. It skips an empty property list, like the ones that the updater of Google leaves behind. No test checked these claims. On macOS 27.3.1, the shared cache of the system libraries carries the message `Invalid or missing Program/ProgramArguments`.

The same manager says that `launchd` reads a property list with `xpc_create_from_plist` of libxpc, which does not accept the same files as `plutil`. On macOS 27.3.1, that function refused an OpenStep property list, a `<true></true>` in place of `<true/>`, and a `<data>` value that was not base64, which `plutil -lint` accepted. It read an `<integer>` of `12abc` as 12, and kept a string that was not valid UTF-8, which `plutil -lint` refused. It read `<integer>1</integer>` as an integer, not as a boolean. The property list of [`com.apple.familycircled`](services/com.apple.familycircled.md) writes the attributes of its XML header with no quotes, like `<plist version=1.0>`. `plutil -lint` and `xpc_create_from_plist` accept it, and `launchctl print` showed the agent running. The `plistlib` module of Python refuses it with an `ExpatError`. The scan converts each property list with `plutil -convert xml1` before Python reads it, so it reads that file too.

On macOS 27.3.1, the manual page of `launchctl` says that `load` loads agents for the session type that `-S` names, `Aqua` by default. It also says that `launchd` loads an `Aqua` agent only after a GUI login, while a `Background` agent can load without one. A report that names no version of macOS says that an agent that `launchctl load -w` loads in an SSH session keeps running after the session closes.

On macOS 27.3.1, the `LimitLoadToSessionType` key of the agents of macOS names `Aqua` 139 times, `LoginWindow` 59 times, `Background` 38 times and `CryptexContainer` 9 times. That of 14 daemons names `System`, 5 of them only while a feature flag like `UserManagement/SystemSessionD1` is on. The manual page of `launchd.plist` says that the key applies only to agents. A `launchd` manager of December 2026 says that `launchd` also knows `StandardIO`, that it matches these names with their case, and that it never loads an agent whose session type it does not know. No test checked it.

A setup of November 2026 that names no version of macOS says that a program started over SSH runs in the `Background` session, and so does each program that it starts. None of them can reach the login keychain or `pinentry`, so a GPG signature and `docker login` fail. The setup starts that program at the GUI login instead, from an agent with `LimitLoadToSessionType` set to `Aqua` and with `RunAtLoad`, so that it runs in the `Aqua` session. A setup of 2021 unlocks the login keychain with `security -v unlock-keychain ~/Library/Keychains/login.keychain-db` before the commands of Docker over SSH, for dev containers. No test checked either setup.

On macOS 27.3.1, `launchctl help` lists `asuser`, which runs a program in the bootstrap context of an account, and `managername`, which prints the name of the current session of `launchd`, like `Aqua`. A setup of November 2026 that names no version of macOS says that a program that `sudo -u` starts keeps the bootstrap context of the account that started it. So Apple's `container` tool, run that way as a service account, reached the API server of that account, which refused it with `unauthorized request`. The setup runs `launchctl asuser {uid} sudo -u {account}` in its place, and says that `launchctl managername` then prints `Background`. No test checked it. The `container` and `app-extension` records also go through `launchctl asuser` for another account than the one of the connection, as `open` and `pluginkit` fail through `sudo -u` alone.

On macOS 27.3.1, `launchctl print gui/{uid}` shows a domain of the type `login`, with `loginwindow` as its creator and `Aqua` as its session. Its `handle` is the audit session ID of the session. `launchctl print login/{asid}` prints the same domain, but `launchctl help` does not list that target. The help lists `session/{asid}` instead, which `launchctl print` refused with `Unrecognized target specifier.` and the exit code 64. `launchctl print user/{uid}` shows the session `Background`, and the audit session ID of the `gui` domain on its `gui asid` line.

A report of 2026 that names no version of macOS says that `launchctl bootstrap` exits with 5, `Input/output error`, or with 17, `File exists`, when the agent is already loaded in the `gui` domain of the account. The new property list then takes effect at the next login. On macOS 27.3.1, a second `launchctl bootstrap` of `com.apple.Finder` in the `gui` domain, and of `com.apple.Kerberos.kdc` in the `system` domain, exited with 5, `Bootstrap failed: 5: Input/output error`, with SIP on, with SIP off and with `csrutil enable --without fs`. The binary of `launchctl` holds the hint `Try re-running the command as root for richer errors.` next to the text of that error. `ALREADY_LOADED` of `inframac/ops/remote_access.py` holds 5. A dotfiles repository of 2026 says that, on macOS 26.5, `bootstrap` of an agent that `launchctl disable` had turned off failed with the same error, and worked after `launchctl enable`. A setup of May 2026 that names no version of macOS says that `launchctl bootstrap` sometimes failed with `5: Input/output error` on a property list that was a symbolic link just pointed to a new file. It copies each property list into `~/Library/LaunchAgents` instead, with the mode 644. No test checked it.

A report of 2026 for macOS 15 and later says that `launchctl bootout` exits with 3, 36 or 113 for a service that does not run. A dotfiles repository of 2026 says that, on macOS 26.5, `launchctl bootout` with the path of the property list of an agent that was never loaded exited with 5 instead, `Boot-out failed: 5: Input/output error`, with the hint to run `launchctl bootout` as root. The service records name a service by its label, not by the path of its property list. On macOS 27.3.1, `launchctl error 36` prints `36: Operation now in progress`.

On a server under macOS 27.3.1, `launchctl bootout` of a test daemon that stopped 8 seconds after `SIGTERM` exited with 0 at once, while the daemon still ran. `launchctl print` then showed `state = SIGTERMed`, a second `bootout` exited with 0 too, and `bootstrap` failed with 5 until the daemon stopped. Once it had stopped, `bootout` exited with 3. With `--wait`, `bootout` exited with 0 after 8.3 seconds, once the daemon had stopped. A report of November 2026 says that `bootout` of an agent that had just run returned while `launchd` still had the agent loaded, and that on one Mac the agent stayed loaded until the next login. A `launchd` manager of December 2026 says that `bootstrap` can also exit with 37 in that time, which `launchctl error 37` of macOS 27.3.1 prints as `37: Operation already in progress`.

On macOS 27.3.1, `launchctl help bootout` gives the option `--wait`, which waits until a single service unloads, with the warning `this may block indefinitely`. A report of 2026 says that `launchctl` of macOS 15 does not know `--wait`: it reads the option as the target, and fails with `Unrecognized target specifier.`

On macOS 27.3.1, the manual page of `launchd.plist` says that `launchd` stops a job with `SIGTERM`, then with `SIGKILL` once the seconds of `ExitTimeOut` have passed. The system sets the default of that key. The page asks not to set 0, which waits forever and can stall the shutdown. With `EnableTransactions`, a job that holds no open XPC transaction gets `SIGKILL` at once. `EnablePressuredExit` implies `EnableTransactions`. It lets the system end the job under memory pressure while the job holds no transaction, and starts the job again when it exits or crashes while it holds one. By default, such a job ignores `SIGTERM`, and must handle the signal with a source of `dispatch(3)`. `launchd` ignores `EnablePressuredExit` for a job with `KeepAlive` at true. Of the 916 property lists of the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library`, 615 set `EnablePressuredExit` to true, and 647 set `EnableTransactions` to true. 19 set `ExitTimeOut`, from 1 second, like that of [`com.apple.familycircled`](services/com.apple.familycircled.md), to 240 seconds for [`com.apple.xsan`](services/com.apple.xsan.md).

On macOS 27.3.1, `launchd` carries the log line `Missing executable detected. Job: '%s' Executable: '%s'`. A report of 2026 that names no version of macOS says that `launchd` then ends the job with the exit code 78, which `launchctl print` shows as `last exit code = 78: EX_CONFIG`, and does not start the job again. The same report says that `launchctl kickstart` then hangs and does not start the job, and that a `bootout` and then a `bootstrap` start it once its program is in place. A report of 2026 says that, on macOS 26, `launchctl bootout` with the path of a property list failed with 5, `Input/output error`, for an agent whose registration was stale, like an agent loaded while its program was missing. A `bootout` of its label worked, the same report says. On macOS 27.3.1, `launchctl error 78` prints `78: Function not implemented`: that command reads 78 as an error code of the system, not as the exit code of a job.

A `launchd` manager of December 2026 says that, on macOS 27, each start of a job also fails with 78 when its program is a folder or is not executable, or when the `#!` line of its script names an interpreter that is missing or not executable. A script with the line endings of Windows fails the same way: the kernel looks for an interpreter whose name ends with a carriage return, like `/bin/sh` followed by that character. A `WorkingDirectory` that does not exist, or that starts with `~`, makes each start fail with 78 before the program runs, and `launchd` resolves a relative `WorkingDirectory` against `/`. The same manager says that macOS runs a script under `/bin/sh` when its interpreter is itself a script. It reads a last exit code of 78 with a `job state` line other than `exited` as a start that failed before the program ran. It reads a `last exit reason` of `OS_REASON_EXEC` or `OS_REASON_CODESIGNING` as a program that macOS stopped before it ran. No test checked these claims. On macOS 27.3.1, `launchd` carries the log line `xpcproxy could not exec: %d: %s`, and `/usr/libexec/xpcproxy` carries `Missing program` and `%s: could not exec: %s`.

The same manager says that, on macOS 27, a program with the `com.apple.quarantine` attribute does not start when the flags of the attribute, its first field, lack 0x40, which marks a program that the user approved. `launchctl print` then shows the job as running, with a process ID, and macOS can show a dialog that it did not open the program. With the flag 0x04, each start fails with 78. A script with the attribute runs. On macOS 27.3.1, `launchd` carries the log line `Plist has the com.apple.quarantine xattr set: %s`. The manager says that `launchd` refuses such a property list at login, and that `launchctl bootstrap` of it exits with 5. `ALREADY_LOADED` of `inframac/ops/remote_access.py` holds a report of the same refusal on macOS 27.0. No test checked these claims.

A report on macOS 26.5.2 found four agents of apps that were no longer installed. It says that `launchd` starts them again and again. One of them ran `/bin/bash`, with the path of the missing program in its `-c` string, so a check of the first item of `ProgramArguments` does not find that program missing.

On macOS 27.3.1, the property lists of two daemons set `_LimitLoadToBootMode`, a key that the manual page of `launchd.plist` does not document: [`com.apple.DumpPanicRecoveryOS`](services/com.apple.DumpPanicRecoveryOS.md) to `recoveryos` and `diagnostics`, and [`com.apple.postupgraded`](services/com.apple.postupgraded.md) to `post-upgrade`. After a normal startup, `launchctl print` finds neither in the `system` domain, and the program of the second, `/System/Installation/CDIS/postupgraded`, does not exist.

A setup of 2026 runs the program of each of its agents through `/bin/sh -c '/bin/wait4path {program} && exec {program}'`, to fix their start at login: the programs are on a volume that mounts at startup. On macOS 27.3.1, the manual page of `wait4path` says that it waits until the path exists, and checks again each time the mount table changes, with no time limit. No test checked it.

On macOS 27.3.1, the manual page of `launchd.plist` says that `ProgramArguments` maps to the second argument of `execvp(3)`. So `launchd` starts the program with no shell, and a `$HOME` in these strings stays as it is. A setup of 2018 runs each of its agents through `sh -c`, most with `$HOME` at the start of the path of their script, so that the shell expands it. The same manual page says that `Program` must be an absolute path, and it names no expansion of `~` in `Program`, `StandardOutPath`, `StandardErrorPath` or `WatchPaths`. A report of 2026 that names no version of macOS says that an agent with a `~` in the first three keys can fail to start, or write its logs elsewhere. A dotfiles repository of 2026 writes the home folder in full in `WatchPaths`, and says that `launchd` needs full paths: no test checked it. The manual page of `launchd.plist` also says that `launchd` creates the file of `StandardOutPath` when it does not exist. A setup engine of October 2026 says that `launchd` does not create a missing folder of that file: no test checked it. A `launchd` manager of December 2026 says the opposite for macOS 27: `launchd` creates the missing folders of the file. It opens the file before it starts the program, so each start fails with 78 when it cannot open the file, like when the path names a folder. It resolves a path of these keys that does not start with `/`, like one that starts with `~`, against `WorkingDirectory`, and creates a folder named `~` there. With no `WorkingDirectory`, it resolves the path against `/`, on the read-only system volume, and each start fails. No test checked these claims.

The manual page of `launchd.plist` also says that `EnableGlobbing` expands the strings of `ProgramArguments` with `glob(3)` first. A library of 2020 says that OS X 10.10 removed the support of that key. On macOS 27.3.1, the binary of `launchd` carries the name of the key, and no property list of macOS sets it. Neither `launchd` nor `xpcproxy` imports `glob` or `wordexp`. The manual page of `xpcproxy` says that it is the `exec(3)` trampoline that sets up the environment of an XPC service. No test checked the key.

On macOS 27.3.1, `launchctl print` shows `PATH => /usr/bin:/bin:/usr/sbin:/sbin` in the default environment of an agent, the `_PATH_STDPATH` of `paths.h`. The manual page of `launchd.plist` says that `launchd` looks for a relative first item of `ProgramArguments` in `_PATH_STDPATH`. So a script that an agent runs finds no program of `/opt/homebrew/bin` by its name, unless `EnvironmentVariables` or the script itself sets `PATH`. A dotfiles repository of 2026 says that `launchd` sets only `HOME`, `USER`, `SHELL` and `TMPDIR` for a job, and sets `PATH` and `LANG` in the script of each of its agents. On macOS 27.3.1, each process of an account whose parent was `launchd`, and whose environment `ps -E` showed, also had `LOGNAME`, `PATH`, `XPC_FLAGS` and `XPC_SERVICE_NAME`, and 2 of these 41 processes had `LANG`. The same repository says that a `~` or the bare name of a program in `ProgramArguments` makes the job end with `EX_CONFIG`, 78. No test checked a bare name of a program in `_PATH_STDPATH`, which the manual page says that `launchd` searches. A `launchd` manager of December 2026 says that, on macOS 27, each start fails with 78 when a bare name is in none of these four folders. It also says that a script whose `#!` line runs `/usr/bin/env` looks for its interpreter in the `PATH` of the job, and exits with 127 when it finds none. No test checked it.

On macOS 27.3.1, `lsof` showed `/` as the working folder of 525 of the 723 processes of an account whose parent was `launchd`. The 147 processes of sandboxed apps had the `Data` folder of their container, and the XPC services of WebKit their bundle. The manual page of `launchd.plist` names `WorkingDirectory`, which sets that folder, and no default. So a relative path in the script of an agent with no `WorkingDirectory` starts at `/`.

On macOS 27.3.1, the manual page of `launchd.plist` says that `Umask` sets the file mode creation mask of the job. It also sets the mode of the files of `StandardOutPath` and `StandardErrorPath` when `launchd` creates them. An integer gives the mask in decimal, as a property list cannot hold an integer in octal. A string with a leading 0 gives it in octal. On that version, 20 property lists of macOS set the key, all as integers, like 18 for [`com.apple.configd`](services/com.apple.configd.md), which is 022 in octal.

On macOS 27.3.1, `launchctl print` shows the `StandardOutPath` of a service on a `stdout path` line, and its `StandardErrorPath` on a `stderr path` line. It shows a line only for a key that the property list sets. The property list of [`com.apple.kernelmanagerd`](services/com.apple.kernelmanagerd.md) sets only `StandardErrorPath`, to `/dev/console`, and `launchctl print` shows only its `stderr path` line. A service that sets neither key, like [`com.apple.Finder`](services/com.apple.Finder.md), shows neither line. A `launchctl` wrapper of 2020 finds the log files of an agent from these two lines. Of the 916 property lists of the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library`, 7 set one of the two keys. Only that of [`com.apple.displaypolicyd`](services/com.apple.displaypolicyd.md) names a file, in `/var/log`. The 6 others name `/dev/console` or `/dev/null`, like that of [`com.openssh.sshd`](services/com.openssh.sshd.md).

On macOS 27.3.1, the manual page of `launchd.plist` says that `ProcessType` sets the resource limits of a job. With no value, or with `Standard`, the job gets light limits, which throttle its CPU and its I/O. `Background` limits a job so that it does not disrupt the person at the Mac, and `Interactive` gives it no limit, as for an app. `Adaptive` moves the job between `Background` and `Interactive` with the activity of its XPC connections. Of the 916 property lists of the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library`, 241 set `Adaptive`, 95 `Interactive`, 30 `Background` and 12 `Standard`. 46 set `App`, a value that the manual page does not name. 388 set `POSIXSpawnType`, a key that the page does not name either: most to `Adaptive` or `Interactive`, and that of [`com.apple.Finder`](services/com.apple.Finder.md) to `App`. A dotfiles repository of July 2026 says that `Background` runs the job and its children on the efficiency cores, about 3.5 times slower: no test checked it. The agent `inframac.clamdscan` of the `owner` account of a workstation, and the daemons `inframac.idle-logout` and `inframac.keyboard-light` of a server, set `Background`.

On macOS 27.3.1, the same manual page says that `Nice` applies a value of `nice(3)` to the job. It says that `LowPriorityIO` makes the kernel treat the file system I/O of the job as low priority, and that `LowPriorityBackgroundIO` does so only while the Darwin-background classification throttles the process. The manual page of `setpriority(2)` says that any process can put itself in a background state with `PRIO_DARWIN_PROCESS` and `PRIO_DARWIN_BG`. In that state, its scheduling priority is the lowest, and its disk I/O is throttled. So is the network I/O of each socket that it opens in that state. A backup tool of December 2026 says that with `ProcessType` at `Background`, or with `LowPriorityIO`, macOS throttles each call of its agent to an SMB share. It says that each file then takes 5 to 6 times longer to copy: no test checked it.

On macOS 27.3.1, the manual page of `launchd.plist` says that the process that `launchd` starts for a job must not fork and then exit, as `daemon(3)` does. When a job dies, `launchd` kills the other processes of its process group, unless `AbandonProcessGroup` is true. A setup of January 2026 that names no version of macOS started a server from the script of an agent with `nohup {program} &`, then the script exited: the server started, then died. Its fix runs the server in place of the script, with `exec`, and sets `KeepAlive` to true.

macOS 27.3.1 ships no `setsid` command, which starts a program in a session and a process group of its own. A dotfiles repository of October 2026 runs a script from a program that kills the process group of the script when the script ends. To start a job that outlives the script, it calls the `setsid` function of the POSIX module of Perl. The script exits only once the child has called that function: the repository says that the kill otherwise came first. In a test, `/usr/bin/perl` 5.34.1 of macOS 27.3.1 gave a forked child a new session and process group with that function. No test checked such a child under `launchd`.

On macOS 27.3.1, a registered service can remain in `launchctl print` with `state = not running` after its process exits, while the command exits 0. The top-level state line distinguishes it from nested `state = active` resource groups. A service record uses that line, so a disabled service that is registered but stopped is off. A change to off still boots out a registered service that does not run: while registered, a client can start it on demand.

A report of September 2026 that names no version of macOS says that `launchctl bootstrap`, `enable` and `kickstart` exit with 0 even when the program of an agent stops right after it starts. The report waits 3 seconds, then reads the `state` and `last exit code` lines of `launchctl print` to check that the agent runs. On macOS 27.3.1, `launchctl print gui/{uid}/com.apple.Finder` showed `state = running`, `runs = 1` and `last exit code = (never exited)`.

On a laptop under macOS 27.3.1, `launchctl print gui/{uid}` showed `(jt)` in place of the last exit status of 3 services, like [`com.apple.knowledgeconstructiond`](services/com.apple.knowledgeconstructiond.md). `launchctl print` of each one showed no `last exit code` line, but `last exit reason = JETSAM_REASON_MEMORY_PERPROCESSLIMIT`: jetsam had ended the process, as it ends a process that passes its memory limit. A service that a signal ended showed a line like `last terminating signal = Terminated: 15` in place of `last exit code`. The binary of `launchd` holds the log line `service state: %s`, followed by the words `not running`, `spawn scheduled`, `spawning`, `running`, `SIGTERMed`, `SIGKILLed`, `languishing` and `exited`.

On macOS 27.3.1, `launchctl list` printed the columns `PID`, `Status` and `Label`. It listed the services of the account that ran it, like [`com.apple.Finder`](services/com.apple.Finder.md), with a `-` in place of the PID of each service that did not run. The manual page says that `Status` holds the last exit status, or the negative number of the signal that stopped the service. The list held no daemon of the `system` domain, like [`com.apple.logd`](services/com.apple.logd.md), which `launchctl print system/com.apple.logd` showed to the same account. The manual page says that a legacy subcommand like `list` acts on the `system` domain when root runs it. It also says that the output of the legacy subcommands, chiefly `list`, should match that of earlier releases. The output of the newer ones, like `print`, follows no set format and can change with each release. The page says that this output is for people, and promises nothing to a program that parses it.

On macOS 27.3.1, `launchctl list {label}` printed one service of the account as a block between braces, with a `"key" = value;` line for each key, like `LimitLoadToSessionType`, `Label`, `OnDemand`, `LastExitStatus`, `PID` and `Program`. A demo of 2020 on macOS 10.15 shows the same format. The property list of the agent `inframac.clamdscan` sets no `Program`: `Program` held the first item of its `ProgramArguments`, and `launchctl print` listed `inferred program` among its properties. For a label that `launchctl list` does not find, like that of a daemon, it printed `Could not find service "{label}" in domain for port`, and exited with 113.

On macOS 27.3.1, `launchctl print` writes the properties of a service on one `properties` line, with `|` between the names of the properties that are true, like `app | system service | exponential throttling | tle system` for [`com.apple.Finder`](services/com.apple.Finder.md). A report of March 2023 on macOS 13.0.1 shows the same format for `com.apple.iCloudHelper`. Another report of that month, which names no version of macOS, shows a block in its place, with a line of 0 or 1 for each property.

That report also says that a service with `system service` at 1 comes from Apple, and that SIP keeps it from any change. On a laptop under macOS 27.3.1, `launchctl print` read 1004 services in the `system` domain and in the `user` and `gui` domains of one account. It gave `system service` to the 953 whose property list or XPC bundle is in `/System` or `/Library/Apple`, and to no other. The others included 7 drivers of DriverKit whose labels start with `com.apple.`. Three of the 953 have a label that does not start with `com.apple.`: [`com.vix.cron`](services/com.vix.cron.md), [`org.cups.cupsd`](services/org.cups.cupsd.md) and [`com.openssh.ssh-agent`](services/com.openssh.ssh-agent.md). While SIP is on, the service records block the change to off of a service whose label starts with `com.apple.`, unless the `RemovableServices` of `/System/Library/Sandbox/com.apple.xpc.launchd.rootless.plist` lists it. On macOS 27.3.1, that list holds `org.cups.cupsd`, but neither of the two other services.

```{todo}
On a test Mac with macOS 27.3 and SIP on, run `launchctl disable system/com.vix.cron` and `launchctl bootout system/com.vix.cron`, restart, then read `launchctl print-disabled system`. If `bootout` fails with `150: Operation not permitted while System Integrity Protection is engaged`, or the override is gone after the restart, extend the check of SIP in `inframac/ops/services.py`, which reads `MACOS_PREFIX`, to the services with the `system service` property. Run `launchctl enable system/com.vix.cron` at the end.
```

A dotfiles repository of December 2026 says that `launchctl kickstart -k` restarts an agent with the property list that `launchd` read when it loaded the agent. So after a change of that file, the repository runs `launchctl bootout`, then `launchctl bootstrap`. On macOS 27.3.1, the manual page of `launchctl` says that `kickstart` runs the service at once, and that `-k` first kills the instance that runs. It says nothing of the property list. No test checked it. On macOS 27.3.1, `launchctl kickstart gui/501/com.example.inframac-probe-absent`, a label of no property list, printed `Could not find service "com.example.inframac-probe-absent" in domain for user gui: 501`, and exited with 113. A `launchd` manager of 2026 runs `launchctl bootstrap` first, for an agent that is not loaded. On macOS 27.3.1, the manual page of `launchctl` says that `kill` sends a signal to a service only if the service runs. Another `launchd` manager, of April 2026, says that `launchctl kill` exits with an error when the service does not run: no test checked it. A `launchd` manager of December 2026 says that `kill` exits with 3 then, and with 113 for a service that is not loaded. It also says that `kickstart -k` returns only once the old instance has quit and the time of `ThrottleInterval` has passed. No test checked it.

A feature flag can keep a service off too. On macOS 27.2.1, the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library` hold 913 property lists. Of these, 12 set `Disabled` with a condition on a flag, `#IfFeatureFlagEnabled` or `#IfFeatureFlagDisabled`. macOS declares each flag in `/System/Library/FeatureFlags/Domain/`, and reads the overrides of `/Library/Preferences/FeatureFlags/Domain/` at startup, so an override acts after a restart. On a server with SIP off, overrides to false of `IntelligenceFlow/Campo` and `Tamale/DaemonEnabled` held across a restart and the update from macOS 27.2.1 to 27.3.1. In a new account with no override of its own, `launchd` then loaded neither `com.apple.campo` nor `com.apple.visualintelligenced`, and loaded `com.apple.Spotlight`. Where its override was on, the classic Spotlight panel opened with Command-Space. On macOS 27.3.1 with SIP on, these overrides held too: `launchd` loaded neither agent in a session, and Command-Space opened the same Spotlight panel as with SIP off. The `file` records of the `server` role in `inframac/data/records/apple-intelligence.toml` write these two overrides. A report says the same on a beta of macOS 27.2. The same report says that macOS refuses an override that holds `Enabled` beside `DevelopmentPhase`, the key that macOS gives each flag that it declares. The services that a flag keeps off on macOS 27.2.1:

```{container} wrap-code
[`com.apple.campo`](services/com.apple.campo.md)
: Off while `IntelligenceFlow/Campo` is off.

[`com.apple.filederivatived`](services/com.apple.filederivatived.md)
: Off while `FileDerivativeService/Daemon` is on.

[`com.apple.hybridsearchd`](services/com.apple.hybridsearchd.md)
: Off while `PlatformDaemons`, `ObservationIndexing` and `MailIndexing` of `GenerativeLearningPlatform` are all off.

[`com.apple.intelligenceflowd`](services/com.apple.intelligenceflowd.md)
: Off while `IntelligenceFlow/IntelligenceFlow` is on.

[`com.apple.MenuBarAgent`](services/com.apple.MenuBarAgent.md)
: Off while `MenuBar/MenuBarQFA` is off.

[`com.apple.metadata.mds.index.readonly`](services/com.apple.metadata.mds.index.readonly.md)
: Off while `Spotlight/ReadOnlyIndexDaemon` is off.

[`com.apple.security.cloudkeychainproxy3`](services/com.apple.security.cloudkeychainproxy3.md)
: Off while `Security/EnableSecureObjectSync` is off.

[`com.apple.security.keychain-circle-notification`](services/com.apple.security.keychain-circle-notification.md)
: Off while `Security/EnableSecureObjectSync` is off.

[`com.apple.Spotlight`](services/com.apple.Spotlight.md)
: Off while `IntelligenceFlow/Campo` is on.

[`com.apple.usbaudiod`](services/com.apple.usbaudiod.md)
: Off while `usbaudiod/useAUASD` is off.

[`com.apple.ValidUpdater`](services/com.apple.ValidUpdater.md)
: Off while `SwiftCRLite/EnableValidUpdater` is off.

[`com.apple.visualintelligenced`](services/com.apple.visualintelligenced.md)
: Off while `Tamale/DaemonEnabled` is off.
```

`launchd` also marks some services `force-enabled`, a property that `launchctl print` lists, and starts them whatever their override. On a server, [`com.apple.analyticsd`](services/com.apple.analyticsd.md) and [`com.apple.osanalytics.osanalyticshelper`](services/com.apple.osanalytics.osanalyticshelper.md) start at each startup with their override off, even with SIP off. After a restart, [`com.apple.diagnosticextensionsd`](services/com.apple.diagnosticextensionsd.md) ran in the session of an `admin` account with its override off, with SIP off. A report saw [`com.apple.ReportCrash`](services/com.apple.ReportCrash.md) run after a restart with its override off and SIP on, on a beta of macOS 27.2. On macOS 27.2.1, 15 services carry this property:

```{container} wrap-code
[`com.apple.analyticsd`](services/com.apple.analyticsd.md), [`com.apple.diagnosticextensionsd`](services/com.apple.diagnosticextensionsd.md), [`com.apple.DumpPanic`](services/com.apple.DumpPanic.md), [`com.apple.logd`](services/com.apple.logd.md), [`com.apple.logd_helper`](services/com.apple.logd_helper.md), [`com.apple.logd_reporter`](services/com.apple.logd_reporter.md), [`com.apple.mobile.obliteration`](services/com.apple.mobile.obliteration.md), [`com.apple.mobile.softwareupdated`](services/com.apple.mobile.softwareupdated.md), [`com.apple.mobileactivationd`](services/com.apple.mobileactivationd.md), [`com.apple.osanalytics.osanalyticshelper`](services/com.apple.osanalytics.osanalyticshelper.md), [`com.apple.ReportCrash`](services/com.apple.ReportCrash.md), [`com.apple.ReportCrash.Root`](services/com.apple.ReportCrash.Root.md), [`com.apple.symptomsd-diag`](services/com.apple.symptomsd-diag.md), [`com.apple.sysdiagnose`](services/com.apple.sysdiagnose.md) and [`com.apple.sysdiagnose_helper`](services/com.apple.sysdiagnose_helper.md).
```

On macOS 27.3.1, `launchctl print` also marks [`com.apple.pluginkit.pkd`](services/com.apple.pluginkit.pkd.md) `force-enabled`, in the `user` domain of an account. In `/System/Library/LaunchDaemons`, `com.apple.jetsamproperties.Mac.plist` sets the key `DisableAllowed` to false for these 16 services, and for one XPC service, `com.apple.ReportCrashService`. This property list holds no label, so it names no service. It holds the memory limits and the priorities of processes by kind, like `Daemon`, `App` or `XPCService`, and `launchctl print` names the kind of a service on its `jetsamproperties category` line. `launchctl dumpjpcategory` prints a list of services with the kind of each one, after a line with the path of that property list. On a laptop under macOS 27.3.1, it ran without root. It printed `daemon` for most daemons and agents of macOS, like [`com.apple.usernoted`](services/com.apple.usernoted.md), and `app` for the apps and for some agents and daemons, like [`com.apple.Finder`](services/com.apple.Finder.md). It also printed the kinds `xpcservice`, `system xpcservice`, `extension` and `DriverKit`.

On macOS 27.3.1, the manual page of `launchd` lists five folders of property lists. `/System/Library/LaunchDaemons` and `/System/Library/LaunchAgents` hold the daemons and the agents of Apple, `/Library/LaunchDaemons` and `/Library/LaunchAgents` those of the administrator, and `~/Library/LaunchAgents` the agents of one user. The same page says that a daemon serves the whole system, and that an agent runs for each user.

The catalog holds what a scan of macOS found: the label inside each property list of its `LaunchDaemons` and `LaunchAgents` folders. `launchctl` takes that label, which can differ from the name of the file. On macOS 27.2.1, 59 of the 925 property lists of these folders hold another label, and a command that names such a file acts on no service. Setup scripts name these files of macOS 27.2.1 in place of their labels:

```{container} wrap-code
`com.apple.avconferenced.plist`
: [`com.apple.videoconference.camera`](services/com.apple.videoconference.camera.md)

`com.apple.cloudpaird.plist`
: [`com.apple.BTServer.cloudpairing`](services/com.apple.BTServer.cloudpairing.md)

`com.apple.CloudSettingsSyncAgent.plist`
: [`com.apple.cloudsettingssyncagent`](services/com.apple.cloudsettingssyncagent.md)

`com.apple.CommCenter-osx.plist`
: [`com.apple.CommCenter`](services/com.apple.CommCenter.md)

`com.apple.findmymac.plist`
: [`com.apple.findmymacd`](services/com.apple.findmymacd.md)

`com.apple.iCloudUserNotifications.plist`
: [`com.apple.iCloudUserNotificationsd`](services/com.apple.iCloudUserNotificationsd.md)

`com.apple.imtransferagent.plist`
: [`com.apple.imcore.imtransferagent`](services/com.apple.imcore.imtransferagent.md)

`com.apple.macos.studentd.plist`
: [`com.apple.studentd`](services/com.apple.studentd.md)

`com.apple.Maps.pushdaemon.plist`
: [`com.apple.Maps.mapspushd`](services/com.apple.Maps.mapspushd.md)

`com.apple.networkserviceproxy-osx.plist`
: [`com.apple.networkserviceproxy`](services/com.apple.networkserviceproxy.md)

`com.apple.notificationcenterui.plist`
: [`com.apple.notificationcenterui.agent`](services/com.apple.notificationcenterui.agent.md)

`com.apple.rapportd-user.plist`
: [`com.apple.rapportd`](services/com.apple.rapportd.md)

`com.apple.sidecar-hid-relay.plist`
: [`com.apple.sidecar-display-agent`](services/com.apple.sidecar-display-agent.md)

`com.apple.SSInvitationAgent.plist`
: [`com.apple.ssinvitationagent`](services/com.apple.ssinvitationagent.md)
```

Setup scripts also name these files of macOS 27.3.1 in place of their labels:

```{container} wrap-code
`com.apple.alf.agent.plist`
: [`com.apple.alf`](services/com.apple.alf.md)

`com.apple.bluetoothuiservice.plist`
: [`com.apple.BluetoothUIService`](services/com.apple.BluetoothUIService.md)

`com.apple.dmd.agent.plist`
: [`com.apple.dmd`](services/com.apple.dmd.md)

`com.apple.mDNSResponder.plist`
: [`com.apple.mDNSResponder.reloaded`](services/com.apple.mDNSResponder.reloaded.md)

`com.apple.RemoteDesktop.plist`
: [`com.apple.RemoteDesktop.agent`](services/com.apple.RemoteDesktop.agent.md)

`com.apple.remotepairtool.plist`
: [`com.apple.RemotePairTool`](services/com.apple.RemotePairTool.md)

`com.apple.symptomsd-diag.plist` of `LaunchAgents`
: [`com.apple.symptomsd-diag.agent`](services/com.apple.symptomsd-diag.agent.md)
```

The scan also reads the `LaunchDaemons` and `LaunchAgents` folders of `/Library/Apple/System/Library`, outside the sealed system volume. On macOS 27.3.1, they hold 12 property lists, like those of XProtect, MRT and `usbmuxd`. Setup scripts look for the property lists of [`com.apple.MRTa`](services/com.apple.MRTa.md) and [`com.apple.MRTd`](services/com.apple.MRTd.md) in `/System/Library`, which holds neither.

Other labels have no property list: `launchd` runs each XPC service of a framework under its bundle ID, in the `user` domain of each account or in the `system` domain. On macOS 27.2.1, `launchctl print` gives the type `XPCService` for `com.apple.geod`, `com.apple.CloudPhotosConfiguration`, `com.apple.iCloudHelper` and `com.apple.siri.context.service` in the `user` domain, and for `com.apple.siri.acousticsignature` in the `system` domain. The catalog holds none of them. On macOS 27.3.1, it also gives that type to `com.apple.podcasts.PodcastContentService`, the `PodcastContentService.xpc` of the `PodcastServices` framework, in the `user` domain. On a laptop, it ran there while Podcasts was not open, beside the widget extension of Podcasts. A setup of October 2025 turns that label off in the `gui` domain, where `launchctl print` finds no such service.

On macOS 27.3.1, the `ServiceType` key of the `XPCService` dictionary, in the `Info.plist` of an XPC service, matched the domain where the service ran. The five services of the `user` domain above set `User`, and `com.apple.siri.acousticsignature` sets `System`. `com.apple.appkit.xpc.openAndSavePanelService` of AppKit sets `Application`, and ran in the `pid` domain of an app. `launchctl print pid/{pid}` lists the services of the domain of an app, without root for an app of the account. For Safari, it listed that service of AppKit and the services of WebKit. The `Info.plist` of `com.apple.WebKit.Networking` sets `_MultipleInstances` to true. Each process of WebKit ran under the label of its service with a UUID at the end, like `com.apple.WebKit.Networking.{uuid}`. `launchctl dumpstate` prints each domain in the format of `launchctl print`, the `pid` domains included. On a laptop, it printed 10.7 MB of text, without root.

On a laptop under macOS 27.3.1, `launchctl print` also listed 43 jobs of the type `Submitted`, in the `system` domain and in the `gui` domain of one account. A process submitted each one, and its `path` line names that process and its process ID in place of a path, like `(submitted by runningboardd.629)`. [`com.apple.runningboardd`](services/com.apple.runningboardd.md) submitted the job of each app that ran, under a label like `application.com.apple.Safari.{n}.{n}`. [`com.apple.kernelmanagerd`](services/com.apple.kernelmanagerd.md) submitted the drivers of DriverKit. [`com.apple.xpc.smd`](services/com.apple.xpc.smd.md) submitted the login items of apps, the updater of an app, and the system extensions of `/Library/SystemExtensions`, with the property `protected by submitter`. An app and the installer of an updater submitted the two other jobs.

On macOS 27.3.1, `launchd` also loads the 8 property lists of `/System/Library/LaunchAngels`, in the `gui` domain of each account, where `launchctl print` gives them the type `LaunchAngel`. Each one runs an app of `/System/Library/CoreServices`, like `ClockAngel.app` or `AuthorizationPromptService.app`. The scan reads only the `LaunchDaemons` and `LaunchAgents` folders, so the catalog holds none of them.

On a server under macOS 27.3.1, `com.apple.AccessibilityUIServer` was the only angel that ran after the login of a new account: `launchd` started it `because launch job demand`. `launchctl disable gui/{uid}/com.apple.AccessibilityUIServer` kept it from loading at the next login. `launchctl print` then found no such service in the `gui` domain, and `launchd` logged `failed lookup: name = com.apple.AccessibilityUIServer` with `requestor = universalaccess` and `error = 3: No such process`. So a record can turn an angel off.

```{todo}
Read the property lists of `/System/Library/LaunchAngels` in the scan.
```

Setup scripts also name labels that no scanned version, from 15.8.2 on, ships in a property list, and that `launchd` of macOS 27.2.1 knows neither in the `system` domain nor in the domains of an account. A record that names one of them would act on nothing:

```{container} wrap-code
`com.apple.AddressBook.ContactsAccountsService`, `com.apple.aiml.appleintelligenceserviced`, `com.apple.AirPlayReceiver`, `com.apple.ap.adservicesd`, `com.apple.CalendarAgent`, `com.apple.ContactsAgent`, `com.apple.coreduetd.knowledge-agent`, `com.apple.DiagnosticReportCleanup`, `com.apple.ftpd`, `com.apple.icloud.d`, `com.apple.icloud.fmfd`, `com.apple.icloud.helper`, `com.apple.icloud.presence`, `com.apple.icloud.search`, `com.apple.intelligenced`, `com.apple.iTunesHelper.launcher`, `com.apple.java.InstallOnDemand`, `com.apple.LiveLookup.agent`, `com.apple.mlruntime`, `com.apple.personalcontextd`, `com.apple.PrivacyIntelligence`, `com.apple.ReportCrash.Self`, `com.apple.ReportPanic`, `com.apple.SafariCloudHistoryPushAgent`, `com.apple.safaridavclient`, `com.apple.SafariPlugInUpdateNotifier`, `com.apple.sharekit.agent`, `com.apple.shortcuts.useractivity`, `com.apple.siri-distributed-evaluation`, `com.apple.siri.morphunassetsupdaterd`, `com.apple.softwareupdate_notify_agent`, `com.apple.spatialBrain`, `com.apple.telnetd`, `com.apple.TMHelperAgent.SetupOffer`, `com.apple.WeatherKit.service` and `com.apple.WiFiVelocityAgent`.
```

Setup scripts also name these labels, which no scanned version ships in a property list either. `launchd` of macOS 27.3.1 knows them neither in the `system` domain nor in the domains of an account:

```{container} wrap-code
`com.apple.amfid`, `com.apple.AppleFileServer`, `com.apple.AppleShareClientCore`, `com.apple.biokitaggdd`, `com.apple.blued`, `com.apple.bluetooth.cupsd`, `com.apple.bluetoothReporter`, `com.apple.BluetoothReporter`, `com.apple.cloudphotosd`, `com.apple.coreduetd.osx`, `com.apple.coreparsec.silhouette`, `com.apple.emond`, `com.apple.emond.aslmanager`, `com.apple.endpointsecurityd`, `com.apple.FileVault`, `com.apple.IMLoggingAgent`, `com.apple.launchservicesd`, `com.apple.managedconfiguration.teslad`, `com.apple.mrt`, `com.apple.powerlogd`, `com.apple.soagent`, `com.apple.SocialPushAgent`, `com.apple.speech.speechsynthesisd`, `com.apple.syspolicyd`, `com.apple.systemstatsd`, `com.apple.touristd` and `com.apple.WebKit.PluginAgent`.
```

Setup scripts also turn agents off in the `system` domain, where `launchd` does not run them. A setup of October 2025 does so, as root, for [`com.apple.chronod`](services/com.apple.chronod.md), [`com.apple.duetexpertd`](services/com.apple.duetexpertd.md) and [`com.apple.suggestd`](services/com.apple.suggestd.md), and its report found the last two still running. On macOS 27.3.1, `launchd` runs these three in the `gui` domain of each session, and `launchctl print system/com.apple.chronod` answers `Could not find service "com.apple.chronod" in domain for system`. A dotfiles repository of 2024 runs `sudo launchctl disable system/studentd`. On macOS 27.3.1, `launchctl print system/studentd` answers `Could not find service "studentd" in domain for system`, and the same error for `system/com.apple.studentd`: [`com.apple.studentd`](services/com.apple.studentd.md) is an agent, which `launchd` runs in the `gui` domain.

The tests of a setup engine of 2026 list what macOS 15 writes on its own, on a virtual Mac of build 24G720 with automatic login. They compared the home folder of the account and `/Library/Preferences` before and after a window of five minutes in which nobody used the Mac. They read new windows until one found no new path. About 115 paths changed, a few of them only while a test installed software or started a service:

- the containers of apps, daemons and app groups;
- the caches and logs of each service, where each run adds a log named for the minute that it starts;
- SQLite databases in WAL mode, whose `-wal` and `-shm` files change at each read;
- the keychain files of the account, which also change at each read;
- the folders of [`com.apple.biomesyncd`](services/com.apple.biomesyncd.md) and [`com.apple.triald`](services/com.apple.triald.md), and `~/Library/HTTPStorages`, where the URL session of each agent keeps its cookies and cache;
- in `~/Library/Preferences`, the global domain, which the daemons of the appearance, the locale and the keyboard write, and 52 domains of daemons and agents: see [`learn`](cli.md#commands);
- in `/Library/Preferences`, the domains of `loginwindow`, `softwareupdated`, `apsd`, `powerlogd` and the network extensions, and the `SystemConfiguration` folder of [`com.apple.configd`](services/com.apple.configd.md).

Nothing changed in `~/Library/LaunchAgents`. The same tests say that after a login, macOS writes in `~/Library` for about 30 seconds.

## What starts a service

The *Starts* fact of a service names the keys of its property list that make `launchd` start it. The [manual page of `launchd.plist`](https://keith.github.io/xcode-man-pages/launchd.plist.5.html) documents each key.

```{container} wrap-code
(start-at-load)=
[`at load`](#start-at-load)
: `RunAtLoad`: `launchd` starts the service once, when it loads its property list, at startup for a daemon and at login for an agent.

(start-kept-alive)=
[`kept alive`](#start-kept-alive)
: `KeepAlive`: `launchd` keeps the service running, or starts it again while a condition of the key holds. On macOS 27.3.1, the manual page says that the key also starts the service at load. With the `SuccessfulExit` condition at true, `launchd` starts the service again after an exit with the status 0, and at false, after an exit with another status. With the `Crashed` condition at true, `launchd` starts the service again after an exit on a signal of a crash, like `SIGILL` or `SIGSEGV`, and at false, after any other exit. With more than one condition, `launchd` starts the service again when any one of them holds. The `PathState` condition keeps the service running while a path exists, at true, or while it does not, at false. `OtherJobEnabled` keeps it running while one of the jobs that it names is loaded, whether that job runs or not. The page discourages both. On that version, 46 property lists of the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library` set `PathState`, like that of [`com.apple.alf`](services/com.apple.alf.md) with `/var/run/socketfilterfw.launchd`. Only that of [`com.apple.Kerberos.kdc`](services/com.apple.Kerberos.kdc.md) sets `OtherJobEnabled`, with [`com.apple.smbd`](services/com.apple.smbd.md), [`com.apple.screensharing`](services/com.apple.screensharing.md) and `com.apple.AppleFileServer`, which `launchctl print` did not find. With `AfterInitialDemand` at true, `launchd` checks the conditions other than `PathState` only after a first start for another reason, like demand or `RunAtLoad`. 8 property lists set it, like those of [`com.apple.Finder`](services/com.apple.Finder.md) and [`com.apple.Dock.agent`](services/com.apple.Dock.agent.md). The same page says that `ThrottleInterval` sets the shortest time between two starts of a service, 10 seconds by default. It also says that `launchd` no longer implements the `NetworkState` condition of the key. A setup script of 2023 uses that condition to keep a backup agent running while the network is up. On macOS 27.3.1, 21 property lists of macOS set only the `Crashed` condition, at true. Of those with no `RunAtLoad`, 6 had never run since the startup or the login: `launchctl print` showed `runs = 0` for [`com.apple.rpcbind`](services/com.apple.rpcbind.md) and [`com.apple.tracd`](services/com.apple.tracd.md), for example. So that condition alone does not start the service at load, as a `launchd` manager of December 2026 also says. That manager says that an empty dictionary in `KeepAlive` does nothing. On the same version, `launchd` carries the log line `Service only ran for %llu seconds. Pushing respawn out by %llu seconds.`

(start-every)=
[`every N s`](#start-every)
: `StartInterval`: `launchd` starts the service every N seconds. On macOS 27.3.1, the manual page says that `launchd` skips a start that falls while the Mac sleeps, or while the service still runs. A setup engine of October 2026, which names no version of macOS, says instead that `launchd` starts the service once at wake, for the starts that the Mac slept through: no test checked it. On macOS 27.3.1, `launchctl print` shows the key of [`com.apple.geoanalyticsd`](services/com.apple.geoanalyticsd.md) as `run interval = 432000 seconds`.

(start-on-a-schedule)=
[`on a schedule`](#start-on-a-schedule)
: `StartCalendarInterval`: `launchd` starts the service at the times of the key, as `cron` does. On macOS 27.3.1, the manual page says that each field that a dictionary of the key leaves out, like `Hour`, matches every value. So [`com.apple.newsyslog`](services/com.apple.newsyslog.md), whose dictionary holds only `Minute` at 30, starts at minute 30 of each hour. An array of dictionaries sets several times. `Weekday` takes 0 or 7 for Sunday, and a dictionary with both `Day` and `Weekday` starts the service when either one matches. The same page says that `launchd` starts the service at the next wake for the times that the Mac slept through, once for all of them, where `cron` skips them. A setup script of 2026 says that `launchd` skips the times that passed while the Mac was shut down: no test checked it. On macOS 27.3.1, `launchctl print` shows the key of `com.apple.newsyslog` as an event of the stream `com.apple.launchd.calendarinterval`, with [`com.apple.UserEventAgent-System`](services/com.apple.UserEventAgent-System.md) as its monitor. It shows how many times the service ran and its last exit code, but no time of its last start. The manual page names no key that wakes the Mac for a start. A `launchd` manager of 2026 writes the key `WakeSystem` for that. On macOS 27.3.1, the binary of `launchd` holds the names of keys as short as `Umask`, but not `WakeSystem`. Of the plugins of `UserEventAgent`, only `com.apple.cts` holds the name of the stream of these times. It holds `Minute` and `Weekday`, and not `WakeSystem`. No test checked whether the key wakes the Mac. `pmset` schedules a wake: see [`com.apple.powerd`](services/com.apple.powerd.md).

(start-on-a-path)=
[`on a path`](#start-on-a-path)
: `WatchPaths` or `QueueDirectories`: `launchd` starts the service when one of the paths changes, or while one of the folders holds a file. On macOS 27.3.1, the manual page warns against `WatchPaths`: `launchd` can miss a change, and the file can be in an inconsistent state when the service starts. On the same version, `launchctl print` shows the `WatchPaths` of [`com.apple.helpd`](services/com.apple.helpd.md) as the event `com.apple.launchd.WatchPaths` of the stream `com.apple.fsevents.matching`. The tests of a setup engine of 2026 say that on macOS 15, a service that watches `~/Library/Preferences` starts often, as the daemons of macOS write their own domains there while nobody uses the Mac. They also say that a write to `com.apple.dock` makes the Dock write the domain in turn. A tool of 2016 runs a script at each change of the network that way, with a file of the Wi-Fi settings: see [`com.apple.airportd`](services/com.apple.airportd.md). On macOS 27.3.1, the `WatchPaths` key of [`com.apple.xpc.otherbsd`](services/com.apple.xpc.otherbsd.md) holds `~/Library/LaunchAgents`, and the `QueueDirectories` key of [`com.apple.nsurlsessiond`](services/com.apple.nsurlsessiond.md) holds `~/Library/com.apple.nsurlsessiond`: `launchctl print` shows both paths with their `~`. A `launchd` manager of December 2026 says that `launchd` ignores a path of these keys that starts with neither `/` nor `~`, and that a change in a subfolder of a watched folder does not start the service. No test checked it.

(start-on-an-event)=
[`on an event`](#start-on-an-event)
: `LaunchEvents`: `launchd` starts the service on an event of another part of the system, like a device that appears in the I/O Registry. On macOS 27.3.1, 386 of the 916 property lists of the `LaunchDaemons` and `LaunchAgents` folders of `/System/Library` hold the key, with 62 event streams in all. The most frequent are `com.apple.notifyd.matching`, for a notification that `notify_post` posts, and `com.apple.xpc.activity`. The manual page `xpc_events(3)` of the Command Line Tools names only `com.apple.iokit.matching` and `com.apple.notifyd.matching` as supported streams. It says that a service must check in for its events with `xpc_set_event_stream_handler()` when it starts. Otherwise `launchd` can fail to give it the next events, or start it again each time it exits. A shell script cannot call that function, so a setup of 2018 starts its script from a small program that calls it, then runs the script. No test checked it. The same page requires `IOMatchLaunchStream` at true in each event of the I/O Registry stream, and gives `idVendor` and `idProduct` as integers in its example.

(start-on-demand)=
[`on demand`](#start-on-demand)
: `MachServices` or `Sockets`: `launchd` starts the service when a client connects to one of its Mach services or sockets.

(start-on-request)=
[`on request`](#start-on-request)
: None of these keys: the service starts only when a process asks `launchd` for it, as `launchctl kickstart` does.
```

The manual page of `launchd.plist` also names `StartOnMount`, which starts the service each time a file system mounts. On macOS 27.3.1, of the property lists that the scan reads, only that of [`com.apple.backupd-helper`](services/com.apple.backupd-helper.md) sets this key, to false. So no *Starts* fact names it.

The same manual page says that `OnDemand` at true does nothing, and at false acts as `KeepAlive` at true. It asks to remove the key. It also says that `launchd` no longer implements `TimeOut`, and no longer supports `LimitLoadToHosts` and `LimitLoadFromHosts`. On macOS 27.3.1, 4 property lists of macOS still set `OnDemand` to true, like that of [`com.apple.suhelperd`](services/com.apple.suhelperd.md), and 3 set `TimeOut`, like that of [`com.apple.auditd`](services/com.apple.auditd.md). A `launchd` manager of December 2026 says that, on macOS 27, `launchd` ignores a value of the wrong type: `<integer>1</integer>` in `RunAtLoad`, `StartOnMount`, `OnDemand` or `Disabled`, a `StartInterval` that is not a whole number above 0, and a `KeepAlive` that is neither a boolean nor a dictionary. No test checked it. On macOS 27.3.1, no property list of the `LaunchDaemons` and `LaunchAgents` folders of macOS has such a value.

On macOS 27.3.1, `launchctl blame {service-target}` prints why `launchd` started a service that runs, without root. Its manual page says that it prints only the most direct reason, like a timer that fired, and that its output is for debugging and profiling only. On a laptop, 565 services ran in the `system` domain and in the `gui` and `user` domains of one account, and `blame` gave a reason for each one. `ipc (mach)` came first, with 318 services, and almost all of those with a property list set `MachServices`. `xpc event` came next, with 134, and most of these set `LaunchEvents`. Each service of macOS that `speculative` named starts [`at load`](#start-at-load) or is [`kept alive`](#start-kept-alive), like [`com.apple.configd`](services/com.apple.configd.md). Each service of macOS that `semaphore` named sets a condition of `KeepAlive`, like `SuccessfulExit`. `launch job demand` named mostly the apps that the account had opened, whose labels start with `application.`, and 7 drivers of DriverKit. The other reasons were `event publisher`, like for [`com.apple.notifyd`](services/com.apple.notifyd.md), `system support`, `non-ipc demand` for [`com.apple.Finder`](services/com.apple.Finder.md), `ipc (socket)` for [`com.apple.logd`](services/com.apple.logd.md), and `inefficient` for [`com.apple.PerfPowerServices`](services/com.apple.PerfPowerServices.md).

## Default state of a service

The *macOS default* fact of a service says what the `Disabled` key of its property list sets, on the newest version of macOS scanned. An override can change that state on a Mac, and the `check` of a record reads the state that results.

```{container} wrap-code
(default-on)=
[`on`](#default-on)
: No `Disabled` key, or `false`: `launchd` loads the service, then starts it as its *Starts* fact says.

(default-off)=
[`off`](#default-off)
: `Disabled` is `true`: `launchd` runs the service only after an override turns it on.

(default-flag)=
[`set by a feature flag`](#default-flag)
: A condition on the feature flags that the fact names sets `Disabled`: the state of these flags on the Mac decides.
```

```{python:render}
from inframac.catalog import load_catalog
from inframac.engine.run import bundled_records
from inframac.pages import render_page

print(render_page(load_catalog(), bundled_records()))
```
