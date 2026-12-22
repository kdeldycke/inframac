# {octicon}`shield-check` mSCP rules

The [macOS Security Compliance Project](https://github.com/usnistgov/macos_security) (mSCP) lists rules for the security of macOS, and baselines that pick some of them, like the CIS Benchmark and NIST SP 800-53. A record that sets what a rule asks names the rule in its `mscp` key. Each rule of a release of mSCP is in one of three states:

```{container} wrap-code
Applied
: A record names the rule in its `mscp` key. Each role that applies the record applies the rule.

Declined
: A note of a record names the rule, and no `mscp` key does. The note gives the reason, like a rule that keeps Touch ID from unlocking the screen.

Not covered
: No record and no note names the rule.
```

mSCP puts some rules in sections of their own: *Inherent* holds the controls that macOS has built in and that no setting can break, *Permanent* the controls that macOS cannot meet without a third-party tool, and *Not Applicable* the controls that do not apply to macOS.

```{python:render}
from inframac.engine.run import bundled_files, bundled_records
from inframac.pages import load_mscp, mscp_page

print(mscp_page(load_mscp(), bundled_files(), bundled_records()))
```
