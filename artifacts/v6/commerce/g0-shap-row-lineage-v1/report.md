# Per-order SHAP bundle lineage gate v1

## Kết quả

- `shap_batch.py` now carries the serving bundle identity into each Mongo/Parquet per-order SHAP record: approved source lineage, raw/clean feature run IDs, selected feature run, repair run, split artifact hash, `model_id`, scenario/target/variant, API-compatible `bundle_hash`, and `feature_version`.
- The batch producer computes the same bundle hash and transform version contract used by API serving. Legacy or synthetic bundles missing the complete Olist metadata do not get per-row lineage fields, so the API will not treat those rows as current-generation evidence.
- Mongo publication is restricted to A/M0 runs without in-memory overrides. Before computing and again immediately before writing, the producer validates the bundle against the active approved source, registered raw/clean features, repair run, and split artifact. Details and the remaining check-to-write race are recorded in the [publication guard follow-up](../g0-shap-mongo-publication-guard-v1/report.md).
- `/explain/{id}` only reads a persisted SHAP row when its complete source/feature/repair/split and bundle identity matches the active serving bundle. If no matching row exists, it computes SHAP live with that same bound bundle. If the bundle is unavailable or mismatched, the endpoint returns unavailable. Its cache key includes the bundle hash and feature version.
- Olist order detail applies the same exact bundle filter before reusing stored SHAP. Its SHAP projection excludes `y_true`, outcome group, raw order ID, and internal lineage fields.

## Giới hạn

- Existing stored SHAP rows lack these fields and will remain hidden until regenerated from a current lineage-bound bundle. No SHAP batch was run in this phase.
- This does not make historical stored prediction rows equivalent to the active serving model. Order detail still follows its existing source-lineage and score/SHAP pair rules for the prediction side; live scoring replaces the pair when it cannot prove parity and the active bundle is valid.
- Runtime Mongo/API and browser acceptance, training, and model release approval were not performed. The source resolver still does not hold a reader lease after validation.

## Kiểm tra

- Python AST parsing of changed Python files: PASS.
- `git diff --check`: PASS.
- Tests, build, SHAP generation, MongoDB runtime checks, and browser acceptance were not run.
