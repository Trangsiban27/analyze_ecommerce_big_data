# G0 · Repair publisher compatibility with approved source — 2026-12-17

**Status:** `IMPLEMENTED_NOT_RUN`. The repair publisher now accepts the currently approved `READY / APPROVED / RAW_READY` registry state and emits a reviewable `REPAIRED / PENDING_REVIEW` source candidate. No shared Mongo documents or collections were changed in this implementation phase.

## Changes

- `02_spark/repair.py` now requires an approved raw source and a matching approved source manifest.
- It validates all raw collection counts and run IDs before taking the writer lock, so a source mismatch does not lock out Research.
- On successful output generation, it moves the source manifest and registry into the same `PENDING_REVIEW` state. The repaired source must still be explicitly approved before Research can read the clean view.
- If the repair process fails, it restores the prior raw source approval and raw feature/precompute pointers. Rewritten clean collections remain inactive under the restored `RAW_READY` pointer.
- Python syntax compilation and `git diff --check` completed. No test suite or repair run was executed in this phase.

## Live state observed before repair

- Active Olist source: `f35607e5ab324790989cc982bf8697b0`, data version `1`, manifest SHA-256 `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, stage `RAW_READY`, approval `APPROVED`.
- Raw counts: orders 99,441; products 32,951; sellers 3,095; geolocation ZIP 19,015; raw geolocation 1,000,163.
- Existing derived clean collections have data but are not registered in the active pointer. The live pointer only registers the raw feature and raw precompute generations.
- Existing `orders_view`, route, seller and grid documents are bound to the raw feature run, not a repaired clean feature. Existing MapReduce documents lack current run/repair/feature lineage and remain hidden by the API.
- Existing derived collection counts observed before any repair: `clean_orders` 99,433; `clean_products` 32,951; `clean_sellers` 3,095; `clean_geo_zip` 19,011; `clean_geo_city` 6,343; `repair_log` 14; `order_features_clean_orders` 96,470; `orders_view` 96,478; `route_matrix` 410; `agg_sellers` 2,970; `geo_grid` 1,277; `mapreduce_results` 5; `mapreduce_benchmarks` 121.

## Next gated step

The user authorized creating a least-privilege Mongo writer and running repair. Before the first write, preserve the current derived Mongo collections and local Parquet/JSON outputs. The temporary writer is scoped to approved raw reads, source manifest/registry updates, and the clean/feature/precompute/MapReduce collections required by the pipeline. After the repair and clean feature generation, the source candidate will remain pending until an Admin review. Do not report E12 or Research as verified until J1–J4/E12 and the new repaired-stage artifact pair are visible through the authenticated Research API.
