# T39 · Consistent raw and feature source pairing

**Status:** `PARTIAL_V6`. Paired research reads now resolve raw and feature collections from one selected source. Approved manifest/hash verification and field allowlists remain open. This phase was reviewed from source only; tests, builds, and runtime acceptance were not run.

## Implemented

- Added `resolve_research_collections()` to choose the feature source once and derive its matching raw source. `orders_view` is paired only when its rows identify exactly one supported raw collection. Missing or empty raw/feature collections fail closed.
- Overview KPI, order detail, and geo overview use the shared resolver. Order detail reads features from that selected feature collection, including when the selection is `orders_view`.
- Geo overview uses `route_matrix` only when its `source_collection` matches the selected raw source. A legacy or mismatched precompute falls back to aggregating the selected raw collection.
- New route-matrix precomputes carry `source_collection`, and the precompute command rejects unsupported or mismatched raw/feature collection pairs. Existing route-matrix records without lineage will use the raw aggregation fallback until regenerated.
- The V6 spec now records the paired paths and distinguishes them from feature-only/raw-only routes.

## Remaining limits

- Collection availability and `orders_view.source_collection` do not prove content identity, an approved snapshot, a pinned `data_version`, or a manifest/hash. A same-named collection may still contain stale or altered records.
- Feature-only and raw-only endpoints retain their separate resolvers. Other precomputed views, including geo grid and seller aggregates, are not brought under this pairing change.
- Research field allowlists and purpose-scoped data views are not enforced by this helper. T39 source provenance remains `NOT_VERIFIED`.
- Runtime behavior and performance after the legacy `route_matrix` fallback were not evaluated.

## Changed areas

Research collection resolution, KPI/order/geo service reads, route-matrix provenance during Spark precompute, and V6 source/RBAC status documentation.
