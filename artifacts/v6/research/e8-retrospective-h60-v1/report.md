# E8 V6 · Thống kê và kiểm toán sai lệch chọn mẫu

Phân tích hồi cứu dùng H = 60 ngày và 25.844 đơn mua từ `2018-05-01` đến trước `2018-09-01`. Mốc quan sát chính là `2018-09-02 23:59:59` theo đồng hồ trong CSV. Kịch bản độ nhạy lùi mốc quan sát 7 ngày và giữ H = 60. Hai mốc là giá trị đại diện vì nguồn chưa xác minh múi giờ và thời điểm kết thúc trích xuất. Test đã lộ một phần trong lịch sử dự án. Giao thức chính thức vẫn ở trạng thái `draft`. [Giao thức E1](../e1-retrospective-h60-v1/evaluation_protocol.json) · [Manifest E8](e8_manifest.json)

## Độ phủ và bằng chứng giao hàng

| Số đơn | Mốc chính | Mốc lùi 7 ngày |
|---|---:|---:|
| Toàn bộ cửa sổ mua | 25.844 | 25.844 |
| Chưa đủ 60 ngày | 11.976 | 13.345 |
| Đủ 60 ngày | 13.868 | 12.499 |
| Đã giao và có review đúng H, `S_A` | 13.558 | 12.219 |
| Đã giao trong H và thiếu review trong H | 85 | 78 |
| Có bằng chứng giao sau H | 16 | 15 |
| Thiếu giờ giao hợp lệ | 209 | 187 |
| `S_B`, có review sau thời điểm giao và trong H | 13.246 | 11.918 |
| Độ phủ nhãn trên đơn đủ H | 97,76% | 97,76% |
| Độ phủ nhãn trên toàn bộ cửa sổ mua | 52,46% | 47,28% |

Ở mốc chính, 11 trong 16 đơn giao sau H có sự kiện giao quan sát được tại mốc cắt. Hồ sơ lưu trữ ghi thêm 5 đơn có thời điểm giao sau mốc cắt. E8 ghi cờ bằng chứng bổ sung và giữ nguyên membership gốc của E1. Trong 209 đơn thiếu giờ giao hợp lệ, 47 đơn có trạng thái cuối là hủy. Trạng thái cuối chỉ mô tả bản ghi lưu trữ vì nguồn thiếu thời điểm chuyển trạng thái. [Các nhóm và bằng chứng](selection_groups.csv) · [Đối soát E1](../e1-retrospective-h60-v1/results/cohort_coverage.csv)

Trong các đơn đủ H ở mốc chính, có 13.767 đơn trả lời trong H tính trên mọi trạng thái giao. Có 21 đơn trả lời lần đầu sau H trước hoặc đúng mốc quan sát, gồm 18 đơn đã giao trong H. Nhóm trả lời muộn có 2 review 1–2 sao, tương ứng 9,52% trên 21 phản hồi. Trong `S_A`, tỷ lệ 1–2 sao là 10,16% trên 13.558 nhãn. Cohort giữ nhãn đánh giá ML trống cho mọi đơn ngoài `S_A`. [Độ phủ và phản hồi](selection_profile.csv) · [Phân bố điểm sao](selection_reviews.csv)

## Khác biệt giữa các nhóm đủ H

So với `S_A`, 85 đơn đã giao nhưng thiếu review trong H có SMD dương về số mặt hàng (`+0,28`) và phí vận chuyển (`+0,15`). Nhóm thiếu giờ giao có 27/209 đơn thiếu dữ liệu mặt hàng, tương ứng 12,92%. SMD sử dụng các giá trị quan sát được, theo chiều nhóm so sánh trừ `S_A` và chuẩn hóa bằng độ lệch chuẩn gộp của hai nhóm. Bảng chi tiết dùng biến chỉ báo cho từng bang, ghi riêng số thiếu và để trống SMD khi hai nhóm thiếu phương sai hoặc mẫu quá nhỏ. Nhóm có bằng chứng giao sau H chỉ có 16 đơn ở mốc chính nên các ước lượng của nhóm này dễ dao động. [SMD](selection_smd.csv) · [Tóm tắt đặc trưng](selection_features.csv)

Trung vị điểm XGBoost đã hiệu chỉnh là `0,138` ở `S_A`, `0,143` ở nhóm đã giao thiếu review trong H và `0,157` ở nhóm có bằng chứng giao sau H. XGBoost dùng bộ tiền xử lý và calibration đã cố định từ development, gồm cơ chế điền giá trị thiếu. Python đối chiếu điểm thô và điểm hiệu chỉnh trên đúng `S_A` với kết quả E1. Các phân bố điểm ngoài `S_A` là đầu ra hồi cứu của mô hình có điều kiện trên quần thể đã giao và có review, chưa có nhãn đánh giá để xác minh độ tin cậy cho những nhóm đó. [Biểu đồ](selection_distributions.png) · [Thống kê điểm theo nhóm](selection_groups.csv)

## Hồi quy giải thích và kích thước hiệu ứng

`R_A` dùng một nhóm biến tại A gồm giá, phí vận chuyển, số mặt hàng, cờ đa seller, bang và tháng mua. Bang São Paulo là mốc so sánh địa lý. Các bang RJ, MG, PR và RS có hệ số riêng, các bang còn lại gộp vào nhóm khác. `R_B` thêm số ngày giao hàng trên đúng 13.246 đơn dùng chung với `R_A` ghép cặp. Thời gian giao tính theo đơn vị 7 ngày. Biến ngày giao dự kiến xuất hiện trong so sánh mô tả, còn GLM dùng biến giao thực tế ở nhánh B. CI 95% của OR dùng sai số chuẩn theo cụm liên kết qua khách hàng hoặc review canonical. VIF lớn nhất theo hệ số là 1,61. [Hệ số, CI và chẩn đoán](glm_associations.csv)

| Kết quả hồi cứu | Ước lượng | CI 95% |
|---|---:|---:|
| OR review 1–2 sao cho mỗi mặt hàng thêm vào, `R_A` trên `S_A` | 1,51 | 1,38–1,66 |
| OR review 1–2 sao ở đơn nhiều seller so với một seller, `R_A` trên `S_A` | 3,59 | 2,65–4,87 |
| OR review 1–2 sao cho mỗi 7 ngày giao thêm, `R_B` trên `S_B` | 1,38 | 1,28–1,49 |
| Spearman giữa phí vận chuyển và số sao, `S_A` | −0,083 | −0,101 đến −0,068 |
| Spearman giữa thời gian giao và số sao, `S_B` | −0,116 | −0,133 đến −0,099 |

CI Spearman dùng 499 mẫu bootstrap theo cụm. Các tỷ lệ theo bang, tháng mua và số seller ghi cả số nhãn và số đơn đủ H của nhóm. CI cho tỷ lệ dùng sai số theo cụm ở các nhóm có cả hai lớp và đủ cụm để tính. Các liên hệ trên thuộc cohort có nhãn. Việc thiếu review và thiếu bằng chứng giao vẫn giới hạn khả năng suy rộng ra toàn bộ đơn. [Bảng Spearman](spearman_associations.csv) · [Tỷ lệ review thấp theo nhóm](selection_prevalence.csv)

## Tái lập

Runner kiểm tra SHA-256 của giao thức, mã E1, nguồn CSV, bundle và artifact đầu vào. Bảng cohort có một dòng cho mỗi đơn và kịch bản. Python xuất Parquet và truyền bản CSV nén của cùng dữ liệu sang R để chạy bằng các gói chuẩn. Các bảng và hình ghi cửa sổ theo dõi, mốc quan sát, phiên bản nhãn và lần chạy. [Lệnh chạy](../../../../README.md#kiểm-toán-sai-lệch-chọn-mẫu-e8-bằng-r) · [Thông tin phiên R](sessionInfo.txt)
