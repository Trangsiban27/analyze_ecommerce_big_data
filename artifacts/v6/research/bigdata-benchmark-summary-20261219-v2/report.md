# Benchmark Big Data E10/E12 — current lineage, repeated medians

**Kết quả acceptance:** E10 PASS; E12 PASS. Cả hai dùng source `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f` trên một host (12 CPU logic, 24.0 GiB RAM vật lý).

## E10: Spark DataFrame so với pandas

E10 dùng cùng phép tổng hợp theo tháng đặt hàng × bang khách hàng, cùng input ở mỗi scale, ba lần đo mỗi engine/scale, parity số nguyên Spark/pandas ở ×1/×2/×5/×10. Lệnh đo gồm đọc Parquet, tổng hợp và ghi Parquet; loại startup Spark, Mongo extraction và synthetic-input construction. Spark master là `local[*]` trên Darwin arm64; Mongo connector dùng `SinglePartitionPartitioner`, `spark.sql.shuffle.partitions=8`. Xem [E10 report](../e10-repeated-current-20261219-v2/report.md) và acceptance.

## E12: MapReduce J1–J4 qua bốn engine

E12 có 120 job × engine × scale × worker cells, mỗi cell ba lần đo và median. J1–J4 parity được kiểm tra trong từng repeat tại ×1; ×2/×5 chỉ dùng timing. Spark input/RDD partitions cố định 256. `MR-Py` là baseline một tiến trình ở worker=1; `MR-MP`, RDD và DataFrame chạy worker 1/2/4. Xem [E12 report](../e12-repeated-20261219-v1/report.md), [raw runs](../e12-repeated-20261219-v1/runs.csv) và [cell medians](../e12-repeated-20261219-v1/cell_medians.csv).

## Cách đọc và giới hạn

- `benchmark_comparison.csv` đặt hai bộ đo vào một schema nhưng **không so trực tiếp thời gian E10 với E12**: chúng giải các bài toán khác nhau. So sánh chỉ hợp lệ giữa các engine cùng workload/scale/cell trong từng benchmark.
- Host CPU/RAM là phần cứng quan sát được, còn `memory_proxy_metric` nêu rõ từng bộ đo: Python traced allocations, process-worker RSS delta hoặc JVM heap. Các proxy không đồng nhất với nhau hay với tổng RAM host.
- E10 có parity tất cả scale và lặp; E12 parity ×1, ba lần. ×2/×5/×10 là synthetic load replicas, không phải đơn hàng độc lập. Mọi Spark worker chạy trên cùng một host; không có bằng chứng cluster scale-out, fault tolerance hay SLA production.
- MongoDB chỉ được đọc; cả acceptance đều ghi không có Mongo writes. Kết quả là benchmark kỹ thuật, không phải kết luận chất lượng model.

## Phần cứng chung

```json
{
  "system": "Darwin",
  "machine": "arm64",
  "logical_cpu_count": 12,
  "physical_memory_bytes": 25769803776,
  "physical_memory_gib": 24.0,
  "physical_memory_source": "sysctl hw.memsize (host physical memory)",
  "scope": "single local host; E10 Spark local[*] on Darwin arm64, E12 local Spark workers 1/2/4"
}
```
