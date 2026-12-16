# Raw-ingest shared source-manifest digest v1

**Ngày:** 2026-12-16  
**Trạng thái:** Digest producer synchronized; ingestion acceptance remains `NOT_VERIFIED`.

## Thay đổi

- `01_ingest/load_to_mongo.py` previously built its canonical SHA-256 payload locally when finalizing a source-manifest candidate.
- The raw-ingest writer now calls `source_manifest_digest` from the shared contract also used by API validation and G0 preflight.
- G0's `audit_code_sha256` now pins `api/app/source_manifest_contract.py`, so the artifact records the exact helper version that influenced approval eligibility.
- Input file hashing, collection counts, registry state transitions, and writer locking are unchanged.
- The shared helper does not approve or activate the candidate; approval still requires the separate RBAC review workflow.

## Rà soát

- Python AST parsing and `git diff --check`: passed.
- No ingest run, Mongo access/write, test, build, Spark/R job, or artifact regeneration was performed.

## Giới hạn

Import portability and digest compatibility against a real manifest remain unverified at runtime. Existing candidates were not rewritten.
