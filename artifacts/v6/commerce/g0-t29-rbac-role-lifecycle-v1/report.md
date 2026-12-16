# T29 · RBAC role lifecycle follow-up

**Result:** `PARTIAL_V6` — permission policy and identity role lifecycle are implemented; runtime and cross-service authorization remain unverified.

Focused policy regressions passed: 5 passed in 0.32s. Role claims now support multiple roles with additive bundles. `ADMIN` does not receive research permissions by default; only `STAFF` and `RESEARCHER` may be granted through the permission-guarded identity endpoint, and the actor cannot change their own roles. A role change writes an identity audit event and deletes the subject's active sessions in the same Mongo transaction. The customer service Mongo principal now has collection-scoped privileges, with insert-only access to the identity-role audit collection.

Source checks passed: 5/5. The gateway probe returned `NOT_AVAILABLE`, so the identity endpoint and live Mongo privilege enforcement were not exercised. Staff assignment routes and Research API guards remain unimplemented; T29/T40 runtime acceptance and T42 E2E remain `NOT_VERIFIED`.

See [machine-readable audit](rbac_audit.json), [audit output](audit_output.txt), and [focused regressions](../../../services/common/tests/test_rbac.py).
