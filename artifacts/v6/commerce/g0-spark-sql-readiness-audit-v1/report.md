# Spark SQL dashboard re-enable readiness audit v1

## Kết quả

- Keep `/stats/spark-sql` fail-closed. The current query producer filters only on `source_collection`, globally overwrites the same aggregate collections for raw and clean, and appends timings without source/query-run lineage or a completion marker. The dormant API reader infers sources from old aggregate rows and likewise filters only by source name.
- A safe producer/read contract would require approved physical source resolution, exact feature/source lineage, generation-scoped output storage, one completed query-run marker, exact read/cache predicates, and a clear response status for missing or partial runs.
- Governance remains incomplete for these seven outputs: no protocol namespace/data view is approved, and monthly/state/payment aggregate cell suppression policy is absent. Source lineage by itself is insufficient to expose them.
- No aggregate producer, API reader, Mongo output, or source data was changed in this audit.

## Kiểm tra

- Read-only cross-file review of `02_spark/queries.py`, API route/service/schema, and V6 research allowlist contract.
- No tests, build, Spark job, Mongo read, or Mongo write was run.

## Quyết định cần có trước khi mở lại

1. Approve a research protocol/data view naming permitted query outputs and purposes.
2. Set and register a minimum cohort/cell suppression rule for monthly, state, and payment aggregates.

Until both are defined, continue returning HTTP 503 from the endpoint.
