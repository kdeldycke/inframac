# {octicon}`people` Roles

A role names how a machine or an account is used. Each record names the roles that apply it, and the policy below decides how far each role goes.

## Policy

inframac turns off everything that a role does not need, on every machine and every account but the `owner` account of a `desktop`.

A server, a CI machine, an `admin` account and a `guest` account serve other work, like a language model, a build, or a session now and then. There, a service or a feature that nobody uses takes memory and CPU from that work. A breakage there also shows fast, and stops no daily work. So their records turn off as much as they can, and each breakage leads to the next change:

1. Something stops working on a server, or in an `admin` or `guest` session.
2. The root cause names the item that a record turned off.
3. That item goes back on, in the records, with the reason in a comment.

The Spotlight panel went through this loop. The `server` role turned off `com.apple.campo`, and Command-Space then opened nothing: on macOS 27.2.1, that service draws the panel. Spotlight now goes off whole where the policy applies: the index, the panel, and the two services that the panel retries at full CPU while it runs without them.

The `owner` account of a `desktop` is the opposite. A feature that a record breaks there frustrates its person every day, and costs more than the memory that it frees. So the records keep the defaults of macOS for that account, and change a setting only for a reason of their own, like a preference or a rule of security.

No role turns off these:

| What                              | Like                                                                                                                                                                |
| :-------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| What the role exists for          | Remote access, the updates by hand, the FileVault unlock, the builds of CI and the work of a server. A server out of reach gives no feedback.                       |
| What a root-cause search reads    | The system log, the crash, hang and panic reports, and `sysdiagnose`.                                                                                               |
| What fails without a visible sign | The charge limit of a laptop, the backups of Time Machine, the time zone data, the spelling checker, the alerts of the system and the sign that an app controls it. |

With SIP on, `launchd` starts most services of macOS whatever their override, and their records report ✋ blocked: see [SIP on or off](tutorials/server.md#sip-on-or-off). On a Mac that keeps SIP on, like most desktops, the `admin` and `guest` accounts then keep most of their services, and still get the settings.

## Inheritance

Machine roles apply once per machine, and account roles once per account. A role brings the roles that it includes: `desktop` and `server` include `base`, `workstation` includes `desktop`, and `ci` includes `server`. So a `workstation` is a `desktop`, and each rule about a desktop holds for it.

```mermaid
flowchart LR
    subgraph machine["Machine roles"]
        ci["🏗️ <b>ci</b><br/>builds and tests"]
        server["🗄️ <b>server</b><br/>serves the network"]
        workstation["🧰 <b>workstation</b><br/>the full set of apps"]
        desktop["🖥️ <b>desktop</b><br/>used every day"]
        base["🧱 <b>base</b><br/>every Mac"]
        ci -->|includes| server
        server -->|includes| base
        workstation -->|includes| desktop
        desktop -->|includes| base
    end
    subgraph account["Account roles"]
        owner["👤 <b>owner</b><br/>the everyday user"]
        admin["🔑 <b>admin</b><br/>administration"]
        guest["🧳 <b>guest</b><br/>now and then"]
    end
    machine ~~~ account
```

A record names machine roles, account roles, or both. A record of machine roles alone applies once per machine. A record of account roles alone applies to each account of those roles, on any machine. A record that names both applies to those accounts on those machines only, like the Dock of the `admin` account on a `server`.

The policy of each pair of roles:

| Policy for           | `desktop` or `workstation` machine | `server` machine       | `ci` machine           |
| :------------------- | :--------------------------------- | :--------------------- | :--------------------- |
| The machine          | Keeps the defaults                 | Turns off the unused   | Turns off the unused   |
| Each `owner` account | Keeps the defaults                 | Use `admin` or `guest` | Use `admin` or `guest` |
| Each `admin` account | Turns off the unused               | Turns off the unused   | Turns off the unused   |
| Each `guest` account | Turns off the unused               | Turns off the unused   | Turns off the unused   |

## Machine roles

### 🧱 `base`

Every Mac gets `base`, through `desktop` or `server`: the names of the machine, the security settings, the opt-outs of analytics, a charge limit of 80% with optimized battery charging, High Power Mode on the charger and Automatic on battery, the Command Line Tools, Homebrew and the base packages. Since each `desktop` includes it, its records keep to what an everyday Mac accepts.

### 🖥️ `desktop`

The Mac that its owner uses every day, with one person at its screen. It keeps the automatic updates and every service of macOS, and sets the preferences of the `owner` account. It installs Helium, from the `desktop.toml` package file. See [Set up a single-user Mac](tutorials/desktop.md).

### 🧰 `workstation`

A `desktop` with the full set of apps and tools. On top of Helium, it installs the `workstation.toml` package file: security tools like LuLu and BlockBlock, apps like Amethyst, Stats and LibreOffice, command-line tools, and developer tools like Visual Studio Code, Fork and Claude Code. The records that set up these apps name `workstation`, so a bare `desktop` gets none of them.

### 🗄️ `server`

A Mac that serves the network, headless: a Mac mini, a Mac Studio, or a MacBook on its charger, that other machines reach over SSH. It turns off Spotlight, the daemons that its work does not need, Wi-Fi, sleep and the automatic updates, apart from the Background Security Improvements. It keeps remote access and the updates by hand. See [Set up a server](tutorials/server.md).

### 🏗️ `ci`

A Mac that runs the builds and the tests of other projects. It includes `server`, and no record names `ci` yet. See [Set up a CI machine](tutorials/ci.md).

## Account roles

### 👤 `owner`

The person who uses a `desktop` every day, whatever the privileges of the account. A single-user laptop gives its only account this role. Its records set the preferences of its apps, and keep every service of macOS. Give `owner` to the accounts of a `desktop` only, and pick `admin` or `guest` on other machines.

### 🔑 `admin`

An account kept to administer the machine: the account that the controller connects as on a server, or the administrator of a desktop whose owner runs as a standard account. Its records turn off the services of its sessions, Spotlight and Command-Space included, its widgets, animations and transparency, and give it borders on its buttons and a black wallpaper. On a server, its Dock holds the tools of an administrator.

### 🧳 `guest`

A standard account, for a person who logs in now and then, at the screen or through Screen Sharing. It gets the same records as `admin` to turn things off, apart from App Nap on a server. On a server, its Dock holds System Settings alone, it opens its apps from Finder > Applications, and it cannot unlock FileVault at startup.

## What each role gets

Each row names a feature, and ✔️ marks each role whose records give it. A role also gets the marks of the roles that it includes:

```{python:render}
:mirror:
from click_extra import CornerHeader, TableFormat, render_table
from inframac.engine.run import bundled_records, bundled_roles
from inframac.pages import load_features, role_feature_rows

roles = bundled_roles()
print(
    render_table(
        role_feature_rows(roles, bundled_records(), load_features()),
        headers=[
            CornerHeader("Feature", "Role"),
            *(f"[{roles.emojis[role]}](#{role})" for role in roles.axes),
        ],
        table_format=TableFormat.GITHUB,
        colalign=("left", *("center" for _ in roles.axes)),
    )
)
```

<!-- mirror -->

| ↓ Feature \\ Role →                                                | [🧱](#base) | [🖥️](#desktop) | [🧰](#workstation) | [🗄️](#server) | [🏗️](#ci) | [👤](#owner) | [🔑](#admin) | [🧳](#guest) |
| :----------------------------------------------------------------- | :---------: | :------------: | :----------------: | :-----------: | :-------: | :----------: | :----------: | :----------: |
| **Apps**                                                           |             |                |                    |               |           |              |              |              |
| Homebrew, mpm and the Command Line Tools                           |     ✔️      |       ✔️       |         ✔️         |      ✔️       |    ✔️     |              |              |              |
| The apps of a desktop, from its package list                       |             |       ✔️       |         ✔️         |               |           |              |              |              |
| The apps and tools of a workstation, from its package list         |             |                |         ✔️         |               |           |              |              |              |
| Login items of the owner's apps                                    |             |                |                    |               |           |      ✔️      |              |              |
| Helium with its content blockers                                   |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Dock of the tools of an administrator, on a server                 |             |                |                    |               |           |              |      ✔️      |              |
| Dock with System Settings alone, on a server                       |             |                |                    |               |           |              |              |      ✔️      |
| Safari opens the landing page of the server                        |             |                |                    |               |           |              |      ✔️      |      ✔️      |
| **Privacy**                                                        |             |                |                    |               |           |              |              |              |
| Crash reports and Mac Analytics off                                |     ✔️      |       ✔️       |         ✔️         |      ✔️       |    ✔️     |              |              |              |
| Siri and its data sharing off                                      |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Personalized ads off                                               |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Apple Intelligence off, by a profile                               |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| Global Privacy Control in Safari, and no Private Click Measurement |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Mail hides the IP address from senders                             |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| **Security**                                                       |             |                |                    |               |           |              |              |              |
| Settings panes locked to administrators                            |     ✔️      |       ✔️       |         ✔️         |      ✔️       |    ✔️     |              |              |              |
| Touch ID for sudo                                                  |             |                |         ✔️         |               |           |              |              |              |
| SSH with keys only                                                 |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| SSH keys from the machine file                                     |             |                |                    |               |           |              |              |      ✔️      |
| No FileVault unlock at startup                                     |             |                |                    |               |           |              |              |      ✔️      |
| Screen locked after a few idle minutes                             |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| AirPlay receiver and Bluetooth sharing off                         |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| AirDrop off                                                        |             |                |                    |               |           |              |      ✔️      |      ✔️      |
| SMB 1 and NetBIOS off in the SMB client                            |     ✔️      |       ✔️       |         ✔️         |      ✔️       |    ✔️     |              |              |              |
| Bonjour advertising off                                            |             |       ✔️       |         ✔️         |               |           |              |              |              |
| **Interface**                                                      |             |                |                    |               |           |              |              |              |
| Animations, motion and transparency off                            |             |                |                    |               |           |              |      ✔️      |      ✔️      |
| Borders on buttons                                                 |             |                |                    |               |           |              |      ✔️      |              |
| Black wallpaper                                                    |             |                |                    |               |           |              |      ✔️      |      ✔️      |
| Aerial as the wallpaper and the screen saver                       |             |                |                    |               |           |      ✔️      |              |              |
| Fast key repeat, no press-and-hold                                 |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Hidden files shown                                                 |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Trash emptied after 30 days                                        |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| Caches of browsers and crash reports deleted after 30 days         |             |                |                    |               |           |      ✔️      |      ✔️      |      ✔️      |
| **Services**                                                       |             |                |                    |               |           |              |              |              |
| Background services of macOS off                                   |             |                |                    |      ✔️       |    ✔️     |              |      ✔️      |      ✔️      |
| Spotlight index off                                                |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| **Remote access**                                                  |             |                |                    |               |           |              |              |              |
| Remote Login and Screen Sharing on                                 |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| Remote Login and Screen Sharing off                                |             |                |         ✔️         |               |           |              |              |              |
| Tailscale, logged in to the tailnet                                |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| Status pages in the favorites of Safari                            |             |                |                    |               |           |              |      ✔️      |              |
| Idle sessions logged out after 2 hours                             |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| **Updates and power**                                              |             |                |                    |               |           |              |              |              |
| Updates installed by themselves                                    |             |       ✔️       |         ✔️         |               |           |              |              |              |
| Updates installed by `inframac update` alone                       |             |                |                    |      ✔️       |    ✔️     |              |              |              |
| High Power Mode on the charger, and a charge limit                 |     ✔️      |       ✔️       |         ✔️         |      ✔️       |    ✔️     |              |              |              |

<!-- mirror-end -->

The [services page](services.md) names, for each service, the roles that turn it off. The [records page](records.md) lists the records of each file, with their notes.
