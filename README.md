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

Mở địa chỉ local được in ra trong terminal (mặc định `http://localhost:8501`). Trang Tổng quan đọc KPI trực tiếp từ MongoDB. `main.py` được giữ làm lối vào tương thích nếu cần chạy `.venv/bin/streamlit run main.py`.

## Dừng MongoDB

```bash
docker compose down
```
# analyze_ecommerce_big_data
