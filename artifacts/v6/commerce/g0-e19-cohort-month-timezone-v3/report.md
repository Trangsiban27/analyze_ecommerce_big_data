# E19 v3 cohort-month timezone

**Ngày:** 2026-12-16  
**Trạng thái:** Protocol and source contract updated; batch/R/API runtime remains `NOT_VERIFIED`.

## Quyết định

The user approved `America/Sao_Paulo` as E19's cohort-month timezone. It matches the Brazil market and the existing A_core `purchase_month` derivation. This changes only calendar-month assignment for timestamps close to a month boundary; elapsed-time and H-window calculations remain on their original instants.

## Thay đổi

- Added immutable E19 protocol v3. It derives `placed_month` after converting the UTC `placed_at` instant to `America/Sao_Paulo`, the same local timestamp used for `purchase_month`.
- Spark writes the protocol version/timezone into drift rows and the run manifest; approval records must pin both fields as well as the reference identity/hash.
- R refuses to process a batch whose manifest or drift rows do not match E19 v3 and the approved timezone, and records both in its completion marker.
- The API only exposes R monthly tables when manifest and completion-marker protocol/timezone match. It classifies E19 v2 as `LEGACY_TIMEZONE_UNSPECIFIED` and hides its monthly tables. Admin monitoring displays the cohort timezone and explains the rerun requirement.
- Existing v1/v2 protocol records and UTC-bucketed runs remain unchanged and are not backfilled.

## Rà soát

- Python AST parsing and `git diff --check`: passed.
- No Commerce batch, R run, test, build, Mongo read/write, or artifact regeneration was performed.

## Giới hạn

No fresh approved source/provenance record is available. The current reference is still draft, the allowlist and approval reference default to empty, and the existing 10 simulated orders remain excluded and below the 500-row floor. Runtime timezone behavior and Admin browser acceptance remain unverified.
