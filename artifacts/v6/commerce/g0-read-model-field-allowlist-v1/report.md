# G0 · Research read model field allowlists v1

**Status:** `PARTIAL_V6`. This phase adds explicit Mongo projections and response allowlists for materialized seller, geo, and Spark SQL read models. It also adds minimum cohort floors to seller and geo responses. Review and static source checks only; tests, builds, runtime Mongo access, and browser acceptance were not run.

## Implemented

- Added projections and response sanitizers for `agg_sellers`, `route_matrix`, and `geo_grid`.
- Seller list reads only the approved aggregate fields. Its minimum cohort is 10 orders in both the API and service, including the fallback aggregation path.
- Seller detail reads a minimal seller profile and only the order fields needed to calculate an aggregate over at most 200 latest delivered orders. It returns no order rows or order reference, requires at least 10 orders, and suppresses category groups below five products.
- Geo route pairs and 0.5-degree grid cells require at least 20 orders. Both Mongo projections and API sanitizers limit the fields returned.
- Spark SQL materialized rows and `query_timings` now use per-query field projections and response allowlists. The `/stats/spark-sql` route remains unavailable until aggregate lineage is established.
- Updated the seller detail UI to show aggregate metrics, and aligned the API/TypeScript response models and V6 spec.

## Remaining limits

- Floors reduce small-cohort exposure but do not anonymize data. Seller IDs, seller city/state, revenue aggregates, and coarse geography can still be linked with external information.
- These are API/query projections, not MongoDB-enforced per-protocol views. Runtime database privileges and source snapshot approval were not verified.
- R result files, Spark History, E1/E8 artifacts, SHAP dependence samples, and research protocol-specific precision still need separate field-purpose and lineage review.
- Stats overview/time-series use fixed aggregation pipelines; this phase does not enable the Spark SQL route or alter its lineage gate.
- No tests, builds, data runners, DB operations, or browser runtime were run. Static syntax parsing and `git diff --check` are not runtime acceptance.

## Changed areas

`api/app/research_views.py`, `api/app/services/geo_service.py`, `api/app/services/sellers_service.py`, `api/app/services/stats_service.py`, related API schemas/routes, `web/src/pages/SparkSqlPage.tsx`, and V6 §5.9.
