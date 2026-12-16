# E19 unknown-provenance output guard

**Date:** 2026-12-16  
**Status:** R and API source guards added; batch/R/API runtime remains `NOT_VERIFIED`.

## Finding

Spark validates the E19 approval allowlist against `COMMERCE_DEMO`, and marks unapproved input kinds ineligible. The downstream R writer and Admin API previously trusted each row's `metric_status` when publishing PSI/SMD. That left a defense-in-depth gap: a malformed or inconsistent intermediate row could expose drift metrics for `UNKNOWN` or another unapproved input kind even when the batch-level approval was valid.

## Change

- R now requires the v3 manifest to declare approved input kinds as an array containing only the currently supported kind, `COMMERCE_DEMO`.
- R labels simulated cohorts `EXCLUDED_SIMULATED`, unapproved cohorts `PROVENANCE_NOT_APPROVED`, and calculates PSI/SMD only for approved rows already marked eligible by Spark.
- R feature-coverage output no longer describes unapproved cohorts as reference-ready.
- The Admin API independently clears PSI/SMD and outside-reference-range counts for rows whose input kind is outside the validated batch approval. It exposes an explicit exclusion status instead.

## Verification and limits

- Python AST parsing, R source parsing, and `git diff --check` passed.
- No tests, build, Spark batch, R run, Mongo access, or browser/runtime request was performed.
- Existing output artifacts are not regenerated. E19 remains runtime `NOT_VERIFIED` until a current approved run is produced and reconciled.
