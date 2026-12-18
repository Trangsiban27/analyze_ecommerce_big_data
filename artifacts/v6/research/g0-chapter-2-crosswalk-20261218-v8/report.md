# V6 Chapter 2 acceptance crosswalk · v8

**Status:** `PARTIAL` · implementation/data gates `11/12` · completion `98%`.

## Section-by-section

| Section | Requirement | Status | Evidence summary |
|---|---|---|---|
| §2.1 | Nguồn và snapshot Olist | PASS | Full-snapshot source inventory, counts and arrays reconcile; Olist snapshot lineage remains approved. |
| §2.2 | Collections, keys và dataset có version | PENDING | Labels/splits are complete and readable; derived clean feature and four read models must match the active repair run. |
| §2.3 | Schema, document keys và indexes | PASS | R1 key/index audit passes; query-plan claims are limited to observed workloads. |
| §2.4 | Label canonical, cohort H=60 | PASS | Retrospective canonical labels and Sao Paulo cohort convention are reproduced on the approved repair generation. |
| §2.5 | JOIN cardinality and conservation | PASS | Child arrays are reduced before LEFT JOIN; order counts and monetary totals are conserved on the full snapshot. |
| §2.6 | R1 deterministic repair | PASS | Current full-snapshot transform matches the approved active clean generation by run, code hash, counts and indexes. |
| §2.7 | Quality reporting and lineage | PENDING | E9 reports raw/dedup geolocation sensitivity and data-quality limits; derived outputs still require current lineage. |
| §2.8 | Commerce namespace and risk records | PASS | RBAC boundary and immutable risk-attempt runtime evidence are present. |
| §2.9 | Commerce lifecycle invariants | PASS | Current isolated runtime acceptance passed for checkout, webhook, risk and UI scenarios. |

## Remaining gate

The only failing gate is `clean_features_and_four_read_models_match_current_generation`. The approved R1 generation is `08901c8f5be346f9825c966a4f36670d`; current derived outputs are 96,470 feature/order-view rows, 410 route rows, 2,970 seller rows, and 1,272 geography rows, and their registry pointers do not bind them to the active repair run. Current R1 clean orders contain 99,441 rows. Rebuild the feature collection and all four read models with separate collection-scoped writers, then rerun the downstream read-only audit. Do not overwrite raw or clean source collections.

Auto-review rejected provisioning these two persistent Mongo users/roles because this security-boundary change did not have explicit authorization. No publisher identity or role has been created. The prepared configuration is in the worktree for review; the write/rebuild gate stays pending until explicitly authorized.

The T30–T35 runner was freshly re-executed with its current SHA and passed 41 checks. A later attempt initially stopped at its one-unit fixture precondition after the earlier run had consumed that isolated fixture; the fixture was replenished by one audited Admin adjustment in the isolated demo, then the current runner passed. The adjustment audit is in `artifacts/v6/commerce/ch2-commerce-fixture-reset-audits/011de8ac-aed5-42cf-b43e-a262cf595b66/audit.json`. A separate 31/32 report used a different dirty runner hash and is not treated as evidence for the current runner.

## Study limits, stated separately from implementation completion

- E9 is retrospective; protocol lock remains `draft` and test independence `partially_exposed`.
- Source timestamp timezone attestation remains `BLOCKED_REFERENCE` (T41); the agreed cohort convention is `America/Sao_Paulo`.
- E19 online monitoring remains `NOT_EVALUABLE_YET` until an eligible cohort reaches the H=60 maturity boundary.
- The geography audit reports `14,175` ZIP profiles moving between raw and exact-deduplicated centroids; `12` move by more than 100 km and the maximum is `1,403.330 km`. These are sensitivity findings, not geolocation accuracy estimates.

## Machine-readable checks and evidence hashes

See `acceptance.json` and `manifest.json` in this directory. A failed required check forces `PARTIAL`; the overall status is computed using `all(checks.values())`.
