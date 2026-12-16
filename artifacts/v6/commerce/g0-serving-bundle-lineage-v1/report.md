# Serving bundle lineage gate v1

## Kết quả

- `04_ml/train_serving.py` now resolves the active approved Olist source before training a file-backed bundle. It verifies the registered raw/clean feature Parquets, split lineage, and repair run through the shared training lineage resolver.
- The exported metadata carries source lineage, both feature run IDs, the repair run ID, and the split artifact SHA-256. The singular `feature_run_id` and `data_version` are set for the bundle's selected variant/source.
- Source and artifact metadata are revalidated after fitting and again immediately before updating `active.json`. A changed generation stops activation.
- In-memory training overrides remain unbound. The API treats those bundles as unavailable for Olist-backed scoring.
- `/predict`, order-detail live scoring, and live `/explain/{id}` scoring require scenario A / target M0 and a bundle whose source, feature, repair, variant, and split-hash metadata match the active approved generation. `/predict` cache identity includes the active source generation. Missing or stale bundles return an unavailable response instead of falling back to another model.

## Giới hạn

- No model was retrained and no runtime database/API acceptance was performed in this phase. Existing legacy or synthetic bundles without matching lineage will remain unavailable until retrained from registered features and splits for the active approved source.
- This gate does not approve a model for release or change the G1/G2 research and parity acceptance criteria. It only binds the serving artifact and live API use to the active source generation.
- The source resolver still does not hold a reader lease after request validation. The API gate also does not validate Mongo privileges or make a split artifact available to the API for rehashing; the bundle stores the split hash produced by the training-time validator.
- Static stored predictions/SHAP remain subject to their existing read-side lineage and pair checks. This change gates live model scoring; it does not certify a historical stored prediction as the active serving model.

## Kiểm tra

- `git diff --check`: PASS.
- Python AST parsing of changed Python files: performed before commit.
- Tests, build, model training, MongoDB runtime checks, and browser acceptance were not run.
