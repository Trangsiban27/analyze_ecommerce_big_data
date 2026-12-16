# T29 · Registration, login, RBAC, and ownership audit

**Result:** `PARTIAL_V6` — implementation guards and runtime smoke scenarios are present; runtime acceptance was not run.

The source review passed 7/7 checks. Customer registration validates a 12-character minimum password, normalizes email, stores only an Argon2 hash, and relies on a unique email index. Login creates a random server-side session, sends it in an HttpOnly/SameSite cookie, and logout deletes the stored session and expires the cookie. Shared dependencies distinguish `USER` and `ADMIN`. Customer order-list queries include the authenticated `customer_id`; order detail applies the same owner filter and returns 404 for an unmatched order. Admin order endpoints depend on the admin guard.

Existing smoke scripts cover successful registration/login, customer denial at admin routes (403), previous-session rejection after logout (401), and another customer's order detail denial (404). These scenarios were not executed in this audit. The local gateway health probe returned `NOT_AVAILABLE`, so no service request or database fixture was created; fixture size is 0.

T29 remains `NOT_VERIFIED` at runtime until the Commerce stack is available and both smoke scripts pass against it. Source presence alone is not a runtime PASS.

See [machine-readable audit](t29_audit.json), [captured source checks](audit_output.txt), [authentication smoke script](../../../scripts/smoke_commerce.py), and [order ownership smoke script](../../../scripts/smoke_commerce_checkout.py).
