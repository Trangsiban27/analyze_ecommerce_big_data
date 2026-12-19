# Redacted raw → repair → clean examples

**Status:** `PASS_ACTIVE_GENERATION_COUNT_RECONCILIATION`<br>
**Lineage:** source `f35607e5ab324790989cc982bf8697b0`, data version `1`, repair `08901c8f5be346f9825c966a4f36670d` (`REPAIRED/APPROVED`).<br>
**Access:** read-only `analytics_service`; no MongoDB writes. The CSV contains field patterns and aggregate counts only; no order IDs, product IDs, customer IDs, ZIP codes or coordinates.

| Rule | Raw pattern | Repair / clean result | Affected / denominator |
|---|---|---|---:|
| R1.1 | Delivered order missing delivered timestamp | Keep the order; preserve raw evidence; flag missing delivery time | 8 / 99,441 |
| R1.4 | Carrier handoff timestamp precedes approval | Preserve original timestamps; null invalid downstream carrier time; flag sequence error | 1,359 / 99,441 |
| R1.9 | Product category absent or blank | Set only missing category fields to `unknown` | 610 / 32,951 |

Counts were checked against the live active clean generation/repair log and matched the independent E9 source audit exactly. See [`quality_repair_examples.csv`](quality_repair_examples.csv) for the redacted field-level mapping.

## Data flow

```mermaid
flowchart LR
  A[Approved Olist raw collections] --> B[PySpark Tier R1 validation and repair]
  B --> C[clean_orders]
  B --> D[clean_products]
  B --> E[clean_geo_zip and clean_geo_city]
  B --> F[repair_log for active generation]
  C --> G[Q1–Q7 and retrospective feature pipeline]
  D --> G
  E --> G
```

The checks are descriptive data-quality actions, not evidence that repair improves predictive performance. The E9 CSV source audit itself does not mutate rows; this package separately checks the currently approved repaired generation. Source-timezone attestation remains blocked, and the retrospective protocol/test-independence labels are unchanged.
