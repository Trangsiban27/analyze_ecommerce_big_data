# Chương 4 — Kết quả phân tích R theo current lineage

**Trạng thái:** `MEASURED_RETROSPECTIVE`; Olist snapshot `f35607e5ab324790989cc982bf8697b0` đã `APPROVED`, stage `REPAIRED`. Đây là kết quả hồi cứu có thể tái lập; **không phải** xác nhận hiệu năng triển khai hoặc đánh giá test độc lập.

## Giao thức và mẫu

- H = 60 ngày; nhãn `FIRST_VALID_REVIEW_ANSWER`; cutoff `2018-09-02T23:59:59`.
- E1/E8 cùng evaluation run `v6-e1-retrospective-h60-r1` và protocol SHA-256 `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.
- Formal protocol lock: `draft`; test independence: `partially_exposed`.
- E1 test predictions ghép đúng order ID với E8 S_A; số mẫu test retrospective: 25,844 tổng đơn, 13,558 có nhãn. Bốn model dùng cùng order IDs: logistic, random_forest, spark_gbt, xgboost.
- EDA phát triển dùng split train/validation; test chỉ được mô tả/đánh giá hồi cứu sau khi đã khóa các artifact hiện có. Do lịch sử test đã `partially_exposed`, không diễn giải các con số này như ước lượng không chệch ngoài mẫu.

## §4.1–4.2. Mô tả cohort, nhãn và đặc trưng

| Split | Số đơn | Đủ H | Nhãn S_A | Low rating |
| --- | --- | --- | --- | --- |
| train | 23297 | 15128 | 14096 | 1563 |
| validation_tune | 22133 | 9027 | 8613 | 907 |
| validation_calibrate | 28147 | 14274 | 13625 | 2208 |
| test_retrospective | 25844 | 13868 | 13558 | 1377 |

Số test selection theo E8 primary: `n_all=25,844`, `n_matured=13,868`, `n_S_A=13,558`, `n_S_B=13,246`. Bảng E8 mô tả đầy đủ các trạng thái delivery/review, tỷ lệ theo state/tháng/seller-count và SMD/missingness giữa các nhóm: [selection profile](e8_r/selection_profile.csv), [prevalence + CI](e8_r/selection_prevalence.csv), [SMD](e8_r/selection_smd.csv), [features/missingness](e8_r/selection_features.csv).

Các bảng mô tả đã xuất: [review distribution](review_distribution.csv), [numeric summary](numeric_summary.csv) cho A_core, A_extended và biến hậu nghiệm delivery/delay, [categorical feature distribution](categorical_feature_distribution.csv), [A_core feature drift SMD](feature_drift_smd.csv), [A_extended sensitivity drift](extended_feature_drift.csv), [low-rating rate by state](low_rate_by_state.csv), [cohort month](low_rate_by_month.csv), [seller count](low_rate_by_seller_count.csv), [delay bands](low_rate_by_delay_band.csv), [distance bands](low_rate_by_distance_band.csv), [category](low_rate_by_category.csv). Tỷ lệ nhóm có CI cluster-sandwich khi đủ cluster, nếu không đủ sẽ ghi rõ CI Wilson theo đơn. Cohort month dùng timestamp nguồn naive theo tháng São Paulo đã chốt trong giao thức; T41 vẫn chưa xác minh timezone nguồn độc lập. Khoảng cách và thuộc tính catalog được tái dựng từ CSV snapshot bằng builder đã hash-pin; đây là sensitivity `A_extended_static_snapshot_assumption`, không chứng minh các giá trị ấy có sẵn tại thời điểm checkout. Delivery/delay chỉ là biến hậu nghiệm, không thuộc predictor A. E8 SMD là mô tả selection, không chứng minh missing-at-random hay đã hiệu chỉnh selection bias.

![Tỷ lệ low rating theo độ trễ và khoảng cách](low_rate_delay_distance.png)

![Tỷ lệ low rating theo danh mục với CI và mẫu số](low_rate_by_category.png)

![Selection groups and frozen XGBoost score distributions](e8_r/selection_distributions.png)

## §4.3. Kiểm định và kích thước hiệu ứng

R chạy Spearman theo từng split; cluster-bootstrap CI cho Spearman và median-shift của Mann–Whitney được tính trên test retrospective chính. Các split phát triển giữ p-value/effect exploratory theo đơn và không dùng CI cluster. Kruskal–Wallis theo state/category báo ε² và Dunn-Holm; chi-square/Fisher/Cramér’s V theo delay, đa-seller, distance band và category. Với nhóm nhị phân, risk difference có hướng `late − on_time` hoặc `multi-seller − single-seller`, kèm cluster-bootstrap CI trên test. Các p-value kiểm định nhóm là order-level, không cluster-adjusted; CI bootstrap chỉ hiệu chỉnh uncertainty ở các đại lượng được ghi rõ. Xem [Spearman](hypothesis_spearman.csv), [Mann–Whitney](hypothesis_mann_whitney.csv), [Kruskal–Wallis](hypothesis_kruskal_wallis.csv), [Dunn-Holm](hypothesis_dunn_holm.csv), [chi-square/effect](hypothesis_chisquare.csv). Mọi liên hệ là mô tả, không diễn giải nhân quả.

## §4.4. Mô hình giải thích

R_A/R_B logistic được chạy trên mẫu S_A/S_B đã đăng ký, trong đó so sánh R_A với R_B giữ cùng S_B. Hệ số, OR, CI và cluster-robust SE nằm trong [E8 GLM](e8_r/glm_associations.csv); các tương quan Spearman hậu nghiệm ở [E8 associations](e8_r/spearman_associations.csv). Không đưa `delivery_days`/`is_late` vào vector dự báo A. Mô hình ordinal `MASS::polr` là phân tích phụ: [hệ số](ordinal_polr.csv), [diagnostic proportional-odds](ordinal_diagnostic.csv). Diagnostic dùng Wald test kiểu Brant trên bốn cumulative logits, sandwich covariance theo customer/review cluster; trạng thái `TESTED`, p-value `< 2.2e-16 (machine precision)` — proportional-odds bị bác bỏ trên development cohort. Đây là mô hình phụ trợ, không dùng làm predictor hay tuyên bố nhân quả.

## §4.5. R đánh giá mô hình

| Model | N | Prevalence | ROC-AUC | AP low | Recall@5% | Brier | F1@locked threshold |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logistic | 13558 | 0.1016 | 0.5851 | 0.1725 | 0.1307 | 0.0953 | 0.1853 |
| random_forest | 13558 | 0.1016 | 0.5939 | 0.1826 | 0.1409 | 0.0945 | 0.2289 |
| spark_gbt | 13558 | 0.1016 | 0.5867 | 0.1715 | 0.1409 | 0.0935 | 0.1967 |
| xgboost | 13558 | 0.1016 | 0.5878 | 0.1804 | 0.1358 | 0.0934 | 0.2196 |

Các score ghép cặp được so bằng DeLong trong R, Holm-corrected: [DeLong](delong_comparisons.csv). DeLong là phép thử cặp chuẩn với giả định iid; p-value không cluster-adjusted. Paired cluster bootstrap CI và chênh lệch giữa các model cho AP, Recall@5%, Brier và F1: [metric CIs](model_metric_cluster_ci.csv), [paired deltas](paired_metric_differences.csv). Threshold giữ nguyên từ E1, không chọn trên test. Đây là mô tả test retrospective đã exposed một phần, không dùng để tune/release.

| Model A | Model B | N paired | AUC A | AUC B | Δ AUC (B−A) | CI 95% low | CI 95% high | p Holm |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| logistic | random_forest | 13558 | 0.5851 | 0.5939 | 0.0088 | -0.0034 | 0.0209 | 0.6301 |
| logistic | spark_gbt | 13558 | 0.5851 | 0.5867 | 0.0016 | -0.0121 | 0.0154 | 1.0000 |
| logistic | xgboost | 13558 | 0.5851 | 0.5878 | 0.0027 | -0.0108 | 0.0161 | 1.0000 |
| random_forest | spark_gbt | 13558 | 0.5939 | 0.5867 | -0.0071 | -0.0158 | 0.0016 | 0.6301 |
| random_forest | xgboost | 13558 | 0.5939 | 0.5878 | -0.0061 | -0.0134 | 0.0013 | 0.6301 |
| spark_gbt | xgboost | 13558 | 0.5867 | 0.5878 | 0.0011 | -0.0084 | 0.0105 | 1.0000 |

![Paired-model average precision](model_ap_retrospective.png)

## §4.6. Tái lập và provenance

Manifest chứa SHA-256 của input Parquet, nguồn materialized, R/Python code và mọi artifact; [sessionInfo](sessionInfo.txt). Chạy lại từ root repo bằng:

```bash
./.venv/bin/python 04_ml/run_v6_chapter4_r.py
```

## §4.7. Commerce sau triển khai

Pipeline R Commerce đã chạy trên fixture mô phỏng 10 đơn và chỉ có đầu ra mô tả: [R report](../../commerce-batch/20261215T063021Z-dbf9cf5c/r_report_status.txt). Trạng thái là `DESCRIPTIVE_ONLY`, `inference=NOT_PERFORMED`, `model_metrics=NOT_COMPUTED`; đây không phải dữ liệu live từ Mongo. Đánh giá chất lượng online tiếp tục `NOT_EVALUABLE_YET` vì chưa có cohort H=60 và review trưởng thành; xem [maturity audit](../../commerce/g0-t41-monitoring-maturity-v1/report.md). Không gắn nhãn chất lượng dự báo online từ Olist retrospective hoặc fixture mô phỏng.

## Kết luận trạng thái Chương 4

**Đã hoàn tất phạm vi triển khai kỹ thuật §4.1–4.7:** mô tả cohort, kiểm định, mô hình giải thích, đối soát model bằng R, provenance tái lập và báo cáo Commerce mô tả. Kết luận khoa học vẫn bị giới hạn bởi protocol `draft`, test `partially_exposed`, feature distance/category chỉ là giả định snapshot tĩnh, T41 `BLOCKED_REFERENCE`, và Commerce online-quality `NOT_EVALUABLE_YET`. Các trạng thái này được giữ rõ, không thay bằng kết quả legacy hoặc fixture mô phỏng.
