# Admin demo Research RBAC browser check

**Date:** 2026-12-18 20:45 ICT  
**Environment:** existing `olist-commerce` stack, isolated in-app browser, `http://localhost:8088`  
**Result:** `BLOCKED_NO_DUAL_ROLE_ACCOUNT_IN_LOCAL_STACKS`

## Observations

- The Admin demo quick-login opened `/admin/source-review` successfully.
- The Admin page showed MongoDB ready and the current Olist source as `APPROVED / REPAIRED`.
- Opening `/admin/research/orders` showed **“Không thể truy cập không gian nghiên cứu”** and **“Thiếu role RESEARCHER”**, support code `req-researcher-403`.
- No API token was copied or retained in the report. No account role, source approval, or data was changed.

## Interpretation

The active Admin demo session does not carry an effective `RESEARCHER` role. This is a role boundary enforced by the Research workspace guard, not a MongoDB readiness or source-approval failure. A read-only query of `accounts` in the three running local Commerce identity stores found 3, 6, and 6 accounts respectively and no principal with both `ADMIN` and `RESEARCHER`; the `admin.ops@olist.demo` account in each has `ADMIN` only. The selected policy remains: keep `ADMIN` and `RESEARCHER` distinct and use an already provisioned principal that has both roles. No such principal exists in these local stores, so Admin Research UI acceptance remains blocked pending an account that is already dual-role.

The source-level demo principal in the standalone Analytics API is not the active identity source for these Commerce stacks; Research requests resolve the session through the Commerce identity service. Its local seed therefore does not make the live Commerce Admin session a dual-role principal.

This check does not prove the Research API's behavior for a valid dual-role principal. Existing Researcher acceptance remains separate evidence.
