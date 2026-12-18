# G0 · Research fail-closed fixture acceptance

**Status:** `PASS_FIXTURE_ONLY` · 2026-12-17

Added API-level acceptance cases for the Olist source gate and deny-by-default Research permissions. Every request uses FastAPI `TestClient`, dependency overrides, and read-only fake databases. The fake database rejects insert/update/delete operations. No live Olist or Commerce database is connected or queried by this test module.

## Acceptance cases defined

- Researcher list and facet reads return HTTP 503 when the source registry is missing, `BUILDING`/`PENDING_REVIEW`, or writer-locked. No order collection read or response rows are allowed; the test cache raises if source validation proceeds to cache access.
- Admin-only claims without the shared `olist-approved` scope receive HTTP 403 before the Olist registry is read.
- Researcher order-detail and CSV-export routes remain HTTP 403 because `research.order_detail` and `research.export` are not granted.
- Admin can read an empty source-review status (`available=false`); Researcher is denied. These tests do not call source approval or revocation.

## Scope and limits

The test identities and registry states are fixtures injected at the dependency boundary; they do not verify Commerce session resolution, deployed Mongo grants, a real Olist registry, browser behavior, or approved-source success. No manifest was created or approved. All five test functions passed against the current API source inside the existing API container after its four relevant module hashes were confirmed equal to the working tree. Database/cache dependencies were overridden by read-only fakes; no live Mongo query occurred. The host Python lacks FastAPI/pytest, so the functions were invoked directly with `runpy` rather than through pytest. This is fixture-only verification and does not close deployed/runtime G-RESEARCH.

The actual fixture-only invocation was:

```sh
docker cp api/tests/test_research_source_gate.py project-api-1:/tmp/test_research_source_gate.py
docker exec project-api-1 python -c 'import runpy; module=runpy.run_path("/tmp/test_research_source_gate.py"); tests=sorted(name for name in module if name.startswith("test_")); [module[name]() for name in tests]; print(f"PASS: {len(tests)} Research source-gate fixture cases")'
```

The initial direct run exposed a circular import in the test module; importing `app.main` before `app.authz` fixed it. `test_output.txt` records the successful final invocation.
