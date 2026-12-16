# Unknown input-kind scoring guard

**Ngày:** 2026-12-16  
**Trạng thái:** Source change complete; scorer runtime `NOT_VERIFIED`.

## Thay đổi

- The scoring API request schema accepts `UNKNOWN` and defaults missing `input_kind` to it.
- The Order worker normalizes every missing, malformed, or unsupported `input_kind` to the explicit `UNKNOWN` value before calling the scorer, so these cases receive the same rejection reason rather than a generic schema error.
- `score_checkout` returns `UNAVAILABLE/UNKNOWN_INPUT_KIND` before model inference when provenance is unknown.
- The Admin UI explains this reason in Vietnamese.

## Verification and limits

- Python AST parsing and `git diff --check`: passed.
- No tests, build, service call, or model inference was run.
