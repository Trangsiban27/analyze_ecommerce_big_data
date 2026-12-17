# Research source gate with pending candidate · v1

**Result:** `PASS_FIXTURE_ONLY` — a complete, digest-valid `RAW_READY / PENDING_REVIEW` candidate remains reviewable by Admin while Research stays fail-closed.

- Focused command: `.venv/bin/python -m pytest -q api/tests/test_research_source_gate.py`
- Result: **7 passed**, with one existing Starlette/httpx deprecation warning.
- Added scenarios: Research receives HTTP 503 for a pending candidate before manifest/data reads; Admin receives the current candidate, digest, `reviewable=true`, and no integrity error while approval remains `PENDING_REVIEW`.
- Test uses `FastAPI TestClient` and `ReadOnlyFakeDatabase`. It did not connect to MongoDB, call the approval endpoint, or mutate Commerce/Olist data.
- Candidate represented in the fixture matches the current registry state class (`RAW_DATASET`, `RAW_READY`, `BUILDING`, `PENDING_REVIEW`) with a computed source-manifest digest.

This verifies fail-closed behavior for the pending state only. It does not verify Research reads from an approved live source. Candidate run `f35607e5ab324790989cc982bf8697b0` remains pending; Research remains blocked. T41 remains `BLOCKED_REFERENCE` until an approved source and authoritative source-calendar timezone evidence exist. E19 remains `NOT_EVALUABLE_YET`.
