# T42 runtime report ignore · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 4/4
- Contracts failed: 0

The harness's default `artifacts/v6/commerce/t42-smoke-runs/<run_id>/test_report_v6.json` output directory is ignored by Git. This prevents a completed runtime report from making the next T42 run fail its clean-working-tree preflight. The ignore rule is limited to runtime output; source audit artifacts remain committed.

This is a source-only review. No Commerce stack, smoke scenario, database, test, build, or browser was run.

See [machine-readable checks](t42_report_ignore_audit.json).
