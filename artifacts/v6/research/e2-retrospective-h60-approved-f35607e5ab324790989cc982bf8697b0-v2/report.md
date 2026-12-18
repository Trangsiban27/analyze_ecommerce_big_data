# E2 V6 · Raw, R1 và R1+R2

E2 so sánh ba nhánh trên cùng train, validation và test. H là 60 ngày. Test hồi cứu có 25,844 đơn trong cửa sổ mua, 13,868 đơn đủ theo dõi và 13,558 đơn `S_A` có nhãn. Phân tích dùng cùng membership và nhãn canonical theo giao thức E1. Protocol chính thức còn ở trạng thái `draft` và lịch sử test ghi `partially_exposed`. Mốc quan sát là proxy theo dấu thời gian CSV. [Manifest E2](e2_manifest.json) · [Giao thức E1](../e1-retrospective-h60-v1/evaluation_protocol.json)

## Kết quả trên test ghép cặp

| Nhánh | Số có nhãn | AP low | F1 low | Brier |
|---|---:|---:|---:|---:|
| Raw | 13,558 | 0.1817 | 0.2307 | 0.0946 |
| R1 | 13,558 | 0.1817 | 0.2307 | 0.0946 |
| R1+R2 | 13,558 | 0.1804 | 0.2196 | 0.0934 |

Raw giữ nguyên prefix ZIP dạng chuỗi và các giá trị số thiếu cho XGBoost xử lý trực tiếp, đồng thời thêm cờ thiếu. R1 sửa định dạng mã bang và ZIP hợp lệ, không loại đơn. R1+R2 dùng bộ tiền xử lý đã khóa của G1, gồm điền trung vị và nhóm ZIP hiếm học từ train. Raw và R1 dùng cùng tham số XGBoost đã chọn trong G1, huấn luyện lại trên train và hiệu chỉnh Platt riêng trên `val_calibrate`. R1+R2 dùng đúng điểm E1 đã lưu. [Metric từng nhánh](paired_metrics.csv) · [Điểm từng đơn](paired_test_predictions.parquet)

Chênh AP của R1+R2 trừ R1 là **-0.0013**, bootstrap cụm 95% CI **[-0.0048, +0.0021]**. CI AP đi qua 0. Chênh F1 là **-0.0112**, CI **[-0.0235, -0.0002]**. Chênh Brier là **-0.0012**, CI **[-0.0015, -0.0010]**. CI giữ các dự đoán ghép cặp trong cùng mẫu bootstrap customer/review, thể hiện bất định lấy mẫu test với các model đã fit. CI chưa tính biến thiên giữa những lần huấn luyện. Mốc F1 được chọn theo cùng quy tắc top 5% trên `val_calibrate`; điểm test không tham gia chọn mốc. [Δ metric và CI](paired_deltas_cluster_bootstrap.csv)

## Ảnh hưởng của quy tắc repair

R1.7 chuẩn hóa 0 prefix ZIP và chuẩn hóa mã bang thay đổi 0 giá trị trong 13.558 đơn test có nhãn. R2 không điền giá trị số nào trong test `S_A`, vì các đơn có nhãn đều đủ tám biến đầu vào. Bộ gom ZIP R2 đưa 13,558 hàng test có prefix hiếm về nhóm `other`. Chênh lệch R1+R2 so R1 đi cùng với phép nhóm danh mục học từ train, huấn luyện lại và hiệu chỉnh riêng. AP chưa tách rõ khỏi 0 theo CI, F1 giảm nhẹ và Brier giảm. CI là bootstrap 95% chưa điều chỉnh cho nhiều so sánh. [Nhật ký ảnh hưởng quy tắc](repair_impact.csv) · [Tham số fit](preprocessing.json)

E2 mô tả độ nhạy của mô hình với cách biểu diễn và xử lý giá trị thiếu trong cohort có nhãn. Kết quả không đo hiệu quả trên toàn bộ đơn vì 11.976 đơn test chưa đủ 60 ngày ở mốc proxy và 310 đơn đủ H nằm ngoài `S_A`.
