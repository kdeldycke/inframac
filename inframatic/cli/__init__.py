"""The `inframatic` command-line interface.

`main` holds the group, its help sections and the options more than one command
shares. Each other module holds the commands of one section, and the group
imports it only when a run needs one of its commands.
"""
