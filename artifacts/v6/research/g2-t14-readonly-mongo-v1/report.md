# G2 / T14 — kiểm chứng API bằng Mongo principal chỉ đọc

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Loại bằng chứng:** `TECHNICAL_FIXTURE` và kiểm tra cấu hình deployment

## Thiết lập

- Dựng một Mongo container riêng có bật authentication, không mount volume và không dùng database Olist production.
- Tạo `olist_t14_fixture` với một order `T14-001`, feature snapshot và app principal có role Mongo `read` duy nhất trên database fixture.
- Chạy API hiện tại với `MONGO_URI` của app principal; `CACHE_MODE=off`; gắn bundle G1 A_core ở chế độ chỉ đọc.

## Kết quả

- `GET /health`: HTTP 200, Mongo `connected`, `read_only=true`.
- `GET /orders/T14-001?source=orders`: HTTP 200; prediction và SHAP được tạo từ serving bundle và khớp cả bốn trường `model_id`, `bundle_hash`, `feature_version`, `data_version`.
- Thử `insert_one` vào database fixture bằng chính app credential bị Mongo từ chối với mã lỗi authorization **13**; không có document được ghi.

## Dọn fixture

Đã xóa API/Mongo container tạm và database fixture. Kiểm tra sau cleanup: `olist.orders_view` production vẫn có **96.470** đơn.

## Giới hạn

Đây là bằng chứng T14 trên cấu hình fixture có Mongo auth và user read-only. Kiểm tra deployment hiện tại ngày 2026-12-15 cho thấy:

- Analytics API đang dùng `host.docker.internal` và URI không có username/password. `connectionStatus` trả về không có authenticated user hoặc role; vì thế Mongo legacy chứa dữ liệu Olist hiện chưa áp dụng principal read-only.
- MongoDB riêng của Commerce đã bật authentication và có `olist.analytics_service` với role `read` trên database `olist`, nhưng database đó hiện không có collection Olist. Chưa thể chuyển API sang instance này mà vẫn phục vụ dữ liệu lịch sử.
- Health API trước đây chỉ báo trạng thái kết nối, không cho biết Mongo principal đã xác thực hay chỉ có quyền đọc. Bản cập nhật T14 bổ sung `mongo_authenticated` và `mongo_read_only_principal`; hai trường này mô tả quyền hiệu lực của kết nối API, độc lập với `read_only` vốn mô tả bề mặt API không có handler ghi Mongo.

Do đó T14 deployment vẫn là `PARTIAL_V6`; không ghi nhận PASS cho hệ thống đang chạy. Cần provision user chỉ đọc trên Mongo legacy có dữ liệu, chuyển URI Analytics sang user đó, rồi kiểm tra health và write-denial trên môi trường deployment. W2 keyset pagination được kiểm tra riêng trong [fixture T22](../g2-w2-fixture-http-v1/report.md).
