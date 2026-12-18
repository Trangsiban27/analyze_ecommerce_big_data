# E3 V6 · Retrospective grouped feature ablation

**Evidence:** `RETROSPECTIVE_OBSERVATION_PROXY`; H=60; S_A only. The source and E1 protocol record test independence as `partially_exposed`, and the formal protocol remains `draft`. This report does not claim an independent holdout.

All feature construction uses train/val_tune/test S_A IDs; preprocessing is fitted on train, and model candidate selection uses val_tune only. No candidate or feature group was selected from test metrics. The test is reported once here as a retrospective result. A_core scoring is checked against the stored E1 run.

## Test metrics

| Variant | AP | Recall@5% | ΔAP vs reference | Selected candidate |
|---|---:|---:|---:|---:|
| a_extended_without_basket_composition | 0.1358 | 0.0864 | -0.0506 | 1 |
| a_extended_without_calendar | 0.1866 | 0.1460 | +0.0002 | 0 |
| a_extended_without_geography | 0.1787 | 0.1460 | -0.0077 | 1 |
| a_extended_without_product_catalog | 0.1809 | 0.1467 | -0.0055 | 3 |
| a_extended_without_transaction_value | 0.1803 | 0.1344 | -0.0062 | 0 |
| a_core_plus_eta | 0.1812 | 0.1496 | +0.0008 | 1 |
| a_extended_plus_eta | 0.1765 | 0.1344 | -0.0099 | 2 |
| a_core | 0.1804 | 0.1358 | — | 1 |
| a_extended | 0.1864 | 0.1496 | — | 1 |

## Paired cluster-bootstrap differences

Differences are right minus left; the bootstrap resamples connected customer/review components (1,000 draws, seed 42). Intervals quantify sampling variability only and do not repair prior test exposure.

| Contrast | Metric | Δ | 95% CI |
|---|---|---:|---:|
| drop_calendar | ap | +0.0002 | [-0.0052, +0.0055] |
| drop_calendar | recall_at_5pct | -0.0036 | [-0.0153, +0.0051] |
| drop_geography | ap | -0.0077 | [-0.0146, -0.0011] |
| drop_geography | recall_at_5pct | -0.0036 | [-0.0134, +0.0084] |
| drop_basket_composition | ap | -0.0506 | [-0.0650, -0.0393] |
| drop_basket_composition | recall_at_5pct | -0.0632 | [-0.0794, -0.0462] |
| drop_transaction_value | ap | -0.0062 | [-0.0115, -0.0012] |
| drop_transaction_value | recall_at_5pct | -0.0153 | [-0.0267, -0.0053] |
| drop_product_catalog | ap | -0.0055 | [-0.0147, +0.0025] |
| drop_product_catalog | recall_at_5pct | -0.0029 | [-0.0167, +0.0082] |
| add_eta_to_a_core | ap | +0.0008 | [-0.0040, +0.0056] |
| add_eta_to_a_core | recall_at_5pct | +0.0138 | [+0.0029, +0.0219] |
| add_eta_to_a_extended | ap | -0.0099 | [-0.0174, -0.0031] |
| add_eta_to_a_extended | recall_at_5pct | -0.0153 | [-0.0281, -0.0042] |

## SHAP alignment

Grouped SHAP is taken from the paired development-only E3 run on val_tune, not computed from test labels. The small number of groups makes the rank correlation descriptive only.

| Group | Test ΔAP when removed | Development mean absolute SHAP (log-odds) |
|---|---:|---:|
| calendar | +0.0002 | 0.132855 |
| basket_composition | -0.0506 | 0.096465 |
| geography | -0.0077 | 0.066016 |
| transaction_value | -0.0062 | 0.036790 |
| product_catalog | -0.0055 | 0.027392 |

Grouped SHAP vs test ΔAP rank correlation: 0.000 (descriptive; five groups). A mismatch between global contribution rank and ablation effect is not a model defect: SHAP attribution and retrained-model ablation measure different quantities.

## Limits

A_extended catalog and location fields are static snapshot assumptions without event-time history. This run does not change the registered test status, lock the formal protocol, establish causal effects, or qualify the bundle for release. See [manifest](manifest.json) for lineage and hashes.
