# KHUNG CẤU TRÚC BÁO CÁO ĐỒ ÁN CUỐI KỲ BIG DATA — OLIST V6 (BẢN ĐIỀU CHỈNH V3)

**Tên đề tài gợi ý:** Xây dựng nền tảng thương mại điện tử minh họa và pipeline Big Data; đánh giá hồi cứu mô hình dự báo nguy cơ khách hàng đánh giá thấp từ thông tin tại thời điểm đặt hàng trên dữ liệu Olist.

**Ngày điều chỉnh:** 20/12/2026
**Loại tài liệu:** Mục lục chi tiết và yêu cầu sơ đồ để duyệt cấu trúc, **chưa phải bản thảo nội dung**.
**Định hướng:** Đồ án cuối kỳ Big Data trình độ thạc sĩ, trình bày **5 chương** theo hướng dẫn của giảng viên; MongoDB, PySpark, R, MapReduce, XGBoost và 3 baseline là trọng tâm. Website E-Commerce chỉ là prototype minh họa, không yêu cầu triển khai kinh doanh thực tế.
**Ranh giới kết luận hiện tại:** Kết quả mô hình là hồi cứu; protocol `draft`, test `partially_exposed`, E19 `NOT_EVALUABLE_YET`, T41 `BLOCKED_REFERENCE`. Đây là trạng thái bằng chứng để trình bày, không phải lý do bỏ các phần đã đo.

## 0. Những thay đổi so với khung V2

| Nhận xét sau review V2 | Điều chỉnh trong V3 |
|---|---|
| Phân loại công trình có thể khiến người đọc hiểu nhầm là so sánh trực tiếp | Chương 2 và 4 tách rõ bài gần nhất, bài cùng nhãn nhưng khác thời điểm/feature, và bài chỉ tham khảo phương pháp. Chỉ P1 được gọi là đối chiếu gần nhất; không xem 5–6 công trình là các kết quả đối đầu metric. |
| Chưa làm nổi ranh giới hồi cứu, trạng thái và lineage | Chương 1, 3, 4 và 5 nêu rõ mốc dự báo giả lập tại thời điểm đặt hàng nhưng đánh giá bằng snapshot lịch sử; từng bảng kết quả ghi status và source lineage. L1 (`f356…`) và L2 (`ca33…`) không gộp thành một run. |
| Một số đề mục có thể hàm ý đã có kết quả dù bằng chứng còn mở | Chương 4 yêu cầu ghi trạng thái từng phép thử; nội dung chưa chạy/đang mở được đánh dấu hoặc chuyển phụ lục. Phân tích lỗi mẫu chỉ giữ khi có prediction và quy tắc chọn mẫu truy vết được. |
| Sơ đồ kiến trúc và nội dung hệ thống có thể bị lặp | Giữ sơ đồ ngữ cảnh, kiến trúc thành phần và DFD khi chúng trả lời ba câu hỏi khác nhau; nếu giới hạn trang, gộp hình trùng vai trò. Sequence diagram đánh dấu prototype/fixture, không mô tả như serving production. |
| Kết luận chưa truy vết trực tiếp về RQ/H | Chương 5 bổ sung ma trận câu hỏi/giả thuyết → kết luận → mục bằng chứng → trạng thái, phân biệt “chưa đủ bằng chứng” với “bị bác bỏ”. |

**Quy ước trình bày:** `#` là chương; `##` là mục cấp 1 (ví dụ 3.4); `###` là mục cấp 2 (ví dụ 3.4.1). Không tạo thêm cấp 3 nếu không thật sự cần. Ghi kết quả đã đo ở Chương 4, không dùng Chương 3 để diễn giải AP/CI.

---

# PHẦN ĐẦU BÁO CÁO

- Trang bìa, nhiệm vụ đồ án và thông tin nhóm.
- Tóm tắt / Abstract và từ khóa.
- Danh mục từ viết tắt.
- Danh mục bảng.
- Danh mục hình và sơ đồ.
- Mục lục.

---

# CHƯƠNG 1. TỔNG QUAN ĐỀ TÀI

*Gợi ý dung lượng: 3–4 trang như ghi chú của giảng viên.*

## 1.1. Bối cảnh và động cơ nghiên cứu

### 1.1.1. Dữ liệu và vấn đề quản trị đánh giá khách hàng trong thương mại điện tử
### 1.1.2. Bài toán hồi cứu dự báo đánh giá thấp từ đặc trưng sẵn có tại thời điểm đặt hàng

## 1.2. Mục tiêu và câu hỏi nghiên cứu

### 1.2.1. Mục tiêu ứng dụng Big Data
### 1.2.2. Mục tiêu dự báo và so sánh mô hình
### 1.2.3. Câu hỏi nghiên cứu và tiêu chí trả lời

## 1.3. Đối tượng và phạm vi nghiên cứu

### 1.3.1. Bộ dữ liệu Olist và đơn vị phân tích
### 1.3.2. Giới hạn về thời điểm dự báo, nhãn và môi trường thực nghiệm

## 1.4. Cách tiếp cận và phương pháp thực hiện

### 1.4.1. Tiếp cận xử lý dữ liệu: MongoDB – PySpark – R
### 1.4.2. Tiếp cận thực nghiệm: XGBoost, baseline và kiểm định

## 1.5. Đóng góp của đồ án và bố cục báo cáo

### 1.5.1. Các kết quả đã có bằng chứng và giới hạn cần công bố
### 1.5.2. Cấu trúc năm chương

---

# CHƯƠNG 2. CƠ SỞ LÝ THUYẾT VÀ NGHIÊN CỨU LIÊN QUAN

*Chương này trả lời: các khái niệm, công nghệ và nghiên cứu nào tạo nền tảng cho giải pháp? Không trình bày kết quả E1–E19 của nhóm tại đây.*

## 2.1. Bài toán phân tích đánh giá khách hàng

### 2.1.1. Đánh giá 1–5 sao và bài toán phân loại đánh giá thấp
### 2.1.2. Mất cân bằng lớp, nhãn quan sát trễ và thiên lệch chọn mẫu

## 2.2. Mô hình lưu trữ và truy vấn dữ liệu với MongoDB

### 2.2.1. Document, collection, schema và chỉ mục
### 2.2.2. Aggregation pipeline và quản trị dữ liệu nguồn/dữ liệu dẫn xuất

## 2.3. Xử lý dữ liệu quy mô lớn với Apache Spark

### 2.3.1. PySpark DataFrame và Spark SQL
### 2.3.2. Partition, shuffle và cơ chế thực thi trong Spark

## 2.4. Mô hình xử lý MapReduce

### 2.4.1. Map – Shuffle – Reduce và Combiner
### 2.4.2. So sánh thực thi tuần tự, multiprocessing, Spark RDD và DataFrame

## 2.5. Phân tích thống kê bằng R

### 2.5.1. Thống kê mô tả, kiểm định giả thuyết và effect size
### 2.5.2. Hồi quy logistic, odds ratio và khoảng tin cậy

## 2.6. Các thuật toán học máy được sử dụng

### 2.6.1. Logistic Regression
### 2.6.2. Random Forest
### 2.6.3. Gradient-Boosted Trees trong Spark
### 2.6.4. XGBoost và cơ chế boosting

## 2.7. Phương pháp đánh giá mô hình

### 2.7.1. Average Precision, ROC-AUC, Precision@K và Recall@K
### 2.7.2. Brier Score, hiệu chỉnh xác suất và confusion matrix
### 2.7.3. Temporal hold-out, bootstrap và khoảng tin cậy
### 2.7.4. SHAP và giới hạn của giải thích mô hình

## 2.8. Các nghiên cứu dự báo review/hài lòng và mức độ gần với bài toán V6

### 2.8.1. Madane và Azeroual (2026) — Bài đối chiếu gần nhất: Olist, đánh giá thấp, tách feature tại thời điểm đặt và lúc fulfillment (P1)
### 2.8.2. Orman (2026) — Cùng dữ liệu Olist và ngưỡng 1–2/3–5, nhưng phân loại hồi cứu transaction-stage (P2)
### 2.8.3. Leite và cộng sự (2024) — Review score Olist với Random Forest và biến giao hàng hậu nghiệm (P6, bổ sung)
### 2.8.4. Xu (2026) — Dự báo hài lòng Olist đa phương thức sau giao hàng, với nhãn khác V6 (P3)
### 2.8.5. Zaghloul, Barakat và Rezk (2024) — Hài lòng thương mại điện tử trên dữ liệu nhà bán lẻ, không xác nhận Olist (P7, bổ sung)

## 2.9. Nghiên cứu liên quan về đánh giá theo thời gian

### 2.9.1. Lan và Wang (2026) — Tính ổn định dự báo theo thời gian trên Olist và các bộ dữ liệu khác (P4)

## 2.10. Tổng hợp, đối chiếu nghiên cứu và xác định vấn đề còn mở

### 2.10.1. Ma trận đối chiếu dữ liệu, nhãn, thời điểm dự báo và thuật toán
### 2.10.2. Phân loại công trình so sánh trực tiếp và công trình tham khảo phương pháp
### 2.10.3. Vị trí và đóng góp có thể kiểm chứng của đồ án

> **Lưu ý:** Có 6 công trình nhưng mức liên quan khác nhau. P1 là đối chiếu gần nhất vì có Olist, target review thấp và phân biệt feature tại thời điểm đặt hàng với feature khi fulfillment. P2 cùng Olist và cách gộp nhãn 1–2/3–5, nhưng là phân loại hồi cứu transaction-stage; không gán cho bài thời điểm dự báo chính xác nếu nguồn không nêu. P6 dùng Olist nhưng có biến giao hàng hậu nghiệm và định nghĩa review không đồng nhất. P3 dùng tín hiệu đa phương thức/hậu giao hàng và định nghĩa hài lòng là review từ 4 sao trở lên, khác nhãn low-rating 1–2 sao của V6. P4 nghiên cứu temporal reliability nhưng target Olist là giao trễ; P7 cùng chủ đề hài lòng nhưng nguồn publisher không nêu Olist trong abstract. Khi cần tối thiểu 5 công trình, có thể dùng P1, P2, P6, P3 và P4 cho tổng quan có phân tầng, **không** trình bày như 5 kết quả metric so sánh ngang hàng. P5 về churn chỉ là tài liệu xa.

---

# CHƯƠNG 3. PHÂN TÍCH VÀ THIẾT KẾ GIẢI PHÁP

*Trục nội dung: yêu cầu và dữ liệu → kiến trúc → xử lý → thiết lập bài toán → đánh giá → minh họa. Trình bày luồng và sự phụ thuộc giữa các bước, không lấy “module” làm dàn ý.*

## 3.1. Đặc tả bài toán và yêu cầu hệ thống

### 3.1.1. Đầu vào, đầu ra và đối tượng sử dụng kết quả
### 3.1.2. Yêu cầu chức năng xử lý, phân tích và dự báo
### 3.1.3. Yêu cầu về tính đúng đắn, khả năng tái lập và hiệu năng

> **Hình 3.1:** Sơ đồ ngữ cảnh hệ thống và các tác nhân.

## 3.2. Phân tích cấu trúc dữ liệu Olist

### 3.2.1. Các bảng nguồn, khóa và quan hệ một–nhiều
### 3.2.2. Quy tắc tổ chức raw, repaired và dữ liệu dẫn xuất
### 3.2.3. Định danh phiên bản dữ liệu và nguồn gốc dữ liệu (lineage)

> **Hình 3.2:** ERD của dữ liệu Olist, ghi rõ `order_id`, `customer_id`, quan hệ 1–N và các nhánh có nguy cơ nhân dòng.

## 3.3. Kiến trúc tổng thể của giải pháp

### 3.3.1. Phân lớp lưu trữ, xử lý, phân tích và trình bày
### 3.3.2. Luồng dữ liệu phân tích/tra cứu qua MongoDB và PySpark
### 3.3.3. Luồng nghiên cứu dự báo từ snapshot Olist đến XGBoost
### 3.3.4. Ranh giới trao đổi dữ liệu giữa hai luồng

> **Hình 3.3:** Kiến trúc logic dạng container/component, trả lời thành phần nào tồn tại và ranh giới nào được triển khai. **Hình 3.4:** DFD Level 1, trả lời dữ liệu đi qua những bước nào. Nếu hai hình không thể hiện được hai câu hỏi riêng thì gộp để tránh lặp. Không vẽ sai rằng mô hình A_core được huấn luyện từ feature hậu giao hàng.

## 3.4. Thiết kế quy trình nạp và quản trị dữ liệu

### 3.4.1. Tiếp nhận, kiểm tra schema và nạp dữ liệu nguồn
### 3.4.2. Kiểm soát khóa, tính đầy đủ và thống kê ban đầu
### 3.4.3. Ghi phiên bản và nhật ký xử lý

> **Hình 3.5:** Activity diagram nạp → validation → lưu raw → audit hoặc reject/retry.

## 3.5. Thiết kế xử lý chất lượng và biến đổi dữ liệu

### 3.5.1. Nguyên tắc sửa dữ liệu và giữ nguyên nguồn
### 3.5.2. Tổng hợp bảng con trước khi JOIN để giữ một hàng trên mỗi đơn
### 3.5.3. Truy vấn phân tích Q1–Q7 và dữ liệu read model
### 3.5.4. Kiểm chứng kết quả giữa Spark và phép tính đối chiếu

> **Hình 3.6:** Luồng aggregate items/payments/reviews riêng trước JOIN; thể hiện cardinality và các checkpoint parity.

## 3.6. Thiết kế nhãn, quần thể và đặc trưng dự báo

### 3.6.1. Nhãn đánh giá thấp và chính sách chọn review hợp lệ
### 3.6.2. Horizon H, độ trưởng thành nhãn và chọn cohort S_A/S_B
### 3.6.3. Feature A_core tại thời điểm đặt và A_extended để phân tích độ nhạy
### 3.6.4. Kiểm soát tính sẵn có của đặc trưng, leakage và sai lệch chọn mẫu

> **Hình 3.7:** Timeline purchase → delivery → review → H/t_eval và ma trận feature availability. **Hình 3.8:** Flowchart lọc cohort từ toàn bộ đơn đến `matured`, S_A và S_B, có nhánh thiếu review/thiếu giờ giao.

## 3.7. Thiết kế giao thức huấn luyện và đánh giá mô hình

### 3.7.1. Chia tập theo thời gian và kiểm toán mức độ độc lập test
### 3.7.2. Tiền xử lý trên train và cấu hình ba baseline
### 3.7.3. Huấn luyện XGBoost và lựa chọn siêu tham số
### 3.7.4. Calibration, ngưỡng phân loại và ngân sách top-K
### 3.7.5. Xuất prediction, SHAP, model bundle và metadata tái lập

> **Hình 3.9:** Quy trình train → val_tune → val_calibrate → test, kèm gate H/maturity, artifact và trạng thái test `partially_exposed`.

## 3.8. Thiết kế phân tích thống kê và kiểm chứng giả thuyết

### 3.8.1. Xây dựng đầu vào phân tích R và định nghĩa mẫu số
### 3.8.2. Thống kê mô tả và kiểm định liên hệ
### 3.8.3. Khoảng tin cậy, paired bootstrap và cách diễn giải kết quả

## 3.9. Thiết kế thực nghiệm hiệu năng Big Data

### 3.9.1. Tác vụ đối chiếu PySpark với pandas
### 3.9.2. Các phương thức thực thi MapReduce J1–J4
### 3.9.3. Cấu hình máy, số lần đo, tính tương đương đầu ra và điều kiện so sánh

## 3.10. Thiết kế giao diện minh họa và truy xuất kết quả

### 3.10.1. Các chức năng xem dữ liệu và kết quả thống kê
### 3.10.2. Tra cứu điểm rủi ro và giải thích SHAP theo cùng model bundle
### 3.10.3. Nhật ký thực nghiệm, phân quyền và xử lý trạng thái thiếu kết quả

> **Hình 3.10:** Sequence diagram `Research UI → API → read model/prediction → kiểm tra model_id → SHAP → trả kết quả`, kèm nhánh lỗi/thiếu bundle. Gắn nhãn prototype hoặc technical fixture ở phần chưa có serving parity/release acceptance; không mô tả đây là inference đã được kiểm chứng trên khách hàng thật.

## 3.11. Triển khai và tổ chức bằng chứng tái lập

### 3.11.1. Bố trí dịch vụ và chế độ Spark local trên một host
### 3.11.2. Lưu trữ kết quả, manifest, commit và các bộ kiểm thử

> **Hình 3.11:** Sơ đồ triển khai trên một host (không mô tả như cụm phân tán). **Hình 3.12:** Chuỗi provenance của artifact source → cohort → predictions → metrics → dashboard.

---

# CHƯƠNG 4. THỰC NGHIỆM VÀ ĐÁNH GIÁ

*Trình bày phương pháp đo ở đầu mỗi mục, kết quả bảng/hình, phân tích và giới hạn. Chương này trả lời trực tiếp ba yêu cầu của giảng viên.*

## 4.1. Môi trường, dữ liệu và điều kiện thực nghiệm

### 4.1.1. Cấu hình phần cứng, phiên bản phần mềm và môi trường chạy
### 4.1.2. Nguồn dữ liệu, source run/digest, cohort H=60 và thống kê nhãn
### 4.1.3. Giao thức chia tập, test exposure, protocol status và phạm vi kết luận hồi cứu

> **Quy tắc báo cáo:** Mỗi bảng/biểu đồ kết quả nội bộ phải nêu experiment/run ID, source lineage hoặc manifest, cohort, split, outcome prevalence và trạng thái bằng chứng. L1 `f356…` và L2 `ca33…` là hai source run khác nhau dù hash chín CSV trùng nhau; không ghép metric thành một run. Dùng trạng thái `RETROSPECTIVE`, protocol `draft`, test `partially_exposed` nhất quán.

## 4.2. Kết quả lưu trữ và truy vấn dữ liệu trong MongoDB

### 4.2.1. Số bản ghi, collection, chỉ mục và các phép truy vấn mẫu
### 4.2.2. Kiểm tra khóa, cardinality và tính nhất quán nguồn/dẫn xuất

## 4.3. Kết quả làm sạch và tổng hợp bằng PySpark

### 4.3.1. Số bản ghi trước/sau repair và thống kê sai lệch
### 4.3.2. Kết quả Q1–Q7 và kiểm chứng với pandas
### 4.3.3. Kiểm tra đối soát dữ liệu phục vụ thống kê và mô hình

## 4.4. Kết quả phân tích thống kê bằng R

### 4.4.1. Mô tả phân phối review, đặc trưng và tỷ lệ thiếu nhãn
### 4.4.2. Kết quả kiểm định, effect size và khoảng tin cậy
### 4.4.3. Hồi quy logistic, odds ratio và giới hạn diễn giải

## 4.5. Kết quả so sánh XGBoost với các baseline và trạng thái kết luận

### 4.5.1. Thống nhất dữ liệu đánh giá, ngân sách tune và baseline constant
### 4.5.2. So sánh Logistic Regression, Random Forest, Spark GBT và XGBoost
### 4.5.3. PR curve, AP, ROC-AUC, top-K và Brier sau hiệu chỉnh
### 4.5.4. Kiểm định chênh lệch AP và CI cho XGBoost so với baseline
### 4.5.5. Trường hợp dự báo sai — chỉ trình bày khi có prediction artifact và quy tắc chọn mẫu

## 4.6. Đối chiếu kết quả với nghiên cứu đã công bố

### 4.6.1. Đối chiếu gần nhất về target và feature-at-order: P1; giới hạn so với P2 và P6
### 4.6.2. Nghiên cứu liên quan nhưng khác thời điểm, feature hoặc target: P3, P4, P7
### 4.6.3. Bảng kết quả công bố và kết quả đồ án — giới hạn so sánh số đo

> Chỉ công bố metric paper khi đã đối chiếu đúng nguồn/toàn văn và định nghĩa metric. P1 là so sánh gần nhất nhưng khác cohort/split/maturity; P2/P6 không được gọi là cùng thời điểm dự báo với V6 nếu feature hoặc timestamp không chứng minh điều đó. Đánh dấu “không so ngang” thay vì xếp hạng giữa bài báo và V6.

## 4.7. Đánh giá độ nhạy của dữ liệu và đặc trưng

### 4.7.1. Raw, R1 và R1+R2: tác động của sửa dữ liệu (E2)
### 4.7.2. Phân tích loại bỏ nhóm biến và SHAP (E3/E11; ghi riêng trạng thái từng phép thử)
### 4.7.3. A_core và A_extended: khả năng sẵn có và chênh lệch (E14)

## 4.8. Đánh giá độ nhạy của giao thức thời gian

### 4.8.1. Temporal và random split với điều kiện so sánh được khai báo (E5)
### 4.8.2. Horizon H, lựa chọn review đầu/cuối và độ bao phủ nhãn (E15)

## 4.9. Kết quả thực nghiệm hiệu năng xử lý dữ liệu

### 4.9.1. PySpark và pandas: output parity, thời gian và độ biến thiên (E10)
### 4.9.2. MapReduce J1–J4 trên các phương thức thực thi (E12)
### 4.9.3. Bàn luận giới hạn khi chỉ chạy trên một máy

## 4.10. Kiểm thử hệ thống và giao diện minh họa

### 4.10.1. Đối chiếu nguồn dữ liệu và API thống kê
### 4.10.2. Kiểm tra score–SHAP, quyền truy cập và tính tái lập
### 4.10.3. Minh họa các màn hình có liên hệ trực tiếp với kết quả nghiên cứu

> Phân biệt API/runtime acceptance với kiểm tra giao diện. Nếu chưa có screenshot cho cùng source run L2, ghi rõ UI evidence đó chưa được capture; không dùng ảnh/run lineage cũ thay thế acceptance cùng run.

## 4.11. Thảo luận tổng hợp

### 4.11.1. Mức đáp ứng ba yêu cầu của giảng viên
### 4.11.2. Tổng hợp RQ/H: được ủng hộ, chưa đủ bằng chứng, chưa adjudicate hoặc ngoài phạm vi
### 4.11.3. Hạn chế về dữ liệu, giao thức, sai lệch chọn mẫu và hiệu năng

---

# CHƯƠNG 5. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

## 5.1. Tổng hợp kết quả đạt được

### 5.1.1. Kết quả về lưu trữ và xử lý dữ liệu Big Data
### 5.1.2. Kết quả về thống kê và dự báo đánh giá thấp
### 5.1.3. Kết quả về thực nghiệm so sánh và prototype minh họa
### 5.1.4. Bảng RQ/H, câu trả lời, mục bằng chứng và trạng thái kết luận

## 5.2. Đánh giá ưu điểm và hạn chế

### 5.2.1. Ưu điểm của thiết kế và bằng chứng triển khai
### 5.2.2. Hạn chế dữ liệu, mô hình và tính độc lập thực nghiệm

## 5.3. Những khó khăn và bài học thực hiện

## 5.4. Hướng phát triển tiếp theo

### 5.4.1. Tạo protocol và đánh giá tương lai độc lập khi có dữ liệu phù hợp
### 5.4.2. Mở rộng phương pháp/nguồn dữ liệu khi có điều kiện

---

# TÀI LIỆU THAM KHẢO

*Dùng một chuẩn trích dẫn thống nhất (IEEE hoặc APA theo yêu cầu giảng viên). Chỉ đưa chỉ số Q1/Q2 khi có nguồn phân hạng và năm cụ thể.*

## Danh mục công trình đã xác minh thông tin thư mục để đưa vào Chương 2

| Mã | Công trình | Mức liên quan | Nguồn/DOI |
|---|---|---|---|
| P1 | Madane, Y., & Azeroual, M. (2026). *Value, Risk, and Recoverability: An Interpretable Order-Level Prioritization Framework for Service Recovery in E-Commerce*. Digital. | **Trực tiếp**, Olist, low review, at-order vs fulfillment | https://doi.org/10.3390/digital6030057 |
| P2 | Orman, R. (2026). *Hybrid deep learning for e-commerce customer satisfaction classification*. Array. | **Trực tiếp**, Olist, 1–2 vs 3–5; đánh giá hồi cứu, có fulfillment | https://doi.org/10.1016/j.array.2026.101153 |
| P6 | Leite, G. A. de A., Pinochet, L. H. C., Pardim, V. I., & Onusic, L. M. (2024). *Uso de Machine Learning para entendimento das relações de consumo no modelo de negócio (SaaS enabled Marketplace) do Olist*. Revista Tecnologia e Sociedade. | **Gần trực tiếp**, Olist, review_score, Random Forest, biến giao trễ; nhãn không đồng nhất | https://doi.org/10.3895/rts.v20n60.16920 |
| P3 | Xu, Y. (2026). *An ensemble multi-modal cross-attention model for e-commerce customer satisfaction prediction*. Discover Artificial Intelligence. | **Liên quan**, Olist, multimodal/review text; không phải at-order hợp lệ | https://doi.org/10.1007/s44163-026-02317-6 |
| P7 | Zaghloul, M., Barakat, S., & Rezk, A. (2024). *Predicting E-commerce customer satisfaction: Traditional machine learning vs. deep learning approaches*. Journal of Retailing and Consumer Services. | **Liên quan cùng chủ đề**; publisher chưa xác nhận dataset là Olist từ abstract truy cập được | https://doi.org/10.1016/j.jretconser.2024.103865 |
| P4 | Lan, Z., & Wang, Y. (2026). *When do e-commerce prediction models fail over time? Cross-task evidence on temporal reliability and model maintenance*. Scientific Reports. | **Liên quan phương pháp** temporal evaluation; bài toán Olist là giao trễ, không phải review thấp | https://doi.org/10.1038/s41598-026-80365-9 |

**Lưu ý về mã P:** P1/P2/P3/P4 giữ mã tương ứng trong đề cương V6; P6/P7 là các mã đề xuất bổ sung. P5 (Zeinali và cộng sự, nghiên cứu churn) có thể nằm trong phần đọc thêm nếu cần, nhưng không dùng thay thế nghiên cứu review thấp.

---

# PHỤ LỤC

## Phụ lục A. Từ điển dữ liệu Olist, khóa và quy tắc JOIN
## Phụ lục B. Truy vấn MongoDB, PySpark Q1–Q7 và MapReduce J1–J4
## Phụ lục C. Cấu hình thực nghiệm, cohort/split manifest và nguồn dữ liệu
## Phụ lục D. Bảng metric theo từng đơn, CI, thống kê R và dữ liệu minh họa
## Phụ lục E. Cấu trúc repository, lệnh chạy và các bước tái lập
## Phụ lục F. Nhật ký repair, QA, test status và test-exposure audit
## Phụ lục G. Sơ đồ bổ trợ và hình giao diện minh họa
## Phụ lục H. Ma trận thí nghiệm: trạng thái, run ID, lineage, artifact và giới hạn

---

# DANH MỤC SƠ ĐỒ ĐỀ XUẤT — TÊN HÌNH, KIỂU VẼ VÀ NỘI DUNG BẮT BUỘC

| Hình | Mục chứa hình | Kiểu sơ đồ | Thành phần cần nhìn thấy | Ưu tiên |
|---|---|---|---|---|
| **3.1** | 3.1 | System context / use-case đơn giản | Người xem nghiên cứu, dữ liệu Olist, hệ thống phân tích, tác nhân demo; phạm vi hệ thống; không thể hiện chi tiết container | P0 |
| **3.2** | 3.2 | ERD | 9 CSV Olist, PK/FK, 1–N và điểm nối có nguy cơ nhân bản order | P0 |
| **3.3** | 3.3 | C4 container/component | MongoDB, PySpark, R, ML, artifact, API, dashboard và biên giữa hai nhánh; thể hiện thành phần và ranh giới triển khai | P0 |
| **3.4** | 3.3 | DFD Level 1 | Olist source → Mongo/Spark/read model; snapshot → cohort/A_core → train/eval; metadata/version; thể hiện luồng và biến đổi dữ liệu | P0 |
| **3.5** | 3.4 | Activity diagram | ingest, validation, repair decision, approved generation, log/retry | P0 |
| **3.6** | 3.5 | Data transformation / join flow | Aggregate items/payments/reviews → JOIN, cardinality/assertion, Parquet/read models | P0 |
| **3.7** | 3.6 | Timeline / event availability | `purchase_ts`, delivery, review answer, H, `t_eval`, được phép dùng/không dùng feature | P0 |
| **3.8** | 3.6 | Cohort selection flowchart | toàn bộ orders → đủ H → có giao/review → S_A → S_B; loại mẫu và lý do | P0 |
| **3.9** | 3.7 | ML evaluation flowchart | train → tune → calibrate → test, preprocessing, 3 baseline + XGB, score/SHAP/CI | P0 |
| **3.10** | 3.10 | Sequence diagram | Dashboard → API → source/model metadata → score/SHAP response; failure paths và nhãn prototype/fixture nơi chưa có release/serving parity | P0 |
| **3.11** | 3.11 | Deployment diagram | Một máy, Spark `local[*]`, DB, app/API và tệp artifacts; không dựng cụm giả | P1 |
| **3.12** | 3.11 | Provenance / traceability graph | CSV hash → data_version → cohort/split → model_id → prediction/metric → UI | P1 |

**Quy tắc sơ đồ:** Hình nào chỉ làm nhiệm vụ trang trí thì bỏ. Mỗi hình cần ít nhất một đoạn mô tả: đầu vào, các bước chính, đầu ra và lý do hình này giúp kiểm chứng thiết kế. Không vẽ thanh toán thật, Kafka hoặc cụm Spark nhiều máy như thành phần đã hoạt động nếu không có bằng chứng.

---

# BẢNG ÁNH XẠ BA YÊU CẦU GIẢNG VIÊN

| Yêu cầu | Cơ sở | Thiết kế | Bằng chứng phải có trong Chương 4 |
|---|---|---|---|
| So sánh XGBoost với 2–3 baseline | 2.6, 2.7 | 3.7 | **4.5**: cùng cohort/test, bảng AP/AUC/top-K/Brier, paired CI (đặc biệt XGB vs RF) |
| So sánh với các công trình cùng chủ đề | 2.8–2.10 (6 bài, phân tầng mức liên quan) | 3.6–3.7 | **4.6**: bảng nhãn/feature/time/split/metric, kết quả paper và kết quả V6, nêu rõ bài gần nhất và các mục chỉ tham khảo phương pháp; không xếp hạng metric khác giao thức |
| Triển khai đầy đủ Big Data | 2.2–2.5 | 3.2–3.5, 3.8–3.11 | **4.2–4.4, 4.9–4.10**: Mongo queries/index, PySpark Q1–Q7 parity, R effect size/CI, MapReduce/benchmark, logs và prototype |

# LƯU Ý ĐỂ VIẾT BẢN THẢO

1. **Không lấy tên repository/module làm đề mục học thuật.** Mã nguồn/đường dẫn là bằng chứng được dẫn dưới mỗi quy trình và trong phụ lục.
2. **Không gộp hai dataflow thành một pipeline tưởng tượng.** Trong nguồn V6, Spark → read model phục vụ analytics, còn ML checkout-time tạo cohort/A_core từ nguồn Olist đã đăng ký; nếu tái lập A_core bằng Spark thì phải lưu đối soát trước khi tuyên bố.
3. **Không so sánh các metric paper như cùng test.** Khác thời điểm feature, nhãn, mẫu, split hoặc công thức PR-AUC/AP thì báo so sánh phương pháp, không chốt “thắng/thua”.
4. **Không gọi hold-out là kiểm chứng độc lập.** Các kết quả hiện tại là hồi cứu, `test_independence_status=partially_exposed`, formal protocol `draft`.
5. **Không nén quá nhiều nội dung vào Chương 1.** Chương 2 chứa lý thuyết/công trình; Chương 3 trình bày cách thiết kế; Chương 4 thể hiện các phép đo và diễn giải.
6. **Số lượng hình là đề xuất, không phải yêu cầu bắt buộc của giảng viên.** Ưu tiên 10 hình P0 có ý nghĩa, những hình bổ trợ chỉ thêm khi rõ ràng và có thời gian.
7. **Không đồng nhất thiết kế với nghiệm thu.** Chương 3 mô tả luồng dự kiến/đã triển khai theo bằng chứng; Chương 4 ghi riêng PASS/PARTIAL/NOT_RUN/BLOCKED, không chuyển thiết kế hoặc fixture thành bằng chứng production.
8. **Ghi lineage và trạng thái cạnh kết quả.** Kết quả L1 và L2, nghiên cứu hồi cứu và prototype kỹ thuật phải được nhận diện ngay tại bảng/hình, không chỉ nhắc một lần ở phần hạn chế.
9. **Không dùng “dự báo sớm” như tuyên bố prospective.** Nếu giữ cụm này trong tên đề tài, phần tóm tắt và kết luận phải nói rõ feature-at-order được tái dựng trên snapshot lịch sử; chưa có kiểm định trên đơn hàng mới.
10. **Kiểm soát dung lượng.** Nếu bị giới hạn số trang, chuyển log, cấu hình chi tiết, bảng metric theo từng đơn và sơ đồ phụ trợ xuống phụ lục; giữ phần thân tập trung vào thiết kế, kết quả và trả lời RQ/H.
