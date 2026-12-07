# {octicon}`server` Services of macOS

The roles turn off each service that their [policy](roles.md#policy) does not keep. Each family says what it does, and what turning it off costs.

```{todo}
Sort into their families the services that only older versions of macOS ship, which the merge of the scans put in `other.toml`.
```

```{python:render}
from inframatic.catalog import load_catalog, render_page
from inframatic.engine.run import bundled_records

print(render_page(load_catalog(), bundled_records()))
```
