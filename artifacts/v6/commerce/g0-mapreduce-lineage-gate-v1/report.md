# G0 · MapReduce source-lineage gate v1

**Status:** `PARTIAL_V6`. `/mapreduce/results` now reads only artifacts matching the active approved Olist source lineage. Existing MapReduce JSON and Mongo outputs do not carry that lineage, so they are intentionally hidden. Static source review only; tests, build, MongoDB, benchmark execution, and browser acceptance were not run.

## Implemented

- The route resolves the approved source before serving results and includes its generation in the cache key.
- Mongo reads for `mapreduce_benchmarks` and `mapreduce_results` require all six approved source-lineage fields. The projection includes those fields for filtering; the response sanitizer still omits lineage metadata from the UI payload.
- JSON fallback requires the top-level artifact to match the same lineage before sanitizing any rows.
- Missing or legacy lineage returns an unavailable response instead of presenting stale output as current.
- V6 §5.9 records the gate and the producer dependency.

## Remaining limits

- The checked-in `04_ml/output/mapreduce_results.json` and `mapreduce_benchmarks.json` were generated without source lineage and are now suppressed.
- `mapreduce/benchmark.py` still reads source collections without binding the run to an approved source snapshot and writes output without lineage. Upgrade and review that producer before regenerating or serving MapReduce artifacts.
- No approved source snapshot, runtime Mongo permission, benchmark run, regression, or browser acceptance was verified in this phase.
- Source lineage does not establish protocol-specific namespace approval or anonymity of aggregate geography and category results.

## Changed areas

`api/app/research_views.py`, `api/app/routers/analytics.py`, `api/app/services/analytics_service.py`, and V6 §5.9.

## Follow-up

The producer dependency recorded above was addressed in [MapReduce producer lineage v1](../g0-mapreduce-producer-lineage-v1/report.md). The benchmark runner now validates the active approved raw/repair/feature generations, filters its inputs, and writes matching lineage metadata. The stored legacy files remain unavailable until regenerated from an approved source.
