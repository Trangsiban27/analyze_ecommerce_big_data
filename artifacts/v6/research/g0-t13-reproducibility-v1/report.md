# T13 · Lặp lại pipeline V6 trên development

**Kết quả:** PASS trong tolerance cho hai lần chạy độc lập với cùng source, G0 split, code, seed `42` và cùng immutable Spark image. Membership/order, trials, preprocessing, calibration, metadata và các file model bundle giống hệt; bảng metric và prediction cùng giá trị trong sai số cho phép. `development_predictions.parquet` có byte hash khác do nhiễu số học ở mức dưới tolerance; `development_run.json` khác theo vì lưu hash parquet.

- Split development: `{"train": 14096, "val_calibrate": 13625, "val_tune": 8613}`.
- Sai khác metric số tối đa: `1.11022302463e-16`; sai khác score tối đa: raw `2.22044604925e-16`, calibrated `3.33066907388e-16`; ngưỡng cho phép `1e-12`.
- Byte hash khớp: **7/10**; các output có hash khác: `development_metrics.csv, development_predictions.parquet, development_run.json`. Hash model JSON, preprocessing, calibration/threshold và metadata vẫn giống hệt.
- Seed: `42`; Spark GBT `3.5.7` trong image `sha256:9e982a379eba71bb3fadc90eccf8e0f64e82e3d258db36bed69de90c32cf12c5`; host package versions: `{"numpy": "2.5.4", "pandas": "3.1.1", "pyspark": "3.5.9", "scikit-learn": "1.9.1", "xgboost": "3.4.1"}`.
- Cả hai run đều `DEVELOPMENT_ONLY`, `test_metrics_computed=false`, chỉ gồm train/val_tune/val_calibrate. Preflight chỉ đọc timestamp và danh tính candidate split, không đọc cột nhãn test.

T13 xác nhận khả năng lặp lại của **runner hiện tại**, không chứng minh byte identity với G1 lịch sử có runner hash khác. Bundle vẫn `DEVELOPMENT_ONLY`; protocol `draft`, test independence `partially_exposed`. Kết quả này không phải đánh giá độc lập và không nâng release gate.
