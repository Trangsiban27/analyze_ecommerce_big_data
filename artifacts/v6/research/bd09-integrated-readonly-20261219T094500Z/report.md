# BD-09 · Single read-only cross-stage run

**Result:** `PASS_APPROVED_MONGO_TO_SPARK_FEATURES_ML_R_DASHBOARD_RESOLVER`; strict BD-09 remains **PARTIAL**.

Run ID: `20261219T094500Z` · source run: `f35607e5ab324790989cc982bf8697b0` · repair run: `08901c8f5be346f9825c966a4f36670d` · feature run: `d1e9ab9c4d4d463ab810c05988f0f04f`.

## Stages

1. Read and validate the approved, unlocked Mongo source/repair/feature lineage using the read-only analytics principal.
2. Run Spark Q1–Q7 and export the same run's `96,478` approved feature rows; export SHA-256 `f190a24761e1fd775359888a5262fa5c0970563c91f8f7c904f0530c521001e9`.
3. Feed that exact feature export to the frozen XGBoost replay and base-R R_A reproduction; XGBoost compared 13,558 rows and matched E1; R_A matched E8.
4. Resolve the authenticated Research dashboard payload and confirm it names the same feature run/hash; then visually confirm the authenticated Research page shows the bridge and matching source/repair/feature IDs ([browser acceptance](../bd09-protected-browser-acceptance-20261219-v3/report.md)).

## Limits

- This is a single reproducible read-only run from the currently approved Mongo snapshot, through a fresh Spark feature export, frozen XGBoost/R replay, and the dashboard data resolver.
- It does not re-ingest source CSVs or regenerate the active Mongo repair/feature generation in this run; those generations predate this run. The strict raw-ingest-to-UI BD-09 requirement remains PARTIAL.
- The orchestration itself records the dashboard data resolver, not an HTTP response. A separate isolated-browser acceptance confirms the authenticated page rendered the matching bridge; no HTTP status or screenshot file was captured.
- The run is retrospective parity only; protocol is draft and test exposure is partially_exposed. It is not independent validation or online performance evidence.

Artifacts: [Spark run](../spark-demo-bd09-20261219T094500Z/report.md), [ML/R bridge](../bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z/report.md), and [acceptance.json](acceptance.json).
