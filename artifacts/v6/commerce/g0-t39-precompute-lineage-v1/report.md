# T39 · Precomputed read-model lineage

**Status:** `PARTIAL_V6`. The four Mongo read models now bind to one registered raw or clean feature run. Review was source-only; tests, builds, Mongo writes, and runtime acceptance were not run.

## Implemented

- Precompute requires a matching READY/PENDING_REVIEW raw manifest and the current `feature_outputs.raw` or `.clean` record, including source run, version, manifest hash, canonical feature collection, feature run ID, output count, and code hash.
- Raw and clean sources use matching dimensions: raw orders/features with raw sellers and ZIP geo, or clean orders/features with clean sellers, ZIP geo, and city geo. Mixed source/dimension pairs are rejected. Spark reads use the same Mongo URI and database as registry and PyMongo checks.
- The runner claims the shared writer lock before reads. It verifies Mongo source counts and run/version membership, checks feature output count and all four lineage fields, then applies the same filters/count checks to Spark inputs.
- `orders_view`, `route_matrix`, `agg_sellers`, and `geo_grid` carry `source_run_id`, `data_version`, `source_manifest_sha256`, and `feature_run_id`. Mongo output counts and exact lineage membership are checked before `precompute_outputs` is published and the source stage/lock are restored.
- A write-mode run clears the prior shared read-model pointer immediately before replacing canonical collections. Dry-run and no-write runs retain that pointer and release the temporary lock after successful computation. Failures after claim leave `PRECOMPUTE_BUILDING` and the lock for operator inspection/recovery.
- Repair invalidates old clean-feature and precompute pointers before replacing clean data. A feature rebuild invalidates its prior variant record and the precompute pointer. A new raw ingest clears all previous repair, feature, and precompute registry metadata.

## Remaining limits

- Source execution, Mongo writes, Spark connector behavior, counts, and lock recovery were not verified in this phase. Dry-run/no-write still requires the registry and briefly changes the registry lock/stage.
- The four canonical output collections are dropped and replaced sequentially. The lock coordinates cooperating writers, but API readers do not yet enforce registry stage/lock and may observe stale or partial data during a run.
- Precompute code hash covers `precompute_views.py`; scoring bundle hash is recorded separately. The source manifest is still based on input metadata/counts, not a hash of Mongo document contents or an externally pinned approval.
- Split/label artifacts and downstream consumers still need current-manifest checks. Research API gating, approved source/version enforcement, and field allowlists remain open.

## Changed areas

`02_spark/precompute_views.py`, lineage invalidation in repair/feature/raw-ingest writers, and V6 source provenance documentation.
