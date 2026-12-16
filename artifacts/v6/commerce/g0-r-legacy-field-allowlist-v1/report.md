# G0 · Legacy R summary field allowlist v1

**Status:** `PARTIAL_V6`. `/stats/r` now emits only the aggregate fields used by the current UI. It no longer enumerates arbitrary CSV/JSON files or returns whole model/test rows. Source review and static checks only; tests, builds, R execution, and browser runtime were not run.

## Implemented

- Restricts summary reads to four named JSON outputs: descriptive overview, model comparison, DeLong comparison, and Scenario B M1 logistic odds ratios.
- Keeps only the fields needed by the overview and UI tables. The DeLong response omits run IDs and other unused metadata; odds-ratio rows are limited to logistic GLM, M1, Scenario B, excluding intercept and grouped category terms.
- Rejects nested/non-scalar values, non-finite numbers, and strings longer than 256 characters; limits result rows to 200 and displayed odds ratios to 12.
- Removes the generic listing of all `.csv`/`.json` filenames and byte sizes from the response.
- Marks the result `LEGACY_UNVERIFIED` in the API and UI. The current files have no shared run completion marker, content hash manifest, or approved-source lineage, so they are not V6 evidence.

## Remaining limits

- This change narrows the response but does not add a run-level marker or bind legacy R results to the approved source registry. Keep the endpoint explicitly legacy until a reproducible, lineage-bound R run is available.
- Other R tables are not exposed by this summary endpoint; exposing them requires their own field-purpose review and, where relevant, cohort suppression.
- Runtime Mongo privileges, tests/builds, R regeneration, and browser acceptance were not verified.

## Changed areas

`api/app/services/analytics_service.py`, `web/src/pages/AnalyticsRoadmapPage.tsx`, and V6 §5.9.
