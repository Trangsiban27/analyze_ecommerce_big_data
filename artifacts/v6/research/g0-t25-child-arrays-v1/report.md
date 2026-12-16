# T25 · Empty/null item and payment arrays

**Result:** `PASS_TECHNICAL_FIXTURE` for Spark child-array expansion and item-key validation.

The local Spark fixture kept all 4 input orders while producing exactly 2 valid item rows (IDs 1, 2) and 2 valid payment rows (sequences 1, 2). Null arrays, empty arrays, null array entries, and child structs with null IDs produced no placeholder records. A repeated `(order_id, order_item_id)` was rejected with a descriptive error.

Both the V6 order-feature builder and seller read-model aggregation now use the shared valid-item expansion. Payment features use the valid-payment expansion. Item counts are distinct by `order_item_id` after duplicate-key validation.

The focused array regression and full order-feature-builder integration regression both passed: 2 passed in 11.15s.

This is a local synthetic Spark fixture; it does not measure malformed child arrays in the full Olist Mongo snapshot or certify the complete MongoDB/Spark ETL run.

See [machine-readable case results](case_results.json), [captured test output](test_output.txt), and [focused regression](../../../../02_spark/tests/test_v6_t25_child_arrays.py).
