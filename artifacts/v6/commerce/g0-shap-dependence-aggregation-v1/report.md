# G0 · SHAP dependence aggregation v1

**Status:** `PARTIAL_V6`. The `/xai/global` API no longer returns sample-level dependence points or their outcome labels. It groups numeric feature values and SHAP values into coarse aggregates for the chart. This is an API output reduction; it does not upgrade artifact lineage or establish anonymity. Static review only; tests, builds, model execution, Mongo reads, and browser acceptance were not run.

## Implemented

- Restricts dependence features to the supported numeric feature allowlist and uses server-owned feature labels.
- Reads at most 2,000 source points per feature, drops invalid/non-finite values, sorts by feature value, and groups into at most 20 quantile-like chunks.
- Omits groups smaller than 20 source points. Returns only mean feature value (2 decimals) and mean SHAP (4 decimals); removes `y_true`, risk score, color feature, and row-level values.
- Updated the chart to show a single aggregate scatter series without coloring points by actual outcome, with a caption explaining aggregation.
- Applies the same sanitizer to Mongo and local JSON fallback responses.
- Bumped the `/xai/global` cache namespace so previously cached per-point responses cannot be served under the new response contract.

## Remaining limits

- The minimum group size counts sampled orders, not independent customers, and is not a k-anonymity or differential-privacy guarantee.
- SHAP artifacts are still not bound to the currently approved source manifest or a per-protocol feature namespace at `/xai/global`. The endpoint can still serve legacy artifact values.
- Coarsening happens in the API. Raw dependence samples remain in local `shap_summary.json` and persisted `shap_summary` documents; direct Mongo/local-file access remains outside this response control.
- Tests, builds, Spark/SHAP reruns, Mongo runtime, and browser acceptance were not run.

## Changed areas

`api/app/research_views.py`, `web/src/components/XaiGlobalTab.tsx`, and V6 §5.9.
