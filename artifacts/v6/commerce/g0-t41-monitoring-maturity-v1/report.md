# T41 · Monitoring and label maturity audit

**Result:** `PARTIAL_V6`. Source-scoped monitoring, drift provenance checks, the R completion gate, and dashboard aggregates are covered by focused regressions and source review. Live Mongo/PySpark reconciliation is not verified.

Regression results: spark_maturity_and_approval: 1 passed, 1 skipped in 0.16s; analytics_aggregate_and_completion_marker: 2 passed in 2.10s. The PySpark maturity boundary test is skipped in this environment because Java is unavailable. The API regressions verify that a partial R run exposes no R tables, while completed outputs retain input-kind scope, draft-reference status, and `NOT_EVALUABLE_YET` without raw order IDs or AP/Brier metrics. The local R step completed against archived C4 run `20261215T063021Z-dbf9cf5c` and wrote all eight monthly funnel rates plus its completion marker; this remains the existing 10-order simulated technical fixture, not a refreshed Mongo extraction.

Batch maturity and scoring coverage are now partitioned by `input_kind`; only mature, valid 1–5 review labels from non-fixture `COMMERCE_DEMO` orders count as eligible. `SIMULATED_INPUT` stays separate, `TECHNICAL_FIXTURE` labels are explicitly counted as excluded, and online quality remains `NOT_EVALUABLE_YET`. Drift approval now requires a structured reviewed JSON record whose exact source allowlist, provenance, reviewer, timestamp, baseline ID, and SHA-256 are recorded. The API suppresses R tables until a matching completion marker confirms all expected files.

The Commerce gateway health probe returned `NOT_AVAILABLE`. No live Mongo reconciliation or real matured cohort was available; runtime acceptance remains `NOT_VERIFIED`. No AP, Brier, calibration, or other online quality estimate is claimed.

See [machine-readable audit](t41_audit.json), [audit output](audit_output.txt), [API regression](../../../api/tests/test_commerce_batch_report.py), [Spark regression](../../../02_spark/tests/test_commerce_monitoring.py), and [E19 protocol](../../research/e19-commerce-drift-protocol-v1.md).
