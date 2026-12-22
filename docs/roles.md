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

| What                              | Like                                                                                                                                          |
| :-------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------- |
| What the role exists for          | Remote access, the updates by hand, the FileVault unlock, the builds of CI and the work of a server. A server out of reach gives no feedback. |
| What a root-cause search reads    | The system log, the crash, hang and panic reports, and `sysdiagnose`.                                                                         |
| What fails without a visible sign | The charge limit of a laptop, the backups of Time Machine, the time zone data and the alerts of the system.                                   |

With SIP on, `launchd` starts the services of macOS whatever their override, and their records report ✋ blocked: see [SIP on or off](tutorials/server.md#sip-on-or-off). On a Mac that keeps SIP on, like most desktops, the `admin` and `guest` accounts then keep their services and get the settings alone.

## Inheritance

Machine roles apply once per machine, and account roles once per account. A role brings the roles that it includes: `desktop` and `server` include `base`, and `ci` includes `server`.

```mermaid
flowchart LR
    subgraph machine["Machine roles"]
        ci["🏗️ <b>ci</b><br/>builds and tests"]
        server["🗄️ <b>server</b><br/>serves the network"]
        desktop["🖥️ <b>desktop</b><br/>used every day"]
        base["🧱 <b>base</b><br/>every Mac"]
        ci -->|includes| server
        server -->|includes| base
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

| Policy for           | `desktop` machine    | `server` machine       | `ci` machine           |
| :------------------- | :------------------- | :--------------------- | :--------------------- |
| The machine          | Keeps the defaults   | Turns off the unused   | Turns off the unused   |
| Each `owner` account | Keeps the defaults   | Use `admin` or `guest` | Use `admin` or `guest` |
| Each `admin` account | Turns off the unused | Turns off the unused   | Turns off the unused   |
| Each `guest` account | Turns off the unused | Turns off the unused   | Turns off the unused   |

## Machine roles

### 🧱 `base`

Every Mac gets `base`, through `desktop` or `server`: the names of the machine, the security settings, the opt-outs of analytics, a charge limit of 80% with optimized battery charging, High Power Mode on the charger and Automatic on battery, the Command Line Tools, Homebrew and the base packages. Since each `desktop` includes it, its records keep to what an everyday Mac accepts.

### 🖥️ `desktop`

The Mac that its owner uses every day: a laptop or a workstation, with one person at its screen. It keeps the automatic updates and every service of macOS, and sets the preferences of the `owner` account. It installs the apps that the records set up, from the `desktop.toml` package file: Helium for now. See [Set up a single-user Mac](tutorials/desktop.md).

### 🗄️ `server`

A Mac that serves the network, headless: a Mac mini, a Mac Studio, or a MacBook on its charger, that other machines reach over SSH. It turns off Spotlight, the daemons that its work does not need, Wi-Fi, sleep and the automatic updates, and keeps remote access and the updates by hand. See [Set up a server](tutorials/server.md).

### 🏗️ `ci`

A Mac that runs the builds and the tests of other projects. It includes `server`, and no record names `ci` yet. See [Set up a CI machine](tutorials/ci.md).

## Account roles

### 👤 `owner`

The person who uses a `desktop` every day, whatever the privileges of the account. A single-user laptop gives its only account this role. Its records set the preferences of its apps, and keep every service of macOS. Give `owner` to the accounts of a `desktop` only, and pick `admin` or `guest` on other machines.

### 🔑 `admin`

An account kept to administer the machine: the account that the controller connects as on a server, or the administrator of a desktop whose owner runs as a standard account. Its records turn off the services of its sessions, Spotlight and Command-Space included, its widgets, animations and transparency, and give it a black wallpaper. On a server, its Dock holds the tools of an administrator.

### 🧳 `guest`

A standard account, for a person who logs in now and then, at the screen or through Screen Sharing. It gets the same records as `admin` to turn things off. On a server, its Dock holds System Settings alone, it opens its apps from Finder > Applications, and it cannot unlock FileVault at startup.

## Records per role

Pick the roles of a machine and of its accounts from this table:

```{python:render}
:mirror:
from click_extra import CornerHeader, TableFormat, render_table
from inframac.engine.run import bundled_records, bundled_roles

roles = bundled_roles()
records = bundled_records()
columns, rows = roles.matrix(records)
scopes = [
    "The machine" if scope is None else f"Each `{scope}` account" for scope in rows
]
print(
    render_table(
        [[scope, *counts] for scope, counts in zip(scopes, rows.values())],
        headers=[
            CornerHeader("Records for", "Machine"),
            *(f"`{role}`" for role in columns),
        ],
        table_format=TableFormat.GITHUB,
        colalign=("left", *("right" for _ in columns)),
    )
)
```

<!-- mirror -->

| ↓ Records for \\ Machine → | `desktop` | `server` | `ci` |
| :------------------------- | --------: | -------: | ---: |
| The machine                |        57 |      255 |  255 |
| Each `owner` account       |       475 |      158 |  158 |
| Each `admin` account       |       413 |      415 |  415 |
| Each `guest` account       |       409 |      410 |  410 |

<!-- mirror-end -->

```{python:render}
:mirror:
from inframac.pages import records_chart

print(records_chart(roles, records))
```

<!-- mirror -->

<div class="records-chart">
<p class="records-chart-legend">
<span><span class="records-chart-key records-chart-series-1"></span>🖥️ <code>desktop</code></span>
<span><span class="records-chart-key records-chart-series-2"></span>🗄️ <code>server</code> and 🏗️ <code>ci</code></span>
</p>
<div class="records-chart-group">
<p>The machine</p>
<p class="records-chart-row" title="desktop machine, the machine: 57 records"><span class="records-chart-bar records-chart-series-1" style="width: 10.2%"></span><span class="records-chart-value">57</span></p>
<p class="records-chart-row" title="server or ci machine, the machine: 255 records"><span class="records-chart-bar records-chart-series-2" style="width: 45.6%"></span><span class="records-chart-value">255</span></p>
</div>
<div class="records-chart-group">
<p>Each <code>owner</code> account</p>
<p class="records-chart-row" title="desktop machine, each owner account: 475 records"><span class="records-chart-bar records-chart-series-1" style="width: 85.0%"></span><span class="records-chart-value">475</span></p>
<p class="records-chart-row" title="server or ci machine, each owner account: 158 records"><span class="records-chart-bar records-chart-series-2" style="width: 28.3%"></span><span class="records-chart-value">158</span></p>
</div>
<div class="records-chart-group">
<p>Each <code>admin</code> account</p>
<p class="records-chart-row" title="desktop machine, each admin account: 413 records"><span class="records-chart-bar records-chart-series-1" style="width: 73.9%"></span><span class="records-chart-value">413</span></p>
<p class="records-chart-row" title="server or ci machine, each admin account: 415 records"><span class="records-chart-bar records-chart-series-2" style="width: 74.3%"></span><span class="records-chart-value">415</span></p>
</div>
<div class="records-chart-group">
<p>Each <code>guest</code> account</p>
<p class="records-chart-row" title="desktop machine, each guest account: 409 records"><span class="records-chart-bar records-chart-series-1" style="width: 73.2%"></span><span class="records-chart-value">409</span></p>
<p class="records-chart-row" title="server or ci machine, each guest account: 410 records"><span class="records-chart-bar records-chart-series-2" style="width: 73.4%"></span><span class="records-chart-value">410</span></p>
</div>
</div>

<!-- mirror-end -->

Each kind of record, by machine role:

```{python:render}
:mirror:
kinds = sorted({record.kind for record in records})
tables = {}
parts = []
for index, role in enumerate(columns):
    table = []
    for kind in kinds:
        _, by_scope = roles.matrix([record for record in records if record.kind == kind])
        cells = [counts[index] for counts in by_scope.values()]
        if any(cells):
            table.append([f"[`{kind}`](configuration.md#kind-{kind})", *cells])
    same = next((other for other, kept in tables.items() if kept == table), None)
    tables[role] = table
    if same:
        parts.append(f"A `{role}` machine gets the records of a `{same}` machine.")
        continue
    parts.append(f"On a `{role}` machine:")
    parts.append(
        render_table(
            table,
            headers=[CornerHeader("Kind", "Records for"), *scopes],
            table_format=TableFormat.GITHUB,
            colalign=("left", *("right" for _ in scopes)),
        )
    )
print("\n\n".join(parts))
```

<!-- mirror -->

On a `desktop` machine:

| ↓ Kind \\ Records for →                                                  | The machine | Each `owner` account | Each `admin` account | Each `guest` account |
| :----------------------------------------------------------------------- | ----------: | -------------------: | -------------------: | -------------------: |
| [`account`](configuration.md#kind-account)                               |           0 |                    1 |                    1 |                    1 |
| [`authorization`](configuration.md#kind-authorization)                   |           9 |                    0 |                    0 |                    0 |
| [`authorized-keys`](configuration.md#kind-authorized-keys)               |           0 |                    0 |                    0 |                    1 |
| [`charging`](configuration.md#kind-charging)                             |           2 |                    0 |                    0 |                    0 |
| [`checkout`](configuration.md#kind-checkout)                             |           0 |                    1 |                    0 |                    0 |
| [`chromium-extension`](configuration.md#kind-chromium-extension)         |           0 |                    3 |                    2 |                    2 |
| [`command-line-tools`](configuration.md#kind-command-line-tools)         |           1 |                    0 |                    0 |                    0 |
| [`container`](configuration.md#kind-container)                           |           0 |                    2 |                    0 |                    0 |
| [`defaults`](configuration.md#kind-defaults)                             |          28 |                  448 |                   42 |                   37 |
| [`display`](configuration.md#kind-display)                               |           0 |                    1 |                    1 |                    1 |
| [`file`](configuration.md#kind-file)                                     |           1 |                    4 |                    0 |                    0 |
| [`formula`](configuration.md#kind-formula)                               |           1 |                    0 |                    0 |                    0 |
| [`homebrew`](configuration.md#kind-homebrew)                             |           1 |                    0 |                    0 |                    0 |
| [`json`](configuration.md#kind-json)                                     |           0 |                    5 |                    2 |                    2 |
| [`link`](configuration.md#kind-link)                                     |           0 |                    3 |                    0 |                    0 |
| [`location-service`](configuration.md#kind-location-service)             |           1 |                    0 |                    0 |                    0 |
| [`login-item`](configuration.md#kind-login-item)                         |           0 |                    7 |                    0 |                    0 |
| [`machine-name`](configuration.md#kind-machine-name)                     |           4 |                    0 |                    0 |                    0 |
| [`network-order`](configuration.md#kind-network-order)                   |           1 |                    0 |                    0 |                    0 |
| [`network-service`](configuration.md#kind-network-service)               |           1 |                    0 |                    0 |                    0 |
| [`packages`](configuration.md#kind-packages)                             |           2 |                    0 |                    0 |                    0 |
| [`power`](configuration.md#kind-power)                                   |           3 |                    0 |                    0 |                    0 |
| [`service`](configuration.md#kind-service)                               |           0 |                    0 |                  365 |                  365 |
| [`time-machine`](configuration.md#kind-time-machine)                     |           1 |                    0 |                    0 |                    0 |
| [`time-machine-exclusion`](configuration.md#kind-time-machine-exclusion) |           1 |                    0 |                    0 |                    0 |

On a `server` machine:

| ↓ Kind \\ Records for →                                          | The machine | Each `owner` account | Each `admin` account | Each `guest` account |
| :--------------------------------------------------------------- | ----------: | -------------------: | -------------------: | -------------------: |
| [`account`](configuration.md#kind-account)                       |           0 |                    1 |                    1 |                    1 |
| [`authorization`](configuration.md#kind-authorization)           |           9 |                    0 |                    0 |                    0 |
| [`authorized-keys`](configuration.md#kind-authorized-keys)       |           0 |                    0 |                    0 |                    1 |
| [`charging`](configuration.md#kind-charging)                     |           2 |                    0 |                    0 |                    0 |
| [`checkout`](configuration.md#kind-checkout)                     |           0 |                    1 |                    0 |                    0 |
| [`command-line-tools`](configuration.md#kind-command-line-tools) |           1 |                    0 |                    0 |                    0 |
| [`defaults`](configuration.md#kind-defaults)                     |          27 |                  153 |                   46 |                   41 |
| [`file`](configuration.md#kind-file)                             |          10 |                    0 |                    3 |                    1 |
| [`filevault-user`](configuration.md#kind-filevault-user)         |           0 |                    0 |                    0 |                    1 |
| [`formula`](configuration.md#kind-formula)                       |           2 |                    0 |                    0 |                    0 |
| [`homebrew`](configuration.md#kind-homebrew)                     |           1 |                    0 |                    0 |                    0 |
| [`link`](configuration.md#kind-link)                             |           0 |                    3 |                    0 |                    0 |
| [`location-service`](configuration.md#kind-location-service)     |           1 |                    0 |                    0 |                    0 |
| [`machine-name`](configuration.md#kind-machine-name)             |           4 |                    0 |                    0 |                    0 |
| [`network-service`](configuration.md#kind-network-service)       |           2 |                    0 |                    0 |                    0 |
| [`packages`](configuration.md#kind-packages)                     |           1 |                    0 |                    0 |                    0 |
| [`power`](configuration.md#kind-power)                           |           7 |                    0 |                    0 |                    0 |
| [`profile`](configuration.md#kind-profile)                       |           2 |                    0 |                    0 |                    0 |
| [`remote-access`](configuration.md#kind-remote-access)           |           2 |                    0 |                    0 |                    0 |
| [`service`](configuration.md#kind-service)                       |         180 |                    0 |                  365 |                  365 |
| [`spotlight`](configuration.md#kind-spotlight)                   |           1 |                    0 |                    0 |                    0 |
| [`tailscale`](configuration.md#kind-tailscale)                   |           1 |                    0 |                    0 |                    0 |
| [`time-machine`](configuration.md#kind-time-machine)             |           1 |                    0 |                    0 |                    0 |
| [`time-zone`](configuration.md#kind-time-zone)                   |           1 |                    0 |                    0 |                    0 |

A `ci` machine gets the records of a `server` machine.

<!-- mirror-end -->

The [services page](services.md) names, for each service, the roles that turn it off. The [records page](records.md) lists the records of each file, with their notes.
