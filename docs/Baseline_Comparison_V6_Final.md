# A01/A02 — So sánh cuối cùng XGBoost và baseline

**Đánh giá:** `v6-e1-retrospective-h60-r1`<br>
**Source generation:** `ca33f828ff3540c19b26aa22150a56ef`, version `1`<br>
**Source manifest SHA-256:** `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5`<br>
**Protocol SHA-256:** `a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361`<br>
**Thiết kế:** A_core, H=60, S_A, temporal test, `n=13.558`, positive `1.377`, prevalence `10,1564%`. Protocol `draft`, test `partially_exposed`; đây là so sánh hồi cứu.

## Bảng metric trên cùng cohort

| Model | Model ID | AP | ROC-AUC | Precision@5% | Recall@5% | Brier raw | Brier calibrated | F1 tại threshold khóa |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Constant train prior | `v6-e1-retrospective-h60-r1_constant_a5ad0f45aad2` | 0,10156 | 0,50000 | N/A* | N/A* | 0,09134 | 0,09134 | 0,18440** |
| Logistic Regression | `v6-e1-retrospective-h60-r1_logistic_a5ad0f45aad2` | 0,17248 | 0,58510 | 0,26549 | 0,13072 | 0,24838 | 0,09531 | 0,18526 |
| Random Forest | `v6-e1-retrospective-h60-r1_random_forest_a5ad0f45aad2` | **0,18263** | **0,59386** | **0,28614** | **0,14089** | 0,23399 | 0,09454 | **0,22888** |
| Spark GBT | `v6-e1-retrospective-h60-r1_spark_gbt_a5ad0f45aad2` | 0,17148 | 0,58673 | **0,28614** | **0,14089** | **0,08931** | 0,09348 | 0,19668 |
| XGBoost | `v6_a_core_dev_fd1e46f1119c` | 0,18037 | 0,58778 | 0,27581 | 0,13580 | 0,24071 | **0,09335** | 0,21956 |

`*` Constant score assigns the same probability to every order, so it has no meaningful ranking at top 5%. A stable order-ID tie breaker can produce numbers, but those values would be arbitrary and are intentionally shown as N/A. `**` Thresholded F1 is included for completeness; the constant prediction does not rank risk.

The constant probability is `p_train = 1.563 / 14.096 = 0,11088252`, fitted from train labels only. Its test Brier is `0,09133532`, lower than each model's calibrated Brier in this run. Lower Brier indicates better squared probability error on this test; it does not establish independent calibration quality.

## XGBoost minus each baseline

| Baseline | ΔAP (XGB − baseline) | Paired cluster-bootstrap 95% CI | Interpretation |
|---|---:|---:|---|
| Logistic Regression | +0,007893 | [−0,002858; +0,018314] | CI contains zero; not enough evidence that XGBoost AP is higher. |
| Random Forest | −0,002251 | [−0,008565; +0,004362] | CI contains zero; point estimate favors RF, but difference is not established. |
| Spark GBT | +0,008896 | [+0,000920; +0,016883] | CI is above zero for this retrospective comparison; protocol/test limitations still apply. |
| Constant train-prior baseline | +0,078810 | Not estimated | Constant is a non-ranking reference; no paired model ranking CI is reported. |

The bootstrap uses the same stored per-order predictions, labels and connected customer/review clusters across the four learned models, 1,000 paired draws, seed 42. The outputs and implementation are [pairwise bootstrap report](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/report.md), [CSV](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/pairwise_cluster_bootstrap.csv), [RF-specific CSV](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/xgb_vs_rf_bootstrap.csv), [JSON](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/pairwise_cluster_bootstrap.json) and [builder](../scripts/build_v6_xgb_rf_cluster_bootstrap.py).

The static model table is [baseline_comparison_final.csv](baseline_comparison_final.csv), generated from the E1 `test_metrics.csv`, `top_k.csv` and `retrospective_run.json`. Per-order outputs are in [E1 predictions](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/test_predictions.parquet); the E1 evaluator is [run_v6_retrospective.py](../04_ml/run_v6_retrospective.py). The random-forest paired interval above was recomputed against this exact `ca33…` E1/E8 lineage rather than copied from the older `f356…` comparison artifact.

## Trả lời câu hỏi phản biện: “XGBoost có thật sự tốt hơn baseline không?”

Chưa có căn cứ để nói XGBoost tốt hơn toàn bộ baseline. Trên cùng 13.558 đơn S_A của temporal test, Random Forest có AP 0,18263 và ROC-AUC 0,59386, cao hơn XGBoost tương ứng 0,18037 và 0,58778. ΔAP XGBoost−Random Forest là −0,00225; CI paired cluster bootstrap 95% [−0,00856; +0,00436] chứa 0, nên chênh lệch này chưa được xác nhận. Với Logistic Regression, ΔAP là +0,00789 nhưng CI 95% [−0,00286; +0,01831] cũng chứa 0. Spark GBT có AP thấp hơn XGBoost và CI chênh lệch hiện nằm trên 0 trong phép so sánh hồi cứu, nhưng không khắc phục được việc protocol còn draft và test partially exposed. Về Brier, constant train-prior baseline đạt 0,09134, thấp hơn Brier calibrated của cả bốn mô hình; do đó không thể tuyên bố XGBoost cải thiện calibration so với constant. Kết luận phù hợp là XGBoost có một số metric/so sánh thuận lợi, nhưng không phải mô hình thắng trên mọi metric và chưa được xác nhận độc lập.

**Caveat chung:** các CI mô tả bất định có điều kiện trên model/cohort đã lưu; chúng không xóa việc test `partially_exposed`, không phải independent validation và không dùng để tune lại model.
