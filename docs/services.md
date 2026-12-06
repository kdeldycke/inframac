# {octicon}`server` Services of macOS

Pick the services to turn off on a machine from these families: each one says what it does, and what turning it off costs.

```{todo}
Sort into their families the services that only older versions of macOS ship, which the merge of the scans put in `other.toml`.
```

```{python:render}
from inframatic.catalog import load_catalog, render_page
from inframatic.engine.run import bundled_records

print(render_page(load_catalog(), bundled_records()))
```
