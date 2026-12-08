"""Entry point of the `inframac` CLI.

```{code-block} shell-session
$ python -m inframac
```
"""

from __future__ import annotations

from inframac.cli.main import inframac


def main() -> None:
    """Run the CLI under its canonical name, whatever the entry point.

    Without `prog_name`, Click names the CLI after the invocation, so
    `python -m inframac --version` would print `python -m inframac`. The
    `[project.scripts]` console script and the module call share this function.
    """
    inframac(prog_name=inframac.name)


if __name__ == "__main__":
    main()
