# T38 · Admin risk isolation audit

**Result:** `PARTIAL_V6` — synthetic Admin API regressions pass; Browser/full Commerce runtime acceptance remains unverified.

The focused HTTP regression passed: 4 passed, 1 warning in 0.27s. The combined Order/Payment suite passed: 34 passed, 1 warning in 0.24s. The fixture has five Commerce risk rows and two Research rows, including tied scores and missing scores. The tests verify Commerce-only row selection and denominator, status filtering, descending score with ascending order-ID ties, null scores after scored rows, stable pages 1–4 with no duplicates or gaps, and that a foreign-source assessment is not returned from a Commerce order detail. Anonymous requests receive 401 and USER-role requests receive 403 on both Admin risk routes; ADMIN can read the Commerce queue and detail. The order and assessment fakes are in-memory; no persistent rows were changed.

Source review passed 7/7 checks. The endpoint enforces `source_system=commerce_demo` on both the list count and rows, and on order risk detail. The list uses deterministic sorting by score descending then `_id` ascending and page/limit controls. The UI exposes the Commerce status filter and page controls.

The local gateway health probe returned `NOT_AVAILABLE`. Browser pagination, MongoDB query behavior and deployed auth/session behavior remain unverified. T38 therefore stays `PARTIAL_V6` / runtime `NOT_VERIFIED`.

See [machine-readable audit](t38_audit.json), [audit output](audit_output.txt), [focused HTTP test output](test_output.txt), [combined Order/Payment output](order_payment_suite_output.txt), and [T38 regressions](../../../services/order/tests/test_risk_admin.py).
