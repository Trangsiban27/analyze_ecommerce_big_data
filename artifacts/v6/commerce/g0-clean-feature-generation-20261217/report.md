# Clean feature generation for repaired Olist candidate

**Date:** 2026-12-17 22:46 ICT  
**Result:** PASS — clean order features were built and registered against the repaired Olist source. The source remains `PENDING_REVIEW`; this run does not approve it or enable Research reads.

## Source and lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Data version: `1`
- Raw source digest: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Registry state after run: `BUILDING / PENDING_REVIEW / REPAIRED`
- Repair run: `e7fb235783874f9baaf44c5084c18d6e`
- Repair code SHA-256: `4b10610306493927db08964de238bce00fe4dc9d79811c3eb3f922bdea16671a`

## Output

- Collection: `olist.order_features_clean_orders`
- Verified Mongo row count: 96,470
- Feature run: `60c3cb8729264fa09ae36bdefc23e932`
- Feature pipeline SHA-256: `5486bd7741fbecb698f1f7a89087f473278b5edf38a00d9a6fceddbb050b43a9`
- Parquet: `02_spark/output/order_features_clean_orders.parquet`
- Parquet artifact SHA-256: `2646f91e67db40277375aafef4545e1e03e936d31edc55371c82537341fc354a`
- Spark command completed successfully and the pipeline published a matching feature pointer in `source_manifest_registry`.

## Writer scope

The temporary `olist_v6_repair_writer` role is scoped to named Olist raw, repair, feature, view, and MapReduce collections plus the source registry/manifest. It has no database-wide read/write role. The URI remains in a mode-0600 temporary file and is not stored in this repository.

## Remaining gate

The repaired candidate still needs an Admin review decision before Research access can be enabled. After approval, build clean precompute and J1–J4/E12, regenerate G0→G1→E1→E8 with repaired-stage lineage, then verify the authenticated Research API and UI. E19 remains `NOT_EVALUABLE_YET`; this run makes no model-quality claim.
