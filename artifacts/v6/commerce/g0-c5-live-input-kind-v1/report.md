# Live Commerce input-kind provenance

**Ngày:** 2026-12-16  
**Trạng thái:** Source changes committed after static verification; worker/Mongo runtime `NOT_VERIFIED`.

## Thay đổi

- OrderPlaced snapshot and risk worker preserve only exact `COMMERCE_DEMO` or `SIMULATED_INPUT`; a missing kind becomes `UNKNOWN` (except when the explicit simulation configuration supplies `SIMULATED_INPUT`) rather than defaulting to Commerce.
- Risk assessment API accepts `UNKNOWN`; legacy assessments without `input_kind` parse as unknown. Live monitoring normalizes assessment kinds and groups placed-event provenance by order, assigning conflicting kinds to `UNKNOWN`.
- The live Admin view labels unknown input separately for risk records and both placed/assessment counts. Matured and eligible-review filters remain restricted to `COMMERCE_DEMO`.

## Verification and limits

- Python AST parsing and `git diff --check`: passed.
- No tests, build, worker execution, Mongo access, or API/UI runtime verification was performed.
- Historical records that were already explicitly mislabeled `COMMERCE_DEMO` cannot be distinguished from genuine Commerce records by this code change alone.
