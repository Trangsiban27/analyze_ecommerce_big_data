# T22 · Risk ranking and cursor audit

**Result:** `PASS_TECHNICAL_FIXTURE` for the API; browser and evaluated-release acceptance remain open.

The isolated HTTP fixture traversed four pages: `[F001,F002]`, `[F003,F004]`, `[F005,F006]`, `[F007]`. It verified descending risk score, `order_id ASC` for the 0.90 tie across the page boundary, null-last, and demotion of F006's stale-lineage score to null. The M0 population excluded the 3-star F008; filtering returned `total_matching=7` and `risk_scored_matching=5`. Cursor reuse after changing the filter returned HTTP 400, with no duplicate or missing IDs.

The ranking and cursor functions in the current service match their source at fixture base commit `99381e7`; later order-detail lineage edits did not change these functions. Re-running `api/tests/test_risk_cursor.py` produced `2 passed`.

A separate live HTTP check traversed two pages of five filtered rows and preserved lineage, but its production rows are labeled `LEGACY_RUN` and contain no tie/null cases. The isolated fixture is the acceptance evidence for those cases. Browser W2 acceptance is still pending, and this fixture does not certify an `EVALUATED_V6` bundle or independent test performance.

See the [machine-readable audit](t22_audit.json), [isolated HTTP fixture](../g2-w2-fixture-http-v1/report.md), and [live HTTP check](../g2-w2-http-check-v1/report.md).
