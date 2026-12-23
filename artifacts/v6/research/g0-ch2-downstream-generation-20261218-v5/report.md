# Chapter 2 · downstream generation audit

**Status:** `PARTIAL`

| Check | Result |
|---|---|
| `scoped_analytics_reader_identity` | PASS |
| `approved_repaired_registry_and_manifest` | PASS |
| `clean_feature_pointer_matches_active_repair` | FAIL |
| `clean_feature_collection_matches_pointer` | PASS |
| `precompute_pointer_matches_active_feature` | FAIL |
| `orders_view_matches_current_lineage` | FAIL |
| `route_matrix_matches_current_lineage` | FAIL |
| `agg_sellers_matches_current_lineage` | FAIL |
| `geo_grid_matches_current_lineage` | FAIL |
| `required_feature_and_read_model_indexes_present` | PASS |

- Repair run: `08901c8f5be346f9825c966a4f36670d`
- Feature run: `d1e9ab9c4d4d463ab810c05988f0f04f`
- Feature and four read-model document counts: `{"agg_sellers": 2970, "geo_grid": 1272, "order_features_clean_orders": 96478, "orders_view": 96470, "route_matrix": 410}`
This audit uses the read-only analytics principal. It verifies pointer lineage, physical row counts and required indexes; it writes no MongoDB data.
