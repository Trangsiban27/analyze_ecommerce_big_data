# Báo cáo đồ án Big Data: Olist và dự báo rủi ro đánh giá thấp

**Cập nhật:** 19/12/2026
**Đặc tả nguồn:** [Đề cương nghiên cứu V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md) · [Tiến độ V6](../spec/V6_Tien_Do_2026-12-18.md)

> **Trạng thái bàn giao:** MongoDB/PySpark, R/ML, dashboard nghiên cứu và Commerce MVP sandbox đều có bằng chứng trong repository. BD-09 có một read-only integration run từ approved Mongo snapshot qua Spark Q1–Q7/feature export, frozen XGBoost/R_A, dashboard resolver và authenticated UI; report, acceptance, manifest và parity đã được lưu. Run này không tái ingest CSV hay dựng lại active repair/feature generations, nên strict raw-ingest-to-UI vẫn `PARTIAL`. Đây chưa phải nghiệm thu nghiên cứu độc lập hay production release: protocol `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET`; quyết định nghiên cứu cuối là `NOT_READY_FOR_FINAL_EVALUATION`.

## Tóm tắt

Đồ án dùng dữ liệu Olist Brazil 2016–2018 để xây dựng pipeline lưu trữ, làm sạch, tổng hợp và nghiên cứu khả năng xếp hạng đơn có nguy cơ nhận đánh giá 1–2 sao. Hệ thống kết hợp MongoDB, PySpark, R, các mô hình học máy và giao diện Commerce sandbox. Mục tiêu là chứng minh một quy trình có thể tái lập và tích hợp về kỹ thuật; dự báo lúc đặt hàng được đánh giá hồi cứu trên những đơn có nhãn phù hợp, không phải hiệu quả đã xác nhận trên khách hàng hoặc đơn mới.

Trong phép đo E1 H=60 hiện hành, 13.558 đơn `S_A` có nhãn, tỷ lệ lớp dương là 10,16%. Average Precision (AP) của prevalence baseline là 0,1016; Logistic Regression 0,1725; Random Forest 0,1826; Spark GBT 0,1715; XGBoost 0,1804. Chênh lệch AP XGBoost–Logistic là +0,0079 với cluster-bootstrap 95% CI [-0,0029; +0,0183], chứa 0. Vì vậy kết quả này chưa xác nhận XGBoost vượt Logistic; Random Forest có AP cao nhất trong lần chạy được ghi nhận. Test đã `partially_exposed`, nên mọi metric trên đây là hồi cứu.

Baseline calibration BL-06 dùng xác suất hằng `p_train=0,110883`, fit từ 1.563/14.096 nhãn train H=60 và không dùng prevalence test. Trên cùng test, Brier baseline là 0,091335; Brier sau calibration của Logistic/RF/Spark GBT/XGBoost lần lượt là 0,095305/0,094542/0,093483/0,093352. Spark GBT raw có Brier 0,089312, vì vậy raw và calibrated scores được phân biệt. Đây là phép so sánh descriptive retrospective trên test `partially_exposed`, không dùng để chọn lại model. [BL-06 report](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md)

Quy ước: H=60 là cửa sổ 60 ngày từ lúc đặt đơn. `S_A` gồm đơn đủ thời gian theo dõi, có bằng chứng giao trong H và review hợp lệ trong H. Nhãn chính là 1 nếu review 1–2 sao, 0 nếu 3–5 sao. Vì chỉ đánh giá trên `S_A`, các metric không đại diện cho toàn bộ đơn hàng. AP là diện tích dưới đường precision–recall.

Commerce MVP đã qua checklist 13/13 trong phạm vi chốt; T42 là một isolated sandbox E2E PASS và T43 là 8/8 kiểm tra trên fixture kỹ thuật. Các kết quả này chứng minh luồng/kịch bản đã kiểm chạy được, không chứng minh thanh toán live, production readiness hoặc chất lượng mô hình trên traffic mới.

## 1. Mức đáp ứng yêu cầu đồ án

Đề cương V6 ghi các đầu ra môn học gồm dữ liệu MongoDB, truy vấn/ETL PySpark, thống kê R, tài liệu sửa dữ liệu có log, mã nguồn tái lập, bảng thực nghiệm và prototype cảnh báo. Bảng dưới đánh giá theo bằng chứng đã lưu; đây không phải thang điểm chính thức vì repository không có rubric chấm điểm có trọng số của giảng viên.

| Yêu cầu | Bằng chứng bàn giao | Đánh giá trong phạm vi đã đo |
|---|---|---|
| Dữ liệu và quản trị chất lượng MongoDB | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md); [MongoDB M1–M3](../docs/mongodb_demo.md); [repair examples](../artifacts/v6/research/repair-examples-20261219-v5/report.md) | Pipeline và query/explain read-only chạy trên snapshot đã duyệt; ba mẫu sửa redacted khớp active generation và E9. Không suy rộng sang nguồn dữ liệu khác. |
| ETL và truy vấn bằng PySpark | [Spark demo Q1–Q7](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [lệnh chạy Q1/Q4/Q7](../docs/spark_demo_commands.md) | Run trực tiếp trên 99.441 đơn; bảy query khớp pandas, 18/18 acceptance checks. Một máy/local, không phải benchmark cluster. |
| Nối MongoDB, Spark, R/ML và dashboard (BD-09) | [Integrated read-only run](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/report.md), [Spark → frozen XGBoost/R bridge v3](../artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z/report.md), [protected Research browser acceptance v3](../artifacts/v6/research/bd09-protected-browser-acceptance-20261219-v3/report.md), [runner](../scripts/run_v6_bd09_readonly_integration.py) | Một run mới bắt đầu từ approved Mongo snapshot, chạy Spark Q1–Q7 và export 96.478 feature rows, đưa chính export cùng run qua frozen XGBoost/R_A, rồi xác nhận dashboard resolver/UI hiển thị cùng lineage. XGBoost parity với E1 khớp tuyệt đối trên 13.558 đơn; R_A parity với E8 trong `1e-8`. BD-09 vẫn **PARTIAL**: run không tái ingest CSV hoặc dựng lại active repair/feature generations; canonical E1/E8 không bị ghi lại; Q1–Q7 là output mô tả, không phải predictor. Browser acceptance không lưu raw HTTP status/screenshot và đây không phải independent validation. |
| Thống kê và mô hình trong R | [Bundle phân tích Chương 4](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), gồm mô tả, selection, kiểm định/effect size, GLM, DeLong, bootstrap và session info | Có đầu ra tái lập theo lineage; kết quả liên hệ là hồi cứu, không chứng minh nhân quả. |
| Mô hình và thực nghiệm | E1/E2/E5/E14/E15 cùng các báo cáo H2, E3/E11; kết quả chính được tóm tắt tại §2 | Có số đo và khoảng tin cậy hiện hành; protocol chưa khóa và test đã lộ một phần. H2 chưa adjudicate. |
| MapReduce / hiệu năng dữ liệu | [Bảng E10/E12 chuẩn hóa, lặp và ghi phần cứng](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md), [E10](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md), [E12](../artifacts/v6/research/e12-repeated-20261219-v1/report.md), [E13](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md) | E10 có 3 lượt/engine/scale, parity ở ×1/×2/×5/×10; Spark master `local[*]`. E12 có 3 lượt/cell và 120 median cells; parity ×1, ×2/×5 timing-only. Host một máy Darwin arm64, 12 CPU logic, 24 GiB RAM; không có scale-out claim. E10/E12 dùng workload khác nhau, không so trực tiếp thời gian giữa hai thí nghiệm. |
| Prototype ứng dụng | Commerce checklist 13/13; [T42 E2E](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json), [T43 risk fixture](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json) | Luồng sandbox/fixture trong phạm vi đã chạy đạt; không tương đương production hoặc model validation online. |
| Nguồn và khả năng chạy lại | Các kết quả chính có report và liên kết tới manifest/output/hash tương ứng; [README](../README.md), [MongoDB demo](../docs/mongodb_demo.md), [Spark demo](../docs/spark_demo_commands.md), [BD-09 integration guide](../docs/bd09_readonly_integration.md), [runner](../scripts/run_v6_bd09_readonly_integration.py), [integrated acceptance](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/acceptance.json) | Có lệnh chạy/tiếp tục read-only integration từ approved snapshot và hướng dẫn đối chiếu output. Spark feature → frozen XGBoost/R replay và dashboard provenance được nối trong cùng run; chưa có lệnh/run tái tạo raw ingest, repair/feature generations và toàn bộ mô hình canonical từ đầu. |

## 2. Kết quả nghiên cứu hiện hành

Các metric trong mục này được ghi là **retrospective** theo phân loại V6. Chúng mô tả các run đã có, không được diễn giải thành hold-out độc lập, tiền đăng ký hoặc hiệu quả triển khai.

### 2.1. E1 — xếp hạng rủi ro trước giao hàng, H=60

| Mô hình | AP |
|---|---:|
| Baseline prevalence | 0,1016 |
| Logistic Regression | 0,1725 |
| Random Forest | **0,1826** |
| Spark GBT | 0,1715 |
| XGBoost | 0,1804 |

Mẫu có 13.558 đơn `S_A` đủ nhãn, trong đó 1.377 positive. XGBoost–Logistic có ΔAP `+0,0079`, cluster-bootstrap 95% CI `[-0,0029; +0,0183]`; khoảng tin cậy chứa 0. Kết luận phù hợp là các mô hình xếp hạng tốt hơn baseline trong cohort này, nhưng chưa có bằng chứng xác nhận XGBoost tốt hơn Logistic. [E1 report](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md) · [R paired analysis](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md)

Bảng so sánh cặp đầy đủ cho XGBoost–LR/RF/GBT gồm ΔAP, ΔROC-AUC, ΔRecall@5%, ΔBrier và CI đã được đóng gói trong [baseline comparison CSV](../artifacts/v6/research/baseline-comparison-v6/baseline_comparison_v6.csv). XGBoost−RF ΔAP là `-0,0023` (paired cluster-bootstrap 95% CI `[-0,0084; +0,0043]`), nên không có bằng chứng xác nhận AP khác biệt giữa hai mô hình. XGBoost không được gọi là mô hình đứng đầu; chi tiết về model IDs, phương pháp CI và giải thích giới hạn xem tại [§7.2.1 của đề cương](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md#721-e1-giao-thức-chi-tiết) và [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md#841-vì-sao-chọn-xgboost-nếu-random-forest-ap-cao-hơn).

### 2.2. E2 — so sánh các nhánh xử lý dữ liệu

Raw và R1 có cùng AP `0,1817`. R1+R2 đạt AP `0,1804`, chênh `-0,0013` so với R1 (95% CI `[-0,0048; +0,0021]`). Trong phép đo đó, Brier giảm `0,0012`, còn F1 giảm `0,0112` (95% CI `[-0,0235; -0,0002]`). Đây là so sánh các nhánh pipeline, không cô lập tác động nhân quả của riêng từng luật repair: Raw/R1 được fit và hiệu chỉnh lại, còn R1+R2 dùng dự đoán E1 đã lưu. Kết quả không chứng minh repair luôn cải thiện mô hình. [E2 report](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md)

### 2.3. H2 — thông tin sau giao hàng

Trên `val_tune` của `S_B`, A_core AP là `0,1663`; thêm `delivery_days` AP là `0,1830`; ΔAP `+0,0168`, với cluster-bootstrap CI `+0,0039` đến `+0,0295`. Đây là run development-only và `val_tune` đã tham gia chọn cấu hình; **H2 chưa được adjudicate**, không có kết luận xác nhận từ test. [H2 report](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md)

### 2.4. Kết quả bổ trợ và benchmark

- **E5:** XGBoost AP random `0,2517`, temporal `0,1804`. Random train chứa 70,39% nhãn của temporal test; cohort, maturity và cỡ train khác nhau. Đây là chênh lệch mô tả, không thể quy riêng cho temporal decay. [E5](../artifacts/v6/research/e5-retrospective-h60-v2/report.md)
- **E10:** trên các scale local được đo, Spark chậm hơn pandas ở ×1 (median `0,1808s` so với `0,0328s`) và ×10 (`0,1886s` so với `0,0922s`). Runtime Spark `local[*]`; không tuyên bố Spark nhanh hơn hoặc scale-out trên cấu hình này. [E10 lặp](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md)
- **E12:** bốn engine MapReduce có parity tại ×1 trong cả ba lượt; ×2/×5 là timing-only. Có 120 median cells, ba lượt/cell trên một host; không chứng minh scale-out. [E12 lặp](../artifacts/v6/research/e12-repeated-20261219-v1/report.md)
- **E13:** H9 đạt ngưỡng benchmark ở cả hai lượt local. Tại 100 concurrent, Redis warm đạt 319 RPS và p95 413 ms ở lượt 1; lượt 2 đạt 183 RPS và p95 1.154 ms. Độ dao động này không đủ để gọi là SLO hay bảo đảm tải production. [E13](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md)
- **R:** mô hình R_A ghi nhận `multi_seller` OR 3,59 (95% CI [2,65; 4,87]); trong R_B, `delivery_weeks` OR 1,38 mỗi tuần (95% CI [1,28; 1,49]). Đây là liên hệ hồi cứu trong cohort có nhãn, không phải nguyên nhân. [Bundle Chương 4](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md)
- **Ablation/SHAP:** E3 retrospective ghi nhận bỏ nhóm thành phần giỏ hàng làm ΔAP `-0,0506` (95% cluster CI `[-0,0650; -0,0393]`). SHAP và ablation đo các đại lượng khác nhau; E11 độ ổn định SHAP chỉ là development-only. [E3](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) · [E11](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md)
- Các kết luận RQ/H được tổng hợp trong §8 của [đề cương V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md#chương-8-kết-luận-giới-hạn-và-hướng-phát-triển).

### 2.5. Đối chiếu nghiên cứu cùng chủ đề

P1 Madane & Azeroual là đối chiếu gần nhất: cùng Olist/nhãn 1–2 sao, có at-order model và temporal holdout; RF báo ROC-AUC 0,611, PR-AUC 0,181, Brier 0,087 trên test 24.771 đơn. V6 RF báo AUC 0,5939, AP 0,1826, Brier 0,0945 trên 13.558 đơn `S_A`, H=60. Do PR-AUC và AP chưa được chứng minh cùng cách tính, quần thể/split/maturity khác, các số được đặt cạnh để tham khảo chứ không dùng kết luận thắng/thua. P1 in-fulfillment model có actual delivery/delay fields và không tương ứng E1 A_core. [P1 publisher source](https://www.mdpi.com/2673-6470/6/3/57).

P2 Orman dùng cùng mapping review 1–2/3–5, stratified random 80:20 (test N=21.690) và predictors có order status/fulfillment. Full text xác định đây là phân loại hồi cứu ở giai đoạn giao dịch, không phải dự báo trước giao hàng, real-time hay early-warning; bài không nêu cutoff as-of theo giờ/ngày cụ thể. GRU-LSTM có recall/F1 lớp dissatisfied 0,1435/0,2414; Table 13 báo ROC-AUC 0,5625 và PR-AUC/AP 0,2308 tại prevalence 0,1539. AP này không phải head-to-head với V6 vì split, quần thể và thời điểm/feature contract khác nhau. [P2 publisher full text](https://www.sciencedirect.com/science/article/pii/S2590005626004765). Bảng claim–nguồn và caveat tại [evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md).

## 3. Hệ thống đã xây dựng

```text
Olist CSV
   └─ ingest vào MongoDB raw
        └─ PySpark audit / repair / label / feature
             ├─ Parquet và read models MongoDB
             ├─ R: thống kê, mô hình giải thích, CI và báo cáo
             └─ ML: train/evaluate hồi cứu và artifacts

Commerce sandbox ── checkout/order events ── scoring fixture/API
        └─ Admin review, audit và monitoring (theo fixture đã nghiệm thu)
```

Phạm vi bao gồm dữ liệu Olist, repair/read models, truy vấn Spark, các phân tích R/ML, MapReduce benchmark, API/Web research và luồng Commerce sandbox. Commerce checkout và scoring fixture là bằng chứng tích hợp kỹ thuật độc lập với bằng chứng chất lượng dự báo offline.

Để khởi động demo, xem các lệnh và điều kiện môi trường trong [README](../README.md). Các lệnh Compose cần Docker Desktop; dữ liệu seed cần các CSV tương ứng. Không commit file `.env` hoặc mật khẩu demo vào báo cáo.

## 4. Acceptance Commerce và trạng thái AI

| Hạng mục | Kết quả | Phạm vi kết luận |
|---|---|---|
| Commerce MVP checklist | 13/13 VERIFIED theo checklist đã chốt | Chỉ xác nhận tiêu chí MVP đã nêu. |
| T33 webhook replay | 10/10 checks trong run đã lưu | Không phải kiểm thử gateway thanh toán thật. |
| T42 isolated E2E | PASS, `error_count=0` | Một sandbox run: checkout → payment sandbox → fulfillment → review; không phải tải/production test. |
| T43 AI integration fixture | 8/8 technical fixture checks | Chứng minh đường kỹ thuật đã kiểm; điểm giữ trạng thái experimental. |
| T41 / E19 online quality | `BLOCKED_REFERENCE` / `NOT_EVALUABLE_YET` | Chưa có baseline tham chiếu đủ thẩm quyền và cohort đơn mới có review trưởng thành H=60. |

Olist là snapshot cố định; không thể tạo dữ liệu đơn mới bằng cách chờ thêm 60 ngày. Vì vậy không báo AP/Brier online từ fixture hoặc đơn chưa đủ điều kiện. `EVALUATED_V6` không phải điều kiện để gọi MVP kỹ thuật hoàn tất theo quyết định phạm vi đã ghi, nhưng vẫn cần gate riêng nếu phát hành bundle nghiên cứu đã đánh giá.

## 5. Giới hạn và cách diễn giải

1. **Độc lập nghiên cứu:** formal protocol là `draft`; test `partially_exposed`. Khoảng tin cậy mô tả bất định lấy mẫu có điều kiện theo run, không khôi phục tính độc lập hay loại bỏ selection bias.
2. **Quần thể có nhãn:** E1 đánh giá đơn giao và có review hợp lệ trong H; metric không đại diện mọi đơn đặt hàng.
3. **H2:** kết quả hiện có là development-only; không có phép đo test A/B đã adjudicate.
4. **Timestamp:** timestamp Olist được xử lý như calendar-naive; chưa có xác nhận có thẩm quyền về timezone nguồn. `America/Sao_Paulo` là quy ước cohort tháng E19, không phải attestation nguồn.
5. **T41/E19:** thiếu baseline V3 có thẩm quyền/đối chiếu lịch đủ điều kiện; chất lượng dự báo online chưa đo được.
6. **Big Data benchmark:** E10/E12/E13 chạy local trên một host. Nhân bản dữ liệu không thay thế kiểm thử cluster nhiều node, recovery hay production SLO.
7. **Commerce:** sandbox không phải PSP thật, production security review, tuân thủ pháp lý, vận hành liên tục hay bằng chứng model quality.
8. **R/SHAP:** kết quả quan sát và attribution không chứng minh nguyên nhân hoặc tác động của can thiệp kinh doanh.

## 6. Kết luận và việc cần cải thiện

Đồ án có bằng chứng về các thành phần chính mà đề cương môn học yêu cầu: MongoDB, PySpark, R, mã nguồn, thực nghiệm và prototype. Kết luận phù hợp với bằng chứng hiện tại là: các mô hình cho AP cao hơn baseline trong cohort hồi cứu được đo; chưa xác nhận XGBoost vượt Logistic; `delivery_days` có tín hiệu trên development nhưng H2 chưa adjudicate; benchmark hiện không chứng minh lợi thế Spark về tốc độ; Commerce MVP chạy trong các luồng sandbox/fixture đã kiểm.

Các việc cải thiện có giá trị cao nhất trước khi nộp:

1. Trước khi nộp, đối chiếu báo cáo/slide với mẫu trích dẫn và rubric chính thức của lớp; repository có crosswalk nghiên cứu Chương 1 nhưng không có file rubric/slide chấm điểm để xác nhận định dạng và trọng số.
2. Dùng metric V6 và caveat của báo cáo này thay cho các bảng kết quả legacy trong slide/bản nộp; không trộn hai bộ đánh giá.
3. Chuẩn bị demo từ [README](../README.md), lưu ảnh/video hoặc checklist buổi chạy thực tế, ghi phiên bản commit và môi trường.
4. Giữ nguyên nhãn retrospective/draft/partially exposed. Không đổi thành “độc lập”, “đã xác nhận” hoặc “production-ready” nếu chưa có gate mới.
5. Nếu muốn kết luận H1/H2 hoặc chất lượng online, cần protocol mới được khóa trước khi mở test và dữ liệu độc lập/Commerce đủ H=60; dữ liệu Olist snapshot hiện tại không đáp ứng điều kiện đó.

**Không thể tính điểm số chính thức từ repository hiện có:** chưa có rubric có trọng số hoặc nhận xét trực tiếp của giảng viên. Mức điểm chỉ nên ước lượng sau khi đối chiếu báo cáo/slide với rubric chính thức; trạng thái kỹ thuật hoàn thành không đồng nghĩa điểm nghiên cứu.

## Tài liệu và artifact chính

- [Đề cương V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md)
- [Tiến độ V6](../spec/V6_Tien_Do_2026-12-18.md)
- [Hướng dẫn chạy dự án](../README.md)
- [Chương 2 — MongoDB và lineage](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md)
- [Chương 3 — Q1–Q7 PySpark](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md)
- [Chương 4 — phân tích R](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md)
- [Chương 7 — hình và bằng chứng](../artifacts/v6/research/chapter-7-figures-20261218-v1/report.md)
