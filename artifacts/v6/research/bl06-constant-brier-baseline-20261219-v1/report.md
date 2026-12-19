# BL-06 · Train-fitted constant-probability Brier baseline

**Status:** `PASS_TRAIN_FIT_CONSTANT_BRIER_BASELINE_RETROSPECTIVE`. This verifies the already-recorded G1/E1 baseline; it does not refit or retune any model.

## Fit and scoring

The constant probability was fitted from the H=60 `S_A` **train** split only: 1,563 positive labels among 14,096 labeled orders, giving `p_train = 0.110882519864`. This equals the selected G1 `train_prior` and the constant raw score saved in the E1 test predictions. Validation and test prevalence were not used to fit the baseline.

The frozen constant probability was scored on 13,558 retrospectively labeled test orders (1,377 positives; test prevalence 10.156365%, shown descriptively only). Its recomputed Brier score is **0.09133532**, matching the E1 metric. The table includes raw and calibrated model scores; lower Brier is better.

| Model | Brier, raw | Brier, calibrated | Calibrated delta vs constant |
|---|---:|---:|---:|
| constant | 0.09133532 | 0.09133532 | +0.00000000 |
| logistic | 0.24837618 | 0.09530527 | +0.00396995 |
| random_forest | 0.23398726 | 0.09454168 | +0.00320636 |
| spark_gbt | 0.08931204 | 0.09348252 | +0.00214720 |
| xgboost | 0.24070857 | 0.09335221 | +0.00201689 |

## Interpretation and limits

The existing constant baseline's test Brier is lower than the calibrated Brier of each model in this E1 run. This is a descriptive calibration comparison on one retrospective cohort, not a basis for changing the selected model: protocol is `draft`, test independence is `partially_exposed`, and the test cohort is already exposed/partially exposed. The model ranking/AP comparison is a separate question from probability calibration.

The builder verifies hashes, source lineage, the exact H=60 train denominator and prevalence, equality to the G1 stored prior, per-order test scores, and all E1 raw/calibrated Brier values. It emits only aggregate counts/metrics and file hashes—no order identifiers.

See [`acceptance.json`](acceptance.json), [`brier_comparison.csv`](brier_comparison.csv), and [`manifest.json`](manifest.json).
