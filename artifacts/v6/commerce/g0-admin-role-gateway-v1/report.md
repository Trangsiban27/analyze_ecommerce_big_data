# Admin role-management gateway follow-up v1

**Ngày:** 2026-12-16  
**Trạng thái:** Source fix complete; deployed gateway acceptance remains `NOT_VERIFIED`.

## Thay đổi

- Commerce UI gọi `POST /api/admin/accounts/{account_id}/roles` để cấp/thu hồi `STAFF` hoặc `RESEARCHER`, và `GET /api/admin/accounts/{account_id}/roles/audit` để xem audit.
- Gateway trước đây chưa có location cho `/api/admin/accounts/`, khiến hai thao tác không đi tới Customer service.
- Thêm proxy location tới `commerce_customer`, yêu cầu phiên Admin ở gateway. Customer API tiếp tục kiểm tra `identity.roles.manage` cho mutation và `audit.read` cho audit.

## Rà soát

- Đối chiếu đường dẫn frontend, route Customer và location Nginx bằng source.
- `git diff --check`: passed.
- Không chạy Nginx validation, test, build, Compose hoặc browser acceptance.

## Giới hạn

Thay đổi khôi phục đường đi của các API trong cấu hình source. Chưa xác minh gateway đang chạy, cookie/session qua proxy, Mongo role grants hoặc thao tác bằng trình duyệt.
