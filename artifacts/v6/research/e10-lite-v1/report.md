# E10-lite V6 · Spark DataFrame so với pandas

Tác vụ: order count, gross revenue for rows with both price and freight observed, matured orders, labeled orders and low-review orders by purchase year-month and customer state. Chạy trên 73,577 đơn development H=60 và 451 nhóm. Hai engine đọc cùng Parquet đã kiểm tra one-row-per-order; đầu ra parity: **True**, 2,706 ô số khớp, sai số tuyệt đối lớn nhất 0.

## Runtime

Thời gian bao gồm đọc Parquet, tổng hợp và ghi Parquet; không gồm tạo SparkSession và chuẩn bị bảng đầu vào. Có một warm-up mỗi engine và ba lần đo luân phiên thứ tự chạy.

| Engine | Lần đo | Median giây | Min | Max | Median output bytes | Median Python traced peak MB | Median JVM heap used MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| pandas | 3 | 0.0319 | 0.0309 | 0.0325 | 13,025 | 8.67 | — |
| spark | 3 | 0.2663 | 0.2644 | 0.3084 | 10,174 | 0.35 | 95.33 |

## Cấu hình và giới hạn đo

Spark `3.5.9` / Java 17, `local[2]`, 2 shuffle partitions; pandas 3.1.1. SparkSession khởi động trong 1.41s và không tính vào runtime. I/O báo bằng kích thước input/output Parquet.
Python tracemalloc excludes native PyArrow; JVM heap sampler excludes off-heap/direct memory; process RSS is cumulative run-level high-water, not engine-isolated
650 đơn thiếu giá hoặc cước. Tổng doanh thu chỉ cộng đơn có cả hai thành phần, không thay thiếu bằng 0; các đơn thiếu vẫn nằm trong số đếm đơn và được ghi trong `incomplete_revenue_orders`.

Đây là phép đo local một máy trên development data, không chứng minh scale-out, fault tolerance hay tốc độ ở quy mô ×2/×5/×10. Không đọc/ghi MongoDB trong E10-lite này.

[Summary](e10_summary.json) · [Manifest](e10_manifest.json) · [Runs](runs.csv) · [Parity detail](parity_detail.csv)
