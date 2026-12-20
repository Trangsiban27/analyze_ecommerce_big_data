# BD-09 · Protected Research UI acceptance v3

**Result:** `PASS_AUTHENTICATED_RESEARCH_BRIDGE_VISIBLE` for the read-only integration run.

## Observed route

- Route: `/admin/research/analytics/ml-r` in the isolated in-app browser.
- The authenticated page rendered the V6 E1/E8 table and the “Liên kết feature Spark → R” card.
- UI state showed `MEASURED_RETROSPECTIVE`, protocol `draft`, test `partially_exposed`, and `XGBoost + R replay PASS`.
- The card displayed source run `f35607e5ab324790989cc982bf8697b0`, repair run `08901c8f5be346f9825c966a4f36670d`, feature run `d1e9ab9c4d4d463ab810c05988f0f04f`, 13,558 XGBoost rows compared, 13,418 R clusters, and E1/E8 parity as passed.
- The displayed lineage matches the feature artifact consumed by bridge `bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z` (SHA-256 `f190a24761e1fd775359888a5262fa5c0970563c91f8f7c904f0530c521001e9`).

## Limits

- The page was visually/accessibility-tree inspected. No HTTP status or screenshot file was captured.
- Account identifiers and credentials were not written to the evidence package.
- This confirms UI rendering and parity display; it does not make the retrospective test independent or upgrade research readiness.

Artifacts: [integration run](../bd09-integrated-readonly-20261219T094500Z/report.md), [Spark run](../spark-demo-bd09-20261219T094500Z/report.md), [Spark→ML/R bridge](../bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z/report.md), and [acceptance.json](acceptance.json).
