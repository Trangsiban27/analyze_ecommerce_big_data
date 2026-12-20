# BD-09 · Protected Research browser acceptance v2

**Result:** `PASS_AUTHENTICATED_BRIDGE_VISIBLE`; BD-09 remains **PARTIAL**.

On 19 December 2026 the local admin/research web and analytics API were rebuilt from the current checkout and the protected Research route was opened in an isolated browser session. The unauthenticated route redirected to the login page. After signing in through the Research portal, `/admin/research/analytics/ml-r` loaded the E1/E8 tables and the new `XGBoost + R replay PASS` provenance panel.

## Visible acceptance signals

- The authenticated page showed MongoDB ready, the E1/E8 run `v6-e1-retrospective-h60-r1`, source run `f35607e5ab324790989cc982bf8697b0`, version `1`, and the approved source digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- The bridge panel showed repair run `08901c8f5be346f9825c966a4f36670d`, feature run `d1e9ab9c4d4d463ab810c05988f0f04f`, and parity status `đạt`.
- The panel showed frozen XGBoost raw/calibrated score parity against E1 across 13,558 primary `S_A` rows and R_A coefficient/CI parity against E8.
- The overall page continued to label research `MEASURED_RETROSPECTIVE`, protocol `draft`, and test `partially_exposed`.
- Logout returned the isolated browser to the admin/research login page.

This confirms authenticated UI rendering of the new lineage evidence. The browser record does not capture a raw HTTP status and stores no account identifier, credential, screenshot, or order-level ID.

## Boundary

The page combines the canonical E1/E8 report with a matching Spark-fed frozen-model replay and R_A reproduction. It does not claim the canonical E1/E8 artifacts were rebuilt as one end-to-end run. Spark Q1–Q7 remain descriptive aggregations, the feature replay is retrospective on the already exposed test cohort, and no independent or online model-quality acceptance follows. BD-09 and the Big Data requirement remain **PARTIAL**.
