# G2 / W4 — bảng thực nghiệm V6 và thống kê R

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Loại bằng chứng:** `TECHNICAL_ARTIFACT`

## Triển khai

- Thêm `GET /research/v6`, đọc artifact E1/E8 tại đường dẫn cấu hình; request không nhận tên file/path từ client và chỉ đọc dữ liệu.
- Docker Compose analytics mount hai thư mục E1/E8 ở chế độ read-only.
- Trang `/analytics/ml-r` có panel riêng cho V6: trạng thái protocol/exposure, `run_id`, H, split/cohort, mốc quan sát, mẫu số, prevalence, AP, Precision/Recall@5%, Brier, confusion matrix, CI bootstrap, OR và Spearman.
- Kết quả từ `experiment_results` và `03_r_analysis/tables` được tách nhãn legacy. Giá trị thiếu hiển thị `—`, không đổi thành 0. Artifact E1 chưa có timestamp chạy chính xác nên UI không suy ra từ mtime.

## Kiểm tra artifact

Gọi service đọc trực tiếp các artifact đã version hóa. Kết quả: `available=true`, run `v6-e1-retrospective-h60-r1`, 5 mô hình, 2 dòng CI ghép cặp, 4 OR từ R_A và 3 tương quan Spearman. SHA-256 protocol và 7 CSV đầu vào khớp manifest; E8 `evaluation_run_id` khớp E1. Cohort chính: `test` / `S_A`, H=60; 13.558 đơn có nhãn, 1.377 nhãn dương, prevalence 10,16%. E8 ghi ngày tạo bảng `2026-12-14`.

Trạng thái artifact trả về giữ nguyên `MEASURED_RETROSPECTIVE`, `partially_exposed`, protocol `draft`, cùng hash protocol và bundle. Đây không phải xác nhận holdout độc lập hoặc bundle đã release.

## Kiểm tra mã và giới hạn

- `npm run build`, `python -m compileall -q api/app`, kiểm tra response bằng Pydantic và `git diff --check` thành công.
- Smoke check `GET /research/v6` qua HTTP bằng FastAPI harness cô lập trả 200; response model hợp lệ, E1/E8 cùng run, hash đầu vào khớp, trả 5 model/2 CI/4 OR/3 Spearman. Harness không khởi động MongoDB/Redis; đây chưa phải kiểm tra full Compose.
- Chưa kiểm tra UI bằng trình duyệt; W4 chưa được nghiệm thu end-to-end.
- E1 hiện không lưu timestamp chạy chính xác; cần bổ sung timestamp trong runner khi tạo run mới.
- Bundle vẫn `DEVELOPMENT_ONLY`; protocol `draft` và test đã `partially_exposed`, nên W4 và Prototype W1–W4 giữ trạng thái `PARTIAL_V6`.
