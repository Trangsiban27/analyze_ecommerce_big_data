# Research source-gate regression · v2

**Result:** `PASS_FIXTURE_ONLY` — the Research API fails closed for missing, pending, or locked source registries, and Admin/Research permissions remain separated.

Command: `.venv/bin/python -m pytest -q api/tests/test_research_source_gate.py`

Result: **5 passed**, with one Starlette/httpx deprecation warning.

The five tests use a read-only fake database. They verify that Research order/facet reads return 503 without rows for missing, pending, or locked registry states; an Admin without the research scope is denied before a source read; Research detail/export stays denied by default; Admin can inspect an empty source-review state without approving anything; and Research cannot read the Admin source-review status.

This is synthetic API authorization evidence only. It did not inspect the live registry, create or approve a manifest, access Olist documents, or run browser/runtime acceptance. Research remains blocked until a current Olist manifest is authoritatively created and approved.
