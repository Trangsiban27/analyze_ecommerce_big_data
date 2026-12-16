# T39 · Raw-to-repair lineage

**Status:** `PARTIAL_V6`. The repair source now binds one repair run to the current raw-ingest manifest and propagates its run/version to clean outputs. Review was source-only; tests, builds, Mongo writes, and runtime acceptance were not run.

## Implemented

- Repair requires the Olist registry to be `BUILDING`/`RAW_READY` for a `RAW_DATASET`, with approval still pending. It checks the matching `source_manifests` candidate is `READY`, covers all five raw collections, and agrees with the registry on hash and output counts.
- Repair claims the shared writer lock through a compare-and-set update before checking or reading raw collections. The raw collections must have the expected total count and every document must match the selected `source_run_id` and `data_version`.
- Spark reads and writes use the same Mongo URI as the registry check. Source frames are filtered by run/version and checked against manifest counts before transforms.
- All five clean collections carry `source_run_id` and `data_version`. `repair_log` carries those fields plus `source_manifest_sha256`.
- Before publishing, repair checks every clean collection and repair log for expected counts and exact lineage membership. It records the repair code hash and output counts, then CAS-advances the registry to `stage_status=REPAIRED`; registry `status=BUILDING` and `approval_status=PENDING_REVIEW` remain unchanged. The lock is released only by that successful publication.
- Errors after lock acquisition leave `REPAIR_BUILDING` and the lock in place for operator inspection and recovery.

## Remaining limits

- This phase changes source only. It has not been run against Mongo or Spark, so actual writes, counts, connector URI behavior, and recovery have not been verified.
- Clean collections are still replaced under canonical names one at a time. The shared writer lock excludes cooperating writers, but API/readers do not yet enforce the registry or lock and could observe a partial replacement.
- Feature extraction, `orders_view`, route matrices, aggregates, and other materialized outputs do not yet carry this lineage. Approval, externally pinned content integrity, source field allowlists, and Research API enforcement remain open.
- The raw manifest digest commits to candidate metadata and counts, not a cryptographic digest of Mongo document contents. Run/version membership is not content-integrity proof against another privileged writer.

## Changed areas

`02_spark/repair.py`, V6 source provenance and RBAC status documentation.
