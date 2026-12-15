# E5 V6 · Temporal và random trên cohort H=60

Run ID: `v6-e5-retrospective-h60-v2`.

Đây là phép so sánh hồi cứu trên cùng định nghĩa nhãn `FIRST_VALID_REVIEW_ANSWER` và cùng điều kiện matured/giao/review trong H. Giao thức chính thức vẫn `draft`; test `partially_exposed`. Random được chia theo `order_id` trước khi lọc nhãn, trên toàn cửa sổ mua V6 đến `b4`; do đó nó có thể học từ đơn muộn hơn một phần đơn test. Chênh lệch temporal–random là mô tả độ lạc quan của random split, không phải ước lượng nhân quả hay kiểm định độc lập.

## Cohort và maturity

Mốc quan sát proxy: `2018-09-02T23:59:59`; H = 60 ngày. Temporal test gồm 25,844 đơn ứng viên, 13,868 đủ H và 13,558 `S_A`. Random test gồm 19,885 đơn ứng viên, 17,494 đủ H và 16,754 `S_A`. Phân hoạch và mẫu số theo split ở [random cohort coverage](random_cohort_coverage.csv).

## Temporal theo tháng mua

Bảng metric chỉ tính tháng có ít nhất 200 nhãn dương và 200 nhãn âm; tháng không đủ H hoặc không đủ lớp vẫn có coverage/prevalence nhưng metric để null. [Metric tháng × model](monthly_temporal_metrics.csv) · [Biểu đồ SVG](monthly_temporal_metrics.svg)

| Tháng | Đơn | Đủ H | Censored | `S_A` | Dương | Tỷ lệ có nhãn/đủ H | AP XGBoost | Recall@10% | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2018-05 | 6,873 | 6,873 | 0 | 6,703 | 722 | 0.9753 | 0.1912 | 0.2091 | 0.0968 |
| 2018-06 | 6,167 | 6,167 | 0 | 6,045 | 599 | 0.9802 | 0.1870 | 0.2738 | 0.0910 |
| 2018-07 | 6,292 | 828 | 5,464 | 810 | 56 | 0.9783 | — | — | — |
| 2018-08 | 6,512 | 0 | 6,512 | 0 | 0 | — | — | — | — |

## Temporal và random test

Hai test khác ngày mua và quy mô train; mọi chênh lệch cần đọc cùng coverage, không gán riêng cho temporal decay. Random model dùng cấu hình đã chọn trong development V6; calibration fit trên random `val_calibrate`, test random không dùng để chọn cấu hình.

| Model | AP temporal | AP random | Δ AP (random − temporal) | Recall@10% temporal | Recall@10% random | Brier temporal | Brier random |
|---|---:|---:|---:|---:|---:|---:|---:|
| constant | 0.1016 | 0.1335 | 0.0320 | 0.1031 | 0.1082 | 0.0913 | 0.1157 |
| logistic | 0.1725 | 0.2236 | 0.0512 | 0.2157 | 0.1994 | 0.0953 | 0.1124 |
| random_forest | 0.1826 | 0.2429 | 0.0603 | 0.2338 | 0.2235 | 0.0945 | 0.1110 |
| spark_gbt | 0.1715 | 0.2555 | 0.0840 | 0.2222 | 0.2383 | 0.0935 | 0.1101 |
| xgboost | 0.1804 | 0.2517 | 0.0714 | 0.2382 | 0.2320 | 0.0934 | 0.1103 |

## Overlap với test cũ

Random train chứa 9,543 nhãn thuộc temporal test (70.39% mẫu `S_A` temporal); do đó hai phép đo không độc lập. Overlap legacy tính từ ID test lưu và M1 test có thể tái dựng; xem [overlap giữa hai phép chia](temporal_random_split_overlap.csv) và [bảng exposure legacy](legacy_test_overlap.csv). Random chia theo order, không gom cụm theo khách/review. Human viewing history không có trong artifact; kết quả vẫn là hồi cứu.

| Population | n | Giao với legacy test IDs | Tỷ lệ |
|---|---:|---:|---:|
| temporal_test_candidates | 25,844 | 8,750 | 33.86% |
| temporal_test_S_A | 13,558 | 1,971 | 14.54% |
| random_test_candidates | 19,885 | 3,862 | 19.42% |
| random_test_S_A | 16,754 | 2,506 | 14.96% |

Không gọi chênh lệch này là temporal decay do mô hình: tỷ lệ nhãn, censoring, tháng mua và quy mô train khác nhau; hơn nữa, test V6 có overlap legacy và lịch sử xem kết quả của con người chưa biết. [Manifest và lineage](e5_manifest.json) · [Coverage random theo tháng/split](random_cohort_coverage.csv)

Parquet per-order `random_split_membership.parquet` và `random_test_predictions.parquet` được hash trong manifest nhưng bị `.gitignore` loại khỏi Git; tạo lại chúng bằng lệnh E5 trong README khi cần kiểm tra từng đơn. Các bảng tổng hợp, metric, manifest và báo cáo được lưu trong repository.
