# T17 · Censoring và nhãn thiếu

**Kết quả:** PASS trên synthetic fixture. Đơn chưa đủ H, không có review hợp lệ trong H, giao sau H hoặc chưa quan sát được giao đều giữ `Y_main`/`Y_sens` là null; chúng không bị đổi thành lớp 0.

| Lý do | Đơn mỗi development split | Nhãn |
|---|---:|---|
| `RIGHT_CENSORED` | 1 | null |
| `MISSING_REVIEW_IN_H` | 1 | null |
| `DELIVERED_AFTER_H` | 1 | null |
| `DELIVERY_UNOBSERVED_AT_EVAL` | 1 | null |
| Đủ điều kiện `S_A` | 1 | 0 quan sát được |

- Ba split đều ghi count riêng theo disposition; mỗi split có 1 nhãn quan sát được và không có negative giả từ ca bị censor.
- `test_candidate`: maturity chỉ dựa trên thời điểm mua (`1` mature, `1` right-censored); số nhãn/dương/âm đều null và không đọc nhãn test.
- Regression: **1 passed in 0.39s**.

Đây là kiểm tra logic synthetic. H=60 retrospective và cohort source được báo ở T08; formal protocol vẫn `draft`, test `partially_exposed`.

[T08 temporal cohort](../g0-t08-temporal-split-v1/report.md) · [T17 regression](../../../../04_ml/tests/test_v6_t17_censoring.py)
