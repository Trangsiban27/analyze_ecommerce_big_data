# MongoDB demo cho phản biện

## Phạm vi và trạng thái

Demo đọc snapshot Olist đã `READY / APPROVED / REPAIRED` bằng principal read-only `analytics_service`. Script dừng nếu registry chưa được duyệt, còn writer lock hoặc principal không đúng. Nó chỉ ghi artifact tổng hợp ở máy chạy, không ghi MongoDB.

Lineage của run: source `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, data version `1`. Source timezone chưa được attestation; truy vấn thời gian M1 dùng giá trị calendar đã lưu và không đưa ra khẳng định timezone.

## Chạy lại

Từ thư mục gốc dự án, sau khi Docker Compose và MongoDB đã sẵn sàng:

```bash
.venv/bin/python scripts/build_v6_mongodb_demo.py \
  --output-dir "artifacts/v6/research/mongodb-demo-run-$(date +%Y%m%d-%H%M%S)"
```

Script đọc `MONGO_URI` và `MONGO_DATABASE` từ `.env`. Không in URI hay thông tin xác thực. Nếu thư mục output đã có, chọn tên mới; runner không ghi đè artifact cũ.

## Ba pipeline minh họa

| ID | Tác vụ | Kết quả run hiện tại | `explain` quan sát được |
|---|---|---|---|
| M1 | Lọc `clean_orders` theo `delivered` và thời gian mua 01/06–01/08/2018; nhóm top 5 theo bang người mua | SP 5.453; RJ 1.403; MG 1.358; PR 620; RS 612 | `IXSCAN`, `order_status_1` và `timestamps.purchase_1`; 12.459 docs và 12.459 keys examined |
| M2 | Lọc `clean_sellers` theo bang SP; nhóm top 5 thành phố | São Paulo 696; Ribeirão Preto 52; Guarulhos 50; Ibitinga 49; Santo André 45 | `IXSCAN`, `state_1_city_1`; 0 docs và 1.849 keys examined |
| M3 | `$geoNear` trên `clean_geo_zip` trong bán kính 100 km quanh điểm tham chiếu công khai São Paulo; chỉ đếm centroid | 4.904 ZIP centroid records | `GEO_NEAR_2DSPHERE`/`IXSCAN`, `location_2dsphere`; 4.979 docs và 5.471 keys examined |

Số ms trong `executionStats` là một lần quan sát local, không phải benchmark hoặc SLA; chúng thay đổi theo runtime. Xem số đo hiện tại cùng full pipeline/JSON tại [Mongo query evidence](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md) và [`mongo_queries.json`](../artifacts/v6/research/mongodb-demo-20261219-v5/mongo_queries.json); code tại [`build_v6_mongodb_demo.py`](../scripts/build_v6_mongodb_demo.py). Các pipeline trả về aggregate; không ghi order, customer hay seller IDs. M3 chỉ lưu tọa độ điểm tham chiếu công khai trong pipeline và không xuất tọa độ kết quả.

## Đối soát chất lượng dữ liệu

Các ví dụ raw → repair → clean, policy và số bản ghi đã đối chiếu active generation ở [repair examples](../artifacts/v6/research/repair-examples-20261219-v5/report.md). Demo Chương 2 xác nhận child arrays được tổng hợp riêng trước JOIN; 99.441 order giữ nguyên cardinality và tổng item/freight/payment được bảo toàn trong [MongoDB → Spark audit](../artifacts/v6/research/g0-ch2-mongo-spark-audit-20261218-v4/report.md).

Tái tạo bảng repair bằng reader, không ghi MongoDB:

```bash
.venv/bin/python scripts/build_v6_repair_examples.py \
  --output-dir "artifacts/v6/research/repair-examples-run-$(date +%Y%m%d-%H%M%S)"
```

Runner đối chiếu cờ trong `clean_orders`, số affected trong `repair_log` hiện hành, và số đếm E9; dừng nếu source generation khác hoặc registry đổi trong lúc đọc.
