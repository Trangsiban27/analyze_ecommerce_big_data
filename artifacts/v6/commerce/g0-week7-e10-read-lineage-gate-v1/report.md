# G0 · Week 7 and E10 read lineage gate v1

**Status:** `PARTIAL_V6`. `/experiments/week7` and `/benchmarks/pipeline` now serve only artifacts matching the active approved Olist source and its clean feature/repair generation. Existing artifacts do not carry the required metadata and are intentionally hidden. Static source review only; tests, build, MongoDB, experiment/benchmark execution, and browser acceptance were not run.

## Implemented

- Both routes resolve the approved source with the active clean feature and repair runs before reading cache or artifacts.
- Mongo reads require all six source-lineage fields plus `feature_run_id` and `repair_run_id`; projections include only those lineage metadata fields for filtering.
- JSON fallback requires top-level source, feature, and repair metadata to match the current generation. Bare arrays and legacy documents are rejected.
- Cache namespaces were versioned and include the source generation, feature generation, and repair run.
- `/benchmarks/api-cache` was not changed because E13 is a technical cache benchmark and does not consume Olist dataset rows.
- V6 §5.9 records current behavior and producer follow-ups.

## Remaining limits

- Existing `week7_ml_experiments.json`/`week7_experiments` and `e10_pipeline_benchmarks.json`/`pipeline_benchmarks` artifacts are unavailable until their producers write the required lineage metadata.
- No approved source snapshot, runtime Mongo privilege, experiment/benchmark run, test/build, or browser acceptance was verified in this phase.
- Source lineage does not establish protocol-specific namespace approval or anonymity.

## Follow-up

The E10 producer dependency was addressed in [E10 producer lineage v1](../g0-e10-producer-lineage-v1/report.md). Its runner now reads the active clean-feature generation and writes matching metadata. Week 7 producer lineage remains open; historical E10 artifacts also remain hidden until regenerated.

## Changed areas

`api/app/research_views.py`, `api/app/routers/analytics.py`, `api/app/services/analytics_service.py`, and V6 §5.9.
