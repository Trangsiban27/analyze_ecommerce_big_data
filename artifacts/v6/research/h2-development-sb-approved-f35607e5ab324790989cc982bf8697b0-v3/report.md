# H2 matched S_B development-only feasibility run

**Result:** `DEVELOPMENT_ONLY_DESCRIPTIVE`; H2 remains `NOT_ADJUDICATED`.

**Source:** approved run `f35607e5ab324790989cc982bf8697b0`, version `1`.
**Protocol:** `draft`; test exposure is `partially_exposed`; **test metrics were not computed**.

## Matched development cohort

Only the G0 H=60 `train`, `val_tune`, and `val_calibrate` rows were read. The runner enforced the strict timing rule `purchase < delivery < first review ≤ purchase + 60 days`. Both models used the same matched `S_B` training orders and the same `val_tune` order IDs. The B model adds only `delivery_days`; the unverified estimated-delivery date and its derived `delay_days` / `is_late` are excluded.

| Development split | S_B orders | Positive labels |
|---|---:|---:|
| train | 13,740 | 1,323 |
| val_tune | 8,357 | 736 |
| val_calibrate | 12,576 | 1,350 |

## Paired `val_tune` metrics

| Model | Orders | Positive | AP_low | Precision@5% | Recall@5% |
|---|---:|---:|---:|---:|---:|
| A_core_on_S_B | 8,357 | 736 | 0.1663 | 0.2584 | 0.1467 |
| B_core_on_S_B | 8,357 | 736 | 0.1830 | 0.2560 | 0.1454 |

Paired order bootstrap `ΔAP (B − A)` = **+0.0168**, percentile 95% CI **[+0.0041, +0.0297]** (2,000 replicates). Paired customer/review cluster bootstrap gives CI **[+0.0039, +0.0295]** over 8,225 clusters (2,000 replicates; largest cluster 4 orders). Both intervals are development-only, not test-set confidence intervals.

## Interpretation limits

The frozen XGBoost depth/round count came from G1 development selection, whose `val_tune` includes these same orders. This run is therefore feasibility/descriptive and not an independent evaluation; it does not adjudicate H2. The cluster bootstrap groups orders through shared customer or canonical review, using only hash-pinned development metadata from Chapter 4. The existing test is `partially_exposed` and was never read by this runner. A future fresh independent cohort or an explicitly approved protocol is required for confirmatory inference.

Inputs and outputs are hash-pinned in [manifest](manifest.json); aggregate metrics are in [CSV](development_metrics.csv) and the order- and cluster-paired deltas are in [JSON](paired_delta.json).
