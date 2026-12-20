# E3 V6 · Development-only feature ablation

**Evidence class:** `DEVELOPMENT_ONLY`; H=60; source lineage pinned to the approved repaired Olist snapshot. Feature generation, candidate selection, and scoring use train/val_tune only. No test labels, test predictions, or test metrics were read or produced.

## Design

The XGBoost candidate set and fixed tree-round budget come from the current G1 development run. Each encoder is fitted using train only. Candidate selection and the displayed ablation metric both use val_tune AP, so these values are exploratory and selection-optimistic; they are not an independent validation estimate. The calibration split is retained in the sealed development cohort but is not scored or used for model selection in this E3 run.

A_extended uses static product, seller, and geolocation snapshots without event-time history. It is a sensitivity tier and does not establish availability at checkout. Payment fields, actual delivery, review fields, and identifiers are excluded. A separate A_core/A_extended ETA sensitivity is reported as a development comparison.

## Val_tune results

| Variant | Feature count | AP | Recall@5% | ΔAP vs reference | Selected candidate |
|---|---:|---:|---:|---:|---:|
| a_extended_without_basket_composition | 241 | 0.1589 | 0.1136 | -0.0330 | 1 |
| a_extended_without_calendar | 241 | 0.1952 | 0.1411 | +0.0034 | 0 |
| a_extended_without_geography | 50 | 0.1864 | 0.1213 | -0.0055 | 1 |
| a_extended_without_product_catalog | 199 | 0.1873 | 0.1378 | -0.0045 | 3 |
| a_extended_without_transaction_value | 241 | 0.1954 | 0.1455 | +0.0036 | 0 |
| a_core_plus_eta | 37 | 0.1805 | 0.1290 | -0.0039 | 1 |
| a_extended_plus_eta | 245 | 0.1953 | 0.1356 | +0.0034 | 2 |
| a_core | 35 | 0.1844 | 0.1389 | — | 1 |
| a_extended | 243 | 0.1918 | 0.1290 | — | 1 |

Reference A_extended: AP=0.1918, Recall@5%=0.1290 on 8,613 val_tune orders (907 positive). Deltas are descriptive only.

## SHAP and grouped ablation

Native XGBoost contributions are computed on the selected A_extended model and val_tune. One-hot columns are summed back to their logical field before the absolute group contribution is summarized; this preserves the additivity of categorical grouping. The log-odds additivity residual is included in the summary JSON. The SHAP/AP-drop rank correlation uses only five broad groups and is descriptive, with no inferential claim.

| Group | ΔAP when removed | Group mean absolute SHAP (log-odds) |
|---|---:|---:|
| basket_composition | -0.0330 | 0.096465 |
| calendar | +0.0034 | 0.132855 |
| geography | -0.0055 | 0.066016 |
| product_catalog | -0.0045 | 0.027392 |
| transaction_value | +0.0036 | 0.036790 |

## Interpretation limits

This run closes a development-only implementation gap for E3. It does not close E3's retrospective test analysis, E11 seed/bootstrap stability, the formal protocol lock, test independence, or model release. Do not interpret the feature ranking causally or claim it predicts intervention impact.

Artifacts: [group metrics](e3_group_metrics.csv), [candidate trials](e3_candidate_trials.csv), [grouped SHAP](e3_grouped_shap.csv), [summary](e3_summary.json), [manifest](manifest.json).
