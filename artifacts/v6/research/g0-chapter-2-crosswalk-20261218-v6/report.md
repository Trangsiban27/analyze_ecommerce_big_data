# V6 Chapter 2 acceptance crosswalk · 2026-12-18 (v6)

**Overall status:** `PARTIAL` — do not claim 100% while the active clean generation differs from the current audited R1 transform. Protocol `draft`/test `partially_exposed` and T41 `BLOCKED_REFERENCE` are recorded research limits, not implementation blockers for this chapter.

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

## Remaining actions for a 100% active-generation claim

1. Run the refreshed R1 repair workflow. It archives the currently approved clean generation before any overwrite and restores that generation if the candidate build fails.
2. Review the pending generation in Admin using its repair run ID, code SHA-256, and collection counts; approval audit now binds those fields to the decision.
3. After approval, rebuild clean features/precompute and republish or rebind labels/splits to the new repair run; verify downstream readers fail closed until lineage matches.
4. Re-run the active-generation audit and update E9/crosswalk with the approved pointer. Keep protocol `draft`/`partially_exposed`, T41 `BLOCKED_REFERENCE`, and E19 `NOT_EVALUABLE_YET` visible as broader research limits.

The next generation is not promoted by this audit. Previous clean outputs and the approved Olist snapshot were not modified during the read-only audits; the new refresh path has not yet been run against the live registry.

## Evidence index

- Reconciled quality report: [E9 v6](../e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v6/report.md)
- Full Mongo→Spark aggregation: [v4 report](../g0-ch2-mongo-spark-audit-20261218-v4/report.md)
- Current R1 transformation: [full-snapshot audit](../g0-ch2-r1-transform-audit-20261218-v4/report.md)
- Live repair pointer/code comparison: [active-generation audit](../g0-ch2-active-repair-generation-20261218-v3/report.md)
- Labels/splits publication and API read: [publication](../g0-v6-label-split-mongo-publish-20261218-v1/report.md), [read acceptance](../g0-v6-snapshot-read-acceptance-20261218-v1/acceptance.json)
- Commerce boundary and lifecycle: [RBAC](../../commerce/g0-ch2-commerce-rbac-boundary-20261218-v2/acceptance.json), [T33](../../commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json), [T36](../../commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070/acceptance.json), [risk query plan](../../commerce/g0-ch2-risk-query-explain-20261218-v1/report.md).

See [machine-readable checks](acceptance.json) and [manifest](manifest.json). `T41` source timezone attestation remains `BLOCKED_REFERENCE`; the agreed cohort timezone convention is `America/Sao_Paulo`.
