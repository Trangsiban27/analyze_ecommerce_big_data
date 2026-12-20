# KHUNG CẤU TRÚC BÁO CÁO ĐỒ ÁN CUỐI KỲ BIG DATA — OLIST V6 (PHIÊN BẢN CẤU TRÚC V7)

**Bản này kế thừa cấu trúc V6 đã lưu trữ.** V7 bổ sung mô tả kiến trúc microservice, Docker Compose, Kafka, Redis cache và checkout lease; không thay đổi phạm vi nghiên cứu hồi cứu V6.

**Tên đề tài đề xuất:** Thiết kế pipeline Big Data và đánh giá hồi cứu mô hình XGBoost dự báo nguy cơ khách hàng đánh giá thấp từ đặc trưng tại thời điểm đặt hàng trên dữ liệu Olist.

**Phần minh họa:** Website thương mại điện tử/prototype tra cứu dữ liệu và hiển thị kết quả phân tích; không đặt mục tiêu vận hành thương mại thực tế.

| Thuộc tính | Nội dung |
|---|---|
| Phiên bản cấu trúc | **V7.0** (kế thừa cấu trúc V6; độc lập với phiên bản nghiên cứu Olist V6.0) |
| Ngày cập nhật | 20/12/2026 |
| Đối tượng | Báo cáo cuối kỳ học phần Big Data, trình độ thạc sĩ |
| Bố cục | **5 chương** theo ghi chú của giảng viên |
| Trọng tâm nghiệm thu | (1) XGBoost so với 2–3 baseline; (2) so với ≥5 nghiên cứu liên quan; (3) MongoDB, PySpark, R, MapReduce và bằng chứng hệ thống; (4) kiến trúc service/container, event và Redis theo phạm vi implementation |
| Phạm vi tài liệu | **Mục lục chi tiết, bố trí sơ đồ và hướng dẫn triển khai nội dung**; chưa phải báo cáo nghiên cứu hoàn chỉnh |
| Nguồn kế thừa | Khung cấu trúc V6 đã lưu; `BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md`; tài liệu hướng dẫn 5 chương và ba yêu cầu của giảng viên |
| Phạm vi triển khai Docker | Docker Compose local một host cho service/app và dependency; không phải bằng chứng cluster, HA hoặc production |
| Giới hạn hiện hành | Kết quả học máy hồi cứu; protocol `draft`, test `partially_exposed`, E19 `NOT_EVALUABLE_YET`, T41 `BLOCKED_REFERENCE`. Phân biệt source run khác nhau, không suy diễn tính độc lập hoặc chất lượng dự báo online. |

> **Quy tắc tổ chức:** Chương 1 nêu *vì sao làm*; Chương 2 nêu *cơ sở và nghiên cứu trước*; Chương 3 nêu *thiết kế và phương pháp*; Chương 4 nêu *kết quả đo được*; Chương 5 nêu *kết luận được phép rút ra*. Chương 3 **không** trình bày như danh sách các module phần mềm. Ma trận trả lời RQ/H đầy đủ chỉ xuất hiện **một lần tại Chương 5**.

## 0. NHỮNG ĐIỀU CHỈNH CHÍNH TỪ V5 SANG V6

| Nhận xét phản biện V5 | Điều chỉnh trong V6 | Tiêu chí kiểm tra |
|---|---|---|
| Chương 2 đọc như danh sách sáu bài báo | Nhóm công trình theo mức gần với bài toán, dùng bảng tác giả/DOI trong §2.8 | Có năm công trình review/hài lòng và một nguồn temporal riêng, không đồng nhất điều kiện so sánh |
| Chưa làm rõ vai trò PySpark đối với nhánh ML | Giữ riêng hai dataflow; §3.6.5 mô tả hợp đồng A_core và §4.3.3 quy định bài đối soát có điều kiện | Không nhận `PARITY_PASS` nếu chưa có số đo cùng `order_id`/feature/run |
| So sánh 'có pipeline / không pipeline' chưa nổi bật | §4.2, §4.3, §4.7 và §4.9 ghi rõ phép đối chiếu và điều kiện công bằng | Có bảng trước/sau repair, parity truy vấn và kết quả hiệu năng cùng tác vụ; index comparison chỉ khi có run |
| Chương 1 có quá nhiều tiểu mục so với 3–4 trang | Chỉ giữ năm mục lớn, kèm định hướng ngắn thay cho 13 tiểu mục đánh số | Chương 1 cô đọng, không lặp bảng thực nghiệm |
| Thiếu luồng website sandbox–AI trong sơ đồ chính | Bổ sung §3.10.4 và **Hình 3.8** sequence sandbox → OrderPlaced → scoring thử nghiệm → Admin | Phân biệt E2E sandbox với chất lượng ML online; không giả sản phẩm live |
| Sơ đồ truy vết artifact chiếm một hình lõi | Chuyển thành hình phụ trợ **PL-G4**; danh mục vẫn 8 hình lõi + 4 hình phụ | Mỗi hình phục vụ một mục đích độc lập |
| Nhiều nội dung dư thừa về triển khai | Giữ chi tiết config, code layout, runtime/lineage trong phụ lục, nhưng vẫn trỏ chứng cứ tại Chương 4 | Một bảng chính có thể lần theo run và artifact |
| Một số phần trích dẫn paper chưa chắc tương đương | Làm rõ P7 có nhãn 1–2 vs 3–5 trong bài, nhưng chưa xác nhận Olist; P4 là nghiên cứu khác outcome | Không gọi 5 paper là benchmark cùng một test |
| Đổi cấu trúc làm mất các kết quả baseline mới | Giữ bảng yêu cầu paired ΔAP/CI của XGB–LR/RF/GBT; nguồn canonical cần đối chiếu artifact | Không trình bày bất kỳ CI nào như kết quả độc lập/preregistered |

## 0.1. BỔ SUNG TỪ CẤU TRÚC V6 SANG V7

| Khoảng trống được nêu | Điều chỉnh trong V7 | Cách giới hạn tuyên bố |
|---|---|---|
| Chưa gọi tên microservice và quyền sở hữu dữ liệu | Bổ sung §2.2.3 và §3.3.5: service boundary, API/Kafka, ownership và dataflow | Mô tả theo các service/repo hiện có; không gọi toàn bộ stack là hệ phân tán production |
| Chưa thể hiện triển khai container | Bổ sung §2.2.4, §3.3.6, §4.10.4 và Phụ lục E về Docker Compose, health checks và lệnh tái lập | Phạm vi Docker Compose là một host; runtime PASS không chứng minh HA/scale-out |
| Chưa phân biệt vai trò Redis | Ghi riêng Catalog/Analytics cache với checkout lease; bổ sung E13 làm evidence cache | Benchmark E13 là đo local, dao động giữa các lượt, không gọi là SLO |
| Chưa nêu ranh giới batch và event e-commerce | Bổ sung §3.9.4, §3.10.4 để tách Spark batch khỏi Kafka/Outbox và luồng checkout | Kafka demo một broker; event flow không thay thế evidence Spark/MapReduce |

---

# PHẦN ĐẦU BÁO CÁO

- Trang bìa, thông tin học phần và nhóm thực hiện.
- Lời cam đoan/lời cảm ơn nếu quy định nộp yêu cầu.
- Tóm tắt tiếng Việt, Abstract tiếng Anh và từ khóa.
- Danh mục thuật ngữ và chữ viết tắt.
- Danh mục bảng, hình và sơ đồ.
- Mục lục.

---

# CHƯƠNG 1. TỔNG QUAN ĐỀ TÀI

*Dung lượng đề xuất: 3–4 trang như giảng viên hướng dẫn. Chỉ dùng năm mục lớn; các ý trong dòng gợi ý không là tiểu mục đánh số.*

## 1.1. Bối cảnh và vấn đề nghiên cứu

*Trọng tâm:* Dữ liệu thương mại điện tử, vai trò đánh giá khách hàng; vấn đề nhận diện đơn có nguy cơ được đánh giá 1–2 sao; mô phỏng dự báo tại thời điểm đặt đơn trên snapshot lịch sử.

## 1.2. Mục tiêu và nhiệm vụ của đề tài

*Trọng tâm:* Nêu **ba kết quả cần chứng minh**: (i) pipeline MongoDB–PySpark–R/MapReduce có truy vấn, kiểm toán và benchmark; (ii) XGBoost so với LR, RF, Spark GBT; (iii) đối chiếu ≥5 công trình liên quan. Website chỉ là minh họa.

## 1.3. Đối tượng và phạm vi nghiên cứu

*Trọng tâm:* Chín CSV Olist; đơn hàng là đơn vị phân tích; nhãn 1–2 so với 3–5; cohort S_A/S_B, H và tính trễ nhãn; giới hạn chạy Spark local; không có kiểm định hiệu quả trên đơn mới.

## 1.4. Phương pháp nghiên cứu

*Trọng tâm:* Khảo sát tài liệu; audit dữ liệu, làm sạch/đối soát; thống kê R; thực nghiệm có kiểm soát về mô hình và thời gian xử lý; nguyên tắc tái lập và minh bạch test exposure.

## 1.5. Đóng góp và bố cục báo cáo

*Trọng tâm:* Liên kết dữ liệu đa bảng có lineage, thực nghiệm so sánh công bằng và minh họa kết quả; mô tả ngắn vai trò năm chương. Không tuyên bố cải tiến thuật toán hoặc kiểm chứng online khi chưa có evidence.

**Ranh giới ngôn từ:** 'Dự báo tại thời điểm đặt hàng' nghĩa là ràng buộc tính sẵn có của feature trong đánh giá hồi cứu; không đồng nghĩa đã chứng minh chất lượng trên traffic mới.

---

# CHƯƠNG 2. CƠ SỞ LÝ THUYẾT VÀ NGHIÊN CỨU LIÊN QUAN

*Mục tiêu: xây dựng cơ sở khái niệm vừa đủ để hiểu thiết kế Chương 3 và đánh giá Chương 4. Không giảng giải toàn bộ tài liệu hướng dẫn công nghệ.*

## 2.1. Bài toán dự báo đánh giá khách hàng

### 2.1.1. Thang đánh giá 1–5 sao và định nghĩa lớp đánh giá thấp
### 2.1.2. Dữ liệu mất cân bằng, nhãn trễ và thiên lệch chọn mẫu
### 2.1.3. Rò rỉ thông tin theo thời gian và giới hạn suy rộng

## 2.2. Lưu trữ và truy vấn dữ liệu với MongoDB

### 2.2.1. Document, collection, schema và chỉ mục
### 2.2.2. Aggregation pipeline và quản trị dữ liệu dẫn xuất
### 2.2.3. Microservice, sở hữu dữ liệu và hợp đồng API/sự kiện
### 2.2.4. Docker container, Redis cache và lease khóa ngắn hạn

*Trình bày ngắn theo đúng phần được dùng: Docker Compose triển khai demo một host; Redis có vai trò cache hoặc lease checkout; không biến các khái niệm này thành khẳng định về cluster/HA.*

## 2.3. Xử lý dữ liệu bằng Apache Spark

### 2.3.1. PySpark DataFrame và Spark SQL
### 2.3.2. Partition, shuffle, execution plan và xử lý song song

## 2.4. Mô hình tính toán MapReduce

### 2.4.1. Map, Shuffle, Reduce và Combiner
### 2.4.2. Mối quan hệ giữa MapReduce, RDD và DataFrame

## 2.5. Phân tích thống kê bằng R

### 2.5.1. Thống kê mô tả và kiểm định sự khác biệt/liên hệ
### 2.5.2. Hồi quy logistic, odds ratio, effect size và khoảng tin cậy

## 2.6. Các thuật toán học máy

### 2.6.1. Logistic Regression
### 2.6.2. Random Forest
### 2.6.3. Gradient-Boosted Trees
### 2.6.4. XGBoost

## 2.7. Đánh giá và giải thích mô hình dự báo

### 2.7.1. Average Precision, ROC-AUC, Precision@K và Recall@K
### 2.7.2. Brier Score, hiệu chỉnh xác suất và ngưỡng quyết định
### 2.7.3. Temporal hold-out, paired bootstrap và khoảng tin cậy
### 2.7.4. SHAP và giới hạn diễn giải

## 2.8. Các công trình nghiên cứu liên quan

### 2.8.1. Nghiên cứu về đánh giá khách hàng trên Olist

*Các công trình:* **P1** (Madane & Azeroual, 2026), **P2** (Orman, 2026), **P6** (Leite và cộng sự, 2024). Phân tích riêng bài toán đầu ra, nhãn, thời điểm có feature và phương pháp chia dữ liệu; **P1** là nghiên cứu gần nhất với hướng đánh giá rủi ro at-order.

### 2.8.2. Nghiên cứu dự báo mức độ hài lòng trong thương mại điện tử

*Các công trình:* **P3** (Xu, 2026), **P7** (Zaghloul và cộng sự, 2024). P3 sử dụng tín hiệu đa phương thức/hậu giao hàng và nhãn khác; P7 dùng gộp nhãn 1–2 so với 3–5 nhưng **không xác nhận dùng Olist** từ abstract của nhà xuất bản. Đưa vào để so sánh cách đặt bài toán và phương pháp, không so AP trực tiếp.

### 2.8.3. Nghiên cứu về độ tin cậy của dự báo theo thời gian

*Nguồn bổ trợ:* **P4** (Lan & Wang, 2026) nghiên cứu kiểm định thời gian, nhưng outcome Olist là giao trễ, không phải review 1–2 sao. **Không tính P4 trong năm bài liên quan review/hài lòng.**

**Bảng công trình để soạn phần nội dung:**

| ID | Công trình | Liên quan đến đề tài | Lưu ý khi đối chiếu |
|---|---|---|---|
| P1 | Madane & Azeroual (2026) | Olist, rủi ro đánh giá thấp, thời điểm đặt và fulfillment | Gần nhất; vẫn khác split/cohort/metric |
| P2 | Orman (2026) | Olist, phân loại 1–2 vs 3–5 | Hồi cứu, có feature hậu mua/giao |
| P6 | Leite và cộng sự (2024) | Olist, review score, Random Forest | Outcome và thời điểm feature khác |
| P3 | Xu (2026) | Hài lòng Olist, phương pháp đa phương thức | Hậu nghiệm/review text, nhãn khác |
| P7 | Zaghloul và cộng sự (2024) | Hài lòng E-Commerce, nhãn 1–2 vs 3–5 | Chưa xác nhận Olist; không suy ra cùng test |
| P4 | Lan & Wang (2026) | Độ tin cậy theo thời gian | Nguồn phương pháp, outcome giao trễ |

*Yêu cầu khi viết:* Với từng bài có ít nhất mục tiêu, dữ liệu, số mẫu (nếu có), nhãn, thời điểm dự báo, mô hình, split, metric, kết quả chính và DOI. Chưa xác minh đầy đủ thì ghi `CẦN ĐỐI CHIẾU TOÀN VĂN`, không tự điền.

## 2.9. Tổng hợp nghiên cứu và xác định vấn đề còn mở

### 2.9.1. Ma trận đối chiếu dữ liệu, nhãn, đặc trưng, giao thức và độ đo
### 2.9.2. Khác biệt giữa đối chiếu phương pháp và so sánh kết quả trực tiếp
### 2.9.3. Vị trí đóng góp có thể kiểm chứng của đề tài

**Vai trò:** §2.9 nêu điểm tương đồng/giới hạn của các nghiên cứu, **không xếp hạng kết quả**. Bảng metric công bố đối chiếu với đồ án nằm tại §4.6 và phải có chú thích khác biệt điều kiện đánh giá.

---

# CHƯƠNG 3. PHÂN TÍCH VÀ THIẾT KẾ GIẢI PHÁP

*Trật tự nội dung: yêu cầu → dữ liệu → kiến trúc → tiếp nhận → biến đổi → hình thành bài toán dự báo → huấn luyện → thống kê → benchmark → giao diện. Mỗi quy trình trình bày đầu vào, xử lý, đầu ra, điều kiện đúng và điểm kiểm tra. Không dùng “Module 1/Module 2” làm tên mục.*

## 3.1. Đặc tả bài toán và yêu cầu hệ thống

### 3.1.1. Đầu vào, đầu ra và đối tượng khai thác kết quả
### 3.1.2. Yêu cầu chức năng lưu trữ, phân tích và dự báo
### 3.1.3. Yêu cầu về tính đúng đắn dữ liệu, khả năng tái lập và hiệu năng

## 3.2. Phân tích và tổ chức dữ liệu Olist

### 3.2.1. Lược đồ nguồn, khóa dữ liệu và quan hệ một–nhiều
### 3.2.2. Tổ chức dữ liệu raw, repaired, feature và read model
### 3.2.3. Quản lý phiên bản và nguồn gốc dữ liệu

> **Hình 3.1 — ERD Olist (bắt buộc).** Thể hiện khóa chính/khóa ngoại, số lượng quan hệ 1–N và các phép JOIN có nguy cơ nhân dòng.

## 3.3. Kiến trúc hệ thống đề xuất

### 3.3.1. Phân lớp lưu trữ, xử lý, phân tích và trình bày
### 3.3.2. Luồng MongoDB–PySpark phục vụ dữ liệu phân tích
### 3.3.3. Luồng dữ liệu nghiên cứu phục vụ mô hình XGBoost
### 3.3.4. Điểm giao nhau và sự khác biệt giữa hai luồng dữ liệu
### 3.3.5. Ranh giới microservice, API, Kafka và quyền sở hữu dữ liệu
### 3.3.6. Triển khai container bằng Docker Compose

> **Hình 3.2 — Kiến trúc hệ thống, Docker Compose và hai nhánh dữ liệu (bắt buộc).** Đặt ranh giới service/container và phụ thuộc MongoDB, Redis, Kafka trong khung triển khai local một host; đồng thời thể hiện nhánh Olist → Spark/read model/API và nhánh cùng source root → cohort/A_core/ML. Có ký hiệu *đã đo*, *đã kiểm tra* và *chưa đối soát*. Không thể hiện Spark feature hậu giao → ML tại checkout như liên kết có thật.

## 3.4. Quy trình tiếp nhận và quản lý dữ liệu nguồn

### 3.4.1. Nạp dữ liệu và xác thực cấu trúc nguồn
### 3.4.2. Kiểm tra khóa, số bản ghi và dữ liệu thiếu
### 3.4.3. Ghi lịch sử nhập liệu, phiên bản và nhật ký lỗi

> **Hình bổ trợ PL-G1:** Activity diagram ingest → validate → lưu raw → audit/retry. Chuyển xuống phụ lục nếu chỉ mô tả một quy trình đơn giản.

## 3.5. Làm sạch, biến đổi và truy vấn bằng PySpark

### 3.5.1. Nguyên tắc bảo toàn dữ liệu gốc và quy tắc repair
### 3.5.2. Tổng hợp các bảng con trước khi JOIN theo đơn hàng
### 3.5.3. Xây dựng read model và truy vấn phân tích Q1–Q7
### 3.5.4. Kiểm chứng tính đúng đắn bằng đối soát khóa và kết quả truy vấn

> **Hình 3.3 — Luồng biến đổi dữ liệu và JOIN an toàn (bắt buộc).** Items/payments/reviews được tổng hợp theo từng nhánh, kiểm tra cardinality/total, sau đó LEFT JOIN với orders; phân biệt output statistics và output phục vụ ML.

## 3.6. Xây dựng dữ liệu phục vụ dự báo

### 3.6.1. Định nghĩa nhãn và chính sách chọn đánh giá hợp lệ
### 3.6.2. Cửa sổ quan sát H và điều kiện đủ tuổi nhãn
### 3.6.3. Xác định quần thể S_A, S_B và mẫu bị loại
### 3.6.4. Đặc trưng A_core, A_extended và kiểm soát leakage
### 3.6.5. Hợp đồng A_core và kiểm chứng dữ liệu giữa PySpark và học máy

> **Hình 3.4 — Timeline sự kiện và tính sẵn có của đặc trưng (bắt buộc).** Purchase → giao hàng → phản hồi; mô tả H, `t_eval`, nhãn và feature được/không được sử dụng ở thời điểm dự báo.

> **Hình 3.5 — Quy trình hình thành cohort (bắt buộc).** Toàn bộ orders → đủ H → có bằng chứng giao/review trong H → S_A → S_B; nêu rõ right-censoring và các nhóm thiếu review/thời điểm giao.

> **Hình bổ trợ PL-G2 — Đối soát A_core: PySpark ↔ ML.** Thiết kế so sánh cùng `order_id`, `feature_contract_version`, dtype/schema, thứ tự cột, giá trị/missing, availability as-of và hash sau chuẩn hóa kiểu. So sánh cùng dataset/source và cohort; ghi mismatches, số dòng và tolerance. **Không đánh dấu PASS vì chỉ có sơ đồ.** Kết quả thực đo (nếu có) đặt ở §4.3.3.

**Phân biệt bắt buộc:** `source_root_same=true` (cùng chín CSV nguồn) **không có nghĩa** `feature_pipeline_same=true` (cùng dữ liệu trung gian). Cần chỉ ra: (1) các feature ở checkout, (2) các feature hậu giao không hợp lệ, (3) sự khác biệt giữa feature for stats và feature for ML, (4) điều kiện parity thực nghiệm. Nếu không tái dựng A_core bằng Spark, mô tả thành hai nhánh có chung nguồn, không gọi là ML pipeline do PySpark tạo feature.

## 3.7. Phương pháp huấn luyện và đánh giá mô hình

### 3.7.1. Chia tập theo thời gian và mức độc lập của tập kiểm tra
### 3.7.2. Tiền xử lý trên train và điều kiện so sánh công bằng
### 3.7.3. Cấu hình XGBoost và ba mô hình đối chứng
### 3.7.4. Hiệu chỉnh xác suất, ngưỡng dự báo và ngân sách top-K
### 3.7.5. Xuất dự báo, giải thích SHAP và metadata thực nghiệm

> **Hình 3.6 — Quy trình đánh giá học máy (bắt buộc).** Train → val_tune → val_calibrate → temporal test; kiểm tra H/maturity, preprocessing fit train-only, các model cùng cohort, prediction và CI; chỉ ghi `partially_exposed` đúng trạng thái hiện có.

## 3.8. Phương pháp phân tích thống kê bằng R

### 3.8.1. Tạo tập dữ liệu và xác định mẫu số thống kê
### 3.8.2. Thống kê mô tả, kiểm định liên hệ và hồi quy logistic
### 3.8.3. Effect size, bootstrap, khoảng tin cậy và phạm vi diễn giải

## 3.9. Thiết kế thực nghiệm hiệu năng xử lý dữ liệu

### 3.9.1. So sánh cùng tác vụ giữa PySpark và pandas
### 3.9.2. So sánh MapReduce tuần tự, multiprocessing, RDD và DataFrame
### 3.9.3. Cấu hình benchmark, parity, số lần chạy và giới hạn môi trường
### 3.9.4. Ranh giới giữa xử lý batch Spark và sự kiện e-commerce qua Kafka

*Không gộp event-driven Kafka với batch Spark: mô tả đúng nhiệm vụ, dữ liệu và artifact của từng luồng.*

> **Hình bổ trợ PL-G3 — Luồng thực thi MapReduce/benchmark.** Mô tả Map → Shuffle → Reduce, các engine triển khai và điểm so sánh kết quả; giữ lại nếu giúp minh họa một quy trình chưa được thể hiện ở hình chính.

## 3.10. Giao diện minh họa và truy xuất kết quả

### 3.10.1. Tra cứu dữ liệu và kết quả thống kê
### 3.10.2. Hiển thị điểm rủi ro và giải thích mô hình trên dữ liệu nghiên cứu
### 3.10.3. Kiểm soát phiên bản, phân quyền và trạng thái thiếu kết quả
### 3.10.4. Checkout sandbox, Redis lease, Outbox/Kafka và AI shadow scoring

*Mô tả Redis `SET NX PX` như lease ngắn hạn để giảm tranh chấp checkout; nêu token giải phóng, MongoDB uniqueness/idempotency làm lớp bảo vệ và fallback khi Redis lỗi. Không gọi đây là cơ chế lock HA/consensus.*

> **Hình 3.7 — Sequence Diagram truy xuất prediction và SHAP (lõi).** Research UI → API → kiểm tra quyền, source/model metadata → prediction/SHAP cùng bundle → response; có các nhánh mismatch, thiếu bundle và quyền không đủ. Đây là **tra cứu kết quả nghiên cứu hồi cứu**, không phải chứng minh online model quality.

> **Hình 3.8 — Sequence Diagram giao dịch sandbox và AI shadow scoring (lõi).** Customer UI → Checkout API → Order/Outbox → `OrderPlaced` → Risk Scoring Worker → feature contract/OOD check → risk assessment → Admin Risk Queue. Nêu nhánh scoring thành công / unavailable, checkout không phụ thuộc sự sẵn sàng của AI, payment chỉ mock/sandbox, score là `EXPERIMENTAL`. Không minh họa như giao dịch hoặc chất lượng mô hình đã nghiệm thu production.

> **Hình bổ trợ PL-G4 — Provenance của artifact.** CSV/digest → data run → cohort/split → model_id/bundle → prediction/metric → API/UI. Phân biệt lineage `f356…` và `ca33…`; chuyển khỏi 8 hình lõi để nhường chỗ cho luồng website sandbox.

**Lưu ý phạm vi:** Website chỉ minh họa quy trình sử dụng kết quả, không phải trọng tâm học phần. Thư mục mã nguồn, môi trường `local[*]`, tham số, manifest, câu lệnh chạy và regression tests nằm trong Phụ lục E/F; §4.10 dẫn một ví dụ kỹ thuật có artifact.

---

# CHƯƠNG 4. THỰC NGHIỆM VÀ ĐÁNH GIÁ KẾT QUẢ

*Đây là chương trọng tâm. Mỗi mục thực nghiệm có cùng cấu trúc: mục tiêu → dữ liệu/cấu hình → phép đo → kết quả → nhận xét → giới hạn. Không để bảng chỉ số mà không có mẫu số hoặc nguồn artifact.*

## 4.1. Môi trường và giao thức thực nghiệm

### 4.1.1. Cấu hình phần cứng, phần mềm và phiên bản thư viện
### 4.1.2. Nguồn dữ liệu, định danh run và số mẫu theo cohort
### 4.1.3. Chia tập thời gian, trạng thái protocol và mức độc lập test

**Bảng bắt buộc:** Source run/manifest (phân biệt L1 `f356…` và L2 `ca33…`), H=60 nếu đúng run, số đơn ứng viên/matured/S_A, prevalence, nguồn artifact, trạng thái `RETROSPECTIVE`, `draft`, `partially_exposed`.

## 4.2. Đánh giá lưu trữ và truy vấn MongoDB

### 4.2.1. Quy mô collection và truy vấn minh họa
### 4.2.2. Kiểm tra chỉ mục, khóa và tính nhất quán dữ liệu
### 4.2.3. Đối chiếu truy vấn có/không có chỉ mục (khi có benchmark đủ điều kiện)

## 4.3. Đánh giá làm sạch và biến đổi bằng PySpark

### 4.3.1. So sánh chất lượng dữ liệu trước/sau repair
### 4.3.2. Kết quả Q1–Q7 và parity với phép tính đối chiếu
### 4.3.3. Đối soát A_core giữa PySpark và đầu vào ML (khi có artifact)
### 4.3.4. Tính đúng đắn của JOIN và tính toàn vẹn dữ liệu dẫn xuất

**Điều kiện cho 4.3.3:** Chỉ gọi `A_core_Spark_ML_PARITY_PASS` nếu đã chạy đối soát từ cùng nguồn/cohort với `order_id`, feature values, schema, missingness, as-of và log/hash. Nếu chưa chạy, ghi `NOT_VERIFIED` và chỉ công bố cùng nguồn root. Không coi phương án kiểm tra parity như bằng chứng đã hoàn thành.

**Đối chiếu 'có/không pipeline':** §4.3.1 so trước/sau repair theo số lỗi/cardinality và giữ nhãn; §4.3.2 so cùng kết quả trên Spark/pandas; §4.3.4 kiểm tra JOIN trực tiếp có nguy cơ nhân dòng so với aggregate-before-JOIN. Không cần chạy JOIN sai để tạo biểu đồ đẹp; một test counterexample kiểm soát được là đủ minh họa. Không lấy AP của E2 làm chỉ số duy nhất để đánh giá giá trị sửa dữ liệu.

## 4.4. Kết quả phân tích thống kê bằng R

### 4.4.1. Phân phối nhãn và các đặc trưng của đơn hàng
### 4.4.2. Kết quả các kiểm định và effect size
### 4.4.3. Hồi quy logistic, odds ratio và khoảng tin cậy

## 4.5. Đánh giá XGBoost và các mô hình đối chứng

### 4.5.1. Dữ liệu dùng chung, phương pháp tune và mô hình baseline hằng
### 4.5.2. So sánh Logistic Regression, Random Forest, Spark GBT và XGBoost
### 4.5.3. Average Precision, ROC-AUC, top-K, Brier raw và Brier calibrated
### 4.5.4. Paired cluster bootstrap cho ΔAP, DeLong cho ROC-AUC và giới hạn suy luận
### 4.5.5. Phân tích sai số dự báo khi có artifact đủ điều kiện

**Bằng chứng baseline hiện có:** Báo cáo canonical [Baseline_Comparison_V6_Final.md](Baseline_Comparison_V6_Final.md) đã có paired cluster-bootstrap trên cùng S_A/test cho ba so sánh: XGB−LR `+0,007893`, CI 95% `[−0,002858; +0,018314]`; XGB−RF `−0,002251`, CI `[−0,008565; +0,004362]`; XGB−Spark GBT `+0,008896`, CI `[+0,000920; +0,016883]`. Đây là kết quả hồi cứu, test `partially_exposed`; không tune lại từ test. Hai CI đầu chứa 0; với Spark GBT chỉ mô tả chênh lệch có điều kiện, không biến thành tuyên bố xác nhận do protocol còn `draft` và có nhiều so sánh.

**Bảng bắt buộc:** Cùng S_A/test, `n`/positive, AP, ROC-AUC, Precision@5%, Recall@5%, Brier raw và calibrated; thêm ΔAP/CI cho **cả ba baseline học máy** LR, RF và Spark GBT. Baseline constant được trình bày riêng vì không tạo thứ hạng có ý nghĩa. Ghi paired cluster-bootstrap cho AP và nêu DeLong ROC-AUC chưa cluster-adjusted; CI AP hiện chưa điều chỉnh multiple comparisons. Nếu CI chứa 0, viết “chưa đủ bằng chứng khẳng định khác biệt”, không khẳng định mô hình nào tốt hơn có ý nghĩa thống kê.

## 4.6. So sánh với các nghiên cứu cùng chủ đề

### 4.6.1. Đối chiếu phương pháp với nghiên cứu gần nhất
### 4.6.2. So sánh các thiết lập có khác biệt về nhãn, feature và thời điểm dự báo
### 4.6.3. Bảng metric công bố, tính tương thích của độ đo và giới hạn đối chiếu

**Bảng bắt buộc:** Có **năm công trình cùng chủ đề rộng về review/hài lòng** (P1/P2/P6/P3/P7) và một nguồn phương pháp temporal riêng (P4). Trình bày riêng cột `CÓ THỂ SO METRIC TRỰC TIẾP?` theo tiêu chí dataset, nhãn, thời điểm feature, cohort/split, công thức đo và mẫu số. P1 ưu tiên đối chiếu; P2/P6 đối chiếu gần nhưng khác feature/timing; P3/P7 dùng theo phạm vi dữ liệu và nhãn thực sự có trong bài; P4 chỉ hỗ trợ thảo luận temporal. Chỉ chép metric từ nguồn đã kiểm chứng và ghi rõ PR-AUC có cùng định nghĩa AP hay không. Không tuyên bố V6 thắng/thua công trình khác khi khác test/split/nhãn.

## 4.7. Đánh giá ảnh hưởng của dữ liệu và đặc trưng

### 4.7.1. Ảnh hưởng của Raw, R1 và R1+R2 đến mô hình (E2)
### 4.7.2. Phân tích loại bỏ nhóm đặc trưng và SHAP (E3/E11)
### 4.7.3. So sánh A_core và A_extended (E14)

## 4.8. Ảnh hưởng của phương pháp chia tập và cửa sổ quan sát

### 4.8.1. Đối chiếu random split và temporal split (E5)
### 4.8.2. Độ nhạy theo H và chính sách chọn review (E15)

**Lưu ý:** Chênh AP random/temporal có overlap và không được gọi thuần túy là temporal decay. Cần ghi coverage/denominator/censoring.

## 4.9. Đánh giá hiệu năng xử lý dữ liệu

### 4.9.1. So sánh PySpark và pandas trên tác vụ tương đương (E10)
### 4.9.2. So sánh các hiện thực MapReduce J1–J4 (E12)
### 4.9.3. Phân tích overhead, tài nguyên và giới hạn môi trường local

**Điều kiện so sánh:** Cùng tác vụ, dữ liệu/đầu ra tương đương, parity được xác nhận ở scale thực đo, warm-up và số lần đo được công bố. Spark chậm hơn pandas ở một host là kết quả hợp lệ; không khẳng định scale-out. Các scale ×k tổng hợp không thay thế đánh giá trên cluster.

## 4.10. Kết quả kiểm thử, triển khai container và giao diện minh họa

### 4.10.1. Kiểm thử dữ liệu, API và truy vấn thống kê
### 4.10.2. Kiểm tra tính nhất quán prediction–SHAP và version
### 4.10.3. Giao diện nghiên cứu và luồng Commerce sandbox minh họa
### 4.10.4. Docker Compose health checks, service integration và Redis cache E13

**Nguyên tắc:** API/runtime PASS khác với browser UI acceptance. Một screenshot từ run khác không thay thế log/screenshot của run đang báo cáo. Docker Compose PASS chỉ xác nhận stack demo đã khởi động/health theo điều kiện đo; không chứng minh HA hay scale-out. Báo E13 cache theo từng lượt, không gọi là SLO. Website sandbox chỉ minh họa ứng dụng, không cần nghiệm thu thanh toán thật. Tách E16/T42 (giao dịch E2E) với E17/T43 (đường risk assessment kỹ thuật); không dùng fixture làm AP online.

## 4.11. Thảo luận kết quả và những giới hạn

### 4.11.1. Tổng hợp kết quả theo mục tiêu nghiên cứu và triển khai
### 4.11.2. Diễn giải sự khác biệt giữa các phương pháp thực nghiệm
### 4.11.3. Giới hạn dữ liệu, sai lệch chọn mẫu và tính độc lập của đánh giá

**Không đặt ma trận đầy đủ RQ/H tại 4.11.** Mục này chỉ thảo luận nguyên nhân/ý nghĩa của các kết quả. Ma trận kết luận được giữ duy nhất ở Chương 5.

---

# CHƯƠNG 5. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

## 5.1. Tổng kết kết quả đạt được

### 5.1.1. Kết quả lưu trữ và xử lý dữ liệu Big Data
### 5.1.2. Kết quả phân tích thống kê và so sánh học máy
### 5.1.3. Kết quả hệ thống minh họa và khả năng tái lập
### 5.1.4. Trả lời các câu hỏi và giả thuyết nghiên cứu

**Bảng duy nhất tại 5.1.4:** RQ/H → kết quả chính → `conclusion_status` → vị trí bằng chứng (chương/mục, run/manifest) → `evidence_context`. Dùng trạng thái kết luận như `ANSWERED_WITH_LIMITS` (RQ), `SUPPORTED`, `NOT_CONFIRMED`, `NOT_EVALUATED` hoặc `NOT_ADJUDICATED` (H); tách khỏi bối cảnh như `RETROSPECTIVE`, `DEVELOPMENT_ONLY`, `FIXTURE`, `partially_exposed` và protocol `draft`. Không dùng `RETROSPECTIVE` thay cho kết luận. “Chưa đủ bằng chứng” không đồng nghĩa “đã bác bỏ”.

## 5.2. Ưu điểm và hạn chế của giải pháp

### 5.2.1. Ưu điểm về tổ chức xử lý dữ liệu và kiểm chứng kết quả
### 5.2.2. Hạn chế về nhãn, thời gian, mô hình và môi trường thử nghiệm

*Nêu rõ giới hạn triển khai: Docker Compose chạy trên một host; Kafka demo một broker/replication factor 1; Redis instance đơn. Không có bằng chứng HA, cluster scale-out hoặc năng lực production.*

## 5.3. Khó khăn và bài học trong quá trình thực hiện

## 5.4. Hướng nghiên cứu và phát triển tiếp theo

### 5.4.1. Hoàn thiện đánh giá độc lập trên dữ liệu mới khi có điều kiện
### 5.4.2. Mở rộng phương pháp, dữ liệu và hạ tầng xử lý

---

# TÀI LIỆU THAM KHẢO

*Áp dụng thống nhất một chuẩn trích dẫn (IEEE/APA theo quy định lớp). Không mặc định những bài dưới đây cùng dataset, cùng nhãn hoặc có kết quả so sánh trực tiếp. Khi soạn bản cuối, đối chiếu lại chính văn và DOI trước khi trích số.*

| Mã kế thừa | Công trình | Mục đích đưa vào tổng quan | DOI |
|---|---|---|---|
| P1 | Madane & Azeroual (2026), *Value, Risk, and Recoverability* | Bài gần nhất: Olist, low review, at-order/fulfillment | https://doi.org/10.3390/digital6030057 |
| P2 | Orman (2026), *Hybrid deep learning for e-commerce customer satisfaction classification* | Olist, bài toán phân loại review thấp, khác thiết lập thời điểm | https://doi.org/10.1016/j.array.2026.101153 |
| P6 | Leite và cộng sự (2024), *Uso de Machine Learning para entendimento das relações de consumo ... do Olist* | Olist, review score, Random Forest, có tín hiệu hậu nghiệm | https://doi.org/10.3895/rts.v20n60.16920 |
| P3 | Xu (2026), *An ensemble multi-modal cross-attention model for e-commerce customer satisfaction prediction* | Dự báo hài lòng trên Olist bằng mô hình đa phương thức; khác feature/mốc | https://doi.org/10.1007/s44163-026-02317-6 |
| P7 | Zaghloul, Barakat & Rezk (2024), *Predicting E-commerce customer satisfaction: Traditional machine learning vs. deep learning approaches* | Review 1–2 vs 3–5, nhiều baseline, bộ dữ liệu nhà bán lẻ hơn 100k đơn; **chưa xác nhận dùng Olist** | https://doi.org/10.1016/j.jretconser.2024.103865 |
| P4 | Lan & Wang (2026), *When do e-commerce prediction models fail over time?* | Độ ổn định theo thời gian; Olist target giao trễ, không phải low rating | https://doi.org/10.1038/s41598-026-80365-9 |

---

# PHỤ LỤC ĐỀ XUẤT

- **Phụ lục A.** Từ điển dữ liệu, PK/FK, ánh xạ schema và quy tắc JOIN.
- **Phụ lục B.** Các truy vấn MongoDB, PySpark Q1–Q7 và đặc tả J1–J4.
- **Phụ lục C.** Protocol/cohort/split manifest, điều kiện H và chính sách nhãn.
- **Phụ lục D.** Bảng metric chi tiết, CI, kiểm định và đầu ra R.
- **Phụ lục E.** Cấu trúc repository, môi trường, lệnh chạy/tái lập, Docker Compose profiles, health checks, volume và biến môi trường (không đưa secret vào báo cáo).
- **Phụ lục F.** Repair log, QA, trạng thái kiểm thử và audit test exposure.
- **Phụ lục G.** Các sơ đồ hỗ trợ và hình minh họa UI/fixture.
- **Phụ lục H.** Danh mục experiment/run ID, artifact, source lineage và trạng thái bằng chứng.

---

# DANH MỤC SƠ ĐỒ ĐỀ XUẤT

**Nguyên tắc:** 8 hình lõi đặt trong Chương 3 (đã đổi Hình 3.8 sang website sandbox–AI) và tối đa 4 hình bổ trợ khi cần. Không vẽ hai hình cùng chỉ ra một bộ thành phần và một luồng giống hệt nhau. Mỗi hình phải có: *mục đích, đầu vào, xử lý, đầu ra, điều kiện đúng và đường dẫn artifact/code tương ứng* (nếu đã có).

| Mã | Mục | Tên sơ đồ | Trọng tâm cần thể hiện | Mức |
|---|---|---|---|---|
| **3.1** | 3.2 | ERD Olist | 9 CSV, khóa, quan hệ 1–N, nguy cơ JOIN nhân dòng | **Lõi** |
| **3.2** | 3.3 | Kiến trúc Docker Compose và hai nhánh Big Data/ML | Ranh giới service/container; MongoDB, Redis, Kafka; source root, read models, cohort/A_core/model và nhãn trạng thái | **Lõi** |
| **3.3** | 3.5 | Luồng sửa dữ liệu và JOIN an toàn | Aggregate trước JOIN, checkpoint cardinality/parity, đầu ra | **Lõi** |
| **3.4** | 3.6 | Timeline sự kiện và feature availability | Purchase/delivery/review, H, as-of, feature cho phép | **Lõi** |
| **3.5** | 3.6 | Flowchart lựa chọn cohort | n candidate/matured/S_A/S_B, phân nhánh missing/review/delivery | **Lõi** |
| **3.6** | 3.7 | Quy trình huấn luyện và kiểm tra | Train/tune/calibrate/test, 3 baseline, XGBoost, metric/CI | **Lõi** |
| **3.7** | 3.10 | Sequence truy xuất score/SHAP | UI–API–metadata–score/SHAP, lỗi/mismatch/version | **Lõi** |
| **3.8** | 3.10 | Sequence website sandbox → AI scoring | Checkout/OrderPlaced → scoring worker → assessment → Admin, AI fail-open, technical fixture | **Lõi** |
| PL-G1 | 3.4/PL-G | Activity ingest và kiểm tra nguồn | Import/schema audit/reject/retry | Bổ trợ |
| PL-G2 | 3.6/PL-G | So sánh A_core PySpark với đầu vào ML | Feature contract, vector/hash parity, nhánh not-verified | Bổ trợ ưu tiên cao |
| PL-G3 | 3.9/PL-G | MapReduce/benchmark flow | Map–Shuffle–Reduce, engine J1–J4, output parity | Bổ trợ |
| PL-G4 | 3.10/PL-G | Chuỗi truy vết thực nghiệm | CSV/digest → cohort/split → bundle → prediction/metric → API/UI; source run không nhập nhằng | Bổ trợ |

**Quy tắc rút gọn:** Không thêm DFD Level 1 nếu trùng kiến trúc hai nhánh ở Hình 3.2. Nếu PL-G2 có artifact parity thực nghiệm và giảng viên ưu tiên pipeline ML, có thể nâng PL-G2 lên phần thân thay một hình ít cần thiết, nhưng vẫn giữ luồng sandbox–AI nếu cần demo website. Sơ đồ triển khai local một host mô tả ngắn bằng văn bản/phụ lục, không nhất thiết là hình thứ 13.

---

# MA TRẬN ÁNH XẠ YÊU CẦU GIẢNG VIÊN

| Yêu cầu | Cơ sở lý thuyết | Thiết kế | Kết quả/điều kiện nghiệm thu |
|---|---|---|---|
| **So sánh 2–3 baseline** | 2.6–2.7 | 3.7 | **4.5:** XGBoost + LR/RF/GBT trên cùng S_A/test; AP/AUC/top-K/Brier; ΔAP và CI cho cả ba baseline từ báo cáo canonical |
| **So sánh ≥5 công trình liên quan** | 2.8–2.9 | 3.6–3.7 | **4.6:** năm công trình review/hài lòng và P4 là nguồn temporal-method riêng; bảng paper–đồ án, nguồn metric và điều kiện so sánh; không xếp hạng sai giao thức |
| **Triển khai nội dung Big Data** | 2.2–2.5 | 3.2–3.6, 3.8–3.10 | **4.2–4.4, 4.7, 4.9–4.10:** MongoDB/repair, Spark Q1–Q7 parity, R effect size/CI, MapReduce J1–J4; so có/không pipeline, benchmark và demo có log |

---

# CHECKLIST DUYỆT CẤU TRÚC V7

- [ ] Giữ **đúng 5 chương** và Chương 1 khoảng 3–4 trang, chỉ có 5 mục lớn.
- [ ] Chương 2 phân nhóm P1/P2/P6 (Olist review), P3/P7 (hài lòng) và P4 (temporal khác target).
- [ ] Mục 4.2/4.3/4.7/4.9 có ít nhất một bảng so sánh có/không áp dụng pipeline hoặc các cấu hình tương đương có kiểm soát.
- [ ] Mục 3.10.4 và Hình 3.8 phản ánh sandbox OrderPlaced → AI shadow → Admin, phân biệt technical fixture/online quality.
- [ ] Có **5 công trình cùng chủ đề rộng về review/hài lòng** (P1/P2/P6/P3/P7), phân nhóm tương đồng; P4 chỉ là nguồn phương pháp temporal và không được tính vào năm bài.
- [ ] Chương 3 có thiết kế hai nhánh dữ liệu, ranh giới microservice/API/Kafka và deployment Docker Compose một host; làm rõ temporal leakage.
- [ ] Chương 3 phân biệt Redis cache với Redis checkout lease; Chương 4 dẫn evidence E13 và giới hạn benchmark local.
- [ ] Mục **3.6.5** định nghĩa hợp đồng kiểm chứng A_core; không gắn PASS trước khi có số đo.
- [ ] Chương 4 có so sánh XGBoost với LR/RF/Spark GBT; dùng paired ΔAP/CI V5 nêu cho cả ba baseline **sau khi kiểm tra canonical report và prediction artifacts**; không ghi XGB–RF là chưa có số liệu.
- [ ] Chương 4 có bảng đối chiếu paper và giải thích giới hạn so sánh trực tiếp.
- [ ] Có kết quả MongoDB–PySpark–R–MapReduce, parity, thời gian, cấu hình, log minh chứng.
- [ ] **8 sơ đồ lõi** có mục đích riêng, bao gồm sequence website sandbox–AI; không vẽ lại luồng trùng nhau.
- [ ] Không lặp toàn bộ ma trận RQ/H tại Chương 4 và Chương 5.
- [ ] Tên các đề mục ngắn gọn, trung tính, nhất quán và không chứa nhận xét về kết quả chưa đo.
- [ ] Bản nộp cuối ghi rõ kết quả `RETROSPECTIVE`, protocol `draft`, test `partially_exposed` và source lineage theo run.

---

# HƯỚNG DẪN VIẾT BẢN BÁO CÁO TỪ CẤU TRÚC V7

1. **Chương 1:** Khoảng 3–4 trang, giới thiệu vấn đề và mục tiêu; không lấn sang chương thực nghiệm.
2. **Chương 2:** Lý thuyết chỉ đủ để hiểu thuật toán/công nghệ đã sử dụng; các nghiên cứu liên quan phải có citation đầy đủ và phân biệt trực tiếp/gián tiếp.
3. **Chương 3:** Với mỗi mục, trình bày đầu vào, quy trình xử lý, đầu ra và điều kiện kiểm chứng; chú thích rõ bước đã triển khai hay chỉ thiết kế.
4. **Chương 4:** Mỗi bảng phải có `n`, mẫu số, data/run lineage, model/feature version, cách tính độ đo và trạng thái test. Không chép metric legacy sang run mới.
5. **Chương 5:** Chỉ kết luận những gì Chương 4 có bằng chứng; nếu không tìm được sự khác biệt có ý nghĩa, ghi nhận kết quả trung tính.
6. **Phụ lục:** Chứa truy vấn, script, log, manifest, ảnh demo và các hình phụ trợ thay vì nhồi vào thân bài.

**Tiêu chí hoàn thành ba yêu cầu trước khi viết kết luận:**

1. **Baseline:** 3 baseline trên cùng `S_A`/test, cùng định nghĩa positive; bảng `n`, AP/AUC/top-K/Brier và paired ΔAP/CI, gắn source/model lineage.
2. **Nghiên cứu liên quan:** 5 nghiên cứu review/hài lòng có nguồn gốc (P1/P2/P6/P3/P7), thêm P4 tham khảo temporal; ma trận phương pháp §2.9 và bảng metric có ghi khả năng so sánh §4.6.
3. **Big Data:** minh chứng MongoDB, PySpark Q1–Q7, R, MapReduce, benchmark và các so sánh có/không áp dụng xử lý; màn hình minh họa có bằng chứng chạy; phần Spark→ML chỉ gọi parity khi có run riêng.

**Trạng thái tài liệu:** `DRAFT_STRUCTURE_V7` — khung báo cáo cập nhật; chưa phải nghiệm thu thực nghiệm hoặc bản thảo nội dung.
