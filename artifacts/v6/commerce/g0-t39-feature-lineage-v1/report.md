# T39 · Feature extraction lineage

**Status:** `PARTIAL_V6`. Raw and clean feature extraction now requires the matching current Olist source run and records per-variant output lineage. Review was source-only; tests, builds, Mongo writes, and runtime acceptance were not run.

## Implemented

- The feature CLI validates exact source/variant pairs (`orders`/`raw`, `clean_orders`/`clean`) and uses the canonical `order_features_<source>` Mongo collection.
- Raw extraction requires a `RAW_DATASET` registry at `RAW_READY` or `REPAIRED`; clean extraction requires `REPAIRED`. Both require a matching READY/PENDING_REVIEW source manifest. Clean extraction also requires the recorded repair run and output counts.
- Before reading or overwriting outputs, extraction CAS-claims the shared writer lock and validates total counts plus exact `source_run_id`/`data_version` membership for every source collection used by that variant. Spark read/write connector URIs match the PyMongo URI used for registry checks.
- Feature documents and Parquet rows carry `source_run_id`, `data_version`, `source_manifest_sha256`, and a unique `feature_run_id`. Mongo and Parquet output counts and lineage membership are checked before publication.
- The registry records each variant independently under `feature_outputs.raw` or `.clean`, including its source, output collection, count, feature run, and a code hash over `features.py`, `repair.py`, `child_arrays.py`, and `spark_session.py`. A successful build restores the source's base stage (`RAW_READY` or `REPAIRED`) and releases only its own lock.
- Starting a new raw ingest now removes old repair/feature registry metadata before replacing source collections. Claiming a feature variant also clears that variant's previous registry pointer before overwriting its canonical outputs. Failed feature builds retain `FEATURE_BUILDING` and the lock for operator inspection and recovery.

## Remaining limits

- Source execution, Spark connector behavior, counts, Mongo writes, and recovery were not verified in this phase.
- Feature output collections and Parquet directories are replaced in place. The lock coordinates cooperating writers, but API/readers do not yet enforce registry stage or lock and can observe replacement in progress.
- Feature lineage is now recorded, but split/label artifacts, `orders_view`, route matrices, aggregates, and other precomputes still need lineage propagation and validation. The API does not yet gate reads on the current registry or source approval.
- The code hash covers the four directly used project modules listed above; it does not include the full transitive dependency/environment lock. The source manifest still hashes input metadata/counts rather than Mongo document contents and is not externally pinned.
- `--output-collection` remains available only for the canonical collection matching the selected source. Lower-level frame/build/write helpers remain usable without registry context, but the CLI is now fail-closed and requires a registered Olist source.

## Changed areas

`02_spark/features.py`, raw-ingest registry invalidation in `01_ingest/load_to_mongo.py`, and V6 source provenance documentation.
