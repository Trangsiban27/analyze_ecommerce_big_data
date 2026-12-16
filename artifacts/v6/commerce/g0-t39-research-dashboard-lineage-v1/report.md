# T39 · Source lineage gate cho Research V6 dashboard

**Ngày:** 2026-12-16 (Asia/Ho_Chi_Minh)

**Trạng thái:** `CODE_CONTRACT`; chưa tái sinh hoặc thay đổi artifact E1/E8.

## Thay đổi

- Route `/research/v6` yêu cầu `research.read`, sau đó resolve nguồn Olist hiện hành qua registry/manifest đã duyệt trước khi đọc dashboard artifacts.
- Dashboard chỉ chọn E1 protocol, E1 run record và E8 manifest có cùng sáu trường `source_lineage` với nguồn hiện được duyệt.
- Lineage của nguồn được trả cùng dashboard item để người dùng biết nguồn của số liệu.
- Artifact lịch sử không có lineage không còn được phục vụ qua endpoint này; file cũ vẫn được giữ nguyên.

## Giới hạn

- Registry hiện vẫn `BUILDING`/`PENDING_REVIEW`, còn E1/E8 lịch sử thiếu lineage; endpoint sẽ không hiển thị metrics cho tới khi có nguồn được duyệt và artifacts tương ứng.
- Không chạy tests, API, MongoDB, build hoặc runtime. Không thay đổi dữ liệu hay artifact research.
