# V6 Chapter 2 acceptance crosswalk · 2026-12-18

**Overall status:** `PARTIAL` — engineering evidence is substantially complete; do not claim 100% while the active clean generation differs from the current audited R1 transform and the retrospective protocol metadata remains draft.

## Section-by-section status

| Section | Requirement | Status | Evidence summary |
|---|---|---|---|
| §2.1 | Danh mục nguồn Olist | **PASS** | 9 nguồn và row counts được xác minh theo manifest; raw snapshot giữ lineage. |
| §2.2 | Collection và versioned dataset | **PARTIAL** | Raw, versioned labels/splits và COMPLETE marker được publish/read; clean R1 transform mới chưa là active generation. |
| §2.3 | Document keys và indexes | **PASS_FOR_OBSERVED_WORKLOADS** | Raw/clean keys duy nhất; workload explain đo được cho Commerce orders, risk history và latest attempt; tiny collections giới hạn kết luận deep page. |
| §2.4 | Label, review canonical, cohort H | **PASS_RETROSPECTIVE** | Canonical first-valid review, cohort H=60, split membership và label coverage khớp E1/G0; kết quả hồi cứu, protocol vẫn draft/test partially exposed. |
| §2.5 | JOIN/cardinality/conservation | **PASS** | Ba nhánh child được aggregate riêng trước LEFT JOIN; 99,441 đơn giữ nguyên, tổng price/freight/payment khớp chính xác; empty-array zero-fill được đo trực tiếp. |
| §2.6 | R1 deterministic repair | **PARTIAL_NOT_PROMOTED** | Current rules pass full-snapshot transform and repeatability checks; active approved clean collections use prior code/hash and 99,433 orders versus 99,441 in current transform. |
| §2.7 | Data quality report | **PASS_WITH_ACTIVE_GENERATION_LIMIT** | Consolidated E9 v3 includes source quality, label coverage, full Mongo→Spark join, current R1 crosswalk/geography, lineage and declared limits. |
| §2.8 | Commerce namespace and risk records | **PASS_FOR_TESTED_SCOPE** | Commerce/Olist database boundaries and grants pass; each risk retry is a separate immutable record; order detail returns latest and Admin history includes each attempt. |
| §2.9 | Commerce lifecycle invariants | **PASS_FOR_CAPTURED_SCENARIOS** | Checkout race/idempotency, server-priced totals, signed webhook replay, status workflow, review retry, and fail-open retry scenarios pass isolated runtime checks. |

## Blocking actions for a 100% active-generation claim

1. Publish the current R1 output as a versioned candidate while retaining the existing approved clean generation for rollback.
2. Add an explicit Admin review/publication pointer for the candidate generation; do not relabel the old source hash as the new repair code.
3. After candidate approval, rebuild or rebind clean feature/precompute outputs and versioned label/split lineage to the new repair run; verify downstream readers fail closed until lineage matches.
4. Re-run the active-generation audit and update E9/crosswalk with the approved pointer. Preserve protocol `draft`/`partially_exposed` and timezone `BLOCKED_REFERENCE` unless a valid prospective protocol/source-owner attestation is provided.

The next generation is not promoted by this audit. Previous clean outputs and the approved Olist snapshot were not modified during the current acceptance work.

## Evidence index

- Reconciled quality report: [E9 v3](../e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md)
- Full Mongo→Spark aggregation: [v4 report](../g0-ch2-mongo-spark-audit-20261218-v4/report.md)
- Current R1 transformation: [full-snapshot audit](../g0-ch2-r1-transform-audit-20261218-v2/report.md)
- Live repair pointer/code comparison: [active-generation audit](../g0-ch2-active-repair-generation-20261218-v1/report.md)
- Labels/splits publication and API read: [publication](../g0-v6-label-split-mongo-publish-20261218-v1/report.md), [read acceptance](../g0-v6-snapshot-read-acceptance-20261218-v1/acceptance.json)
- Commerce boundary and lifecycle: [RBAC](../../commerce/g0-ch2-commerce-rbac-boundary-20261218-v2/acceptance.json), [T33](../../commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json), [T36](../../commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070/acceptance.json), [risk query plan](../../commerce/g0-ch2-risk-query-explain-20261218-v1/report.md).

See [machine-readable checks](acceptance.json) and [manifest](manifest.json). `T41` source timezone attestation remains `BLOCKED_REFERENCE`; the agreed cohort timezone convention is `America/Sao_Paulo`.
