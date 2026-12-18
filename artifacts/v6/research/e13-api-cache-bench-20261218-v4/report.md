# E13 — lặp lại benchmark API/cache trên cùng host

**Kết quả:** `PASS_REPEATED_LOCAL_RUNS`: H9 đạt ở cả hai lượt đầy đủ, mỗi lượt 2.040 request và 0 lỗi HTTP trên cùng bảy route. Đây là bằng chứng lặp lại trên một host; không phải benchmark production hay scale-out.

## So sánh tại concurrency 100

| Lượt | C0 RPS / p95 | C1 memory RPS / p95 | C2 Redis cold RPS / p95 | C2 Redis warm RPS / p95 | Warm speedup | p95 giảm | H9 |
|---|---:|---:|---:|---:|---:|---:|---|
| v3 — lượt 1 | 32.26 / 7292.6 ms | 295.38 / 560.82 ms | 208.24 / 786.36 ms | 319.26 / 412.57 ms | 9.9× | 94.34% | PASS |
| v4 — lượt 2 | 33.92 / 7031.7 ms | 343.65 / 476.91 ms | 138.09 / 755.94 ms | 182.94 / 1153.7 ms | 5.39× | 83.59% | PASS |

H9 vượt các ngưỡng đã định trong từng lượt: throughput Redis warm >1,5× C0 và mức giảm p95 >25%. Tuy vậy, warm RPS thay đổi từ 319.26 xuống 182.94 và warm p95 từ 412.57 lên 1153.7 ms. Hai lượt không đủ để ước lượng độ ổn định thống kê; báo riêng từng lượt, không diễn giải thành SLO.

## Phạm vi và giới hạn

- Hai lần chạy dùng cùng source generation đã approved và cùng bảy route; lần hai dùng Redis container riêng, không persistence, và đã xóa sau chạy. Mongo write bị tắt.
- Mỗi lượt gồm concurrency 10/50/100, bốn chế độ đo và 2.040 request. Lần hai chạy trong analytics container đang kết nối đúng Olist stack; Mongo mặc định host trước đó bị từ chối sớm vì không có approved source, và không tạo số đo.
- Cùng một máy/stack, chạy tuần tự; không có host thứ hai, lặp nhiều ngày hoặc confidence interval. Kết quả không đại diện năng lực production.
- Benchmark identity có `ADMIN + RESEARCHER`; chưa chứng minh tài khoản ADMIN-only gọi được Research API. RBAC hiện yêu cầu role `RESEARCHER` riêng.

**Bằng chứng:** [lượt 1 report](../e13-api-cache-bench-20261218-v3/report.md), [lượt 1 raw JSON](../e13-api-cache-bench-20261218-v3/api_cache_benchmarks.json), `repetition_2.json`, `acceptance.json`.
