# Chapter 2 §2.8–2.9 Commerce gate crosswalk v2

**Status:** PARTIAL — isolated runtime coverage now verifies the single-unit checkout race and key negative HTTP paths, in addition to the existing payment, fail-open, and T42 happy-path evidence. Full Chapter 2 acceptance is not yet demonstrated because the live Olist/Commerce source boundary and effective Commerce Mongo grants remain unverified, with some lifecycle and release cases still uncovered.

**Assessment date:** 2026-12-18 ICT  
**Code baseline for the new isolated runtime run:** 619f1d96c5695f86bbbb45dc5739da9abc859a57  
**Database safety:** new runtime evidence mutates only the isolated Compose project olist-v6-demo at 127.0.0.1:8090; it did not access the shared olist-commerce database.

## §2.8 — Commerce data boundary and stored records

| Requirement | Current evidence | Assessment |
|---|---|---|
| Commerce and Olist research data use separate namespaces; research is read-only | T39 v2 source and synthetic regressions pass source allowlists and leakage rejection. T40 Mongo principal v2 is a source audit only. The T32 runtime report confirms isolation of its own demo stack, but does not compare live Olist and Commerce databases. | PARTIAL — live database/cohort reconciliation is still unverified. |
| Checkout persists server-priced order/payment snapshots and explicit currency | T42 isolated happy path reconciles 15,700 BRL minor units with the order and successful payment. New T31 runtime requests with forged client totals receive HTTP 400. | PASS for exercised BRL checkout paths; discounts, taxes, and alternate currencies are not exercised. |
| Payment records and webhook handling avoid card data and validate provider callbacks | T40 privacy/webhook regression suite passes; T33 real-order run f7d1128c… rejects invalid HMAC (401) and wrong amount (409) without changing pending state, then accepts a fresh signed callback and reconciles CONFIRMED/SUCCEEDED. | PASS for captured privacy/signature/amount scenarios; live duplicate-event replay is not covered by this run. |
| Risk attempts remain distinct and checkout fails open when scoring is unavailable | T36 isolated scorer-outage run e868213a… keeps checkout/payment successful, records UNAVAILABLE with no score/SHAP and terminates after three attempts. The fixture explicitly reports NO_RELEASE_EVIDENCE. | PASS for fail-open behavior; no evaluated model release or online quality claim. |
| Scoped indexes, Mongo authorization, and measured read models | Source audits T40 v2 and Commerce explain v1 cover declarations and one query-plan class. No effective Commerce Mongo permission-denial/runtime inspection is in this evidence set. | PARTIAL. |

## §2.9 — Commerce lifecycle invariants

| Invariant | New and existing evidence | Assessment |
|---|---|---|
| Duplicate checkout idempotency and no double reservation | New isolated T32 race submits two customer checkouts for one unit: exactly one CONFIRMED, one CANCELLED; initial stock {on_hand:1,reserved:0,available:1} becomes {0,0,0}. Same-key exact retry returns the same order; changed-payment same-key retry returns 409. Each customer has one order. | PASS for the tested one-unit concurrent scenario. |
| Server computes totals; client cannot override | New T31 forged-total attempts return HTTP 400; T42 reconciles order total to server quote in BRL. | PASS for captured payloads. |
| Payment webhook authenticated and replay-safe | T33 real-order run verifies invalid signature/amount do not mutate state and valid callback completes. Synthetic T33 regressions cover duplicate event and event-ID payload conflict. | PARTIAL — duplicate/replay idempotency has synthetic, not live concurrent/replay reconciliation. |
| Invalid lifecycle transitions rejected; valid transitions audited | New T34 direct delivery before shipment returns 409. T42 records CONFIRMED→SHIPPED→DELIVERED, STAFF actor roles, events, audit and matching correlations. | PASS for those tested transitions; cancel/refund conflict paths are outside these runs. |
| Review only after delivered order, by owner, with valid score | New T35 runtime denies non-owner (404) and pre-delivery (409), rejects numeric 0/6/1.5 and string "5" (400). T42 creates a valid post-delivery score 5 review. | PASS for captured eligibility and schema cases. The string "5" is a type rejection, not evidence that numeric score 5 is invalid. Multiple-review/replay policy is not fully exercised in Commerce runtime. |
| Commerce rows cannot enter Olist cohort/test data | T39 source and synthetic regressions reject Commerce/mixed source provenance, post-purchase labels and source tampering. | PARTIAL — runtime Olist-vs-Commerce database/cohort reconciliation remains unverified. |
| AI errors/timeouts do not block checkout or payment, and future outcomes are not served as features | T36 isolated scorer outage completes order/payment with no score/SHAP; T37 synthetic parity and T39 source tests reject post-purchase fields. | PASS for fail-open; field leakage guard is synthetic/source-level only. |
| Currency is recorded and not silently converted | T42 order/payment reports explicit BRL, with minor-unit quote reconciliation. | PASS for the BRL-only exercised flow; no multi-currency behavior is claimed. |

## Isolated runtime evidence

Run e34a6afe-c1dd-481e-938a-1926e8072c8c reports 40/40 checks passed, zero failed, with test IDs T30/T31/T32/T34/T35. It tested invalid product/quantity/SKU/stock, client repricing, competing one-unit checkout, same-key retry/conflict, pre-shipment delivery, ownership, pre-delivery review, and malformed score values. The report explicitly states shared_commerce_db_accessed=false.

The result is strong evidence for the tested demo fixture and routes. It is not a production security audit, an all-provider payment replay test, or evidence of online model quality.

## Remaining acceptance gaps before §2.8–2.9 can be called fully verified

1. Capture effective grants and a negative unauthorized-access check for the running Commerce Mongo service principals; source bootstrap review alone does not prove a mounted Mongo volume has reconciled them.
2. Run a read-only live reconciliation proving that Commerce collections/rows are in the Commerce database and excluded from the approved Olist registry, source input, and generated split membership.
3. Exercise live duplicate payment-webhook replay/event-ID conflict and reconcile that exactly one payment/order transition and event are persisted.
4. If Chapter 2 requires full rather than MVP lifecycle coverage, add explicit cancel/refund and multi-review policy acceptance; current evidence does not claim these paths are complete.

E19 online model evaluation remains NOT_EVALUABLE_YET and T41 remains BLOCKED_REFERENCE per the existing project decision. Those are not converted into passes by these Commerce tests.

## Evidence index

- New isolated runtime: [test_report_v1.json](../ch2-commerce-runtime-runs/e34a6afe-c1dd-481e-938a-1926e8072c8c/test_report_v1.json), [manifest.json](../ch2-commerce-runtime-runs/e34a6afe-c1dd-481e-938a-1926e8072c8c/manifest.json).
- Previous §2.8–2.9 crosswalk: [v1 report](../g0-chapter-2-commerce-crosswalk-20261218-v1/report.md), superseded for T32/T30/T31/T34/T35 coverage only.
- Payment webhook: [T33 latest real-order run](../t33-real-order-webhook-runs/f7d1128c-f3c8-411a-b735-9600aeb8de87/test_report_v1.json), [T33 source/test audit](../g0-t33-payment-webhook-v1/report.md).
- AI fail-open: [T36 scorer-outage run](../t36-risk-fail-open-runs/e868213a-673c-4824-925e-c0d35abad1ad/test_report_v1.json), [T36 audit](../g0-t36-fail-open-v1/report.md).
- Data isolation: [T39 v2 report](../g0-t39-research-commerce-isolation-v2/report.md) and machine-readable audit.
- Mongo roles: [T40 v2 source audit](../g0-t40-mongo-principal-rbac-v2/report.md); no live effective-grant test is claimed.
- Happy path: [T42 isolated run](../t42-isolated-ui-stack-runs/8a93b4db-c8cf-42b1-9b09-3544dc5fdb44/test_report_v6.json).
