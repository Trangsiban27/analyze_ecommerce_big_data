# T39 · Raw Olist ingest manifest candidate

**Status:** `PARTIAL_V6`. The raw loader now publishes a run-scoped provenance candidate. This is raw-ingest completion evidence only; it is not source approval and is not enforced by the Research API. Source review only; tests, builds, Mongo writes, and runtime acceptance were not run.

## Implemented

- The loader copies the selected input CSVs to a temporary snapshot, marks the staged files read-only, and hashes/counts those exact staged files. It records `DATA_VERSION`, source-to-collection mapping, output collection names, loader/schema code hashes, and a unique `run_id`.
- Each raw document written by this loader carries `source_run_id` and `data_version`. Validators allow the optional run ID, and raw collections have a `source_run_id` index.
- Before replacing canonical raw collections, the loader acquires a single-writer lock, clears the prior digest from `source_manifest_registry`, and sets its Olist pointer to `BUILDING`. A second importer is rejected before it drops a collection.
- The candidate record changes from `build_status=BUILDING` to `READY` only after input counts, transformed item/payment/review counts, collection counts, and per-run document membership match. The staged input hashes/counts are rechecked before finalization.
- The registry remains `status=BUILDING`, `stage_status=RAW_READY`, and `approval_status=PENDING_REVIEW`; raw completion does not activate a research snapshot. The lock is released only after the registry confirms the completing run ID. `GEOLOCATION_RAW_ONLY` is separately scoped and cannot represent the full raw dataset.
- An interrupted or failed replacement leaves the writer lock held and the registry unavailable. An operator must inspect the manifest and collections before recovering that lock and retrying.

## Remaining limits

- The input digests are computed from this loader's staged files; they are not compared with an externally pinned or approved digest. The existing G0 protocol remains a draft and is not promoted to approval.
- `source_manifest_sha256` covers the candidate identity and collection counts, not a cryptographic digest of Mongo document contents. Later edits by a privileged Mongo writer are not detected by this record.
- Collections still use canonical mutable names. Future readers must require the current registry run ID and verify source-run membership; they must not accept a `source_manifests` record with `build_status=READY` by itself. The lock prevents overlapping raw-loader runs, but not later edits by another privileged Mongo writer.
- The lock is not yet coordinated with repair, feature extraction, `orders_view`, route matrix, aggregate tables, or other materialized writers. Those collections do not yet propagate this run ID/manifest. Derived writers must bind their outputs to the current run and refuse publication after it is superseded. The API does not yet read or enforce the registry, and approved source/data-version gates and field allowlists remain open.
- The loader was not run, so no Mongo manifest or collection was created or changed in this phase.

## Changed areas

Raw Olist CSV loader and Mongo validators; V6 source provenance status documentation.
