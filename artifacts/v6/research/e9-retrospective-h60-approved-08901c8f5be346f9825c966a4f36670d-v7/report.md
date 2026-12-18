# E9 V6 · Audit nguồn, repair, JOIN và H60

E9 dùng đúng hash nguồn trong protocol E1, H = 60 ngày và hai mốc quan sát đã khóa. Mỗi mã đơn có một phân hoạch duy nhất ở từng cohort. Nhãn và membership tính lại từ CSV phải khớp artifact G0/E1 theo từng `order_id`. Active R1 run `08901c8f5be346f9825c966a4f36670d` và code hash `a3ec2bc6da404b6b40fd16aba315ec948a4876e8316193621feda3ca9ea92b52` khớp full-snapshot/active-generation audits. Test vẫn là đánh giá hồi cứu, `partially_exposed`; giao thức chính thức còn `draft`. [Manifest E9](e9_manifest.json)

## Nguồn và nhãn canonical

Orders có 99,441 dòng và 99,441 mã đơn duy nhất. Reviews có 99,224 dòng nguồn. Có 547 đơn với nhiều review gốc; 544 đơn có nhiều phản hồi hợp lệ sau lọc. Quy tắc nhãn chọn phản hồi hợp lệ đầu tiên. So với review cuối, lớp low rating đổi ở 93 đơn. Có 758 `review_id` xuất hiện trên nhiều đơn. [Các bước lọc review](review_pipeline.csv) · [Missingness theo trường nguồn](source_missingness.csv)

## Coverage và nhãn theo H

| Cohort | Tất cả | Đủ H | `S_A` có nhãn | Dương 1–2 sao | `S_B` | Giao trong H | Không giao trong H, có bằng chứng | Không rõ giờ giao |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| train | 23,297 | 15,128 | 14,096 | 1,563 | 13,740 | 14,321 | 31 | 776 |
| val_tune | 22,133 | 9,027 | 8,613 | 907 | 8,357 | 8,722 | 10 | 295 |
| val_calibrate | 28,147 | 14,274 | 13,625 | 2,208 | 12,576 | 13,806 | 49 | 419 |
| test_primary | 25,844 | 13,868 | 13,558 | 1,377 | 13,246 | 13,643 | 11 | 214 |
| test_cutoff_minus_7_days | 25,844 | 12,499 | 12,219 | 1,267 | 11,918 | 12,297 | 9 | 193 |

Ở test chính, membership khớp E1 trên 25,844 đơn. Trong đó 13,868 đơn đủ H và 13,558 đơn có nhãn canonical `S_A`. Nhóm thiếu thời điểm giao có 214 đơn. Các trường hợp giao sau H, thiếu review đúng H và chưa đủ theo dõi được báo riêng trong bảng cohort. [Coverage và lý do phân hoạch](split_coverage.csv) · [Phân phối điểm sao](label_distribution.csv)

## JOIN, số tiền và cờ thanh toán

Left JOIN order-level items, payments và features giữ nguyên 99,441 dòng đơn. Khóa tổng hợp items/payments là duy nhất theo mã đơn và khóa con, tổng giá, phí ship và thanh toán giữ nguyên khi chuyển sang ledger cents BRL. Có 249 đơn thỏa đồng thời chênh payment lớn hơn 1 BRL và 1% tương đối. Có 8 đơn có một payment `not_defined` hoặc bằng 0. Những cờ này được ghi audit, không sửa số tiền nguồn. [Cardinality và conservation](join_cardinality.csv) · [Payment audit](payment_mismatch.csv)

## ZIP và tọa độ

Sau loại tọa độ ngoài bounding box Brazil, implementation tạo 19,011 ZIP centroid bằng median riêng cho vĩ độ/kinh độ. MAD × 1,4826 và ngưỡng 3,5 được dùng để tóm tắt độ phân tán/ngoại lai; 33,936 coordinate rows được đánh dấu. So profile có/không exact-dedup, 14,175 ZIP có centroid dịch chuyển; độ dịch chuyển lớn nhất là 1403.330 km. Có 158 ZIP khách hàng không khớp centroid sạch. Tọa độ ZIP khớp trên 99.72% đơn nguồn và 99.76% đơn test `S_A`. Đây là phương pháp hiện hành theo V6 R1.9, được tái lập trên CSV và đối chiếu với full-snapshot R1/active-generation audits. [Coverage ZIP](zip_geography.csv) · [Sensitivity theo ZIP](zip_centroid_sensitivity.csv) · [Chi tiết địa lý](geography.json)

## Phạm vi và đối chiếu repair log

`repair_log.csv` đếm số hàng thỏa điều kiện R1 trên snapshot CSV; trạng thái này không tự xác nhận lần chạy MongoDB/Spark. Bằng chứng generation thực tế nằm trong full-snapshot và active-generation audits. Cột `v6_spec_rule` đối chiếu mã trong `02_spark/repair.py` với mã ở V6 §2.6 vì hai bộ số hiệu khác nhau; `policy_status` ghi divergence còn lại và cách đáp ứng R1.9. Cụ thể, code R1.5 giữ review cuối trong clean-order array trong khi nhãn canonical V6 dùng review hợp lệ đầu tiên; labels/splits vì vậy dựa trên bảng nhãn chuẩn riêng. R1.11/R1.13 hiện tạo median/MAD và sensitivity profile có/không exact-dedup. `V6_R1.7_ZIP` là audit riêng cho chuẩn hóa ZIP; code R1.7 là cờ payment mismatch. R1.13 đếm số ZIP centroid output; R1.14 đếm số tên thành phố được chuẩn hóa ở customer, seller và geolocation. [Repair rule hits](repair_log.csv) · [Kiểm tra, version và khác biệt chính sách](data_quality_report.json)
