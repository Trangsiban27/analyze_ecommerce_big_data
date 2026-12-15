# G2 / W1 — provenance và mẫu số KPI trên Dashboard

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Loại bằng chứng:** `TECHNICAL_RUNTIME`

## Thay đổi

- API `/stats/overview` trả `data_version`; response contract có thêm số review điểm thấp, số đơn có khoảng cách và số đơn nhiều người bán.
- Dashboard hiển thị nguồn, bảng feature, phiên bản dữ liệu và mẫu số cho KPI giao trễ, review và khoảng cách.
- Bộ đếm review và khoảng cách chỉ tính giá trị số. Cache key của overview gắn `data_version`, tránh dùng aggregate cache của phiên bản cũ rồi gắn nhãn phiên bản mới.

## Kiểm tra runtime

Gọi `GET /stats/overview?source=orders` vào API tạm thời, `CACHE_MODE=off`. Request chỉ đọc aggregate, không ghi hoặc sửa document. API trả HTTP 200 với provenance:

| Trường | Kết quả |
|---|---:|
| `source` / `feature_collection` | `orders` / `order_features_orders` |
| `data_version` | `w1-runtime-v1` |
| Tổng đơn ở nguồn orders | 99.441 |
| Đơn trong feature collection | 96.478 |
| Đơn đủ nhãn giao trễ | 96.470 |
| Giao trễ / đủ nhãn | 6.534 / 96.470 (6,77%) |
| Review số / review 1–2 sao | 95.832 / 12.273 (12,81%) |
| Điểm review trung bình | 4,156 / 5 trên 95.832 lượt |
| Đơn có khoảng cách / khoảng cách TB | 96.002 / 602,1 km |
| Đơn nhiều người bán | 1.275 (1,32% trên 96.478 đơn feature) |
| Doanh thu aggregate | R$ 16.008.872,12 |

Số đơn feature và số đơn đủ nhãn giao trễ chênh nhau 8; mẫu số KPI trễ dùng riêng `eligible_orders`, không dùng tổng đơn feature.

## Kiểm tra và giới hạn

- `npm run build` (web), `python -m compileall -q api/app` và `git diff --check` đã chạy thành công.
- Kiểm tra cache key gắn phiên bản bằng cách đọc code; runtime aggregate dùng cache off nên chưa kiểm tra hit/miss qua hai `data_version`.
- Chưa nghiệm thu giao diện bằng trình duyệt. W1 có kiểm tra HTTP và build; nghiệm thu Prototype W1–W4 vẫn là `PARTIAL_V6`.
- Runtime đọc Mongo hiện có; không thay đổi dữ liệu nguồn.
