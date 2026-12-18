# G2 / W1 — kiểm chứng cache theo source generation

**Thời điểm:** 2026-12-18 19:04 ICT
**Loại bằng chứng:** `TECHNICAL_FIXTURE`
**Kết quả:** `PASS_API_GENERATION_CACHE_ISOLATION`

## Phạm vi và thay đổi

`/stats/overview` và `/stats/timeseries` đã đưa `cache_identity` vào cache key, nhưng trước đây service lại resolve registry lần nữa khi cache miss. Nếu registry đổi generation giữa hai lần đọc, aggregate có thể lấy dữ liệu của generation mới trong khi key/response vẫn gắn generation cũ.

Hai route nay resolve context một lần, dùng đúng context đó cho cache key và truyền nó xuống `fetch_overview_kpis` / `fetch_timeseries`. Service vẫn tự resolve khi được gọi độc lập mà không nhận context.

## Acceptance cô lập

[Regression mới](../../../../api/tests/test_stats_generation_cache.py) gọi cả hai route trực tiếp với cache memory, không cần MongoDB/Redis daemon và không ghi dữ liệu nguồn. Fixture giữ `data_version` không đổi nhưng đổi `cache_identity` từ `olist-approved:run-1` sang `olist-approved:run-2`; mỗi generation được gọi hai lần.

| Endpoint | Cache theo mỗi generation | Lần nạp dữ liệu | Kết quả |
|---|---|---|---|
| `/stats/overview` | miss, hit; miss, hit | một lần cho run-1 và một lần cho run-2 | counts đổi theo generation, response giữ data version đã resolve |
| `/stats/timeseries` | miss, hit; miss, hit | một lần cho run-1 và một lần cho run-2 | chuỗi tháng đổi theo generation, context nạp khớp cache key |

Chạy: `.venv/bin/python -m pytest -q api/tests/test_stats_generation_cache.py` — **2 passed**.

## Giới hạn

Fixture xác nhận API cache isolation và việc route truyền context đã resolve xuống service. Không đổi registry Mongo thật và chưa xác nhận một trang W1 đang mở tự refresh ngay khi Admin đổi generation; browser/UI acceptance sau thao tác đổi generation vẫn còn mở. Không có thay đổi dữ liệu hoặc approval source trên Commerce stack.
