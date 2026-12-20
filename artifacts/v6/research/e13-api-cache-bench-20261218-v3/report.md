# E13 — API cache benchmark: đủ bảy route, Spark SQL có lineage và cell suppression

**Kết quả:** `PASS_NUMERIC_AND_FULL_ROUTE_COVERAGE` cho H9 trên workload local này. Cả bảy route được gọi; 2.040 request đo, 0 lỗi HTTP, không route bị loại.
**Thời điểm:** 18/12/2026 19:59 ICT.

## Spark SQL route và bảo vệ dữ liệu

- `/stats/spark-sql` chỉ nạp artifact Q1–Q7 có SHA-256 khớp manifest/acceptance và source, repair, clean-feature lineage khớp registry Olist hiện hành đang `READY / APPROVED`. Artifact mount read-only; response cache-key gắn source generation và artifact identity. Thiếu artifact hoặc lệch lineage/hash thì route fail-closed.
- API áp **cell suppression floor = 20**: từng count field bắt buộc của truy vấn phải tồn tại và ≥20; hàng thiếu count cũng bị loại.

| Truy vấn | Nhóm artifact | Nhóm trả về | Nhóm ẩn dưới floor |
|---|---:|---:|---:|
| Q1 tháng | 25 | 21 | 4 |
| Q2 tháng × bang × điểm review | 2.350 | 703 | 1.647 |
| Q3 bang | 27 | 22 | 5 |
| Q4 bucket độ trễ | 6 | 5 | 1 |
| Q5 bucket khoảng cách | 5 | 5 | 0 |
| Q6 danh mục | 52 | 48 | 4 |
| Q7 phương thức thanh toán | 5 | 4 | 1 |

Artifact ghi thời gian Spark collect; không có thời gian đọc/ghi Mongo nên UI để `—` cho hai trường đó. API không chạy Spark đồng bộ và không ghi Mongo.

## Benchmark

- Cache C0 off, C1 memory, C2 Redis cold/warm; concurrency 10/50/100; 60/150/300 request mỗi mức mỗi cell; tổng **2.040 request** và **0 lỗi HTTP**.
- Đủ route: /stats/overview, /stats/timeseries?granularity=month, /geo/overview, /geo/grid?limit=200, /orders?limit=25, /sellers?min_orders=20&limit=25, /stats/spark-sql.
- Redis là container một lần, không bật persistence; đã dừng/xóa sau run. Cache cleanup chỉ dùng namespace `olist:vbench_e13:*`. Mongo write không bật.
- Identity benchmark là token thử nghiệm ngắn hạn `ADMIN + RESEARCHER`, chỉ dùng cho workload cục bộ. Nó không xác minh tài khoản chỉ có role `ADMIN`; theo RBAC hiện hành, tài khoản Admin cần được gán thêm role `RESEARCHER` để gọi Research API.
- Một lượt/cell trên một host, một Uvicorn process cho từng cache mode; không chứng minh production capacity, multi-node hoặc ổn định qua nhiều lần chạy.

### Kết quả tại concurrency 100

| Cache mode | Requests | HTTP errors | RPS | p95 ms | Cache hit rate |
|---|---:|---:|---:|---:|---:|
| C0 — off | 300 | 0 | 32,26 | 7.292,60 | 0,00% |
| C1 — memory | 300 | 0 | 295,38 | 560,82 | 100,00% |
| C2 — Redis cold | 300 | 0 | 208,24 | 786,36 | 75,20%* |
| C2 — Redis warm | 300 | 0 | 319,26 | 412,57 | 100,00% |

Redis warm đạt **9.9×** throughput so với C0 và giảm p95 **94,34%**. Cả hai ngưỡng H9 (`>1,5×`, p95 reduction `>25%`) đạt trên đủ bảy route.

`*` Cache hit rate Redis cold đo thao tác cache `get_or_set`, không phải tỷ lệ HTTP request.

**Giới hạn:** H9 PASS chỉ cho benchmark cache local một lượt này. Q1–Q7 là mô tả hồi cứu; đây không phải model validation, causal evidence hay production SLO. Quyền truy cập Admin-only vẫn là vấn đề role riêng, không được suy ra từ token benchmark hai role.

**Bằng chứng:** `api_cache_benchmarks.json`, `acceptance.json`, `manifest.json`; source: [Q1–Q7 report](../ch3-spark-queries-20261218-v1/report.md), [manifest](../ch3-spark-queries-20261218-v1/manifest.json).
