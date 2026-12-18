# G2 / W1 — tự đồng bộ dashboard khi source generation đổi

**Thời điểm:** 2026-12-18 19:10 ICT

**Loại bằng chứng:** `IMPLEMENTATION_AND_FIXTURE`

**Kết quả:** `PASS_IMPLEMENTATION_BUILD_API_FIXTURE`

## Thay đổi

- API `/stats/overview` và `/stats/timeseries` trả `source_generation` cùng dữ liệu.
- Dashboard W1 đọc lại hai endpoint mỗi 30 giây khi trang đang hoạt động và hiển thị generation hiện hành.
- Nếu KPI và biểu đồ tạm thời nhận hai generation khác nhau trong lúc source đổi, trang báo trạng thái đồng bộ và đọc lại cả hai sau một giây.

## Kiểm tra

- `.venv/bin/python -m pytest -q api/tests/test_stats_generation_cache.py` — **2 passed**; fixture xác nhận generation mới được trả đúng dù `data_version` giữ nguyên.
- `npm run build` — **PASS** (TypeScript và Vite production build). Vite vẫn phát cảnh báo chunk ECharts lớn hơn 500 kB; build hoàn tất thành công.
- `git diff --check` — **PASS**.

## Giới hạn

Chưa đổi registry Mongo thật và chưa xác nhận bằng browser rằng một generation mới được Admin duyệt sẽ hiện trên trang đang mở; browser generation-swap acceptance vẫn `PENDING`. Polling tạm dừng khi tab chạy nền theo mặc định của React Query, và tiếp tục khi trang hoạt động. Không có dữ liệu hoặc quyết định approval nào bị sửa.
