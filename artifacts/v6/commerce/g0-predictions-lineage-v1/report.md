# G0 · Prediction artifact lineage v1

**Status:** `PARTIAL_V6`. New experiment predictions written by `train_spark.py` now carry active source, variant feature, and repair lineage in Parquet and MongoDB. Order detail only queries predictions matching the approved feature and repair generation, and its projection excludes lineage internals and `y_true`. Static source review only; tests, build, MongoDB, model training, and browser acceptance were not run.

## Implemented

- `write_experiment_outputs` stamps prediction rows with top-level `source_run_id`, `data_version`, `source_manifest_sha256`, variant-specific `feature_run_id`, and `repair_run_id`.
- Append mode rejects historical, mixed-source, or feature-mismatched prediction Parquets rather than combining generations.
- The Colab import path validates both experiment metadata and prediction-row lineage against the active approved source and splits before writing to MongoDB.
- `/orders/{order_id}` only considers predictions when the selected source has an active repair ID; the query requires the active source, feature, and repair generations.
- Order-detail prediction projection exposes score and model display fields but excludes `y_true`, source manifest digest, source run, feature run, and repair run metadata. The route remains protected by `research.order_detail`.

## Remaining limits

- Existing Mongo prediction rows without all matching lineage fields are hidden from order detail; regenerate them from the approved source before expecting stored scores to appear.
- Local prediction Parquet and Mongo rows still retain raw `order_id`, `y_true`, and per-order risk scores for restricted research use. This phase does not add pseudonymization or a separate data view.
- The producer binds output to approved source/feature/repair and split file identity; it does not establish release approval or independent test-cohort readiness.
- No tests/build, MongoDB runtime, model training, or browser acceptance was performed.

## Changed areas

`04_ml/common.py`, `04_ml/colab_bundle.py`, `api/app/services/orders_service.py`, the experiment producer report, and V6 §5.9.
