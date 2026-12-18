# Clean feature generation for repaired Olist candidate

**Updated:** 2026-12-18 08:12 ICT
**Result:** PASS — clean order features were rebuilt and registered against the repaired Olist source, including the repair run ID required by MapReduce. The source remains `PENDING_REVIEW`; this run does not approve it or enable Research reads.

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
- Feature run: `c004184c89e1455bb2b2148967a26b80`
- Feature pipeline SHA-256: `9a5d161f2b79976ad79b07e75832350dbc01d5af5fe3662e6927cc795f16493f`
- Registered `repair_run_id`: `e7fb235783874f9baaf44c5084c18d6e` (matches active repair run)
- Parquet: `02_spark/output/order_features_clean_orders.parquet`
- Parquet artifact SHA-256: `db080e82cb1f217594d7af8f5e9c8694f37eb8af24c1521b682f501ce2c126f7`
- Spark command completed successfully and the pipeline published a matching feature pointer in `source_manifest_registry`.

The previous run `60c3cb8729264fa09ae36bdefc23e932` was replaced because its feature pointer omitted `repair_run_id`; it is superseded for E12 lineage.

## Writer scope

The temporary `olist_v6_repair_writer` role is scoped to named Olist raw, repair, feature, view, and MapReduce collections plus the source registry/manifest. It has no database-wide read/write role. The URI remains in a mode-0600 temporary file and is not stored in this repository.

## Remaining gate

The repaired candidate still needs an Admin review decision before Research access can be enabled. After approval, build clean precompute and J1–J4/E12, regenerate G0→G1→E1→E8 with repaired-stage lineage, then verify the authenticated Research API and UI. E19 remains `NOT_EVALUABLE_YET`; this run makes no model-quality claim.
