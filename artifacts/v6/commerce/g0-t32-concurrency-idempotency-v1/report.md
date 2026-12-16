# T32 · Checkout concurrency and idempotency audit

**Result:** `PARTIAL_V6` — transactional controls and a race/retry smoke scenario are present; runtime acceptance was not run.

The source review passed 5/5 checks. Orders have unique per-customer indexes for idempotency key and quote ID. Retries are resolved against existing orders and conflicting quote/payment-method reuse returns 409. Inventory reservations run inside a Mongo transaction and check `on_hand - reserved`; a Redis checkout lease is an optimization with Mongo uniqueness as fallback.

The smoke script races two registered customers for the one-unit SKU and expects exactly one confirmed order and one stock-unavailable cancellation. It checks inventory reaches zero, same-key and alternate-key retries return the same order ID, the owner's order count remains one, and a mismatched payment-method retry returns 409. The race was not run. The local gateway health probe returned `NOT_AVAILABLE`; no fixture was created and fixture size is 0.

T32 remains `NOT_VERIFIED` at runtime until the race and replay scenarios pass against a clean Commerce stack with a dedicated one-unit SKU.

See [machine-readable audit](t32_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
