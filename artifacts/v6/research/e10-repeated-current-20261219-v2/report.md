# V6 E10 · Spark DataFrame và pandas theo quy mô

**Trạng thái:** `PASS_FULL_SNAPSHOT_LOCAL_SCALE_BENCHMARK`; bốn quy mô ×1/×2/×5/×10 đều có 3 lượt đo mỗi engine, parity số nguyên tuyệt đối và kiểm tra tính nhất quán giữa các lượt.

## Kết quả

| Scale | Dòng benchmark | Nhóm đầu ra | Spark median (giây) | pandas median (giây) | Parity |
|---:|---:|---:|---:|---:|---|
| ×1 | 99,441 | 565 | 0.1808 | 0.0328 | PASS |
| ×2 | 198,882 | 565 | 0.2013 | 0.0437 | PASS |
| ×5 | 497,205 | 565 | 0.2225 | 0.0672 | PASS |
| ×10 | 994,410 | 565 | 0.1886 | 0.0922 | PASS |

Input gốc có 99,441 đơn đủ tháng và bang trong snapshot `clean_orders` được duyệt. Tổng đầu ra doanh thu chỉ cộng đơn có đủ cả giá hàng và phí vận chuyển, theo đơn vị tiền nhỏ nhất (minor units); đơn thiếu vẫn được giữ trong `order_count` và đếm riêng.

## Phương pháp và giới hạn

- Cùng input Parquet, cùng phép group theo tháng đặt hàng và bang khách hàng, cùng bảy chỉ số. Đo thời gian bao gồm đọc Parquet, tổng hợp và ghi Parquet; loại Spark startup, trích xuất Mongo và bước nhân bản tải khỏi thời gian.
- Mỗi engine chạy một warm-up và ba lần đo xen kẽ. Acceptance ghi số CPU/RAM vật lý host; memory của tác vụ vẫn tách Python traced memory, JVM heap và process RSS, kèm giới hạn của từng bộ đo.
- ×2/×5/×10 là bản sao tải có khóa số tổng hợp duy nhất, không phải đơn hay khách hàng độc lập; tuyệt đối không dùng bản sao làm tăng cỡ mẫu nghiên cứu.
- Spark master `local[*]` chạy trên một máy macOS cục bộ. Đây không phải bằng chứng scale-out cụm, fault tolerance hoặc SLA production. Các trường review/giao hàng chỉ phục vụ tác vụ benchmark hồi cứu, không phải feature A_core.

Ghi chú kiểm toán: runtime metadata ghi nhận `local[*]`; một mô tả ban đầu ghi sai `local[2]`/Docker. Bản hiệu chỉnh chỉ sửa mô tả, không thay đổi số đo hay kết quả parity.

## Nguồn và lineage

Source run `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`, snapshot nhãn `f35607e5ab324790989cc982bf8697b0:1:08901c8f5be346f9825c966a4f36670d:08c62034c406`. Chỉ đọc collections đã duyệt; MongoDB không được ghi. Artifact không chứa order ID hoặc input dòng đơn.

Chi tiết từng lượt và hash đầu ra ở [runs.csv](runs.csv), [scale_summary.csv](scale_summary.csv) và [acceptance.json](acceptance.json).
