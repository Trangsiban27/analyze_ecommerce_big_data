# G0 · Experiment results read lineage gate v1

**Status:** `PARTIAL_V6`. `/experiments` now serves only results bound to the active approved Olist source, clean feature run, and repair run. Existing experiment outputs do not carry all required metadata and are intentionally hidden. Static source review only; tests, build, MongoDB, model training, and browser acceptance were not run.

## Implemented

- The route resolves the approved `clean_orders` source with registered feature and repair generations before reading artifacts or cache.
- Mongo reads require six source-lineage fields plus `feature_run_id` and `repair_run_id`; the Mongo projection carries these only for query filtering.
- Local JSON and `best.pt` checkpoint fallback require top-level metadata matching the active source, feature, and repair runs.
- The cache namespace was versioned and scoped to the resolved generation.
- V6 §5.9 records the gate and remaining producer dependencies.

## Remaining limits

- Existing `experiment_results` Mongo rows, JSON, and checkpoint summaries without matching metadata are hidden.
- `train_spark.py` and its output writers must bind feature/split inputs to the approved source and emit this metadata before results are available again.
- Historical Week 7 output remains hidden until regenerated through its source-bound producer.
- No approved source snapshot, runtime Mongo privilege, training run, test/build, or browser acceptance was verified in this phase.

## Follow-up

The primary training producer was updated in [Experiment results producer lineage v1](../g0-experiment-producer-lineage-v1/report.md). It now validates active raw/clean feature Parquets and split provenance, then writes matching source, feature, and repair metadata. Stored historical outputs are still hidden until retrained.

Week 7's E6 reference to these experiment summaries is now generation-checked by the [Week 7 producer lineage phase](../g0-week7-producer-lineage-v1/report.md).

## Changed areas

`api/app/research_views.py`, `api/app/routers/analytics.py`, `api/app/services/analytics_service.py`, and V6 §5.9.
