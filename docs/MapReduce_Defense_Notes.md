# Ghi chú bảo vệ: MapReduce, Spark và benchmark Olist

Tài liệu này tóm tắt đúng các job J1–J4 đã cài đặt trong `mapreduce/python_mr.py` và `02_spark/mapreduce_rdd.py`. Nó mô tả thí nghiệm một máy hiện có; `local[*]` không đại diện cho cụm nhiều máy.

## 1. Map → Shuffle → Reduce

1. **Map / flatMap:** chuẩn hóa mỗi bản ghi đầu vào thành cặp `(key, partial_value)`. `flatMap` dùng khi một hàng có thể sinh nhiều cặp, như một review có nhiều token.
2. **Shuffle:** phân vùng và gom tất cả cặp có cùng key về cùng nhóm xử lý. Đây là ranh giới thường tốn network/disk trên cluster; trong benchmark local, nó vẫn chịu chi phí lập lịch và shuffle nhưng không đi qua nhiều máy.
3. **Reduce:** gộp các partial value theo key thành kết quả cuối. Muốn gộp an toàn theo nhiều thứ tự/phân vùng, phép gộp phải associative; phép gộp dùng làm combiner cũng nên commutative.

## 2. Các job trong đồ án

| Job | Đầu vào và key | Partial value / reducer | Kết quả |
|---|---|---|---|
| **J1** | Geolocation; chuẩn hóa ZIP5, loại tọa độ thiếu/ngoài biên; deduplicate tuple tọa độ; key là ZIP5 | Đếm, tổng lat/lng, min/max lat/lng; phép gộp cộng/min/max | Số dòng và tọa độ trung bình/phạm vi mỗi ZIP5 |
| **J2** | Order features; key `(seller_state, customer_state)` | Đếm đơn/review, tổng ngày giao, số giao trễ và low-rating | Thống kê tuyến seller→customer; mẫu số riêng cho delivery/review rate |
| **J3** | Reviews; `flatMap` token tiếng Bồ Đào Nha; key `(rating_group, word)` | Mỗi lần xuất hiện phát `1`, reducer cộng số nguyên | Tần suất từ theo nhóm rating |
| **J4** | Order features; key `(most_expensive_item_category, order_year_month)` | Số đơn, số review hợp lệ, số low-rating; gộp cộng tuple | Số đơn và tỷ lệ low-rating theo nhóm category/tháng |

J1 cần hai bước gộp: deduplicate tuple chuẩn hóa trước, sau đó mới tổng hợp theo ZIP5. J2/J4 gộp bộ đếm và tổng; J3 cộng integer counts. Nếu cần tính average trong reducer, code giữ `(sum, count)` rồi chia ở bước finalize; không lấy trung bình của các partial averages.

## 3. Combiner và partition

- **Combiner** gộp partial value ngay phía mapper trước khi chuyển dữ liệu qua shuffle, giúp giảm dữ liệu trung gian. Với J2/J4, tuple bộ đếm/tổng cộng theo từng trường; với J3 là phép cộng số đếm; J1 kết hợp sum/min/max.
- Không phải phép tính nào cũng có thể combine trực tiếp. Ví dụ `average(a, b)` không thể lấy trung bình các trung bình nếu kích thước nhóm khác nhau; hãy combine `(sum, count)`.
- **Partition** quyết định số phân vùng cho tác vụ/shuffle. Quá ít có thể tạo partition lớn và nghẽn; quá nhiều tăng scheduler/task overhead. E12 ghi cấu hình partition trong artifact để so sánh có thể truy vết.
- RDD gọi `reduceByKey` và biểu diễn logic bằng hàm Python; DataFrame dùng `groupBy().agg()` với phép tổng hợp Spark SQL. DataFrame cho Catalyst tối ưu plan và kiểu cột; RDD linh hoạt với mapper tùy biến. So sánh thời gian chỉ có ý nghĩa khi cùng job, cùng dữ liệu, cùng điều kiện parity và ghi nhận cấu hình.

## 4. `local[*]` không phải cluster

`local[*]` chạy Spark trên một máy, dùng các core khả dụng làm local worker threads. `local[2]` giới hạn hai worker threads trên cùng máy; `local[4]` cũng không tạo bốn máy. Các phiên bản này giúp quan sát ảnh hưởng của concurrency/partition trong một host, nhưng không chứng minh network shuffle nhiều node, scale-out tuyến tính, chịu lỗi node, hay vận hành production.

## 5. Vì sao Spark có thể chậm hơn pandas/Python ở quy mô nhỏ?

Spark phải lập kế hoạch, khởi tạo JVM/session, chia partition, serialize và thực hiện shuffle. Những chi phí cố định này có thể lớn hơn lợi ích song song hóa khi input nhỏ, nhất là khi output cuối được `collect()` về driver. Kết quả Spark chậm ở workload nhỏ không có nghĩa code sai nếu parity đạt; ngược lại, benchmark local không đủ chứng minh Spark nhanh hơn ở cluster lớn.

Trong E12, ×2/×5 là bản nhân synthetic rows để tạo tải, không phải quan sát Olist độc lập. Kết quả được giới hạn ở một host; không gọi đây là thử nghiệm scale-out.

## 6. Mẫu trả lời phản biện

**Hỏi:** Vì sao cần combiner?
**Đáp:** Để giảm các cặp trung gian cần chuyển qua shuffle. Trong J2/J4, các biến cộng được gộp thành partial counts/sums; phép gộp giữ đúng kết quả cuối vì cộng tuple theo từng thành phần có tính kết hợp.

**Hỏi:** `local[*]` có phải Spark phân tán không?
**Đáp:** Đây là Spark chạy local trên một máy và nhiều worker threads. Đồ án dùng nó để trình diễn RDD/DataFrame, partition và parity; chưa dùng nhiều node nên không tuyên bố đã đo scale-out.

**Hỏi:** Spark chậm hơn Python thì có mâu thuẫn với mục tiêu Big Data không?
**Đáp:** Không. Quy mô gốc và workload có thể nhỏ so với chi phí cố định của Spark. Thí nghiệm này kiểm tra tính đúng, cách biểu diễn MapReduce và tác động cấu hình local; không kết luận về cluster production.

## Nguồn bằng chứng trong repository

- Logic MR-Py/MR-MP: [`mapreduce/python_mr.py`](../mapreduce/python_mr.py)
- RDD/DataFrame: [`02_spark/mapreduce_rdd.py`](../02_spark/mapreduce_rdd.py)
- Kết quả E12 hiện hành, gồm ba lần đo mỗi cell: [E12 repeated report](../artifacts/v6/research/e12-repeated-20261219-v1/report.md)
- Lệnh demo Spark: [`spark_demo_commands.md`](spark_demo_commands.md)
