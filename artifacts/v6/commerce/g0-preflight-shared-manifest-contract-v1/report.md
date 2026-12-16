# G0 shared source-manifest contract v1

**Ngày:** 2026-12-16  
**Trạng thái:** Source contract synchronized; producer acceptance remains `NOT_VERIFIED`.

## Thay đổi

- `04_ml/preflight_v6.py` previously recalculated the canonical manifest digest separately from the API contract.
- G0 now imports the framework-independent API contract and uses `validate_source_manifest_pair` for both the initial approved candidate and the final recheck after collection inspection.
- G0-specific checks for the exact CSV file set and source-to-collection mapping remain in place. SHA-256 syntax now uses the same lowercase 64-character rule as the API.
- This aligns the validation logic; it does not approve a source or create a snapshot lease.

## Rà soát

- Python AST parsing and `git diff --check`: passed.
- No test, preflight, Mongo read/write, Spark/R job, build, or artifact regeneration was run.

## Giới hạn

The preflight script now locates the API package relative to the repository root. Runtime import compatibility and approved-source execution remain unverified.
