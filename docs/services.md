# {octicon}`server` Services of macOS

The roles turn off each service that their [policy](roles.md#policy) does not keep. Each family says what it does, and what turning it off costs.

Each service links to a page of its own, with its facts and its notes on how it behaves. The notes are the comment below the table of the service in `inframatic/data/services/`: the edit link of the page opens that file.

Some services stay off until an override turns them on. On macOS 27.2.1, the property lists of 31 daemons and 1 agent set `Disabled`, like those of `com.apple.smbd`, `com.apple.AEServer` and `com.apple.tftpd`. launchd runs such a service only after `launchctl enable` writes an override for it, as for `com.openssh.sshd` once Remote Login is on. A record that turns one off pins that state.

The catalog holds what a scan of macOS found. No scanned version, from 15.8.2 on, ships `com.apple.telnetd`: a record that names it would act on nothing.

```{todo}
Sort into their families the services that only older versions of macOS ship, which the merge of the scans put in `other.toml`.
```

```{python:render}
from inframatic.pages import role_legend

print(role_legend())
```

```{python:render}
from inframatic.catalog import load_catalog
from inframatic.engine.run import bundled_records
from inframatic.pages import render_page

print(render_page(load_catalog(), bundled_records()))
```
