# Geo state cohort floor v1

**Ngày:** 2026-12-16  
**Trạng thái:** Source fix complete; API/runtime acceptance remains `NOT_VERIFIED`.

## Thay đổi

- `/geo/overview` state-level feature aggregates now apply `MIN_GEO_COHORT_ORDERS` (20) after grouping and before sorting/limiting.
- This aligns state rows with the existing 20-order floor for route pairs and geo-grid cells.
- No projection, metric, source selection, or lineage filter changed.

## Rà soát

- Source review confirmed the prior state pipeline lacked the floor while route/grid pipelines already applied it.
- `git diff --check`: passed.
- No tests, Mongo reads, build, or runtime checks were performed.
