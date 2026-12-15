# E14 V6 · A_core so với A_extended

Đánh giá hồi cứu theo H=60 ngày, mốc `2018-09-02T23:59:59` và cùng test temporal E1. Test `partially_exposed`; giao thức chính thức `draft`. Mọi biến catalog/vị trí trong A_extended là giả định ổn định từ snapshot, không có version history. Chỉ XGBoost được fit; cùng bốn ứng viên, số vòng và seed của tuning budget G1 được dùng cho cả bốn biến thể, chọn AP trên `val_tune`, hiệu chỉnh Platt trên `val_calibrate`.

## Cohort chung

| Split | Đơn trong cohort | Đủ H | `S_A` | Dương | Âm |
|---|---:|---:|---:|---:|---:|
| train | 23,297 | 15,128 | 14,096 | 1,563 | 12,533 |
| val_tune | 22,133 | 9,027 | 8,613 | 907 | 7,706 |
| val_calibrate | 28,147 | 14,274 | 13,625 | 2,208 | 11,417 |
| test | 25,844 | 13,868 | 13,558 | 1,377 | 12,181 |

## Kết quả test

| Tier | Số chiều | AP | Recall@5% | Precision@5% | Brier sau calibration |
|---|---:|---:|---:|---:|---:|
| A_core | 35 | 0.1804 | 0.1358 | 0.2758 | 0.0934 |
| A_core + ETA | 37 | 0.1812 | 0.1496 | 0.3038 | 0.0941 |
| A_extended | 243 | 0.1864 | 0.1496 | 0.3038 | 0.0926 |
| A_extended + ETA | 245 | 0.1765 | 0.1344 | 0.2729 | 0.0931 |

`A_core` khớp score XGBoost E1 theo từng `order_id`; E14 chỉ thay đổi nhóm đặc trưng đã đăng ký. AP dùng score thô (Platt đơn điệu nên ranking giữ nguyên); Brier dùng xác suất đã fit calibration trên `val_calibrate`.

## Chênh lệch ghép cặp và CI 95%

Bootstrap theo connected components khách/review, ghép đúng từng đơn test. Các khoảng này mô tả bất định trên test đã từng được dùng trong artifact cũ, không khôi phục tính độc lập.

| So sánh | Metric | Δ | CI 95% | Cụm |
|---|---|---:|---:|---:|
| A_extended − A_core | ap_calibrated | 0.0060 | [-0.0022, 0.0152] | 13,418 |
| A_extended − A_core | recall_at_5pct | 0.0138 | [0.0000, 0.0259] | 13,418 |
| A_core + ETA − A_core | ap_calibrated | 0.0008 | [-0.0039, 0.0054] | 13,418 |
| A_core + ETA − A_core | recall_at_5pct | 0.0138 | [0.0035, 0.0220] | 13,418 |
| A_extended + ETA − A_extended | ap_calibrated | -0.0099 | [-0.0172, -0.0022] | 13,418 |
| A_extended + ETA − A_extended | recall_at_5pct | -0.0153 | [-0.0267, -0.0042] | 13,418 |
| A_extended + ETA − A_core + ETA | ap_calibrated | -0.0047 | [-0.0132, 0.0057] | 13,418 |
| A_extended + ETA − A_core + ETA | recall_at_5pct | -0.0153 | [-0.0280, -0.0022] | 13,418 |

## Giả định, thiếu dữ liệu và ETA

A_extended thêm category và kích thước sản phẩm của item giá cao nhất, seller state/ZIP, `max_distance_km` và `same_state_flag`. Feature list và số chiều nằm trong [feature changes](feature_changes.csv), nguồn/availability trong [feature availability](feature_availability.csv), missing theo split trong [feature missingness](feature_missingness.csv). Không đưa payment, actual delivery, review hoặc ID thuần vào vector.
Geolocation chính dùng coordinate-wise median trên ZIP từ 1,000,132 dòng tọa độ trong bounds; giữ dòng lặp. Độ nhạy median có/không exact-dedup dịch chuyển median 0.0331 km và P95 0.3469 km trên ZIP ghép được. Chi tiết ở [geolocation sensitivity](geolocation_sensitivity.csv).
ETA được dùng như sensitivity. Từ điển Olist mô tả `order_estimated_delivery_date` là ngày ước tính đã thông báo cho khách tại lúc mua ([từ điển dữ liệu Olist](https://github.com/aduverger/olist/blob/master/data/README.md)); CSV vẫn là snapshot không version hóa, nên E14 không dùng ETA để thay A_core chính. ETA thiếu được median-impute theo train và có cờ missing.

## Giới hạn

A_extended là tái dựng giả định catalog/location ổn định; kết quả tăng điểm (nếu có) không chứng minh feature đó đã có tại checkout. Model selection dùng `val_tune`; calibration dùng `val_calibrate`; test chỉ dùng để báo metric/CI. `A_core` parity là check nội bộ trên E1, không phải serving parity. [Manifest](e14_manifest.json) · [Integrity checks](integrity_checks.csv) · [Metric theo split](split_metrics.csv) · [Prediction từng đơn](test_predictions.parquet)
