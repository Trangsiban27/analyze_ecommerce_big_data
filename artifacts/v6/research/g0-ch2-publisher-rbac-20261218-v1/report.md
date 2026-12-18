# Chapter 2 · pipeline publisher RBAC audit

**Status:** `PASS`

| Check | Result |
|---|---|
| `olist_feature_publisher_exact_collection_scope` | PASS |
| `olist_feature_publisher_service_has_only_its_scoped_role` | PASS |
| `olist_feature_publisher_service_cannot_write_raw_or_clean_sources` | PASS |
| `olist_precompute_publisher_exact_collection_scope` | PASS |
| `olist_precompute_publisher_service_has_only_its_scoped_role` | PASS |
| `olist_precompute_publisher_service_cannot_write_raw_or_clean_sources` | PASS |

The audit reads Mongo role and user definitions using the local admin connection. It writes no Mongo data and prints no credentials.
