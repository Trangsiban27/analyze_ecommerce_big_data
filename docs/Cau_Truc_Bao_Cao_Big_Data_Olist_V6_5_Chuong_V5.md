# KHUNG CẤU TRÚC BÁO CÁO ĐỒ ÁN CUỐI KỲ BIG DATA — OLIST V6 (PHIÊN BẢN CẤU TRÚC V5)

**Tên đề tài đề xuất:** Thiết kế pipeline Big Data và đánh giá hồi cứu mô hình XGBoost dự báo nguy cơ khách hàng đánh giá thấp từ đặc trưng tại thời điểm đặt hàng trên dữ liệu Olist.

**Phần minh họa:** Website thương mại điện tử/prototype tra cứu dữ liệu và hiển thị kết quả phân tích; không đặt mục tiêu vận hành thương mại thực tế.

| Thuộc tính | Nội dung |
|---|---|
| Phiên bản cấu trúc | **V5.0** (điều chỉnh từ khung V4, không phải phiên bản mô hình V6.0) |
| Ngày cập nhật | 20/12/2026 |
| Đối tượng | Báo cáo cuối kỳ học phần Big Data, trình độ thạc sĩ |
| Bố cục | **5 chương** theo ghi chú của giảng viên |
| Trọng tâm nghiệm thu | (1) XGBoost so với 2–3 baseline; (2) so với ≥5 nghiên cứu liên quan; (3) MongoDB, PySpark, R, MapReduce và bằng chứng hệ thống |
| Phạm vi tài liệu | **Mục lục chi tiết, bố trí sơ đồ và hướng dẫn triển khai nội dung**; chưa phải báo cáo nghiên cứu hoàn chỉnh |
| Nguồn kế thừa | Khung V4 do chủ đề tài cung cấp; `BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md`, checklist và ghi chú giảng viên |
| Giới hạn hiện hành | Kết quả học máy hồi cứu; protocol `draft`, test `partially_exposed`, E19 `NOT_EVALUABLE_YET`, T41 `BLOCKED_REFERENCE`. Phân biệt source run khác nhau, không suy diễn tính độc lập hoặc chất lượng dự báo online. |

> **Quy tắc tổ chức:** Chương 1 nêu *vì sao làm*; Chương 2 nêu *cơ sở và nghiên cứu trước*; Chương 3 nêu *thiết kế và phương pháp*; Chương 4 nêu *kết quả đo được*; Chương 5 nêu *kết luận được phép rút ra*. Chương 3 **không** trình bày như danh sách các module phần mềm. Ma trận trả lời RQ/H đầy đủ chỉ xuất hiện **một lần tại Chương 5**.

## 0. NHỮNG ĐIỀU CHỈNH CHÍNH TỪ V4 SANG V5

| Vấn đề trong V4 | Quyết định V5 | Cách kiểm tra khi duyệt |
|---|---|---|
| Tên đề tài có thể bị hiểu là dự báo online | Đưa “đánh giá hồi cứu” và “đặc trưng tại thời điểm đặt hàng” vào tên đề tài và mục 1.1.2 | Không mô tả chất lượng trên đơn hàng mới hoặc prospective validation |
| Mục baseline ghi XGB–RF chưa có bằng chứng | Ghi đúng trạng thái: paired ΔAP/CI đã có cho LR, RF và Spark GBT; dẫn báo cáo canonical | Không tạo lại hoặc tune từ test; diễn giải theo CI và caveat retrospective |
| RQ/H trộn trạng thái kết luận với trạng thái thiết kế | Tách `conclusion_status` khỏi `evidence_context` trong bảng 5.1.4 | `RETROSPECTIVE`/`PARTIALLY_EXPOSED` không dùng thay cho supported/not confirmed |
| Đếm P4 là một trong ≥5 nghiên cứu cùng chủ đề có thể gây tranh luận | Đếm P1/P2/P6/P3/P7 là nhóm nghiên cứu rộng về review/hài lòng; P4 được ghi riêng là nguồn phương pháp temporal | Bảng 2.9/4.6 không gọi P4 là cùng target low-rating |
| Chi tiết evidence cần trỏ đúng nguồn hiện hành | Dùng `Baseline_Comparison_V6_Final.md` làm nguồn canonical cho bảng baseline | Không sao chép CI cũ từ artifact khác cohort hoặc lineage |
| Tên đề mục dài và chứa nhận xét trong tiêu đề | Chuẩn hóa tiêu đề ngắn, trung tính, nhất quán tiếng Việt | Chi tiết feature/time/caveat đặt ở phần nội dung, không nhồi vào mục lục |
| Lặp ma trận RQ/H ở Chương 4 và 5 | Chương 4 thảo luận ý nghĩa/giới hạn; bảng RQ/H duy nhất tại 5.1 | Không chép lại cùng bảng ở hai chương |
| Quá nhiều sơ đồ bắt buộc | Chọn **8 hình lõi** trong nội dung chính và **4 hình bổ trợ** tùy dung lượng | Mỗi hình trả lời một câu hỏi thiết kế khác nhau; không vẽ cho đủ số lượng |
| Nội dung tái lập bị tách thành mục lớn ở Chương 3 | Chuyển cấu hình/lệnh chạy/manifest chi tiết xuống Phụ lục | Chương 3 còn **10 mục cấp 1**, bớt dàn trải |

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

*Dung lượng mục tiêu: khoảng 3–4 trang theo ghi chú giảng viên. Trình bày vấn đề, mục tiêu và cách tiếp cận; không tóm tắt toàn bộ bảng kết quả.*

## 1.1. Bối cảnh và vấn đề nghiên cứu

### 1.1.1. Dữ liệu thương mại điện tử và giá trị của đánh giá khách hàng
### 1.1.2. Bài toán hồi cứu dự báo đánh giá thấp từ thông tin tại thời điểm đặt hàng

## 1.2. Mục tiêu và nhiệm vụ của đề tài

### 1.2.1. Mục tiêu lưu trữ, xử lý và phân tích dữ liệu Big Data
### 1.2.2. Mục tiêu dự báo và so sánh các mô hình học máy
### 1.2.3. Nhiệm vụ xây dựng hệ thống minh họa và bằng chứng thực nghiệm

## 1.3. Đối tượng và phạm vi nghiên cứu

### 1.3.1. Bộ dữ liệu Olist và đơn vị phân tích theo đơn hàng
### 1.3.2. Thời điểm dự báo, nhãn quan sát và quần thể đánh giá
### 1.3.3. Giới hạn môi trường thực nghiệm và phạm vi prototype

## 1.4. Phương pháp nghiên cứu

### 1.4.1. Phương pháp lưu trữ và xử lý dữ liệu bằng MongoDB, PySpark
### 1.4.2. Phương pháp phân tích thống kê bằng R
### 1.4.3. Phương pháp huấn luyện, so sánh mô hình và kiểm định kết quả

## 1.5. Đóng góp của đề tài và bố cục báo cáo

### 1.5.1. Đóng góp về xử lý dữ liệu, thực nghiệm và khả năng tái lập
### 1.5.2. Bố cục năm chương

**Lưu ý:** Không sử dụng cụm “mô hình đã dự báo chính xác cho mọi đơn mới”; các feature at-order được tái dựng và đánh giá hồi cứu trên snapshot Olist.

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

### 2.8.1. Madane và Azeroual (2026): Dự báo ưu tiên xử lý rủi ro trên Olist
### 2.8.2. Orman (2026): Phân loại mức độ hài lòng trong thương mại điện tử
### 2.8.3. Leite và cộng sự (2024): Phân tích điểm đánh giá trên Olist bằng học máy
### 2.8.4. Xu (2026): Dự báo hài lòng bằng mô hình đa phương thức
### 2.8.5. Zaghloul và cộng sự (2024): So sánh học máy truyền thống và học sâu
### 2.8.6. Lan và Wang (2026): Độ tin cậy dự báo theo thời gian

**Quy tắc phân nhóm trong nội dung:** P1 là đối chiếu gần nhất; P2 và P6 gần về dữ liệu/nhãn nhưng khác thời điểm hoặc biến sử dụng; P3/P7 liên quan rộng đến dự báo hài lòng; P4 là nguồn phương pháp temporal có target Olist giao trễ. P3 dùng ngưỡng hài lòng từ 4 sao trở lên, không cùng nhãn low-rating 1–2 sao của V6. Có thể trình bày P1/P2/P6/P3/P7 là năm công trình cùng chủ đề rộng về review/hài lòng, nhưng phải nêu khác biệt target, feature và dataset; **không** nói cả năm là cùng bài toán low-rating ở checkout. P4 không tính vào nhóm năm bài này. Với P7 **không xác nhận sử dụng Olist** khi nguồn chưa chứng minh. Trích dẫn bản gốc và kiểm tra DOI trước khi viết chính thức.

## 2.9. Tổng hợp nghiên cứu và xác định vấn đề còn mở

### 2.9.1. Đối chiếu bộ dữ liệu, nhãn, đặc trưng, thuật toán và cách chia tập
### 2.9.2. Những giới hạn của các phương pháp liên quan đến bài toán đề tài
### 2.9.3. Định vị giải pháp và giá trị đóng góp phù hợp phạm vi đồ án

**Bảng nên đặt tại 2.9:** Ma trận sáu công trình gồm năm bài về review/hài lòng (P1/P2/P6/P3/P7) và P4 về temporal reliability; ghi *đích dự báo, thời điểm có feature, dữ liệu, nhãn, mô hình, cách chia tập, độ đo và mức tương đồng*. **Không** ghi ai “thắng” ở đây; so sánh kết quả đo ở 4.6.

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

> **Hình 3.2 — Kiến trúc hệ thống và hai nhánh dữ liệu (bắt buộc).** Đường dữ liệu từ root Olist đến read model/API và đường từ cùng root Olist đến cohort/A_core/ML. Có ký hiệu phân biệt *đã đo*, *đã kiểm tra* và *bước cần đối soát*. Không thể hiện Spark feature hậu giao → ML tại checkout như một liên kết có thật.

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
### 3.6.5. Hợp đồng đặc trưng và đối soát giữa PySpark và đầu vào học máy

> **Hình 3.4 — Timeline sự kiện và tính sẵn có của đặc trưng (bắt buộc).** Purchase → giao hàng → phản hồi; mô tả H, `t_eval`, nhãn và feature được/không được sử dụng ở thời điểm dự báo.

> **Hình 3.5 — Quy trình hình thành cohort (bắt buộc).** Toàn bộ orders → đủ H → có bằng chứng giao/review trong H → S_A → S_B; nêu rõ right-censoring và các nhóm thiếu review/thời điểm giao.

> **Hình bổ trợ PL-G2 — Đối soát A_core: PySpark ↔ ML.** Thiết kế so sánh `order_id`, schema, feature values, missingness, thời điểm availability và hash. **Chưa được đánh dấu PASS chỉ vì đã vẽ sơ đồ.** Mục 4.3 chỉ ghi kết quả parity nếu có artifact đối soát thực tế.

**Phân biệt bắt buộc:** `source_root_same=true` (cùng chín CSV nguồn) **không có nghĩa** `feature_pipeline_same=true` (cùng dữ liệu trung gian). Các phép đo ở Chương 4 phải thể hiện sự khác biệt này.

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

> **Hình bổ trợ PL-G3 — Luồng thực thi MapReduce/benchmark.** Mô tả Map → Shuffle → Reduce, các engine triển khai và điểm so sánh kết quả; giữ lại nếu giúp minh họa một quy trình chưa được thể hiện ở hình chính.

## 3.10. Giao diện minh họa và truy xuất kết quả

### 3.10.1. Tra cứu dữ liệu và kết quả thống kê
### 3.10.2. Hiển thị điểm rủi ro và giải thích mô hình
### 3.10.3. Kiểm tra phiên bản kết quả, phân quyền và trạng thái lỗi

> **Hình 3.7 — Sequence Diagram truy xuất dự báo và SHAP (bắt buộc).** UI → API → model/source metadata → prediction → SHAP → response; có nhánh mismatch/không có bundle. Phân biệt dữ liệu hồi cứu với scoring kỹ thuật trên fixture.

> **Hình 3.8 — Truy vết một kết quả thực nghiệm (bắt buộc).** Snapshot hash → cohort/split manifest → run/model_id → prediction → metric → API/UI; không gộp các source run khác ID/digest thành một run duy nhất.

**Lưu ý tái lập:** Thư mục code, môi trường `local[*]`, tham số, manifest, câu lệnh chạy và kết quả regression test được mô tả ngắn ở Chương 4 và chuyển chi tiết sang Phụ lục E/F. Không cần mục 3.11 độc lập.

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

## 4.3. Đánh giá làm sạch và biến đổi bằng PySpark

### 4.3.1. Quy mô dữ liệu trước và sau repair
### 4.3.2. Kết quả Q1–Q7 và đối soát với phép tính độc lập
### 4.3.3. Kiểm tra lineage và tính nhất quán của đặc trưng phục vụ ML

**Điều kiện cho 4.3.3:** Chỉ gọi `A_core_Spark_ML_PARITY_PASS` nếu đã chạy đối soát cùng order/feature và lưu hash/log. Nếu chưa có, ghi chính xác là *chưa kiểm chứng đường feature Spark→ML*; có thể báo same source root nếu nguồn chứng minh.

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
### 4.6.3. Phân tích sự tương đồng, khác biệt và giới hạn so sánh kết quả

**Bảng bắt buộc:** Có **năm công trình cùng chủ đề rộng về review/hài lòng** (P1/P2/P6/P3/P7) và một nguồn phương pháp temporal riêng (P4). P1 ưu tiên đối chiếu; P2/P6 đối chiếu gần nhưng khác feature/timing; P3/P7 dùng theo phạm vi dữ liệu và nhãn thực sự có trong bài; P4 chỉ hỗ trợ thảo luận temporal. Chỉ chép metric từ nguồn đã kiểm chứng và ghi rõ PR-AUC có cùng định nghĩa AP hay không. Không tuyên bố V6 thắng/thua công trình khác khi khác test/split/nhãn.

## 4.7. Đánh giá ảnh hưởng của dữ liệu và đặc trưng

### 4.7.1. So sánh Raw, R1 và R1+R2 (E2)
### 4.7.2. Phân tích loại bỏ nhóm đặc trưng và SHAP (E3/E11)
### 4.7.3. So sánh A_core và A_extended (E14)

## 4.8. Ảnh hưởng của phương pháp chia tập và cửa sổ quan sát

### 4.8.1. Đối chiếu random split và temporal split (E5)
### 4.8.2. Độ nhạy theo H và chính sách chọn review (E15)

**Lưu ý:** Chênh AP random/temporal có overlap và không được gọi thuần túy là temporal decay. Cần ghi coverage/denominator/censoring.

## 4.9. Đánh giá hiệu năng xử lý dữ liệu

### 4.9.1. So sánh PySpark và pandas trên tác vụ tương đương (E10)
### 4.9.2. So sánh các hiện thực MapReduce J1–J4 (E12)
### 4.9.3. Phân tích chi phí tính toán và giới hạn môi trường local

## 4.10. Kết quả kiểm thử và giao diện minh họa

### 4.10.1. Kiểm thử dữ liệu, API và truy vấn thống kê
### 4.10.2. Kiểm tra tính nhất quán prediction–SHAP và version
### 4.10.3. Giao diện trình bày kết quả thực nghiệm

**Nguyên tắc:** API/runtime PASS khác với browser UI acceptance. Một screenshot từ run khác không thay thế log/screenshot của run đang báo cáo. Website sandbox chỉ minh họa ứng dụng, không cần nghiệm thu thanh toán thật.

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
| P7 | Zaghloul, Barakat & Rezk (2024), *Predicting E-commerce customer satisfaction: Traditional machine learning vs. deep learning approaches* | Cùng chủ đề hài lòng; chưa xác nhận sử dụng Olist | https://doi.org/10.1016/j.jretconser.2024.103865 |
| P4 | Lan & Wang (2026), *When do e-commerce prediction models fail over time?* | Độ ổn định theo thời gian; Olist target giao trễ, không phải low rating | https://doi.org/10.1038/s41598-026-80365-9 |

---

# PHỤ LỤC ĐỀ XUẤT

- **Phụ lục A.** Từ điển dữ liệu, PK/FK, ánh xạ schema và quy tắc JOIN.
- **Phụ lục B.** Các truy vấn MongoDB, PySpark Q1–Q7 và đặc tả J1–J4.
- **Phụ lục C.** Protocol/cohort/split manifest, điều kiện H và chính sách nhãn.
- **Phụ lục D.** Bảng metric chi tiết, CI, kiểm định và đầu ra R.
- **Phụ lục E.** Cấu trúc repository, môi trường, lệnh chạy và bước tái lập.
- **Phụ lục F.** Repair log, QA, trạng thái kiểm thử và audit test exposure.
- **Phụ lục G.** Các sơ đồ hỗ trợ và hình minh họa UI/fixture.
- **Phụ lục H.** Danh mục experiment/run ID, artifact, source lineage và trạng thái bằng chứng.

---

# DANH MỤC SƠ ĐỒ ĐỀ XUẤT

**Nguyên tắc:** 8 hình lõi đặt trong Chương 3 và tối đa 4 hình bổ trợ khi cần. Không vẽ hai hình cùng chỉ ra một bộ thành phần và một luồng giống hệt nhau. Mỗi hình phải có: *mục đích, đầu vào, xử lý, đầu ra, điều kiện đúng và đường dẫn artifact/code tương ứng* (nếu đã có).

| Mã | Mục | Tên sơ đồ | Trọng tâm cần thể hiện | Mức |
|---|---|---|---|---|
| **3.1** | 3.2 | ERD Olist | 9 CSV, khóa, quan hệ 1–N, nguy cơ JOIN nhân dòng | **Lõi** |
| **3.2** | 3.3 | Kiến trúc hai nhánh Big Data và ML | MongoDB/Spark/read models so với snapshot/cohort/A_core/model; source root và nhãn trạng thái | **Lõi** |
| **3.3** | 3.5 | Luồng sửa dữ liệu và JOIN an toàn | Aggregate trước JOIN, checkpoint cardinality/parity, đầu ra | **Lõi** |
| **3.4** | 3.6 | Timeline sự kiện và feature availability | Purchase/delivery/review, H, as-of, feature cho phép | **Lõi** |
| **3.5** | 3.6 | Flowchart lựa chọn cohort | n candidate/matured/S_A/S_B, phân nhánh missing/review/delivery | **Lõi** |
| **3.6** | 3.7 | Quy trình huấn luyện và kiểm tra | Train/tune/calibrate/test, 3 baseline, XGBoost, metric/CI | **Lõi** |
| **3.7** | 3.10 | Sequence truy xuất score/SHAP | UI–API–metadata–score/SHAP, lỗi/mismatch/version | **Lõi** |
| **3.8** | 3.10 | Sơ đồ truy vết thực nghiệm | CSV/digest → cohort/split → model_id → metric → UI | **Lõi** |
| PL-G1 | 3.4/PL-G | Activity ingest và kiểm tra nguồn | Import/schema audit/reject/retry | Bổ trợ |
| PL-G2 | 3.6/PL-G | So sánh A_core PySpark với đầu vào ML | Feature contract, vector/hash parity, nhánh not-verified | Bổ trợ ưu tiên cao |
| PL-G3 | 3.9/PL-G | MapReduce/benchmark flow | Map–Shuffle–Reduce, engine J1–J4, output parity | Bổ trợ |
| PL-G4 | 3.3/PL-G | Sơ đồ triển khai local | Một host, Spark local, MongoDB, API, artifacts | Bổ trợ |

**Quy tắc rút gọn:** Nếu 3.2 đã diễn đạt đủ sự biến đổi dữ liệu, không cần DFD Level 1 độc lập. Nếu PL-G2 sau này có artifact parity thực nghiệm, có thể nâng hình đó lên phần thân thay cho 3.8; điều chỉnh lại đánh số khi biên tập bản cuối.

---

# MA TRẬN ÁNH XẠ YÊU CẦU GIẢNG VIÊN

| Yêu cầu | Cơ sở lý thuyết | Thiết kế | Kết quả/điều kiện nghiệm thu |
|---|---|---|---|
| **So sánh 2–3 baseline** | 2.6–2.7 | 3.7 | **4.5:** XGBoost + LR/RF/GBT trên cùng S_A/test; AP/AUC/top-K/Brier; ΔAP và CI cho cả ba baseline từ báo cáo canonical |
| **So sánh ≥5 công trình liên quan** | 2.8–2.9 | 3.6–3.7 | **4.6:** năm công trình review/hài lòng và P4 là nguồn temporal-method riêng; bảng paper–đồ án, nguồn metric và điều kiện so sánh; không xếp hạng sai giao thức |
| **Triển khai nội dung Big Data** | 2.2–2.5 | 3.2–3.5, 3.8–3.10 | **4.2–4.4, 4.9–4.10:** MongoDB/repair, Spark Q1–Q7 parity, thống kê R, MapReduce J1–J4, benchmark và hệ thống minh họa |

---

# CHECKLIST DUYỆT CẤU TRÚC V5

- [ ] Giữ **đúng 5 chương** và giới hạn Chương 1 khoảng 3–4 trang.
- [ ] Có **5 công trình cùng chủ đề rộng về review/hài lòng** (P1/P2/P6/P3/P7), phân nhóm tương đồng; P4 chỉ là nguồn phương pháp temporal và không được tính vào năm bài.
- [ ] Chương 3 có thiết kế của cả hai nhánh dữ liệu và làm rõ ranh giới temporal leakage.
- [ ] Mục **3.6.5** định nghĩa hợp đồng kiểm chứng A_core; không gắn PASS trước khi có số đo.
- [ ] Chương 4 có so sánh XGBoost với LR/RF/Spark GBT; dùng paired ΔAP/CI hiện có cho cả ba baseline, không ghi XGB–RF là chưa có bằng chứng.
- [ ] Chương 4 có bảng đối chiếu paper và giải thích giới hạn so sánh trực tiếp.
- [ ] Có kết quả MongoDB–PySpark–R–MapReduce, parity, thời gian, cấu hình, log minh chứng.
- [ ] **8 sơ đồ lõi** có mục đích riêng; không yêu cầu vẽ lại sơ đồ dư thừa.
- [ ] Không lặp toàn bộ ma trận RQ/H tại Chương 4 và Chương 5.
- [ ] Tên các đề mục ngắn gọn, trung tính, nhất quán và không chứa nhận xét về kết quả chưa đo.
- [ ] Bản nộp cuối ghi rõ kết quả `RETROSPECTIVE`, protocol `draft`, test `partially_exposed` và source lineage theo run.

---

# HƯỚNG DẪN VIẾT BẢN BÁO CÁO TỪ CẤU TRÚC V5

1. **Chương 1:** Khoảng 3–4 trang, giới thiệu vấn đề và mục tiêu; không lấn sang chương thực nghiệm.
2. **Chương 2:** Lý thuyết chỉ đủ để hiểu thuật toán/công nghệ đã sử dụng; các nghiên cứu liên quan phải có citation đầy đủ và phân biệt trực tiếp/gián tiếp.
3. **Chương 3:** Với mỗi mục, trình bày đầu vào, quy trình xử lý, đầu ra và điều kiện kiểm chứng; chú thích rõ bước đã triển khai hay chỉ thiết kế.
4. **Chương 4:** Mỗi bảng phải có `n`, mẫu số, data/run lineage, model/feature version, cách tính độ đo và trạng thái test. Không chép metric legacy sang run mới.
5. **Chương 5:** Chỉ kết luận những gì Chương 4 có bằng chứng; nếu không tìm được sự khác biệt có ý nghĩa, ghi nhận kết quả trung tính.
6. **Phụ lục:** Chứa truy vấn, script, log, manifest, ảnh demo và các hình phụ trợ thay vì nhồi vào thân bài.

**Trạng thái tài liệu:** `DRAFT_STRUCTURE_V5` — khung đề xuất để giảng viên duyệt; chưa phải nghiệm thu thực nghiệm hoặc bản thảo nội dung.
