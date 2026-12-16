# G0 · Week 7 producer lineage v1

**Status:** `PARTIAL_V6`. The Week 7 E3/E4/E6/E7 producer now verifies active raw/clean feature Parquets and split provenance, filters auxiliary reads by the active source, and writes generation metadata accepted by `/experiments/week7`. Static source review only; tests, build, MongoDB, model training, and browser acceptance were not run.

## Implemented

- `run_all_week7_experiments` resolves the approved source, active raw/clean feature IDs, repair run, and split artifact hash before training, then repeats the check before publishing JSON or Mongo output.
- E4 reads leakage fields only from delivered clean orders with the approved `source_run_id` and `data_version`; it fails if no matching rows are available.
- E6 reads prior E1/M0 results only if the JSON root and every result row match source lineage, raw/clean feature IDs, repair run, and split hash. E6's new M1 rows carry the same lineage.
- E3 uses SHAP importance only when its summary metadata matches the current generation and covers all compared feature groups. Otherwise SHAP values, ranks, and correlation are marked unavailable; the Week 7 view displays that state instead of zero.
- Legacy tuned-parameter metadata is ignored unless it matches the active generation. E7 uses the serving model only when its metadata matches; otherwise it fits a temporary model on the current split. Applying calibration to the serving bundle is rejected unless the bundle itself matches.
- The combined JSON/Mongo artifact records `source_lineage`, both active feature run IDs, clean `feature_run_id`, `repair_run_id`, and `splits_artifact_sha256`.

## Remaining limits

- Existing Week 7 artifacts remain hidden until regenerated through this producer; no active approved snapshot was available for a regeneration in this phase.
- Clean Mongo order documents carry source run/version but not the feature run ID or repair run ID per document. Their source is narrowed to the active run/version; the registry and local feature/split checks establish the associated active repair and feature generations.
- This does not establish independent test-cohort readiness, release approval, a protocol-specific namespace, or anonymity.
- No tests/build, MongoDB runtime, model training, serving update, or browser acceptance was performed.

## Changed areas

`04_ml/run_week7_experiments.py`, `api/app/research_views.py`, `web/src/components/Week7ExperimentsTab.tsx`, V6 §5.9, and the Week 7/E10 and experiment read-lineage reports.
