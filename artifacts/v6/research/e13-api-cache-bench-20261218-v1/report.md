# E13 — API cache benchmark trên active Olist lineage

**Trạng thái:** `PARTIAL_ROUTE_COVERAGE` — các ngưỡng hiệu năng H9 đạt trên sáu route được benchmark; không ghi `H9 PASS` vì `/stats/spark-sql` hiện chủ động fail-closed.
**Thời điểm chạy:** 18/12/2026 19:31 ICT.

## Phạm vi và nguồn

- Mongo registry lúc chạy: run `f35607e5ab324790989cc982bf8697b0`, data version `1`, stage `REPAIRED`, `READY / APPROVED`, source manifest SHA-256 `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Active lineage được đối chiếu sau benchmark: repair `08901c8f5be346f9825c966a4f36670d`, clean feature `d1e9ab9c4d4d463ab810c05988f0f04f`, precompute `7ec220ef88404e18a40fcee582a8fc8e` (`clean`, 96.478 orders_view). Cache generation identity là `olist-approved:f35607e5ab324790989cc982bf8697b0:1:c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110:d1e9ab9c4d4d463ab810c05988f0f04f:7ec220ef88404e18a40fcee582a8fc8e`.
- Cache modes: C0 `off`, C1 process-local `memory`, C2 Redis `cold` và `warm`.
- Mức đồng thời: 10, 50, 100; mỗi mức lần lượt 60, 150, 300 request cho mỗi lượt đo. Tổng 2.040 request được đo, chưa tính các request làm nóng cache.
- Các route được đo: `/stats/overview`, `/stats/timeseries`, `/geo/overview`, `/geo/grid`, `/orders`, `/sellers`.
- `/stats/spark-sql` trả HTTP 503 với thông báo aggregate Spark chưa có lineage khớp manifest nguồn. Đây là policy fail-closed đã được ghi trong §6.4, nên route bị loại khỏi workload; artifact giữ rõ route bị loại và H9 ở trạng thái partial.
- API tạm bind `127.0.0.1`; dùng token ADMIN+RESEARCHER ký bằng secret ngẫu nhiên chỉ tồn tại trong tiến trình benchmark. Mongo dùng `analytics_service`; benchmark không ghi Mongo. Redis chỉ xóa key `olist:vbench_e13:*`.
- Một lượt cho mỗi cell, trên một host/local Docker, một Uvicorn process. Kết quả mô tả môi trường thử nghiệm này; không suy rộng thành production capacity hoặc cluster scalability. Không có lặp độc lập/CI bands.

## Kết quả ở concurrency 100

| Cache mode | Request | HTTP errors | RPS | p50 ms | p95 ms | Cache hit rate |
|---|---:|---:|---:|---:|---:|---:|
| C0 — off | 300 | 0 | 34.52 | 2449.32 | 6667.37 | 0% (bypassed) |
| C1 — memory | 300 | 0 | 113.95 | 334.14 | 2059.79 | 100% |
| C2 — Redis cold | 300 | 0 | 77.85 | 507.38 | 3622.21 | 64.94%* |
| C2 — Redis warm | 300 | 0 | 471.01 | 168.65 | 252.96 | 100% |

`*` Hit-rate của Redis cold được tính từ số lần gọi cache `get_or_set`, gồm cạnh tranh/stampede; nó không phải tỷ lệ request HTTP. Cache counters đo thao tác cache/loader, còn HTTP request count được báo riêng.

Tại 100 đồng thời, Redis warm đạt tốc độ cao hơn C0 `13,64×` và p95 thấp hơn `96,21%`. Hai ngưỡng số học H9 (speedup `>1,5×`, p95 reduction `>25%`) đều đạt trên các route được đưa vào. Tất cả các cell C0/C1/C2 cold/C2 warm ở cả ba mức tải có 0 HTTP errors.

**Diễn giải:** có bằng chứng hiện hành rằng cache warm cải thiện throughput và p95 trên sáu route nghiên cứu đang phục vụ từ approved lineage. Đây là benchmark tải cục bộ đơn lượt; không chứng minh nhiều worker, nhiều node hoặc dung lượng production. Vì route Spark SQL chưa sẵn sàng theo lineage, kết luận H9 đầy đủ vẫn `PARTIAL_ROUTE_COVERAGE`.

## Tái lập

Runner: [`e13_api_cache_bench.py`](../../../../benchmarks/e13_api_cache_bench.py). Output JSON: [`api_cache_benchmarks.json`](api_cache_benchmarks.json). Script nhận bearer token cho API ngoài, và lưu danh sách route bị loại để không tính một endpoint fail-closed thành kết quả đo hợp lệ. Lệnh thực tế dùng cache modes mặc định, concurrency `10,50,100`, request multiplier `3`, `--exclude-routes /stats/spark-sql`, không bật `--write-mongo`.

SHA-256 của runner, kết quả JSON và report được pin trong [`manifest.json`](manifest.json); kiểm tra acceptance máy đọc được tại [`acceptance.json`](acceptance.json).
