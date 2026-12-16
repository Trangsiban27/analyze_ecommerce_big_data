# T29 · Research API RBAC guard follow-up

**Status:** `PARTIAL_V6` — permission checks and the Commerce session bridge are implemented in source. Automated route regressions and live Compose authorization were not run in this phase.

## Implemented

- Research API requests in Commerce resolve the session through Customer's `/internal/auth/session`, sending the shared internal service token and the user's session credential. An identity outage, invalid response, or missing service token fails closed. The standalone API token path is limited to opted-in development/test environments.
- `research.read` guards the V6 research dashboard, order lists/facets/risk-model metadata, stats and R outputs, experiment/benchmark/XAI/MapReduce artifacts, geo, sellers, quality, and Spark history routes.
- `POST /predict` requires `research.run`. Commerce batch statistics and system diagnostics require `order.admin.read`.
- Order detail, CSV export, and per-order explanation also require `research.order_detail`, `research.export`, and `research.order_detail` respectively. These permissions are deliberately absent from the current USER, STAFF, ADMIN, and RESEARCHER bundles, so those routes remain denied by default.
- The Commerce gateway performs a `research.read` session check before proxying research routes under `/api/admin/analytics/*`; the exact Commerce batch and system-diagnostics paths instead use an Admin session check. Internal verification routes cannot be called directly. The analytics API waits for Customer health in Compose.
- The local standalone demo Admin principal is explicitly seeded with both ADMIN and RESEARCHER. Commerce Admin receives no research permissions unless RESEARCHER is granted through the identity role lifecycle.

## Authorization inventory

| Route group | Required permission |
|---|---|
| `/research/v6`, `/orders` list/facets/risk-model metadata; `/stats/overview`, `/stats/timeseries`, `/stats/spark-sql`, `/stats/r`; `/experiments`, `/benchmarks`, `/xai/global`, `/xai/validation`, `/mapreduce`, `/geo`, `/sellers`, `/quality`, `/spark` | `research.read` |
| `POST /predict` | `research.run` |
| `GET /stats/commerce-batch`, `/system/cache-stats`, `/system/mongo-overview` | `order.admin.read`; the Commerce gateway uses its Admin session check for these exact paths |
| `GET /orders/{order_id}`, `GET /explain/{order_id}` | `research.read` plus `research.order_detail` |
| `GET /orders/export` | `research.read` plus `research.export` |
| `/health`, `/internal/commerce-risk/*` | Existing public-health / service-token contracts; unchanged here |

## Remaining acceptance work

- No route tests, frontend build, Compose startup, Mongo permission checks, or browser session flow were run for this source change; runtime acceptance remains `NOT_VERIFIED`.
- The current Commerce admin UI still gates its shell on ADMIN. This phase makes backend API authorization role-aware; it does not provide a Researcher-only browser workspace.
- The guards enforce role permissions at route boundaries. Approved namespace/data-view selection, field allowlists, and source-manifest enforcement still need to be implemented and reviewed; `research.read` alone is not evidence that those data-scope controls are complete.
- Staff assigned-order ownership, Admin catalog/inventory scope, service-token audience/action separation, and T29/T40 end-to-end acceptance remain open.
- Order detail, export, and per-order explanation require a separate data review and explicit permission-grant design before those permissions are assigned to any role.

## Files changed

`api/app/authz.py`, API settings/auth/schema and research routers, `services/customer/main.py`, `infra/commerce/gateway.conf`, `compose.commerce.yml`, `web/src/api/client.ts`, and `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.

## Later source follow-ups — 2026-12-17

The source gaps recorded above were closed in later phases: the verified `RESEARCHER` role now derives one shared `olist-approved` namespace, research source selection is restricted to the fixed Olist view set and approved registry/manifest, and a Researcher-only browser workspace is present. `research.order_detail` and `research.export` remain absent from role bundles. These follow-ups do not change the original source-review snapshot; all route, session, Mongo, and browser runtime acceptance remains `NOT_VERIFIED`. See [scope decision and implementation](../g0-research-dataview-rbac-gap-v1/report.md), [source approval](../g0-source-approval-rbac-v1/report.md), and [Researcher workspace](../g0-researcher-workspace-v1/report.md).
