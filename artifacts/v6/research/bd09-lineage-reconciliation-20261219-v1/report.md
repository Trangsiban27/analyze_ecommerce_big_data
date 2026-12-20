# BD-09 · Reconciliation report

**Result:** `PASS_LINEAGE_RECONCILIATION_PARTIAL_INTEGRATION`; checklist BD-09 remains **PARTIAL**.

**Repository HEAD before audit:** `869decde33e28d9ba791d83747d7e61b39d57766`.

This audit confirms that live Mongo, the recorded Spark Q1–Q7 run, the reproduced Chapter 4 bundle, the current E1/E8 model/R pair, and the research dashboard payload resolve to the same approved Olist source run and digest.

## Evidence

| Stage | Current evidence | Result |
|---|---|---|
| MongoDB | `analytics_service` read-only role; live registry is `APPROVED/REPAIRED`; no writes | PASS |
| PySpark | Q1–Q7 aggregate run; 7 queries and 18 acceptance checks; source/repair/feature/label lineage pinned | PASS |
| R / ML | Chapter 4 same-lineage reproduction: 28 metrics, max absolute difference 0.0; E1/E8 run `v6-e1-retrospective-h60-r1`; bundle `97a647297de5d8ce7962e2ad816df3054c180f57a849c25874d0a91b9cf8ff02` | PASS within retrospective scope |
| Dashboard | Backend data function returns one E1/E8 item and verifies artifact hashes; 5 model rows | PASS at service-function scope |

**Common Olist source:** `f35607e5ab324790989cc982bf8697b0`, version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`. Spark additionally pins repair `08901c8f5be346f9825c966a4f36670d` and feature `d1e9ab9c4d4d463ab810c05988f0f04f`.

## Why BD-09 remains partial

The stages share the same approved raw-source digest, but this is a reconciliation of existing stage outputs, not a linear Olist → MongoDB → Spark → ML/R → dashboard execution. E1/ML and R use pinned local G0/E1/E8 inputs and do not consume the Q1–Q7 Spark aggregate outputs. E1/R metadata also lack the Spark feature run ID, and the dashboard response does not expose the repair/feature IDs. This report does not test authenticated HTTP or browser rendering.

To close BD-09 strictly, wire a source-verified Spark feature export into the ML/R input contract, record its repair/feature run IDs with the resulting model/evaluation artifacts, publish that matching E1/E8 lineage to the dashboard, and verify the protected endpoint in an authenticated browser session. Do not promote this package to independent or online validation.

Full, non-row-level summaries and hashes are in [acceptance.json](acceptance.json) and [manifest.json](manifest.json). No order-level identifiers or credentials are included.
