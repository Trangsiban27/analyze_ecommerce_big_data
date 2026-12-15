# T21 · Prediction, SHAP, UI, and cache lineage audit

**Result:** `PASS_TECHNICAL_FIXTURE`; evaluated-release acceptance remains open.

T11 matched Python, Spark, and API vectors/scores for 12,541 valid fixture orders with 35 features; max score/threshold differences were zero and there were no threshold-decision mismatches. T12 checked 12,541 SHAP rows: zero model, bundle, or value-space mismatches; maximum additivity error 2.81e-06 within `1e-5`.

The W3 HTTP + Mongo fixture reused a persisted score/SHAP pair when all four lineage fields matched and recomputed both together when `feature_version` differed. The order-detail cache key now has a direct regression proving that changing each of `model_id`, `bundle_hash`, `feature_version`, or model `data_version` changes the key; the existing cache test covers source `data_version`. The order-detail UI carries the four fields and SHAP value-space label.

Focused T21 regression: `15 passed, 1 warning in 1.38s`. A wider combined API command also produced 14 passes and one pre-lineage failure: an older integration test expects a “Platt Scaling” note from a fixture that currently returns an uncalibrated tree score. That unrelated assertion is recorded here and excluded from the focused lineage/cache result.

T11's archived inputs have one known hash drift, `g1_threshold`: W3 corrected the G1 threshold metadata fallback after that fixture was created. T11/T12 output artifacts and current parity/audit source hashes verified. W3's live fixture ran with cache disabled. All evidence uses a `DEVELOPMENT_ONLY` G1 bundle under a `draft` protocol with `partially_exposed` test data; browser acceptance and a release-bundle parity run remain pending.

This closes the technical-fixture lineage check only; it does not mark the model released or independently validated.

See [machine-readable audit](t21_audit.json), [T11 report](../g0-t11-spark-api-parity-v1/report.md), [T12 report](../g0-t12-shap-audit-v1/report.md), and [W3 G1 fixture](../g2-w3-g1-http-v1/report.md).
