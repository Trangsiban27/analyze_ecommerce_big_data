# Acceptance tái lập Chương 4

**Kết quả:** `PASS_REPRODUCIBILITY_CHECKS`. Runner mới tái tạo bundle Chương 4 từ cùng source lineage, evaluation protocol, inputs và code hashes.

- Cohort/split counts khớp tuyệt đối với reference; 4 model IDs và n/polarity mỗi model khớp.
- Toàn bộ input/code hashes khớp reference; tối đa chênh lệch metric là `0.00000000` (ngưỡng absolute `0.0001`).
- Xem [bảng metric diff](metric_comparison.csv), [acceptance JSON](acceptance.json), [gói tái lập mới](../ch4-r-reproduction-20261219-v1/report.md) và [hướng dẫn](../../../../docs/Reproduce_Chapter_4_R.md).

Đây là tái lập hồi cứu trên cùng snapshot; protocol vẫn `draft`, test `partially_exposed`. Acceptance này không phải xác nhận độc lập hoặc đánh giá live.
