# {octicon}`checklist` Records

Each file of records links to a page that lists its records, with their notes and their TOML. Each column counts the records of a file that a [role](roles.md) applies.

```{python:render}
from inframatic.engine.run import bundled_records
from inframatic.pages import records_index

print(records_index(bundled_records()))
```
