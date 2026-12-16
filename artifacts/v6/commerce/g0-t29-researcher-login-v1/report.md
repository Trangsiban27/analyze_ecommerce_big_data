# T29 · Researcher portal login

**Ngày:** 2026-12-17
**Trạng thái:** Source change complete; browser/session runtime acceptance `NOT_VERIFIED`.

## Vấn đề

Admin có thể cấp hoặc thu hồi role `RESEARCHER` cho tài khoản Customer. Workspace `/research` kiểm tra role này, nhưng luồng đăng nhập vào bundle chứa route Researcher chỉ nhận role `ADMIN`, khiến tài khoản `USER + RESEARCHER` không thể mở workspace từ trạng thái đăng xuất.

## Thay đổi

- Cổng `admin` giờ chấp nhận tài khoản có `ADMIN` hoặc `RESEARCHER`; cổng `shop` tiếp tục chỉ nhận `USER`.
- Trang đăng nhập gọi rõ cổng đó là **Quản trị / Nghiên cứu** và nói quyền quản trị vẫn được kiểm tra riêng.
- `RequireAdmin` và các permission guard phía API không đổi. Researcher không nhận quyền Admin nhờ đăng nhập vào bundle chung; chỉ `/research` mở khi session có role `RESEARCHER`.

## Kiểm tra và giới hạn

- Python AST parsing cho `services/customer/main.py` và `git diff --check`: passed.
- Không chạy test suite, frontend build, service, database hoặc browser.
- Chưa xác minh login/session, cookie, redirect và quyền truy cập Admin/Researcher trong runtime.
