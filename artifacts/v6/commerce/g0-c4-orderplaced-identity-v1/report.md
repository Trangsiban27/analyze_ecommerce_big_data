# Commerce OrderPlaced identity gate

**Ngày:** 2026-12-16  
**Trạng thái:** Source guard added; Spark/Mongo runtime `NOT_VERIFIED`.

## Thay đổi

- The batch rejects outbox rows with blank `event_id`, rejects blank `order_id` on `OrderPlaced`, and rejects one `event_id` reused with conflicting projected content. Exact projected duplicates remain deduplicated.
- A placed order enters Commerce metrics only when its `OrderPlaced` rows agree on `source_system`, have one consistent snapshot, and provide a usable placement timestamp. Excluded invalid-source/snapshot/timestamp counts are recorded in the run manifest and surfaced by the Admin monitoring API/UI.
- Source matching is exact after a concrete denominator review; padded values such as `" commerce_demo "` are excluded and counted as invalid. The raw union is materialized before validation, and the manifest denominator is checked against the resulting order snapshots.
- `input_kind` is accepted only when every `OrderPlaced` row agrees on `COMMERCE_DEMO` or `SIMULATED_INPUT`. Missing, unrecognized, or conflicting values map to `UNKNOWN`; those orders remain visible in their own aggregate bucket and cannot enter eligible review labels or E19 drift.
- Risk summaries and monthly risk operations use the normalized order `input_kind`. The dashboard labels `UNKNOWN` explicitly and explains its maturity denominator.
- Historical manifests without source-integrity metadata now show an explicit “not verified by this phase” warning in the monitoring UI.

## Verification and limits

- Python AST parsing and `git diff --check`: passed.
- No tests, build, Spark batch, Mongo access, or artifact regeneration was performed.
- The guard fails the current batch on malformed event identity; it does not repair source records. Runtime duplicate/conflict counts remain unknown until a later approved batch run.
