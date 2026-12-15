# E15 V6 · Audit H và chính sách review

Audit development chọn H=60 theo rule ghi trong G1: chọn H ngắn nhất có tỷ lệ nhãn trên matured ≥90%, ít nhất 500 dương ở từng tập và đủ hai lớp. Giao thức chính thức vẫn `draft`.

## Lựa chọn H chỉ trên development

| H | Split | Matured | Có nhãn | Nhãn/matured | Dương | Âm | Late review | Pass rule |
|---:|---|---:|---:|---:|---:|---:|---:|:---:|
| 30 | train | 19,131 | 16,961 | 88.7% | 1,617 | 15,344 | 469 | FAIL |
| 30 | val_calibrate | 21,208 | 17,868 | 84.3% | 2,226 | 15,642 | 551 | FAIL |
| 30 | val_tune | 16,735 | 14,812 | 88.5% | 1,552 | 13,260 | 340 | FAIL |
| 60 | train | 15,128 | 14,096 | 93.2% | 1,563 | 12,533 | 68 | PASS |
| 60 | val_calibrate | 14,274 | 13,625 | 95.5% | 2,208 | 11,417 | 33 | PASS |
| 60 | val_tune | 9,027 | 8,613 | 95.4% | 907 | 7,706 | 18 | PASS |
| 90 | train | 11,946 | 11,122 | 93.1% | 1,261 | 9,861 | 35 | PASS |
| 90 | val_calibrate | 7,013 | 6,734 | 96.0% | 924 | 5,810 | 4 | PASS |
| 90 | val_tune | 4,556 | 4,369 | 95.9% | 448 | 3,921 | 4 | FAIL |

H=30 không đạt coverage tối thiểu (thấp nhất 84.3%); H=90 thiếu positive tối thiểu (ít nhất ở val_tune có 448). H=60 là ứng viên ngắn nhất đạt rule trên development. Không dùng test để chọn H.

## Độ nhạy test theo H — hồi cứu

| H | Candidate | Matured | S_A | Dương | Prevalence | XGB AP* | Recall@5%* |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 30 | 25,844 | 20,259 | 19,139 | 1,831 | 9.57% | 0.1643 | 0.1344 |
| 60 | 25,844 | 13,868 | 13,558 | 1,377 | 10.16% | 0.1804 | 0.1358 |
| 90 | 25,844 | 7,616 | 7,448 | 803 | 10.78% | 0.1877 | 0.1345 |

*Metric dùng score XGBoost H=60 đã fit, không retrain theo H phụ; cohort/định nghĩa nhãn thay đổi theo H. Các số này chỉ là sensitivity mô tả, không dùng xếp hạng H hoặc chọn mô hình. CI theo H nằm trong [metric bootstrap](horizon_metric_bootstrap.csv).

## Phản hồi đầu và cuối trong cùng cửa sổ H

| Split | H | Cùng S_A | Nhãn đổi | Tỷ lệ đổi | Dương đầu | Dương cuối |
|---|---:|---:|---:|---:|---:|---:|
| train | 30 | 16,961 | 21 | 0.12% | 1,617 | 1,620 |
| val_tune | 30 | 14,812 | 12 | 0.08% | 1,552 | 1,552 |
| val_calibrate | 30 | 17,868 | 19 | 0.11% | 2,226 | 2,233 |
| test | 30 | 19,139 | 3 | 0.02% | 1,831 | 1,830 |
| train | 60 | 14,096 | 17 | 0.12% | 1,563 | 1,568 |
| val_tune | 60 | 8,613 | 8 | 0.09% | 907 | 909 |
| val_calibrate | 60 | 13,625 | 22 | 0.16% | 2,208 | 2,214 |
| test | 60 | 13,558 | 2 | 0.01% | 1,377 | 1,375 |
| train | 90 | 11,122 | 11 | 0.10% | 1,261 | 1,264 |
| val_tune | 90 | 4,369 | 5 | 0.11% | 448 | 449 |
| val_calibrate | 90 | 6,734 | 6 | 0.09% | 924 | 922 |
| test | 90 | 7,448 | 2 | 0.03% | 803 | 801 |

### Test H=60: last − first với XGBoost H=60

| Metric | Δ | CI 95% | Cụm |
|---|---:|---:|---:|
| ap | -0.0008 | [-0.0026, 0.0000] | 13,418 |
| recall_at_5pct | -0.0005 | [-0.0017, 0.0000] | 13,418 |

## Mốc quan sát và mức lộ test

| Mốc | Candidate | Matured | Có nhãn | Dương | Âm |
|---|---:|---:|---:|---:|---:|
| primary (2018-09-02T23:59:59) | 25,844 | 13,868 | 13,558 | 1,377 | 12,181 |
| cutoff_minus_7_days (2018-08-26T23:59:59) | 25,844 | 12,499 | 12,219 | 1,267 | 10,952 |

G0 ghi nhận overlap với 32 run legacy: 8,478 mã trong artifact lưu được, hoặc 8,750 khi gồm membership tái dựng. Lịch sử xem kết quả của con người chưa biết; trạng thái test `partially_exposed`. Vì vậy CI và metric test là hồi cứu, không phải test độc lập.

H chính được chọn bằng development evidence và rule G1 đã lưu. H phụ cùng first/last là phân tích sensitivity; không diễn giải khác biệt giữa H như hiệu quả mô hình. E1 đã dùng test để đánh giá nên E15 không khôi phục độc lập thống kê.

[Summary](e15_summary.json) · [Manifest](e15_manifest.json) · [Integrity checks](integrity_checks.csv) · [Development horizons](development_horizons.csv) · [Test horizons](test_horizons.csv) · [Label policy](label_policy_comparison.csv) · [Horizon metric CI](horizon_metric_bootstrap.csv) · [First/last metric CI](label_policy_bootstrap.csv)
