# {octicon}`server` Services of macOS

The roles turn off each service that their [policy](roles.md#policy) does not keep. Each family says what it does, and what turning it off costs.

Each service links to a page of its own, with its facts and its notes on how it behaves. The notes are the comment below the table of the service in `inframatic/data/services/`: the edit link of the page opens that file.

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
