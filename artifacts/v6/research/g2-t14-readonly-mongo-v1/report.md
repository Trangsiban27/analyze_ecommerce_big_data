# G2 / T14 — kiểm chứng API bằng Mongo principal chỉ đọc

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Loại bằng chứng:** `TECHNICAL_FIXTURE` và `LOCAL_DEPLOYMENT`

## Thiết lập

- Dựng một Mongo container riêng có bật authentication, không mount volume và không dùng database Olist production.
- Tạo `olist_t14_fixture` với một order `T14-001`, feature snapshot và app principal có role Mongo `read` duy nhất trên database fixture.
- Chạy API hiện tại với `MONGO_URI` của app principal; `CACHE_MODE=off`; gắn bundle G1 A_core ở chế độ chỉ đọc.

## Kết quả

- `GET /health`: HTTP 200, Mongo `connected`, `read_only=true`.
- `GET /orders/T14-001?source=orders`: HTTP 200; prediction và SHAP được tạo từ serving bundle và khớp cả bốn trường `model_id`, `bundle_hash`, `feature_version`, `data_version`.
- Thử `insert_one` vào database fixture bằng chính app credential bị Mongo từ chối với mã lỗi authorization **13**; không có document được ghi.
- Trên Mongo Olist local có authentication: `connectionStatus` của `analytics_service` chỉ trả role `read` trên `olist`; insert sentinel bị từ chối với mã **13**, không ghi document.
- Cả Olist API và Commerce Analytics API trả `/health` HTTP 200 với `mongo_authenticated=true`, `mongo_read_only_principal=true`; Olist API đọc `/system/mongo-overview` thành công và trả 36 collection, `orders=99.441`.

## Dọn fixture

Đã xóa API/Mongo container tạm và database fixture. Kiểm tra sau cleanup: `olist.orders_view` production vẫn có **96.470** đơn.

## Cấu hình deployment

- `scripts/configure_olist_mongo.py` provision tài khoản `olist_root` và `analytics_service` trên volume Olist hiện có; Compose bật Mongo authentication mà không xóa named volume.
- Root Olist API dùng URI nội bộ tới service Mongo. Commerce Analytics API dùng URI `host.docker.internal` đã xác thực tới cùng dataset lịch sử.
- `/health` tách trạng thái bề mặt API `read_only` khỏi principal Mongo qua hai trường `mongo_authenticated` và `mongo_read_only_principal`.

Commerce Mongo vẫn tách biệt khỏi Olist lịch sử; API không trỏ vào database Olist rỗng của instance đó.

T14 đạt `PASS_V6` cho Mongo read-only và truy vấn API trên cấu hình local hiện tại. Bundle/model release parity vẫn là phạm vi nghiệm thu khác. W2 keyset pagination được kiểm tra riêng trong [fixture T22](../g2-w2-fixture-http-v1/report.md).
