# Chapter 2 §2.8–2.9 Commerce gate crosswalk v3

**Status:** PARTIAL — the latest isolated runtime evidence now closes the prior live webhook replay, review retry, Mongo service-grant, cross-database isolation, and Olist cohort leakage gaps. A remaining §2.8 contract gap is that risk retries overwrite one assessment document per order instead of retaining a record for each attempt. The overall Chapter 2 also still has non-Commerce data-pipeline and timestamp-attestation gaps listed below.

**Assessment date:** 2026-12-18 ICT  
**Runtime source baseline:** 619f1d96c5695f86bbbb45dc5739da9abc859a57  
**Safety scope:** Commerce mutations were confined to isolated Compose projects. The boundary audit is read-only. Neither audit modified the shared Commerce database or the approved Olist source.

## §2.8 — Commerce data boundary and stored records

| Requirement | Evidence | Assessment |
|---|---|---|
| Commerce and Olist research use separate namespaces; research is read-only | Live boundary v2 shows four Commerce principals confined to their own database; cross-database reads denied; Analytics API uses read-only Olist principal; the current COMPLETE snapshot remains readable; a live Commerce order has zero matches in Olist raw, labels, and split membership. | PASS for the inspected runtime and snapshot. |
| Checkout stores the server-priced amount and currency | T31 isolated runtime rejects forged client totals (HTTP 400). T42 reconciles the stored 15,700 BRL minor-unit total to the server quote; T33 latest run reconciles the order/payment state. | PASS for exercised BRL checkout. Tax, discounts, and currency conversion are not exercised; current commerce path is BRL-only. |
| Payment/webhook metadata is validated and does not expose card data | T40 privacy/schema regressions reject card/CVV fields. Latest T33 isolated run rejects invalid HMAC (401) and amount mismatch (409) without mutation, accepts a valid callback, and reconciles payment/order events. | PASS for captured callback and data-contract cases. |
| Each risk assessment attempt retains its own model/version/as-of/outcome metadata | T36 isolated outage demonstrates fail-open checkout and a final UNAVAILABLE assessment with empty score/SHAP fields. Current implementation in services/order/risk.py keys risk_assessments by order ID and upserts on retry; attempt_count reflects the latest attempt, while prior attempt records/details are overwritten. | PARTIAL — fails the literal “each attempt stores” contract until attempt-level history is persisted and tested. No evaluated bundle or online-quality claim is made. |
| Keys and query indexes match measured workload | T32 validates per-customer checkout idempotency and one-unit reservation behavior. Commerce explain v1 captures catalog/customer/order list query plans; small customer/order fixture sizes make deep-page measurements NOT_ENOUGH_DATA. Risk-score query plan is not captured by that explain artifact. | PARTIAL for full workload/index coverage. |

## §2.9 — Commerce lifecycle invariants

| Invariant | Evidence | Assessment |
|---|---|---|
| One idempotent checkout per customer/key and no double reservation | Isolated T32 two-customer race against one available unit yields exactly one CONFIRMED and one CANCELLED order; stock changes from 1/0/1 to 0/0/0; same-key retry returns the same order; changed-payload retry conflicts; each customer has one order. | PASS for the tested one-unit concurrency case. |
| Server-calculated totals; client cannot override | T31 forged-total request receives HTTP 400; T42 matches persisted total to quote. | PASS for captured paths. |
| Payment webhook authentication and replay/idempotency | Latest live T33 run validates invalid signature and wrong amount without changing pending state; a valid signed event creates one PaymentSucceeded event; identical provider-event replay returns duplicate=true and event count remains 1; reusing the event ID with changed payload returns 409 without mutation. | PASS for captured real-order sandbox scenarios. |
| Valid status progression is audited and unsafe transitions are rejected | T42 reconciles CONFIRMED→SHIPPED→DELIVERED with STAFF actor and audit/event correlation; isolated T34 returns 409 for direct delivery before shipment. Route and source tests constrain the allowed transitions. | PASS for these routes and states; explicit live attempts against CANCELLED→DELIVERED and REFUNDED→PAID are not part of captured runs. |
| Review requires an eligible owner and follows one-review retry policy | T35 runtime covers non-owner, pre-delivery, and malformed-score denials; T42 completes a delivered-order review. Latest T33 runtime creates a delivered review, retries identical content with the same review ID, rejects changed content, and reconciles exactly one ReviewSubmitted event. | PASS for captured single-review policy and retry scenarios. |
| Commerce rows cannot enter Olist research splits | Boundary v2 hashes a live Commerce order and finds zero matches in approved Olist raw, labels, and split membership. | PASS for the inspected order and published snapshot. |
| AI timeout/outage does not block checkout/payment or return scores/SHAP | T36 isolated scorer-outage run completes checkout/payment, reaches UNAVAILABLE after bounded retries, and returns no score/SHAP. | PASS for fail-open fixture; evaluated model release is not claimed. |
| Currency is explicit; no silent conversion | T42 reconciles an explicit BRL order/payment amount in minor units. | PASS for the BRL-only flow; no multi-currency feature is claimed. |

## New decisive evidence

The latest T33 run, d2fa483d-d625-4a40-953d-8977dead1045, passed all ten checks on the isolated webhook stack. It covers a real customer order, a pending payment created through the service, invalid-signature and wrong-amount denial without state mutation, safe Admin monitoring projection, a valid signed callback, one successful payment event, identical event replay, changed payload under the same event ID, and delivered-order review retry/conflict. The manifest records shared_commerce_db_accessed=false.

The live boundary audit v2 is read-only and passes all five named checks: Analytics API uses the read-only Olist principal; the complete research snapshot is readable; cross-database reads are denied; four Commerce service principals stay inside their assigned databases; and the observed Commerce order is absent from Olist raw, labels, and split membership.

## Remaining Chapter 2 scope gaps outside, or beyond, this Commerce crosswalk

1. §2.6 R1 currently has a full-snapshot Spark transformation audit with row preservation, keys, repeatability, geography tiers, and review retention, but that audit is explicitly read-only. Its transformed outputs were not promoted; the approved clean collections remain the previous generation. The new repair policy therefore needs a separately versioned generation and approved promotion before claiming the live clean source follows it.
2. §2.5 has full Mongo→Spark raw fidelity/cardinality/amount evidence, but this is not the same as executing and accepting every production item/payment/review aggregation JOIN across the full snapshot; T25 full-source JOIN evidence remains open.
3. Source timestamps remain naive and no authoritative source-owner timezone attestation exists. Cohort labels record America/Sao_Paulo as the agreed calculation convention, while the raw timestamp interpretation remains BLOCKED_REFERENCE. Do not call this assumption a verified source fact.
4. The protocol attached to the retrospective cohort artifacts remains draft/partially exposed; this is not a locked independent evaluation protocol.
5. The risk-assessment attempt-history contract above must be implemented and accepted; a bounded retry count alone does not preserve each attempt’s model lineage and outcome.
6. E19 remains NOT_EVALUABLE_YET until H=60 observation data mature. This is an explicitly accepted external/data-age condition, not a software PASS.

The label/split snapshot itself is durable and versioned: 99,441 labels, 125,285 split memberships, and one COMPLETE quality marker were published under the scoped publisher identity. The API read acceptance confirms the complete snapshot is readable. This closes the previous §2.2 publication/read gap but does not retroactively promote the new R1 transformed generation.

## Evidence index

- Latest live webhook/review replay: [test report](../t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json), [manifest](../t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/manifest.json).
- Latest live Mongo RBAC and source boundary: [acceptance](../g0-ch2-commerce-rbac-boundary-20261218-v2/acceptance.json), [manifest](../g0-ch2-commerce-rbac-boundary-20261218-v2/manifest.json).
- Checkout concurrency and negative routes: [T30/T31/T32/T34/T35 runtime report](../ch2-commerce-runtime-runs/e34a6afe-c1dd-481e-938a-1926e8072c8c/test_report_v1.json).
- Order happy path: [T42 report](../t42-isolated-ui-stack-runs/8a93b4db-c8cf-42b1-9b09-3544dc5fdb44/test_report_v6.json).
- AI outage/fail-open: [T36 report](../t36-risk-fail-open-runs/e868213a-673c-4824-925e-c0d35abad1ad/test_report_v1.json).
- Review and order-state regression records: [T35 audit](../g0-t35-review-eligibility-v1/report.md), [T34 audit](../g0-t34-order-state-v1/report.md).
- Workload explain: [Commerce explain](../g0-commerce-explain-v1/report.md).
- Chapter 2 raw Spark audit: [Mongo→Spark report](../../research/g0-ch2-mongo-spark-audit-20261218-v2/report.md).
- Chapter 2 R1 audit: [full-snapshot read-only report](../../research/g0-ch2-r1-transform-audit-20261218-v1/report.md).
- Published labels/splits: [publication report](../../research/g0-v6-label-split-mongo-publish-20261218-v1/report.md), [API read acceptance](../../research/g0-v6-snapshot-read-acceptance-20261218-v1/acceptance.json).
- Prior Commerce crosswalk: [v2 report](../g0-chapter-2-commerce-crosswalk-20261218-v2/report.md).
