# Olist Big Data Project

Hướng dẫn thiết lập môi trường, chạy profiling, nạp dữ liệu vào MongoDB và mở database trong MongoDB Compass trên macOS.

## 1. Cài công cụ cần thiết

Cần có Python 3, Homebrew, Docker Desktop và MongoDB Compass. PySpark cần Java 17:

```bash
brew install python openjdk@17
```

Trong terminal hiện tại, cấu hình Java:

```bash
export JAVA_HOME="$(brew --prefix openjdk@17)"
export PATH="$JAVA_HOME/bin:$PATH"
java -version
```

Nếu muốn giữ cấu hình Java cho các terminal zsh sau này, thêm hai dòng `export` trên vào `~/.zshrc`, rồi chạy `source ~/.zshrc`.

Mở Docker Desktop và chờ Docker chạy xong trước khi khởi động MongoDB.

## 2. Chuẩn bị dữ liệu

Đặt các CSV trong thư mục `dataset/` ở thư mục gốc dự án. Thư mục này bị `.gitignore` loại khỏi Git, nên khi clone repository cần tự sao chép hoặc tải dữ liệu vào đây.

Các file cần có:

- `olist_customers_dataset.csv`
- `olist_geolocation_dataset.csv`
- `olist_order_items_dataset.csv`
- `olist_order_payments_dataset.csv`
- `olist_order_reviews_dataset.csv`
- `olist_orders_dataset.csv`
- `olist_products_dataset.csv`
- `olist_sellers_dataset.csv`
- `product_category_name_translation.csv`

## 3. Tạo môi trường Python

Chạy các lệnh từ thư mục gốc `project/`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

### Cấu hình timezone cho Spark

Mọi Spark job trong dự án cần tạo session qua `02_spark/spark_session.py`. Factory này đặt `spark.sql.session.timeZone=UTC` và `spark.sql.shuffle.partitions=8` cả khi tạo session mới lẫn khi dùng lại session hiện có. Nếu `JAVA_HOME` chưa được đặt, factory tự dò OpenJDK 17 cài bằng Homebrew:

```python
from spark_session import create_spark_session

spark = create_spark_session("olist-job")
```

Khi chạy một script từ thư mục gốc, thêm `02_spark/` vào `PYTHONPATH` để import được factory:

```bash
PYTHONPATH=02_spark .venv/bin/python path/to/job.py
```

`02_spark/spark_session.py` cũng có lệnh đọc `olist.orders` và in schema. Khi MongoDB đang chạy, gọi:

```bash
.venv/bin/python 02_spark/spark_session.py
```

Spark Connector được khai báo trong Spark session và sẽ tải package Maven ở lần chạy đầu.

## 4. Khởi động MongoDB bằng Docker Compose

```bash
docker compose up -d
docker compose ps
```

Compose mở MongoDB tại `127.0.0.1:27017`, không bật xác thực và chỉ bind vào loopback máy local.

## 5. Tạo báo cáo profiling

```bash
.venv/bin/python 01_ingest/profile_data.py
```

Script đọc từng CSV và xuất `profile_report.csv` ở thư mục gốc. Có thể đổi thư mục dữ liệu hoặc đường dẫn output:

```bash
.venv/bin/python 01_ingest/profile_data.py --data-dir dataset --output profile_report.csv
```

### Baseline cho Giai đoạn 3 – Repair Data

Kết quả hiện tại trong `profile_report.csv`:

- `olist_geolocation_dataset`: **261.831** dòng trùng chính xác theo cả năm cột; **31** tọa độ ngoài khung giới hạn gần đúng của Brazil.
- `olist_order_reviews_dataset`: **814** dòng lặp `review_id`; **547** đơn có nhiều `review_id` khác nhau.
- `olist_orders_dataset`: **8** đơn `delivered` thiếu ngày giao.
- `olist_products_dataset`: **610** sản phẩm thiếu danh mục.
- Ngày giao sớm hơn ngày đặt: hiện đã được đo trong profiler; kết quả **0** trên **96.476** dòng có đủ hai ngày.

Việc cần tích hợp vào Repair Data:

1. Hiển thị và xử lý ngày giao sớm hơn ngày đặt (chỉ số profiling hiện có, kết quả hiện tại bằng 0).
2. Kiểm tra tổng `payment_value` có lệch tổng `price + freight_value` hay không.
3. Kiểm tra danh mục sản phẩm không có trong `product_category_name_translation`.

Lưu ý: kiểm tra tọa độ đang dùng bounding box, chưa xác định điểm nằm ngoài đa giác biên giới chính xác.

## 6. Nạp dữ liệu vào MongoDB

```bash
.venv/bin/python 01_ingest/load_to_mongo.py
```

Mặc định, loader dùng URI `mongodb://127.0.0.1:27017` và database `olist`. Nó tạo bốn collection:

- `orders`: đơn hàng cùng customer, items, payments, reviews và timestamps.
- `products`: sản phẩm cùng tên danh mục tiếng Bồ Đào Nha và tiếng Anh.
- `sellers`: thông tin người bán.
- `geo_zip`: gom tọa độ theo mã bưu chính, lưu centroid và số dòng nguồn.

Loader ghi theo batch 5.000 document, tạo index và kiểm tra **99.441 đơn** cùng **112.650 item nhúng**. Timestamps trong CSV không có múi giờ; loader giữ nguyên giờ nguồn và lưu BSON Date với UTC.

Để nạp lại, thêm `--replace`. Lệnh này xóa bốn collection mục tiêu trong database `olist` trước khi nạp dữ liệu mới:

```bash
.venv/bin/python 01_ingest/load_to_mongo.py --replace
```

## 7. Xem database trong MongoDB Compass

1. Mở MongoDB Compass.
2. Chọn **New Connection**.
3. Nhập URI:

   ```text
   mongodb://127.0.0.1:27017
   ```

4. Chọn **Connect**.
5. Trong danh sách database, mở **`olist`** rồi chọn `orders`, `products`, `sellers` hoặc `geo_zip`.

Nếu `olist` chưa xuất hiện, hãy xác nhận container đang chạy bằng `docker compose ps`, chạy bước nạp dữ liệu, rồi làm mới danh sách database trong Compass.

## 8. Chạy các truy vấn aggregation mẫu

File `01_ingest/aggregation_examples.js` có 7 pipeline aggregation. Từ thư mục gốc dự án, chạy:

```bash
docker compose exec -T mongodb mongosh --quiet --file /dev/stdin < 01_ingest/aggregation_examples.js
```

Các truy vấn gồm số đơn theo trạng thái, xu hướng đơn theo tháng, danh mục và seller có doanh thu cao, thời gian giao hàng theo bang, phân bố review và ZIP gần São Paulo.

## 9. Mở giao diện Streamlit

```bash
.venv/bin/streamlit run 05_app/app.py
```

Mở địa chỉ local được in ra trong terminal (mặc định `http://localhost:8501`). Trang Tổng quan đọc KPI trực tiếp từ MongoDB. Kết nối MongoDB và cache client được dùng chung từ `05_app/utils/mongo.py`. Có thể chạy `main.py` thay thế; entrypoint này đăng ký rõ các trang bằng `st.Page` và `st.navigation`.

## 10. Tạo bảng đặc trưng Spark theo đơn hàng

Khi MongoDB đang chạy và đã có các collection `orders`, `products`, `sellers`, `geo_zip`, chạy:

```bash
.venv/bin/python 02_spark/features.py --orders-collection orders
```

Script chỉ lấy đơn `delivered`, nối thông tin sản phẩm, người bán và vị trí ZIP, rồi tạo một dòng đặc trưng cho mỗi đơn. Kết quả được ghi ra:

- Parquet: `02_spark/output/order_features_orders.parquet/`
- MongoDB: `olist.order_features_orders`

Có thể chọn collection nguồn khác, ví dụ bản đã sửa dữ liệu:

```bash
.venv/bin/python 02_spark/features.py --orders-collection clean_orders
```

Tên collection MongoDB mặc định gắn với nguồn: `order_features_orders` hoặc `order_features_clean_orders`, nên chạy bản Repaired không ghi đè bản Raw. Parquet cũng được lưu theo tên nguồn để hai bản cùng tồn tại. Có thể đổi thư mục Parquet hoặc tên collection đích bằng `--output-dir` và `--output-collection`.

`est_days` là số ngày từ lúc đặt đến ngày giao dự kiến. `delivery_days`, `delay_days` và `is_late` dùng ngày giao thực tế nên chỉ dành cho kịch bản B. `delay_days` là chênh lệch ngày lịch giữa ngày giao và ngày dự kiến, nên giao đúng ngày dự kiến có `delay_days = 0` và `is_late = 0`. `order_day_of_week` dùng thứ Hai = 1 đến Chủ nhật = 7. Với review, chọn bản có `answer_timestamp` mới nhất; nếu bằng nhau thì dùng `review_id` giảm dần. `low_score_m0` đánh dấu review thấp (1–2 sao = 1, 4–5 sao = 0; 3 sao = null). `low_score_m1` cũng đánh dấu review thấp là 1, còn mọi review 3–5 sao là 0. Phương thức thanh toán chính là loại có tổng `payment_value` lớn nhất; nếu hòa, chọn tên loại theo thứ tự alphabet. Cờ cùng bang để null nếu thiếu bang của người mua hoặc mọi người bán.

Trong Streamlit, mở trang **Đặc trưng đơn hàng** để xem KPI, lọc theo trạng thái giao/review và duyệt bảng MongoDB theo từng trang.

## 11. Chạy 7 truy vấn Spark SQL cho báo cáo

Sau khi đã tạo `olist.order_features_orders` (hoặc collection tương ứng cho nguồn Repaired), chạy:

```bash
.venv/bin/python 02_spark/queries.py --source orders
```

Tham số `--source` chọn collection đặc trưng cần phân tích. Script đọc `order_features_<source>`, tạo temp view `order_features`, chạy bảy truy vấn SQL và thay thế các collection kết quả:

- `agg_monthly_revenue`
- `agg_late_by_state`
- `agg_review_by_delivery`
- `agg_low_rating_by_category`
- `agg_distance_delivery_review`
- `agg_payment_mix`
- `agg_state_comparison`

Nguồn được `persist()` và `count()` một lần trước truy vấn; thời gian đọc MongoDB, thời gian thực thi SQL, thời gian ghi kết quả, tổng thời gian và số dòng được append vào `query_timings`. Truy vấn danh mục chỉ xét nhóm có ít nhất 100 review. Doanh thu tháng được tính từ `total_price + total_freight`; tỷ lệ review thấp dùng điểm 1–2 sao và danh mục của item đắt nhất trong đơn. Tỷ lệ giao trễ chỉ tính các đơn có đủ ngày giao thực tế và ngày dự kiến. Thời gian SQL được đo sau khi nguồn đã cache, đến lúc Spark materialize kết quả; thời gian ghi MongoDB được đo riêng.

Trang Streamlit **Phân tích Spark SQL** đọc các collection aggregate và hiển thị bảng, biểu đồ, thời gian đọc MongoDB, thời gian Spark SQL và thời gian ghi. Nguồn được cache trong Spark trong suốt lượt chạy để mỗi truy vấn không đọc lại MongoDB.

Trang **MongoDB** (`05_app/pages/1_MongoDB_PySpark.py`) tập trung vào một document `orders` dạng JSON, schema BSON suy ra từ document mẫu, index và số document của các collection. Trang **Phân tích Spark SQL** dành riêng cho bảy aggregate, dropdown, biểu đồ và thời gian chạy.

## Dừng MongoDB

```bash
docker compose down
```

## 12. Chạy ứng dụng FastAPI + React App

Ứng dụng Streamlit trong `05_app/` vẫn được giữ nguyên làm công cụ kiểm tra nội bộ trong lúc phát triển. Giao diện web chính đã được chuyển sang React + TypeScript (`web/`) kết nối qua API chỉ đọc FastAPI (`api/`) và cache Redis.

### Chạy phát triển trên máy local

1. Khởi động MongoDB và Redis:

```bash
docker compose up -d mongodb redis
```

> Lưu ý: Trên macOS, `mongodb` dùng Docker named volume `olist_mongo_data` để tránh lỗi phân quyền `Operation not permitted` của VirtioFS với `WiredTiger.wt`, và `redis` ánh xạ ra host tại cổng `127.0.0.1:6380` (để không xung đột nếu máy đã có Redis trên `6379`).

2. Chạy FastAPI (`http://127.0.0.1:8000`, tài liệu OpenAPI tại `/docs`):

```bash
REDIS_URL=redis://127.0.0.1:6380/0 PYTHONPATH=api .venv/bin/uvicorn app.main:app --reload --port 8000
```

3. Chạy React dev server (`http://localhost:5173`, tự proxy `/api` sang `:8000`):

```bash
npm --prefix web run dev
```

### Chạy toàn bộ bằng Docker Compose (`http://127.0.0.1:8080`)

```bash
docker compose up -d --build
```

FastAPI hỗ trợ `CACHE_MODE=redis|memory|off` (mặc định `redis` trong Docker Compose, dùng LRU TTL nội bộ khi `memory` và bỏ qua cache khi `off`).

## 13. Repair Data, Tách tập ML & Tiền tính toán Read Models (Tuần 4–7)

1. Sửa dữ liệu cấp Tier R1 và tạo bảng đặc trưng `clean_orders`:

```bash
.venv/bin/python 02_spark/repair.py
.venv/bin/python 02_spark/features.py --orders-collection clean_orders
.venv/bin/python 02_spark/queries.py --source clean_orders
```

2. Tạo chia tập phân tầng & theo thời gian (`splits.parquet` + `olist.splits`):

```bash
.venv/bin/python 04_ml/make_splits.py
```

3. Phân tích thống kê bằng R (`03_r_analysis/`):

```bash
.venv/bin/python 03_r_analysis/export_for_r.py
Rscript 03_r_analysis/descriptive.R
Rscript 03_r_analysis/hypothesis_tests.R
Rscript 03_r_analysis/explanatory_models.R
Rscript 03_r_analysis/model_comparison.R
```

4. Tiền tính toán 4 MongoDB read models kèm xác suất rủi ro từ mô hình Scenario A `M0` clean (`orders_view`, `route_matrix`, `agg_sellers`, `geo_grid`) và chỉ mục ESR:

```bash
.venv/bin/python 02_spark/precompute_views.py --write-mongo
```

## 14. Huấn luyện ML, XAI SHAP & Thực nghiệm Tuần 5–7 (`04_ml/`, `mapreduce/`)

1. Đóng gói lên Google Colab hoặc huấn luyện trực tiếp mô hình serving (`04_ml/models/xgb_scenario_a_m0_clean/`):

```bash
.venv/bin/python 04_ml/train_serving.py --model-type auto --scenario A --target M0 --variant clean
```

2. Tính SHAP toàn cục bằng Spark `mapInPandas` + kiểm chứng XAI E11 (`H6`, `H7`):

```bash
.venv/bin/python 02_spark/shap_batch.py --write-mongo
.venv/bin/python 04_ml/explain_eval.py --write-mongo
```

3. Chạy 4 tác vụ MapReduce (`J1–J4`) và benchmark E12 (`H8`):

```bash
.venv/bin/python mapreduce/benchmark.py --scales 1,2,5 --workers 1,2,4 --write-mongo
```

4. Chạy bộ thí nghiệm Tuần 7 (`E3` Ablation 5 nhóm, `E4` Rò rỉ dữ liệu có chủ đích, `E6` Nhãn `M1` & đối chiếu 3 tầng tài liệu, `E7` Quét ngưỡng & hiệu chỉnh Platt/Isotonic):

```bash
.venv/bin/python 04_ml/run_week7_experiments.py --write-mongo
```

## 15. Benchmark Hệ thống E10 & E13 (`benchmarks/`)

1. **E10 (H5) — Pipeline Scale (`P1` Spark DataFrame vs `P2` MongoDB Aggregation vs `P3` PyMongo + pandas)** tại các hệ số `1, 2, 5, 10`:

```bash
.venv/bin/python benchmarks/e10_pipeline_scale.py --scales 1,2,5,10 --write-mongo
```

2. **E13 (H9) — API Cache Benchmark (`C0 off` vs `C1 memory` vs `C2 redis` cold/warm)** tại `10, 50, 100` người dùng đồng thời:

```bash
.venv/bin/python benchmarks/e13_api_cache_bench.py --users 10,50,100 --write-mongo
# Hoặc chạy kịch bản Locust khi đã cài `locust`:
# locust -f benchmarks/locustfile.py --host http://127.0.0.1:8000
```

## 16. Kiểm thử tự động & Build Frontend

```bash
.venv/bin/pytest 02_spark/tests/ 04_ml/tests/ benchmarks/test_benchmarks.py api/tests/test_api.py -v
npm --prefix web run lint && npm --prefix web run build
```

## 17. Báo cáo tổng hợp đồ án

Xem báo cáo phân tích và kết quả tổng hợp 7 tuần tại [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md).
