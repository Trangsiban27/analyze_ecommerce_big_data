# Clean precompute for repaired Olist candidate

**Updated:** 2026-12-18 08:13 ICT
**Result:** PASS — all four clean read models were rebuilt after the clean-feature lineage fix, lineage-checked, and registered. The source remains `REPAIRED / PENDING_REVIEW`; no Research access was enabled.

## Lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Source digest: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Repair run: `e7fb235783874f9baaf44c5084c18d6e`
- Clean feature run: `c004184c89e1455bb2b2148967a26b80`
- Repair run on clean feature record: `e7fb235783874f9baaf44c5084c18d6e`
- Superseded precompute run: `90df067cadfb4facbf15bdebc4a799a9`
- Active precompute run (after lineage fix): `6501675efbab448da8533cf3f296535e`
- Precompute code SHA-256: `6b2cf7e31ee1c91e9359e4234b3343f2d85e5fd197a8671345e8ba914e972c7a`

## Output counts

| Mongo collection | Expected | Verified with matching source/feature lineage |
|---|---:|---:|
| `orders_view` | 96,470 | 96,470 |
| `route_matrix` | 410 | 410 |
| `agg_sellers` | 2,970 | 2,970 |
| `geo_grid` | 1,272 | 1,272 |

The active registry contains the matching precompute record and has no writer lock. The strengthened precompute claim accepted only a clean feature record whose `repair_run_id` equals the active repair run. Batch scores were produced with bundle `xgb_scenario_a_m0_clean`, hash `09c0eca23337585463c5e7ec62d97a44504e5eb3b13d305ff7f2840b2d9c10e6`, and are labeled `LEGACY_RUN`; they are operational fixture outputs, not evidence of predictive quality.

## Review gate

The writer run does not approve the repaired candidate. Admin review remains necessary before Research can read the shared Olist scope. J1–J4/E12 and repaired-lineage G0→G1→E1→E8 remain gated on an approved source. E19 is still `NOT_EVALUABLE_YET`; no online effectiveness or model-quality claim is made.
