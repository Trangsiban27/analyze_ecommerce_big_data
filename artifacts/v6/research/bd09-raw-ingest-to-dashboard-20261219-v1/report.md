# BD-09: raw ingest đến dashboard

**Kết quả:** `PARTIAL` tổng thể; chuỗi raw ingest → MongoDB → Spark repair → clean features → read models → Admin dashboard stats đã chạy và hiển thị dữ liệu. Phần nghiên cứu V6/ML/R chưa được nâng readiness vì bundle/protocol hiện hành gắn với source generation cũ.

## Phạm vi và nguồn

- Chạy trên MongoDB container độc lập, database `olist`, host port `27018`; không ghi vào MongoDB đang phục vụ project ở port `27017`.
- File-level SHA-256 của 9 CSV staging trùng chính xác với manifest Olist đã duyệt hiện tại. Raw ingest mới tạo `source_run_id` `c0cbf9c4753f4f1d80966d46bf36f531` và manifest SHA-256 `c00c05b5a5e35af8153072c532eed2e1e46934a18fcc652c99657bac0326e482`.
- Registry cuối run: `READY / REPAIRED / APPROVED`; active database `olist` trên stack chính giữ nguyên digest đã duyệt.
- Các lượt duyệt RAW_READY và REPAIRED được gọi qua Admin API; audit có `2` sự kiện, actor Admin demo, cùng digest staging.

## Bằng chứng runtime

| Chặng | Trạng thái | Bằng chứng |
|---|---|---|
| CSV → raw Mongo | PASS | `orders` 99.441; `products` 32.951; `sellers` 3.095; `geo_zip` 19.015; `geolocation_raw` 1.000.163. |
| Admin source review | PASS | Hai lần `APPROVE` qua API RBAC/audit: mở khóa raw để repair, sau đó duyệt generation REPAIRED. |
| Spark R1 repair | PASS | `clean_orders` 99.441; `clean_products` 32.951; `clean_sellers` 3.095; `clean_geo_zip` 19.011; `clean_geo_city` 6.343; `repair_log` 16. |
| Clean feature export | PASS | `order_features_clean_orders`: 96,478 hàng; feature run `74618b90687a469dbc6b4b39294aa9bd`; Parquet package [order_features_clean_orders.parquet](order_features_clean_orders.parquet/), 18 files; directory SHA-256 `36fa4e038d44fdaa5b7073c7eea79fe6468ee0d343725deb9875c00b4547c6c3`. |
| Mongo read models | PASS | `orders_view` 96,478; `route_matrix` 410; `agg_sellers` 2,970; `geo_grid` 1,264. |
| Authenticated API | PASS | Login Admin+Researcher và `/health`, `/admin/source-manifests/current`, `/admin/source-manifests/audit`, `/system/mongo-overview`, `/stats/overview`, `/stats/timeseries` đều HTTP 200. |
| Browser dashboard | PASS cho KPI | UI hiện `MongoDB sẵn sàng`, nguồn `orders_view`; 99.441 đơn, 96.478 đã giao, doanh thu R$ 16.008.872,12, giao trễ 6,77%, điểm TB 4,16, 1–2★ 12,81%, khoảng cách TB 602,5 km. Các giá trị khớp API overview. |

## Còn mở

- `/research/v6` trả HTTP 200 nhưng `available=false`: G0/E1/E8 và Spark→R bridge đã khóa theo source run cũ. Không đổi lineage của các artifact này để ép PASS.
- Predictor interactive báo không có serving bundle được gắn với source/feature generation mới. `precompute_views.py` có thể replay điểm số bằng bundle cũ vào `orders_view`, nhưng đây không phải một bundle release/đánh giá độc lập.
- Do đó BD-09 strict cho **toàn bộ ML/R nghiên cứu cùng generation** vẫn `PARTIAL`; các KPI Big Data từ raw đến dashboard đã được nghiệm thu.
- Đây là demo retrospective trên một máy, không chứng minh independent validation hay scale-out nhiều node.

## Lệnh tái lập

Đặt `MONGO_URI`/`REPAIR_MONGO_URI` thành writer URI chỉ có quyền `readWrite` trên Mongo staging; `MONGO_DATABASE=olist`. Duyệt qua API Admin có audit sau raw ingest và sau repair như được mô tả trong protocol.

```bash
MONGO_DATABASE=olist MONGO_URI="$BD09_STAGE_WRITER_URI" .venv/bin/python 01_ingest/load_to_mongo.py --database olist --mongo-uri "$BD09_STAGE_WRITER_URI"
MONGO_DATABASE=olist REPAIR_MONGO_URI="$BD09_STAGE_WRITER_URI" .venv/bin/python 02_spark/repair.py --mongo-uri "$BD09_STAGE_WRITER_URI"
MONGO_DATABASE=olist MONGO_URI="$BD09_STAGE_WRITER_URI" .venv/bin/python 02_spark/features.py --orders-collection clean_orders --mongo-uri "$BD09_STAGE_WRITER_URI" --output-dir /tmp/bd09-features
MONGO_DATABASE=olist MONGO_URI="$BD09_STAGE_WRITER_URI" .venv/bin/python 02_spark/precompute_views.py --database olist --mongo-uri "$BD09_STAGE_WRITER_URI" --write-mongo
```

Machine-readable details, audit metadata and code hashes: [`acceptance.json`](acceptance.json). Secret URIs and temporary credentials are excluded.
