# {octicon}`checklist` Records

Each file of records links to a page that lists its records, with their notes and their TOML. *All* counts the records of a file, and each other column the records that a [role](roles.md) applies.

```{python:render}
from inframac.engine.run import bundled_records
from inframac.pages import records_index

print(records_index(bundled_records()))
```
