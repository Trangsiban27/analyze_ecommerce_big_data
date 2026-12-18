# Chapter 2 · Commerce risk query plan acceptance

**Result:** `PASS_FOR_OBSERVED_WORKLOADS` — read-only Mongo `explain("executionStats")` captured from the isolated Commerce acceptance project.

## Observed queries

| Query | Rows returned | Keys/docs examined | Winning index | Blocking sort |
|---|---:|---:|---|---|
| Admin risk attempt-history first page (`source_system`, `status`, sort by score) | 3 | 3/3 | `risk_status_score_order` | No |
| Latest attempt by `order_id` (detail projection) | 1 | 1/1 | `risk_order_latest_attempt` | No |

The measured history query uses the existing `risk_status_score_order` index; the detail query uses `risk_order_latest_attempt`. No indexes were created or changed. The project contained only 3 UNAVAILABLE attempt rows, so deep-page behavior is `NOT_ENOUGH_DATA`; this report does not claim scale performance or a latency SLO.

## Scope and safety

- Project: `olist-mvp-acceptance-order-webhook-20261218`, isolated local Compose database.
- Mongo calls: `ping`, `count`, `find`, and `explain` only.
- Shared Commerce database accessed: **false**.
- Captured: 2026-12-18T10:48:38.121137+07:00 (Asia/Ho_Chi_Minh).
- See [full execution stats](execution_stats.json).
