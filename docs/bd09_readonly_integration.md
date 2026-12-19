# Chạy nghiệm thu BD-09 trên snapshot Mongo đã duyệt

Lệnh này tạo một run read-only nối snapshot Mongo đang được duyệt, Spark Q1–Q7 và feature export, replay XGBoost/R, rồi kiểm tra dashboard data resolver. Script dùng `.env` mà không in URI hoặc thông tin xác thực.

```bash
.venv/bin/python scripts/run_v6_bd09_readonly_integration.py --run-id 20261219T094500Z
```

Mỗi `run-id` chỉ dùng một lần. Nếu một phase con đã hoàn tất nhưng bước sau dừng, có thể tiếp tục với cùng run ID; script kiểm tra trạng thái acceptance, lineage, hash feature export và hash các file bridge trước khi tái sử dụng artifact:

```bash
.venv/bin/python scripts/run_v6_bd09_readonly_integration.py \
  --run-id 20261219T094500Z --resume-stages
```

## Artifact của run hiện tại

- [Báo cáo tích hợp](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/report.md)
- [Acceptance tổng](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/acceptance.json)
- [Spark Q1–Q7 và feature export cùng run](../artifacts/v6/research/spark-demo-bd09-20261219T094500Z/report.md)
- [Bridge frozen XGBoost/R](../artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z/report.md)
- [Nghiệm thu UI Research](../artifacts/v6/research/bd09-protected-browser-acceptance-20261219-v3/report.md)

## Phạm vi và giới hạn

Run đọc snapshot `READY/APPROVED/REPAIRED` hiện có; không ghi MongoDB, không ingest lại CSV và không rebuild active repair/feature generation. Feature parquet được xuất trực tiếp từ Mongo feature pointer trong Spark run và bridge kiểm tra hash trước khi dùng. Q1–Q7 là mô tả hậu nghiệm, không phải predictor. Frozen XGBoost và R_A chỉ được replay để so parity với canonical E1/E8; model không được fit hoặc tune.

Dashboard resolver và giao diện route `/admin/research/analytics/ml-r` đều được kiểm tra cho lineage hiện tại. UI acceptance xác nhận trang đã render và bridge hiển thị; HTTP status và file screenshot không được lưu. Vì lần chạy không tái tạo ingest/repair trong cùng run và không tạo đánh giá độc lập, BD-09 cùng yêu cầu giảng viên “chứng minh triển khai Big Data” vẫn `PARTIAL`. Protocol tiếp tục `draft`, test `partially_exposed`, và T41 `BLOCKED_REFERENCE`.
