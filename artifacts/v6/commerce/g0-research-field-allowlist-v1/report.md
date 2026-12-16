# G0 · Research artifact field allowlists v1

**Status:** `PARTIAL_V6`. Curated projections and response sanitizers now cover the primary ML/XAI/MapReduce artifact endpoints and quality repair log. Source review only; tests, builds, Mongo access, benchmark runners, and UI runtime were not run.

## Implemented

- Added a collection-to-projection registry and response sanitizers for `experiment_results`, `shap_summary`, `mapreduce_benchmarks`, `mapreduce_results`, `week7_experiments`, `pipeline_benchmarks`, and `api_benchmarks`.
- Mongo results and local JSON/checkpoint fallbacks pass through the same sanitizer. Unregistered collections fail closed in the generic Research artifact reader.
- Experiment responses keep run-level table metrics and precision-recall points; they drop hyperparameters, full validation/test metric objects, calibration bins, and arbitrary fields. Pairwise comparisons are limited to aggregate estimates and test counts.
- XAI responses drop per-order beeswarm records and order IDs, strip `example_order_ids`, and return only the fields needed by the charts/tables. The dependence plot retains sampled feature value, SHAP value, and binary outcome fields used by the chart.
- MapReduce responses keep benchmark aggregates and the J2/J3/J4 summaries used by the UI. J1 ZIP-level rows are omitted. Benchmark run output is limited to engine, scale, timing, and memory metrics.
- Quality repair-log reads project the known rule fields. Profiling report responses expose the report basename rather than an absolute local path.

## Remaining limits

- This is an API response allowlist, not a MongoDB-enforced per-protocol data view. Runtime Mongo permissions have not been checked.
- Materialized stats/geo/seller reads, R table files, Spark History, and E1/E8 research artifacts still need dedicated field-purpose review and consistent lineage checks.
- Dependence SHAP still returns sampled values with their outcome label. Review and reduce sampling/geographic/time precision for each approved Olist research protocol before serving those data.
- Legacy artifact provenance is not upgraded by this change. The source approval/lineage gate and this field filter are separate controls.
- No tests, builds, data runners, DB operations, or browser runtime were run. Static source review and `git diff --check` are not runtime acceptance.

## Changed areas

`api/app/research_views.py`, `api/app/services/analytics_service.py`, `api/app/services/quality_service.py`, and V6 §5.9 documentation.
