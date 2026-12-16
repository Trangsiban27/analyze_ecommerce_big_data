# Shared Olist source-manifest contract module v1

## Kết quả

- Moved canonical manifest digest and full pointer/candidate validation into framework-independent `api/app/source_manifest_contract.py`.
- The Admin review workflow and source read resolver now call the same shared validator, eliminating the read resolver's dependency on the HTTP service module.
- The contract module can be imported by future root-level Spark producers without importing FastAPI. No producer was changed to consume it in this phase.

## Kiểm tra

- Python AST parsing and `git diff --check`: passed.
- No tests, API runtime, source review, or Mongo access was performed.

## Giới hạn

- This is a code-structure refactor only; it does not close the full-request reader/writer race, approve a source, or authorize a new research data view.
