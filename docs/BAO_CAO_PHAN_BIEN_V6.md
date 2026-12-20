# Báo cáo chi tiết phục vụ phản biện đồ án Big Data

## Olist: pipeline MongoDB–PySpark–R, mô hình rủi ro đánh giá thấp và Commerce MVP

**Phiên bản:** 1.0  
**Ngày tổng hợp:** 19/12/2026  
**Đề cương tham chiếu:** [Đề cương nghiên cứu V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md)  
**Báo cáo tóm tắt hiện hành:** [PROJECT_REPORT.md](PROJECT_REPORT.md) · **Tiến độ:** [V6_Tien_Do_2026-12-18.md](../spec/V6_Tien_Do_2026-12-18.md)

> **Tóm tắt trạng thái để trình bày:** dự án đã có pipeline dữ liệu và prototype Commerce sandbox cùng nhiều kết quả hồi cứu có artifact. Chưa có nghiệm thu nghiên cứu độc lập hay xác nhận chất lượng mô hình trên traffic mới. Formal protocol là `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET`, và trạng thái nghiên cứu cuối là `NOT_READY_FOR_FINAL_EVALUATION`.

## 1. Mục đích tài liệu

Tài liệu này hệ thống hóa những gì đã được xây dựng và đo lường để nhóm có thể giải thích trước giảng viên phản biện. Mỗi kết luận được gắn với phạm vi và nguồn bằng chứng; tài liệu cũng chuẩn bị câu trả lời cho các câu hỏi dễ phát sinh về dữ liệu, cách chia tập, chất lượng mô hình, hiệu năng Spark, sản phẩm và giới hạn nghiên cứu.

Đây là bản tường trình evidence của repository, không thay thế đề cương, log gốc, rubric của giảng viên hay slide bảo vệ. Các trạng thái “100%” dưới đây chỉ nói về phạm vi triển khai/tài liệu đã chốt; không có nghĩa mọi giả thuyết đã được xác nhận.

## 2. Bài toán, mục tiêu và phạm vi

### 2.1. Bài toán

Đơn hàng thương mại điện tử được lưu ở nhiều bảng có quan hệ một-nhiều. JOIN trực tiếp items, payments và reviews có thể nhân bản đơn, làm sai tổng tiền, nhãn và đặc trưng. Đồng thời, một mô hình dự báo ở thời điểm đặt đơn không được dùng thông tin chỉ xuất hiện sau đó như trạng thái giao thực tế hoặc review.

Đồ án giải quyết hai mục tiêu liên quan nhưng cần đánh giá riêng:

1. Xây dựng pipeline Big Data có MongoDB làm kho dữ liệu, PySpark cho kiểm tra/làm sạch/tổng hợp, R cho thống kê, mô hình học máy và giao diện để xem kết quả.
2. Nghiên cứu hồi cứu khả năng xếp hạng đơn có rủi ro nhận đánh giá 1–2 sao; đồng thời tích hợp một luồng Commerce sandbox để kiểm tra khả năng ghi nhận đơn và gọi scoring về mặt kỹ thuật.

Thành công của website hoặc API không chứng minh mô hình dự báo đúng trên khách hàng mới. Hai mục tiêu có evidence và gate riêng.

### 2.2. Mục tiêu môn học và câu hỏi nghiên cứu

Đề cương V6 ánh xạ các yêu cầu môn học sang: dữ liệu MongoDB, ETL/truy vấn PySpark, phân tích R, báo cáo sửa dữ liệu, source code có thể lần theo, bảng thực nghiệm và prototype. Hệ thống xử lý trên một máy/local; đồ án không tuyên bố đã kiểm chứng Spark cluster nhiều node.

Các câu hỏi chính được phân thành:

- **Dữ liệu và xử lý:** dữ liệu nhiều bảng có được nối mà không làm mất/nhân đơn không; repair và feature lineage có kiểm soát được không?
- **Dự báo:** mô hình tại thời điểm đặt hàng có xếp hạng nhóm review thấp tốt hơn baseline prevalence không; thông tin sau giao hàng có thêm tín hiệu trên cùng quần thể phát triển không?
- **Giải thích và độ nhạy:** đặc trưng nào liên hệ với nhãn; kết quả đổi ra sao theo repair, feature group, horizon và cách chia tập?
- **Hiệu năng:** Spark, pandas, MapReduce và cache API có parity và thời gian như thế nào trong cấu hình local đã đo?
- **Sản phẩm:** Commerce sandbox có thể thực hiện checkout, payment mock, fulfillment, review, phân quyền và đường tích hợp risk assessment hay không?

Đề cương V6 đối chiếu chi tiết RQ1–RQ9 và H1–H6 tại [Chương 8](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md#chương-8-kết-luận-giới-hạn-và-hướng-phát-triển).

## 3. Dữ liệu, nhãn và thiết kế đánh giá

### 3.1. Dữ liệu Olist và quy mô

Nguồn là snapshot Olist Brazil 2016–2018 gồm chín CSV liên quan đến đơn, sản phẩm, người bán, khách hàng, items, payments, reviews và địa lý.

| Thành phần | Quy mô/evidence hiện hành | Ý nghĩa |
|---|---:|---|
| Đơn nguồn | 99.441 order documents | Mỗi order có một khóa; kiểm tra 99.441 ID khác biệt. |
| Dòng hàng | 112.650 item rows | Được tổng hợp riêng theo `order_id` trước khi JOIN. |
| Dòng thanh toán | 103.886 payment rows | Được tổng hợp riêng theo order/phương thức; số đơn theo phương thức có thể chồng lấp. |
| Bảng feature đã giao | 96.478 rows | Nguồn cho một số phân tích Spark/read model; không phải mẫu số mọi metric ML. |
| Read models MongoDB | `orders_view` 96.478; `geo_grid` 1.264; `route_matrix` 410; `agg_sellers` 2.970 | Các bảng dẫn xuất gắn với repair/feature run hiện hành. |
| Label snapshot | 98.245 nhãn review canonical hợp lệ trong snapshot | Không đồng nghĩa tất cả đều thuộc temporal test S_A. |
| Temporal test E1 | 25.844 ứng viên; 13.868 đủ H; 13.558 S_A | 1.377 nhãn dương và 12.181 nhãn âm. |

Nguồn: [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [Q1–Q7](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md), [E1](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md).

**Lưu ý mẫu số:** 98.245 là số canonical review label trong snapshot được ghi ở audit Chương 3; 13.558 là số đơn nằm trong temporal test, đủ maturity/giao/review theo H=60 và thuộc S_A. Không dùng hai con số thay thế cho nhau.

### 3.2. Nhãn và quần thể mục tiêu

- `H=60`: cửa sổ quan sát 60 ngày kể từ thời điểm đặt đơn.
- Chọn phản hồi hợp lệ đầu tiên theo `review_answer_timestamp` để hình thành nhãn canonical.
- `Y_main=1` nếu điểm review 1–2 sao; `Y_main=0` nếu 3–5 sao.
- `S_A`: đơn đủ thời gian theo dõi, có bằng chứng giao trong H và có review hợp lệ trong H. Metric ML chính chỉ tính trên tập có nhãn này.
- `S_B`: tập con của S_A với thời điểm giao thực tế nằm sau lúc mua nhưng trước phản hồi review; dùng để so sánh thông tin hậu giao trên cùng cohort.
- Đơn không đủ thời gian theo dõi, không giao được xác minh, không giao trong H hoặc thiếu review trong H được giữ ở các nhóm coverage riêng; không gán mặc định thành nhãn tốt.

Do review không có ở mọi đơn, kết quả dự báo ước lượng hiệu năng trên quần thể đã giao và có review trong H, không phải xác suất cho mọi đơn mới. Selection audit mô tả khác biệt nhóm nhưng không tuyên bố đã hiệu chỉnh selection bias.

### 3.3. Chia tập và giới hạn độc lập

Chia theo thời điểm mua, với train/tune/calibration/test theo protocol ghi trong artifact. H=60 là horizon ngắn nhất trong các phương án development đã thỏa rule coverage nhãn/matured tối thiểu 90% và tối thiểu 500 positive mỗi split development. H=30 thiếu coverage; H=90 thiếu positive ở `val_tune`. Quy tắc này được áp dụng trên development, không chọn H bằng AP test.

Tuy nhiên, retrospective outputs khác của các lần chạy cũ đã tồn tại; audit ghi test `partially_exposed`, và protocol không được khóa trước khi test bị xem. Vì vậy:

- số đo E1/E2/E3/E5/E14/E15 và CI được báo là hồi cứu;
- CI thể hiện bất định lấy mẫu theo mô hình/run đã fit, không phục hồi test độc lập;
- kết quả không phải tiền đăng ký, independent validation hay ước lượng production;
- H1 chưa được xác nhận; H2 chưa được adjudicate.

Cutoff test `2018-09-02T23:59:59` là proxy hồi cứu. Timestamp trong CSV Olist được giữ calendar-naive; chưa có owner attestation timezone nguồn. `America/Sao_Paulo` là quy ước đã chọn riêng cho bucket tháng E19, không phải xác nhận timezone của timestamp Olist.

## 4. Những phần đã xây dựng theo kiến trúc

```text
Olist CSV snapshot
   └─ ingest và MongoDB raw
        └─ PySpark: audit → repair → labels/splits → features/aggregates
             ├─ Parquet + MongoDB read models
             ├─ R: mô tả, kiểm định, GLM, CI, so sánh model
             └─ ML: XGBoost/baselines, evaluation, ablation, calibration, SHAP

Commerce sandbox
   └─ Catalog → Cart/Checkout → Order/Payment mock
        └─ Fulfillment/Review → OrderPlaced worker → risk assessment
             └─ Admin/Research UI (giới hạn theo role và nguồn được duyệt)
```

### 4.1. Chương 1 — Bối cảnh và nghiên cứu trước

- Định nghĩa vấn đề dự báo đánh giá 1–2 sao và rủi ro rò rỉ dữ liệu theo thời điểm.
- Giải thích lựa chọn Olist: gần 100 nghìn đơn, nhiều bảng liên quan, nhãn review không đầy đủ, các trường có thứ tự thời gian.
- Có crosswalk năm bài báo liên quan, phân biệt nghiên cứu dự báo review thấp trực tiếp với nghiên cứu giao trễ, hài lòng/churn và bài toán sau giao hàng.
- Không tuyên bố “nghiên cứu đầu tiên”; định vị đóng góp là pipeline tái lập, kiểm soát cohort/feature, đối chiếu dữ liệu và prototype.
- Mức hoàn tất theo tiến độ V6: 85–90%; phần báo cáo học thuật cuối và đối chiếu mẫu/rubric nộp của lớp còn cần rà.

### 4.2. Chương 2 — MongoDB, dữ liệu và quality

- Đối chiếu source collections, schema, khóa, chỉ mục, quyền đọc và trạng thái registry.
- Raw source được giữ tách khỏi các collections clean/dẫn xuất; các generation có lineage và trạng thái duyệt.
- Active repair generation là `08901c8f5be346f9825c966a4f36670d`; feature generation `d1e9ab9c4d4d463ab810c05988f0f04f`.
- Bảng child arrays được aggregate riêng trước LEFT JOIN, để bảo toàn một dòng/đơn; crosswalk full snapshot kiểm tra số lượng và tổng tiền.
- Bốn read models hiện hành: `orders_view`, `geo_grid`, `route_matrix`, `agg_sellers`; feature/order view có 96.478 rows.
- Geolocation được kiểm tra độ nhạy raw so với exact-dedup: 14.175 ZIP profile dịch chuyển; 12 profile dịch trên 100 km, tối đa 1.403,330 km. Đây là độ nhạy dữ liệu, không phải ước lượng sai số tọa độ thực.
- Acceptance crosswalk Chương 2: `PASS_IMPLEMENTATION_SCOPE`, 18/18 gate; không mở rộng kết luận thành protocol độc lập, timezone attestation hay production performance.

Nguồn: [Crosswalk v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [audit tọa độ và repair trong Chương 2](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md#chương-2-dữ-liệu-olist-mongodb-và-quản-trị-chất-lượng).

### 4.3. Chương 3 — PySpark, feature và MapReduce

- Q1–Q7 chạy trên active approved snapshot; bảy output Spark khớp aggregate pandas độc lập.
- Q1–Q3 gồm tháng, phân phối review và rủi ro theo bang; Q4–Q6 gồm trễ, khoảng cách và danh mục; Q7 tổng hợp mix thanh toán.
- Đã đối soát 99.441 order rows với 99.441 unique IDs; child arrays 112.650 items và 103.886 payments được giảm riêng trước join.
- Các tổng integer minor-unit được đối soát: item price `1.359.164.370`, freight `225.190.954`, payment `1.600.887.212`.
- Bảy aggregate: 25, 2.350, 27, 6, 5, 52 và 5 groups tương ứng Q1–Q7. Denominator của low-review và delivery được tách rõ.
- MapReduce có bốn engine: Python tuần tự, multiprocessing, Spark RDD và Spark DataFrame/SQL; bốn job J1–J4.
- E12 có 360 timing rows, 120 median cells và ba lượt/cell trong current lineage; parity được xác nhận tại ×1 trong cả ba lượt. ×2/×5 chỉ là timing; input/RDD partitions cố định 256; một host, không phải cluster benchmark.

Nguồn: [Q1–Q7 report](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md), [E12 repeated benchmark](../artifacts/v6/research/e12-repeated-20261219-v1/report.md).

### 4.4. Chương 4 — R và thống kê

R pipeline current-lineage tạo bảng/hình mô tả và phân tích có manifest/session info, gồm:

- sample flow, missingness, distributions, prevalence, các nhóm state/month/seller/delay/distance/category;
- Spearman, Mann–Whitney/rank-biserial, Kruskal–Wallis/Dunn-Holm, chi-square/Fisher, Cramér’s V và effect sizes;
- GLM logistic R_A/R_B với cluster-robust standard errors; mô hình ordinal là phân tích phụ và proportional-odds diagnostic bị bác bỏ trên development;
- ROC-AUC/AP/top-K/Brier/F1, DeLong (Holm corrected), paired cluster bootstrap;
- Commerce batch fixture chỉ có báo cáo `DESCRIPTIVE_ONLY`; không tính AP/Brier online.

Hai liên hệ được tổng hợp ở Chương 8: `multi_seller` có OR 3,59 (95% CI [2,65; 4,87]) trong R_A; `delivery_weeks` có OR 1,38 mỗi đơn vị/tuần (95% CI [1,28; 1,49]) trong R_B. Đây là liên hệ hồi cứu, không phải tác động nhân quả. Các p-value nhóm cấp đơn không phải tất cả đều cluster-adjusted; report chỉ dùng CI cluster ở đúng đại lượng đã ghi.

Nguồn: [Bundle R Chương 4](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), [GLM associations](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv).

### 4.5. Chương 5 — ML, leakage, calibration, SHAP và prototype

- Xây dựng target/candidate flow, A_core, A_extended và B; cấm review text, review time, actual delivery và các trường hậu nghiệm làm input dự báo A.
- Có split temporal, train-only preprocessing, phát hiện leakage demo, calibration, threshold/top-K, per-order prediction artifacts và model/data lineage.
- E3 ablation, E11 seed sensitivity/SHAP, E14 A_core–A_extended và E15 horizon/review policy sensitivity được lưu thành report/manifest.
- SHAP có kiểm tra additivity/parity trong development/fixture; attribution không được diễn giải nhân quả.
- Research UI/API có pagination, detail/reference token, lineage/permission checks và fail-closed khi source/model không sẵn.
- Prototype kỹ thuật không được coi là bundle `EVALUATED_V6`; G1 vẫn `DEVELOPMENT_ONLY`, protocol `draft`, test `partially_exposed`.

### 4.6. Chương 6 — mã nguồn, test matrix, quyền và quy trình đánh giá

- Inventory code cho ingest, Spark, R, ML, MapReduce, FastAPI/Web và Commerce.
- T01–T42 được crosswalk theo PASS/PARTIAL/BLOCKED; T43 là supplemental technical fixture.
- RBAC phân biệt role ứng dụng với principal MongoDB. Olist Research có một read scope chung đã duyệt; API yêu cầu `RESEARCHER`, còn Admin cần có thêm role đó khi truy cập Research. Staff bị giới hạn vào order được assign và projection đã redaction.
- Các thay đổi role/audit, source approval, checkout/webhook/order state và analytics read được kiểm trong scope tests tương ứng.
- I1–I6 đã có record để báo cáo retrospective theo owner decisions; đây không phải protocol khóa trước test.

### 4.7. Chương 7–8 — tổng hợp kết quả và kết luận có điều kiện

- Chương 7 ghi trạng thái E1–E19, evidence, mẫu số, hình, protocol/test exposure và các gate chưa PASS.
- Chương 7 hiện có 15 hình có lineage/provenance; có cohort flow, PR/top-K/reliability, ablation, benchmark, sensitivity và SHAP illustration từ development.
- Chương 8 trả lời RQ1–RQ9, phân loại H1–H6, giới hạn và hướng phát triển theo prerequisite.
- Hai chương này hoàn thành 100% phần tài liệu hóa evidence hiện có; không đồng nghĩa 100% thực nghiệm PASS.

## 5. Kết quả nghiên cứu và vận hành

### 5.1. E1 — mô hình tại thời điểm đặt đơn

Temporal test có 13.558 đơn S_A, 1.377 nhãn 1–2 sao; prevalence `0,1016`. Bảng dưới lấy từ E1/R đối chiếu current-lineage:

| Mô hình | ROC-AUC | AP | Precision@5% | Recall@5% | Brier sau calibration |
|---|---:|---:|---:|---:|---:|
| Logistic | 0,5851 | 0,1725 | 0,2655 | 0,1307 | 0,0953 |
| Random Forest | 0,5939 | **0,1826** | **0,2861** | **0,1409** | 0,0945 |
| Spark GBT | 0,5867 | 0,1715 | **0,2861** | **0,1409** | 0,0935 |
| XGBoost | 0,5878 | 0,1804 | 0,2758 | 0,1358 | **0,0934** |

Baseline constant có AP bằng prevalence `0,1016`. ΔAP XGBoost−Logistic là `+0,0079`, cluster-bootstrap 95% CI `[-0,0029; +0,0183]`, chứa 0. Vì vậy:

- các model xếp hạng tốt hơn prevalence baseline trong lần đo này;
- Random Forest có AP cao nhất, không phải XGBoost;
- chưa xác nhận H1 rằng XGBoost vượt Logistic;
- XGBoost Precision@5% là 0,2758 và Recall@5% là 0,1358 trên tập có nhãn, không phải mọi đơn đặt;
- AP là metric ranking chính. Baseline xác suất hằng BL-06 được fit trên train H=60 với `p_train=1.563/14.096=0,110883`; không dùng prevalence test để fit. Brier baseline tính trên test là `0,091335`; Brier calibrated của cả bốn model cao hơn, trong khi Spark GBT raw Brier là `0,089312` và được báo riêng, không trộn với calibrated score. XGBoost calibrated Brier `0,093352` chưa vượt baseline theo Brier. Xem [BL-06 report](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md).

Platt calibration được fit trên `val_calibrate`; với XGBoost, run ghi nhận Brier `0,2407 → 0,0934`, log-loss `0,6751 → 0,3354`, AP giữ `0,1804` sau hiệu chỉnh đơn điệu. Đây là cải thiện so với XGBoost thô trong run, không phải chứng minh vượt baseline hoặc validation online.

Nguồn: [E1 report](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md), [R metrics](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md).

### 5.2. E2 — so sánh nhánh Raw, R1 và R1+R2

| Nhánh | AP | F1 | Brier |
|---|---:|---:|---:|
| Raw | 0,1817 | 0,2307 | 0,0946 |
| R1 | 0,1817 | 0,2307 | 0,0946 |
| R1+R2 | 0,1804 | 0,2196 | 0,0934 |

R1+R2 trừ R1: ΔAP `-0,0013`, 95% CI `[-0,0048; +0,0021]`; ΔF1 `-0,0112`, CI `[-0,0235; -0,0002]`; ΔBrier `-0,0012`, CI `[-0,0015; -0,0010]`. Không được kết luận “repair cải thiện mô hình” chung: nhánh Raw/R1 fit và hiệu chỉnh lại; R1+R2 dùng prediction E1 lưu sẵn; cohort có cùng membership nhưng quá trình fit không hoàn toàn giống nhau.

Nguồn: [E2 report](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md).

### 5.3. H2 — đặc trưng hậu giao hàng

Trên cùng `S_B` của `val_tune` (8.357 đơn, 736 positive), A_core AP `0,1663`; thêm `delivery_days` AP `0,1830`; ΔAP `+0,0168`, paired customer/review cluster-bootstrap 95% CI `[+0,0039; +0,0295]`. Vì `val_tune` đã tham gia G1 chọn cấu hình, đây là development-only feasibility result. H2 chưa adjudicate; không có metric test A/B.

Nguồn: [H2 report](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md).

### 5.4. E3/E11/E14/E15 — ablation, SHAP và độ nhạy

- E3 retrospective: bỏ `basket_composition` làm ΔAP `-0,0506`, cluster CI `[-0,0650; -0,0393]`; đây là độ nhạy của model trong test đã exposed, không phải causal effect.
- SHAP group rank và ablation rank correlation bằng 0 trên năm group. Không mâu thuẫn toán học: SHAP attribution và retrain-after-removal đo hai đại lượng khác nhau.
- E11: 20 seed fits trên train/`val_tune`, AP mean `0,1923`, SD `0,0033`; SHAP additivity residual tối đa `4,77e-7`. Kết quả chỉ là stability của thiết kế development này, không phải stability trên population mới.
- E14: A_extended AP `0,1864`, A_core `0,1804`; ΔAP `+0,0060`, 95% CI `[-0,0022; +0,0152]` chứa 0. A_extended dùng catalog/geography static snapshot assumptions không có event-time history.
- E15: H=60 được chọn từ development coverage/positive rule; độ nhạy H=30/90 dùng cùng score H=60 trên cohort thay đổi, không retrain/chọn H bằng test metric.

Nguồn: [E3](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md), [E11](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md), [E14](../artifacts/v6/research/e14-retrospective-h60-v1/report.md), [E15](../artifacts/v6/research/e15-horizon-audit-h60-v1/report.md).

### 5.5. E5 — temporal so với random

XGBoost AP random `0,2517`, temporal `0,1804`. Tuy nhiên random train chứa 70,39% nhãn của temporal test; các split cũng khác cohort/maturity/quy mô train. Đây là chênh lệch mô tả, không phải estimate temporal decay hoặc so sánh hai holdout độc lập.

Nguồn: [E5 report](../artifacts/v6/research/e5-retrospective-h60-v2/report.md).

### 5.6. E10/E12/E13 — hiệu năng dữ liệu và API

- **E10:** Spark median `0,1808s` so pandas `0,0328s` tại ×1; ở ×10 là `0,1886s` so `0,0922s`. Bốn scale ×1/×2/×5/×10 có ba lượt/engine và parity; ×2/×5/×10 là tải sao chép tổng hợp. Runtime ghi `local[*]` trên một host Darwin arm64. Không có kết luận Spark nhanh hơn pandas hoặc scale-out.
- **E12:** bốn engine parity J1–J4 được xác nhận tại ×1 trong cả ba lượt với sai số float tối đa `2,15e-9` dưới tolerance `1e-8`; ×2/×5 là timing-only. Có 120 median cells, ba lượt/cell; không có kết luận scale-out.
- **E13:** H9 qua ngưỡng đã đặt trong hai lượt benchmark trên cùng host. Tại concurrency 100, Redis warm đạt 319,26 RPS/p95 412,57 ms ở lượt 1 và 182,94 RPS/p95 1.153,7 ms ở lượt 2. Độ biến động lớn nên không gọi là SLO.

Để phản biện có thể chạy/đối chiếu trực tiếp, đã bổ sung [bảng E10/E12 chuẩn hóa](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md) với 128 hàng: E10 có ba lượt đo/engine/scale, parity ở cả bốn scale; E12 có ba lượt/cell, 360 timing rows và 120 median cells, parity tại ×1 cho mỗi lượt. Artifact ghi host Darwin arm64, 12 CPU logic và 24 GiB RAM vật lý. E10 Spark master là `local[*]`; cả hai benchmark chạy trên một host và không chứng minh scale-out. ×2 trở lên là bản sao tải tổng hợp, không phải đơn hàng độc lập. E10/E12 có workload khác nhau nên chỉ so engine trong cùng workload/cell. Truy vấn MongoDB M1–M3 và `explain` nằm trong [hướng dẫn demo](../docs/mongodb_demo.md); ba ca repair có số lượng đối soát và đã ẩn ID tại [repair examples](../artifacts/v6/research/repair-examples-20261219-v5/report.md). Q1–Q7 được chạy lại trực tiếp, khớp pandas 7/7, kèm lệnh demo [Q1/Q4/Q7](../docs/spark_demo_commands.md).

Nguồn: [E10 lặp](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md), [E12 lặp](../artifacts/v6/research/e12-repeated-20261219-v1/report.md), [E13](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md).

## 6. Những gì đã làm ở Commerce MVP

Commerce là demo giao dịch sandbox tách namespace với dữ liệu Olist nghiên cứu. Các luồng trong scope gồm catalog/SKU, giỏ, báo giá, checkout, order, payment mock/webhook, quản lý fulfillment, review, Admin và scoring technical fixture.

| Acceptance | Kết quả hiện hành | Giới hạn |
|---|---|---|
| Commerce MVP checklist | 13/13 VERIFIED theo checklist chốt | Theo tiêu chí MVP; không phải production release. |
| T33 webhook/replay | 10/10 checks PASS trong một local sandbox run | Test HMAC sai, sai amount, signed callback, replay idempotency, changed-payload conflict và review retry; không PSP thật. |
| T42 commerce E2E | PASS, `error_count=0` | Một run/one-SKU dedicated fixture: checkout → payment sandbox → assign/ship/deliver → review; không load test. |
| E17 OrderPlaced → risk | 10/10 assessment được tạo/đọc lại; SHAP 8 contributions/order | Bundle `DEVELOPMENT_ONLY`, `TECHNICAL_FIXTURE`, `EXPERIMENTAL`; timeout/OOD/retry paths chưa đầy đủ, release `NOT_VERIFIED`. |
| E18 compatibility | 10 OrderPlaced snapshots, đủ required A_core fields | Tất cả `SIMULATED_INPUT`, một bang/ZIP và một dòng hàng; không đủ PSI/SMD hoặc đại diện traffic. |
| T43 risk integration | 8/8 checks trên two-line/two-seller technical fixture | Chứng minh đường kỹ thuật được kiểm; không chứng minh model quality. |
| T41 / E19 | T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET` | Chưa có source/timezone/baseline reference đủ điều kiện và cohort Commerce mới đủ H=60+review. |

RBAC tách Customer/Staff/Admin/Researcher và database service principals. Ví dụ: Staff chỉ xem order đang được assign và response được redaction; Research endpoint cần role `RESEARCHER`; Admin-only không tự động có quyền Research. Olist Research dùng scope read chung đã được duyệt. Các acceptance bảo đảm trong phạm vi run/test cụ thể, không phải security certification.

Nguồn: [MVP checklist](../spec/Commerce_MVP_V6_Chot_2026-12-17.md), [T33](../artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json), [E17](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md), [E18](../artifacts/v6/research/e18-lite-commerce-fixture-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json).

## 7. Tiến độ theo chương và cách đọc phần trăm

Theo progress V6 cập nhật 19/12/2026:

| Chương | Tiến độ | Phạm vi ý nghĩa |
|---|---:|---|
| 1 — Bối cảnh/tổng quan | 85–90% | Nguồn và crosswalk đã có; còn polish báo cáo học thuật và yêu cầu định dạng lớp. |
| 2 — MongoDB/quality | 100% | PASS 18/18 gate implementation/data; không phải research independence. |
| 3 — PySpark/MapReduce | 100%* | Technical scope đã có code/evidence; local-only, E12 parity ×1. |
| 4 — R/statistics | 100%* | Outputs technical complete; kết luận hồi cứu, không nhân quả. |
| 5 — ML/XAI/prototype | 100%* | MVP technical scope chốt; không independent validation/EVALUATED release. |
| 6 — source/protocol/reporting | 100% retrospective documentation scope | Formal protocol còn `draft`, test `partially_exposed`. |
| 7 — experiments/acceptance | 100% evidence documentation | E1 P1 S_B chưa chạy; T41/E19 còn blocked; không phải toàn bộ experiments PASS. |
| 8 — conclusion/limits | 100% conditional conclusion | H1–H6 được phân loại theo evidence; H2 chưa adjudicate. |

Tổng thể V6 ước tính **94% (khoảng 92–96%)** theo mức độ hoàn thành có trọng số; đề cương không quy định công thức phần trăm. Đây không phải điểm môn học, không phải tỷ lệ gate PASS và không phải research readiness. Trạng thái nghiên cứu vẫn `NOT_READY_FOR_FINAL_EVALUATION`.

## 8. Câu hỏi giảng viên có thể đặt và câu trả lời gợi ý

### 8.1. “Đóng góp chính của đồ án là gì? Olist đã có nghiên cứu tương tự chưa?”

**Trả lời gợi ý:** Đã có bài báo Olist về review thấp và các bài toán liên quan, nên nhóm không tuyên bố nghiên cứu đầu tiên. P1 của Madane & Azeroual có cùng ngưỡng low-rating và một temporal model tại order; họ báo RF AUC 0,611/PR-AUC 0,181 trên 24.771 đơn test. V6 RF có AUC 0,5939/AP 0,1826 trên 13.558 đơn `S_A`, H=60. Đây là đối chiếu C2: PR-AUC không mặc nhiên đồng nhất AP, và cohort/maturity/split/exposure khác. P2 của Orman dùng cùng label, split ngẫu nhiên và có fulfillment/order-status features. Full text nêu rõ đây là phân loại hồi cứu transaction-stage, không phải pre-delivery/real-time/early-warning, nhưng không chốt cutoff as-of theo giờ/ngày; GRU-LSTM có dissatisfied recall/F1 0,1435/0,2414 và AP 0,2308 tại prevalence 0,1539. AP đó không phải head-to-head với V6 vì split, quần thể và feature contract khác. Đóng góp của đồ án là dựng pipeline nhiều bảng có kiểm tra cardinality/lineage, làm rõ thời điểm feature/label, nối MongoDB–PySpark–R, so sánh model/repair theo cohort có nhãn và xây Commerce sandbox để minh họa đường tích hợp. Kết quả ML là hồi cứu, không phải xác nhận độc lập. Xem [related-work evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) và [P2 publisher full text](https://www.sciencedirect.com/science/article/pii/S2590005626004765).

### 8.2. “Tại sao dùng AP mà không lấy Accuracy làm chính?”

**Trả lời gợi ý:** Positive prevalence trong E1 chỉ 10,16%, nên Accuracy có thể cao dù mô hình bỏ sót nhóm rủi ro. AP tập trung vào precision/recall của lớp hiếm; Precision@5% và Recall@5% diễn giải năng lực xếp hạng khi chỉ xem xét một phần nhỏ đơn. ROC-AUC và Brier vẫn được báo cáo bổ sung.

### 8.3. “Kết quả dự báo có tốt không?”

**Trả lời gợi ý:** Trong temporal retrospective test 13.558 đơn S_A, XGBoost AP 0,1804 so prevalence AP 0,1016; tại top 5%, precision 0,2758 và recall 0,1358. Baseline Brier dùng xác suất fit từ train (`p_train=0,110883`), đạt 0,091335; XGBoost calibrated Brier là 0,093352. Đây là tín hiệu xếp hạng/calibration trên nhóm đã giao và có review trong H. ROC-AUC 0,5878 còn khiêm tốn, test `partially_exposed`, nên không gọi mô hình đã được xác nhận hoặc dùng production. [BL-06](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md)

### 8.4. “Vì sao chọn XGBoost nếu Random Forest AP cao hơn?”

**Trả lời gợi ý:** Không nên nói XGBoost thắng. Cả bốn mô hình chạy trên cùng 13.558 đơn `S_A`, gồm 1.377 positive, với `A_core`, `Y_main`, H=60. Random Forest có AP 0,1826 và XGBoost 0,1804; chênh XGB−RF `-0,0023`, paired cluster-bootstrap 95% CI `[-0,0084; +0,0043]`, chứa 0. LR AP 0,1725 và Spark GBT 0,1715. Bảng cặp và ID nằm trong [artifact baseline comparison](../artifacts/v6/research/baseline-comparison-v6/report.md) và [§7.2.1 đề cương](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md#721-e1-giao-thức-chi-tiết).

XGBoost vẫn là mô hình chính vì đó là lựa chọn thiết kế ban đầu, được đưa vào pipeline V6 và có giải thích/serving path tương ứng; đây không phải kết luận nó tối ưu. Trong run đã lưu, RF có AP cao hơn; XGBoost Brier thấp hơn RF 0,0012 nhưng vẫn cao hơn Brier 0,091335 của baseline hằng fit bằng train prevalence `0,110883`. Brier của Spark GBT raw `0,089312` thấp hơn baseline raw, còn sau calibration là `0,093483`; cần giữ rõ loại score khi đối chiếu. Các chỉ số khác nhau trả lời câu hỏi khác nhau, không thể dùng ưu thế nhỏ ở Brier để phủ nhận AP của RF. Test đã `partially_exposed`, nên đây vẫn là phép đo retrospective, không dùng để chọn lại model. A_core giới hạn ở feature có sẵn lúc đặt đơn; prevalence positive 10,16%; mẫu số chỉ gồm đơn giao và có review hợp lệ trong H. Những yếu tố này có thể làm bài toán khó hoặc tạo selection, nhưng hiện không có thí nghiệm tách riêng để chứng minh chúng gây ra thứ hạng mô hình.

Vì vậy, trả lời chính xác là: chúng tôi chưa chứng minh XGBoost tốt hơn RF; CI chênh lệch AP chứa 0 và test đã `partially_exposed`. Không nên quy kết kết quả do mất cân bằng lớp, thiếu feature, overfit hoặc tuning nếu chưa có phân tích xác nhận. Nếu phải chọn mô hình vận hành, cần protocol mới, validation độc lập, tiêu chí dựa trên chi phí/capacity, calibration và giám sát drift; không chọn lại bằng test retrospective đã xem.

### 8.5. “S_A là gì? Kết quả có áp dụng cho toàn bộ đơn hàng không?”

**Trả lời gợi ý:** S_A là đơn có đủ H=60, giao được xác minh trong H và có phản hồi review hợp lệ trong H. Nhãn là 1–2 sao so với 3–5 sao. Đơn thiếu review hoặc chưa trưởng thành không có nhãn dương/âm trong metric chính. Vì vậy kết quả chỉ đại diện cohort S_A, không tự suy rộng thành mọi đơn đặt.

### 8.6. “Vì sao chọn H=60? Có chọn theo test không?”

**Trả lời gợi ý:** Rule chọn horizon được áp dụng trên development: H ngắn nhất có nhãn/matured ít nhất 90% và ít nhất 500 positive mỗi split. H=30 hụt coverage, H=90 thiếu positive ở val_tune, nên H=60 là ứng viên đạt rule. Tuy nhiên hồ sơ là retrospective và test từng bị dùng trong các run cũ; do đó kết quả không trở thành independent validation chỉ nhờ việc H được chọn từ development.

### 8.7. “Test `partially_exposed` nghĩa là gì?”

**Trả lời gợi ý:** Audit tìm thấy một phần test membership trùng hoặc có thể tái dựng từ artifact run cũ; lịch sử người đã xem metric không đầy đủ. Vì không thể chứng minh test chưa từng ảnh hưởng lựa chọn, nhóm ghi `partially_exposed`. CI vẫn mô tả uncertainty của các dự đoán đã lưu nhưng không xóa selection bias. Cần cohort mới và protocol khóa trước khi xem để có kết luận độc lập.

### 8.8. “Repair làm kết quả tốt hơn hay xấu hơn?”

**Trả lời gợi ý:** Chưa thể kết luận chung. E2 Raw và R1 cùng AP 0,1817; R1+R2 AP 0,1804, ΔAP CI chứa 0, Brier giảm nhẹ nhưng F1 giảm. Các nhánh không cô lập hoàn toàn tác động một luật repair vì fit/calibration khác nhau. Kết luận đúng là có sensitivity/trade-off trên pipeline này.

### 8.9. “R cho biết yếu tố nào quan trọng? Đó có phải nguyên nhân không?”

**Trả lời gợi ý:** R_A ghi nhận association của `multi_seller` với low review (OR 3,59; CI 2,65–4,87); R_B cho association `delivery_weeks` OR 1,38 mỗi đơn vị. Đây là mô hình quan sát trên cohort được chọn; có thể còn confounding/selection. Hệ số R, SHAP hay ablation không chứng minh một can thiệp làm thay đổi review.

### 8.10. “SHAP và ablation có cùng thứ hạng không?”

**Trả lời gợi ý:** Không. E3 có grouped SHAP trên development và ablation trên retrospective test. Correlation thứ hạng giữa năm nhóm là 0; bỏ basket composition làm AP giảm 0,0506. SHAP phân bổ đóng góp của model hiện tại; ablation train model khác sau khi bỏ feature group. Hai phép đo không cùng đại lượng, nên không bắt buộc có thứ hạng giống nhau.

### 8.11. “Spark có nhanh hơn pandas không? Đây có phải Big Data cluster không?”

**Trả lời gợi ý:** Trong E10 local workload đo được, Spark chậm hơn pandas ở ×1 và ×10. E12 chứng minh parity ×1 giữa bốn engine, còn scale lớn hơn chỉ timing; tất cả chạy trên một host. Kết quả minh họa API/correctness/overhead trong cấu hình này, không chứng minh Spark nhanh hơn hay scale-out cluster.

### 8.12. “Tại sao không đợi thêm 60 ngày để có E19?”

**Trả lời gợi ý:** Olist là snapshot đóng, không phát sinh đơn mới theo thời gian thực. Commerce demo hiện là input simulated/technical fixture và thời gian theo dõi nộp bài chỉ khoảng hai tuần; không thể dùng fixture để giả làm cohort live có review trưởng thành H=60. Vì thế E19 phải ghi `NOT_EVALUABLE_YET` cho đến khi có dữ liệu eligible.

### 8.13. “T41 bị block ở đâu? Timezone đã chốt São Paulo rồi mà?”

**Trả lời gợi ý:** Đã chốt `America/Sao_Paulo` cho bucket cohort tháng E19. Điều đó không xác nhận timezone gốc của các timestamp calendar-naive trong Olist. T41 còn cần baseline/source reference và đối chiếu có thẩm quyền; giữ `BLOCKED_REFERENCE`, không so E19 live với G0 như hai lịch đã được chứng minh tương thích.

### 8.14. “Commerce AI đã dự đoán khách thật chưa?”

**Trả lời gợi ý:** Có đường kỹ thuật được test từ OrderPlaced đến risk assessment và Admin readback trên simulated/technical fixtures. Bundle là development-only, assessment được gắn experimental. E17 còn thiếu các failure/OOD/retry acceptance để được release-verified; E18 là 10 snapshot đồng nhất; E19 chưa có quality metric. Vì vậy chưa nói hệ thống dự báo đúng trên khách thật.

### 8.15. “Checkout có dùng cổng thanh toán thật không?”

**Trả lời gợi ý:** Không. Payment và webhook là sandbox/mock nội bộ. T33 kiểm chữ ký webhook, amount conflict và replay idempotency trong môi trường local; chưa có PSP thật, settlement, production security/compliance hay vận hành liên tục.

### 8.16. “RBAC được triển khai thế nào?”

**Trả lời gợi ý:** Role người dùng ứng dụng được kiểm ở API, còn MongoDB service identity có quyền hẹp riêng. Customer bị giới hạn đơn của mình; Staff theo active assignment và field redaction; Admin quản trị; Research endpoint yêu cầu `RESEARCHER` và chỉ đọc Olist scope đã duyệt. Một tài khoản Admin cần được gán thêm Researcher khi phải truy cập cả hai chức năng. Acceptance hiện là theo routes/fixture đã kiểm, không thay audit bảo mật production.

### 8.17. “Nhóm đã làm gì để hạn chế leakage?”

**Trả lời gợi ý:** Xây nhãn canonical riêng; cấm review text/time, trạng thái giao thực tế và biến hậu nghiệm trong predictor A; fit preprocessing trên train; tách A_core/A_extended/B; kiểm tra feature contract/timing; có E4 minh họa leakage bị kiểm soát. Tuy nhiên leakage control ở code không giải quyết test exposure, static snapshot availability hay selection bias.

### 8.18. “Kết luận cuối cùng là gì và việc nào cần làm tiếp?”

**Trả lời gợi ý:** Pipeline và Commerce MVP sandbox đã có kết quả acceptance trong phạm vi đã kiểm; model có tín hiệu ranking hồi cứu nhưng superiority/online quality chưa được xác nhận. Việc cần làm để nâng giá trị khoa học là protocol được khóa trước, cohort độc lập với review đủ H, chạy cặp A/B trên cùng S_B, xác nhận feature availability/as-of, rồi làm benchmark nhiều node và production security riêng nếu mục tiêu là phát hành.

## 9. Các tuyên bố nên và không nên dùng khi bảo vệ

### Có thể nói

- “Q1–Q7 khớp pandas trên approved snapshot; cardinality và các tổng tiền đã được đối soát trong phạm vi audit.”
- “Trong retrospective temporal cohort S_A, các model có AP cao hơn prevalence baseline; Random Forest có AP cao nhất.”
- “E2/E3/E5/E14/E15 cho thấy trade-off và sensitivity cụ thể; report nêu mẫu số và CI.”
- “Commerce checkout/payment sandbox/fulfillment/review và risk integration có acceptance fixture cụ thể.”

### Không nên nói

- “XGBoost đã chứng minh tốt nhất/tổng quát hơn các model khác.”
- “Mô hình đạt độ chính xác X% trên mọi đơn hoặc khách hàng mới.”
- “Hệ thống đã được kiểm định độc lập, đã sẵn sàng production hoặc đã có chất lượng online.”
- “Spark nhanh hơn/hệ thống scale-out tốt hơn” dựa trên local one-host benchmark.
- “SHAP/OR chứng minh nguyên nhân review thấp” hoặc “model làm giảm review xấu”.
- “100% Chương 7/8 nghĩa là mọi thí nghiệm đã PASS.”

## 10. Lần theo source và chuẩn bị buổi demo

### Artifact cốt lõi

- [Crosswalk MongoDB/data Chương 2](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md)
- [Q1–Q7 PySpark](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md)
- [R current-lineage](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md)
- [E1 retrospective metrics](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md)
- [E2 Raw/R1/R1+R2](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md)
- [E3 ablation](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md)
- [E5 split comparison](../artifacts/v6/research/e5-retrospective-h60-v2/report.md)
- [H2 development-only](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md)
- [E10 Spark/pandas](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md) · [E12 MapReduce](../artifacts/v6/research/e12-repeated-20261219-v1/report.md) · [E13 cache](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md)
- [Commerce MVP checklist](../spec/Commerce_MVP_V6_Chot_2026-12-17.md) · [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) · [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json)
- [README: khởi động và demo Commerce](../README.md)

### Quy trình demo khuyến nghị

1. Dùng đúng commit/branch đã nghiệm thu và môi trường trong README; lưu ảnh hoặc checklist của lần demo thực tế.
2. Cho thấy database/read model hoặc report Q1–Q7 và giải thích cách bảo toàn một dòng/đơn.
3. Mở bảng E1, chỉ vào prevalence, AP, Precision@5%, Recall@5% và nhắc rằng đây là retrospective S_A.
4. Trình diễn checkout/payment sandbox/fulfillment/review nếu các service sẵn sàng; gọi rõ payment là mock.
5. Nếu trình diễn risk assessment, mở model/bundle/evidence label để nói rõ `DEVELOPMENT_ONLY`, `TECHNICAL_FIXTURE`, `EXPERIMENTAL`.
6. Không dùng dữ liệu demo để nói về E19, AP online, hoặc production readiness.

### Những gì cần hỏi giảng viên trước buổi nộp

- Rubric có trọng số và cách chấm phần nghiên cứu so với phần prototype.
- Chuẩn định dạng/trích dẫn và yêu cầu bắt buộc về slide, báo cáo, demo/video.
- Giảng viên muốn xem code chạy trực tiếp, artifact CSV/JSON, hay hình chụp màn hình cho từng phần.
- Có chấp nhận đánh giá ML hồi cứu với test `partially_exposed` nếu giới hạn được công bố minh bạch không.

Repository không chứa rubric chính thức; vì vậy không quy đổi phần trăm tiến độ sang điểm môn học trong tài liệu này.

## 11. Trạng thái và giới hạn kết luận

| Gate | Trạng thái | Diễn giải |
|---|---|---|
| Implementation/data Chương 2 | `PASS_IMPLEMENTATION_SCOPE` 18/18 | Theo snapshot và workload đã kiểm. |
| Chapter 3 Spark queries | `PASS_QUERY_SCOPE` 7/7 | Parity với pandas trên snapshot. |
| Formal protocol | `draft` | Không phải preregistration trước khi xem test. |
| Test independence | `partially_exposed` | Metric retrospective/exploratory. |
| E1 P1 B_core/S_B | `NOT_RUN` | H2 chưa adjudicate bằng test A/B. |
| T41 | `BLOCKED_REFERENCE` | Source/timezone/baseline reference còn thiếu. |
| E19 online quality | `NOT_EVALUABLE_YET` | Chưa có cohort Commerce eligible, đủ H=60 và review. |
| Commerce checklist/T42/T43 | PASS trong scope fixture | Không phải production readiness/model validation. |
| Research final decision | `NOT_READY_FOR_FINAL_EVALUATION` | Cần gate/protocol/dữ liệu độc lập để nâng mức kết luận. |

**Một câu kết an toàn khi phản biện:** “Đồ án chứng minh được pipeline dữ liệu và prototype giao dịch/chấm điểm chạy trong phạm vi kiểm thử đã ghi, đồng thời đo được tín hiệu ranking hồi cứu trên Olist. Nhóm chưa chứng minh tính độc lập của test hoặc chất lượng dự báo online, và đã giữ các phần đó ở trạng thái chưa đánh giá thay vì suy diễn từ fixture.”
