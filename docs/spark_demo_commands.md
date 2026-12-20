# Chạy PySpark Q1, Q4 và Q7

## Môi trường

- Python trong `.venv`; Java 17 được `spark_session.py` tìm qua `JAVA_HOME` hoặc Homebrew.
- MongoDB Compose đang chạy; `.env` có principal analytics chỉ đọc được cấp scope Olist đã duyệt.
- Demo chạy Spark `local[2]` trên một host. Script tạo output riêng, đối soát đủ Q1–Q7 với pandas và ghi manifest/acceptance.

Không đưa URI/password lên command line hay vào log. Từ thư mục gốc dự án, nạp biến môi trường từ `.env` trong shell hiện tại:

```bash
set -a
. ./.env
set +a
export SPARK_MASTER='local[2]'
export PYSPARK_PYTHON="$PWD/.venv/bin/python"
export OMP_NUM_THREADS=2
export OPENBLAS_NUM_THREADS=2
set -o pipefail

RUN_ID="$(date +%Y%m%d-%H%M%S)"
OUTPUT_DIR="artifacts/v6/research/spark-demo-run-${RUN_ID}"
LOG_FILE="artifacts/v6/research/spark-demo-run-${RUN_ID}.log"
.venv/bin/python 02_spark/run_v6_ch3_queries.py \
  --output-dir "$OUTPUT_DIR" 2>&1 | tee "$LOG_FILE"
```

Runner hiện chạy đủ bảy truy vấn để cùng lúc kiểm tra bảo toàn dữ liệu/JOIN; đầu ra cần trình chiếu là `q1_agg_monthly_orders.csv`, `q4_agg_delay_score.csv` và `q7_agg_payment_mix.csv`. Tên thư mục có timestamp để không ghi đè run trước. Run trực tiếp lưu ngày 19/12/2026 ở [spark-demo evidence](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [manifest](../artifacts/v6/research/spark-demo-20261219-v2/manifest.json), [acceptance](../artifacts/v6/research/spark-demo-20261219-v2/acceptance.json) và [console run log](../artifacts/v6/research/spark-demo-20261219-v2/run.log).

## Đầu ra đã nghiệm thu

| Query | Input | Output | Acceptance |
|---|---:|---:|---|
| Q1: tổng hợp tháng mua hàng | 99.441 orders | 25 nhóm tháng | khớp pandas; giá và phí vận chuyển tính bằng minor units |
| Q4: điểm review theo bucket giao hàng | 96.478 delivered feature rows | 6 bucket | khớp pandas; mẫu số review hợp lệ được báo theo bucket |
| Q7: cơ cấu payment | 103.886 payment rows | 5 payment methods | khớp pandas; tổng hợp theo order+method trước khi rollup |

Run trực tiếp có 18/18 checks pass; cả bảy output đều khớp phép tính pandas độc lập. Source snapshot gồm 99.441 order và JOIN đầu ra giữ đúng 99.441 dòng/ID duy nhất. Ví dụ kết quả Q4: bucket `1-7_days_late` có 3.672 delivered orders, 3.588 review hợp lệ và 1.772 low reviews. Q7 ghi giá trị theo đơn vị minor (BRL centavos), không phải BRL nguyên.

Code chạy: [`run_v6_ch3_queries.py`](../02_spark/run_v6_ch3_queries.py); kết quả đầy đủ: [report Q1–Q7](../artifacts/v6/research/spark-demo-20261219-v2/report.md). Q3–Q6 là thống kê hậu nghiệm; các cột giao hàng/review không phải feature được khẳng định sẵn có tại thời điểm đặt hàng. Q1 dùng stored calendar values trong UTC session nhưng không tuyên bố timezone nguồn. T41 tiếp tục `BLOCKED_REFERENCE`.
