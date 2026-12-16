# Health response source-approval disclosure v1

## Kết quả

- Removed `source_approval_configured` from the public FastAPI health response and its API/frontend types. Source-review readiness is now observed through the permission-protected source-manifest endpoint; it fails closed if the separate reviewer database is unavailable.
- Retained `mongo_authenticated`, `mongo_read_only_principal`, and `read_only`: T14 uses the Mongo flags to distinguish API-surface capability from the read-only Analytics principal. Documented that `read_only=false` reflects RBAC-protected review mutations, while ordinary analytics Mongo access remains read-only.
- Updated the existing API response contract assertion. No tests/build were run.

## Kiểm tra

- Python AST parsing, source-level contract review, and `git diff --check`: passed.
- No runtime health request or source-review database access was performed.

## Giới hạn

- The public Compose gateway currently returns its own minimal `/health` response and does not expose Analytics API health directly. The FastAPI health route remains on the internal service network.
