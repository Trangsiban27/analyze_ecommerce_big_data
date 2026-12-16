# E19 approval allowlist strictness v1

## Kết quả

- Commerce drift approval JSON now rejects duplicate `input_kinds` entries before comparing the reviewed list with the configured allowlist. This keeps the record's declared list exact and avoids accepting duplicate aliases through set normalization.
- `TECHNICAL_FIXTURE` exclusion now joins evidence by `order_id` alone. An order is excluded even when malformed or legacy risk evidence has a different `input_kind` than its order snapshot.
- No baseline, approval JSON, Commerce batch input, or runtime data was changed.

## Kiểm tra

- Python AST parsing and `git diff --check`: passed.
- No tests, build, Spark/R run, or Mongo write was performed.

## Giới hạn

- This validates the producer's local approval record contract; it does not create or approve an E19 record, establish an approved G0 reference, or make a Commerce cohort eligible.
- E19 v2 leaves the cohort-month timezone ambiguous between UTC `placed_month` and São Paulo `purchase_month`; no estimator or cohort boundary was changed pending the user's protocol decision.

## Later protocol decision — 2026-12-17

The E19 v2 ambiguity was resolved in protocol v3: the user approved `America/Sao_Paulo` for monthly cohorts, matching the market and `purchase_month` derivation. Source and API guards now require the v3 timezone; historical UTC-based v2 outputs remain unchanged and hidden as v3 evidence. A fresh approved batch/R/API reconciliation remains pending. See [E19 v3 timezone report](../g0-e19-cohort-month-timezone-v3/report.md) and [unknown-provenance output guard](../g0-e19-unknown-provenance-output-guard-v1/report.md).
