# Báo cáo tổng hợp kết quả đề tài Olist V6

**Tên đề tài:** Xây dựng website thương mại điện tử tích hợp Big Data và XGBoost để dự báo sớm rủi ro khách hàng đánh giá thấp
**Phiên bản tổng hợp:** V6
**Ngày cập nhật:** 20/12/2026
**Phạm vi báo cáo:** hệ thống Commerce MVP, pipeline dữ liệu Big Data, nghiên cứu hồi cứu, kết quả đánh giá, bằng chứng nghiệm thu và giới hạn hiện tại.
**Trạng thái nghiên cứu:** `RETROSPECTIVE` · test=`partially_exposed` · protocol=`draft`.

## 1. Tóm tắt điều hành

Đề tài xây dựng một nền tảng thương mại điện tử demo dùng bộ dữ liệu Olist Brazil để minh họa toàn bộ vòng đời dữ liệu: lưu trữ nhiều bảng trong MongoDB, làm sạch và tổng hợp bằng PySpark, tạo read model phục vụ ứng dụng, đồng thời phát triển nhánh nghiên cứu R/XGBoost dự báo khả năng khách hàng để lại đánh giá thấp. Hệ thống cũng có luồng cửa hàng, giỏ hàng, checkout sandbox, quản trị đơn hàng, phân quyền và các API thống kê/nghiên cứu.

Kết quả đạt được gồm hai nhóm cần phân biệt:

1. **MVP kỹ thuật Commerce:** 13/13 nhóm chức năng được đánh dấu `VERIFIED` theo tiêu chí runtime/API đã chốt. Các luồng chính gồm mua hàng sandbox, quản trị danh mục, giao nhận, review, RBAC, giám sát rủi ro và Research workspace.
2. **Nghiên cứu V6:** đã có cohort, pipeline, mô hình, phân tích thống kê, benchmark Big Data, so sánh baseline/văn liệu và bộ artifact truy vết. Ước lượng tiến độ nội bộ được để ở phụ lục và tracker, không dùng như điểm chất lượng khoa học. Nghiên cứu **chưa sẵn sàng cho đánh giá cuối cùng độc lập**: protocol còn `draft`, test `partially_exposed`, chưa có đánh giá online đủ điều kiện và một số thí nghiệm vẫn mở.

Kết quả hồi cứu không chứng minh hệ thống dự báo online đã đạt chất lượng vận hành. Trên test hiện tại, Random Forest có AP cao nhất trong bốn mô hình, còn chênh lệch XGBoost–Logistic không có ý nghĩa rõ theo paired cluster bootstrap. Vì vậy báo cáo không kết luận XGBoost là mô hình thắng.

## 2. Mục tiêu và câu hỏi nghiên cứu

### 2.1 Mục tiêu

- Xây dựng website thương mại điện tử có thể duyệt sản phẩm, đặt đơn và theo dõi vòng đời đơn hàng.
- Thiết kế luồng dữ liệu Olist gồm raw, repaired/clean, feature và read model.
- Dùng MongoDB và PySpark để minh họa lưu trữ, xử lý phân tán theo framework và kiểm tra tính đúng đắn của kết quả.
- Xây dựng bài toán hồi cứu dự báo đơn hàng có review 1–2 sao trong một khoảng quan sát cố định, với feature chỉ có tại thời điểm checkout.
- So sánh XGBoost với Logistic Regression, Random Forest và Spark GBT; báo cáo metric, bất định, phân tích R và giới hạn sử dụng.
- Tích hợp kết quả nghiên cứu vào API/workspace có kiểm soát RBAC, provenance và trạng thái dữ liệu.

### 2.2 Câu hỏi nghiên cứu

Đề cương V6 bao phủ chín câu hỏi RQ1–RQ9. Theo nhóm chủ đề, chúng tập trung vào:

| Nhóm | Nội dung câu hỏi |
|---|---|
| RQ1–RQ3 | Đặc điểm dữ liệu/nhãn, tín hiệu gắn với đánh giá thấp và khả năng dự báo từ feature hợp lệ tại checkout. |
| RQ4–RQ6 | So sánh mô hình, vai trò nhóm feature, độ nhạy với horizon/cách định nghĩa nhãn và cách chia dữ liệu. |
| RQ7 | Khả năng diễn giải, phân tích thống kê và đối chiếu với nghiên cứu liên quan. |
| RQ8 | Khả năng tích hợp kỹ thuật vào luồng đơn hàng sandbox, bảo vệ quyền truy cập và fail-open khi scoring không khả dụng. |
| RQ9 | Khả năng theo dõi dữ liệu, provenance, readiness và trạng thái vận hành qua API/workspace. |

RQ1–RQ7 là các câu hỏi nghiên cứu dữ liệu/thống kê/mô hình. RQ8–RQ9 chủ yếu được trả lời bằng bằng chứng triển khai kỹ thuật. Các giả thuyết H1–H6 thuộc phân tích hồi cứu; không đặt giả thuyết nhân quả H7.

## 3. Dữ liệu, cohort và thiết kế đánh giá

### 3.1 Nguồn dữ liệu

Nghiên cứu dùng snapshot công khai Olist Brazil giai đoạn 2016–2018, gồm chín CSV. Một số quy mô chính sau repair:

| Bảng/đối tượng | Số dòng được ghi nhận |
|---|---:|
| Orders | 99.441 |
| Order items | 112.650 |
| Payments | 103.886 |
| Clean orders | 99.441 |
| Clean products | 32.951 |
| Clean sellers | 3.095 |
| Clean geo ZIP | 19.011 |
| Clean geo city | 6.343 |
| Repair log | 16 |
| Order feature rows | 96.478 |

Các phép nối bảng chi tiết được thiết kế theo hướng tổng hợp các bảng con trước khi join để tránh nhân dòng và sai lệch tổng tiền. Có kiểm tra khóa, cardinality, số lượng, thời gian và các trường hợp lỗi; ví dụ repair được mô tả trong [báo cáo repair examples](../artifacts/v6/research/repair-examples-20261219-v5/report.md).

### 3.2 Nhãn và cohort E1

- **Horizon:** H=60 ngày.
- **Nhãn:** đánh giá đầu tiên hợp lệ trong horizon; 1–2 sao là positive (rủi ro đánh giá thấp), 3–5 sao là negative.
- **S_A:** cohort đơn giao trong H và có review hợp lệ trong H.
- **Cohort chính:** 25.844 đơn ứng viên; 13.868 đơn trưởng thành; 13.558 đơn có nhãn; 1.377 positive và 12.181 negative.
- **Tỷ lệ positive:** khoảng 10,156%.
- **Chia dữ liệu:** temporal split theo protocol/artifact. Test đã được xem trong các phân tích hồi cứu, nên trạng thái independence là `partially_exposed`.
- **Coverage:** 13.868/25.844 = 53,66% ứng viên trưởng thành; 13.558/25.844 = 52,46% ứng viên vào S_A; 13.558/13.868 = 97,76% đơn matured có nhãn S_A.

Snapshot là dữ liệu lịch sử cố định, không có stream đơn hàng mới để chờ theo dõi 60 ngày. Vì vậy H=60 ở đây là horizon hồi cứu, không phải bằng chứng đánh giá online hoặc prospective.
Đơn trưởng thành nhưng không có review hợp lệ trong H không được tự gán nhãn tốt; nhãn để null/không vào S_A. Các số liệu cohort bên dưới chỉ áp dụng cho đơn được giao và có review hợp lệ trong H.

| Flow test E1 | Số đơn | Tỷ lệ / mẫu số | Diễn giải |
|---|---:|---:|---|
| Ứng viên temporal test | 25.844 | 100% | Candidate orders trước điều kiện maturity/selection. |
| Chưa matured tại cutoff | 11.976 | 46,34% ứng viên | `RIGHT_CENSORED`; chưa có đủ cửa sổ H=60. |
| Đã matured | 13.868 | 53,66% ứng viên | Nhóm có đủ thời gian quan sát H. |
| Delivery chưa quan sát được tại cutoff | 214 | 1,54% matured | `DELIVERY_UNOBSERVED_AT_EVAL`; không đồng nhất với thiếu review. |
| Giao sau H | 11 | 0,08% matured | `DELIVERED_AFTER_H`, không thỏa điều kiện giao trong horizon. |
| Thiếu review hợp lệ trong H | 85 | 0,61% matured | `MISSING_REVIEW_IN_H`. |
| Tổng loại khỏi S_A trong matured | 310 | 2,24% matured | 214 + 11 + 85; không gán toàn bộ là thiếu review. |
| Vào S_A và có nhãn | 13.558 | 97,76% matured | 1.377 positive, 12.181 negative. |

Các nhóm selection loại trừ và nhãn không chồng lắp theo cohort coverage. Bảng có thể nạp lại nằm ở [cohort_flow_h60.csv](cohort_flow_h60.csv); nguồn là [E1 cohort coverage](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/cohort_coverage.csv).

### 3.3 Nguồn, lineage và giới hạn timestamp

Acceptance kỹ thuật mới nhất dùng source run `ca33f828ff3540c19b26aa22150a56ef`, data version `1`, digest `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5`, stage `REPAIRED`, approval `APPROVED`. Protocol E1/E8 gắn với SHA-256 `a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361`.

Các báo cáo R/benchmark trước đó có source run `f35607e5ab324790989cc982bf8697b0` và digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`. Đây là lineage ID/digest khác; tuy nhiên hash của chín CSV snapshot trùng nhau. Báo cáo phân biệt hai run, không coi chúng là cùng một run.

Timestamp trong nguồn không có attestation timezone. `America/Sao_Paulo` chỉ là quy tắc bucketing cohort theo tháng đã chọn cho phân tích, không xác nhận timezone của dữ liệu gốc. T41 giữ `BLOCKED_REFERENCE`.

## 4. Kiến trúc và quy trình dữ liệu

```mermaid
flowchart LR
  CSV[Olist snapshot: 9 CSV] --> Raw[MongoDB raw + source manifest]
  Raw --> Repair[PySpark repair / quality checks]
  Repair --> Feature[Clean features: 96,478 rows]
  Feature --> Views[Mongo read models]
  Views --> Commerce[Commerce APIs / thống kê]
  CSV --> Cohort[G0 cohort và temporal split]
  Cohort --> Models[G1: LR, RF, Spark GBT, XGBoost]
  Models --> E1[E1 hồi cứu: metric và CI]
  CSV --> RStats[Phân tích R / E8]
  E1 --> Research[Research API/workspace]
  RStats --> Research
  Raw --> Research
```

Pipeline Big Data phục vụ dữ liệu clean/features/read models và các API thống kê. Nhánh E1/E8 dùng cùng snapshot CSV đã đăng ký làm nguồn để tạo cohort checkout-time. Nhánh mô hình không lấy các feature hậu mua hàng từ clean feature collection, vì chúng có thể gây temporal leakage. Do đó lineage hội tụ ở source root đã duyệt; không tuyên bố rằng post-purchase Spark features được dùng để huấn luyện mô hình checkout-time.

### Thành phần chính

- **MongoDB:** raw collections, registry/manifest, repair outputs, feature/read models và dữ liệu ứng dụng.
- **PySpark:** kiểm tra/làm sạch, feature/read-model generation và các workload Q1–Q7/J1–J4.
- **Python ML:** cohort/split, Logistic Regression, Random Forest, XGBoost và orchestration cho Spark GBT.
- **R:** thống kê mô tả, kiểm định, effect size, GLM/ordinal diagnostics và diễn giải.
- **Commerce/API:** storefront, order, payment sandbox, Admin, monitoring, research và stats endpoints.
- **RBAC/audit:** quyền theo role và scope; quyết định duyệt source có audit/provenance.

## 5. Chức năng sản phẩm và MVP

MVP có 13 nhóm chức năng được nghiệm thu ở phạm vi runtime/API đã thống nhất. Chi tiết và bằng chứng được lưu trong [đặc tả Commerce MVP](../spec/Commerce_MVP_V6_Chot_2026-12-17.md).

| # | Nhóm chức năng | Kết quả đạt được |
|---:|---|---|
| 1 | Cửa hàng và danh mục | Duyệt danh mục, tìm/lọc, phân trang SPA với page size 10/20/50, xem chi tiết sản phẩm. |
| 2 | Tài khoản khách hàng | Đăng ký/đăng nhập, hồ sơ, địa chỉ; quyền truy cập gắn với chủ sở hữu. |
| 3 | Giỏ hàng và checkout | Thêm/sửa/xóa mặt hàng, quote tiền hàng/vận chuyển và tạo đơn sandbox. |
| 4 | Thanh toán sandbox | Xử lý callback/webhook có HMAC, kiểm tra replay/conflict và đối soát trạng thái đơn/thanh toán. |
| 5 | Lịch sử và chi tiết đơn | Khách hàng xem đơn của mình, trạng thái và lịch sử; chặn truy cập chéo tài khoản. |
| 6 | Fulfillment/Staff | Phân công Staff trong phạm vi được cấp, cập nhật trạng thái giao hàng và audit actor. |
| 7 | Review sau giao | Chỉ nhận review hợp lệ sau DELIVERED; kiểm tra owner và xử lý replay idempotent. |
| 8 | Admin catalog/inventory | Tạo/sửa sản phẩm và tồn kho, stale-write rejection, audit thay đổi. |
| 9 | AI shadow/fail-open | Scoring kỹ thuật chạy dạng shadow; lỗi bundle/scorer không chặn checkout. Đây không phải xác nhận chất lượng mô hình. |
| 10 | Admin risk workspace | Hàng đợi, lọc, chi tiết/ranking và hiển thị score theo quyền. |
| 11 | RBAC, audit, data isolation | Phân vai Customer/Staff/Admin/Researcher, quyền scope và audit; API ngoài scope bị từ chối. |
| 12 | Monitoring Commerce | Theo dõi queue/retry, provenance, input kind và maturity của nhãn; fixture không bị tính thành nhãn đủ điều kiện. |
| 13 | Research workspace | Đọc dữ liệu nghiên cứu Olist đã duyệt trong scope chung, có API provenance/hash verification và quyền Researcher. |

**RBAC:** role `ADMIN` không tự động bao gồm quyền `RESEARCHER`. Research endpoint cần quyền Research; tài khoản có cả hai role mới dùng được cả Admin và Research workspace. Reader Olist bị giới hạn vào allowlist/view đã duyệt; truy vấn ngoài scope bị từ chối.

**Kiểm thử kỹ thuật liên quan:** T42 isolated Commerce E2E PASS; T33 webhook acceptance 10/10; T43 technical fixture 8/8. Các fixture xác nhận hành vi kỹ thuật, không phải chất lượng dự báo ngoài mẫu.

## 6. Kết quả mô hình và giả thuyết

### 6.1 E1: baseline và mô hình

Metric dưới đây thuộc E1 hồi cứu H=60 trên cohort n=13.558, source run `ca33f828ff3540c19b26aa22150a56ef`, protocol SHA `a5ad0f45…368d0361`. **Trạng thái:** `RETROSPECTIVE`, protocol `draft`, test `partially_exposed`. Brier raw và calibrated được tách riêng; constant probability được fit từ prevalence train, không dùng test để fit. Model IDs, split và metric đầy đủ nằm trong [bảng CSV](baseline_comparison_final.csv) và [báo cáo baseline A01/A02](Baseline_Comparison_V6_Final.md).

| Mô hình | AP | ROC-AUC | Precision@5% | Recall@5% | Brier raw | Brier calibrated | F1 threshold khóa |
|---|---:|---:|---:|---:|---:|---:|---:|
| Constant train prior | 0,10156 | 0,50000 | N/A* | N/A* | 0,09134 | 0,09134 | 0,18440** |
| Logistic Regression | 0,17248 | 0,58510 | 0,26549 | 0,13072 | 0,24838 | 0,09531 | 0,18526 |
| Random Forest | **0,18263** | **0,59386** | **0,28614** | **0,14089** | 0,23399 | 0,09454 | **0,22888** |
| Spark GBT | 0,17148 | 0,58673 | **0,28614** | **0,14089** | **0,08931** | 0,09348 | 0,19668 |
| XGBoost | 0,18037 | 0,58778 | 0,27581 | 0,13580 | 0,24071 | **0,09335** | 0,21956 |

`*` Constant cho cùng một score trên mọi đơn, nên không tạo thứ hạng top 5% có ý nghĩa. Không đưa precision/recall do chúng sẽ phụ thuộc vào cách phá ties. `**` Thresholded F1 được giữ để minh bạch về đầu ra E1; constant không phải model xếp hạng rủi ro.

Random Forest có AP và ROC-AUC điểm cao nhất trong bốn model; XGBoost có calibrated Brier thấp nhất trong bốn model. Tuy nhiên constant train-prior baseline có Brier test 0,09134, thấp hơn Brier calibrated của cả bốn model. Không có cơ sở để tuyên bố XGBoost tốt nhất trên mọi metric hoặc calibration tốt hơn constant.

Các paired cluster bootstrap dùng cùng 13.558 order/label và 13.418 customer/review clusters, 1.000 draws, seed 42. Kết quả chi tiết: [E1/XGBoost−Logistic](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/paired_cluster_bootstrap.csv) và [XGBoost so với ba model baseline](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/pairwise_cluster_bootstrap.csv).

| Chênh AP | Δ (XGBoost − baseline) | CI 95% | Kết luận trong lần chạy hồi cứu |
|---|---:|---:|---|
| Logistic Regression | +0,007893 | [−0,002858; +0,018314] | Chứa 0; chưa đủ bằng chứng XGBoost vượt Logistic. |
| Random Forest | −0,002251 | [−0,008565; +0,004362] | Chứa 0; điểm AP cao hơn ở RF, chênh lệch chưa xác nhận. |
| Spark GBT | +0,008896 | [+0,000920; +0,016883] | CI nằm trên 0 trong phép so sánh hồi cứu này; cần giữ caveat exposure/protocol. |
| Constant train prior | +0,078810 | Không ước lượng | Mốc AP bằng prevalence; không xếp hạng đơn nên không có paired ranking CI. |

Các CI AP pairwise chưa hiệu chỉnh multiple comparisons. CI trên Spark GBT là kết quả hồi cứu có điều kiện theo model/cohort; không dùng làm tuyên bố confirmatory vì protocol `draft` và test `partially_exposed`.

### 6.2 Các thí nghiệm liên quan

E2, H2, E3, E5, E14, E15 và kết quả R ở §6.3 trỏ tới các artifact của source run `f35607e5ab324790989cc982bf8697b0`, khác ID/digest với run E1/BD-09 `ca33…` ở §6.1/§8. Hai source generation có cùng hash của chín CSV, nhưng kết quả ở đây vẫn được gắn theo lineage riêng; không mô tả như một run ID duy nhất.

| Thí nghiệm | Kết quả quan sát | Cách diễn giải |
|---|---|---|
| E2: repair/feature tiers | AP raw và R1 đều 0,1817; R1+R2 0,1804; ΔAP −0,0013, CI `[-0,0048; 0,0021]`. Brier cải thiện 0,0012 nhưng F1 giảm 0,0112, CI `[-0,0235; -0,0002]`. | Không kết luận repair luôn làm mô hình tốt hơn; xem [E2 report](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md). |
| H2 development | A_core AP 0,1663; thêm delivery_days 0,1830; Δ +0,0168, cluster CI `[0,0039; 0,0295]` tại `val_tune`. | Chỉ là development feasibility; H2 chưa adjudicate trên test. |
| E3 basket ablation | Bỏ basket composition làm AP giảm 0,0506, CI `[-0,0650; -0,0393]`. | Kết quả hồi cứu/ablation, không phải tác động nhân quả. |
| E5 random vs temporal split | Random XGB AP 0,2517; temporal 0,1804; random train có 9.543 nhãn thuộc temporal test, bằng 70,39% nhãn S_A của temporal test. Hai cohort, maturity và quy mô train khác nhau. | Chỉ là chênh lệch mô tả; không quy toàn bộ cho temporal decay và không dùng random result làm ước lượng triển khai. |
| E14 feature tier | A_core 0,1804; A_extended 0,1864; Δ 0,0060, CI `[-0,0022; 0,0152]`. | CI chứa 0; A_extended còn dựa trên giả định snapshot tĩnh. |
| E15 horizon/label | H=60 được chọn theo coverage rule trên development; H=30 không đạt coverage, H=90 thiếu positive ở val_tune. First-vs-last review đổi 2/13.558 nhãn, ΔAP −0,0008, CI `[-0,0026; 0]`. | Lựa chọn hồi cứu có quy tắc; không biến thành theo dõi online. |

**Tình trạng giả thuyết:** H1 chưa được xác nhận vì CI 95% của chênh lệch AP XGBoost−Logistic `[-0,002858; +0,018314]` **chứa 0**; hiện chưa đủ bằng chứng kết luận XGBoost vượt Logistic. H2 chỉ có kết quả development, chưa adjudicate. Các giả thuyết còn lại cần đọc theo status matrix của Chương 7/8; “chưa đủ điều kiện” không đồng nghĩa “đã bác bỏ”.

### 6.3 Phân tích thống kê R

R pipeline có thống kê mô tả, Spearman, Mann–Whitney, Kruskal–Wallis/Dunn-Holm, chi-square/Fisher/Cramér’s V, GLM với cluster-robust CI và ordinal diagnostic. Ba liên hệ tiêu biểu trên n=13.558 và 13.418 customer/review clusters:

| Yếu tố/liên hệ | OR | CI 95% | Diễn giải |
|---|---:|---:|---|
| `multi_seller` | 3,592 | `[2,651; 4,868]` | Liên hệ với odds review thấp trong cohort đã phân tích. |
| `item_count` | 1,514 | `[1,380; 1,661]` | Liên hệ thống kê; cách scale biến theo model report. |
| RJ so với SP | 1,382 | `[1,160; 1,648]` | Liên hệ giữa nhóm địa lý và outcome trong mẫu. |

Đây là liên hệ quan sát, không phải quan hệ nhân quả. Chọn lọc vào S_A và giới hạn dữ liệu snapshot ảnh hưởng khả năng khái quát.

### 6.4 Published results vs V6

P1 là nghiên cứu gần nhất về nhiệm vụ vì dùng Olist, ngưỡng review thấp và có feature tier at-order. P2 dùng cùng cách gộp điểm 1–2 sao so với 3–5 sao nhưng giữ `order_status`/thông tin transaction-stage và dùng random split. Nguồn phương pháp/kết quả được đối chiếu tại [evidence matrix P1/P2/V6](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md); liên kết dưới đây trỏ trực tiếp tới publisher.

| Nghiên cứu/model | Target và thời điểm dự báo | Quần thể/split | Kết quả được paper/V6 báo cáo | Mức so sánh |
|---|---|---|---|---|
| P1 — Madane & Azeroual (2026), *Value, Risk, and Recoverability: An Interpretable Order-Level Prioritization Framework for Service Recovery in E-Commerce*, RF at-order; DOI `10.3390/digital6030057` | Olist review ≤2; feature tại thời điểm đặt đơn | Temporal test 24.771 đơn; prevalence 10,0% | ROC-AUC 0,611; PR-AUC 0,181; Brier 0,087. [P1 publisher, Table 5](https://www.mdpi.com/2673-6470/6/3/57) | **Partially comparable:** cùng dataset/task gần và at-order framing; cohort/maturity/split khác, PR-AUC không mặc định bằng V6 AP. |
| P1 — cùng bài trên, calibrated Gradient Boosting at-order | Cùng target, chỉ dùng order-time tier | Cùng P1 temporal test | ROC-AUC 0,609; PR-AUC 0,178; Brier 0,084. [P1 publisher, Table 5](https://www.mdpi.com/2673-6470/6/3/57) | **Partially comparable:** thuật toán/calibration không trùng Spark GBT của V6; không so hạng trực tiếp. |
| P2 — Orman (2026), *Hybrid deep learning for e-commerce customer satisfaction classification*, GRU-LSTM dissatisfied class; DOI `10.1016/j.array.2026.101153` | Review 1–2 vs 3–5; retrospective transaction-stage, giữ `order_status`; paper không nêu clock-level as-of timestamp | 108.449 observations; stratified random 80:20, test 21.690; SMOTE chỉ train; prevalence lớp dissatisfied 0,1539 | ROC-AUC 0,5625; PR-AUC/AP 0,2308; precision 0,7603; recall 0,1435; F1 0,2414. [P2 publisher full text, Tables 10/13](https://www.sciencedirect.com/science/article/pii/S2590005626004765) | **Not directly comparable:** population/split/feature timing khác; threshold recall/F1 cũng không phải V6 Recall@5%. Không gọi P2 là early-warning. |
| V6 — Random Forest | Review 1–2 vs 3–5; A_core intended at checkout, H=60 | S_A 13.558 đơn; temporal test; prevalence 10,156%; partially exposed | AP 0,18263; ROC-AUC 0,59386; Brier calibrated 0,09454 | **Partially comparable** với P1 at-order; metric naming, cohort và exposure khác. |
| V6 — XGBoost | Cùng target/cohort/A_core temporal design | Cùng E1 test với RF | AP 0,18037; ROC-AUC 0,58778; Brier calibrated 0,09335 | Không dùng làm đối chứng head-to-head với các con số P1/P2 do protocol khác; so sánh nội bộ với baseline ở §6.1. |

**Thảo luận.** Điểm at-order có thể bị giới hạn vì chưa quan sát kết quả giao hàng, độ trễ thực tế và phản hồi review tương lai. P1 thể hiện khác biệt giữa order-time tier và in-fulfillment tier; các biến ở tier sau có thể mang tín hiệu mạnh hơn nhưng không được đưa vào dự báo checkout. P2 giữ `order_status` và định nghĩa bài toán là phân loại transaction-stage hồi cứu; paper không xác định giờ cutoff cụ thể, nên không suy ra đây là dự báo trước giao hàng.

V6 khác P1/P2 ở rule S_A/H=60, label maturity, feature-as-of, kích thước cohort, temporal split, test exposure và cách dùng metric. AP/PR-AUC đều liên hệ precision-recall nhưng không khẳng định trùng định nghĩa/interpolation. Do đó bảng này là đối chiếu kết quả công bố có caveat, không xếp hạng mô hình giữa các paper.

Đóng góp phù hợp của đồ án môn học là tích hợp MongoDB–PySpark–R và Commerce prototype, kiểm tra cardinality/lineage, làm rõ availability của feature/label, so sánh baseline trên cùng cohort, và trình bày bất định/giới hạn. Đề tài không tuyên bố là nghiên cứu đầu tiên về Olist low-rating hay thuật toán XGBoost mới.

## 7. Kết quả Big Data và benchmark

### 7.1 Tính đúng đắn xử lý

Các Q1–Q7/E10/E12 run được dẫn ở mục này thuộc lineage benchmark/query `f356…`; BD-09 `ca33…` là nghiệm thu riêng cho repair, feature/read model và API. Hai phần dùng cùng snapshot hashes nhưng không được nhập thành một run.

- Q1–Q7 được chạy bằng PySpark và đối soát với pandas; acceptance trước ghi nhận **18/18 checks**.
- J1–J4 được đo trên bốn engine; parity ở scale ×1. Các bản ×2/×5 phục vụ timing/kiểm tra hành vi, không phải dữ liệu thực tăng trưởng.
- Có các demo MongoDB, repair raw→clean, lệnh Spark trực tiếp và giải thích Map–Shuffle–Reduce/partition/Combiner.

### 7.2 Benchmark local

**E10 Spark so với pandas:** mỗi engine/scale chạy ba lần. Median thời gian (giây):

| Scale | Spark | pandas |
|---:|---:|---:|
| ×1 | 0,1808 | 0,0328 |
| ×2 | 0,2013 | 0,0437 |
| ×5 | 0,2225 | 0,0672 |
| ×10 | 0,1886 | 0,0922 |

Trong workload và máy thử nghiệm này, Spark chậm hơn pandas. Điều này là kết quả thực nghiệm cần báo cáo, không phải lý do để gọi Spark nhanh hơn. Máy benchmark một host Darwin arm64, 12 logical CPU, 24 GiB RAM, Spark `local[*]`.

**E12 MapReduce:** bốn workload J1–J4, 120 median cells, 360 timing rows, ba lần đo mỗi cell và 256 partitions. Đây là benchmark local; không chứng minh phân tán nhiều node, scale-out hay fault tolerance.

**E13:** 4.080 requests qua hai local runs; H9 PASS và zero errors trong run được báo cáo. Warm latency biến thiên; đây không phải SLO hay production capacity guarantee.

## 8. Same-lineage technical acceptance mới nhất

BD-09 ghi nhận technical run cùng source lineage qua MongoDB, Spark, E1/E8 và API. Xem [báo cáo BD-09](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) và [acceptance JSON](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json).

| Hạng mục | Kết quả |
|---|---|
| Source | `ca33f828ff3540c19b26aa22150a56ef`, digest `a03b0cd7…52b3d1b5`, repaired/approved. |
| Spark repair | 99.441 clean orders, 32.951 products, 3.095 sellers, 19.011 geo ZIP, 6.343 geo city; 16 repair rows. |
| Feature | 96.478 rows; feature run `53e11c2b7b8b4d2fb4a3f3ea8807a43d`. |
| Read models | `orders_view` 96.478; `route_matrix` 410; `agg_sellers` 2.970; `geo_grid` 1.264. |
| Research API | Authenticated HTTP 200, `available=true`, one item, input hashes verified. |
| Stats APIs | `/stats/overview` và `/stats/timeseries` HTTP 200; overview trả 99.441 orders, 96.478 delivered orders, revenue R$16.008.872,12. |

**Ranh giới dataflow:** Spark repair→features→read models cấp dữ liệu cho stats APIs. Snapshot CSV đã đăng ký cấp dữ liệu cho G0/G1/E1/E8 và Research API; A_core checkout không dùng feature hậu mua hàng. Đây là cùng source root/lineage, không phải khẳng định E1 được huấn luyện trực tiếp từ clean feature collection. Không có screenshot browser cho staging run cô lập này; bằng chứng acceptance của phase là API/runtime.

## 9. Trạng thái mở của nghiên cứu

Protocol còn `draft`; test `partially_exposed`; E19 `NOT_EVALUABLE_YET`; T41 `BLOCKED_REFERENCE`; E1 B_core/S_B P1 `NOT_RUN`; H2 chưa adjudicate trên test. RW-06/RW-07 là P1 nâng cao còn mở. Kết luận nghiên cứu là `NOT_READY_FOR_FINAL_EVALUATION`. Ước lượng tiến độ nội bộ được để riêng ở **Phụ lục A** và tracker [V6 progress](../spec/V6_Tien_Do_2026-12-18.md), không dùng thay cho đánh giá chất lượng khoa học.

## 10. Hạn chế và ranh giới kết luận

1. **Dữ liệu cố định:** snapshot Olist lịch sử không sinh đơn mới; không thể dùng nó để xác nhận chất lượng online theo dõi H=60.
2. **Tính độc lập của test:** đã xem test trong phân tích hồi cứu; `partially_exposed` nên không gọi là validation độc lập.
3. **Protocol:** còn `draft`; timezone nguồn chưa được owner xác nhận. Cutoff là proxy hồi cứu, không phải mốc quan sát online được xác thực.
4. **Metric:** Random Forest AP điểm cao nhất trong bốn model; XGBoost không thắng mọi metric. Constant baseline có Brier test thấp hơn các model sau calibration trong run này.
5. **Causal inference:** kết quả R và feature ablation là liên hệ/so sánh quan sát, không xác định tác động nhân quả.
6. **Benchmark:** Spark/MapReduce chạy local một host; không tuyên bố hiệu năng cụm hoặc khả năng scale-out.
7. **AI integration:** fail-open/fixture chứng minh tính bền vững kỹ thuật của luồng Commerce, không chứng minh chất lượng dự báo.
8. **Nghiệm thu UI Research:** API/runtime L2 được chấp nhận; dashboard trên isolated staging chưa có screenshot acceptance cho chính run `ca33…`.
9. **Nghiên cứu liên quan:** P1/P2 đã được đối chiếu trong phạm vi nguồn; RW-06/RW-07 vẫn là cải thiện nâng cao còn mở.

## 11. Kết luận

Đề tài đã đạt được một hệ thống demo có thể vận hành luồng Commerce sandbox và một pipeline Big Data có lineage từ snapshot Olist qua MongoDB, PySpark, feature/read models đến API thống kê. Nhánh nghiên cứu tạo được cohort hồi cứu H=60, so sánh nhiều mô hình, có phân tích R và có tích hợp Research API được bảo vệ bằng RBAC. Các artifact lưu đủ thông tin để người phản biện kiểm tra nguồn, phương pháp, số liệu và phạm vi acceptance.

Kết luận chuyên môn cần giữ ở mức thận trọng: các mô hình có tín hiệu phân biệt tốt hơn constant về AP/ROC-AUC, nhưng Brier constant thấp hơn; Random Forest có AP cao nhất trong lần chạy; chênh lệch XGBoost–Logistic có CI chứa 0. Bằng chứng hiện tại chưa chứng minh model đủ tốt để dùng ra quyết định online hoặc kết luận độc lập. Đóng góp thực tế của đồ án nằm ở tích hợp Commerce–Big Data–nghiên cứu, truy vết dữ liệu và đánh giá có nêu rõ giới hạn.

## 12. Tài liệu và artifact tham chiếu

- [Đề cương nghiên cứu V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md)
- [Tracker tiến độ toàn đề cương](../spec/V6_Tien_Do_2026-12-18.md)
- [Checklist cải thiện và trạng thái thực hiện](Checklist_Cai_Thien_Do_An_BigData_Olist_V6.md)
- [Đặc tả nghiệm thu Commerce MVP](../spec/Commerce_MVP_V6_Chot_2026-12-17.md)
- [Bảng baseline cuối cùng A01](Baseline_Comparison_V6_Final.md) · [CSV cùng cohort](baseline_comparison_final.csv)
- [Ma trận nghiệm thu Big Data A04](BigData_Acceptance_Matrix_V6.md)
- [Lineage và feature availability A05](source_lineage_and_feature_availability_V6.md)
- [Hướng dẫn tái lập demo A08](Reproduce_Demo_V6.md)
- [Cohort flow H=60](cohort_flow_h60.csv)
- [Paired cluster-bootstrap XGB vs baselines](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/report.md)
- [Báo cáo BD-09 same-lineage acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md)
- [E1 retrospective H=60 cho source run ca33: metrics](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/test_metrics.csv)
- [Baseline comparison](../artifacts/v6/research/baseline-comparison-v6/report.md)
- [E2 repair ablation](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md)
- [R statistical takeaways](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md)
- [Benchmark summary E10/E12](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md)
- [Related-work evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md)
- [MVP browser/API and role acceptance](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md)

## Phụ lục A. Tiến độ nội bộ (không phải kết quả khoa học)

Tracker ước tính toàn đề cương khoảng **94% (khoảng 92–96%)** theo trọng số nội bộ; không có công thức phần trăm do đề cương quy định và đây không phải điểm nghiệm thu.

| Chương | Mức tracker ghi nhận | Phạm vi |
|---|---:|---|
| 1. Mở đầu | 85–90% | Còn rà soát biên tập/chuẩn hóa cuối. |
| 2. Cơ sở dữ liệu và chất lượng | 100% | Kỹ thuật/crosswalk theo phạm vi đã ghi. |
| 3. Big Data/PySpark | 100% | Q1–Q7, J1–J4 và benchmark local. |
| 4. Phương pháp nghiên cứu | 100% | Pipeline/artifact; protocol vẫn draft. |
| 5. Mô hình và đánh giá | 100% | Phạm vi MVP kỹ thuật; không phải xác nhận online/độc lập. |
| 6. Phân tích R | 100% | Phạm vi hồi cứu/tài liệu hóa. |
| 7. Kết quả và thảo luận | 100% | Tài liệu hóa evidence; một số thí nghiệm conditional/NOT_RUN. |
| 8. Kết luận và giới hạn | 100% | Kết luận có điều kiện; không có nghĩa research-ready. |

Xem [tracker chi tiết](../spec/V6_Tien_Do_2026-12-18.md). Không cộng tiến độ Commerce MVP như một phần trăm khoa học hoặc điểm số của toàn đề tài.

---

**Cách sử dụng:** báo cáo này là bản tổng hợp trạng thái theo artifact hiện có ngày 20/12/2026. Khi nộp/bảo vệ, cần giữ nguyên các trạng thái `draft`, `partially_exposed`, `NOT_EVALUABLE_YET` và `BLOCKED_REFERENCE` tương ứng; không chuyển chúng thành kết luận đã xác nhận.
