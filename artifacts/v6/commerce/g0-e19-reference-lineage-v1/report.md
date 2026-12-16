# Commerce reference baseline lineage and drift approval v1

**Status:** `IMPLEMENTED_SOURCE_REVIEW_PENDING_RUNTIME`

## Scope

Bind Commerce E19 drift calculations to a source-approved G0 reference and to the exact contents of that reference. The update changes the runtime contract to reference v3 and E19 protocol v2. It does not regenerate data artifacts, approve a source, or run Commerce batch processing.

## Changes

- The reference builder emits `G0_H60_TRAIN_S_A_DISTRIBUTION_V3` and includes the six-field source lineage already validated against the G0 protocol and split manifests. Its default output is a new v3 path and it retains the overwrite refusal.
- The Spark batch accepts only that v3 ID, requires approved raw Olist source lineage, and hashes the same bytes used to parse both the reference and approval JSON. The reviewed approval must pin the exact baseline `reference_sha256`. Drift aggregation uses only the allowlist returned by that validated record. The manifest includes baseline source lineage and both baseline/approval hashes.
- The Docker image no longer bakes in the historical v2 baseline. Compose read-only mounts the reference directory and points to the v3 path, so the image can build while a missing v3 artifact still fails closed at batch startup.
- The aggregate API validates the v3 ID/status/hash, all six lineage fields and allowed source state; it checks any approval's `reference_sha256` against the reference hash. Invalid or legacy provenance suppresses drift rows, baseline-derived range counts, and approved-source metadata. The Admin UI shows source version/run, provenance state and both hashes; it labels legacy artifacts as lacking lineage.
- Existing Spark/API regression fixtures and the T41 source-audit contract were updated to describe the new shape. The T41 runner now targets a fresh v2 output directory and runs R against a temporary copy of its historical C4 input, leaving both its v1 audit and C4 batch immutable. E19 v2 documents that all estimators, bins, cohort rules and descriptive-only interpretation remain unchanged.

## Readiness and limits

No approved G0 source lineage is available in the current checked-in reference artifacts, and the source approval workflow remains a separate blocker. The v3 reference artifact therefore has not been generated; the default batch will fail closed until a matching approved G0 protocol/split is available and the v3 builder is run. No approval JSON was created. Historical v1/v2 references, approval metadata, C4 batch manifests and T41 outputs were not rewritten or backfilled.

No test, build, Spark/R job, audit runner, or UI runtime was run for this phase. The changed regression fixtures and audit source checks are not runtime evidence. `git diff --check` and read-only cross-file reviews were performed before commit.

## Files

- Runtime: `04_ml/run_v6_commerce_reference_distribution.py`, `02_spark/commerce_batch.py`, `infra/commerce/analytics-batch.Dockerfile`, `compose.commerce.yml`
- Contract: `artifacts/v6/research/e19-commerce-drift-protocol-v2.md`, `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`, `README.md`
- API/UI: `api/app/services/analytics_service.py`, `web/src/api/commerce.ts`, `web/src/pages/CommerceAdminPages.tsx`
- Existing evidence contracts: `02_spark/tests/test_commerce_monitoring.py`, `api/tests/test_commerce_batch_report.py`, `scripts/run_v6_t41_monitoring_audit.py`
