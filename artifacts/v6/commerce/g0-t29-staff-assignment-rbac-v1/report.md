# T29 / T38 · Staff assignment and row-scope follow-up

**Status:** `PARTIAL_V6` — the assignment lifecycle and Staff API authorization are implemented in source. No route tests, Compose run, Mongo authorization check, or browser acceptance was run for this phase.

## Implemented

- Added Admin permission `fulfillment.assignment.manage`. Admin can assign, transfer, or revoke one Staff assignment per order through `POST /api/admin/orders/{order_id}/assignment`.
- Assignment requires a future timezone-aware expiry, a reason, and an active account currently carrying `STAFF`. Order Service verifies the target through Customer's service-token-protected internal endpoint and does not query Customer's database directly.
- Assignment updates use the order version in the Mongo transaction, increment the aggregate version, and append an audit record with actor, previous/new Staff IDs, reason, timestamp, and correlation ID. The outbox event payload contains only a non-identifying `assignment_changed` flag; staff IDs and reason remain in the Admin-only audit stream. Reassign/revoke removes the former Staff member's access at the next query.
- Staff list queries include the current Staff ID, non-expired assignment, and non-revoked assignment in Mongo. Detail and risk-summary reads repeat the active-assignment check. Ship/deliver updates repeat assignee and expiry checks in the atomic status transition, preventing a stale Staff request from completing after a committed revoke/reassign.
- Added a minimal Staff projection: order status, delivery deadline, item SKU/name/quantity, recipient name/phone, delivery address and instructions. It excludes customer/profile IDs, item/order prices, payment identifiers/status, review, history, model score and SHAP. Risk summary returns only risk status and allowlisted reason code.
- Admin order transitions, reads, audit, risk, and assignment now use named permission bundles. Gateway routes `/api/staff/orders` to Order Service; an Admin detail form supports assign/revoke with a reason and expiry.
- Checkout address capture now accepts recipient name, phone, and delivery instructions, and snapshots those values into the order. Legacy saved addresses/orders may not have recipient fields.

## Routes

| Route | Permission / row scope |
|---|---|
| `POST /api/admin/orders/{id}/assignment` | `fulfillment.assignment.manage`; validates active `STAFF` target |
| `GET /api/staff/orders` | `order.read_assigned`; filters by active assignment and paginates in Mongo |
| `GET /api/staff/orders/{id}` | `order.read_assigned`; order must have active assignment to the caller |
| `GET /api/staff/orders/{id}/risk-summary` | `order.read_assigned` + `risk.read_assigned_summary`; active assignment required |
| `POST /api/staff/orders/{id}/ship` or `/deliver` | `order.read_assigned` + `fulfillment.transition_assigned`; active assignment included in atomic write filter |
| `/api/admin/orders/*` | `order.admin.read`, `audit.read`, `fulfillment.admin.transition`, or `fulfillment.assignment.manage` according to route |
| `/api/admin/risk-assessments`, `/api/admin/monitoring` | `risk.read_full` |

## Remaining acceptance work

- Authorization regressions, state transition regressions, frontend builds, Mongo transactions/indexes, Compose sessions, and live request isolation were not run; T29/T38 runtime acceptance remains `NOT_VERIFIED`.
- A Staff-only browser workspace is not implemented. Staff can use the protected API; current portal UI still presents the customer storefront to accounts whose primary role is USER.
- Legacy orders may have no recipient name, phone, or delivery instructions; they must be updated/recreated before the complete delivery projection is available.
- Service tokens still share the existing internal key rather than audience/action-specific credentials. Team assignment is intentionally out of scope for the MVP.

## Files changed

`services/common/commerce.py`, `services/customer/main.py`, `services/order/main.py`, `services/order/workflow.py`, `services/order/risk.py`, `infra/commerce/gateway.conf`, `web/src/api/commerce.ts`, `web/src/pages/CommerceAdminPages.tsx`, `web-user/src/main.tsx`, and `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.

## Later source follow-ups — 2026-12-17

The workspace and service-token statements above describe the source state when this assignment audit ran. A later phase added the Staff-only `/shop/staff` workspace with role-aware navigation and the narrow API projection. Order→Payment, Catalog, Analytics and Customer calls now use short-lived issuer/audience/scope-bound tokens, with resource or body binding where required; the earlier shared-key limitation is superseded. Deployed token allow/deny and rotation behavior, Staff authorization, and Mongo privilege acceptance remain `NOT_VERIFIED`. Legacy orders may still lack recipient contact fields, and team assignment remains out of scope. See [Staff workspace](../g0-t29-staff-workspace-v1/report.md), [Order risk token](../g0-t40-order-risk-token-v1/report.md), and [T40 security audit](../g0-t40-security-audit-v1/report.md).
