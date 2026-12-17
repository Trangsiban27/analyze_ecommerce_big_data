# Clean precompute for repaired Olist candidate

**Date:** 2026-12-17 22:48 ICT  
**Result:** PASS — all four clean read models were rebuilt, lineage-checked, and registered. The source remains `REPAIRED / PENDING_REVIEW`; no Research access was enabled.

## Lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Source digest: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Repair run: `e7fb235783874f9baaf44c5084c18d6e`
- Clean feature run: `60c3cb8729264fa09ae36bdefc23e932`
- Precompute run: `90df067cadfb4facbf15bdebc4a799a9`
- Precompute code SHA-256: `a8a745f15d3ed6e8c9e53904c177e9234e770088d9e7566421ffab7065f7b148`

## Output counts

| Mongo collection | Expected | Verified with matching source/feature lineage |
|---|---:|---:|
| `orders_view` | 96,470 | 96,470 |
| `route_matrix` | 410 | 410 |
| `agg_sellers` | 2,970 | 2,970 |
| `geo_grid` | 1,272 | 1,272 |

The active registry contains the matching precompute record and has no writer lock. Batch scores were produced with bundle `xgb_scenario_a_m0_clean`, hash `09c0eca23337585463c5e7ec62d97a44504e5eb3b13d305ff7f2840b2d9c10e6`, and are labeled `LEGACY_RUN`; they are operational fixture outputs, not evidence of predictive quality.

## Review gate

The writer run does not approve the repaired candidate. Admin review remains necessary before Research can read the shared Olist scope. J1–J4/E12 and repaired-lineage G0→G1→E1→E8 remain gated on an approved source. E19 is still `NOT_EVALUABLE_YET`; no online effectiveness or model-quality claim is made.
