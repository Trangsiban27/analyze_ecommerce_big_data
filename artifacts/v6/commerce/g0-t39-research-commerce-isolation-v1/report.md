# T39 · Research–Commerce data isolation audit

**Result:** `PARTIAL_V6` — source guards and synthetic leakage regressions pass; live database/cohort reconciliation remains unverified.

Regression groups passed: checkout_api: 14 passed, 1 warning in 1.93s; research_ml: 47 passed in 2.45s; spark_source: 1 passed, 6 deselected in 0.26s. The split CLI now reads `source_collection` from both primary and companion Parquets and checks each against its expected raw/clean collection; a synthetic Commerce Parquet, a mismatched collection, or a mixed raw/clean file is rejected before split membership is assigned. Direct split-builder tests also reject missing, mixed, or Commerce provenance. Spark research feature extraction accepts only the Olist database and `orders`/`clean_orders` collections. G0 development preflight rejects a source CSV whose bytes differ from the pinned manifest hash.

Checkout API tests reject review labels, payment outcomes and actual delivery/status fields with HTTP 422 and no score/SHAP response. A model bundle that introduces `review_score` is unavailable. The E18 compatibility reader rejects post-purchase keys, prefix-matched label/review/payment aliases, and every payload key outside the allowed `OrderPlaced` v1 snapshot schema. Compose and Mongo principal source checks pass for the separate `olist` and `commerce_orders` namespaces.

The local Commerce gateway health probe returned `NOT_AVAILABLE`. No live MongoDB cohort/source reconciliation was run; no persistent rows were modified. T39 remains `PARTIAL_V6` with runtime `NOT_VERIFIED`.

See [machine-readable audit](t39_audit.json), [audit output](audit_output.txt), grouped pytest logs, and [T39 regressions](../../../04_ml/tests/test_t39_research_isolation.py).
