# G2 / T14 — kiểm chứng API bằng Mongo principal chỉ đọc

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Loại bằng chứng:** `TECHNICAL_FIXTURE`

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

Đây là bằng chứng T14 trên cấu hình fixture có Mongo auth và user read-only. `docker-compose.yml` hiện vẫn khởi chạy Mongo local không bật authentication và API mặc định kết nối không credential; cấu hình đang dùng của dự án chưa được chuyển sang principal read-only. Vì vậy T14 deployment còn `PARTIAL_V6`; không ghi nhận PASS cho hệ thống đang chạy. W2 keyset pagination được kiểm tra riêng trong [fixture T22](../g2-w2-fixture-http-v1/report.md).
