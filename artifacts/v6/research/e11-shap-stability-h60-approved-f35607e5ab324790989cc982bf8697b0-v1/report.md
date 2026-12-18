# E11 V6 · SHAP stability across development seeds

**Evidence:** `DEVELOPMENT_ONLY`; H=60; only train/val_tune features and labels are used. No test labels, test predictions, or test metrics are read or produced.

The selected A_extended candidate and tree-round count are fixed from G1/E3 development; only the XGBoost random seed changes across 20 fits. This is a seed-sensitivity analysis, not hyperparameter tuning. Global grouped SHAP is measured on the same val_tune rows in raw-margin/log-odds space.

## Results

Val_tune AP across seeds: mean 0.1923, SD 0.0033, range [0.1872, 0.1992].
Pairwise SHAP group-rank Spearman: median 1.000; 5th–95th percentile [0.700, 1.000].
Maximum raw-margin additivity residual across all seed/val_tune rows: 4.77e-07; tolerance `1e-5`, violations 0.

| Group | Mean absolute grouped SHAP | Seed SD | Mean rank | Rank range |
|---|---:|---:|---:|---:|
| basket_composition | 0.097844 | 0.003132 | 1.70 | 1–2 |
| calendar | 0.116745 | 0.027315 | 1.35 | 1–3 |
| geography | 0.072725 | 0.003450 | 2.95 | 2–3 |
| product_catalog | 0.029561 | 0.003275 | 5.00 | 5–5 |
| transaction_value | 0.044447 | 0.005891 | 4.00 | 4–4 |

## Interpretation limits

Seed stability only describes this fitted development design. It does not establish ranking stability on new populations or causal importance. E3 retrospective test metrics remain separately labeled `partially_exposed`; protocol lock and release gates are unchanged. Existing T11/T12 fixture evidence covers serving parity and additivity for a single technical bundle, not production release.

Artifacts: [group stability](e11_group_importance_stability.csv), [seed results](e11_seed_results.csv), [pairwise ranks](e11_pairwise_rank_correlations.csv), [manifest](manifest.json).
