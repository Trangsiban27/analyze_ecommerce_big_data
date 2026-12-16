# Spark History provenance · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 10/10
- Contracts failed: 0
- Provenance: `OPERATIONAL_UNSCOPED`

The API now returns an explicit status for both Spark History list and detail responses. The page explains that its sanitized counts come from a shared Event Log directory, have no approved Olist lineage/namespace, and are not cohort evidence. SQL text and physical-plan details remain omitted.

This is a source audit only. No test, build, API, Event Log, History Server, database, or browser was run; runtime isolation remains unverified.

See [machine-readable checks](spark_history_provenance_audit.json).
