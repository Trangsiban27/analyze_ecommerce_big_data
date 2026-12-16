# T29 · RBAC role lifecycle follow-up

**Result:** `PARTIAL_V6` — permission policy and identity role lifecycle are implemented; runtime and cross-service authorization remain unverified.

Focused policy regressions passed: 5 passed in 0.32s. Role claims now support multiple roles with additive bundles. `ADMIN` does not receive research permissions by default; only `STAFF` and `RESEARCHER` may be granted through the permission-guarded identity endpoint, and the actor cannot change their own roles. A role change writes an identity audit event and deletes the subject's active sessions in the same Mongo transaction. The customer service Mongo principal now has collection-scoped privileges, with insert-only access to the identity-role audit collection.

Source checks passed: 5/5. The gateway probe returned `NOT_AVAILABLE`, so the identity endpoint and live Mongo privilege enforcement were not exercised. Staff assignment routes and Research API guards remain unimplemented; T29/T40 runtime acceptance and T42 E2E remain `NOT_VERIFIED`.

See [machine-readable audit](rbac_audit.json), [audit output](audit_output.txt), and [focused regressions](../../../services/common/tests/test_rbac.py).

## Later source follow-ups — 2026-12-17

The sentence above records the source state at this report's audit time. Staff assignment and Research API guards were added in later phases; the Research API now uses the user-approved shared `olist-approved` namespace and fixed Olist view allowlist. `research.order_detail` and `research.export` remain denied by all role bundles and now also require that namespace if a future policy grants them. These source updates do not change the runtime status: Commerce session/RBAC, Mongo privilege and browser acceptance remain `NOT_VERIFIED`. See [Staff assignment RBAC](../g0-t29-staff-assignment-rbac-v1/report.md), [Research API guards](../g0-t29-research-api-rbac-v1/report.md), [shared Olist scope decision](../g0-research-dataview-rbac-gap-v1/report.md), and [sensitive research permission scope](../g0-t29-sensitive-research-scope-v1/report.md).
