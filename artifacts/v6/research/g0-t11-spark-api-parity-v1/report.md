# T11 · Spark/Python/API parity audit

**Kết quả:** PASS trên technical fixture, 12,541 dòng hợp lệ và 35 feature. Không huấn luyện hoặc tính lại metric test; inference dùng booster, preprocessing và calibration đã đóng gói. Ledger G2/E1 chỉ dùng đối chiếu lineage và sai lệch cross-runtime.

| Đối chiếu | Sai số tuyệt đối lớn nhất |
|---|---:|
| `python_vs_spark_raw` | 0 |
| `python_vs_api_raw` | 0 |
| `spark_vs_api_raw` | 0 |
| `python_vs_spark_margin` | 0 |
| `python_vs_api_margin` | 0 |
| `spark_vs_api_margin` | 0 |
| `python_vs_spark_calibrated` | 0 |
| `python_vs_api_calibrated` | 0 |
| `spark_vs_api_calibrated` | 0 |
| `threshold_abs_diff` | 0 |

- Cohort E1 có 13.558 đơn `S_A`; 12.541 đơn qua contract/range API được đối chiếu. 1.017 đơn OOD không thuộc parity vector/score.
- Vector Spark/Python/API: khớp chính xác 12,541/12,541; schema và thứ tự feature khớp bundle.
- Threshold: `0.299818314969`; quyết định Spark/API và Python/API: 0 mismatch.
- Ngưỡng score: `1e-09`. Runtime: Python 3.12.16, PySpark 3.5.7, XGBoost 3.4.1.
- Artifact G2 lịch sử chạy trên runtime khác; sai lệch xác suất tối đa được ghi riêng trong `summary.json`, không dùng làm cổng parity cùng runtime.
- Scope vẫn `TECHNICAL_FIXTURE`; bundle G1 là `DEVELOPMENT_ONLY`, test `partially_exposed`, protocol `draft`. Đây chưa phải gate release trên bundle `EVALUATED_V6`.
