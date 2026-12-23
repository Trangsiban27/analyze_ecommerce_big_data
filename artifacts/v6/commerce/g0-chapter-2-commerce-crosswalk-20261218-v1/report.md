# Chapter 2 §2.8–2.9 Commerce gate crosswalk

**Status:** `PARTIAL` — V6 contains meaningful implementation and isolated runtime evidence, but not every transaction invariant in §2.9 has a runtime acceptance record. This report re-evaluates checked-in artifacts; it did not write to any Commerce database.

## Evidence scope

- Current repository commit: `619f1d96c5695f86bbbb45dc5739da9abc859a57`.
- The isolated T42 end-to-end run is bound to `72f6edf48da1cfca33bf32d8d47189f624b44403`, an ancestor of the current commit. Checkout, payment, catalog, order, review, Compose, and smoke-harness code have no intervening changes. `services/customer/main.py` gained an additional `/internal/auth/admin-or-researcher` health guard after the T42 run; that separate guard is outside the exercised purchase flow.
- T33's latest real-order webhook run is bound to `50c1ab7a22f08ca25b91fdf0adf279ef6951cdd0`, also an ancestor. T36's real fail-open/outage runs are isolated; they prove the reported scenario only.
- The earlier reports explicitly marked partial are not promoted based solely on source review or unit tests.

## §2.8 Commerce data model and boundaries

| Requirement | Evidence | Assessment |
|---|---|---|
| Commerce is distinct from Olist research data; research access is read-only | T39 v2 source and regression suite reject Commerce or mixed-source Parquet from Olist splits and constrain Spark source selection. Olist/Mongo roles are collection-scoped in the T40 source audit. | `PARTIAL`: code and synthetic separation regressions pass; no full live cross-database read/write authorization reconciliation in this evidence set. |
| Checkout preserves server-priced item/amount/currency snapshots | T31 source audit and the T42 isolated run reconcile server quote 15,700 BRL to the persisted final order. | `PARTIAL`: valid E2E path passes; client total tampering/rejection is source-only here. |
| Sandbox payment uses provider/event/idempotency controls and stores no card data | T33 real-order v3 run passes fresh signed callback, invalid HMAC and amount conflict without mutation, then successful reconciliation. T40 privacy/webhook regressions pass and prohibit card/CVV fields. | `PASS` for tested route scenarios; broader provider/replay combinations remain represented by synthetic tests. |
| Risk attempts keep versioned status/score semantics; no future target label at checkout | T36 isolated scorer-outage test passes with `UNAVAILABLE`, no scores/SHAP, and order/payment success. T37 synthetic parity guards exclude post-purchase fields. | `PARTIAL`: fail-open runtime path passes; no evaluated model release or live persisted feature/bundle parity acceptance. |
| Scoped unique keys, optimistic stock handling, workload-based indexes | T32 source audit documents per-customer idempotency/quote uniqueness and transactional reservation; Commerce explain artifact measures catalog offset vs keyset only. | `PARTIAL`: implementation and one query-plan class reviewed; concurrent unit-stock race and transaction/index plans are not runtime verified by this crosswalk. |

## §2.9 Lifecycle invariants

| Invariant | Evidence | Assessment |
|---|---|---|
| Duplicate checkout idempotency; never reserve stock twice | T32 has source-level checks and a race harness, but its report states the race/replay was not run. T42 executes one isolated one-unit purchase. | `NOT_VERIFIED` under concurrency. |
| Server-calculated totals; client cannot override | T42 confirms the final order amount equals the server quote. T31's forged-price/body rejection is source-audited only in current evidence. | `PARTIAL`. |
| Stock cannot go negative; competing checkouts serialize or compensate | T42 verifies a dedicated one-unit fixture goes from available 1 to 0; no simultaneous checkout race was included. | `PARTIAL`. |
| Webhook authentication and duplicate/replay safety | T33 v3 real-order test: invalid signature and wrong amount leave pending order/payment unchanged, signed success reconciles. Other synthetic webhook audit covers exact replay/conflict. | `PASS` for captured scenarios. |
| State machine rejects invalid transitions and records audit | T34 unit regressions pass; T42 confirms STAFF performs allowed `CONFIRMED→SHIPPED→DELIVERED` transitions with correlated audit. Invalid transition runtime cases remain unrun. | `PARTIAL`. |
| Review only after valid delivered purchase; score and replay policy | T35 unit tests pass; T42 creates a post-delivery review and denies a non-owner. Invalid score, non-delivered status, and conflicting review replay were not in T42. | `PARTIAL`. |
| Live Commerce rows never become Olist test labels/features | T39 source/synthetic regression suite passes; this evidence set does not reconcile production Olist and Commerce databases end-to-end. | `PARTIAL`. |
| AI timeout/outage never blocks checkout or payment | T36 isolated configured-outage scenario passes through `CONFIRMED/SUCCEEDED` with no score. | `PASS` for outage/fail-open scenarios captured. |
| Currency is explicit; no silent BRL/VND conversion | T42 reports `BRL` and reconciles integer minor units; no conversion acceptance is needed for this BRL-only fixture. | `PASS` for exercised BRL transaction; multi-currency mapping is not evidenced. |

## End-to-end T42 runtime record

Run `8a93b4db-c8cf-42b1-9b09-3544dc5fdb44` passed on an isolated one-SKU/one-unit stack. It reconciles one order, receipt, sandbox payment, inventory decrement, assignment, shipment, delivery, and review; verifies event/audit correlation IDs, STAFF row scope and projection redaction, staff role grant/revoke audit, and session revocation. It is strong happy-path integration evidence, but it does not exercise the T32 competing-checkout race or every negative lifecycle case in §2.9.

## Remaining work before declaring §2.8–2.9 fully verified

1. Run T32 two-customer one-unit checkout race and same-key retry against an isolated fresh stack; reconcile both database state and reservations.
2. Run the T30/T31/T34/T35 negative HTTP cases on the stack: invalid quantities/unknown SKU, client amount tampering, rejected/repeated status transitions, and invalid/non-owner/conflicting reviews.
3. Capture effective Commerce Mongo grants and service identity behavior, then reconcile the Olist/Commerce database boundary with read-only live queries.
4. Do not mark online predictive quality verified: T41/E19 remain `NOT_EVALUABLE_YET`/`BLOCKED_REFERENCE` by the project decision and the current historical fixture cannot establish those outcomes.

No database was changed while preparing this report. The local Compose gateway was not used or started by this audit.
