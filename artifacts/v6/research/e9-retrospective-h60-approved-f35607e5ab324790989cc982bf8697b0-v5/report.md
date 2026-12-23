# E9 V6 · Chapter 2 source, repair, JOIN, and lifecycle evidence (reconciled v5)

**Status:** `PARTIAL_GENERATION_NOT_PROMOTED`. This version reconciles E9 v2 with full-snapshot Mongo→Spark aggregation, current R1 transformation, and live Commerce attempt-history acceptance. E9 v2's canonical label/cohort calculations and per-order G0/E1 comparisons are retained because they are independent of the clean-geography estimator; its old repair/geography section is superseded here.

## Source, review labels, and H=60 coverage

The source inventory, review parsing steps, H=60 cohort splits, `S_A`/`S_B` counts, label distributions, and source-level integrity tables are carried forward from the validated [E9 v2 baseline](source_csv_baseline_report.md). The frozen label policy still selects the first valid response. The test analysis remains retrospective and partially exposed; this reconciliation does not call it an independent prospective evaluation.

## Full-snapshot MongoDB → Spark join

The independent child branches are grouped by `order_id` before left join. The full source has 99,441 orders and retains 99,441 unique rows after the join. Item/payment/review source rows are 112,650 / 103,886 / 99,224. Price, freight, and payment totals match their source arrays exactly in BRL centavos: 1,359,164,370, 225,190,954, and 1,600,887,212, with zero mismatched orders. Empty item/payment/review arrays zero-fill; this snapshot has no null arrays, child slots, or child keys. See [Mongo→Spark v4 audit](../g0-ch2-mongo-spark-audit-20261218-v4/report.md).

## Current R1 transformation

The current deterministic rules were applied read-only to the approved full raw snapshot. Checks pass for source lineage/counts, retained order rows, unique output keys, repeatability, review preservation, and geography tier accounting. Output frames contain 99,441 orders, 32,951 products, 3,095 sellers, 19,011 robust ZIP summaries, and 6,343 city summaries. The updated [repair log](repair_log.csv) and [geography summary](geography.json) reflect that implementation; see [R1 full-snapshot audit](../g0-ch2-r1-transform-audit-20261218-v4/report.md).

## Active-generation difference

The active registry still points to repair run `e7fb235783874f9baaf44c5084c18d6e` with code hash `4b10610306493927db08964de238bce00fe4dc9d79811c3eb3f922bdea16671a` and 99,433 clean orders. The audited workspace R1 hash is `97d04e455032c4e6b7adfb17335df0f8c14f67d5c176d74307232fdb64cd2672` and retains all 99,441 raw orders. Therefore the new R1 transformation passes as an audit, but the live approved clean generation does not yet match it. The [active-generation audit](../g0-ch2-active-repair-generation-20261218-v3/report.md) records this mismatch. The archive-safe refresh now retains the prior generation for rollback; do not report Ch2 as 100% active until the refreshed candidate is validated, Admin-reviewed, and downstream lineage is rebuilt.

## Commerce lifecycle and risk history

T36 runtime PASS in the isolated stack: checkout committed with the scorer stopped; Mongo persisted three idempotent `UNAVAILABLE` attempt records with no fabricated score/SHAP; outbox retry count reached the bounded terminal state; Admin detail returned the latest attempt and history listing returned all three rows. The read-only risk-query explain uses `risk_status_score_order` for the Admin history page and `risk_order_latest_attempt` for the order detail query; the tiny isolated collection does not support deep-page conclusions. See [T36 runtime acceptance](../../commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070/acceptance.json) and [risk query explain](../../commerce/g0-ch2-risk-query-explain-20261218-v1/report.md).

## Remaining declared limits

- The R1 generation is audited but not promoted. The repair runner now archives and verifies the prior approved clean generation before refresh, restores it on build failure, and Admin approval records the repair run/code hash. This rollback-safe path is unit-tested but has not been run against the active registry; downstream lineage still needs refresh after approval.
- Cohort month/time convention is `America/Sao_Paulo`; Olist's source timestamp timezone remains `BLOCKED_REFERENCE`.
- The retrospective protocol is still `draft` and test exposure `partially_exposed`, per the existing protocol metadata. This reconciliation does not alter that status.
- T25 synthetic tests cover null arrays/child slots/keys, which do not occur in the current raw snapshot.

Machine-readable consolidated checks and lineage are in [data_quality_report.json](data_quality_report.json), [reconciliation checks](chapter2_reconciliation_checks.csv), and [manifest](e9_manifest.json). The prior repair-rule and geography source reports remain alongside this revision with `_e9v2` names for traceability.
