# G0 · SHAP approved-source lineage gate v1

**Status:** `PARTIAL_V6`. `/xai/global` and `/xai/validation` now require the active approved Olist source lineage. Legacy summaries and summaries without matching lineage are hidden. Static source review only; tests, build, MongoDB, SHAP/E11 execution, and browser acceptance were not run.

## Implemented

- Both SHAP routes resolve the approved source context before reading cache or artifacts and include its generation in the cache key.
- Mongo queries require all six approved source-lineage fields. Local JSON fallback checks the same fields before sanitization.
- The API projection and sanitizer preserve only the six allowlisted lineage fields for SHAP documents.
- `shap_batch.py` carries source lineage from model metadata into new summary artifacts only when all required values and approval constraints validate. It does not infer lineage from `data_version`.
- Cache namespaces changed to prevent reuse of pre-gate responses.
- V6 §5.9 records the filter and its remaining limitations.

## Remaining limits

- Existing SHAP bundles and `shap_summary`/`xai_validation` artifacts have no validated source lineage and are therefore not served by these endpoints.
- `explain_eval.py` does not yet bind its E11 output to a source lineage or protocol namespace; `/xai/validation` remains unavailable until that producer is upgraded and a new approved artifact is generated.
- Source lineage is not a per-protocol feature namespace. Matching the active source manifest alone does not establish feature-contract or model-release approval.
- The approved-source registry remains an external readiness prerequisite. No approval was created and no artifact was regenerated.
- The earlier aggregation floor is not anonymity or differential privacy. Raw SHAP samples remain in persisted/local artifacts outside these API response controls.
- Runtime, tests, build, Mongo privilege checks, and browser acceptance remain unverified.

## Changed areas

`api/app/research_views.py`, `api/app/routers/analytics.py`, `api/app/services/analytics_service.py`, `02_spark/shap_batch.py`, and V6 §5.9.
