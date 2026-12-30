"""Privacy records: an access of Privacy & Security, granted by hand at the screen.

```{code-block} toml
[[privacy]]
service = "ScreenCapture"
client = "/usr/libexec/sshd-keygen-wrapper"
roles = ["server"]
```

macOS grants an access of System Settings > Privacy & Security, like Screen
Recording, only at the screen: SIP protects the TCC database, and no
configuration profile can allow Screen Recording. So the record grants
nothing. It reads the system TCC database as root, and stays blocked until
someone grants the access to `client`. For Terminal in the list of Developer
Tools, it first puts the app in the list, with its switch off: see
{data}`LIST_COMMANDS`. Opening the database needs full disk access, so the
record names the `full-disk-access` gate. With SIP off, root can write the
database: the open work of the design page says what such a write did on macOS
27.2.1.

`service` is the name of the TCC service without its `kTCCService` prefix, like
`ScreenCapture`, `Accessibility` or `SystemPolicyAllFiles`. `client` is the path
of a program or the bundle ID of an app, as the database lists it. The record
reads the services of the system database only, not those of an account, like
the camera. On macOS 27.3.1, the system database held rows of Full Disk Access,
`SystemPolicyAllFiles`. Its list says that it gives access to *data like Mail,
Messages, Safari, Home, Time Machine backups and certain administrative settings
for all users on this Mac*.

Each account can have a database of its own,
`~/Library/Application Support/com.apple.TCC/TCC.db`, whose path `tccd` of
macOS 27.3.1 still carries. A tool of 2015 for OS X 10.8 to 10.11 wrote the rows
of four services there, which the account could write itself: `AddressBook` for
Contacts, `Calendar`, `Reminders`, and `Ubiquity` for iCloud. Only root could
write Accessibility, in the system database. The tool says that a database
appears only once an app asks for one of its services. On macOS 27.3.1, `tccd`
still carries these five services, and the system database holds the
Accessibility rows. A TCC editor of 2026 for macOS 12 and later reads ten
services in the database of an account: `AddressBook`, `AppleEvents`,
`BluetoothAlways`, `Calendar`, `Camera`, `Microphone`, `Photos`, and the
services of the Desktop, Documents and Downloads folders, like
`SystemPolicyDesktopFolder`. On macOS 27.3.1, the system database held none of
these ten.

In the `access` table, that tool gave `client_type` 0 to the bundle ID of an
app, and 1 to the path of a program. On OS X 10.9 and 10.10, its row of type 0
for `/usr/libexec/sshd-keygen-wrapper` held the grant, but the Accessibility
list did not show the program. A report says that a row of type 1 showed
there. On OS X 10.8, a row held 5 values: `service`, `client`, `client_type`,
`allowed` and `prompt_count`. OS X 10.9 added `csreq`. OS X
10.11 added `policy_id`, with the `policies` and `active_policy` tables, and
moved the `version` of the `admin` table from 7 to 8. To deny an app, the tool
wrote `prompt_count` 1: macOS asked the person otherwise. On macOS 27.3.1, that
`version` is 37, and the `access` table has 19 columns, with `auth_value` in
place of `allowed` and no `prompt_count`. SQLite refuses a row of the 7 values
of OS X 10.11 there: `table access has 19 columns but 7 values were supplied`.
A row that names its columns needs a value in six of them only: `service`,
`client`, `client_type`, `auth_value`, `auth_reason` and `auth_version`. Each
of the other 13 has a default or takes NULL. Without `auth_version`, SQLite
refuses the row with `NOT NULL constraint failed: access.auth_version`.
The tool could also put a database in `Library/Application Support/com.apple.TCC`
of a `{language}.lproj` folder of `/System/Library/User Template`, so that each
new account starts with its grants: no test checked it.

On macOS 27.3.1, four columns key each row of the `access` table: `service`,
`client`, `client_type` and `indirect_object_identifier`. For Apple Events, the
last one names the app that receives the events of the client.
`indirect_object_identifier_type` gives its type, as `client_type` does. So one
row lets one app send events to one other app. A query of `tccd` for an access
to another app also reads the rows that hold `any` in that column. For the
other services, the column holds its default, `UNUSED`, as each of the 17 rows
of the system database did. A profile editor of 2026 reads an `auth_value` of 0
as a denied access, and 2 as an allowed one. The system database held only
these two values. Each of its rows held `auth_reason` 4 and `auth_version` 1,
but a `kTCCServicePostEvent` row held `auth_version` 2. The TCC editor writes
`auth_reason` 3 in each row that it changes. A row that it adds holds
`auth_version` 0, no `csreq`, and `UNUSED` in `indirect_object_identifier`,
even for Apple Events, where that value names no app. No test checked whether
`tccd` applies such a row.
A script of May 2021 says that macOS 11 put `auth_value` in place of `allowed`,
where 1 allowed an access and 0 denied it. On macOS 27.3.1, `last_modified`
holds by default the time at which the row was added, in seconds since 1970. The
script sets it to the current time when it changes a row.

The same script allows an access that the person denied, like the camera for an
app, in the database of the account at the screen, on macOS 10.14 to 11. It runs
as root, from a process with full disk access, like the agent of a device
management server, and starts `sqlite3` as that account with `launchctl asuser`
and `sudo -u`. It sets `auth_value` to 2 in the row of the app, or `allowed` to
1 before macOS 11. It changes only a denied row: an app that never asked for the
access has no row. When it cannot find the database, it takes that as a sign
that its process lacks full disk access.

On macOS 27.3.1, the database of an account is no longer at
`~/Library/Application Support/com.apple.TCC/TCC.db`, which the script reads: an
account in use had no file there. It sits in a `ProtectedSystem` folder instead,
at
`/private/var/containers/Data/ProtectedSystem/{UUID}/Data/Library/Application Support/com.apple.TCC/TCC.db`.
The `tccd` of the account holds it open, so `lsof` of that process names its
path. A test with SIP file protections off wrote `auth_value` 2 in a denied
camera row there, with `sqlite3`, as root. The app then read the camera as
allowed (`AVAuthorizationStatus` 3) at its next start, with no prompt. The
change held with no restart of `tccd`, and after a restart of it. So a write to
that file allows an account access, where SIP lets root write the file. The TCC
editor edits a copy of the database and puts it back with `cp`: this test wrote
the file in place, so it did not need the copy.

```{todo}
Let a `privacy` record allow an account access, like the camera, by a write of
`auth_value` 2 in the `ProtectedSystem` database of the account. It reads the
system database today. The write grants an access that macOS otherwise asks the
person for, so it is a choice for the owner, not a default. It needs SIP file
protections off, like the write of the system database.
```

That script lists 69 services from the strings of `tccd` of macOS 11, which sat
in the `Versions/A/Resources` folder of `TCC.framework`. On macOS 10.15 and
earlier, it read them from the binary of that framework. It says that macOS 11
added the three services of Bluetooth, `Calls`, `FaceID`, `KeyboardNetwork`,
`MSO` and 22 services of SensorKit, and dropped `kTCCServiceLocation`. On macOS
27.3.1, `tccd` sits in the `Support` folder of the framework. It carries each of
the 69 names but `kTCCServiceLocation`, which the shared cache still carries. On
that version, the link `TCC.framework/TCC` names a file that does not exist: the
shared cache holds that library.

An app shows in the list of a pane once it asks for the access itself. A report
says that, on macOS 15 and 26, an app that had Finder delete its files through
Apple Events never showed in the Full Disk Access list: TCC took Finder as the
client. Another report says that a check of metadata, like `isReadableFile`,
does not add the app to the list, where a read of a protected file does. A
setup tool of May 2026 that names no version of macOS says that a check with
`CGPreflightScreenCaptureAccess()` added its test program to the list of
Screen & System Audio Recording: no test checked it. A first-login app of 2026
says that from macOS 26, that list leaves out apps that might need it. The
person adds one with the + button at the bottom of the list. On a server under
macOS 27.3.1, a denied row of Accessibility, for the path of `AEServer`, did not
show in the list *System & App Protection Override*. TCC also ties a grant to
the code signature of the app: a report says that, on macOS 26.5.2, an app
signed again ad hoc lost its grants, and macOS asked again.

An app gives the text of each prompt in a key of its `Info.plist`. On macOS
27.3.1, `tccd` carries 41 such keys beside its services, like
`NSCameraUsageDescription` beside `kTCCServiceCamera` and the entitlement
`com.apple.security.device.camera` of the App Sandbox. `CoreLocationAgent`
carries the keys of Location Services, like
`NSLocationWhenInUseUsageDescription`, and `nehelper` carries
`NSLocalNetworkUsageDescription` and `NSBonjourServices`. None of the 41 keys
names Accessibility, Full Disk Access, Input Monitoring, `PostEvent` or Screen
Recording. A bundle inspector of September 2026 says that an app leaves no
trace of these accesses in its bundle, except the entitlement
`com.apple.developer.endpoint-security.client`, which it reads as a need for
Full Disk Access.

The same inspector says that the accesses of Face ID, Focus, HomeKit, Motion &
Fitness, Siri and tracking exist on iOS only. On macOS 27.3.1, `tccd` carries
their services and their keys, like `kTCCServiceFocusStatus` with
`NSFocusStatusUsageDescription`, `kTCCServiceMotion` with
`NSMotionUsageDescription`, and `kTCCServiceWillow` with
`NSHomeKitUsageDescription`. The string tables of the Privacy & Security pane
hold the labels `Focus`, `Home` and `Motion & Fitness`.

A menu bar app of October 2026, tested on macOS 26, runs with the hardened
runtime. It says that such an app needs the entitlement
`com.apple.security.automation.apple-events` to send Apple events. Without it,
macOS refused the events of the app to Finder and to System Events with the
error `-1743`, `Not authorized to send Apple events`, and showed no prompt. On
macOS 27.3.1, `tccd` carries that entitlement and
`NSAppleEventsUsageDescription`, the key that gives the text of that prompt.

A report of February 2022 on macOS 12 showed a prompt of Apple events at each login:
`"sh" wants access to control "finder." Allowing control will provide access to documents and data in "Finder", and to perform actions within that app.`
A script that ran as root at login ran `osascript` through `su -l` as the
account, to set the desktop picture through Finder. A privacy profile that
allowed `sh`, `bash`, `osascript`, WindowServer and the Dock did not stop the
prompt. The report read the attribution of the request with
`log stream --debug --predicate 'subsystem == "com.apple.TCC" AND eventMessage BEGINSWITH "AttributionChain"'`.

A setup script of 2022 for macOS 13.1 opens System Settings, and
`/opt/homebrew/bin` in Finder, then asks the person to drag two programs into
the Accessibility list, so that they hold the access before they start: no
test checked it. A report on macOS 15 and 26 drags a program onto the Full
Disk Access list in the same way, as it says that the file picker of the +
button can grey out a program that is not an app. The server tutorial picks
`/usr/libexec/sshd-keygen-wrapper` in the file picker of the Screen & System
Audio Recording list, with Shift-Command-G.

A setup script of August 2026 says that, on macOS 15.7.4, a standard account
cannot turn on an app in the Accessibility list, as the pane asks for the
password of an administrator. So a window manager that needs this access does
not work there. On macOS 27.3.1, `/System/Library/Security/authorization.plist`
gives the rule `authenticate-admin-nonshared` to the right
`com.apple.tcc.util.admin`, *For modification of TCC settings*. That rule asks
for the name and the password of a member of the `admin` group.

A report of 2026 says that TCC follows a symbolic link to its target, and keys
the grant of a program with no stable signature on the path of the target. A
program that each update puts at a new path, like the `Cellar` folder of
Homebrew, then loses its Input Monitoring at each update, and a link at a fixed
path does not keep it: the report copies the program to a fixed path. Another
report says that a program signed with a Developer ID certificate kept its
grants from one build to the next, as TCC then checks its designated
requirement, which names its identifier, its certificate and its team. A report
on macOS 26 says that, for a program signed ad hoc whose grants of Full Disk
Access and Accessibility no longer matched it, a switch off and on in the list
did not change the code requirement that TCC kept. A removal of the entry and a
new add of the program restored Full Disk Access. A report on macOS 15 and 26
says that an interpreter of Homebrew, like `python3` or `node`, loses its Full
Disk Access at each upgrade, which moves it to a new `Cellar` folder. It copies
the program to `~/.local/bin`, and gives the access to that copy.

On macOS 27.3.1, `codesign --display --requirements - {path}` prints the
designated requirement of a program after `designated =>`. Those of System
Events, Finder, SystemUIServer and Terminal take the form
`identifier "{bundle ID}" and anchor apple`. A profile editor of 2026 says that
the requirement of an app changes between the Mac App Store and a direct
download. On macOS 27.3.1, the requirements of 3 apps of the store and of 4 apps
with a Developer ID each accepted both: the certificate of the store, or a
Developer ID certificate of the team of the app.

A report says that, on macOS 26.5.2, a LaunchDaemon that an app installed got
`EPERM` when it opened the `~/.Trash` of an account, though it ran as root and
the app could open that folder. The `AssociatedBundleIdentifiers` key of its
property list named the app, and changed nothing. A report that names no
version of macOS says that an administrator password grants no access either.
After the password, Finder failed with error `-5000` to move protected files to
the Trash. An app could move the files of `~/Library/Cookies` only once it had
full disk access and had restarted. On a desktop under macOS 27.3.1,
`~/Library/Cookies` was empty: Safari kept its cookies in its container, in
`~/Library/Containers/com.apple.Safari/Data/Library/Cookies`, its history in
`~/Library/Safari/History.db`, and its top sites in `TopSites.plist` of that
folder, which held no `TopSites.db`. A report on macOS 15 and 26 says that
full disk access also guards `~/Library/Messages/chat.db`,
`~/Library/Calendars`, `~/Library/Suggestions/snippets.db` and
`~/Library/Cookies/Cookies.binarycookies`. On a laptop under macOS 27.3.1,
`chat.db` and `snippets.db` existed, and `~/Library/Cookies` was empty. There
was no `~/Library/Calendars`: Calendar kept its database, `Calendar.sqlitedb`,
in `~/Library/Group Containers/group.com.apple.calendar`.

A report on macOS 14, in a virtual machine, lists what a script met in
Terminal, which had no full disk access, when it edited each file of the home
folder with `find` and `sed -i`. `find` failed with `Operation not permitted`
on `~/.Trash` and on 33 folders of `~/Library`, like `Biome`, `Calendars`,
`Cookies`, `Mail`, `Messages`, `Metadata/CoreSpotlight`, `Safari`,
`Suggestions` and `Application Support/com.apple.TCC`. It failed the same way
on 5 folders of `~/Library/Caches`: `CloudKit`, `com.apple.HomeKit`,
`com.apple.homed`, `com.apple.containermanagerd` and
`com.apple.ap.adprivacyd`. It also failed on 21 folders of
`~/Library/Group Containers`, and on 7 folders of `~/Library/Containers`:
`com.apple.Home`, `com.apple.mail`, `com.apple.MobileSMS`, `com.apple.Notes`,
`com.apple.Safari`, `com.apple.stocks` and
`com.apple.CloudDocs.MobileDocumentsFileProvider`. `sed` failed with the same
error on three files of `~/Library/Preferences`, `com.apple.MobileSMS.plist`,
`com.apple.homed.plist` and `com.apple.homed.notbackedup.plist`, and on the
hidden `.com.apple.containermanagerd.metadata.plist` of 201 other containers,
each named `com.apple.*`. Meanwhile, macOS asked many times to give Terminal
an access.

A report on macOS 14 and 15 says that TCC shows no prompt for a LaunchDaemon:
only a profile of a device management server grants it an access without a
person. It also says that TCC takes the interpreter of a script as its
client, so a grant of full disk access to `/bin/zsh` covers each zsh script.
On macOS 27.3.1, the code requirement of `/bin/zsh` is
`identifier "com.apple.zsh" and anchor apple`. The same report says that a
LaunchDaemon reads `/Applications`, `~/.config` and the folders of the apps of
other vendors in `~/Library/Application Support` without the access, where
`~/Desktop`, `~/Documents`, `~/Downloads`, `~/Library/Safari`,
`~/Library/Mail`, iCloud Drive and removable volumes need it.

A report on macOS 15 and 26 says the same of Python, Node.js and Ruby, for the
scripts that `launchd` and `cron` start. It says that a grant to the file of
the script does nothing. Without the access, SQLite then fails to open
`~/Library/Safari/History.db` with `unable to open database file`, or the read
returns no rows. By the same report, a grant to `/usr/bin/python3` does not
reach the script either. It adds that a major update of macOS can reset the
grants. It also says that an applet that `osacompile` builds does not pass its
access on to the shell of its `do shell script`. A `launchd` tool of October
2026 that names no version of macOS says that `/usr/bin/python3` and the
`python3` of the Command Line Tools fail with `Operation not permitted` when
`launchd` starts them on a script of `~/Documents`, unless they have full disk
access. The reports of 2026 below say the reverse of a terminal app: TCC checks
the app that starts a command-line program. No test checked these claims.

On a laptop under macOS 27.3.1, `proc_pidpath` named the program of each
process that ran a Python script. For `/usr/bin/python3` and for the
`python3` 3.15.3 of Homebrew, it was the program
`Resources/Python.app/Contents/MacOS/Python` of their framework. The first
framework is that of the Command Line Tools, and the second is in
`/opt/homebrew/Cellar/python@3.15/3.15.3`. The `bin/python3.15` of Homebrew is
a launcher: it links the library of the framework by that path, then turns its
own process into that program with `posix_spawn`. A copy of the launcher at
another path ran the same program of the `Cellar` folder. The Python 3.13.18
that uv 0.14.0 manages is not a framework: its program was its own
`bin/python3.13`, also through the link of a virtual environment. That file is
in `~/.local/share/uv/python/cpython-3.13.18-macos-aarch64-none`, a folder
named after the patch version. No test checked which program TCC holds
responsible for such a script: the one that `launchd` starts, or the program
that it becomes.

A device management server grants a privacy access with a Privacy Preferences
Policy Control payload. The device management reference of macOS 27.3 says that
macOS 10.14 introduced the payload, and that it can deny Camera and Microphone,
but not allow them. For Input Monitoring
(`ListenEvent`) and Screen Recording (`ScreenCapture`), it can deny, or set
`AllowStandardUserToSetSystemService`. That value lets a standard account turn
the access on in its list, which asks for an administrator otherwise. A
first-login app of 2026 says that such an entry also puts the app in the list
at once. The list then shows *This setting has been configured by a profile.*,
to administrators too. On macOS 27.3.1, the strings of the pane hold that
sentence. No test installed such a profile. Each
entry names an app with `Identifier`, `IdentifierType` and `CodeRequirement`,
and takes `Allowed` or `Authorization`, never both. A profile toolkit of 2026
says that macOS 11 deprecates `Allowed` for `Authorization`. The reference does
not mark it so. `StaticCode` checks the requirement on the file, for a process
that invalidates its own dynamic signature. An entry of `AppleEvents` also
names the app that receives the events, with `AEReceiverIdentifier`,
`AEReceiverIdentifierType` and `AEReceiverCodeRequirement`. When two profiles
disagree, the denial wins. The reference says that only an MDM that the user
approved installs the payload, through its device channel: not through its user
channel, not in a user enrollment and not by hand. The payload has no service
for Location Services or Local Network. On macOS 27.3.1, `tccd` carries these
keys and the 24 services of the payload. A profile editor of 2026 for macOS 15
and later says that macOS ignores an entry with an empty or a wrong code
requirement. It also says that a profile cannot allow an unsigned app. A report
of July 2026 on macOS 26.5.1 shows a profile refused with
`the key 'CodeRequirement' has an invalid value.`, for an entry with an
`IdentifierType` of `path` and an empty code requirement, which named an
unsigned script. No test checked these claims.

The same editor says that macOS 26.2 deprecates the `Accessibility` key of the
payload, and that macOS 27.0 removes it, as the reference of macOS 26.2 said.
The reference of macOS 27.3 still lists the key, deprecated from macOS 27.0. So
are `Camera`, `Microphone`, `BluetoothAlways` and `SpeechRecognition`. When it
applies the key, macOS 27.0 shows a notification for each app, and lets the
person change the access. macOS 27.3 keeps the person from changing it. In its
place, the reference names the `Privacy` key of the declarative configuration
`com.apple.configuration.app.settings`, for a supervised Mac from macOS 27.0. A
profile toolkit of 2026 gives that key to macOS 26 or later: no test checked
it. That key only suggests the accesses: the app asks the person, who can
decline.

In the reference of macOS 27.3, the `PermissionDefaults` of that key name each
app on macOS by its bundle ID and its designated requirement in braces, like
`com.example.app {anchor apple generic}`. macOS applies the defaults only to an
app whose code signature matches. The keys are `Accessibility`, `Bluetooth`,
`Camera`, `Dictation`, `LocalNetwork`, `Location` and `Microphone`. Each takes
`None` or `Allow`, but `Location` takes `None`, `WhileUsing` or `Always`, and
macOS reads `WhileUsing` as `Always`. So the key denies nothing, and it has no
default for Full Disk Access, Screen Recording, Input Monitoring, Apple Events
or the folders. On macOS, the `Privacy` key applies in the user scope only, and
only apps built on AppKit support it. A profile toolkit of 2026 says that macOS
ignores it on the device channel. It also says that an app named with a wrong
requirement gets nothing, while the declaration still reports as valid. No test
checked these claims. Each app needs an `OrganizationJustification`, a text
that a prompt shows at the launch of the app. The prompt lists only the
accesses that the person did not see before: `Allow` sets them, and `Not Now`
leaves the usual prompts. The bundle inspector of September 2026 reads
`Dictation` as the Speech Recognition access.

The Privacy Preferences Policy Control payload also takes
`SystemPolicySysAdminFiles`. On macOS 27.3.1, `tccd` carries
`kTCCServiceSystemPolicySysAdminFiles`, and the strings of TCC give its prompt
as the name of the app, then
`would like to administer your computer. Administration can include modifying passwords, networking, and system settings.`
A deployment tool of December 2026 says that its creation of a local account
with `sysadminctl -addUser` opens this prompt, unless the payload allows that
service to the process that starts the tool. No test checked it.

A report says that the kernel refuses a write in
`~/Library/Caches/com.apple.containermanagerd`, `com.apple.ap.adprivacyd` and
`com.apple.Safari.SafeBrowsing` with `EPERM`, even to root with full disk
access, as these folders carry the `UF_DATAVAULT` flag. The report names no
version of macOS. On macOS 27.3.1, no file of these folders carried a flag, and
`access` allowed a write to each one for a process with full disk access.

On macOS 27.3.1, `stat` failed with `Operation not permitted` on three folders
of `/Library/Caches`, for a process with full disk access:
`com.apple.amsengagementd.classicdatavault`, `com.apple.aned` and
`com.apple.aneuserd`. A report says that a cleaner that deletes each item of
that folder as root fails on some of them.

A report that names no version of macOS says that a read of some folders of
`~/Library/Caches` brings up the prompt of Media & Apple Music or of Contacts:
`com.apple.Music`, `com.apple.AMPLibraryAgent`, `com.apple.AMPDevicesAgent`,
`com.apple.AppleMediaServices`, `com.apple.iTunesCloud`,
`com.apple.AppleMediaServicesUI`,
`com.apple.AppleMediaServicesUIDynamicService`, `com.apple.Contacts`,
`com.apple.AddressBook` and `com.apple.AddressBookSourceSync`. On a desktop
under macOS 27.3.1, that folder held the first five, with no flag and no access
control entry.

A report on macOS 27.0 says that `screencapture` fails with
`could not create image from rect` without Screen Recording, and that the
mouse and keyboard events that a program posts without Accessibility change
nothing, with no error. A report on macOS 27 says that App Management refuses
each change inside the bundle of a notarized app that ran once, even to root,
with `Operation not permitted` on each file, where a rename of the whole bundle
works. The same report says that macOS refuses each write to a bundle for about
half a second while it checks the first launch of that bundle.

Another report of 2026, which names no version of macOS, says that App
Management also refused the rename of a whole app bundle in `/Applications`, and
that `sudo mv` failed the same way: TCC charges a command that `sudo` runs to
the terminal that started it. The same report says that a grant of App
Management to the terminal acts only in a terminal process that starts after the
grant.

On macOS 27.3.1, `tccd` carries the key `NSAppBundlesUsageDescription` beside
`kTCCServiceSystemPolicyAppBundles`, the service of App Management, and beside
the URL of its list in System Settings, which ends in `Privacy_AppBundles`. A
setup app of July 2026 gives the text of its App Management prompt in that key
of its `Info.plist`. It says that the commands that it starts through
`osascript` and `sudo`, like an upgrade of an app by Homebrew, failed with
`Operation not permitted` on an app bundle in `/Applications`, until the person
allowed the app in the App Management list. No test checked these claims.

Other reports of 2026 say that TCC checks the app that starts a command-line
program, like a terminal, and not the program: each app that starts it needs
its own grant, on each Mac. Under `launchd`, TCC checks the program itself, and
a new build of it, like one from `cargo install`, needs the grants again. One
report says that an Accessibility grant to such an app applied only after a
restart of the app. Another says that the next run of the program saw the new
grant.

On macOS 27.3.1, the string tables of TCC hold a prompt for the service
`kTCCServiceSystemPolicyNetworkVolumes`, which ends with
`would like to access files on a network volume.` The string tables of the
Privacy & Security pane hold the labels `Files & Folders`, `Network Volumes`
and `Removable Volumes`. A backup tool of December 2026 says that its first
copy to an SMB share brings up that prompt for Python or for the terminal, and
that its scheduled runs can ask again. It says that after a refusal, each copy
fails until the person turns on Network Volumes in Files & Folders. No test
checked these claims.

A disk installer of December 2026 opens the device of an external drive from a
terminal app, which brings up the prompt for removable volumes once. It measured
on macOS 26.6.2 that after *Don't Allow*, the open fails with `EPERM`,
`Operation not permitted`. After *Allow*, it fails with `EACCES` for an account
that is not root, which `sudo` gets past. It says that after *Don't Allow*, root
cannot open the device either, and that macOS asks again only after
`tccutil reset SystemPolicyRemovableVolumes {bundle ID}`, which needs no
password. No test checked these claims.

A report of November 2026 says that TCC charges a tmux server that a terminal
app starts to that app. When the app is updated or replaced, the running server
can lose the Local Network access until it starts again. A server that a
`launchd` job of the account starts is charged to the tmux program, and the
programs in it use the grants of tmux. The same report says that a running
server kept its access when its program was replaced, and that a new server from
a rebuilt tmux, with another signing identifier, was refused with no prompt. To
bring up each prompt, it runs a command that changes nothing: `ls` of
`~/Desktop`, `~/Documents`, `~/Downloads` and `/Volumes/*` for the files and
folders, `ping -c1` of a local address for Local Network,
`AXIsProcessTrustedWithOptions` with `kAXTrustedCheckOptionPrompt` for
Accessibility, `CGRequestListenEventAccess()` for Input Monitoring,
`osascript -e 'tell application "System Events" to get name'` for Automation,
and `screencapture -x` for Screen Recording. It says that App Management has no
such command and asks at the first change of an app bundle, and that Full Disk
Access never asks. No test checked these claims.

A setup script of 2026 tells whether its app has Full Disk Access with a listing
of `~/.Trash` and `~/Library/Safari`, from a job of `launchd`. It says that
without the access, macOS refuses both folders with `EPERM` and shows no prompt,
while a read of `~/Downloads` shows a prompt, on which the job then waits. The
`Info.plist` of the app gives the text of that prompt in
`NSDownloadsFolderUsageDescription`. No test checked these claims.

A setup engine of 2026 says that on macOS 15, a listing of a container of the
App Sandbox that the account may not open fails with `EINTR`, an interrupted
call. Another folder that it may not open fails with `EPERM`. No test checked
it.

A report of 2026 says that, without Input Monitoring, `CGEvent.tapCreate` makes
an event tap with no error, and the tap gets no event. The same report says that
`CGPreflightListenEventAccess()` can return false after the grant. On macOS
27.3.1, `tccd` carries `kTCCServiceAudioCapture`, for the audio of the system: a
report of 2026 grants it in the Screen & System Audio Recording list, beside
`ScreenCapture`.

A setup script of July 2026 says that DisplayLink Manager, the driver of the
docks, adapters and monitors of DisplayLink, needs the Screen & System Audio
Recording access. The person grants it after a restart, which the caveats of
the `displaylink` cask 18 of Homebrew 7.0.22 also ask for. No test checked the
access.

A setup script of 2019 writes `/private/var/db/.AccessibilityAPIEnabled` as
root, then makes it read-only, to turn on the access for assistive devices. On
macOS 27.3.1, that file did not exist. The shared cache carries its name once,
beside strings of the migration from another Mac, like
`SystemMigrationGatherSpotlightInformation`: no test checked whether the file
changes anything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.facts import SQLITE, TCC_DATABASE
from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


ALLOWED: Final = "2"
"""The `auth_value` of an access that the TCC database allows."""

LIST_COMMANDS: Final = {
    ("DeveloperTool", "com.apple.Terminal"): (
        "/usr/sbin/spctl",
        "developer-mode",
        "enable-terminal",
    ),
}
"""The command that puts a client in the list of a service, with its switch off.

On a server under macOS 27.3.1, `spctl developer-mode enable-terminal` printed
`Terminal added as a developer tool. Enable in the Privacy & Security Settings.`
It added a row for `com.apple.Terminal` with an `auth_value` of 0, and the list
*Developer Tools* then showed `Terminal.app` with its switch off. Over SSH, with
no session at the screen, it worked as root, as an administrator and as `nobody`,
which is no administrator. A second run kept the row, and a run on an allowed row
kept it allowed.
"""

QUERY: Final = (
    SQLITE,
    "-readonly",
    TCC_DATABASE,
    "SELECT service, client, auth_value FROM access",
)
"""List each access of the system database, one `service|client|auth_value`
line each."""

SECURITY_PANE: Final = "x-apple.systempreferences:com.apple.preference.security"
"""The URL of System Settings > Privacy & Security.

On a laptop under macOS 27.3.1, `open` of this URL, a `?` and the anchor of a
list, run as the account at the screen, opened that list. The anchor
`Privacy_AllFiles` showed the row of Full Disk Access, but did not open its list.
"""

PANES: Final = {
    "Accessibility": ("System & App Protection Override", "Privacy_Accessibility"),
    "DeveloperTool": ("Developer Tools", "Privacy_DevTools"),
    "EndpointSecurityClient": ("Full Disk Access", "Privacy_AllFiles"),
    "ListenEvent": ("Input Monitoring", "Privacy_ListenEvent"),
    "ScreenCapture": ("Screen & System Audio Recording", "Privacy_ScreenCapture"),
    "SystemPolicyAllFiles": ("Full Disk Access", "Privacy_AllFiles"),
}
"""The list of System Settings > Privacy & Security that grants each service,
and the anchor of {data}`SECURITY_PANE` that opens it.

On a laptop under macOS 27.3.1, a program that held the Accessibility access
showed in the list *System & App Protection Override*, not in *Accessibility*.
"""

SERVICE_RE: Final = re.compile(r"^[A-Za-z]+$")


def parse_grants(output: str) -> dict[tuple[str, str], str]:
    """The `auth_value` of each access, by service and client.

    :param output: what `QUERY` prints, one `service|client|auth_value` line
        per access.
    """
    grants: dict[tuple[str, str], str] = {}
    for line in output.splitlines():
        head, separator, value = line.rpartition("|")
        service, middle, client = head.partition("|")
        if separator and middle:
            grants[service, client] = value.strip()
    return grants


@dataclass(frozen=True, kw_only=True)
class PrivacyRecord(Record):
    """An access of Privacy & Security, granted by hand at the screen."""

    kind: ClassVar[str] = "privacy"

    gates: tuple[str, ...] = ("full-disk-access",)

    service: str
    """The TCC service, without its `kTCCService` prefix, like `ScreenCapture`."""

    client: str
    """The path of the program, or the bundle ID of the app, that gets the
    access."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not SERVICE_RE.match(self.service):
            msg = f"service {self.service!r} must be a name like 'ScreenCapture'."
            raise ValueError(msg)
        if not self.client:
            msg = "client needs a path or a bundle ID."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("privacy", self.service, self.client)

    @property
    def id(self) -> str:
        return f"privacy:{self.service}:{self.client}"

    def resolve(self, scope: Scope) -> Outcome:
        result = scope.facts.value(("tcc",), lambda: scope.target.run(QUERY, root=True))
        if not result.ok:
            return scope.outcome(
                self,
                Status.ERROR,
                note=f"sqlite3 could not read {TCC_DATABASE}: {result.stderr.strip()}",
            )
        value = parse_grants(result.stdout).get((
            f"kTCCService{self.service}",
            self.client,
        ))
        if value == ALLOWED:
            return scope.outcome(self, Status.OK, current="allowed", desired="allowed")
        pane, anchor = PANES.get(self.service, (f"the list of {self.service}", ""))
        place = f"System Settings > Privacy & Security > {pane}"
        command = LIST_COMMANDS.get((self.service, self.client))
        note = (
            f"At the screen, turn on {self.client} under {place}."
            if command
            else f"At the screen, add {self.client} under {place}, and turn it on."
        )
        if anchor:
            note += (
                " In the session at the screen,"
                f" open '{SECURITY_PANE}?{anchor}' shows it."
            )
        if command and value is None:
            return scope.outcome(
                self,
                Status.CHANGE,
                current="absent",
                desired="allowed",
                note=note,
                steps=(Step(command),),
            )
        return scope.outcome(
            self,
            Status.BLOCKED,
            current="absent" if value is None else "not allowed",
            desired="allowed",
            note=note,
        )
