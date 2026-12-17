# Commerce MVP browser acceptance — 2026-12-17

**Result:** PASS for the customer-facing checkout, account, order-history, review, and Admin Catalog UI flows exercised below.

## Test boundary

- Browser origin: http://localhost:8090
- Compose project: olist-v6-demo
- This was a separate local test stack; shared project port 8088 was not used or changed.
- Customer, order, payment, catalog, and inventory mutations described here belong only to this sandbox.
- The generated test-account password is intentionally omitted.

## Customer account and address

1. Registered and signed in with a disposable customer account.
2. Updated the profile display name to “MVP Acceptance Updated”.
3. Created a São Paulo test address and edited its delivery instructions.
4. The saved address was selected at checkout and appeared in order detail with the updated instructions.

**Result:** registration, sign-in, profile update, address create/edit, and persisted checkout address passed in the browser.

## Cart, quote, and sandbox payment

- Added product D04857 to the cart, changed quantity from 1 to 2, confirmed the subtotal updated, removed the item, and re-added one unit.
- Checkout quote returned BRL 68.99 item value + BRL 12.00 delivery = BRL 80.99.
- Failure path order: b8258c4b-9c6e-41f6-a548-9fac80b6d4fd. The simulated payment failure was shown in order history/detail and the UI reported that reserved stock was returned.
- Success path order: 41aa67cb-1fd0-4c6f-81f6-d13090b6d868. Sandbox payment bf5e0b87-862b-4fcb-a540-d4937ed3d344 succeeded; the order was confirmed at BRL 80.99.
- The success order remained visible through SPA navigation; no whole-page refresh was needed to move among the tested Shop routes.

**Result:** cart quantity/removal, server quote, failed-payment state, and successful-payment order creation passed.

## Order history, fulfillment, and review

- Customer order history listed the failed and successful orders for the signed-in owner.
- Admin order detail showed the successful payment, items, shipping address, events, trace IDs, and actor audit.
- In the isolated Admin UI, the successful test order transitioned from confirmed to shipped to delivered. The event history and Admin audit showed both transitions.
- Customer order detail then displayed delivered status and the eligible review form.
- Submitted a 5-star sandbox-only review with the comment “Đánh giá kiểm thử MVP trong sandbox.” The saved review was visible on the order detail.

**Result:** customer order ownership/history/detail, Admin status actions, and post-delivery review UI passed. Staff assignment and Staff-scoped delivery authorization are covered by the existing T42 runtime report; this browser flow exercised the Admin transition controls.

## Admin Catalog and RBAC

In the isolated Admin Catalog UI:

- Created product MVP Acceptance Product 20261217 with starting stock 5.
- Renamed it to MVP Acceptance Product 20261217 Updated.
- Changed the offer price from BRL 12.50 to BRL 13.25.
- Adjusted stock by +3; the row showed 8 available.
- Opened the audit panel; it showed 5 → 8 (+3), the Admin actor, reason, timestamp, and trace ID.
- Confirmed a customer session is denied from /admin/catalog with HTTP 403 and an Admin-only access notice.

**Result:** Admin UI create/rename/price/stock/audit and customer-to-Admin denial passed.

## Observed limitation

The app header showed “Không kiểm tra được MongoDB” for its Analytics API health probe. Its tooltip states this badge checks only the Analytics API’s MongoDB connection. The Commerce storefront, customer, order, payment, catalog and inventory flows above loaded and completed; this report does not mark the isolated Analytics API health probe as passed.

## Related evidence

- Core Customer/Staff/Admin E2E and reconciliation: ../t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json
- Admin Catalog stale-write/API acceptance: ../admin-catalog-smoke-runs/e73c37d8-4882-4293-9ba8-bf15901cb5b8/test_report_v1.json
- Approved Olist Research read: ../g0-research-live-read-acceptance-20261217/report.md

## Cleanup

Project-scoped teardown completed: containers, network, and Mongo volumes belonging to olist-v6-demo were removed. The shared gateway at http://127.0.0.1:8088 returned {"status":"ok"} afterward. No shared Commerce database or volume was in the cleanup scope.
