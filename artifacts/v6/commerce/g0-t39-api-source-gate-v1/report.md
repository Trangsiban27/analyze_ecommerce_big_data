# T39 · API source-manifest gate

**Status:** `PARTIAL_V6`. Olist API readers now fail closed unless the active source and its feature/read-model lineage are approved and unlocked. Review was source-only; tests, builds, Mongo reads/writes, and runtime acceptance were not run.

## Implemented

- The shared resolver requires the Olist registry to be `READY`, `RAW_DATASET`, `APPROVED`, at `RAW_READY` or `REPAIRED`, with no writer lock. It checks the matching `source_manifests` candidate, source version/hash, raw collection set/counts, and—when applicable—repair, feature, and precompute pointers.
- `auto`, explicit raw/clean, and `orders_view` selections resolve only to matching current pointers. Valid-but-pending, locked, missing, or inconsistent snapshots return HTTP 503; invalid source names remain HTTP 400.
- Orders, facets, detail, export, risk-model options, KPI/time-series, geo, sellers, repair-log, and order explanation reads now gate before cache lookup. Cache keys include source run/version/hash and applicable feature/precompute run IDs.
- Mongo queries on raw/clean orders, dimensions, features, repair logs, and precomputed seller/geo models include the matching lineage fields. Geo dimensions and seller/product lookups follow the selected raw or clean variant.
- Stored SHAP/prediction rows are accepted only with matching source lineage; unbound SHAP rows are not served. `/stats/spark-sql` returns 503 because its aggregate producer does not yet publish the current source lineage.

## Remaining limits

- No approval workflow currently changes the registry and manifest candidate from `BUILDING`/`PENDING_REVIEW` to `READY`/`APPROVED`. Therefore Olist research endpoints remain unavailable until an authorized operator or a separately reviewed workflow approves both records. The API does not perform approval.
- The gate checks registry state before each request and lineage-filters reads, but does not hold a reader lease. A writer may acquire the lock after the gate check; exact filters prevent cross-run mixing, though an in-progress replacement can yield partial results.
- The source digest covers input metadata/counts, not Mongo document contents, and is not externally pinned. Split/label artifacts and Spark SQL aggregates still need lineage. Research field allowlists and an approved immutable snapshot workflow remain open.
- Local R tables, static reports, experiment/benchmark/XAI artifacts, MapReduce output, and Commerce batch reports remain outside this Olist source gate because their producers do not share this manifest contract.

## Changed areas

`api/app/db.py`, Olist routers and services under `api/app/`, and V6 source-provenance documentation.
