# Commerce source-review gateway route v1

## Kết quả

- The Commerce gateway now proxies `/api/admin/source-manifests/*` to Analytics API after the Admin-session subrequest succeeds.
- FastAPI's existing `research.source.approve` checks remain authoritative for candidate/review routes; the audit route still additionally requires `audit.read`. Non-Admin callers are denied at the gateway.
- The Admin source-review page can now reach the source-manifest review API through the same Commerce origin. No source was approved or revoked.

## Kiểm tra

- Static route mapping and authorization review: passed.
- `git diff --check`: passed.
- No Nginx validation, Compose startup, browser session, API runtime, tests/build, or database mutation was run.

## Giới hạn

- Gateway and FastAPI role/session behavior still need runtime acceptance in Compose. Source review remains unavailable until the reviewer Mongo principal and URI are configured.
