# Researcher role grant — 2026-12-17

**Result:** `PASS_RUNTIME_ROLE_LIFECYCLE`; authenticated Research data-read acceptance is still pending.

The user-designated Commerce account now exists. A read-only lookup confirmed the account and customer profile, with the initial role `USER`. The Commerce Admin role lifecycle endpoint then granted `RESEARCHER` and returned HTTP 200 with roles `USER + RESEARCHER`.

- Admin route: `POST /api/admin/accounts/{account_id}/roles`
- Action: `identity.role.grant` for `RESEARCHER`
- Role change: `USER` → `USER + RESEARCHER`
- Grant response: `changed=true`; `revoked_sessions=0`
- Audit record: `a0edec3b-8fcc-4bd4-8925-462ec52d5bd6`
- Correlation ID: `1d8f4db2-07ee-22d6-391e-fba5c5c06642`
- Audit GET returned the matching action and before/after roles.
- The Admin demo session was logged out after the operation.

No password was used by the operator or written to this report. Do not infer a model-quality result from this access grant. To close Research acceptance, the user must sign in to the Research portal themselves and confirm that the approved Olist workspace loads; the live read has not yet been exercised under the designated user's session.
