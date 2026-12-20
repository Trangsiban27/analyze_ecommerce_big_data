# E12 MapReduce trên repaired lineage hiện hành

**Trạng thái:** `PASS_CURRENT_LINEAGE_PARITY_AND_BASELINE_BENCHMARK`.

## Lineage và parity

Nguồn đã duyệt: source run `f35607e5ab324790989cc982bf8697b0`, manifest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`. Bốn cách triển khai MR-Py, MR-MP, MR-RDD và Spark DataFrame/SQL khớp trên dữ liệu gốc ×1.

| Job | Số khóa đầu ra | Sai số nguyên lớn nhất | Sai số float lớn nhất | Kết quả |
|---|---:|---:|---:|---|
| J1 | 19,011 | 0 | 5.821e-11 | PASS |
| J2 | 410 | 0 | 1.397e-09 | PASS |
| J3 | 21,854 | 0 | 0.000e+00 | PASS |
| J4 | 1,270 | 0 | 0.000e+00 | PASS |

Sai số float tuyệt đối tối đa giữa tất cả job/engine là `1.397e-09`, thấp hơn ngưỡng đã ghi `1e-08`. Sai số số nguyên bằng 0.

## Benchmark cơ sở

Đã ghi 16 lượt đo ở scale ×1, worker 1. Thời gian trung bình theo engine:

| Engine | Lượt | Mean elapsed time (ms) | Peak memory trung bình (MB) |
|---|---:|---:|---:|
| DF | 4 | 897.7 | 550.7 |
| MR-MP | 4 | 1974.1 | 14.8 |
| MR-Py | 4 | 919.0 | 26.7 |
| MR-RDD | 4 | 1824.4 | 571.2 |

## Giới hạn và phần còn mở

- Chạy trên một Docker host. Đây không phải bằng chứng scale-out cụm hoặc production.
- Lượt thử current-lineage với scale ×1/×2/×5 và workers 1/2/4 không hoàn tất: JVM Spark kết thúc ở J1 RDD khi bước vào tải đo. Không dùng số đo dở dang làm PASS. Current lineage hiện có parity đủ bốn job và benchmark cơ sở ×1/worker 1; đo đa quy mô hiện generation còn mở.
- Artifact E12 đa quy mô trước đó gắn repair `e7fb235783874f9baaf44c5084c18d6e` và feature `c004184c89e1455bb2b2148967a26b80`; kết quả đó là lịch sử, không gộp với lineage hiện tại.
- Lệnh không bật `--write-mongo`; hai JSON là output local. Xem [results](mapreduce_results.json), [benchmark measurements](mapreduce_benchmarks.json) và [acceptance](acceptance.json).
