# G2 / W4 — timestamp UTC và chọn cặp E1/E8 mới nhất

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Loại bằng chứng:** `TECHNICAL_RUNTIME`

## Thay đổi

- Runner E1 ghi `generated_at_utc` vào `retrospective_run.json`; runner E8 ghi cùng trường vào `e8_manifest.json`.
- API chọn cặp E1/E8 mới nhất có protocol và `evaluation_run_id` khớp. Trước khi trả dữ liệu, API kiểm tra SHA-256 protocol, run manifest và các CSV metric/R được manifest tham chiếu. Khi có timestamp thì dùng timestamp để xếp thứ tự; artifact cũ không có trường này dùng số version của thư mục.
- Cả hai Compose cấu hình mount cây artifact nghiên cứu ở chế độ chỉ đọc. Dashboard hiển thị timestamp E1/E8 nếu artifact có ghi.

## Kiểm tra

- Artifact hiện có vẫn chọn `v6-e1-retrospective-h60-r1` và cặp E8 tương ứng; E1/E8 `generated_at_utc` đều `null`, được giữ nguyên là chưa ghi.
- `GET /research/v6` qua FastAPI harness cô lập trả HTTP 200, hash đầu vào khớp, response có 5 model. Harness không khởi động MongoDB/Redis.
- `npm run build`, Python compile cho API và hai runner, response validation bằng Pydantic và `git diff --check` thành công.

## Giới hạn

- Không sửa timestamp ngược cho artifact V1 và không chạy lại E1/E8 trong phase này; timestamp thật sẽ có ở lần tạo artifact kế tiếp.
- Chưa nghiệm thu bằng trình duyệt hoặc qua full Compose; W4 vẫn `PARTIAL_V6`.
