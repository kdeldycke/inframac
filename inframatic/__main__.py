"""Entry point of the `inframatic` CLI.

```{code-block} shell-session
$ python -m inframatic
```
"""

from __future__ import annotations

from inframatic.cli.main import inframatic


def main() -> None:
    """Run the CLI under its canonical name, whatever the entry point.

    Without `prog_name`, Click names the CLI after the invocation, so
    `python -m inframatic --version` would print `python -m inframatic`. The
    `[project.scripts]` console script and the module call share this function.
    """
    inframatic(prog_name=inframatic.name)


if __name__ == "__main__":
    main()
