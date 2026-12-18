# V6 Chapter 2 acceptance crosswalk · v10

**Status:** `PASS_IMPLEMENTATION_SCOPE` · implementation/data gates `18/18` · completion `100%`.

## Section-by-section

| Section | Requirement | Status | Evidence summary |
|---|---|---|---|
| §2.1 | Nguồn và snapshot Olist | PASS | Full-snapshot source inventory, counts and arrays reconcile; Olist snapshot lineage remains approved. |
| §2.2 | Collections, keys và dataset có version | PASS | Versioned labels/splits are readable; clean feature and four read models match the active repair run. |
| §2.3 | Schema, document keys và indexes | PASS | R1 key/index audit passes; query-plan claims are limited to observed workloads. |
| §2.4 | Label canonical, cohort H=60 | PASS | Retrospective canonical labels and Sao Paulo cohort convention are reproduced on the approved repair generation. |
| §2.5 | JOIN cardinality and conservation | PASS | Child arrays are reduced before LEFT JOIN; order counts and monetary totals are conserved on the full snapshot. |
| §2.6 | R1 deterministic repair | PASS | Current full-snapshot transform matches the approved active clean generation by run, code hash, counts and indexes. |
| §2.7 | Quality reporting and lineage | PASS | E9 reports raw/dedup geolocation sensitivity; feature artifact and derived outputs bind to current lineage and code. |
| §2.8 | Commerce namespace and risk records | PASS | RBAC boundary and immutable risk-attempt runtime evidence are present. |
| §2.9 | Commerce lifecycle invariants | PASS | Current isolated runtime acceptance passed for checkout, webhook, risk and UI scenarios. |

## Implementation/data acceptance

All required technical and data gates pass. The active repaired generation is `08901c8f5be346f9825c966a4f36670d`. Feature rows and four precomputed read models are bound to that repair and feature run `d1e9ab9c4d4d463ab810c05988f0f04f` / precompute run `7ec220ef88404e18a40fcee582a8fc8e`. Counts are `{"agg_sellers": 2970, "geo_grid": 1264, "order_features_clean_orders": 96478, "orders_view": 96478, "route_matrix": 410}`. The Parquet feature output contains 18 files (13,289,136 bytes); its manifest digest and feature/precompute code hashes match the Mongo registry pointers. Dedicated publisher roles are verified to have collection-scoped grants without raw or clean-source writes.

The T30–T35 runner was freshly re-executed with its current SHA and passed 41 checks. The isolated fixture reset used before this run is recorded at `artifacts/v6/commerce/ch2-commerce-fixture-reset-audits/011de8ac-aed5-42cf-b43e-a262cf595b66/audit.json`. A separate 31/32 report used a different runner hash and is superseded; it is not counted as current acceptance evidence.

## Study limits, stated separately from implementation completion

- E9 is retrospective; protocol lock remains `draft` and test independence `partially_exposed`.
- Source timestamp timezone attestation remains `BLOCKED_REFERENCE` (T41); the agreed cohort convention is `America/Sao_Paulo`.
- E19 online monitoring remains `NOT_EVALUABLE_YET` until an eligible cohort reaches the H=60 maturity boundary.
- The geography audit reports `14,175` ZIP profiles moving between raw and exact-deduplicated centroids; `12` move by more than 100 km and the maximum is `1,403.330 km`. These are sensitivity findings, not geolocation accuracy estimates.

## Machine-readable checks and evidence hashes

See `acceptance.json` and `manifest.json` in this directory. A failed required check forces `PARTIAL`; the overall status is computed using `all(checks.values())`.
