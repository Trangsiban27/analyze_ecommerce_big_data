# T31 · Checkout price and total integrity audit

**Result:** `PARTIAL_V6` — server-side quote/order controls and tampering smoke scenarios are present; runtime acceptance was not run.

The source review passed 6/6 checks. Checkout accepts only `quote_id` and a sandbox payment method; the request model forbids extra fields. The server reads current catalog offers, snapshots unit prices and versions, calculates item subtotal and shipping, and stores the quote in BRL with an owner, cart revision, and expiry. Order creation looks up that quote by both ID and authenticated customer, checks expiry and cart version, then copies a fixed list of server quote fields into the persisted order. Payment uses the persisted order amounts.

The checkout smoke script now sends client-supplied item prices, subtotal, shipping, and total and expects a 400 validation error while confirming the cart remains available. It reconciles the quote line sum and compares the resulting order's currency and monetary fields to the quote. These cases were not executed. The local gateway health probe returned `NOT_AVAILABLE`; fixture size is 0.

T31 remains `NOT_VERIFIED` at runtime until the smoke script passes against a running Commerce stack. Source presence alone is not a runtime PASS.

See [machine-readable audit](t31_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
