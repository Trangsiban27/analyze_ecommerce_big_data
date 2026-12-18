# G0 · Repair publisher compatibility with approved source — 2026-12-17

**Status:** `PASS_REPAIR_CANDIDATE_PENDING_APPROVAL`. The repair publisher accepts the approved `READY / APPROVED / RAW_READY` source and emitted a lineage-valid `REPAIRED / PENDING_REVIEW` candidate. Raw Olist collections were not changed.

## Changes

- `02_spark/repair.py` now requires an approved raw source and a matching approved source manifest.
- It validates all raw collection counts and run IDs before taking the writer lock, so a source mismatch does not lock out Research.
- On successful output generation, it moves the source manifest and registry into the same `PENDING_REVIEW` state. The repaired source must still be explicitly approved before Research can read the clean view.
- If the repair process fails, it restores the prior raw source approval and raw feature/precompute pointers. Rewritten clean collections remain inactive under the restored `RAW_READY` pointer.
- Python syntax compilation and `git diff --check` completed. No test suite was run.

## Live state observed before repair

- Active Olist source: `f35607e5ab324790989cc982bf8697b0`, data version `1`, manifest SHA-256 `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, stage `RAW_READY`, approval `APPROVED`.
- Raw counts: orders 99,441; products 32,951; sellers 3,095; geolocation ZIP 19,015; raw geolocation 1,000,163.
- Existing derived clean collections have data but are not registered in the active pointer. The live pointer only registers the raw feature and raw precompute generations.
- Existing `orders_view`, route, seller and grid documents are bound to the raw feature run, not a repaired clean feature. Existing MapReduce documents lack current run/repair/feature lineage and remain hidden by the API.
- Existing derived collection counts observed before any repair: `clean_orders` 99,433; `clean_products` 32,951; `clean_sellers` 3,095; `clean_geo_zip` 19,011; `clean_geo_city` 6,343; `repair_log` 14; `order_features_clean_orders` 96,470; `orders_view` 96,478; `route_matrix` 410; `agg_sellers` 2,970; `geo_grid` 1,277; `mapreduce_results` 5; `mapreduce_benchmarks` 121.

## Repair execution result

- Backup of all 13 pre-existing derived collections and the local clean-feature Parquet/MapReduce JSON outputs was saved under `/var/folders/kt/p6yg2m310w9bz7mmncv5p4cr0000gn/T/olist-v6-pre-repair-backup-20261217-347xxlq4/`. The backup manifest contains pre-run counts, BSON byte hashes and local artifact hashes.
- Repair run: `e7fb235783874f9baaf44c5084c18d6e`; repair code SHA-256: `4b10610306493927db08964de238bce00fe4dc9d79811c3eb3f922bdea16671a`.
- Published state: `BUILDING / PENDING_REVIEW / REPAIRED`; source-manifest and registry approval states agree. `validate_source_manifest_pair` returned no error.
- Repaired collection counts: `clean_orders` 99,433; `clean_products` 32,951; `clean_sellers` 3,095; `clean_geo_zip` 19,011; `clean_geo_city` 6,343; `repair_log` 14.
- All five raw counts still match the approved manifest: orders 99,441; products 32,951; sellers 3,095; geo ZIP 19,015; raw geolocation 1,000,163.
- The first attempt stopped before writing clean outputs because Spark required `collStats`. The failure rollback restored `READY / APPROVED / RAW_READY`, existing pointers and counts. The temporary writer was then granted `collStats` on only the five raw source collections and the retry completed.

## Next gated step

The user authorized creating a least-privilege Mongo writer and running repair. The writer is scoped to approved raw reads, source manifest/registry updates, and the clean/feature/precompute/MapReduce collections required by the pipeline. The repaired candidate remains pending until an Admin review; the authenticated Research read path therefore fails closed during this state. Do not report E12 or Research as verified until J1–J4/E12 and the new repaired-stage artifact pair are visible through the authenticated Research API.
