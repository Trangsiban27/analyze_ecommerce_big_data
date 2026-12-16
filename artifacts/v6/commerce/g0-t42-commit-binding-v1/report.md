# T42 commit binding · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 5/5
- Contracts failed: 0
- T42 runtime acceptance: `NOT_VERIFIED`

The smoke harness now resolves `HEAD` and checks `git status --porcelain` before `run_scenario`. A dirty tree or unverifiable Git state raises before the first API request; the `finally` block still records a `FAIL` report with commit `UNKNOWN` and `source_tree_clean_at_start=false`. A successful scenario can only begin after the source commit is recorded and the clean-tree flag is set.

This source audit does not run the state-changing harness or verify a future checkout. No test, build, API, Commerce service, MongoDB, or browser was used.

See [machine-readable checks](t42_commit_binding_audit.json).
