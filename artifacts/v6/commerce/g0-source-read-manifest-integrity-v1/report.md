# Approved source read-path manifest integrity v1

## Kết quả

- `resolve_approved_source_context` now requires a lowercase 64-character SHA-256 and runs the same full registry/manifest-pair validator used by source review before returning an approved source context.
- The shared validator recomputes the canonical digest over manifest identity fields and registered output counts, and verifies raw/clean stage metadata. A stale pointer hash paired with edited manifest fields now fails closed at the API read gate.
- No source approval, Mongo write, or data mutation was performed.

## Kiểm tra

- Python AST parsing and `git diff --check`: passed.
- No tests, build, or API runtime check was run.

## Giới hạn

- This closes manifest-content tampering detected before the query begins. It does not provide an atomic read lease through the full request; a writer or revocation can still start after source resolution, as noted in the V6 source-gate section.
