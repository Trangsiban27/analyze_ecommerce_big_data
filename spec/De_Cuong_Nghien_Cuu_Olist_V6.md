# ĐỀ CƯƠNG NGHIÊN CỨU CHI TIẾT — VERSION 6

## XÂY DỰNG WEBSITE THƯƠNG MẠI ĐIỆN TỬ TÍCH HỢP BIG DATA VÀ XGBOOST ĐỂ DỰ BÁO SỚM RỦI RO KHÁCH HÀNG ĐÁNH GIÁ THẤP

**Tên tiếng Anh:** *Development of an E-Commerce Platform Integrating Big Data Analytics and XGBoost for Early Prediction of Low Customer Ratings*

| Thông tin | Nội dung |
|---|---|
| Phiên bản | **V6.0 — mở rộng nền tảng E-Commerce giao dịch thực + XGBoost, giữ nguyên protocol nghiên cứu Olist** |
| Ngày biên soạn | 14/12/2026 |
| Môn học | Big Data — đồ án cuối kỳ (50% điểm môn học theo slide đánh giá) |
| Phạm vi sản phẩm V6 | **Hai luồng:** nghiên cứu offline trên Olist và Commerce MVP có giao dịch end-to-end, chấm điểm AI ở thời điểm đặt hàng |
| Phân tách quần thể | Olist Brazil 2016–2018 để huấn luyện/kiểm định; đơn mới trên website để vận hành thử nghiệm, chưa mặc định có hiệu quả dự báo tương đương |
| Bộ dữ liệu | Brazilian E-Commerce Public Dataset by Olist, Brazil, 09/2016–10/2018 |
| Đơn vị dự báo | Một đơn hàng (`order_id`) |
| Biến mục tiêu chính | `Y_main = 1` nếu `review_score ∈ {1,2}`, `0` nếu `review_score ∈ {3,4,5}` |
| Mốc dự báo chính | **A_core — lúc đặt hàng (chính)**; **A_extended** dùng thêm các thuộc tính giả định ổn định từ snapshot, đánh giá độ nhạy |
| Mốc phân tích bổ sung | **B — lúc giao thành công, trước phản hồi đầu tiên của khách**, khi thứ tự sự kiện xác định được |
| Mô hình chính | XGBoost; baseline: Logistic Regression, Random Forest, Spark GBT |
| Đánh giá chính | Temporal hold-out có kiểm soát tuổi nhãn và thời gian theo dõi H; AP_low, Recall@K/Precision@K, ROC-AUC, Brier, CI |
| Công nghệ bắt buộc | MongoDB, PySpark, R; xây dựng prototype và có source code + thực nghiệm |
| Công nghệ hỗ trợ | Python, XGBoost, SHAP, FastAPI, React/TypeScript; Commerce backend theo repo hiện có; sandbox payment; Kafka/Redis/MapReduce theo mức ưu tiên |
| Hạ tầng dự kiến | Một máy; PySpark `local[*]`; **không** tuyên bố đã kiểm chứng trên cụm phân tán thực |
| Nguồn kế thừa | Nội dung V6 được xây dựng qua các bản V1–V5; các file bản cũ không có trong repository ở revision này. Nguồn dự án còn lưu: [README](../README.md) và [báo cáo hệ thống](../docs/PROJECT_REPORT.md). |
| Tình trạng | **MVP Commerce sandbox đã có nghiệm thu, nhưng chưa xác nhận trạng thái production:** checklist kỹ thuật 13/13 và một isolated E2E có artifact; không đồng nghĩa gateway thanh toán thật, production release hay chất lượng model online. H=60/cutoff và metric nghiên cứu là retrospective; formal protocol vẫn `draft`, test `partially_exposed`. |

> **Trạng thái V6: `protocol_lock_status=draft`; `commerce_release_status=NOT_VERIFIED`; `online_model_validation_status=UNVALIDATED`.** §7.1 phân loại nguồn bằng chứng; §7.4 ghi kết quả hồi cứu và các hạng mục còn thiếu. Commerce MVP sandbox 13/13 và isolated E2E được báo cáo trong phạm vi acceptance đã chạy; chưa có production release hoặc online model validation. Không nâng kết quả nghiên cứu hồi cứu thành kiểm định độc lập. Phụ lục I giữ *freeze packet*; trạng thái `LEGACY_RUN` tiếp tục được gắn rõ.

---

## MỤC LỤC

- §0. Hiện trạng đã đối chiếu và phạm vi bàn giao
- Tóm tắt và tuyên bố phạm vi
- Chương 1. Bối cảnh, tổng quan nghiên cứu, câu hỏi và đóng góp
- Chương 2. Bộ dữ liệu Olist, MongoDB, quản trị chất lượng và định nghĩa nhãn
- Chương 3. PySpark, JOIN an toàn, đặc trưng theo thời điểm và MapReduce
- Chương 4. Phân tích thống kê và kiểm định bằng R
- Chương 5. Mô hình XGBoost, giao thức dự báo sớm, giải thích và prototype
- Chương 6. Mã nguồn, thiết kế đánh giá và đối chiếu nghiên cứu trước
- Chương 7. Danh mục thực nghiệm, bảng kết quả và tiêu chí nghiệm thu
- Chương 8. Kết luận dự kiến, giới hạn và hướng phát triển
- Kế hoạch thực hiện, rủi ro và sản phẩm bàn giao
- Tài liệu tham khảo
- Phụ lục A–J: hợp đồng dữ liệu, kiểm thử, freeze packet và lịch sử phát triển V3–V5
- **Phụ lục K:** thiết kế chi tiết Commerce MVP và kiến trúc Research–Commerce–AI
- **Phụ lục L:** hợp đồng API/sự kiện, state machine, an toàn thanh toán, bộ kiểm thử E2E và release gates
- **Phụ lục M:** nhật ký thay đổi V5 → V6, bản đồ truy vết yêu cầu

---

# §0. HIỆN TRẠNG ĐÃ ĐỐI CHIẾU VÀ PHẠM VI BÀN GIAO

Review V2 ghi nhận **51/51** kiểm thử hiện có đã qua. Theo mô tả trong V4, đợt review V3 đã đối chiếu mã nguồn, artifact legacy và API cục bộ; khi biên soạn V5 chưa chạy lại các thành phần đó. Các quan sát đó cung cấp bằng chứng cho **hiện trạng kế thừa** bên dưới, không phải chứng nhận kết quả V6. T01–T24 là tiêu chí từ V4; V5 đã bổ sung **T25–T28**; V6 đặc tả thêm **T29–T42** và tất cả cần log nghiệm thu V6 riêng.

| Hạng mục | Hiện trạng được ghi nhận từ V4 | Việc cần nghiệm thu V6 |
|---|---|---|
| Dữ liệu và chất lượng | MongoDB/PySpark có pipeline Raw/Clean, báo cáo repair và bảng đặc trưng theo đơn. API repair trả 14 quy tắc. Đã đối soát số lượng, giá và phí ship trên 96.478 đơn Raw. | Dựng bảng nhãn từ review gốc trước repair. Đối soát tổng thanh toán theo nguồn và ghi số mẫu loại theo từng mốc. |
| ML và thống kê | Artifact chính có 32 run `M0` gồm 20 phân tầng ngẫu nhiên và 12 temporal. E6 có các run `M1` phân tầng. R đã xuất bảng/hình và có script DeLong. | Chạy `M1` temporal theo §5.2, đánh giá B trên tập ghép cặp, tính metric top-K và tái xuất dữ liệu R theo nhãn và mẫu V6. |
| Dự báo và giải thích | `POST /predict` nạp `xgb_scenario_a_m0_clean`, trả SHAP trong log-odds. Trong 4/5 đơn kiểm tra, ID lần chạy dùng cho điểm và ID bundle dùng cho SHAP khác nhau. Review V3 xác nhận `sort_by=risk_score` trả `400`, còn `sort=risk_score` trả `200` và giữ thứ tự mặc định theo ngày mua. | Gắn điểm, ngưỡng, hiệu chỉnh và SHAP với cùng bundle đã đánh giá. Bổ sung xếp hạng theo điểm cho W2. |
| Demo Commerce (kế thừa báo cáo V5) | Storefront/catalog từng được báo cáo trả dữ liệu qua gateway; order/payment có chỉ mục và readiness theo tài liệu cũ, **chưa kiểm thử lại**. | V6 phải nghiệm thu checkout→sandbox payment→fulfillment→review (E16) và `OrderPlaced`→A_core scoring→Admin risk (E17). Ưu tiên outbox+worker; Kafka/Spark Streaming là P1. |

Mã nguồn và bằng chứng hiện có nằm trong [pipeline Spark](../02_spark/features.py), [loader ML](../04_ml/common.py), [dịch vụ chi tiết đơn](../api/app/services/orders_service.py), [báo cáo tổng hợp](../docs/PROJECT_REPORT.md) và [đặc tả Olist Commerce](olist-commerce-microservices.md#tuần-4--pyspark-dashboard-admin-và-dự-báo-rủi-ro).

---

## §0.1. Bằng chứng và lỗi đang mở

- Số liệu V2 được ghi theo nguồn gốc tại §7.1. Quan sát API trong review V3 gồm kết quả gọi cả hai tham số sắp xếp và việc `GET /experiments` trả 32 run. Hai lỗi W2 và W3 cần log hồi quy để đóng. Review V2 là nguồn của quan sát lệch ID prediction–SHAP ở 4/5 đơn mẫu.
- Bảng `MEASURED_V6` chỉ điền sau khi chạy đúng giao thức V6 đã khóa. Kết quả V6 có thể là hồi cứu. Giá trị chưa đo dùng `TBD` hoặc `null`.

## §0.2. Test đã từng được sử dụng

Trong tháng 8/2018, bảng chia tập legacy có **6.330** đơn. Đối chiếu `04_ml/output/splits.parquet` với hợp các mã đơn test trong `04_ml/output/predictions.parquet` cho thấy **5.889** đơn đã xuất hiện trong test `M0`. **441** đơn còn lại đều mang nhãn **3 sao theo quy tắc legacy**. Phép đối chiếu này dựa trên hai artifact hiện có, trước khi áp dụng H và nhãn canonical của V6. Tập loại hết đơn trùng trong ví dụ sẽ có phân phối nhãn bị thay đổi. Kiểm toán trên test V6 thực tế vẫn cần đối chiếu các lần chạy `M1` và những nguồn bằng chứng khác có thể truy vết.

Khóa giao thức và ghi nhận mức độ độc lập là hai quyết định. Sau khi ghi đủ bằng chứng hiện có và lý do các phần còn thiếu, có thể khóa một đánh giá temporal hồi cứu dù trạng thái test là `unknown`. Khi lịch sử đủ để xác nhận `untouched`, có thể báo cáo như hold-out độc lập trong phạm vi dữ liệu nghiên cứu. Quy tắc và mẫu manifest ở §5.2.3 và Phụ lục F.

---

## §0.3. Trạng thái chuẩn bị khóa V6: quyết định nào đã chốt, quyết định nào chưa có bằng chứng

**Điểm phân biệt bắt buộc:** *đã định nghĩa quy tắc* không đồng nghĩa *đã khóa giá trị cụ thể*; *đã viết test* không đồng nghĩa *test PASS*. Bảng dưới ghi trạng thái baseline khi lập V6; các kiểm chứng repository cập nhật sau đó được ghi ở §6.2.2 và trong từng báo cáo T.

| Khâu | Quyết định về phương pháp | Trạng thái V6 | Bằng chứng cần để chuyển sang PASS/LOCKED |
|---|---|---|---|
| Định nghĩa nhãn | Phản hồi hợp lệ đầu tiên, `Y_main: 1–2 vs 3–5` | Cohort H60 hồi cứu đã có; T04/T05 mapping PASS; formal protocol còn `draft` | E1/E9 artifacts, regression T04/T05; freeze packet để chuyển sang `locked_for_test` |
| H và thời gian | H cố định, đủ tuổi H trước mỗi lần fit/tune/calibrate/eval | H=60 đã chọn từ tập phát triển; cutoff quan sát là proxy, protocol chính thức còn `draft` | G1/E1, maturity theo từng mốc trong [T08](../artifacts/v6/research/g0-t08-temporal-split-v1/report.md); cần xác minh timezone và hoàn tất snapshot để khóa |
| Split | Train → tune → calibration → test theo ngày mua | T08 PASS cho biên nửa mở, cohort disjoint, maturity gate và test follow-up trong E1; không phải xác nhận độc lập | [T08](../artifacts/v6/research/g0-t08-temporal-split-v1/report.md), `split_manifest.json`; test `partially_exposed`, timezone chưa xác minh |
| Test independence | Audit toàn bộ legacy run; không tự nhận untouched | **UNKNOWN/EXPOSURE RISK** | Bảng overlap và lịch sử quyết định; classification có lý do |
| Feature-as-of | A_core, A_extended, B; forbidden feature allowlist | T06/T07 PASS cho contract và cặp B; cohort R_B hồi cứu, chưa phát hành B model; G1 bundle vẫn development-only | [T06](../artifacts/v6/research/g0-t06-feature-contract-v1/report.md), [T07](../artifacts/v6/research/g0-t07-scenario-b-timing-v1/report.md); feature-contract guard, timestamp regression và E8 matched set |
| Preprocessing | Fit median/category/capping trên train; transform các split sau | T09 PASS cho A_core: fitted artifact tái khớp cohort train; capping không bật | [T09](../artifacts/v6/research/g0-t09-preprocessing-v1/report.md); full G1 runner hash hiện không khớp bản đã ghim |
| Tái lập | Cùng code/data/split/seed cho kết quả giống trong sai số công bố | T13 v1 lịch sử PASS cho tính lặp lại trong tolerance, nhưng chưa xác thực source lineage. Runner mới kiểm tra lineage G0/split và protocol/run/bundle của cả hai lần chạy; chưa chạy lại vì G0 hiện thiếu lineage | [T13 v1 report](../artifacts/v6/research/g0-t13-reproducibility-v1/report.md), [T13 lineage follow-up](../artifacts/v6/research/g0-t39-t13-lineage-v1/report.md); protocol `draft`, chỉ train/validation |
| Raw vs Repaired | So sánh trên cùng membership và label theo từng `order_id` | T10 PASS: E2 train/validation hashes khớp G1, test IDs/labels khớp E1; runner mới fail-fast trước fit nếu lệch | [T10](../artifacts/v6/research/g0-t10-paired-membership-v1/report.md); E2 cũ đã audit, không chạy lại test |
| Chống nhân dòng | Aggregate từng nhánh trước JOIN | Đã định nghĩa; **chưa PASS V6** | Kiểm tra giá/ship/payment và mảng null/rỗng |
| XGBoost/baselines | Cùng cohort/split và metric AP | **Chưa huấn luyện V6** | `run_id`, prediction per-order, CI, `MEASURED_V6` |
| Phục vụ/SHAP | Cùng bundle, feature order, calibration | T11/T12 technical fixture và T21 lineage/cache đạt trên G1 `DEVELOPMENT_ONLY`: 12.541 vector hợp lệ khớp Spark/Python/API; SHAP cộng đúng raw margin; score, SHAP, UI/cache khóa cùng 4 trường lineage. Bundle `EVALUATED_V6` và browser chưa xác minh | [T11](../artifacts/v6/research/g0-t11-spark-api-parity-v1/report.md), [T12](../artifacts/v6/research/g0-t12-shap-audit-v1/report.md), [T21](../artifacts/v6/research/g0-t21-lineage-audit-v1/report.md); T22 và parity bundle release |
| MongoDB/PySpark/R | Đầy đủ trong kiến trúc | Legacy có minh chứng theo V4 | Log chạy V6, 3+ truy vấn Spark, output R, parity |

**Ngưỡng dừng:** Không đánh dấu `protocol_lock_status=locked_for_test` khi chưa có đầy đủ điều kiện I1–I3. Khi audit test chỉ xác nhận `exposed` hoặc `unknown`, vẫn có thể đóng băng giao thức và trình bày kết quả **hồi cứu**, nhưng không được gọi là xác nhận độc lập. Không sử dụng trạng thái `PASS` cho T01–T42 nếu thiếu log V6.

## §0.4. Quy ước trạng thái cho nhánh Commerce V6

- `COMMERCE_DESIGN_ONLY`: có bản đặc tả API/schema/luồng nhưng chưa có kết quả kiểm thử. **Đây là trạng thái mặc định khi tạo V6.**
- `COMMERCE_COMPONENT_REPORTED`: chức năng xuất hiện trong tài liệu legacy; chỉ là báo cáo kế thừa, chưa phải bằng chứng chức năng hiện tại đang chạy.
- `COMMERCE_E2E_PASS`: có log kiểm thử một luồng **đăng ký → giỏ hàng → đặt hàng → thanh toán sandbox → giao → review**, với ID, sự kiện, trạng thái nhất quán và kiểm thử lỗi.
- `ONLINE_INFERENCE_TECHNICAL_PASS`: điểm chấm online khớp bundle offline trong dung sai, không làm rơi checkout và lưu metadata đúng nguồn.
- `ONLINE_MODEL_VALIDATED`: chỉ được gán nếu có dữ liệu mới đã đủ H/nhãn, phân tích drift/coverage/calibration và báo cáo độc lập phù hợp; **không** suy ra từ `ONLINE_INFERENCE_TECHNICAL_PASS`.
- `LIVE_READY`: trạng thái vận hành thật chỉ khi có bằng chứng về bảo mật, cấu hình thanh toán hợp lệ, vận hành, sao lưu, quyền dữ liệu và các yêu cầu pháp lý phù hợp. MVP sandbox không đồng nghĩa `LIVE_READY`.

**Hai luồng nghiệm thu:** `RESEARCH_GATES` của V5 được giữ nguyên; `COMMERCE_GATES` của V6 mới được thêm. Không cho PASS nhánh này thay cho PASS nhánh kia.

# TÓM TẮT

Đánh giá 1–2 sao của khách hàng phản ánh trải nghiệm không tốt sau khi mua sắm và là tín hiệu rủi ro cho nhà bán hàng. Trong dữ liệu Olist, thông tin về đơn hàng, sản phẩm, người mua, người bán, thanh toán, giao hàng và review nằm ở nhiều bảng có quan hệ một–nhiều; việc nối sai có thể làm thay đổi đặc trưng, nhãn và kết quả dự báo. Đề tài xây dựng pipeline **MongoDB → PySpark → R/XGBoost → API/Web** để làm sạch, tổng hợp dữ liệu và ước lượng nguy cơ nhận đánh giá 1–2 sao ở thời điểm quyết định trước khi nhãn xuất hiện.

Phân tích trọng tâm đặt tại **mốc A — khi đặt hàng**, tách **A_core** (đặc trưng giao dịch có căn cứ về thời điểm, vẫn phải khai báo giả định nguồn snapshot) và **A_extended** (thêm thông tin danh mục/địa lý có giả định thuộc tính ổn định). Cả hai loại thanh toán chưa có chứng cứ khả dụng, kết quả giao hàng, review và tổng hợp từ tương lai. Mốc B dùng thời điểm giao thành công trước phản hồi đầu tiên của khách. Hai mô hình trong phép so sánh A–B dùng cùng tập đơn đủ điều kiện B và chênh nhau ở nhóm tín hiệu giao vận. Vì Olist là dữ liệu lịch sử không có event log giao vận liên tục, nghiên cứu **không** giả định có cảnh báo thời gian thực ở mọi trạng thái.

Nhãn chính `Y_main` là `1` đối với review 1–2 sao và `0` đối với 3–5 sao. Nhãn phụ `Y_sens` loại nhóm 3 sao để phân tích độ nhạy nhưng không được dùng để tuyên bố xác suất trên toàn bộ đơn hàng. Nghiên cứu so sánh XGBoost với các baseline trên **temporal split** với ngày cắt, thời điểm nhãn có sẵn và **horizon H** (chưa chốt trong đề cương; khóa từ dữ liệu phát triển). Nhãn không xuất hiện trong cửa sổ theo dõi là **thiếu nhãn**, không tự động là 0. Trước khi đọc metric test phải kiểm toán xem test đã được dùng trong các nghiên cứu trước hay chưa. Báo cáo AP, Recall@K, calibration và CI chỉ trong quần thể có nhãn quan sát được theo giao thức; **số liệu `MEASURED_V6` chỉ được công bố sau khi hoàn thành freeze packet và có log chạy thật**. SHAP được dùng để giải thích hành vi **của mô hình**, không dùng để suy ra quan hệ nhân quả.

Về mục tiêu môn học, nghiên cứu có các sản phẩm bắt buộc: dữ liệu được lưu trong MongoDB, truy vấn/ETL bằng PySpark, thống kê với R, tài liệu sửa dữ liệu có log, mã nguồn tái lập, bảng thực nghiệm và prototype cảnh báo. MapReduce và benchmark được thiết kế để chỉ ra ưu/nhược điểm xử lý dữ liệu trên một máy, không xem việc nhân bản dữ liệu thành bằng chứng của hệ thống Big Data phân tán thật.

**Mở rộng sản phẩm V6:** Bên cạnh pipeline nghiên cứu trên dữ liệu Olist lịch sử, nhóm phát triển **Commerce MVP** dành cho khách thực hiện thao tác xem sản phẩm, giỏ hàng, checkout, thanh toán sandbox, theo dõi đơn và gửi review sau giao. Luồng đặt hàng mới gọi cùng model bundle `A_core` qua API **sau khi order đã được lưu**, ghi sự kiện `OrderPlaced`, chấm điểm và trình bày **tín hiệu rủi ro thử nghiệm** trong trang quản trị. Khi lỗi AI, giao dịch mua hàng vẫn được thực hiện bình thường và hiển thị trạng thái `RISK_PENDING/UNAVAILABLE` thay vì giả lập điểm số.

**Giới hạn suy rộng:** Website tạo các đơn mới có miền dữ liệu, đơn vị tiền, sản phẩm và đặc điểm khách có thể khác Olist Brazil. Vì mô hình offline học trên quần thể delivered+reviewed-within-H, không được gọi điểm online là xác suất đã kiểm chứng cho mọi đơn mới. Việc tích hợp API là chứng cứ kỹ thuật, còn đo năng lực dự báo online là nghiên cứu riêng khi các đơn đã đủ H và có nhãn quan sát được. PySpark xử lý ETL/batch/analytics; HTTP inference phục vụ giao dịch độ trễ thấp, Kafka/Spark Structured Streaming chỉ là lựa chọn P1 nếu có tải và nhu cầu phù hợp.

**Từ khóa:** e-commerce platform, order lifecycle, online inference, Olist, early prediction, low customer rating, XGBoost, MongoDB, PySpark, R, data leakage, temporal evaluation, late labels, censoring, test exposure, model lineage, SHAP, Big Data.

## A. Ranh giới tuyên bố khoa học

1. **Có thể kiểm chứng:** hiệu quả nhận diện các đơn **đã giao và có review quan sát được**; hiệu quả trên hold-out theo thời gian; tác động sửa dữ liệu; hiệu năng pipeline trong môi trường cụ thể.
2. **Không được tuyên bố:** mô hình chứng minh nguyên nhân gây đánh giá thấp; hệ thống đã can thiệp làm giảm review xấu; đã xử lý luồng thời gian thực hoặc chứng minh khả năng mở rộng trên cụm Spark nhiều máy.
3. **Hạn chế chọn mẫu:** đơn đã giao và có review không đại diện hoàn toàn cho toàn bộ đơn đặt hàng. Mọi kết quả dự báo phải mô tả quần thể đánh giá cụ thể.
4. **Tính mới được đặt đúng mức:** dự báo 1–2 sao trên Olist đã xuất hiện trong công bố năm 2026; đóng góp đồ án là quy trình tái lập, so sánh có kiểm soát, quản trị dữ liệu và prototype.
5. **Phân biệt hai quần thể:** xác suất học được trên đơn cuối cùng đã giao và **có review trong H** không phải xác suất cho toàn bộ đơn mới. Recall@K chỉ phản ánh top-K trên **tập có nhãn** nếu chưa có nghiên cứu bổ sung về missing labels.
6. **Mức độ bằng chứng:** khi test từng bị xem, gọi kết quả là *retrospective/exploratory*; khi chưa chạy V6, tuyệt đối không dùng số liệu legacy làm kết quả V6.

## B. Hai lớp sản phẩm V6 — không nhập nhằng bằng chứng

| Lớp | Dữ liệu | Mục đích | Bằng chứng thành công | Không được suy diễn |
|---|---|---|---|---|
| **Research / Offline ML** | Olist 9 CSV, nhãn theo H | kiểm định XGBoost, cleaning, temporal, R/PySpark | Protocol freeze, per-order predictions, metric/CI, test-exposure | Không gọi là độ chính xác trên website mới |
| **Commerce / Online** | sản phẩm, người dùng, đơn mới, giao dịch và review website | giao dịch end-to-end + thu thập sự kiện + gọi AI | E2E receipt, state transitions, sandbox payment, audit, risk metadata | Không gọi điểm model chưa được kiểm chứng là xác suất thực tế |

Không trộn các đơn Commerce mới vào train/test Olist, không dùng review tương lai trong điểm đặt hàng và không đưa KPI số đơn bán được thành bằng chứng AP/AUC của XGBoost. Các trường `source_system`, `environment`, `currency`, `feature_contract_version` và `model_id` phải được lưu riêng.

---

# CHƯƠNG 1. LỰA CHỌN ỨNG DỤNG BIG DATA VÀ TỔNG QUAN NGHIÊN CỨU

## 1.1. Bối cảnh và bài toán quản trị

- Sàn thương mại điện tử cần sớm nhận diện đơn hàng có nguy cơ nhận phản hồi tiêu cực để chủ động kiểm tra vận chuyển, truyền thông hoặc hỗ trợ khách hàng.
- Tại thời điểm khách đặt hàng, phần lớn biến liên quan kết quả giao vận vẫn chưa biết. Dùng biến sau giao để dự báo tại thời điểm đặt hàng sẽ tạo **rò rỉ thời gian**.
- Dữ liệu Olist có nguồn từ 9 tệp CSV nhiều bảng, hơn 5.000 bản ghi theo yêu cầu môn học, và có các quan hệ một–nhiều dễ gây sai khi JOIN.
- Đầu ra thực tiễn không chỉ là `low / non-low`, mà là điểm xếp hạng để doanh nghiệp có thể ưu tiên xem xét một số lượng hữu hạn đơn hàng.

## 1.2. Vì sao sử dụng Olist

| Tiêu chí | Lợi thế | Giới hạn cần thừa nhận |
|---|---|---|
| Quy mô | Khoảng 99.441 đơn và hơn 1 triệu dòng tọa độ | 100 nghìn đơn vẫn có thể xử lý trên một máy; quy mô không tự chứng minh xử lý phân tán |
| Đa nguồn | Orders, items, payments, reviews, customers, sellers, products, geolocation | Tăng nguy cơ nhân bản khi JOIN |
| Biến mục tiêu | Điểm đánh giá 1–5 sao | Không phải mọi đơn đều có đánh giá |
| Thời gian | Dữ liệu có các mốc mua, duyệt, vận chuyển, nhận, review | Không có event log đầy đủ theo từng bước giao vận |
| Giá trị giải thích | Đơn hàng, giá, phí ship, khoảng cách, danh mục, số seller | Không đo đầy đủ chất lượng sản phẩm, kỳ vọng khách hay nguyên nhân chấm điểm |

## 1.3. Tổng quan 5 bài báo liên quan dùng Olist (đã xác minh DOI/nguồn công bố)

| ID | Bài báo | Vai trò với đề tài | Khác biệt cần giữ rõ |
|---|---|---|---|
| P1 | Madane & Azeroual (2026), *Digital*, DOI `10.3390/digital6030057` | Cạnh tranh trực tiếp: Olist, nguy cơ review ≤2, at-order/in-fulfillment, temporal cutoff 01/05/2018, Gradient Boosting, SHAP và calibration | Không khẳng định đề tài là nghiên cứu đầu tiên; cần đối chiếu metric và dữ liệu, không chép số AUC thành benchmark cùng test |
| P2 | Orman (2026), *Array*, DOI `10.1016/j.array.2026.101153` | Trực tiếp về nhãn 1–2 vs 3–5 và baseline XGBoost; cảnh báo sự đánh lừa của Accuracy khi lớp ít | Bài tập trung phân loại hồi cứu, chia phân tầng 80:20 và có đặc trưng fulfillment, không đồng nhất với A at-order |
| P3 | Xu (2026), *Discover Artificial Intelligence*, DOI `10.1007/s44163-026-02317-6` | Đối chiếu ensemble XGBoost/LightGBM/MLP; bài toán hài lòng trên Olist | Có review-text/post-delivery signals và định nghĩa hài lòng khác; chỉ so phương pháp |
| P4 | Lan & Wang (2026), *Scientific Reports*, DOI `10.1038/s41598-026-80365-9` | Cơ sở cho temporal generalization, label availability, probability calibration, XGBoost trên Olist | Bài toán dự đoán giao trễ, **không** dự báo điểm sao |
| P5 | Zeinali, Ramezani Asli & Khalili (2026), *The Scientific World Journal*, DOI `10.1155/tswj/1946904` | Tài liệu về pipeline phân tích–XGBoost–BI/CRM–dashboard trên Olist | Nhãn là churn ở mức khách hàng, không phải low rating mức đơn |

**Nguồn trực tiếp:**
- P1: https://doi.org/10.3390/digital6030057
- P2: https://doi.org/10.1016/j.array.2026.101153
- P3: https://doi.org/10.1007/s44163-026-02317-6
- P4: https://doi.org/10.1038/s41598-026-80365-9
- P5: https://doi.org/10.1155/tswj/1946904

**Lưu ý về Q1/Q2:** Không đưa ký hiệu Q vào trích dẫn chính thức khi chưa đối chiếu trang xếp hạng gốc theo **cùng một hệ (SJR hoặc JCR), năm và nhóm ngành**. Ưu tiên nội dung phương pháp và sự trùng khớp bài toán hơn là chỉ dựa trên quartile.

### 1.3.1. Bài báo cạnh tranh trực tiếp P1

Madane và Azeroual đề xuất khung Value–Risk–Recoverability trên Olist, dùng phân tích phân cụm, dự đoán review 1–2 sao, SHAP và đánh giá policy theo ngân sách can thiệp. Bài tách mô hình at-order khỏi mô hình in-fulfillment; tập risk gồm 93.663 đơn đã giao/được review, temporal holdout có 68.892 train và 24.771 test. At-order Random Forest đạt ROC-AUC 0,611, PR-AUC 0,181, Brier 0,087; calibrated Gradient Boosting at-order đạt 0,609/0,178/0,084. Mô hình in-fulfillment thêm delivery thực tế, độ trễ và cờ giao muộn, đạt 0,724/0,348/0,075. Đây là số liệu theo giao thức P1, không phải mục tiêu cho V6. Xem [P1 §2.2–2.5, Table 5–6 và §3.2](https://www.mdpi.com/2673-6470/6/3/57).

### 1.3.2. Khoảng trống có thể kiểm chứng (không tuyên bố tính mới quá mức)

1. Kiểm soát quan hệ nhiều bảng, chọn review và độ sẵn có của từng đặc trưng theo thời điểm trên một pipeline được kiểm thử tự động.
2. So sánh XGBoost và baseline theo **nhãn chính bao gồm 3 sao ở lớp không thấp**, nhấn mạnh AP và hiệu quả ở ngân sách cảnh báo giới hạn.
3. Định lượng tác động của sửa dữ liệu theo từng nhóm quy tắc, giữ cùng ground truth và tập test.
4. Kiểm thử độ ổn định đánh giá theo thời gian, độ hiệu chỉnh xác suất và độ nhạy với quy tắc chọn review.
5. Tái lập quy trình MongoDB–PySpark–R và đo chi phí tính toán trung thực trong Spark `local[*]`.

Đây là **khoảng trống triển khai và đánh giá có kiểm soát** phù hợp một đồ án môn học; không mặc nhiên tương đương khoảng trống đủ để xuất bản một bài báo Q1/Q2.

### 1.3.3. Ma trận đối chiếu phương pháp — chỉ ghi điều đã được chứng minh

| Khía cạnh | P1 Madane & Azeroual | P2 Orman | P3 Xu | Đề tài V6 |
|---|---|---|---|---|
| Dữ liệu Olist | Có | Có | Có | Có |
| Nhãn rủi ro 1–2 sao | Có | Có | Khác tiêu chí nhị phân | Có |
| XGBoost | Không phải mô hình chính | Baseline | Thành phần ensemble | Mô hình trọng tâm |
| Mốc ra dự báo | At-order dùng các field dự kiến; in-fulfillment dùng kết quả giao. | Full text nêu rõ phân loại hồi cứu ở transaction stage, không phải pre-delivery, real-time hay early-warning; có `order_status`, nhưng không nêu cutoff as-of theo giờ/ngày. | Phân tích hồi cứu sau giao, có tín hiệu review. | A_core tại lúc mua, A_extended là phép so sánh phụ. |
| Chia tập | Temporal, train trước 01/05/2018 và test từ mốc đó | Phân tầng 80:20 | Phân tầng 80:20 | Temporal, có điều kiện đủ H tại từng mốc |
| H cố định và thời điểm nhãn khả dụng | Tập phân tích gồm đơn đã giao/được đánh giá; temporal split theo ngày đặt đơn, chưa thấy maturity guard H=60 tương đương trong mô tả đã kiểm tra | Full text không mô tả maturity guard H=60 hoặc thời điểm cắt nhãn theo H; nhãn là review score trong bộ phân loại hồi cứu theo transaction stage. Không suy ra mốc nhãn chính xác hơn nội dung bài. | Hậu nghiệm sau giao | Đặc tả maturity H=60; test còn `partially_exposed` |
| JOIN/repair có bảo toàn nhãn | Chưa đủ chứng cứ để kết luận | Chưa đủ chứng cứ | Chưa đủ chứng cứ | T03/T04/T10 |
| MongoDB–PySpark–R | Không phải trọng tâm bài | Không phải trọng tâm bài | Không phải trọng tâm bài | Trục công nghệ của đồ án |
| SHAP/diễn giải | Có | Cần kiểm tra phạm vi | Có phương pháp giải thích | Đúng bundle + kiểm thử raw margin |

Nguồn cho cột mốc và chia tập gồm [P1 §2.2–2.4 và Table 5](https://www.mdpi.com/2673-6470/6/3/57), [P2 full text §§1–3](https://www.sciencedirect.com/science/article/pii/S2590005626004765), [P3 §3.1 và §4.2–4.3](https://link.springer.com/article/10.1007/s44163-026-02317-6). Ngưỡng P3 là hài lòng khi điểm sao ≥4, khác nhãn 1–2 của V6. Ma trận truy xuất ghi nguồn và giới hạn còn lại: bài P2 xác định stage-level boundary nhưng không cho timestamp as-of chính xác, tại [related-work evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md); báo cáo crosswalk E6 v1 được giữ làm phiên bản lịch sử.

### 1.3.4. Đối chiếu kết quả công bố với V6 và giới hạn diễn giải

| Nghiên cứu/model | Kết quả công bố | Kết quả V6 đặt cạnh để tham khảo | Có thể kết luận gì? |
|---|---|---|---|
| P1 at-order Random Forest | Temporal test 24.771 đơn, prevalence 10,0%; ROC-AUC 0,611; PR-AUC 0,181; Brier 0,087. | V6 Random Forest trên `S_A`, H=60, n=13.558, prevalence 10,16%: ROC-AUC 0,5939; AP 0,1826; Brier 0,0945. | Cùng Olist, nhãn và mốc at-order gần nhau nên là đối chiếu gần nhất, nhưng chỉ C2. PR-AUC của P1 không được mặc định đồng nhất với AP của V6; population, maturity rule, split và exposure khác. Không kết luận hòa/thắng/thua từ các số gần nhau. |
| P1 at-order calibrated Gradient Boosting | ROC-AUC 0,609; PR-AUC 0,178; Brier 0,084. | V6 Spark GBT: ROC-AUC 0,5867; AP 0,1715; Brier 0,0935. | Chỉ đặt cạnh để mô tả; thuật toán, cohort, calibration và split không giống nhau. |
| P1 in-fulfillment calibrated Gradient Boosting | Có actual delivery/delay features; ROC-AUC 0,724; PR-AUC 0,348; Brier 0,075. | Không có hàng tương ứng trong E1; E1 dự báo theo A_core lúc đặt hàng. | Khác thời điểm và tập feature; không so hiệu năng trực tiếp với E1. |
| P2 GRU-LSTM, lớp dissatisfied | Full text: test N=21.690, stratified random 80:20, SMOTE chỉ trên train; precision 0,7603, recall 0,1435, F1 0,2414; ROC-AUC 0,5625; PR-AUC/AP 0,2308 tại prevalence 0,1539. | V6 XGBoost: AP 0,1804; Recall@5% 0,1358; F1 tại ngưỡng khóa 0,2196. | C2. Cùng Olist/nhãn và có AP cho lớp dissatisfied, nhưng random split, quần thể/maturity, feature contract transaction-stage và prevalence khác; không lấy chênh AP làm thắng/thua. Recall/F1 threshold cũng không tương đương Recall@5% hoặc threshold V6. |

P1 là công trình gần nhất với câu hỏi V6: thông tin nào dùng được ở checkout và thông tin nào chỉ xuất hiện khi fulfillment diễn ra. P1 cho thấy at-order model có tín hiệu thấp hơn model thêm thời gian giao/thực giao; tuy nhiên in-fulfillment model không trả lời cùng estimand với V6 A_core. Khác biệt mẫu số cũng quan trọng: P1 báo 24.771 đơn trong temporal test, còn V6 metric E1 là 13.558 đơn `S_A` đủ maturity H=60, đã giao và có review hợp lệ. Tỷ lệ positive test khá gần nhau không xóa được khác biệt trong tiêu chí chọn mẫu hoặc thời điểm nhãn. V6 test còn `partially_exposed`, trong khi không được suy ra mức độc lập của một nghiên cứu chỉ từ nhãn “temporal holdout” của bài khác.

Các giá trị P1 PR-AUC và V6 AP đều tổng hợp precision/recall qua ngưỡng, nhưng định nghĩa/aggregation không được chứng minh đồng nhất giữa hai nguồn. P1 at-order RF PR-AUC 0,181 và V6 RF AP 0,1826 vì vậy không phải so sánh trực tiếp. ROC-AUC và Brier cũng phụ thuộc population, split và quy trình calibration; con số gần/khác nhau chỉ là bối cảnh, không phải bằng chứng một mô hình tái lập hoặc vượt mô hình kia. Kết quả in-fulfillment của P1 không được đem đối chiếu với E1, vì P1 dùng actual delivery/delay information mà A_core không có.

P2 cũng dùng Olist và cùng ánh xạ low-review 1–2 sao. Full text mô tả split ngẫu nhiên phân tầng 80:20, feature có order status/fulfillment, SMOTE chỉ trên train; đồng thời xác định nghiên cứu là phân loại hồi cứu ở transaction stage, không phải dự báo trước giao hàng, real-time hay early warning. Bài không nêu timestamp as-of chính xác. GRU-LSTM có recall 14,35% và F1 24,14% cho dissatisfied; Table 13 còn báo AP 0,2308 và ROC-AUC 0,5625 trên test prevalence 15,39%. Kết quả này minh họa vì sao cần báo metric nhạy với lớp hiếm, nhưng không thể so trực tiếp AP với V6 do khác split, quần thể/maturity và feature contract. V6 Recall@5% cũng là recall trong top 5% ngân sách, không phải recall tại threshold nhị phân.

Đóng góp V6 được định vị hẹp: kiểm soát lineage/chất lượng của pipeline MongoDB–PySpark–R, tách availability của feature và maturity nhãn, so nhiều model trên cùng danh sách order, rồi nối sang prototype Commerce sandbox. Olist low-rating prediction, XGBoost, SHAP hay temporal split tự thân không phải novelty của đồ án. Do protocol V6 còn `draft` và test `partially_exposed`, kết quả literature comparison không nâng E1 thành independent validation, không xác nhận mô hình V6 tốt hơn công trình đã công bố, và không chứng minh hiệu quả thương mại.

Ma trận claim–nguồn–vị trí bảng/phần, các con số và giới hạn truy cập nằm ở [Related-work evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md). P1 được kiểm tra ở trang publisher gồm §§2.2–2.5, Tables 2/5/6 và §§3.2–3.4. P2 được kiểm tra trên full text open access của publisher, gồm §§1–3, Tables 10/13: bài xác định phạm vi transaction-stage và báo cả AP, nhưng không quy định timestamp as-of chính xác. Không suy diễn timestamp hoặc chi tiết ngoài nguồn.

## 1.4. Mục tiêu nghiên cứu

**Mục tiêu tổng quát:** Xây dựng hệ thống thương mại điện tử hoạt động theo luồng giao dịch thực tế, tích hợp pipeline Big Data MongoDB–PySpark–R và mô hình XGBoost được nghiên cứu trên Olist để **thử nghiệm** cảnh báo sớm rủi ro đánh giá 1–2 sao tại thời điểm đặt hàng; tách biệt bằng chứng kiểm định offline và vận hành online.

**Mục tiêu cụ thể:**

- O1. Thiết kế lưu trữ MongoDB có dữ liệu gốc bất biến, dữ liệu sạch theo phiên bản, log xử lý và kết quả mô hình.
- O2. Xây dựng ETL bằng PySpark bảo đảm 1 dòng/1 đơn, không nhân bản tiền hàng và nhãn; tính đặc trưng theo điều kiện thời gian.
- O3. Sử dụng R mô tả dữ liệu, kiểm định quan hệ và báo cáo effect size/khoảng tin cậy.
- O4. Đánh giá XGBoost so với các baseline theo temporal split; có cơ chế chọn mô hình và ngưỡng không dùng test để tinh chỉnh.
- O5. Đo tác động của sửa dữ liệu, mức ảnh hưởng của đặc trưng, và khác biệt giữa A và B trên tập mẫu tương thích.
- O6. Xây dựng prototype hiển thị nguy cơ, bằng chứng giải thích và trạng thái dữ liệu; chuẩn bị mã nguồn tái lập và kết quả thí nghiệm.
- O7. Minh họa MapReduce và benchmark Spark DataFrame/RDD/pandas với tải dữ liệu phù hợp.
- **O8.** Hoàn thiện website bán lẻ một cửa hàng gồm danh mục, tồn kho, tài khoản, giỏ hàng, checkout, thanh toán sandbox, quản lý đơn, giao hàng và review; có kiểm thử end-to-end, bất biến tài chính và bảo mật cơ bản.
- **O9.** Liên kết order mới với `A_core` scoring không chặn checkout, dashboard risk, SHAP đúng bundle và log event/feature theo `as-of`; đánh giá khả năng tương thích miền Olist→Commerce mà không tuyên bố hiệu quả AI online khi chưa có nhãn.
- **O10.** Thiết kế nguồn dữ liệu Commerce cho giám sát sau triển khai (feature coverage, drift, label maturity, review missing), phân tách quyền và nguồn gốc dữ liệu, không tự động tái huấn luyện trên các đơn chưa có nhãn.

## 1.5. Câu hỏi nghiên cứu

| Mã | Câu hỏi nghiên cứu | Thí nghiệm trả lời |
|---|---|---|
| RQ1 | Tại mốc A_core, XGBoost phân biệt đơn 1–2 sao tốt hơn baseline đến đâu theo AP/Recall@K; thêm giả định snapshot ở A_extended thay đổi kết quả thế nào? | E1, E5, E7, **E14** |
| RQ2 | Thêm thông tin giao hàng ở mốc B làm thay đổi khả năng xếp hạng rủi ro thế nào **trên cùng tập đơn đủ điều kiện B**? | E1, E3 |
| RQ3 | Làm sạch dữ liệu, quy tắc phản hồi đầu tiên và lựa chọn horizon H ảnh hưởng đến số mẫu, nhãn và độ ổn định metric ra sao? | E2, E9, **E15** |
| RQ4 | Các yếu tố giá, phí ship, địa lý, số người bán và độ trễ liên hệ với review thấp như thế nào sau khi kiểm soát biến khác? | E3, E8, E11 |
| RQ5 | Hiệu năng và độ tin cậy của pipeline MongoDB/PySpark so với pandas hoặc MongoDB aggregation ra sao trên cùng tác vụ? | E10, E12 |
| RQ6 | SHAP giải thích nhất quán với hành vi dự báo và thí nghiệm cắt bỏ đặc trưng đến đâu? | E3, E11 |
| RQ7 | Kết quả có thể đối chiếu ở mức nào với các nghiên cứu Olist và tính độc lập của test đã từng được sử dụng? | E6, test exposure audit |
| **RQ8** | Website có thực hiện được **một vòng giao dịch hợp lệ** và vẫn an toàn khi yêu cầu trùng, đồng thời, thanh toán lỗi và AI timeout? | **E16**, T29–T35, T42 |
| **RQ9** | Mức độ bao phủ feature `A_core`, sai khác miền dữ liệu và khả năng chấm điểm/giám sát trên đơn mới có đáp ứng **tích hợp kỹ thuật** hay không? | **E17–E19**, T36–T41 |

## 1.6. Giả thuyết và nguyên tắc kiểm định

| Mã | Phát biểu kiểm định trước khi chạy | Thống kê/điều kiện quyết định |
|---|---|---|
| H1 | XGBoost có AP_low tại A cao hơn Logistic Regression trên hold-out theo thời gian | Ước lượng `ΔAP = AP_XGB − AP_LR`, CI bootstrap theo đơn/nhóm, báo cáo CI dù không dương |
| H2 | Mô hình B cải thiện AP_low so với A trên cùng tập đơn `S_B` | Bootstrap hiệu số theo cặp, giữ nguyên tập `S_B` |
| H3 | Đặc trưng địa lý, số seller và phí ship có liên hệ với review thấp sau hiệu chỉnh đồng biến | Hồi quy logistic R: OR, CI 95%; kiểm soát đa cộng tuyến và multiplicity |
| H4 | Tầng repair cải thiện hoặc làm thay đổi AP_low so với pipeline Raw | Hiệu số AP/F1 theo cặp và CI; **không** gọi là thử nghiệm không-thua-kém nếu chưa định nghĩa biên |
| H5 | Temporal hold-out có kết quả khác random hold-out | So sánh mô tả metric và độ chênh; không dùng random split để chọn mô hình cuối; ghi mức phơi nhiễm test |
| H6 | Điểm XGBoost có thể được hiệu chỉnh để giảm Brier/log-loss mà không suy giảm đáng kể xếp hạng | So Brier/log-loss và AP trước/sau calibration. Báo hồi cứu nếu chưa chứng minh test độc lập. Nếu kết luận xếp hạng không suy giảm đáng kể, chốt biên ΔAP trước test. |

**Không đặt giả thuyết tốc độ kiểu “Spark chắc chắn nhanh hơn” hoặc “Redis giảm ít nhất 5 lần” nếu không có căn cứ.** Phần benchmark được định nghĩa là nghiên cứu thực nghiệm khám phá, kết quả có thể thuận hoặc nghịch giả định.

**Ranh giới giả thuyết:** H1–H6 giữ là giả thuyết nghiên cứu offline. Đối với RQ8–RQ9, báo cáo **yêu cầu kỹ thuật và số đo vận hành** thay vì đặt H7 kiểu “AI giúp giảm review xấu”, vì chưa có dữ liệu thử nghiệm can thiệp/ngẫu nhiên để chứng minh nhân quả. Các ngưỡng SLO sẽ phải được đăng ký dựa trên môi trường thực tế trước benchmark, không tự tạo kết quả.

## 1.7. Đơn vị quan sát, quần thể và tuyên bố khả năng áp dụng

- **Đơn vị:** `order_id` duy nhất, không phải số dòng bảng item/payment/geolocation.
- **Quần thể có nhãn chính (estimand offline):** đơn mua thuộc cohort đủ theo dõi `H`, cuối cùng giao thành công trong cửa sổ và có phản hồi đầu tiên hợp lệ trong `H` ngày từ lúc mua; thuộc tính quần thể này được xác định *hậu nghiệm*, chỉ dùng để đánh giá offline.
- **Đích diễn giải:** với mô hình A_core, kết quả ước lượng \(P(Y_{low}=1 \mid X_A, \text{delivered and reviewed within } H)\), **không** được mặc định là \(P(Y_{low}=1 \mid X_A, \text{all orders placed})\).
- **Quần thể triển khai mong muốn:** mọi đơn mới đặt; những đơn không giao, chưa đánh giá và phản hồi chậm có cơ chế thiếu nhãn, dẫn tới selection bias.
- **Kế hoạch kiểm tra thiên lệch:** E8 so sánh `delivered+reviewed-within-H`, `delivered+without-review-within-H`, và `not-delivered-within-H` trên cùng bộ đặc trưng khả dụng ở mốc A; báo số lượng, missingness, standardized mean differences và phân bố nguy cơ. Không gán nhóm không review nhãn 0.
- **Metric top-K:** K lấy trên **tập test có nhãn** của giao thức chính. Chưa đủ căn cứ để gọi Recall@K là hiệu quả cảnh báo trên toàn bộ đơn vận hành.
- **Khẳng định giới hạn:** không chứng minh nhân quả, hiệu quả can thiệp, xử lý thời gian thực, phân tán đa máy hay khả năng tổng quát sang sàn khác.

## 1.8. Phạm vi ưu tiên V6 và yêu cầu tối thiểu để kết luận

**P0-GATE — bắt buộc trước khi chấm:** Kiểm toán nhãn/canonical review, JOIN, cohort H, thời điểm quan sát, ngày cắt, test exposure, hợp đồng A_core và tính duy nhất nhãn. Mọi quyết định ghi trong Phụ lục I; **chưa khóa** nếu bất kỳ giá trị cốt lõi nào còn `TBD`.

**P0-ML — chứng minh phương pháp:** E1 (constant/LR/RF/GBT/XGBoost), E2 (Raw vs Repaired), E5 (temporal vs random như phân tích phụ), E7 (AP/top-K/calibration), E9 (data audit), E14 (A_core/A_extended), E15 phần chọn/kiểm tra H. Tất cả dùng nhãn và manifest V6, không trộn artifact M0 cũ. E6 là tổng quan đối chiếu công bố.

**P0-STAT/SYSTEM — chứng minh yêu cầu giáo viên:** E8 bằng R (thống kê, effect size, CI và selection audit), MongoDB collections và PySpark queries, prototype W1–W4 đã kiểm thử bundle và risk ranking. **E10-lite**: ít nhất một truy vấn/tác vụ tương đương trên PySpark và pandas (hoặc MongoDB aggregation), đối chiếu kết quả trước khi ghi thời gian/bộ nhớ. Đây là benchmark tối thiểu, không thay cho toàn bộ E10 mở rộng.

**P1:** Cặp A_core/B_core **chỉ khi có `S_B` đủ mẫu**, E3 ablation mở rộng, E11 ổn định SHAP, E12 benchmark đa quy mô trên current lineage và E15 các H phụ. E10 full đa quy mô đã chạy ở local một host; không xem đây là bằng chứng scale-out. Nếu các thí nghiệm P1 còn mở thì phải ghi `RQ2/H2 = NOT_EVALUATED` và **không** viết kết luận về giá trị bổ sung của tín hiệu giao hàng.

**P0-COMMERCE (luồng mới của V6):** Hoàn thành **một cửa hàng bán lẻ** trên website: đăng ký/đăng nhập, catalog/stock, cart, checkout, sandbox payment, order status, review sau giao, Admin quản lý và bảng risk; kiểm thử E16, E17, E18-lite, T29–T42 và release gate L. Luồng này **không được thế chỗ P0-RESEARCH** hoặc chờ kết quả ML để hoàn thành giao dịch.

**P1-COMMERCE:** Chuyển tiếp sự kiện từ outbox sang Kafka, Spark batch/Structured Streaming khi có yêu cầu, notification, đầy đủ feature drift và label-monitoring E19 sau đủ H; load test theo tải đo được. Ghi transactional outbox và xử lý bất đồng bộ qua polling thuộc P0.

**P2:** Multi-seller marketplace, real payment live, shipping carrier integration, Redis load test E13, bản đồ, MapReduce J3–J4 và automation can thiệp. Không xem việc hoàn thành MVP sandbox là quyền đưa dữ liệu/thanh toán thật vào vận hành công khai.

**Ranh giới:** `COMMERCE_E2E_PASS` chứng minh nghiệp vụ giao dịch; `ONLINE_INFERENCE_TECHNICAL_PASS` chứng minh bundle hoạt động; `ONLINE_MODEL_VALIDATED` đòi hỏi tập dữ liệu live đã trưởng thành và bằng chứng thống kê riêng.

**Mức kết luận theo bằng chứng:** `DESIGN_ONLY` → `FROZEN_PROTOCOL` → `MEASURED_RETROSPECTIVE` hoặc `MEASURED_INDEPENDENT` (chỉ khi kiểm toán chứng minh test untouched) → `SERVING_PARITY_PASS`. Không suy ra mức sau từ việc đạt mức trước.

---

# CHƯƠNG 2. MONGODB, DỮ LIỆU OLIST VÀ QUẢN TRỊ CHẤT LƯỢNG

## 2.1. Danh mục 9 tệp gốc

| Tệp/đối tượng | Số dòng tham chiếu | Vai trò | Khóa/nối |
|---|---:|---|---|
| Orders | 99.441 | trạng thái, mốc thời gian | `order_id`, `customer_id` |
| Customers | 99.441 | địa lý, định danh khách lặp lại | `customer_id`, `customer_unique_id` |
| Order items | 112.650 | sản phẩm, seller, giá/ship | `order_id`, `order_item_id` |
| Order payments | 103.886 | giá trị, phương thức, kỳ trả | `order_id`, `payment_sequential` |
| Order reviews | 99.224 | điểm 1–5, thời điểm phản hồi | `order_id`, `review_id` |
| Products | 32.951 | loại và thuộc tính vật lý | `product_id` |
| Sellers | 3.095 | địa chỉ người bán | `seller_id` |
| Geolocation | 1.000.163 | tọa độ theo ZIP | `geolocation_zip_code_prefix` |
| Category translation | khoảng 71 | dịch danh mục | `product_category_name` |

*Tổng khoảng 1,55 triệu dòng trên các bảng, không phải 1,55 triệu đơn hàng hay 1,55 triệu mẫu độc lập.* Đây là quy mô đủ lớn theo ngưỡng **>5.000 records** của giáo viên.

## 2.2. Thiết kế collection

| Collection | Mục tiêu | Quy tắc |
|---|---|---|
| `orders_raw` / `orders` | document lồng nhau chứa đơn, customer, `items[]`, `payments[]`, `reviews[]` | Không ghi đè dữ liệu nguồn; lưu `source_version` |
| `products`, `sellers` | dữ liệu danh mục | Đảm bảo khóa định danh duy nhất |
| `geolocation_raw` | dòng tọa độ gốc | Giữ bản gốc để tái lập quyết định làm sạch |
| `geo_zip_raw`, `geo_zip_clean` | thống kê vị trí đại diện theo ZIP | `lat/lng`, median, số bản ghi, độ phân tán, cờ ngoại lai |
| `clean_orders`, `clean_products`, `clean_sellers` | bản sửa xác định | Bất biến theo `data_version` hoặc ghi collection phiên bản |
| `order_features_a`, `order_features_b` | một dòng/một đơn tại mỗi mốc | Khóa `order_id`, `snapshot_type`, `feature_version` |
| `labels`, `splits` | nhãn và tập chia khóa | Lưu `review_id_selected`, mốc nhãn, `H`, maturity/censoring, `split_version` và nhãn null hợp lệ |
| `repair_log`, `data_quality_report` | bằng chứng sửa dữ liệu | Trước/sau, lý do, số dòng, ví dụ, seed/phiên bản |
| `experiment_results`, `predictions` | kết quả mô hình | `run_id`, hash mã nguồn, `test_exposure_status`, số mẫu, prevalence, metrics |
| `orders_view`, `agg_*` | bảng/collection đọc nhanh cho ứng dụng | Không dùng các trường nhãn/biến tương lai trong hàm dự báo A |
| `shap_summary`, `shap_values` | giải thích | Gắn với `model_version`, `output_space` |

Repo hiện dùng `orders`, `clean_orders`, `order_features_orders` và `order_features_clean_orders`. V6 có thể dùng các collection hiện có làm nguồn. Bảng nhãn chuẩn và đầu ra theo phiên bản cần được bổ sung để truy xuất đúng tập mẫu, quy tắc chọn nhãn và thời điểm đã chạy.

## 2.3. Thiết kế document và index

- `_id = order_id`; nhúng `items[]`, `payments[]`, `reviews[]` phục vụ đọc chi tiết đơn.
- Index đề xuất: `{order_status:1,"timestamps.purchase":-1}`, `{customer.state:1,"timestamps.purchase":-1}`, multikey `items.seller_id`, `items.product_id` theo tần suất truy vấn thực tế.
- Đối với tọa độ có dạng GeoJSON `Point` `[longitude, latitude]`, index `2dsphere` trên `location` và xác minh phạm vi hợp lệ.
- Các collection phục vụ UI cần index theo bộ lọc đo được qua `explain("executionStats")`, không tạo index tùy tiện không có workload.
- MongoDB validator xác nhận kiểu khóa, ngày, danh sách items và phiên bản dữ liệu; không dùng validator để loại vội các bản ghi gốc lỗi cần nghiên cứu.

## 2.4. Định nghĩa nhãn và chọn review — **giao thức phải khóa trước khi chạy**

### 2.4.1. Nhãn chính và nhãn phụ

| Ký hiệu | Điều kiện | Mục đích |
|---|---|---|
| `Y_main` (**tên tương thích M1 gốc**) | `1` nếu 1–2 sao, `0` nếu 3–5 sao | Huấn luyện/đánh giá chính, cho điểm nguy cơ của đơn có nhãn |
| `Y_sens` (**M0 gốc**) | `1` nếu 1–2 sao, `0` nếu 4–5 sao; loại 3 sao | Phân tích độ nhạy nhãn; không áp dụng tỷ lệ lớp cho toàn bộ đơn |

Các nhãn lấy từ điểm `review_score` chỉ sau khi đã chọn đúng một review hợp lệ cho mỗi đơn. Không sử dụng review text, thời điểm review, số review, có/không có bình luận làm **đặc trưng dự báo A/B**; các trường này chỉ dùng để chuẩn hóa nhãn và kiểm định thời điểm.

### 2.4.2. Quy tắc chọn phản hồi đầu tiên

- `review_creation_date` là ngày gửi khảo sát. `review_answer_timestamp` là thời điểm khách trả lời và là mốc quan sát sớm nhất có trong nguồn cho điểm sao. Olist có thể gửi khảo sát lúc khách nhận hàng hoặc khi đến hạn giao dự kiến. [Nguồn Olist D1](https://www.kaggle.com/olistbr/brazilian-ecommerce/home/) · [Từ điển cột D2](https://github.com/aduverger/olist/blob/master/data/README.md#olist_order_reviews_dataset)
- Dựng nhãn một lần từ toàn bộ review gốc trước khi repair. Một phản hồi hợp lệ có `order_id` đối chiếu được, điểm nguyên 1–5, thời điểm trả lời đọc được và sau thời điểm mua. Nếu có ngày gửi hợp lệ, gắn cờ và loại bản ghi có ngày trả lời sớm hơn ngày gửi. Ghi riêng số bản ghi thiếu ngày gửi, thiếu giờ trả lời và sai thứ tự.
- Với mỗi `order_id`, chọn bản ghi đầu tiên theo `review_answer_timestamp` tăng dần, rồi `review_id` tăng dần (null cuối), rồi thứ tự bản ghi trong CSV gốc. Lưu khóa truy xuất bản ghi, `review_id_selected`, cả hai timestamp, `review_score`, `Y_main`, `Y_sens` và `label_available_at = review_answer_timestamp`.
- Audit các đơn dùng chung `review_id` và khách xuất hiện qua biên chia tập. Phân tích độ nhạy S-R có thể dùng phản hồi muộn nhất trong H theo §2.4.3 hoặc loại đơn đa-review. Báo số nhãn đổi và chênh lệch metric. Nhãn chính dùng cùng quy tắc ở mọi mô hình.
- Với đơn mà phản hồi đầu tiên có trước hoặc đúng giờ giao, đơn vẫn có thể thuộc A. Tính điều kiện B từ phản hồi đầu tiên đã chọn, trước khi lọc theo giờ giao.

### 2.4.3. Cohort theo cửa sổ H tại từng mốc

- `followup_end = t_A + H_primary`. Một đơn đủ thời gian theo dõi tại bước đang xét khi `followup_end <= t_eval`. Dùng `t_fit` cho train, `t_tune` cho val_tune, `t_lock` cho val_calibrate và `t_observation_end` cho test (§5.2.1). Lưu `matured` trong bảng membership của từng split theo `t_eval`.
- Phản hồi hợp lệ trong H thỏa `t_A < label_available_at <= followup_end`. Sự kiện giao hợp lệ trong H có timestamp thuộc `(t_A, followup_end]` và được quan sát tại `t_eval`. Timestamp hoặc trạng thái giao mâu thuẫn với bằng chứng nguồn được ghi vào nhóm `DELIVERY_TIME_UNKNOWN`; ví dụ trạng thái cuối là delivered nhưng thiếu giờ giao. Nếu có bằng chứng giao sau H hoặc dữ liệu đủ theo dõi và trạng thái xác nhận chưa giao trong H, dùng `NOT_DELIVERED_IN_H`.
- `S_A` gồm đơn đủ H, giao hợp lệ trong H và có phản hồi hợp lệ trong H. Chỉ tập này được dùng để huấn luyện và đánh giá nhãn chính. Đơn ngoài `S_A` giữ `Y_main` đánh giá là null. Điểm sao nguồn vẫn được bảo toàn cho audit.
- `S_B` là tập con của `S_A` với `t_A < t_B < label_available_at <= followup_end` và thời điểm giao/phản hồi có độ chính xác đủ để so thứ tự. Phản hồi đúng giờ giao hoặc sớm hơn vẫn có thể thuộc `S_A`.
- Phân tích E8 giữ mẫu số là toàn bộ đơn đủ H trong cùng split, phân theo trạng thái giao và review. Các metric ML dùng mẫu số có nhãn trong `S_A` hoặc `S_B` tương ứng. Báo nhóm `DELIVERY_TIME_UNKNOWN` riêng trong audit và bảng coverage. Điều kiện giao trong H có thể loại các đơn giao rất trễ. Đo độ nhạy qua E15.

### 2.4.4. Sơ đồ tập mẫu và nhãn

```text
All orders in split
  ├─ purchase timestamp không hợp lệ        -> EXCLUDED_BAD_PURCHASE
  ├─ t_A + H > t_eval                        -> RIGHT_CENSORED
  └─ t_A + H <= t_eval
       ├─ thiếu bằng chứng thời điểm giao    -> DELIVERY_TIME_UNKNOWN
       ├─ xác định không giao trong H       -> NOT_DELIVERED_IN_H
       └─ giao trong H
            ├─ thiếu phản hồi trong H       -> MISSING_REVIEW_IN_H (Y_main = null)
            └─ có phản hồi trong H          -> S_A (Y_main = 1/0)
                 ├─ thứ tự B không đạt      -> A_ONLY
                 └─ t_A < t_B < phản hồi    -> S_B (A/B matched)
```

Ghi số đơn, tỷ lệ dương và lý do loại theo từng split. Dùng chung bảng nhãn canonical cho Raw/Repaired. Khi phân tích độ nhạy thay phản hồi đầu bằng phản hồi cuối, chỉ xét các phản hồi hợp lệ nằm trong cùng H và đã xuất hiện tại `t_eval`. Cách này giữ điều kiện đủ mẫu của phép so sánh chính sách nhãn.

---

### 2.4.5. Danh mục loại mẫu và kiểm toán bỏ sót đơn giao chậm

Phải kiểm toán toàn bộ đơn theo **đúng một lý do ưu tiên** để tổng các nhóm khớp `n_all` của từng split. Thứ tự quy tắc: lỗi purchase → chưa đủ H → thời điểm giao không xác minh được → xác nhận giao sau H hoặc không giao trong H → giao trong H nhưng không có review trong H → `S_A`. Các trạng thái phụ (ví dụ review xảy ra trước giao, review đến sau H, hủy đơn) được lưu **thành cờ riêng**, không đếm cộng vào phân hoạch chính.

| Nhóm/mã | Y_main dùng cho ML | Phân tích phải báo |
|---|---|---|
| `RIGHT_CENSORED` | `null` | `t_A+H>t_eval`, số đơn cuối mỗi cohort |
| `DELIVERY_TIME_UNKNOWN` | `null` | `order_status` cuối kỳ không chứng minh thời điểm giao |
| `DELIVERED_AFTER_H` | `null` | Số đơn giao trễ qua H nhưng vẫn có thể để review muộn |
| `NOT_DELIVERED_IN_H` | `null` | Chưa giao/hủy/không xác định giao thành công trước H; tách subgroup bằng cờ |
| `MISSING_REVIEW_IN_H` | `null` | Đã giao trong H nhưng không có review trong H; có thể review muộn hơn |
| `S_A` | `0` hoặc `1` | Đã giao và review hợp lệ trong H |
| `S_B` | Không là phân hoạch độc lập | Tập con của S_A với `t_B<label_available_at` |

Đặc biệt báo `n_delivered_after_H / n_matured`, tỷ lệ review thấp trong các đơn **có review sau H** (chỉ mô tả hậu nghiệm) và sự thay đổi coverage ở H phụ. Không tự gán lớp tốt cho bất kỳ nhóm `null` nào. E8 mô tả *selection bias* nhưng không tuyên bố đã hiệu chỉnh được nó.

## 2.5. Kiểm toán JOIN và ràng buộc toàn vẹn

**Nguy cơ:** JOIN 2 items × 2 payments × 2 reviews có thể tạo **8 dòng** trong cùng đơn; nếu sau đó tính tổng sẽ làm phóng đại giá, phí vận chuyển, thanh toán và số mẫu.

**Thiết kế bắt buộc:**

1. `items_agg = GROUP BY order_id`: `item_count` đếm `order_item_id` hợp lệ (không dùng `count(*)` trên `explode_outer`), `seller_count_distinct`, `sum_item_price`, `sum_freight`, `max_distance_km`, category/physical features.
2. `payments_agg = GROUP BY order_id`: `sum_payment_value`, `payment_count`, `dominant_payment_type`, `max_installments`.
3. `reviews_canonical = ROW_NUMBER() OVER(PARTITION BY order_id ORDER BY review_answer_timestamp, review_id NULLS LAST, source_row)=1`: chỉ cột nhãn + timestamp dùng kiểm định.
4. Nối trái `orders_base` với `items_agg` và `payments_agg` sau khi kiểm tra mỗi bảng phụ tối đa một dòng trên mỗi đơn. Bảng train/evaluation nối thêm `reviews_canonical` bằng `order_id` sau khi dựng xong tập đặc trưng.
5. Kiểm chứng cardinality và đối chiếu tổng trước/sau bằng `assert`, không chỉ in số dòng.

**Bất biến nghiệm thu:**

- `nunique(order_id) == count(order_features)`.
- `count(orders LEFT JOIN items_agg) = count(orders)` trước khi lọc mẫu, với khóa duy nhất ở `items_agg`. Số dòng bằng nhau loại trừ cả mất đơn lẫn nhân đơn khi kết hợp với kiểm tra khóa.
- Tổng `sum_item_price` khi tính trên order-level khớp tổng `price` từ item gốc trong phạm vi cùng đơn; tương tự `freight_value` và `payment_value`.
- Không có `order_id` nào có nhiều hơn 1 giá trị nhãn chính; nếu có, đánh cờ và quyết định theo quy tắc trước.
- Các phép kiểm tra chỉ cho phép sai số tiền tệ có quy tắc làm tròn được ghi rõ. **Test đặc biệt** mảng `items=[]`, `items=null`, `payments=[]`, item null, khóa item trùng: không được đếm dòng placeholder là một sản phẩm hoặc một lần thanh toán; tách `missing_item_count` với `item_count=0`.

## 2.6. Quy tắc sửa dữ liệu hai tầng

### R1 — sửa/tạo cờ theo quy tắc tất định, không học từ phân phối

| Mã | Vấn đề từ báo cáo sơ bộ | Hành động V6 | Cảnh báo khoa học |
|---|---|---|---|
| R1.1 | Delivered nhưng thiếu ngày nhận | Gắn cờ; **không đưa vào S_A/S_B chính khi không xác minh được giao trong H**. Có thể phân tích phụ A trên quần thể khác nếu ghi rõ. | Không dùng trạng thái cuối kỳ để suy đoán thời điểm giao; báo số loại theo cohort. |
| R1.2 | Sai thứ tự purchase/approval/carrier/delivery | Gắn cờ, giữ dữ liệu gốc; dùng timestamp chỉ khi hợp lệ với mốc dự báo | Không điền ngày sai bằng ngày khác một cách tùy ý |
| R1.3 | Một đơn có nhiều review | Dựng nhãn chuẩn từ phản hồi hợp lệ đầu tiên trước repair theo §2.4 | Giữ toàn bộ review gốc và dùng cùng bảng nhãn cho Raw/Repaired. |
| R1.4 | Trùng `review_id` ở nhiều đơn | Gắn nhóm phụ thuộc, đối chiếu điểm | Không mặc định đây là lỗi hoặc loại tất cả |
| R1.5 | Tổng payment khác tổng giá+freight | Gắn `payment_mismatch`, không tự đổi tổng | Có thể do đặc điểm giao dịch/hoàn tiền; cần kiểm chứng |
| R1.6 | Thiếu thuộc tính sản phẩm / danh mục | `unknown` + cờ thiếu; không suy diễn danh mục từ review | Tránh rò rỉ |
| R1.7 | ZIP mất số 0 đầu | Chuẩn hóa chuỗi đúng 5 ký tự | Không dùng ZIP dạng số nguyên cho JOIN |
| R1.8 | Tọa độ ngoài phạm vi Brazil | Đánh cờ, kiểm tra hợp lệ, loại khỏi ước lượng ZIP sạch | Phạm vi hình học/các bang cần xác định rõ |
| R1.9 | Tọa độ trùng lặp | **Không mặc định tất cả là lỗi**; ước lượng tọa độ theo ZIP bằng median/robust estimator, thử có/không dedup | Tần suất lặp có thể là cấu trúc nguồn |
| R1.10 | ZIP không khớp tọa độ | Gắn cờ, fallback thành phố/bang chỉ khi mapping đáng tin; otherwise missing | Ghi mức bất định địa lý |
| R1.11 | Ngày dự kiến luôn `00:00` | So sánh trễ theo **ngày Brazil được chuẩn hóa**; lưu timezone giả định | Không so `delivered_timestamp > estimated_midnight` |
| R1.12 | Tên thành phố và dịch danh mục | Chuẩn hóa chuỗi/canonical mapping theo bảng cố định | Không dùng bảng ánh xạ có nhãn hậu nghiệm |

**Đối chiếu mã implementation:** `02_spark/repair.py` giữ bộ số hiệu lịch sử, nên cùng số R1 có thể mang ý nghĩa khác bảng V6 này (ví dụ implementation R1.7 là payment mismatch, còn V6 R1.7 là chuẩn hóa ZIP). Báo cáo E9 xuất crosswalk `implementation_rule` → `v6_spec_rule` và ghi rõ khác biệt phương pháp. Implementation R1.5 vẫn giữ review cuối trong clean-order array, trong khi nhãn canonical V6 chọn review hợp lệ đầu tiên; vì vậy Raw/Repaired phải dùng bảng nhãn chuẩn riêng. Với tọa độ, code hiện hành R1.13 dùng median theo ZIP, MAD để đo độ phân tán/ngoại lai và lưu độ nhạy centroid trước/sau exact-dedup. Thay đổi này được đối chiếu trên full snapshot trong audit R1 v6 và active-generation audit v5 ngày 18/12/2026; các báo cáo E9/crosswalk cũ còn ghi mean là evidence lịch sử đã bị thay thế, không mô tả code đang chạy.

### R2 — xử lý học từ train

- `median_imputer`: fit riêng trên train, áp dụng validation/test; lưu tham số.
- `category_grouper`: gom nhóm danh mục hiếm theo tần suất **train**, giữ `unknown` cho giá trị mới.
- Winsorization tại P1/P99 là **thí nghiệm phụ**, không coi mặc định là “sửa sai”, vì giao dịch giá cao vẫn có thể là dữ liệu hợp lệ.
- `StringIndexer` / `OneHotEncoder` / scaler / target statistics (nếu dùng) đều fit train; **không** tính trung bình review toàn bộ dữ liệu làm đặc trưng.
- R1 có thể chạy trước split vì quy tắc không học thống kê nhãn, nhưng phải đóng băng mã và ghi log; mọi R2 phải fit sau khi xác định split.

## 2.7. Bộ số liệu kiểm soát chất lượng cần nộp

Báo cáo `data_quality_report` bắt buộc có: số dòng nguồn; số đơn duy nhất; số review nhiều trên một đơn; số `review_id` dùng nhiều đơn; số dòng ở từng bước lọc; tỷ lệ missing; thống kê `payment_mismatch`; số ZIP không match; phần trăm đơn có tọa độ hợp lệ; số đơn đủ điều kiện A/B; các nhóm `RIGHT_CENSORED`, `DELIVERY_TIME_UNKNOWN`, `MISSING_REVIEW_IN_H`, `NOT_DELIVERED_IN_H`; phân phối `Y_main` theo split; hash/phiên bản pipeline. Kết quả phải có `H` và `t_observation_end` tương ứng.

---
## 2.8. Mở rộng MongoDB cho website thương mại điện tử (Commerce domain)

**Kiến trúc dữ liệu:** phân tách namespace hoặc database **`research_olist_*` (offline)** và **`commerce_*` (giao dịch mới)**; không dùng khóa `order_id` Olist làm định danh đơn mới. Ưu tiên dùng `public_order_id` và `internal_order_id` riêng, truy xuất theo `source_system`. Các collection Commerce tối thiểu: `users`, `products`, `inventory`, `carts`, `orders`, `payments`, `shipments`, `reviews`, `risk_assessments`, `audit_events`, `outbox_events`; chi tiết tại Phụ lục K.

- MongoDB Commerce là **nguồn sự thật nghiệp vụ** cho order/payment/stock; pipeline phân tích chỉ có quyền đọc hoặc đọc replica/snapshot theo vai trò, không viết ngược trạng thái đơn từ mô hình.
- Mỗi dòng đơn lưu giá/thuế/phí ship/khuyến mại và đồng tiền tại thời điểm checkout, snapshot sản phẩm và người mua ở mức cần thiết. Đơn hoàn tất không phụ thuộc thay đổi giá của catalog về sau.
- `payments` lưu `provider`, `sandbox`, `provider_transaction_id`, kết quả webhook và `idempotency_key`; **không lưu dữ liệu thẻ**. Bảng review chỉ lưu nhãn 1–5 sao khi người mua được xác nhận có quyền đánh giá sản phẩm/đơn đã giao.
- `risk_assessments` tách khỏi `orders`: một order có thể có nhiều attempt, mỗi attempt lưu `model_id`, `bundle_hash`, `feature_version`, `as_of`, `decision_status`, `raw_score`, `calibrated_score` có thể null, `reason_code`. Không được lưu `Y_main` của đơn mới khi review chưa xuất hiện.
- Giữ khóa unique theo ngữ cảnh, version optimistic concurrency cho kho; chỉ mục truy vấn chính theo `order_id`, `created_at`, `payment_status`, `shipment_status` và `risk_score` trong read model. Không sinh index tràn lan khi chưa đo workload.

## 2.9. Bất biến dữ liệu xuyên vòng đời đơn Commerce

| Bất biến | Quy tắc nghiệm thu |
|---|---|
| Một checkout tạo tối đa một order cho mỗi `idempotency_key` và customer | Hai request trùng trả cùng order hoặc trạng thái nhất quán; không trừ tồn kho hai lần |
| Tổng tiền thanh toán | Server tính `Σ(item_price_snapshot × qty) + shipping + tax − discount`; không tin tổng tiền do client gửi |
| Tồn kho | Không âm; reservation/commit/release có tính nguyên tử hoặc cơ chế bù minh bạch; test hai checkout đồng thời cho sản phẩm tồn kho 1 |
| Payment | Webhook xác minh chữ ký/nguồn theo provider; cùng `provider_event_id` chỉ xử lý một lần; callback trình duyệt không xác nhận thành công thay webhook |
| Trạng thái đơn | Không chuyển `cancelled→delivered` hoặc `refunded→paid` tùy tiện; lưu lịch sử chuyển trạng thái |
| Review | Review chỉ của giao dịch hợp lệ đã giao; khóa chính sách một/multiple review; có thời điểm trả lời thực |
| Phân biệt nguồn | Dữ liệu `source_system=olist` không thể tạo giao dịch Commerce; dữ liệu live không vào tập test Olist |
| AI | Lỗi/timeout của AI **không khiến order/payment thất bại**; không lộ thông tin nhãn tương lai trong feature checkout |

**Đơn vị tiền tệ:** Olist chủ yếu BRL trong dữ liệu lịch sử; website nếu dùng tiền khác phải ghi `currency` và chính sách mapping riêng. Không chuyển đổi/chuẩn hóa giá một cách thầm lặng hoặc đưa giá VND vào bộ mô hình BRL mà không phân tích sai lệch phân phối.

---

# CHƯƠNG 3. KẾT NỐI, TRUY VẤN VÀ XỬ LÝ DỮ LIỆU BẰNG PYSPARK

## 3.1. Nhiệm vụ PySpark trong hệ thống

1. Kết nối MongoDB qua MongoDB Spark Connector và kiểm tra schema đầu vào.
2. Đọc nguyên bản hoặc projection cần thiết với filter pushdown, tránh quét trường review text khi chỉ cần nhãn.
3. Dựng các bảng tổng hợp riêng từ arrays, xác minh JOIN đúng một dòng/đơn (§2.5).
4. Chuẩn hóa timestamp, ZIP và tính Haversine; dựng `geo_zip_clean` từ `geolocation_raw`.
5. Áp dụng R1, xuất báo cáo QA và tập feature A/B với hợp đồng thời điểm rõ ràng.
6. Tạo bảng tổng hợp thống kê/truy vấn, xuất dữ liệu cho R, đào tạo ML và phục vụ API.
7. Thực hiện thí nghiệm MapReduce và benchmark SQL/DataFrame/RDD.

**Đường dữ liệu:** `Olist CSV → MongoDB raw → Spark read → audit → repair → aggregate → features A/B → Parquet + MongoDB → ML/R/API`.

## 3.2. Cấu hình và phiên bản tham chiếu

- MongoDB 7.x; Spark/PySpark 3.5.x; MongoDB Spark Connector 10.4.x (đúng artifact cho Scala của Spark), Java 17, Python môi trường cố định.
- `spark.sql.session.timeZone` được cố định, nhưng **giờ gốc Brazil và giả định UTC** phải được kiểm tra; không đổi nhãn timezone để che khác biệt nguồn.
- `spark.sql.shuffle.partitions` được đo và chọn theo phần cứng (ví dụ 8), không khẳng định giá trị này tối ưu trên mọi máy.
- Đọc MongoDB dùng schema explicit ở các trường trọng yếu hoặc kiểm tra độ bao phủ schema; không giả định suy luận schema từ 1.000–20.000 document luôn đầy đủ.
- Ghi môi trường thực nghiệm: số core, RAM, bộ nhớ JVM, chế độ cache, thiết bị lưu trữ và phiên bản thư viện.

## 3.3. Thực thi JOIN an toàn

### 3.3.1. Luồng tạo `items_agg`

- `explode_outer(items)` từ đơn gốc **chỉ trong nhánh items**.
- JOIN `products` và `sellers` bằng khóa tương ứng, kiểm tra mỗi khóa duy nhất ở bảng danh mục.
- JOIN hai phiên bản bảng ZIP đã tổng hợp **theo mã ZIP** (mã người mua và từng seller).
- Haversine tính theo km, kẹp đối số số học vào miền hợp lệ; flag khoảng cách thiếu/bất thường.
- GroupBy `order_id` cho các thống kê: số **item hợp lệ** (`count_nonnull(order_item_id)`, kèm kiểm tra tính duy nhất cặp `order_id,order_item_id`), số seller phân biệt, tổng giá/ship, sản phẩm đắt nhất theo quy tắc ổn định, physical features theo tổ hợp, `max_distance_km`, `same_state_all`. Khi `explode_outer` gặp mảng trống, không tính dòng null phát sinh là item.

### 3.3.2. Luồng tạo `payments_agg`

- `explode_outer(payments)` **trong DataFrame riêng**, group `order_id`.
- Tính tổng giá trị thanh toán theo các `payment_sequential` hợp lệ, phương thức chiếm giá trị lớn nhất, `installments_max`, cờ thiếu payment.
- Không đưa `reviews[]` vào nhánh payment và không nhân payment theo số item.

### 3.3.3. Luồng tạo `reviews_canonical`

- Dựng từ review gốc, chọn phản hồi theo §2.4 và lưu cả thời điểm gửi, thời điểm trả lời, `label_available_at`, `review_score` và `review_id_selected` vào bảng nhãn.
- Chỉ JOIN vào bảng **nhãn/metadata**, không đưa điểm review vào `features_A` hoặc `features_B`.

### 3.3.4. Kiểm tra cuối

```sql
-- Pseudocode: mỗi order xuất hiện nhiều nhất một lần trong features
SELECT COUNT(*) AS total_rows,
       COUNT(DISTINCT order_id) AS distinct_orders
FROM order_features_a;
-- Điều kiện nghiệm thu: total_rows = distinct_orders.
```

```python
# Minh họa kiểm tra ở PySpark (không thay thế test đầy đủ)
assert features_a.count() == features_a.select('order_id').distinct().count()
assert features_b.count() == features_b.select('order_id').distinct().count()
# Kiểm tra tổng giá/payments bằng đối chiếu source aggregate độc lập.
```

## 3.4. Định nghĩa mốc dự báo, đặc trưng và quy tắc `as-of`

### 3.4.1. Mốc A và hai cấp bằng chứng đặc trưng

**Mốc A:** `t_A = order_purchase_timestamp`. Olist là snapshot lịch sử, không có event log cho từng thay đổi catalog/giá/địa điểm; do đó **cả A_core lẫn A_extended đều là tái dựng at-order, không phải dữ liệu vận hành được ghi log đầy đủ**.

**A_core — cấu hình chính, giả định ít nhất có thể:**

- Thuộc tính bản ghi giao dịch: tháng/ngày trong tuần của `purchase_ts`, vùng/ZIP khách gắn với đơn, số dòng item, số seller theo `items[]`, tổng giá item và phí ship của đơn.
- `est_days = order_estimated_delivery_date − order_purchase_timestamp` trong cấu hình core **chỉ nếu** đối chiếu từ điển dữ liệu xác nhận đây là lời hứa giao hàng tại checkout; luôn báo sensitivity *core_without_estimate*.
- Cần ghi **giả định snapshot transaction** đối với items/giá/ship vì Olist không có log từng lần thay đổi; chỉ dùng các trường thể hiện giao dịch tại thời điểm phát sinh đơn, không dùng review/delivery/payment chưa xác minh.

**A_extended — bổ sung nguồn catalog/địa lý chưa có lịch sử thời điểm:**

- Từ `products`: danh mục, cân nặng, kích thước, số ảnh, thuộc tính vật lý; từ `sellers`: ZIP/bang/địa điểm; từ `geo_zip`: khoảng cách Haversine, cờ cùng bang.
- Các thuộc tính này được sử dụng theo giả định *catalog/location stable*; không được tự gọi là đã xác minh **as-of** nếu không có timestamp lịch sử. Báo mức thiếu, số thay đổi chiều đặc trưng và chênh AP/Recall@5% so với A_core trên cùng cohort.
- Tất cả thống kê lịch sử từ target như seller average review, product average review phải có cửa sổ chỉ dùng nhãn đã xuất hiện trước `t_A`; chưa triển khai trong V6.

**Cấm ở cả hai cấp:** `reviews[]`, review text/time, actual delivery, delivered status, payment info chưa xác minh, thống kê được tính bằng label tương lai, thông tin phản hồi và cờ mẫu hậu nghiệm.

### 3.4.2. Mốc A1 — sau duyệt thanh toán, chỉ phân tích phụ

- `t_A1 = order_approved_at` hợp lệ, có trước giao hàng.
- Chỉ khi chứng minh được thời điểm payment-type/installments/value thực sự sẵn có trước hoặc tại `t_A1` mới cho vào A1. Nếu không, **không chạy A1** và ghi lý do.
- A1 không được gộp metric với A_core/A_extended vì khác thời điểm ra quyết định.

### 3.4.3. Mốc B — giao thành công trước phản hồi đầu tiên

- `t_B = order_delivered_customer_date`, chỉ những đơn thuộc `S_B` có `t_A < t_B < label_available_at <= t_A + H`.
- Khóa cùng dữ liệu nền, mã đơn, nhãn và cutoff cho từng cặp A/B. B thêm `delivery_days`. Nếu cả hai phía dùng cùng biến giao dự kiến đã xác minh, B có thể thêm `delay_days` và `is_late`. Với biến thể bỏ ngày giao dự kiến, B chỉ thêm `delivery_days`, vì hai biến trễ được suy ra từ ngày dự kiến. Chạy riêng cặp extended nếu cần.
- Khi timestamp chỉ có ngày, giờ không phân biệt được: đánh dấu ambiguous, không tuyên bố B có trước review nếu không chứng minh.
- B là **phân tích bổ sung sau giao nhưng trước phản hồi**, không gọi là cảnh báo trước giao hàng.

### 3.4.4. Ma trận đặc trưng theo mốc

| Nhóm biến | A_core | A_extended | A1 (phụ) | B_core trên `S_B` | B_extended trên `S_B` |
|---|:---:|:---:|:---:|:---:|:---:|
| Calendar, vùng người mua, thông tin item giao dịch | Có* | Có* | Có* | Có* | Có* |
| Giá item/phí ship giao dịch và số seller | Có* | Có* | Có* | Có* | Có* |
| Ngày giao dự kiến (`est_days`) | Có*, ablation | Có*, ablation | Có* | Cùng cấu hình A_core | Cùng cấu hình A_extended |
| Catalog: category, weight, volume, images | Không | Có** | Tùy chọn có điều kiện | Không | Có** |
| Vị trí seller, Haversine, same-state | Không | Có** | Tùy chọn có điều kiện | Không | Có** |
| Payment/type/installment/value | Không | Không | Chỉ khi xác minh | Không | Không |
| `delivery_days` | Không | Không | Không | Có | Có |
| `delay_days`, `is_late` | Không | Không | Không | Có điều kiện | Có điều kiện |
| Review/điểm/text/thời điểm và tình trạng chọn mẫu | Không | Không | Không | Không | Không |

`*`: giả định số liệu giao dịch tại lúc đặt mua có thể tái dựng từ snapshot. `**`: giả định thuộc tính catalog/vị trí ổn định chưa có version history. Không đưa `order_id` hoặc giá trị định danh thuần làm đặc trưng numeric. Không đưa các biến chỉ dùng để lọc `S_A`, `S_B` vào vector dự báo.

### 3.4.5. Bảng hợp đồng tính sẵn (`feature_availability_matrix`)

Với **mỗi đặc trưng**, lưu: `feature_name`, `source_table`, `event_time_if_any`, `available_at_evidence`, `availability_tier` (`transaction_snapshot`, `static_snapshot_assumption`, `post_event`, `forbidden`), `allowed_scenarios`, `missing_policy`, `transform_version`, `test_id`.

- Validator chạy tại bước dựng vector ETL, training và API theo allowlist của kịch bản. Từ chối `forbidden` ở mọi mốc. Với `post_event`, phải có mặt trong `allowed_scenarios`, có bằng chứng nguồn và đã xuất hiện tại `snapshot_ts` của kịch bản. Ví dụ delivery hợp lệ ở B; payment chỉ được dùng ở A1 khi đáp ứng §3.4.2. Áp dụng điều kiện về ngày dự kiến cho các biến trễ theo §3.4.3.
- Các bảng tổng hợp từ Spark/R có thể nhìn thấy review và delivery để **mô tả hậu nghiệm**, nhưng không đi vào `features_A_core/A_extended`.
- Kiểm thử E14 trên **cùng test có nhãn** với thay đổi duy nhất là tầng đặc trưng và được đăng ký trước khi đánh giá.

---

### 3.4.6. Tiêu chuẩn chứng minh khả dụng dữ liệu tại thời điểm đặt hàng

Mỗi trường A_core phải có một hàng trong `feature_availability_matrix` với bằng chứng cụ thể: `order`/`item` như ảnh chụp giao dịch gốc, nguồn cột, thời điểm mốc, quy tắc transform và kiểm thử cấm biến hậu nghiệm. **Không** coi "có trong CSV cuối kỳ" là bằng chứng đã có trong hệ thống tại checkout. Các biến A_extended tiếp tục được ghi nhãn `static_snapshot_assumption`.

- Mẫu lỗi bắt buộc: có thể đưa `order_status='delivered'` và `review_score=1` vào DataFrame mô tả hậu nghiệm, nhưng API/feature builder A phải từ chối chúng dù chúng đang nằm trong cùng document MongoDB.
- Không dùng `order_id`, `customer_unique_id` làm ordinal numeric feature; mọi thống kê về seller/customer lấy từ quá khứ phải tính theo `available_at <= t_A`, không chỉ theo `purchase_ts`.
- E14 ghép đúng `order_id` ở A_core/A_extended, chỉ cho phép sự khác biệt ở những trường được phép, ghi danh sách cột `added/removed` và tỷ lệ missing; không chọn tier thắng sau khi nhìn test.

## 3.5. Truy vấn PySpark bắt buộc

| Mã | Truy vấn nghiệp vụ | Kỹ thuật | Đầu ra |
|---|---|---|---|
| Q1 | Số đơn, giá trị đơn theo tháng | `groupBy`, time bucket | `agg_monthly_orders` |
| Q2 | Phân phối review 1–5 sao theo tháng/bang | JOIN nhãn canonical + group | `agg_review_distribution` |
| Q3 | Tỷ lệ giao trễ và tỷ lệ review thấp theo bang | case/group, denominator rõ | `agg_state_risk` |
| Q4 | Review thấp theo nhóm thời gian giao | bucket, group | `agg_delay_score` |
| Q5 | Khoảng cách, phí ship và review thấp theo nhóm khoảng cách | feature join, bucket | `agg_distance_risk` |
| Q6 | Review thấp theo danh mục có số đơn tối thiểu | `COUNT DISTINCT order_id`, `HAVING` | `agg_category_risk` |
| Q7 | Tỷ lệ và giá trị theo phương thức thanh toán | payments_agg; không nhân dòng | `agg_payment_mix` |

Mỗi truy vấn phải nộp SQL hoặc DataFrame code, giải thích đầu vào, đếm số dòng trước/sau, kết quả bảng, thời gian chạy và ít nhất một phép đối soát pandas/MongoDB.

**Kết quả chạy V6 (18/12/2026):** Q1–Q7 đã chạy bằng PySpark trên snapshot Olist `READY / APPROVED / REPAIRED`, tổng 99.441 đơn. Bảy bảng đều khớp phép tính pandas độc lập; join giữ 99.441 dòng/ID duy nhất, tách riêng 112.650 dòng items và 103.886 dòng payment trước khi tổng hợp. Tổng giá item, cước và payment lần lượt là 1.359.164.370, 225.190.954 và 1.600.887.212 đơn vị tiền nhỏ nhất. Artifact ghi input/output counts, thời gian và định nghĩa mẫu số cho từng query; các bảng là mô tả hồi cứu. [Q1–Q7 report](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md) · [Acceptance](../artifacts/v6/research/ch3-spark-queries-20261218-v1/acceptance.json).

## 3.6. MapReduce: minh họa cơ chế và tính đúng đắn

**Bốn cách cài đặt:** Python tuần tự (`MR-Py`), Python đa tiến trình với local combiner (`MR-MP`), PySpark RDD (`MR-RDD`) và Spark DataFrame/SQL (`DF`).

| Job | Dữ liệu/khóa | Đầu ra | Mức ưu tiên |
|---|---|---|---|
| J1 | Tọa độ gốc theo ZIP | count, median hoặc mean/variance, min/max; nếu median không kết hợp đơn giản thì thiết kế riêng mergeable summary/đánh dấu khác phép tính | P1 |
| J2 | Cặp bang seller × customer | số đơn, tỷ lệ trễ và 1–2 sao | P1 |
| J3 | Bình luận theo nhóm rating | word count chỉ cho thống kê hồi cứu | P2 |
| J4 | Danh mục × tháng | số đơn, số review thấp | P2 |

**Lưu ý J1:** mean có thể gom bằng `(sum_lat, sum_lng, n)` và `reduceByKey`; median chính xác không phải phép gộp đơn giản giữa các median cục bộ. Nếu dùng median trong `geo_zip_clean`, triển khai riêng bằng sort/aggregate có kiểm thử; không gọi mean là median.

**Thử nghiệm đúng đắn:** bốn cách chạy cùng phép toán tương đương phải khớp tổng và số dòng; so sai số float trong ngưỡng cho phép, theo dõi thứ tự phép cộng và precision. Không so thời gian của các cách cài đặt khi mỗi cách đang tính một thống kê khác nhau.

**Kết quả hiện hành:** E12 chạy J1–J4 trên cùng source/repair/feature lineage đã duyệt. Có 360 timing rows và 120 median cells; mỗi cell có ba lượt đo. J1–J4 parity được xác nhận trong từng repeat tại ×1: sai số nguyên tối đa 0, sai số float tối đa `2,154e-9` dưới tolerance tuyệt đối `1e-8`. Input và RDD partitions được giữ cố định ở 256; ×2/×5 là timing-only synthetic replicas. MR-Py là baseline một tiến trình ở worker=1; MR-MP, RDD và DataFrame chạy worker 1/2/4. Một host ghi nhận Darwin arm64, 12 CPU logic, 24 GiB RAM. Không suy ra scale-out hoặc hiệu năng production. [E12 repeated report](../artifacts/v6/research/e12-repeated-20261219-v1/report.md) · [Raw runs](../artifacts/v6/research/e12-repeated-20261219-v1/runs.csv) · [Medians](../artifacts/v6/research/e12-repeated-20261219-v1/cell_medians.csv).

## 3.7. Benchmark dữ liệu mở rộng

- Quy mô gốc ×1; bản tổng hợp ×2/×5/×10 **chỉ để benchmark**, không dùng huấn luyện mô hình và không thổi phồng số mẫu độc lập.
- Sinh các bản sao có `order_id`, `customer_id`, `payment_id` và khóa quan hệ được tái ánh xạ duy nhất; đảm bảo cardinality/joins tương tự dữ liệu gốc.
- Với dữ liệu địa lý, không nhân bản rồi áp “dedup” làm mất quy mô; định nghĩa tải benchmark đúng theo tác vụ cần đo.
- Phân biệt chi phí đọc I/O, xử lý và ghi; chạy cold/warm; ≥3 lần đo, ghi median, peak RAM, số core và lỗi hết bộ nhớ.
- Spark `local[*]` có parallelism nội bộ nhưng không chứng minh fault tolerance hay scale-out của cụm nhiều máy.

**E10 đa quy mô trên snapshot đang duyệt:** chạy cùng tác vụ tổng hợp theo tháng/bang ở ×1/×2/×5/×10, lần lượt 99.441/198.882/497.205/994.410 dòng giả lập; mỗi scale có một warm-up và ba lượt đo cho Spark DataFrame và pandas. 565 nhóm đầu ra khớp tuyệt đối, các tổng tăng tuyến tính theo bản sao. Median thời gian đọc/tổng hợp/ghi của Spark lần lượt `0,1808/0,2013/0,2225/0,1886` giây; pandas `0,0328/0,0437/0,0672/0,0922` giây. Các bản ×2/×5/×10 là bản sao tải có khóa tổng hợp, **không** phải mẫu nghiên cứu độc lập. Runtime metadata ghi Spark `local[*]` trên host Darwin arm64; không phải benchmark nhiều node. [E10 repeated report](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md) · [Acceptance](../artifacts/v6/research/e10-repeated-current-20261219-v2/acceptance.json).

---

## 3.8. Hai đường dữ liệu Offline Research và Online Commerce

| Đường dữ liệu | Nguồn | Công cụ | Yêu cầu quyết định |
|---|---|---|---|
| Offline nghiên cứu | Olist CSV → MongoDB → Spark → Parquet | PySpark, R, XGBoost | H, feature-as-of, temporal, metric trên nhãn đủ H |
| Online giao dịch | Website → Commerce backend → MongoDB | HTTP/API, MongoDB | order/stock/payment theo nghiệp vụ; không chờ Spark job |
| Online AI | `OrderPlaced` đã commit → scoring worker hoặc API → `risk_assessments` | API XGBoost **cùng bundle**; async khuyến nghị | `feature_contract`, mapping, `model_id`, timeout/fallback, no leakage |
| Analytics vận hành | MongoDB Commerce read-only → aggregation/batch → R/report | PySpark ETL; Kafka/Structured Streaming **P1** | telemetry, completeness, order funnel, drift/coverage |

**Lựa chọn ưu tiên:** Trong MVP, dùng `OrderPlaced` được lưu cùng outbox sau commit, worker bất đồng bộ lấy sự kiện và gọi API XGBoost, ghi kết quả dạng idempotent. Có thể dùng synchronous scoring sau khi order đã được ghi khi cần demo, nhưng đặt giới hạn thời gian và cơ chế dự phòng; **không để phụ thuộc XGBoost quyết định thanh toán**. Kafka không bắt buộc để chứng minh quy trình: outbox+worker/polling đủ cho P0, Kafka chỉ P1 và phải có bằng chứng vận hành nếu tuyên bố đã dùng.

**Feature-as-of từ Commerce:** snapshot tại thời điểm đặt gồm thông tin khách đã cung cấp, item count, seller count (MVP single-seller thường là 1), tổng giá item, ship và ETA nếu thực sự đã hiển thị. `risk_features` được tạo từ snapshot bất biến, có event-time và source audit; cấm lấy giao hàng thực, điểm review, refund outcome hoặc `payment_succeeded` vào A_core.

**Domain shift gate:** Trước mỗi lượt scoring, kiểm tra schema/coverage, currency, ZIP/địa lý, danh mục được mã hóa và khoảng giá ngoài miền Olist. Khi thiếu feature trọng yếu, `risk_status=UNAVAILABLE` hoặc `EXPERIMENTAL_LOW_COVERAGE`, không ép đưa giá trị sai rồi hiển thị xác suất có vẻ chính xác. Cảnh báo chỉ hỗ trợ nhân viên, không tự động hủy/giữ đơn hay phân biệt đối xử với khách.

## 3.9. Hợp đồng sự kiện và lịch sử dữ liệu có thời điểm

- Sự kiện `OrderPlaced`, `OrderCancelled`, `OrderShipped`, `OrderDelivered`, `ReviewSubmitted` theo schema `commerce.orders.v1`. Sandbox ghi `PaymentSucceeded`, `PaymentFailed` và `PaymentRefunded` theo `commerce.payments.v1`. Envelope dùng `event_id`, `event_type`, `order_id`, `aggregate_version`, `occurred_at`, `schema_version` số nguyên, `correlation_id` và `payload` theo [hợp đồng sự kiện](../contracts/events/).
- Giao dịch ghi order và outbox event trong một ranh giới nhất quán; consumer chống trùng `event_id`, có retry/backoff và lưu dấu vết terminal failure. Trong MVP polling, kết quả cuối `UNAVAILABLE` cùng `event_id`/attempt ID trong `risk_assessments` đóng vai trò sổ lỗi cuối; không tuyên bố có Kafka DLQ. Nếu chưa triển khai transactional outbox, phải công bố nguy cơ dual-write và không gọi là exactly-once.
- Mọi event chỉ tiến dữ liệu theo thời gian; review mới là nhãn đến sau. Không cập nhật lại feature tại mốc đặt hàng bằng dữ liệu hậu nghiệm.
- PySpark xử lý được batch replay từ các bản ghi sự kiện đã lưu, phục vụ nghiên cứu drift và tính lại KPI; nếu dùng Kafka/Spark Structured Streaming phải đo latency, checkpoint/restart và khả năng xử lý bản tin trùng.

**Trạng thái triển khai V6:** schema sự kiện được quản lý trong [`contracts/events/`](../contracts/events/); [`write_order_event`](../services/common/commerce.py) ghi outbox trong cùng transaction với chuyển trạng thái đơn. Consumer OrderPlaced dùng `event_id` và mã attempt ổn định, retry/backoff có giới hạn, lưu từng risk assessment kể cả trạng thái terminal `UNAVAILABLE`; Spark batch [`commerce_batch.py`](../02_spark/commerce_batch.py) đọc projection allowlist, loại trùng `event_id` và từ chối event ID có payload xung đột. Phạm vi code đã hoàn tất là outbox + batch replay trên một host; Mongo/R runtime acceptance hiện hành chưa xác minh. Không tuyên bố Kafka/Structured Streaming, cluster scale-out hay chất lượng dự báo online. T41 vẫn `BLOCKED_REFERENCE` vì timezone nguồn Olist chưa có attestation có thẩm quyền; E19 online vẫn `NOT_EVALUABLE_YET`.

---

# CHƯƠNG 4. THỐNG KÊ VÀ KIỂM ĐỊNH BẰNG R

## 4.1. Nguồn đầu vào và yêu cầu tái lập

- R 4.x đọc Parquet đã xuất từ PySpark (`arrow`) hoặc query MongoDB (`mongolite`).
- Các tập phải có `order_id`, `review_score`, `Y_main`, `Y_sens`, `split`, `scenario`, `data_version` và những biến phù hợp theo mục đích.
- Các phép kiểm định giải thích dùng dữ liệu mô tả hậu nghiệm được phép có `is_late`/`delivery_days`, nhưng **không** trộn bảng giải thích hậu nghiệm với bảng đặc trưng dự báo A.
- Cố định `set.seed`, session info, scripts, các định nghĩa denominator và xử lý giá trị thiếu.

## 4.2. Thống kê mô tả bắt buộc

1. Phân phối review 1–5 sao, tỷ lệ 1–2 sao trên toàn bộ tập có nhãn và theo train/validation/test.
2. Số đơn, tổng giá trị, phí ship, seller-count, item-count, thời gian giao, độ trễ, khoảng cách; trình bày median, IQR, P5–P95, missing rate.
3. Tỷ lệ review thấp theo bang, tháng, danh mục, số seller; kèm **mẫu số** và CI cho tỷ lệ.
4. Biểu đồ theo nhóm trễ (đúng hạn, 1–3, 4–7, 8–14, >14 ngày) và nhóm khoảng cách; tránh chọn ngưỡng sau khi xem kết quả test.
5. Phân phối các đặc trưng A giữa train, validation, test để nhận diện drift; biến có độ dịch mạnh cần được thảo luận.
6. Phân tích chéo quần thể `reviewed` / `not-reviewed`, `delivered` / `not-delivered` với các biến biết trước để xem thiên lệch chọn mẫu.

### 4.2.1. Không để phân tích EDA làm lộ thông tin test

- **Development EDA:** thống kê đặc trưng và thiết kế cleaning/feature trên train và các tập validation theo thời điểm được phép; chỉ phần này mới có thể dẫn đến thay đổi pipeline.
- **Final descriptive report:** biểu đồ toàn bộ bộ dữ liệu hoặc test được tạo **sau khi đóng băng cấu hình**; chỉ dùng để mô tả và thảo luận kết quả, không quay lại chọn đặc trưng hay ngưỡng.
- Mọi figure/bảng R phải ghi `dataset_slice`, `H`, `split_version`, `label_policy_version`, `observation_end` và ngày tạo. Với thống kê có review, ghi `n_with_label / n_eligible / n_all_orders` theo ngữ cảnh.
- E8 xây bảng một dòng mỗi đơn từ `orders` và JOIN trái với đặc trưng A_core cùng thông tin cohort tại `t_eval`. Bắt đầu từ toàn bộ đơn thuộc split để giữ nhóm chưa giao và nhóm thiếu thời điểm giao. Báo số lượng, coverage, thiếu biến và standardized mean differences giữa các nhóm theo §2.4. Dùng đầu vào đã lọc `S_A` riêng cho GLM về điểm sao.

### 4.2.2. Phân tích selection bias theo toàn bộ đơn đủ H (E8 — bắt buộc)

Tạo bảng `selection_profile_v5` từ **mọi đơn thuộc cửa sổ mua** rồi join trái metadata maturity và A_core; không bắt đầu từ các đơn đã giao/have review. Sau đó, trong nhóm đủ H, báo theo thứ tự: `n_all`, `n_matured`, giao trong H, giao sau H, chưa giao trong H, không rõ giờ giao, có review trong H, có review sau H, `n_S_A`, `n_S_B`.

Đối với các nhóm khả so sánh, mô tả missing rate và *standardized mean difference* (SMD) của `order_value`, `freight`, `item_count`, `customer_state`, `est_days`, tỷ lệ đa seller. Không dùng SMD là bằng chứng thiếu nhãn ngẫu nhiên hoặc hiệu chỉnh selection bias đã thành công. Nếu mở rộng IPW/propensity, chỉ gọi là sensitivity và nêu giả định thiếu dữ liệu *missing at random* vốn khó kiểm chứng. Toàn bộ KPI rủi ro trên dashboard phải ghi rõ denominator `n_labeled` và `n_all`.

## 4.3. Kiểm định và kích thước hiệu ứng

| Câu hỏi | Phép kiểm định/thống kê | Báo cáo |
|---|---|---|
| Khoảng cách/giá/ship liên hệ điểm sao? | Spearman | ρ và CI, không chỉ p-value |
| Đặc trưng định lượng khác giữa low và non-low? | Mann–Whitney U hoặc mô hình thích hợp | effect size; median/IQR mỗi nhóm |
| Có khác biệt giữa nhiều nhóm danh mục/vùng? | Kruskal–Wallis; post-hoc được hiệu chỉnh | ε² và p hiệu chỉnh Holm |
| Giao trễ/nhiều seller liên hệ low-rating? | Chi-square/Fisher khi tần suất nhỏ | Cramér's V, chênh tỷ lệ/CI |
| Hiệu ứng đã kiểm soát biến cùng lúc? | GLM logistic; biến phân loại reference rõ | odds ratio, CI, chẩn đoán collinearity |
| Mô hình ordinal để tránh mất thông tin 1–5 sao? | `MASS::polr` (phụ) | kiểm tra giả định proportional odds; thảo luận nếu vi phạm |

Vì n lớn, p-value nhỏ không tự đồng nghĩa ảnh hưởng thực tiễn lớn. Kết luận tập trung vào độ lớn hiệu ứng, độ ổn định, CI và ý nghĩa nghiệp vụ. Các phép thử nhiều nhóm dùng hiệu chỉnh phù hợp.

## 4.4. Hồi quy logistic giải thích khác mô hình dự báo

- Mô hình **giải thích hậu nghiệm** được phép có `is_late`; mô hình **dự báo A** không được phép có biến đó.
- Hai mô hình R cần ghi rõ: `R_A` chỉ đặc trưng A và `R_B` thêm đặc trưng B (trên cùng tập S_B nếu so sánh).
- OR phụ thuộc đơn vị đo: OR cho thêm 1 km không thể xếp hạng trực tiếp với OR cho “có nhiều seller”; nếu cần so độ lớn, quy đổi khác biệt có ý nghĩa (IQR/10 km), marginal effects hoặc standardized coefficients.
- Không dùng OR như bằng chứng nhân quả; SHAP quan trọng không đồng nghĩa OR lớn hoặc biến là nguyên nhân.

## 4.5. R tham gia đánh giá mô hình

- Đọc file dự đoán từ tất cả mô hình với cùng `order_id`, `Y_main`, `score`, `split` và `run_id`.
- Tính lại ROC-AUC và thực hiện DeLong cho ROC-AUC theo cặp (khi giả định áp dụng).
- Bootstrap theo cặp chênh `AP_low`, `Recall@K`, `Brier`, `F1_low`; sử dụng cluster bootstrap khi có phụ thuộc review/customer đáng kể.
- Nếu nhiều phép so sánh mô hình, báo cáo kiểm soát kiểm định hoặc nêu rõ phân tích khám phá.
- Không dùng R/test để chọn tham số mô hình; test chỉ phục vụ kết luận cuối.

## 4.6. Sản phẩm đầu ra R

[`03_r_analysis/`](../03_r_analysis) có `descriptive.R`, `hypothesis_tests.R`, `explanatory_models.R`, `model_comparison.R` và các đầu ra bảng/hình legacy. Bàn giao V6 gồm bảng/hình từ đúng cohort, kết quả DeLong khớp `run_id` và `sessionInfo.txt` lưu cùng lần chạy. Đầu vào cho E8 selection bias cần giữ toàn bộ trạng thái giao/nhãn trong H.

### Trạng thái triển khai Chương 4 — 18/12/2026

Bundle R tái lập hiện hành nằm trong [`ch4-r-analysis-current-lineage-v2`](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md); chạy lại bằng `./.venv/bin/python 04_ml/run_v6_chapter4_r.py`. Runner kiểm tra hash và lineage rồi ghép G0 development, E8 cohort và E1 predictions theo cùng source run `f35607e5ab324790989cc982bf8697b0`, H=60, label policy `FIRST_VALID_REVIEW_ANSWER` và evaluation protocol SHA-256 `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.

- R xuất sample flow, review 1–5 theo train/validation/test retrospective; median/IQR/P5–P95/missingness của biến A_core, A_extended sensitivity và delivery/delay hậu nghiệm; phân phối state/tháng/weekday; SMD số học và phân phối category. Tỷ lệ low rating theo state, cohort tháng `America/Sao_Paulo`, seller-count, delay, distance band và category kèm mẫu số/CI. E8 giữ mọi nhóm maturity/delivery/review và cluster-bootstrap CI/SMD cho selection profile.
- Distance, same-state và đặc trưng catalog được tái dựng từ CSV snapshot theo builder có hash trong manifest. Chúng mang nhãn `A_extended_static_snapshot_assumption`, không được coi là xác nhận feature đã tồn tại tại checkout. Ngưỡng distance lấy quantile từ train; category hiếm được gộp theo ngưỡng train.
- R xuất Spearman, Mann–Whitney/rank-biserial và median shift, Kruskal–Wallis/ε², Dunn-Holm, chi-square/Fisher/Cramér’s V, R_A/R_B logistic với cluster-robust SE và ordinal `MASS::polr` phụ trợ. Wald diagnostic kiểu Brant dùng covariance theo customer/review cluster, **bác bỏ proportional-odds** trên development cohort (`p < 2,2e-16`); ordinal model chỉ là phân tích phụ.
- Bốn model dùng cùng 13.558 test order IDs. AUC/DeLong ghép cặp, Holm correction và 1.000 paired cluster-bootstrap resamples cho AP, Recall@5%, Brier, F1 được tính lại trong R. ROC-AUC/AP/Brier/F1 của R khớp E1 đã đóng băng dưới `1e-12`; không cặp DeLong nào có ý nghĩa sau Holm. Đây là quan sát hồi cứu; test `partially_exposed`.
- §4.7 có R report từ fixture Commerce 10 đơn ở [`r_report_status.txt`](../artifacts/v6/commerce-batch/20261215T063021Z-dbf9cf5c/r_report_status.txt): `DESCRIPTIVE_ONLY`, inference/model metrics chưa tính; không phải dữ liệu live. Online quality vẫn `NOT_EVALUABLE_YET` theo [maturity audit](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md).
- Report, CSV, figures, R `sessionInfo`, source lineage, builder/source code hashes và hash từng output được lưu trong [manifest](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/manifest.json).

**Trạng thái:** hoàn tất 100% phạm vi triển khai kỹ thuật của Chương 4 (§4.1–4.7). Chưa đủ điều kiện kết luận nghiên cứu cuối: formal protocol còn `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, A_extended chịu giả định snapshot tĩnh và Commerce online-quality `NOT_EVALUABLE_YET`. Không dùng bảng legacy tại `03_r_analysis/tables` làm bằng chứng current-lineage.

---

## 4.7. Báo cáo R trên dữ liệu Commerce sau triển khai

- Dùng bảng chỉ **đơn Commerce đã đủ H** để báo phân phối `review_score` theo tháng/cohort; đơn chưa review trong H giữ nhãn null. Không nhập chung nhãn Commerce vào kết quả Olist `MEASURED_V6`.
- Trước khi đủ số review quan sát được, chỉ trình bày thống kê mô tả, tỷ lệ order được chấm điểm, missing features, sự cố inference và coverage; không đưa ra AP/ROC-AUC như kết quả online.
- Sau khi nhãn trưởng thành và có số mẫu thích hợp, mới xây báo cáo `LIVE_OBSERVATIONAL` về AP, Brier, calibration, prevalence, subgroup/feature drift với CI; ghi rõ selection bias như nghiên cứu chính.
- Có thể dùng R kiểm định khác biệt phân phối feature giữa Olist và Commerce, nhưng **kiểm định drift không tự chứng minh** mô hình sai hay đúng trên thị trường mới. Các quyết định thay đổi mô hình phải tuân thủ giao thức dữ liệu mới và phân quyền phát hành.

---

# CHƯƠNG 5. XGBOOST, KIỂM SOÁT RÒ RỈ, GIẢI THÍCH VÀ PROTOTYPE

## 5.1. Phát biểu bài toán học máy và đại lượng cần ước lượng

Cho đơn `i` với thời điểm mua `t_A,i`, xây dựng vector `x_i(t_A)` chỉ từ thông tin được phép ở §3.4. Đầu ra XGBoost là **điểm xếp hạng rủi ro** khách hàng đưa ra phản hồi đầu tiên 1–2 sao trong cửa sổ H. Nếu hiệu chỉnh tốt và quần thể đủ tương đồng, điểm có thể diễn giải thận trọng là xác suất có điều kiện trên nhóm **delivered + reviewed within H**.

- `Y_main = 1` nếu phản hồi đầu tiên hợp lệ trong H có 1–2 sao; `0` nếu có 3–5 sao; `null` nếu không có nhãn quan sát được trong H.
- `Y_sens` loại 3 sao để phân tích độ nhạy, không được dùng như xác suất cho toàn bộ đơn.
- **Mốc chính:** A_core khi mua; **A_extended** là sensitivity có giả định snapshot; **B_core** bổ sung kết quả giao hàng sau giao nhưng trước review trên `S_B`.
- Không dùng review, delivery, trạng thái delivered, điều kiện đủ mẫu hay biến tạo từ label làm predictor tại A.
- Đơn vị: `order_id`; split theo purchase date; chưa đánh giá khả năng triển khai chính xác trên toàn bộ đơn mới đặt.
- Đo chỉ số trên **đúng population có nhãn**. `Recall@5%` là phát hiện trong 5% đơn của population test được chấm, không phải 5% mọi đơn mới.

## 5.2. Temporal protocol, late labels và kiểm toán test độc lập

### 5.2.1. Giao thức bốn giai đoạn và quy tắc tuổi nhãn

Đặt `b0 < b1 < b2 < b3 < b4`, chia thời điểm mua thành các khoảng `train=[b0,b1)`, `val_tune=[b1,b2)`, `val_calibrate=[b2,b3)`, `test=[b3,b4)`. Đặt:
- `t_fit=b1`: thời điểm giả lập fit mô hình đầu tiên;
- `t_tune=b2`: thời điểm giả lập chọn tham số/early stopping;
- `t_lock=b3`: thời điểm đóng băng bundle, calibration và ngưỡng;
- `t_observation_end`: hạn cuối có thể quan sát nhãn của bản dữ liệu gốc.

**Giao thức chính chốt `H_primary` trước khi tính metric test** bằng profiling giai đoạn phát triển, không xem AP trên test. Mỗi giai đoạn sử dụng **cohort trưởng thành** thỏa đồng thời:

1. `t_A + H_primary <= t_eval` với `t_eval` lần lượt là `t_fit`, `t_tune`, `t_lock` hoặc `t_observation_end`.
2. `0 < (label_available_at - t_A) <= H_primary` và nhãn được quan sát không muộn hơn `t_eval`.
3. Điều kiện delivered trong H được xác nhận không muộn hơn `t_eval`; sản phẩm chỉ kết luận trên quần thể có nhãn.
4. Khóa và lọc trên **đơn vị order**, không lọc dựa vào score của mô hình hay kết quả nhãn tương lai ở mốc `t_eval`.

**Điểm then chốt:** Chia khoảng ngày mua liên tục không có nghĩa được dùng mọi đơn ở sát ranh giới. Ví dụ, ở cuối train có các đơn chưa đủ H ngày theo dõi trước `t_fit`; các đơn này phải **không tham gia fit** ở thời điểm đó, kể cả khi phản hồi nhanh đã xuất hiện. Quy tắc tương tự cho `val_tune` và `val_calibrate`, tránh thiên lệch ưu tiên nhãn đến nhanh. Những khoảng đơn chưa trưởng thành tại thời điểm mỗi bước được báo riêng như *embargo by maturity*, không tự gán nhãn.

**Ví dụ giả lập (chỉ để giải thích logic, không phải lịch cắt thực tế):** Với `H=60 ngày`, đơn mua ngày 10/01 không thể được dùng để fit mô hình vào 01/02 theo giao thức cohort trưởng thành, ngay cả khi khách đã đánh giá vào 20/01. Có thể dùng trong bước fit/kiểm định muộn hơn khi đã có 60 ngày theo dõi.

| Tập | Khoảng ngày mua | Khóa thông tin tại | Điều kiện mature | Vai trò |
|---|---|---|---|---|
| Train | `[b0,b1)` | `t_fit=b1` | `t_A+H <= b1` | Fit preprocess, model |
| Val_tune | `[b1,b2)` | `t_tune=b2` | `t_A+H <= b2` | Hyperparameters, early stopping |
| Val_calibrate | `[b2,b3)` | `t_lock=b3` | `t_A+H <= b3` | Platt/isotonic, ngưỡng |
| Test | `[b3,b4)` | `t_observation_end` | `t_A+H <= t_observation_end` | Chấm cuối, **không tối ưu** |

Tính `matured` theo `t_eval` và lưu vào `split_membership`. Trước khi khóa, kiểm tra số đơn đủ H ở mọi giai đoạn và số dương của tập phát triển. Một cửa sổ validation ngắn hơn H sẽ rỗng sau lọc maturity. Dùng `split_manifest` ghi mốc ngày, timezone, H, hash danh sách đơn, số đủ H, số có nhãn và tỷ lệ dương. Nếu test thiếu lớp để tính metric đã đăng ký, báo giá trị chưa tính và lý do. Mọi thiết kế bổ sung sau khi xem test được ghi là phân tích hồi cứu.

**Ràng buộc thực tế:** Sử dụng `order_status='delivered'` từ snapshot lịch sử là điều kiện hậu nghiệm. Với mỗi tập mô phỏng theo `t_eval`, phải kiểm chứng ngày giao đã xảy ra trước `t_eval`; nếu không xác minh được thì loại khỏi tập fit/eval tương ứng. Hệ thống không được dùng trạng thái delivered để tạo đặc trưng A.

### 5.2.2. Quy trình chọn H, cutoff và kiểm tra tính khả thi — không tối ưu trên test

1. **Đóng băng nguồn trước:** ghi hash 9 CSV/Parquet, thời điểm kết thúc quan sát và phiên bản parser timezone. Tách test tiềm năng theo thời điểm mua mà không xem metric mô hình hoặc tỷ lệ low trong phần test. Công bố test đã bị dùng trong legacy trước đây theo §5.2.3.
2. **Chỉ dùng cohort development để đề xuất H:** tổng hợp phân phối `purchase → delivery`, `purchase → first review answer`, tỷ lệ đủ H, số nhãn và số dương ở các mốc mô phỏng. Có thể xem 30/60/90 ngày như **ứng viên minh họa**, không là H đã chọn. Khóa quy tắc lựa chọn H và các ngưỡng mẫu tối thiểu trong report trước khi chạy test.
3. **Tính khả thi trước khóa:** với mỗi ứng viên H và `b0..b4`, tính `n_matured`, `n_labeled`, `n_positive`, `n_negative` tại `t_eval` của train, `val_tune` và `val_calibrate`, kể cả phần cuối mỗi khoảng chưa đủ H. Với test chỉ kiểm tra khoảng ngày mua, `n_matured` theo trục thời gian và độ phủ nguồn ở mức tổng quan. Chỉ tính `n_labeled`, `n_positive`, `n_negative` trên test sau khi khóa theo bước 4.
4. **Khóa lựa chọn từ dữ liệu phát triển:** chọn H/cutoff bảo đảm các tập development có cả hai lớp và đủ số mẫu theo **ngưỡng nêu trước**. Chỉ kiểm tra khả năng theo dõi của test bằng trục thời gian/độ phủ nguồn, **không** xem AP, ROC-AUC hay tỷ lệ thấp của test để đổi cutoff. Nếu không tồn tại cấu hình khả thi, kết thúc với `PROTOCOL_NOT_FEASIBLE` hoặc công khai đánh giá hồi cứu; không lén nới H cho đẹp kết quả.
5. **Lưu bằng chứng:** `horizon_selection_report.md`, `temporal_feasibility.csv`, `source_coverage_report.json`, `protocol_manifest.json` với hash và người phê duyệt. Một thay đổi sau khóa tạo protocol mới, không được ghi đè dấu vết.

**Đề xuất ngưỡng cần định nghĩa trước khi chạy (`TBD`, không phải kết quả):** `minimum_train_positive`, `minimum_tune_positive`, `minimum_calibrate_positive`, `minimum_test_positive_for_reporting`; quy tắc khi thiếu lớp ở test (`NA`, không dịch cutoff theo metric); khoảng ngày có khả năng nhãn quan sát; và ngân sách tune/compute. Test positive count chỉ được sử dụng để **xác định metric có thể tính và nêu độ bất định sau khi khóa**, không được dùng để tối ưu giao thức.

**Cảnh báo sai lệch chọn mẫu:** điều kiện giao trong H có thể loại đơn giao chậm và đơn đánh giá sau H. Bắt buộc báo `n_delivered_after_H` và `n_late_review` theo §2.4.5, E8/E15. Không gọi `S_A` là toàn bộ đơn đặt hàng.

### 5.2.3. Khóa giao thức và kiểm toán mức độ test đã được sử dụng

Trước E1, dùng `test_exposure_audit.csv` để đối chiếu danh sách test V6 với hợp mã đơn test từ các run legacy có thể truy vết, theo từng run và trên hợp tập. Ghi metric đã xem, quyết định liên quan và nguồn không thể phục hồi. Với E6 `M1` phân tầng, đánh dấu mọi tập test tái dựng từ `splits.parquet` và mã nguồn là bằng chứng tái dựng. Ghi rõ mẫu số overlap là tập test đề xuất trước H hay tập có nhãn sau H.

| Trường | Giá trị | Quy tắc |
|---|---|---|
| `protocol_lock_status` | `draft` → `locked_for_test` | Khóa khi đã ghi H, `t_observation_end`, ranh giới ngày, hợp đồng đặc trưng, quy trình fit/tune/calibration, metric và audit với các khoảng trống đã nêu. Lưu hash manifest, commit và thời điểm khóa trước khi xem phân bố nhãn hoặc metric trên test V6. |
| `test_independence_status` | `untouched` | Có lịch sử đủ để xác nhận tập được giữ ngoài các quyết định thiết kế. Có thể mô tả là hold-out độc lập trong phạm vi quần thể được đánh giá. |
| `test_independence_status` | `partially_exposed` | Có bằng chứng chồng lấn hoặc ảnh hưởng gián tiếp. Báo cáo theo đánh giá hồi cứu. |
| `test_independence_status` | `exposed` | Có bằng chứng dùng test để chọn mô hình, đặc trưng hoặc cutoff. Báo cáo khám phá/hồi cứu. |
| `test_independence_status` | `unknown` | Thiếu lịch sử để kết luận. Có thể khóa và chấm hồi cứu, ghi “chưa chứng minh test độc lập”. |

Đánh giá hồi cứu có thể dùng rolling-origin với các mốc cố định từ trước để đo độ ổn định giữa các cohort. Báo rõ loại bằng chứng ngay cạnh metric. Tránh tạo test mới bằng cách loại các đơn nằm trong test legacy khi việc loại phụ thuộc nhãn cũ, như ví dụ ở §0.2. Xác nhận độc lập cần tập được giữ ngoài thiết kế hoặc dữ liệu mới phù hợp.

Nguồn audit gồm `04_ml/output/experiment_results.json`, `04_ml/output/predictions.parquet`, `04_ml/output/splits.parquet`, `04_ml/output/week7_ml_experiments.json` và lịch sử quyết định trong repo.

### 5.2.4. Hai nhánh kiểm tra bổ sung

1. **Random stratified split:** chỉ dùng để chỉ ra chênh lệch so với temporal, không dùng để chọn XGBoost cho mô hình chính hoặc chọn cutoff; nhãn và H tương thích, báo khác biệt population nếu có.
2. **Group-dependence sensitivity:** kiểm tra các đơn dùng chung `review_id` hoặc `customer_unique_id`; dùng cluster bootstrap, hoặc biến thể temporal purge các nhóm giao biên. Không trộn nhóm qua thời gian bằng cách split ngẫu nhiên gây rò rỉ.

### 5.2.5. So sánh A và B ghép cặp

- Đánh giá A_core chính trên `S_A` theo từng split đủ tuổi nhãn.
- Tạo `S_B` chỉ với các đơn ở `S_A` có `t_A < t_B < label_available_at`, giao trong H và timestamp đủ độ chính xác.
- Huấn luyện hai mô hình **A_core_on_S_B / B_core_on_S_B** trên cùng mã đơn, nhãn, split, quy trình tuning/calibration. B chỉ bổ sung nhóm giao thực tế đã chốt theo §3.4.3, với điều kiện về biến giao dự kiến áp dụng giống nhau cho cả cặp.
- Chỉ so `ΔAP = AP_B−AP_A` và Recall@K trên cùng `S_B` test, bootstrap theo cặp. Nêu `n`, prevalence, độ bao phủ B và CI. A toàn `S_A` không thể được so trực tiếp như matched A.
- Nếu làm A_extended/B_extended, báo như phép so sánh độc lập, không gộp với cặp core.

### 5.2.6. Khả năng áp dụng ngoài tập có nhãn

Đầu ra ở §5.1 có điều kiện *delivered/reviewed within H*. Khi dùng để xếp hạng đơn mới, phải gắn cảnh báo **“điểm rủi ro theo phân phối đơn đã giao và có review trong H”**. Hiệu quả của chiến lược can thiệp, chi phí hỗ trợ và độ chính xác trên toàn bộ đơn phát sinh chưa được xác minh. E8 báo mức khác biệt đặc trưng giữa các trạng thái có/không có nhãn, không điền nhãn cho nhóm chưa trả lời.

---

### 5.2.7. Decision gate và giao thức đánh giá khi bộ test đã phơi nhiễm

**Trật tự bắt buộc:** `source audit → canonical label → feature allowlist → H/cutoff feasibility (development) → legacy test exposure → protocol freeze → training/tuning/calibration → test reporting → serving parity`.

| Gate | Được chuyển bước khi | Khi thất bại |
|---|---|---|
| `G0_SOURCE` | Hash nguồn, timezone, số đơn và quy tắc JOIN xác định; T03/T04/T05 đạt | Dừng, sửa parser/nhãn, ghi changelog |
| `G1_FEASIBILITY` | H, ngày cắt, maturity và hai lớp trên dev đủ cho fit/tune/calibrate; mẫu test có thời gian theo dõi hợp lệ theo rule | `PROTOCOL_NOT_FEASIBLE`, không tự điền metric |
| `G2_EXPOSURE` | Audit legacy đủ phạm vi và gắn một trong `untouched/partially_exposed/exposed/unknown` | Không được tự nhận independent; có thể chuyển sang **retrospective** với lý do |
| `G3_FREEZE` | `protocol_manifest` đầy đủ, hash/commit, feature contract, metric/threshold/budget đã đăng ký; không còn `TBD` cốt lõi | Chưa được chạy test chính thức |
| `G4_MEASURE` | Xuất score từng đơn, metric/CI, R, n và coverage, loại bằng chứng | Không ghi `MEASURED_V6`; báo lỗi và nguyên nhân |
| `G5_SERVE` | T11/T12/T14/T21/T22 + parity batch/API PASS | Tắt hiển thị lời giải thích lỗi hoặc chấm score cũ, không demo thành công |

**Chính sách độc lập:** Với test có overlap legacy và lịch sử lựa chọn feature/mô hình chịu ảnh hưởng, mặc định báo `MEASURED_RETROSPECTIVE` nếu không có nguồn hoàn toàn mới. Việc đăng ký trước V6 tăng khả năng tái lập nhưng **không phục hồi tính độc lập của dữ liệu đã từng dùng**. CI/DeLong không sửa được selection do tối ưu trên test.

## 5.3. Mô hình so sánh và siêu tham số

| Mô hình | Vai trò | Các yêu cầu triển khai |
|---|---|---|
| B0: constant prevalence | Mốc ngẫu nhiên/prior | AP của điểm hằng bằng prevalence của tập đánh giá |
| B1: Logistic Regression | Baseline tuyến tính | Một phiên bản có/không class weight; scaler fit train |
| B2: Random Forest | Baseline phi tuyến | Đánh giá bằng đúng artifact sẽ dùng phục vụ nếu chọn RF |
| B3: Spark GBT | Baseline boosting | Ghi rõ thuật toán, điều kiện chọn siêu tham số |
| **XGB: XGBoost** | **Mô hình trọng tâm** | `objective=binary:logistic`; validation early stopping; báo cáo calibration |

**Gợi ý tìm kiếm XGBoost**, không phải kết quả tối ưu đã biết: `max_depth` {3,5,7}; `learning_rate` {0.03,0.05,0.1}; `min_child_weight` {1,5,10}; `subsample` {0.7,0.9,1.0}; `colsample_bytree` {0.7,0.9,1.0}; `reg_lambda` {1,5,10}; `n_estimators` giới hạn cao kèm early stopping trên validation. Thay đổi hợp lý theo hạ tầng và thời gian.

**Mất cân bằng:**

- Đo baseline prevalence trước khi chọn biện pháp.
- XGBoost thử `scale_pos_weight=1` và `n_negative/n_positive` **trên train**; có thể thêm class weight theo cùng budget tuning.
- Không oversample/SMOTE trước chia tập; nếu thử SMOTE, fit chỉ train và nêu hạn chế với dữ liệu one-hot/địa lý.
- Trình bày AP, Recall@K, Precision@K, F1 tại ngưỡng, confusion matrix lớp 1–2 sao thay vì chỉ Accuracy.

## 5.4. Chọn mô hình, ngưỡng và hiệu chỉnh xác suất

1. Fit tiền xử lý và ứng viên **chỉ trên train đủ tuổi nhãn tại `t_fit`**. Dùng `val_tune` đủ tuổi tại `t_tune` để chọn tham số, điểm dừng và cấu hình theo `AP_low` cho từng họ. Chỉ tune mô hình chính theo `A_core`; `A_extended` là phép so sánh đăng ký riêng. XGBoost là mô hình nghiên cứu chính, kể cả khi baseline đạt AP cao hơn.
2. Dùng `val_calibrate` **đủ tuổi tại `t_lock`** và độc lập với train/val_tune để fit Platt; isotonic là phân tích độ nhạy nếu có đủ mẫu. Nếu chọn thêm ngưỡng trên chính val_calibrate, phải báo rằng threshold có thể quá khớp tập này; không gọi đó là kiểm định calibration độc lập. Mọi giá trị ngưỡng, cách tối ưu F1 hoặc chi phí cảnh báo và `K=5%` phải nằm trong manifest trước khi đọc test; nếu số dương validation quá ít, ưu tiên ranking/top-K đã định trước hơn là threshold tối ưu thiếu ổn định. K=5% là **ngân sách giả định định trước**, không phải tỷ lệ chi phí thực. Khóa ngưỡng/K trước test và báo số mẫu, số dương.
3. Đánh giá Brier, log loss, reliability plot, tỷ lệ quan sát/dự báo theo bin, AP trước/sau calibration **trên đúng cohort có nhãn trong H của test**. Calibration có thể làm thay đổi ranking do tie hoặc phương pháp không đơn điệu tuyệt đối, nên ghi quy tắc tie-breaker §6.3.1.
4. Đóng gói booster, tiền xử lý, bộ hiệu chỉnh, ngưỡng, thứ tự đặc trưng và metadata dưới cùng một `model_id` bất biến. Ghi liên kết đến `run_id` đã đánh giá và quần thể được hiệu chỉnh.

Điểm của một bundle `M0` áp dụng cho quần thể đã loại 3 sao. Trên prototype hiện có, cần hiển thị điều kiện đó cùng score của bundle. V6 diễn giải điểm đã hiệu chỉnh như xác suất ước lượng có điều kiện trên quần thể đánh giá tương ứng.

## 5.5. XGBoost trên Spark và **một model bundle bất biến**

### 5.5.1. Artifact dùng chung cho tất cả các luồng

- Có thể huấn luyện bằng `xgboost.spark.SparkXGBClassifier` nếu môi trường hỗ trợ. Kết quả về hiệu năng chỉ là Spark `local[*]` trên một máy.
- **Không huấn luyện XGBoost lần nữa trên split khác để phục vụ API.** Xuất booster từ chính mô hình đã đánh giá và giữ kèm transform train-only, calibration, threshold, feature order/schema, label policy, cohort H, split version và commit.
- Mỗi bundle nhận `model_id` duy nhất bất biến và `bundle_hash`. Bảng `predictions`, `shap_values`, `orders_view`, cache API và bảng thực nghiệm dùng `model_id + feature_version + data_version + cohort_definition`.
- RF MLlib và RF scikit-learn là **hai thuật toán triển khai khác**; nếu cùng dùng, mỗi phiên bản có run và metric riêng. Không so bằng chỉ AP gần nhau để nói hai model tương đương.

### 5.5.2. Kiểm thử nhất quán giữa Spark và API

Kiểm tra parity trên tối thiểu 1.000 đơn có đủ vector, gồm nhóm bình thường, missing/categorical unseen, giá trị sát ngưỡng, 1–2 sao và 3–5 sao; có thể mở rộng toàn test.

| Thành phần | Phải đối chiếu | Ngưỡng/tiêu chuẩn |
|---|---|---|
| Feature schema | cùng allowlist A_core, tên, kiểu, thứ tự | Bằng tuyệt đối |
| Vector đã xử lý | Spark vs API | Sai số số học được khóa trước |
| Raw margin XGBoost | Cùng booster và vector | Sai số float khóa trước |
| Calibrated score | Cùng calibrator | Sai số float khóa trước |
| Threshold/decision | Cùng threshold | Bằng tuyệt đối, ngoại trừ trường hợp tie được định nghĩa |
| SHAP | Cùng booster và raw margin | Additivity trong log-odds và ID chính xác |
| Store/cache | `model_id`, `bundle_hash`, `feature_version`, `data_version` | Không cho phối ghép khác phiên bản |
| Ranking W2 | `risk_score` giảm dần, tie `order_id` | HTTP 200, toàn bộ trang không trùng/mất |
| Chi tiết W3 | Prediction và SHAP theo cùng ID | Fail-closed khi thiếu hoặc mismatch |

**Xử lý mismatch:** Nếu prediction đã lưu và SHAP từ bundle khác, **không** hiển thị lời giải thích như thuộc cùng dự đoán. Hoặc tính lại cả prediction+SHAP từ bundle đang phục vụ, hoặc trả trạng thái `MODEL_VERSION_MISMATCH`. `data_version`/`bundle_hash` phải tham gia cache key để không lấy điểm cũ.

**Cập nhật G2/W2/W3:** W2 có mã cho `risk_score DESC`, tie-break `order_id ASC`, điểm thiếu/khác lineage ở cuối; bộ chọn model lấy các phiên bản nhất quán từ `/orders/risk-models`. Mỗi danh sách và cursor khóa `model_id`, `bundle_hash`, `feature_version`, model `data_version`, source `data_version`, target, population và evidence; response báo số đơn có điểm trên tổng quần thể đã review sau lọc. Precompute đã ghi lineage cho 96.470/96.470 đơn trong `orders_view`; model production hiện tại mang `LEGACY_RUN`, target M0. HTTP trên Mongo live đối soát hai trang có lọc trả 5+5 đơn, không trùng và giữ lineage. HTTP fixture cô lập xác nhận tie `F002/F003` qua biên trang, null-last, điểm sai lineage được hạ về null, filter/cursor binding và mẫu số M0 `7/5`; T22 API đạt trên fixture. Unit regression cho tie/null và đổi filter/bundle đạt 2/2. Browser smoke ngày 2026-12-18 đã xác nhận W2 explorer/facets/pagination và W3 detail giả danh; risk-sort qua nhiều trang cùng release-bundle parity vẫn còn mở. W3 checker so `model_id`, `bundle_hash`, `feature_version`, `data_version`; thiếu lineage thì không xác nhận, lệch version thì fail-closed hoặc tái tính score+SHAP cùng serving bundle khi có feature snapshot. Feature version lấy từ metadata hoặc fingerprint transformer; cache detail khóa cả feature/model-data version, UI hiển thị lineage. Regression W3 synthetic và version fallback đạt 14/14. HTTP + Mongo fixtures xác nhận persisted pair khớp được đọc lại và mismatch feature làm tái tính cả score+SHAP. Fixture G1 A_core phát hiện và sửa fallback `threshold.json: null` sang model metadata (`v6_g0_development`). Fixture đã dọn, số đơn production vẫn 96.470. Bundle G1 là `DEVELOPMENT_ONLY`; parity trên bundle release còn pending. [Biên bản precompute W2](../artifacts/v6/research/g2-precompute-lineage-w2-v1/report.md) · [HTTP Mongo live](../artifacts/v6/research/g2-w2-http-check-v1/report.md) · [HTTP fixture tie/null/cursor](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md) · [Unit regression cursor](../api/tests/test_risk_cursor.py) · [W3 implementation](../artifacts/v6/research/g2-w3-lineage-implementation-v1/report.md) · [W3 regression](../api/tests/test_order_lineage.py) · [W3 fixture legacy](../artifacts/v6/research/g2-w3-mongo-http-v1/report.md) · [W3 fixture G1 A_core](../artifacts/v6/research/g2-w3-g1-http-v1/report.md)

**Kết quả parity kỹ thuật hiện có (chưa đóng G5):** E1 H60 primary `S_A` có 13.558 đơn; 12.541 đơn nằm trong miền số của bundle G1 và được chấm qua cùng feature transformer/API scorer. Batch, API scorer và điểm XGBoost E1 khớp tuyệt đối trên vector, raw probability, raw margin, calibrated score và quyết định theo threshold; lần đo áp dụng tolerance `1e-9` (chưa thay thế yêu cầu khóa tolerance độc lập trước một test chưa từng dùng). SHAP log-odds của API khớp native XGBoost contributions sau grouping trong tolerance `1e-6` (chênh lệch lớn nhất 0), additivity lớn nhất `2,81e-6`, và mọi explanation mang cùng `model_id`/bundle hash với score. Response score+SHAP cũng parse được qua schema `ScoreResult` và `RiskAssessment` của Order service trong bộ nhớ. Cả 13.558 ZIP hợp lệ đều ngoài vocab ZIP train và được ánh xạ qua bucket `other` đã fit, đúng hành vi của transformer. Có 1.017 đơn trả `OOD_FEATURE_RANGE`; một request HTTP thật thiếu trường bắt buộc bị từ chối `422`, còn một request hợp lệ trả `200`. Đây là phép đo `TECHNICAL_FIXTURE` tạo từ bundle `DEVELOPMENT_ONLY`, trên test đã `partially_exposed`; chưa xác nhận xử lý outbox end-to-end, ghi/đọc Mongo, ranking W2 hoặc chi tiết W3 trên UI. Artifact và giới hạn: [G2 parity report](../artifacts/v6/research/g2-serving-parity-fixture-v1/report.md), [manifest](../artifacts/v6/research/g2-serving-parity-fixture-v1/g2_parity_manifest.json).

**Đo lại trên source lineage hiện hành:** Runner đã ký service token theo hash của đúng request body và scope RBAC `risk.score.run`; run ngày 2026-12-18 xác nhận lại cùng kết quả trên source run `f35607e5ab324790989cc982bf8697b0` đang được duyệt. 12.541/13.558 đơn trong miền bundle khớp batch/API/E1; 1.017 dòng ngoài miền bị từ chối `OOD_FEATURE_RANGE`. Bằng chứng current-lineage: [report](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md), [summary](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/g2_parity_summary.json), [manifest](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/g2_parity_manifest.json). Run này vẫn dùng G1 `DEVELOPMENT_ONLY` và E1 test `partially_exposed`; vì vậy đây là kiểm tra tích hợp kỹ thuật, không phải parity của bundle `EVALUATED_V6`, validation độc lập hay đóng G5.

### 5.5.3. Điều kiện nghiệm thu các lỗi đã ghi nhận

Review V2 ghi nhận 4/5 đơn mẫu lệch ID prediction–SHAP. Review V3 xác nhận `GET /orders?sort_by=risk_score` trả `400`. Truy vấn `sort=risk_score` trả `200` với thứ tự mặc định `purchase_timestamp`. Đóng các lỗi khi log hồi quy chứng minh các điều kiện sau. [Tham số API hiện tại](../api/app/routers/orders.py)

1. Không còn mismatch `model_id` trong tập parity và truy xuất chi tiết.
2. Batch score và `/predict` trả cùng kết quả cho vector giống nhau.
3. W2 dùng `sort_by=risk_score&sort_dir=desc`, xác minh thứ tự điểm qua các trang theo §5.7.3. W3 trả score và SHAP cùng bundle.
4. T14: API fixture đã kiểm tra detail/scoring và write-denial code 13; local deployment bật Mongo authentication, hai Analytics API báo `mongo_authenticated=true`/`mongo_read_only_principal=true`, principal role `read` bị từ chối insert code 13 ([biên bản T14](../artifacts/v6/research/g2-t14-readonly-mongo-v1/report.md)).
5. Artifact cũ `M0_random` vẫn được đánh dấu `LEGACY_RUN`, không trộn với `Y_main M1 temporal` V6.

---

### 5.5.4. Regression test đóng lỗi W2/W3 và ranh giới chức năng được phép demo

- **W2:** HTTP fixture ngày 2026-12-15 đã kiểm tra sort qua 4 trang, tie `order_id` qua biên trang, điểm null/sai lineage ở cuối, filter/cursor binding và mẫu số `7/5` ([biên bản](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md)). Unit regression cho cursor đạt 2/2. Browser smoke ngày 2026-12-18 xác nhận Researcher mở được explorer, facets, trang 10/20/50 và numbered pagination ([biên bản W2/W3](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md)); chưa phải release-bundle ranking parity.
- **W3:** với ít nhất 1.000 order (hoặc toàn bộ tập nhỏ hơn), tái chấm booster đúng bundle; so raw margin, calibrated score, threshold, SHAP additivity, hash vector và `model_id`. Một mismatch cũng phải được lưu; ngưỡng chấp nhận và tolerance cho float được đóng băng từ trước. Browser smoke xác nhận mở được detail bằng token mã hóa qua Researcher role và hiển thị mã giả danh; SHAP không có dữ liệu thì hiển thị trạng thái unavailable. Chưa kiểm tra parity trên release bundle hay mọi order.
- **Stale cache:** thay bundle hoặc `data_version` phải cache miss/invalidate. API không được dùng prediction của run A với SHAP của run B.
- **Điều kiện demo:** nếu regression chưa PASS, UI chỉ hiển thị thông tin phân tích hậu nghiệm hoặc trạng thái `NOT_VALIDATED`, không tuyên bố top-risk/SHAP được nghiệm thu.

Bảng đóng lỗi cần có: `legacy_case`, nguyên nhân sau điều tra (`TBD` khi chưa xác định), commit sửa, test mới, log PASS, sample hash, thời điểm. **Các triệu chứng được ghi trong V4 là bằng chứng kế thừa, không phải bằng chứng đã sửa.**

## 5.6. SHAP: nội dung được phép diễn giải

- Dùng `TreeExplainer` để giải thích output của XGBoost. Với phân loại nhị phân, chế độ mặc định thường giải thích **raw margin/log-odds**, không phải xác suất đã hiệu chỉnh.
- Khi dùng raw margin: kiểm thử `base_value + ΣSHAP_j ≈ margin_model`; nếu muốn so với xác suất gốc thì chuyển margin bằng sigmoid sau khi cộng. Giá trị SHAP không tự cộng thành xác suất calibrated của Platt/isotonic.
- Giao diện hiển thị 2 thành phần riêng: **điểm rủi ro sau hiệu chỉnh (nếu có, trên quần thể nhãn trong H)** và **SHAP giải thích mô hình gốc trong log-odds**; ghi rõ không gian, H, model_id và giới hạn áp dụng.
- Biến gốc categorical sau one-hot cần nhóm lại có kiểm thử (tổng SHAP theo nhóm bằng tổng cột tương ứng).
- Kiểm tra ổn định bằng ranking bootstrap/seed (nếu có), permutation importance và E3 feature ablation; **không** lấy mức khớp máy móc với odds ratio R làm tiêu chí đúng/sai.
- SHAP không chứng minh khách sẽ thay đổi đánh giá nếu doanh nghiệp can thiệp biến đó.

**Bằng chứng E3/E11 hiện có:** [E3 development-only](../artifacts/v6/research/e3-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) fit A_core/A_extended trên train, chọn theo `val_tune`, và tính SHAP trong raw margin/log-odds. Trên 8.613 đơn `val_tune`, A_extended đạt AP 0,1918; bỏ basket composition giảm AP 0,0330; SHAP additivity max `3,58e-7`. [E3 retrospective](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) báo một lần trên S_A H=60 (13.558 đơn, 1.377 nhãn low): A_extended AP 0,1864, A_core AP 0,1804; bỏ basket composition làm ΔAP −0,0506 (cluster-bootstrap 95% CI [−0,0650; −0,0393]); thêm ETA vào A_core ΔAP +0,0008 (CI [−0,0040; +0,0056]). A_core tái tạo score E1 với sai khác tối đa 0. Vì test đã `partially_exposed`, kết quả này chỉ là `RETROSPECTIVE_OBSERVATION_PROXY`, không phải holdout độc lập.

[E11 seed-stability development run](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) giữ cố định candidate/52 vòng đã chọn trong development và fit 20 seed trên train; đánh giá grouped SHAP cùng 8.613 dòng `val_tune`. AP trung bình 0,1923 (SD 0,0033; min–max 0,1872–0,1992); tương quan Spearman thứ hạng nhóm SHAP giữa seed có trung vị 1,000 (P5–P95: 0,700–1,000); sai số additivity max `4,77e-7`, 0 vi phạm ngưỡng `1e-5`. Đây chỉ là độ ổn định trong thiết kế phát triển hiện tại, không chứng minh ổn định quần thể mới hoặc quan hệ nhân quả. Hai artifact có manifest input/code/output hashes đã đối chiếu. Cả E3 và E11 đều giữ rõ giới hạn snapshot catalog/địa lý, protocol `draft` và test `partially_exposed`; không dùng làm release evidence.

## 5.7. Thiết kế prototype tối thiểu

### 5.7.1. Kiến trúc logic

```text
CSV Olist (9 files)
       |
       v
MongoDB: source/clean/label/features/logs
       |
       v
PySpark batch: QA + JOIN + feature snapshots A/B
       |                  |
       |                  +---> Parquet ---> R: EDA/GLM/tests
       v
XGBoost / baselines ---> predictions + model artifact + SHAP
       |
       v
MongoDB read models (orders_view / agg_* / experiment_results)
       |
       v
FastAPI (read-only DB user; POST /predict is non-mutating)
       |
       v
React dashboard (risk list / evidence / evaluation / data quality)
```

Phạm vi demo là dữ liệu Olist lịch sử và chấm what-if tại API. Điểm rủi ro trên danh sách đơn phải có **model_id và population label**; phần review/delivery của các đơn lịch sử đặt trong khu vực hậu nghiệm riêng, không gợi ý hệ thống từng phát cảnh báo live. Redis, bản đồ và batch SHAP là phần mở rộng theo tiến độ. Luồng xử lý đơn Commerce mới và phát cảnh báo Admin được theo dõi trong [đặc tả Commerce](olist-commerce-microservices.md).

### 5.7.2. Giao diện bắt buộc P0

| Màn hình | Đã kiểm tra hoặc có mã nguồn | Điều kiện nghiệm thu V6 |
|---|---|---|
| W1 — Tổng quan | Researcher dashboard `/admin/research/dashboard` dùng `GET /stats/overview?source=orders` và timeseries. Browser acceptance ngày 2026-12-18 hiển thị `orders` / `order_features_orders` / version `1`, 6 KPI, mẫu số giao trễ/review/khoảng cách/nhiều seller và biểu đồ tháng. API regression cô lập xác nhận cache miss theo `cache_identity` dù `data_version` tái sử dụng; API trả source generation để UI hiển thị. Dashboard tự đọc lại sau 30 giây khi trang hoạt động và đồng bộ lại KPI/biểu đồ nếu phát hiện khác generation. | PASS_UI_DATA_RENDERING, PASS_API_GENERATION_CACHE_ISOLATION, implementation/build PASS. Chưa nghiệm thu bằng browser trên một generation thật vừa được Admin duyệt. ([W1/W4 browser report](../artifacts/v6/research/g2-w1-w4-browser-acceptance-20261218-v1/report.md), [generation-cache acceptance](../artifacts/v6/research/g2-w1-generation-cache-acceptance-20261218-v1/report.md), [generation-refresh follow-up](../artifacts/v6/research/g2-w1-generation-refresh-20261218-v1/report.md)) |
| W2 — Danh sách đơn/rủi ro | Có lọc/keyset; Mongo có lineage đồng nhất trên 96.470 điểm `LEGACY_RUN`/M0; HTTP live và fixture đã đối soát. Browser smoke đã xác nhận danh sách, facets, page size 10/20/50, numbered pagination và thứ tự risk-score qua bốn trang đầu trên Researcher. | PASS cho explorer/pagination và browser ranking bốn trang đầu (`LEGACY_RUN`); T22 API fixture tie/null qua 4 trang, filter/cursor và mẫu số 7/5 đúng; unit regression cursor 2/2 pass. Chưa nghiệm thu trên bundle release hoặc các trang còn lại. Mẫu số trong browser ranking là 87.916/87.916; mẫu số live khác filter cần đọc theo response tại thời điểm truy vấn. ([fixture report](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md), [browser report](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md), [risk-sort acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md)) |
| W3 — Chi tiết đơn/cảnh báo | V2 ghi nhận có trường hợp lệch ID giữa điểm và SHAP; mã so 4 trường lineage và hiển thị phiên bản feature/data; regression lineage 14/14 pass. HTTP + Mongo fixture trên G1 A_core xác nhận `data_version` metadata, persisted pair reuse và tái tính cả cặp khi feature mismatch. Browser smoke xác nhận Researcher mở chi tiết từ token giả danh; không lộ mã đơn gốc. | PASS_UI_DETAIL_RENDERING; T21/T12 trên bundle release vẫn mở vì G1 `DEVELOPMENT_ONLY`. Khu vực hậu nghiệm delivery/review được tách riêng. ([W3 implementation](../artifacts/v6/research/g2-w3-lineage-implementation-v1/report.md), [G1 fixture](../artifacts/v6/research/g2-w3-g1-http-v1/report.md), [browser report](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md)) |
| W4 — Thực nghiệm/chất lượng | Panel đọc cặp E1/E8 mới nhất có cùng run/protocol; kiểm SHA-256. Browser acceptance 2026-12-18 hiển thị status/scope/test/protocol, H, split/cohort, mẫu số, prevalence, 5 model, 2 CI, 4 OR, 3 Spearman, timestamps và hashes. Khi coverage artifact thiếu prevalence, UI tính `n_positive / n_labeled` và đánh dấu †. | PASS_UI_DATA_RENDERING cho artifact hồi cứu hiện tại. Không gọi kết quả là `MEASURED_V6` hoặc kiểm định độc lập: `MEASURED_RETROSPECTIVE`, protocol `draft`, test `partially_exposed`. ([W4 browser report](../artifacts/v6/research/g2-w1-w4-browser-acceptance-20261218-v1/report.md), [W4 report](../artifacts/v6/research/g2-w4-research-panel-v1/report.md), [timestamp follow-up](../artifacts/v6/research/g2-w4-run-timestamp-v1/report.md)) |

What-if, thống kê R trên web, bản đồ vận chuyển, Sankey và benchmark cache là phần mở rộng demo. Dữ liệu R và kết quả thực nghiệm vẫn là sản phẩm nghiên cứu theo §7.

### 5.7.3. Thiết kế API gọn

| Endpoint Analytics | Hiện có | Bổ sung cho V6 |
|---|---|---|
| `GET /health` | `status`, MongoDB/Redis state, `cache_mode`, `data_version`, `read_only`, `mongo_authenticated`, `mongo_read_only_principal`. `read_only=false` là do API có mutation duyệt/thu hồi nguồn được RBAC bảo vệ; connection Analytics tới Mongo vẫn read-only. | Không trả cờ cấu hình URI principal duyệt nguồn; readiness của workflow chỉ hiển thị qua endpoint review đã được permission bảo vệ. Có thể bổ sung trạng thái bundle nếu dùng endpoint để nghiệm thu model. |
| `GET /stats/overview` | KPI theo nguồn và collection. | Gắn phiên bản và mẫu số cho chỉ số dùng trong demo. |
| `GET /orders` | Lọc, phân trang keyset và page-number. | Mã hỗ trợ `sort_by=risk_score&sort_dir=desc`; giữ bundle/feature/model-data/source-data version trong cursor và metadata response. `/orders/risk-models` liệt kê cohort chọn được. Log HTTP live và fixture đã có; browser xác nhận sort bốn trang đầu trên `LEGACY_RUN`; bundle release chưa được kiểm tra. |
| `GET /orders/{id}` | Chi tiết, prediction và SHAP. | So `model_id`, `bundle_hash`, `feature_version`, `data_version`; thiếu/lệch thì tính lại score+SHAP theo serving bundle hoặc fail-closed. Loader fallback `data_version` từ threshold sang metadata; regression 14/14 pass. HTTP + Mongo G1 fixture xác nhận persisted pair reuse và mismatch feature recompute cả cặp; cache khóa model/feature/data version. Browser/runtime parity trên bundle release còn cần nghiệm thu. ([G1 fixture](../artifacts/v6/research/g2-w3-g1-http-v1/report.md)) |
| `GET /experiments` | Kết quả theo run, hiện trả artifact cũ. | Gắn giao thức, `split_version` và loại bằng chứng. |
| `GET /quality/profile`, `GET /quality/repair-log` | Hồ sơ nguồn và nhật ký sửa. | Bổ sung số liệu kiểm tra nhãn, JOIN và lý do loại mẫu. |
| `POST /predict` | Chấm what-if theo bundle A/M0. | Kiểm tra hợp đồng feature A, trả score của bundle đã đánh giá và giữ luồng dự đoán không ghi dữ liệu nghiệp vụ. |

Khi xếp hạng rủi ro, thứ tự mặc định của chế độ này là `risk_score DESC`, các điểm bằng nhau sắp theo `order_id ASC`, điểm thiếu hoặc không thuộc lineage đã chọn để cuối. Cursor giữ thứ tự, bộ lọc và phiên bản model/bundle/feature/model-data/source-data/label qua các trang. Fixture HTTP ngày 2026-12-15 đã xác nhận 4 trang, tie qua biên, null/sai lineage ở cuối, bộ lọc và mẫu số; thứ tự kết quả khác thứ tự mặc định theo ngày mua. Unit regression cursor đạt 2/2. Browser ngày 2026-12-18 đã xác nhận thứ tự trên bốn trang đầu của `LEGACY_RUN`, với bundle/model, feature/data version và mẫu số giữ nguyên; chưa phải xác nhận cho bundle release hoặc các trang còn lại. [Biên bản fixture](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md) · [Unit regression](../api/tests/test_risk_cursor.py) · [Browser smoke](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md) · [Risk-sort acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md)

Analytics Compose mặc định kết nối MongoDB cục bộ qua URI không khai báo tài khoản. Quyền chỉ đọc ở lớp cơ sở dữ liệu cần được xác minh tại cấu hình nghiệm thu. Batch dùng quyền ghi riêng. Khóa cache dự đoán cần gắn phiên bản bundle và dữ liệu.

## 5.8. Kiểm thử bắt buộc của prototype

- API dự đoán A kiểm tra allowlist và trả lỗi xác thực cho cột ngoài hợp đồng, gồm `review_score`, `delay_days`, `main_payment_method` và `max_installments`.
- `/predict` và điểm batch khớp trên cùng vector theo §5.5. Trang chi tiết kiểm tra prediction và SHAP thuộc cùng bundle; nếu khác, không trả giải thích cũ mà tính lại đồng bộ hoặc trả lỗi trạng thái.
- Đồng bộ `threshold`, calibration và preprocessing giữa API và notebook/job.
- Mỗi biểu đồ metric hiển thị `n_test`, prevalence, split/scenario, model ID và thời điểm chạy.
- Phân trang không trùng/bỏ sót theo keyset; API hoạt động khi cache tắt (nếu dùng Redis).

---
## 5.9. Commerce MVP V6 — website giao dịch thực tế tích hợp XGBoost

### 5.9.1. Vai trò và ranh giới người dùng

| Vai trò | Chức năng | Không được phép |
|---|---|---|
| Visitor | catalog, tìm kiếm, xem sản phẩm/giá/tồn kho công khai | xem đơn, lịch sử mua, risk hoặc thông tin người khác |
| Customer | đăng nhập, cart, checkout, thanh toán sandbox, đơn của mình, review sau giao | ghi trạng thái thanh toán, chỉnh giá/stock tùy ý, xem AI score của khách khác |
| Staff/Fulfillment | đơn được phân quyền, xử lý giao hàng, xem tín hiệu rủi ro có giới hạn | truy cập nguyên dữ liệu thẻ, thay đổi model artifact |
| Admin | catalog, inventory, fulfillment, báo cáo risk và log | sửa lịch sử payment/review bất biến không có audit trail |
| Researcher/ML Operator | run offline ML, model registry, thống kê được cấp quyền | xem PII không cần thiết hoặc cập nhật order nghiệp vụ theo kết quả ML |

### 5.9.1.1. Ma trận RBAC theo tài nguyên và phạm vi dữ liệu

Ma trận dưới đây là hợp đồng quyền cho MVP. `USER` là mã tương thích hiện dùng trong Commerce API cho vai trò Customer; `VISITOR` là trạng thái chưa đăng nhập, không phải role claim. `STAFF`, `ADMIN` và `RESEARCHER` là role ứng dụng. Service identity là principal máy riêng, không đăng nhập bằng session của người dùng.

| Tài nguyên/hành động | Visitor | `USER` / Customer | `STAFF` / Fulfillment | `ADMIN` | `RESEARCHER` / ML Operator |
|---|---|---|---|---|---|
| Catalog công khai | đọc sản phẩm đang hiển thị | đọc | đọc thông tin cần cho nhiệm vụ | quản lý sản phẩm/giá/tồn qua API có audit | không có quyền ghi Commerce |
| Hồ sơ, địa chỉ, cart | — | đọc/ghi dữ liệu của chính mình | chỉ projection giao hàng của order đang được gán: tên người nhận, số liên hệ giao hàng, địa chỉ giao và chỉ dẫn giao hàng; không đọc hồ sơ khách, sổ địa chỉ hoặc cart | đọc/ghi theo nhiệm vụ quản trị; truy cập PII phải có lý do/audit | không đọc PII mặc định |
| Checkout, order, review | — | tạo và xem đơn của mình; review sau khi đơn của mình giao | xem đơn được gán; chỉ cập nhật fulfillment action được cấp | xem hàng đợi và thực hiện chuyển trạng thái qua state machine | chỉ dữ liệu đã duyệt/khử định danh; không sửa order |
| Payment, refund | — | khởi tạo sandbox và xem trạng thái payment của đơn mình; không đặt kết quả thanh toán | chỉ xem trạng thái cần cho fulfillment; không refund hoặc sửa payment | khởi tạo thao tác được policy cho phép qua Order workflow; không ghi trực tiếp payment hoặc sửa/xóa lịch sử payment/webhook | không đọc thông tin thanh toán định danh, không ghi payment |
| Risk của Commerce | — | không xem score/SHAP của khách | chỉ xem `risk_status` và reason code đã duyệt của đơn được gán; không xem score chi tiết/SHAP | xem queue, score và audit theo mục đích vận hành | không truy cập risk cá nhân live; chỉ phân tích cohort đã duyệt, aggregate hoặc dữ liệu đã khử định danh |
| Registry/manifest nguồn và audit | — | — | — | `research.source.approve` để xem candidate, duyệt/thu hồi snapshot; `audit.read` để xem audit | chỉ đọc snapshot được duyệt qua `research.read`; không duyệt/thu hồi |
| Research API/experiments | — | — | — | chỉ khi được cấp thêm role `RESEARCHER` | `research.read`/`research.run` trong scope Olist đã duyệt; `research.order_detail` cho detail Olist theo quyền riêng, dùng mã đơn giả danh; không ghi nghiệp vụ Commerce hoặc bỏ qua release gate |
| Role và quyền tài khoản | — | — | — | cấp/thu hồi `STAFF` và `RESEARCHER` theo permission riêng; không tự cấp role/quyền cho chính mình | — |

**Phạm vi hàng dữ liệu:** Customer được lọc bằng `customer_id == principal.sub` ngay trong truy vấn đọc/ghi, không đọc toàn bộ collection rồi lọc ở UI. Staff chỉ truy cập order có assignment đang hiệu lực cho chính `principal.sub`; nếu hỗ trợ assignment theo nhóm thì phải kiểm tra membership đang hiệu lực ở mỗi request. Assignment hết hạn, bị thu hồi hoặc được chuyển cho người/nhóm khác phải mất quyền ngay. Staff chỉ nhận projection giao hàng nêu trong ma trận, không truy vấn hồ sơ khách, sổ địa chỉ, cart hay lịch sử order ngoài nhiệm vụ. Admin có phạm vi Commerce tenant nhưng mọi mutation nghiệp vụ phải đi qua API/state machine và audit. Researcher chỉ đọc dataset/view được duyệt, theo allowlist field/source/purpose; view ở cấp từng order phải dùng ID giả danh và loại PII, không được cấp quyền đọc collection tài khoản, địa chỉ, credentials, raw detail hay export tùy ý chỉ vì có quyền chạy R/ML.

**Quyền mặc định:** deny-by-default; mỗi route khai báo role/permission rõ ràng. Ẩn nút trên UI, CORS, bind loopback hoặc biết URL không phải kiểm soát authorization. Kiểm tra role và owner/assignment phải chạy tại server ở mọi request, gồm detail, export, bulk action, pagination/cursor và mutation. Admin không được cập nhật/xóa trực tiếp audit event, review đã ghi hoặc payment/webhook history; sửa sai phải dùng sự kiện bù có actor, lý do và correlation ID.

**Role và permission bundle:** Một tài khoản có thể mang một hoặc nhiều role; quyền hiệu lực là hợp của các permission bundle được gán, sau đó vẫn áp dụng điều kiện owner, assignment, trạng thái và phạm vi dữ liệu. `USER`: `catalog.read_public`, `cart.read_own`, `cart.write_own`, `order.create_own`, `order.read_own`, `review.create_own_delivered`. `STAFF`: `order.read_assigned`, `fulfillment.transition_assigned`, `risk.read_assigned_summary`. `ADMIN`: `catalog.manage`, `inventory.manage`, `order.admin.read`, `fulfillment.admin.transition`, `fulfillment.assignment.manage`, `risk.read_full`, `audit.read`, `identity.roles.manage`, `research.source.approve`; quyền duyệt nguồn chỉ quản lý trạng thái snapshot Olist và không cấp quyền đọc nghiên cứu. Muốn truy cập nghiên cứu Admin phải được gán thêm role `RESEARCHER`. `RESEARCHER`: `research.read`, `research.run`, `research.order_detail`, trong namespace và data view đã duyệt; detail API trả mã đơn giả danh và không cấp quyền ghi. `research.export` vẫn chưa cấp. `VISITOR` không có permission claim. Không role nào tự bỏ qua deny-by-default hoặc ràng buộc hàng dữ liệu.

**Research scope cho MVP:** Dùng một namespace dùng chung `olist-approved` cho toàn bộ principal đã xác minh role `RESEARCHER`; Admin không có role này không nhận scope. Namespace trỏ tới đúng registry toàn cục `olist` đã duyệt và allowlist cố định `auto`, `orders`, `clean_orders`, `repaired`, `orders_view`. Tất cả Researcher cùng đọc view hiện hành trong registry này; không có grant riêng theo tài khoản/protocol. Source view ngoài allowlist hoặc generation chưa approved bị chặn; cache identity gắn namespace. Identity bridge chỉ cho tiếp tục nếu `account_status=ACTIVE`; `BLOCKED` bị từ chối, còn status thiếu/lạ trả lỗi fail-closed trước khi cấp scope. API yêu cầu scope này cho `research.order_detail` và `research.export`. Theo phê duyệt của người dùng ngày 2026-12-18, `research.order_detail` được cấp cho role `RESEARCHER`; route theo reference dùng token mã hóa 7 ngày, đối chiếu source/data version còn approved và trả mã đơn giả danh. `research.export` vẫn chưa được cấp role nào và bị deny-by-default. Scope này không xác nhận lineage cho artifact R legacy, profile CSV hoặc Spark History: `/stats/r` và `/quality/profile` là `LEGACY_UNVERIFIED`; Spark History là telemetry `OPERATIONAL_UNSCOPED` với field allowlist, không phải bằng chứng cohort. Chỉ mở thêm namespace/view sau khi có policy và source approval tương ứng ([T29 identity status guard](../artifacts/v6/commerce/g0-t29-research-identity-status-v1/report.md), [sensitive permission scope guard](../artifacts/v6/commerce/g0-t29-sensitive-research-scope-v1/report.md), [Spark History provenance source audit](../artifacts/v6/commerce/g0-spark-history-provenance-v1/report.md)).

**Assignment Staff MVP:** mỗi order chỉ có một assignment hiện hành, gồm `staff_id`, actor cấp assignment, thời điểm cấp, hạn hết hiệu lực và thông tin thu hồi. Admin có `fulfillment.assignment.manage` để cấp, chuyển hoặc thu hồi assignment; Customer identity phải xác nhận tài khoản đích còn active và có `STAFF`. Thay/thu hồi assignment ghi audit append-only có actor, subject, lý do, timestamp và correlation ID. Danh sách, detail, risk summary và lệnh ship/deliver của Staff phải ràng buộc assignment active trong truy vấn/cập nhật ở server; không hỗ trợ team assignment trong MVP.

**Research API:** Bắt buộc kiểm tra `research.read` hoặc `research.run` trên toàn bộ route nghiên cứu, tối thiểu `/orders`, `/stats`, `/experiments`, `/xai/*`, `/predict`, `/explain/*`, `/quality/*`, `/spark/*`, `/mapreduce/*` và các route tương đương. Quyền `read` chỉ cho đọc metadata/kết quả và view được duyệt; quyền `run` chỉ cho chạy job trong namespace được cấp, không tự động cho phép raw order detail, download/export hoặc thay đổi cấu hình release. Baseline chỉ dùng snapshot Olist bất biến có `source_manifest`/`data_version` được duyệt, không đọc Commerce collections. Mỗi protocol phải chốt danh sách tên trường được phép và mục đích trước khi chạy; ID order trong view chi tiết phải là pseudonym chỉ có hiệu lực trong dataset đó, thời gian/địa lý chỉ ở độ phân giải cần cho protocol. Loại customer name/email/phone/address, credentials, payment identifiers và liên kết ngược tới danh tính. Raw detail và export bị từ chối mặc định; chỉ mở với permission riêng `research.order_detail` hoặc `research.export` sau review dữ liệu.

**Triển khai giới hạn — pseudonym mã đơn:** `/orders` trả `order_ref` HMAC theo source, namespace và `DATA_VERSION`; raw-ID search/detail links bị tắt. Chi tiết người bán chỉ trả số liệu tổng hợp, không trả từng đơn hay order reference. Cursor `/orders` được mã hóa có xác thực, hết hạn sau một giờ và gắn với source/version/filter/sort; cache key tách theo fingerprint của secret. Đây chỉ là pseudonym hóa định danh trực tiếp, không phải ẩn danh: ngày/giờ, bang, giá và thuộc tính đơn còn có thể liên kết với dữ liệu ngoài. `/orders/export`, `/orders/{id}` và `/explain/{id}` vẫn bị permission riêng chưa cấp; source-manifest gate nay đã được gắn cho các route Olist. Field allowlists và các đường dữ liệu nghiên cứu ngoài manifest này vẫn cần hoàn thiện. Chi tiết tại [Research order pseudonym follow-up](../artifacts/v6/commerce/g0-t29-research-pseudonym-v1/report.md).

**Research field allowlists — trạng thái triển khai:** API hiện chiếu và lọc trường cho `experiment_results`, `shap_summary`, `mapreduce_benchmarks`, `mapreduce_results`, `week7_experiments`, `pipeline_benchmarks`, `api_benchmarks` cùng `repair_log`; JSON fallback dùng cùng sanitizer. SHAP không trả mẫu beeswarm/ID đơn hoặc ID ví dụ trong nhóm outcome; MapReduce không trả bảng ZIP chi tiết; experiment không trả hyperparameter và các metric blob ngoài giao diện. `report_path` chỉ trả basename. Stats/Spark SQL helper, geo routes/grid và seller list/detail nay có projection/allowlist response riêng; geo state/grid aggregates đều áp floor 20 order, route pair floor 20 order, seller list/detail floor 10 order, category nhóm seller floor 5 sản phẩm. Seller detail chỉ trả aggregate trên tối đa 200 đơn giao gần nhất, không trả từng đơn. `/stats/r` chỉ trả field allowlist cho các summary được UI dùng, không liệt kê file tùy ý, và gắn nhãn `LEGACY_UNVERIFIED`; các artifact R legacy chưa có marker chung/hash/source lineage nên không phải bằng chứng V6. Đây vẫn là allowlist tại tầng API, không phải data view riêng được MongoDB cưỡng chế theo protocol. `/stats/spark-sql` hiện chỉ phục vụ Q1–Q7 từ artifact read-only khi hash của manifest/acceptance/CSV và source, repair, clean-feature lineage khớp registry `READY / APPROVED`; mọi count field bắt buộc phải tồn tại và ≥20, nếu không hàng bị suppress. Thiếu artifact hoặc mismatch thì route fail-closed. E13 v3 đã đưa route vào workload đủ bảy endpoint. Đây chưa phải Mongo namespace riêng theo protocol; Admin-only Research access vẫn cần role `RESEARCHER` theo RBAC. Audit readiness gốc là trạng thái trước phần triển khai này ([audit](../artifacts/v6/commerce/g0-spark-sql-readiness-audit-v1/report.md), [E13 v3](../artifacts/v6/research/e13-api-cache-bench-20261218-v3/report.md)). SHAP dependence đã được gộp ở tầng API; `/xai/global` và `/xai/validation` nay chỉ đọc artifact khớp approved source, raw/clean feature IDs, repair, split hash và serving bundle identity hiện hành; summary thiếu lineage bị ẩn. `/mapreduce/results` yêu cầu sáu trường source lineage cùng active `feature_run_id`/`repair_run_id` ở Mongo và JSON; cache tách theo đúng generation. Runner MapReduce xác minh approved raw manifest, repair và clean-feature registration, đọc theo run/version/hash/feature lineage, kiểm tra số dòng, rồi ghi các lineage này vào từng Mongo document và metadata JSON. Artifact cũ không có đủ lineage vẫn bị ẩn; chỉ tái sinh sau khi snapshot và derived runs được duyệt. Gate chưa thay thế per-protocol namespace, mục đích sử dụng, độ phân giải phù hợp hoặc acceptance. Producer E11 đã có gate lineage theo serving bundle; validation artifacts lịch sử vẫn bị ẩn cho đến khi tái sinh; các output R khác và Spark History còn cần review field/purpose riêng; E1/E8 dashboard đã có gate lineage nguồn nhưng acceptance/runtime chưa được xác minh. Seller ID, địa lý và aggregate doanh thu vẫn có nguy cơ liên kết; cohort floor không làm dữ liệu ẩn danh. Runtime Mongo privilege, source snapshot approval và acceptance UI/API chưa được xác minh ([Research field allowlist follow-up](../artifacts/v6/commerce/g0-research-field-allowlist-v1/report.md), [Read model field allowlist follow-up](../artifacts/v6/commerce/g0-read-model-field-allowlist-v1/report.md), [Legacy R field allowlist follow-up](../artifacts/v6/commerce/g0-r-legacy-field-allowlist-v1/report.md), [MapReduce source-lineage gate follow-up](../artifacts/v6/commerce/g0-mapreduce-lineage-gate-v1/report.md), [MapReduce producer lineage follow-up](../artifacts/v6/commerce/g0-mapreduce-producer-lineage-v1/report.md)).

**Spark History field allowlist — trạng thái:** `/spark/history` response now excludes the local event-log path, OS user, raw failure reason, SQL text/details, full physical plan, internal History Server API URL, and event-log filename/size. Spark properties are restricted to validated operational keys; SQL operators are mapped to known generic labels; app/stage labels are bounded and redact URI, email and local-path patterns. Dashboard keeps job/stage/SQL counts, timings, I/O metrics and the curated configuration fields. The event-log directory is shared and its applications do not carry approved source lineage or a research namespace; response and UI now label this `OPERATIONAL_UNSCOPED` and say it is not cohort evidence. This phase only narrows fields and labels the boundary; it does not complete source isolation or runtime acceptance ([Spark History field allowlist follow-up](../artifacts/v6/commerce/g0-spark-history-field-allowlist-v1/report.md), [provenance source audit](../artifacts/v6/commerce/g0-spark-history-provenance-v1/report.md)).

**Dataset-backed artifact lineage — trạng thái:** `/experiments/week7` và `/benchmarks/pipeline` resolve active approved source, require registered clean feature and repair generations, filter Mongo reads by six source-lineage fields plus `feature_run_id`/`repair_run_id`, and accept JSON fallback only when its top-level metadata matches the same generation. Legacy artifacts without those fields remain hidden; the E10 producer validates and emits source/feature/repair metadata. Week 7 validates the raw/clean feature Parquets and split generation, filters its E4 clean-order read by approved source run/version, includes prior E1/M0 results only when their root and every row match the same generation, and writes lineage metadata for `/experiments/week7`. Stale SHAP and serving model metadata are ignored; current-generation SHAP is required for E3's SHAP comparison, and a nonmatching serving model is retrained for E7. Historical Week 7/E10 artifacts remain hidden until regenerated. `/benchmarks/api-cache` remains a technical cache benchmark and does not read Olist data ([Week 7/E10 read lineage gate](../artifacts/v6/commerce/g0-week7-e10-read-lineage-gate-v1/report.md), [Week 7 producer lineage](../artifacts/v6/commerce/g0-week7-producer-lineage-v1/report.md)).

**Experiment and prediction lineage — trạng thái:** `/experiments` now resolves the active approved clean source and only reads Mongo rows or JSON/checkpoint payloads carrying matching source, feature, and repair generation metadata. `train_spark.py` validates registered raw/clean feature Parquets and split lineage, then writes source/feature/repair metadata into experiment results and per-order prediction rows. Prediction append and Colab Mongo import reject missing or mixed lineage. Order detail reads a stored prediction only when active source, feature, and repair IDs match; its projection omits `y_true` and internal lineage fields. The local Parquet and Mongo collection still contain raw order IDs, labels, and scores for restricted research use, and independent test-cohort readiness is a separate gate. Week 7's E6 reference to prior experiment results accepts only rows whose source, raw/clean feature IDs, repair run, and split hash match its current generation. Historical artifacts without matching metadata remain hidden until regenerated ([Experiment results read lineage gate](../artifacts/v6/commerce/g0-experiment-read-lineage-gate-v1/report.md), [Experiment producer lineage](../artifacts/v6/commerce/g0-experiment-producer-lineage-v1/report.md), [Prediction artifact lineage](../artifacts/v6/commerce/g0-predictions-lineage-v1/report.md), [Week 7 producer lineage](../artifacts/v6/commerce/g0-week7-producer-lineage-v1/report.md)).

**Serving bundle source lineage — trạng thái:** `train_serving.py` chỉ gắn lineage cho bundle huấn luyện từ feature/split Parquet đã đối chiếu registry Olist hiện hành; metadata ghi source, raw/clean feature run, repair run và split hash. Producer xác minh lại sau fit và ngay trước khi đổi active pointer. `/predict`, live score trong order detail và live `/explain/{id}` chỉ dùng bundle scenario A / M0 khớp source, variant, feature và repair generation được duyệt; `/predict` cache tách theo source generation. Bundle synthetic qua in-memory override hoặc bundle lịch sử thiếu lineage bị trả unavailable cho scoring Olist cho tới khi huấn luyện lại. Đây là gate nguồn cho live serving, không phải release approval, G2 parity acceptance hay chứng nhận test-cohort; chưa tái huấn luyện bundle, kiểm tra runtime Mongo/API hoặc browser. Static stored prediction vẫn theo gate lineage và pair-check hiện có, chưa được xác nhận là model serving đang active ([Serving bundle lineage gate](../artifacts/v6/commerce/g0-serving-bundle-lineage-v1/report.md)).

**Per-order SHAP bundle lineage — trạng thái:** `shap_batch.py` gắn source lineage, raw/clean feature IDs, feature ID được chọn, repair ID, split hash, `model_id`, biến thể, `bundle_hash` và `feature_version` do cùng hợp đồng hash với API phục vụ sinh ra vào từng bản ghi Mongo/Parquet. Khi bật `--write-mongo`, producer chỉ cho phép A/M0 không override in-memory và xác minh lại source/feature/repair/split generation đang active trước compute lẫn ngay trước khi ghi. Hai lần kiểm tra chặn bundle đã stale tại thời điểm kiểm tra; chưa có lease nguyên tử qua bước ghi nên còn race nếu nguồn chuyển đúng khoảng này. `/explain/{id}` chỉ tái sử dụng SHAP đã lưu khi toàn bộ lineage và bundle identity khớp bundle serving hiện hành; thiếu thì tính live bằng bundle đó, bundle không khớp thì trả unavailable. Order detail cũng lọc SHAP lưu theo cùng bundle và chiếu bỏ `y_true`, nhóm outcome cùng trường lineage nội bộ. SHAP lịch sử/synthetic thiếu provenance bị ẩn cho tới khi tái sinh. Chưa chạy producer hoặc runtime acceptance; gate này chưa phê duyệt release, và prediction batch lịch sử vẫn chưa được xác nhận là model đang serving ([Per-order SHAP lineage gate](../artifacts/v6/commerce/g0-shap-row-lineage-v1/report.md), [SHAP Mongo publication guard](../artifacts/v6/commerce/g0-shap-mongo-publication-guard-v1/report.md)).

**SHAP dependence samples — cập nhật:** API đã thay tối đa 400 điểm mẫu cho mỗi đặc trưng bằng tối đa 20 nhóm theo quantile, mỗi nhóm ít nhất 20 điểm đầu vào; chỉ trả giá trị trung bình `x` (làm tròn 2 chữ số) và SHAP (4 chữ số). Không còn trả `y_true`, màu theo outcome, hoặc điểm cấp từng order; chỉ nhận các đặc trưng số trong allowlist. UI hiển thị scatter đã gộp và nêu rõ cách tổng hợp. `/xai/global` và `/xai/validation` yêu cầu artifact khớp active source, raw/clean feature IDs, feature được chọn, repair, split hash, model identity, `bundle_hash` và `feature_version`; cache tách theo source generation cùng bundle/version. Summary legacy hoặc thiếu bất kỳ trường lineage nào bị ẩn. Gộp điểm là giảm độ phân giải ở tầng API, không phải bảo đảm ẩn danh/k-anonymity: floor đếm điểm mẫu, không gom cụm theo khách hàng. Acceptance/runtime chưa xác minh ([SHAP dependence aggregation follow-up](../artifacts/v6/commerce/g0-shap-dependence-aggregation-v1/report.md), [SHAP lineage gate follow-up](../artifacts/v6/commerce/g0-shap-lineage-gate-v1/report.md), [active bundle gate](../artifacts/v6/commerce/g0-xai-active-bundle-gate-v1/report.md)).

**SHAP E11 publication lineage — trạng thái:** `explain_eval.py` chỉ gắn lineage E11 khi active file-backed serving bundle là Scenario A/M0/clean và khớp approved source, raw/clean feature runs, clean feature, repair, split hash cùng bundle/transform version. H6 chỉ nhận SHAP ranking có cùng full bundle identity; summary cũ/khác bundle bị bỏ qua và ranking được tính lại từ active bundle nếu khả dụng. E11 kiểm tra lại bundle và source trước khi ghi JSON, và lần nữa trước thao tác Mongo; `--write-mongo` từ chối feature/split in-memory override hoặc bundle thiếu provenance. JSON sinh từ override được đánh dấu `UNVERIFIED` nên API không phục vụ. Chưa chạy E11, chưa ghi Mongo và chưa xác minh runtime; vẫn còn race giữa lần kiểm tra cuối với write vì chưa có source lease nguyên tử ([SHAP active-bundle gate](../artifacts/v6/commerce/g0-xai-active-bundle-gate-v1/report.md)).

**Researcher browser workspace — triển khai giới hạn:** `/research/analytics/:section` có workspace và điều hướng riêng, được mở khi session chứa role `RESEARCHER` (kể cả tài khoản Admin đã được gán thêm role này). Admin không có role `RESEARCHER` và các role khác không vào được workspace. Trang Khách hàng cho Admin có form cấp/thu hồi `STAFF` hoặc `RESEARCHER` theo account ID; gateway chuyển `/api/admin/accounts/*` tới Customer sau khi xác minh phiên Admin, backend tiếp tục áp dụng `identity.roles.manage`, từ chối tự đổi role, ghi audit giao dịch và thu hồi session khi quyền đổi. Audit của một account hiển thị qua endpoint riêng với `audit.read`; Mongo principal Customer chỉ có `find`/`insert` trên collection audit, không có update/remove. Namespace `olist-approved` và allowlist view chung đã được triển khai, không có grant riêng theo account/protocol trong MVP. Redirect đăng nhập và nút “Tiếp tục” hiện đưa Researcher-only tới workspace nghiên cứu; `RequireAdmin` cũng kiểm tra hợp role list như backend và hiển thị lối quay về Researcher workspace khi thiếu ADMIN. Shop Portal preview và storefront Commerce thật nhận diện role chính cùng role bổ sung, hiển thị riêng liên kết Admin/Researcher và giữ trạng thái đăng nhập/logout cho session dù role chính không phải USER; cổng mua hàng, hồ sơ, Staff dùng cùng role union, còn session không có USER nhận access notice thay vì quay lại login shop. Link trong shell dùng path theo `basename=/admin`, tránh lặp prefix `/admin/admin`. Mọi API vẫn phải kiểm tra permission ở server. Source audit được dẫn dưới đây chưa chạy build và các route/role chưa được nghiệm thu đầy đủ; browser acceptance sau đó xác nhận Admin source-review và Research Orders với principal `ADMIN + RESEARCHER` (96.478 dòng). Kết quả đó supersede trạng thái “browser acceptance chưa chạy” cho hai flow này, không chứng minh mọi route/role trong ma trận đã pass ([Researcher workspace follow-up](../artifacts/v6/commerce/g0-researcher-workspace-v1/report.md), [Researcher login navigation follow-up](../artifacts/v6/commerce/g0-t29-researcher-login-v4/report.md), [Shop Portal preview navigation follow-up](../artifacts/v6/commerce/g0-t29-researcher-login-v5/report.md), [deployed storefront navigation follow-up](../artifacts/v6/commerce/g0-t29-researcher-login-v6/report.md), [storefront role-access guard follow-up](../artifacts/v6/commerce/g0-t29-rbac-storefront-access-v1/report.md), [Admin role assignment UI follow-up](../artifacts/v6/commerce/g0-admin-role-assignment-ui-v1/report.md), [Role audit read follow-up](../artifacts/v6/commerce/g0-role-audit-read-v1/report.md), [Admin role gateway follow-up](../artifacts/v6/commerce/g0-admin-role-gateway-v1/report.md), [shared Olist scope decision and implementation](../artifacts/v6/commerce/g0-research-dataview-rbac-gap-v1/report.md), [browser acceptance v2](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md)).

**Chọn nguồn nghiên cứu:** `source` nhận `auto`, `orders`, `clean_orders`/`repaired` hoặc `orders_view`. Resolver chỉ chọn nguồn có registry Olist `READY`/`APPROVED`, manifest candidate cùng run/version/hash được duyệt, không giữ writer lock, cùng feature/precompute pointer đúng variant. `auto` chỉ chọn output có lineage hiện hành; explicit source sai vẫn trả HTTP 400, còn nguồn đang build, pending, thiếu hoặc lệch lineage trả HTTP 503. Các query orders/features/dimensions/repair-log và precompute seller/geo đều gắn bộ lọc lineage tương ứng; geo/seller dùng đúng raw hoặc clean dimensions. Gate chạy trước cache và cache key chứa fingerprint run/version/hash/feature/precompute. `/research/v6` resolve nguồn registry đã duyệt rồi chỉ trả E1/E8 có cùng sáu trường lineage; artifact lịch sử không lineage được báo unavailable. `/stats/spark-sql` nay chỉ đọc artifact Q1–Q7 hash-pinned có source/repair/clean-feature lineage khớp registry và áp cell-suppression floor 20; thiếu artifact hoặc mismatch thì 503. API không chạy Spark trong request. Admin-only vẫn cần role `RESEARCHER`. [E13 v4](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md). Commerce gateway proxy `/api/admin/source-manifests/*` yêu cầu Admin session, sau đó FastAPI áp dụng `research.source.approve` cho `GET /admin/source-manifests/current` và các mutation `POST /admin/source-manifests/{run_id}/approve|revoke`; `GET /admin/source-manifests/audit` còn yêu cầu `audit.read`. API xác minh lại candidate `RAW_DATASET`, stage `RAW_READY`/`REPAIRED`, run/version/counts, tính lại SHA-256 canonical từ toàn bộ manifest identity và từ chối mismatch; mutation cần digest kỳ vọng cùng lý do, dùng CAS lock và ghi audit append-only. Trạng thái đang duyệt/thu hồi bị resolver từ chối; lỗi giữa chừng chỉ resume với cùng actor/action/digest/lý do, nếu không cần operator xử lý thủ công. Reader lease vẫn chưa có nên request đã resolve trước thời điểm thu hồi có thể hoàn tất. Các báo cáo source-manifest gate ban đầu chưa có runtime Mongo permission/source approval tại thời điểm lập; acceptance sau đó xác nhận Admin mở được trang review với candidate `REPAIRED / APPROVED`, MongoDB ready, và reader Mongo `read` bị từ chối phép insert. Điều này không chứng minh mọi mutation/failure-recovery path hoặc toàn bộ Mongo grant đã được nghiệm thu. Tình trạng lineage của các nhánh audit/reference còn lại được ghi riêng bên dưới ([API source-manifest gate](../artifacts/v6/commerce/g0-t39-api-source-gate-v1/report.md), [Research source binding follow-up](../artifacts/v6/commerce/g0-t39-research-source-binding-v1/report.md), [paired source resolution follow-up](../artifacts/v6/commerce/g0-t39-auto-source-pair-v1/report.md), [Research V6 dashboard lineage gate](../artifacts/v6/commerce/g0-t39-research-dashboard-lineage-v1/report.md), [workflow review nguồn](../artifacts/v6/commerce/g0-source-approval-rbac-v1/report.md), [browser RBAC acceptance v2](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md), [Mongo/API read-only acceptance](../artifacts/v6/research/g2-t14-readonly-mongo-v1/report.md)).

**Digest manifest dùng chung:** API, G0 preflight và raw-ingest producer sử dụng `api/app/source_manifest_contract.py` cho canonical SHA-256; API và preflight cùng gọi validator pair trước/sau kiểm kê; các ràng buộc riêng của G0 về danh sách file và ánh xạ collection vẫn được giữ. G0 ghi hash của chính helper vào `audit_code_sha256`; code dùng chung không tự phê duyệt nguồn. Chưa chạy preflight hoặc loader sau các thay đổi này ([shared API/G0 contract](../artifacts/v6/commerce/g0-preflight-shared-manifest-contract-v1/report.md), [raw-ingest producer follow-up](../artifacts/v6/commerce/g0-ingest-shared-manifest-contract-v1/report.md)).

**Manifest nguồn Olist — trạng thái hiện tại:** `01_ingest/load_to_mongo.py` sao chép CSV đầu vào vào snapshot tạm và đặt các tệp ở chế độ chỉ đọc, ghi SHA-256/count của từng tệp, hash code loader/schema, `DATA_VERSION`, ánh xạ nguồn→collection và `source_run_id` trên các raw document. Loader lấy single-writer lock, xóa digest cũ và metadata repair/feature/precompute cũ trước khi thay collection; sau kiểm tra số lượng, manifest candidate chuyển `BUILDING`→`READY` và registry giữ `status=BUILDING`, `stage_status=RAW_READY`, còn `approval_status=PENDING_REVIEW`. Bước repair CAS lấy cùng lock từ `RAW_READY`, xác minh candidate `READY`, số lượng và membership run/version của năm raw collections; Spark lọc theo run/version và ghi lineage vào năm clean collections cùng `repair_log`. Khi đối chiếu output thành công, registry chuyển sang `stage_status=REPAIRED`, vẫn giữ `status=BUILDING` và `approval_status=PENDING_REVIEW`, lưu hash code repair/số lượng clean rồi nhả lock theo đúng run/owner; bước này xóa pointer clean-feature và precompute cũ trước khi thay clean data. Bước feature extraction tiếp tục claim lock từ `RAW_READY` (raw) hoặc `REPAIRED` (clean), xác minh từng collection đầu vào, lọc theo run/version và ghi `source_run_id`, `data_version`, `source_manifest_sha256`, `feature_run_id` vào Mongo và Parquet. Registry lưu kết quả riêng tại `feature_outputs.raw`/`.clean`, gồm collection, số dòng, hash các module feature trực tiếp và hash manifest nội dung các file Parquet; khi xong, bước này trả registry về stage nền và nhả lock. Bước precompute yêu cầu feature record đúng run/hash/feature, ghép đúng raw hoặc clean dimensions, claim cùng lock, kiểm tra nguồn, rồi ghi lineage vào `orders_view`, `route_matrix`, `agg_sellers`, `geo_grid`; chỉ sau khi số lượng và membership Mongo khớp mới lưu `precompute_outputs` và nhả lock. Dry-run/no-write giữ pointer precompute cũ; lần ghi kế tiếp xóa pointer ngay trước khi thay output. Lỗi sau claim để lại lock cùng stage `REPAIR_BUILDING`, `FEATURE_BUILDING` hoặc `PRECOMPUTE_BUILDING` cho operator kiểm tra/phục hồi. Các thay đổi trên mới được rà soát từ source, chưa chạy; `READY` chỉ xác nhận raw ingest, digest là metadata/counts chứ không phải hash nội dung Mongo và chưa được ghim ngoài Mongo. API hiện gate các Olist readers trên registry/manifest đã duyệt, chặn khi writer lock đang giữ và lọc document theo lineage hiện hành. Workflow review theo RBAC đã có API và cấu hình Mongo principal riêng trong source, nhưng chưa kiểm chứng quyền runtime hoặc trạng thái snapshot hiện hành; vì vậy chưa kết luận snapshot nào đang được serve. Gate chưa giữ reader lease, nên request đã resolve trước thời điểm thu hồi có thể hoàn tất và output thay tuần tự vẫn có thể cho kết quả thiếu trong khoảng thay thế. G0, label audit và split legacy hiện kiểm tra/truyền `source_lineage` bằng code; G1 kế thừa từ G0 protocol và ghi vào protocol, run record cùng bundle metadata. E1/E2/E5/E8/E9/E10-lite/E14/E15/E18-lite/G2/T11/T12/T13 đối chiếu và lưu cùng lineage lồng nhau; `data_version` vẫn giữ nghĩa riêng. T18/T19/T26/T28 và Commerce reference distribution hiện có kiểm tra/truyền lineage; T27 đối chiếu E1/E8/E9 khi dữ liệu mới có lineage, còn nhánh legacy ghi `LEGACY_LINEAGE_UNAVAILABLE`. T20 cũng giữ trạng thái legacy khi toàn bộ E1/E8/E9 lịch sử không có lineage và runner từ chối ghi đè thư mục audit đã tồn tại. Các runner strict không tự bổ sung provenance: G0/G1/E1/E8/E9/E14 và T13 v1 đang lưu trong repo vẫn là artifact trước hợp đồng, thiếu `source_lineage` và cần được tái sinh từ nguồn đã duyệt trước khi các nhánh strict chạy được. T21 tiếp tục kiểm tra model/serving lineage và giữ nguyên threshold-hash drift lịch sử; T23 dùng snapshot G0 `DESIGN_ONLY` đã đóng băng nên không được backfill lineage; T14 chỉ có manual report, không có runner/manifest. T16/T17 và T22/T24 là fixture tổng hợp nên không có Olist source lineage áp dụng. Chưa có snapshot nghiên cứu hoàn chỉnh hoặc được xác nhận đã duyệt. ([raw-ingest manifest follow-up](../artifacts/v6/commerce/g0-t39-raw-ingest-manifest-v1/report.md), [repair lineage follow-up](../artifacts/v6/commerce/g0-t39-repair-lineage-v1/report.md), [feature lineage follow-up](../artifacts/v6/commerce/g0-t39-feature-lineage-v1/report.md), [precompute lineage follow-up](../artifacts/v6/commerce/g0-t39-precompute-lineage-v1/report.md), [split/label lineage follow-up](../artifacts/v6/commerce/g0-t39-split-label-lineage-v1/report.md), [retrospective lineage follow-up](../artifacts/v6/research/g0-t39-retrospective-lineage-v1/report.md), [remaining research branch lineage follow-up](../artifacts/v6/research/g0-t39-research-lineage-branches-v1/report.md), [research audit lineage follow-up](../artifacts/v6/research/g0-t39-research-audit-lineage-v1/report.md), [source approval workflow](../artifacts/v6/commerce/g0-source-approval-rbac-v1/report.md)).

**Service identity:** Order, Payment, Catalog, Customer, Analytics và risk worker dùng principal riêng. Internal endpoint chỉ nhận token cho đúng service/audience và action; credential có expiry/rotation/revoke, không dùng thay session người dùng hoặc dùng chung để cấp quyền rộng cho mọi service. MongoDB account chỉ là quyền máy-to-database: giới hạn database/collection/action cần thiết; analytics chỉ `find` collection allowlist. Không ánh xạ `ADMIN` của ứng dụng thành MongoDB root/readWrite.

**Triển khai giới hạn hiện tại:** Order→Payment phát token HMAC ngắn hạn với `iss=sub=order`, audience và scope đúng route, `jti` UUID, TTL tối đa 60 giây và secret riêng chỉ cấp cho cặp service. Quyền Payment theo từng đơn và Catalog reservation theo từng đơn ràng buộc signed `order_id` với path/body. Order→Customer dùng cùng hợp đồng cho hai route đọc địa chỉ checkout và xác minh role Staff (`customer.address.read`, `customer.staff.read`), đồng thời dùng scope `customer.session.resolve` cho bridge xác minh phiên. Token `customer.address.read` gắn `customer_id` và `address_id`, còn `customer.staff.read` gắn `account_id`; Customer đối chiếu claim tài nguyên với path trước khi đọc Mongo hoặc kiểm tra tài khoản Staff. Catalog→Customer và Analytics→Customer dùng scope `customer.session.resolve` với secret riêng theo cặp. Order→Catalog dùng token `aud=catalog` riêng cho tra offer và từng chuyển trạng thái tồn (`catalog.checkout.offers.read`, `catalog.inventory.reservation.create|consume|release|restore`); Order→Analytics dùng `aud=risk` riêng để chạy chấm điểm và đọc trạng thái bundle (`risk.score.run`, `risk.bundle.status.read`). Commerce services không còn nhận khóa chung; `service_request()` từ chối service chưa có scope, và Customer chỉ xác minh token từ các issuer Order/Catalog/Analytics được khai báo. Rollout hai service của từng cặp và cấu hình secret phải đồng bộ. Xoay secret theo cặp sẽ từ chối token cũ; mỗi lần xoay cần triển khai lại hai service liên quan. Token không có denylist `jti`, vì vậy token bị lộ còn dùng được đến khi hết hạn. Các acceptance runtime vẫn chưa xác nhận ([Order→Payment](../artifacts/v6/commerce/g0-t40-order-payment-token-v1/report.md), [Order→Customer](../artifacts/v6/commerce/g0-t40-order-customer-token-v1/report.md), [Order→Catalog](../artifacts/v6/commerce/g0-t40-order-catalog-token-v1/report.md), [Order→Analytics risk](../artifacts/v6/commerce/g0-t40-order-risk-token-v1/report.md), [Analytics→Customer session](../artifacts/v6/commerce/g0-t40-analytics-customer-token-v1/report.md), [Order→Customer session](../artifacts/v6/commerce/g0-t40-order-customer-session-token-v1/report.md), [Catalog→Customer session](../artifacts/v6/commerce/g0-t40-catalog-customer-session-token-v1/report.md), [order resource token binding](../artifacts/v6/commerce/g0-t40-order-resource-token-v1/report.md), [staff account resource token](../artifacts/v6/commerce/g0-t40-staff-account-resource-token-v1/report.md)).

Thao tác tạo reservation ký cả `order_id` và SHA-256 digest của danh sách item chuẩn hóa, sắp xếp theo SKU. Catalog kiểm tra body đã validate và đối chiếu đủ hai claim trước khi truy cập DB; token phát lại với SKU, số lượng, giá hoặc price version đã đổi sẽ bị từ chối ([reservation item binding](../artifacts/v6/commerce/g0-t40-reservation-items-token-v1/report.md)).

Token `risk.score.run` gắn SHA-256 của JSON body chuẩn hóa; Analytics đối chiếu hash với chính body nhận được trước khi chạy inference, nên token phát lại với snapshot khác sẽ bị từ chối ([risk request binding](../artifacts/v6/commerce/g0-t40-risk-body-token-v1/report.md)).

Token `catalog.checkout.offers.read` gắn SHA-256 digest của danh sách SKU đã sắp xếp; Catalog đối chiếu digest trước khi truy vấn offer và tồn kho ([catalog offer binding](../artifacts/v6/commerce/g0-t40-catalog-offers-token-v1/report.md)).

Token `customer.session.resolve` của Order, Catalog và Analytics chỉ hợp lệ với session credential đã gắn vào SHA-256 claim; Customer kiểm tra hash trước khi tra phiên, không đưa raw token vào claim ([session credential binding](../artifacts/v6/commerce/g0-t40-session-credential-token-v1/report.md)).

Token `payment.intent.write` gắn `order_id` với path và SHA-256 digest của body intent chuẩn hóa; Payment từ chối thay đổi số tiền, tiền tệ hoặc phương thức trước khi đọc/ghi giao dịch. Retry với cùng body giữ nguyên idempotency ([payment intent binding](../artifacts/v6/commerce/g0-t40-payment-intent-body-token-v1/report.md)).

### 5.9.1.2. Cấp role và vòng đời phiên

- Public registration luôn tạo `USER`/Customer. Request body không nhận role hoặc permission; tham số `portal=shop|admin` chỉ chọn giao diện đăng nhập, không cấp role.
- Cổng `admin` chấp nhận `ADMIN` hoặc `RESEARCHER` để cùng mở bundle frontend; tài khoản `USER + RESEARCHER` được vào `/research`, còn `RequireAdmin` và các API permission guard tiếp tục chặn trang/thao tác Admin. Cổng `shop` vẫn yêu cầu `USER`; chọn portal không tự cấp role ([Researcher portal login](../artifacts/v6/commerce/g0-t29-researcher-login-v1/report.md)).
- `STAFF` và `RESEARCHER` chỉ được cấp/thu hồi bởi Admin có `identity.roles.manage`; API quản lý role không được cấp `ADMIN` và không cho actor tự cấp/thu hồi role hoặc permission của chính mình. `ADMIN` đầu tiên được tạo qua bootstrap bảo mật ngoài public registration/API thông thường và nhận `identity.roles.manage`; cấp thêm Admin cần quy trình bootstrap/ops có kiểm soát, không self-promotion.
- Mỗi lần đổi role phải ghi actor, subject, role cũ/mới, lý do và thời điểm vào audit bất biến; thay đổi có hiệu lực ngay và phải revoke session/refresh token hiện hành của subject để request kế tiếp dùng quyền mới. Không chấp nhận cache quyền cũ không có giới hạn.
- Service token phải có `issuer`, `subject`, `audience`, action/scope, expiry và cơ chế revoke/rotation; từ chối token sai audience, thiếu action, hết hạn hoặc đã revoke. Service principal không nhận permission bundle của người dùng.
- Từng route có positive và negative authorization tests theo ma trận trên. Request thiếu identity, role lạ, role bị thu hồi, owner khác hoặc order không được assignment đều phải bị từ chối; API trả `401`, `403` hoặc `404` theo policy tiết lộ tài nguyên.

**Website P0:** trang đăng ký/login, danh mục, chi tiết sản phẩm, cart, checkout, trang thanh toán thử nghiệm, lịch sử đơn, theo dõi giao hàng, tạo review; admin quản lý catalog/tồn kho, đơn, payment trạng thái, dashboard risk. Không triển khai marketplace đa người bán trước khi chứng minh vòng mua bán một cửa hàng đúng.

### 5.9.2. Transaction flow và điểm gọi AI

```text
Customer -> Catalog -> Cart -> POST /api/user/checkout/quote
  -> Server snapshots price/ship/ETA and checks availability
  -> POST /api/user/orders (quote_id + Idempotency-Key)
  -> Order(PENDING_RESERVATION) -> Catalog reserves by order_id
  -> COMMIT Order(PENDING_PAYMENT) + Outbox(OrderPlaced)
  -> Payment sandbox result by order_id; reconcile if unknown
  -> Order status transition -> Shipping -> Delivered -> Review

Outbox(OrderPlaced) -> Risk Scoring Worker -> A_core feature snapshot
  -> Feature contract + OOD/coverage gate
     + valid -> XGBoost serving bundle -> RiskAssessment(model_id, score, status=EXPERIMENTAL)
     + timeout/invalid -> RiskAssessment(status=UNAVAILABLE, reason)
  -> Admin Risk Queue (không ảnh hưởng thành công thanh toán)

Commerce events -> MongoDB analytics read -> PySpark(batch, P0)
  -> R/KPI + monitoring labels after H (P1)
```

**Điều kiện:** điểm được tính từ snapshot `OrderPlaced`, không phải từ trạng thái payment thành công sau đó. Không tự biến `risk_score` thành quyết định từ chối khách/đơn. Nếu điểm Olist chưa chứng minh tính chuyển giao, nhãn trên UI là `Tín hiệu thử nghiệm – chưa hiệu chuẩn cho đơn Commerce`; giữ log thao tác của nhân viên nếu họ dùng tín hiệu để hỗ trợ khách.

### 5.9.3. Tính nhất quán model phục vụ

- **Chung bundle:** online scoring và batch replay phải cùng `model_id`, `bundle_hash`, `feature_version`, `calibration_version`, đúng thứ tự biến và quy tắc xử lý missing. Không sinh một mô hình mới riêng cho website chỉ để demo rồi nói đó là kết quả Olist đã đánh giá.
- **Ưu tiên an toàn:** endpoint inference chỉ đọc dữ liệu đã duyệt và không có quyền trực tiếp chỉnh payment/order; ghi tối thiểu metadata cần để audit.
- **Sự cố:** nếu `MODEL_VERSION_MISMATCH`, missing feature, currency OOD, timeout hoặc cache stale thì trạng thái `PENDING`/`UNAVAILABLE`, không hiển thị điểm tưởng tượng; checkout vẫn hoàn thành hoặc bị từ chối chỉ theo quy tắc nghiệp vụ, không theo AI.
- **Chính sách hiệu chuẩn:** xác suất có điều kiện trên tập Olist delivered+reviewed-in-H không được quảng bá là xác suất đúng cho người mua website mới. Ở giai đoạn đầu score chỉ được dùng nội bộ theo chế độ shadow/experimental.

### 5.9.4. Hai giao diện cần phân biệt

**Commerce Customer UI (C1–C7)** và **Research/Admin UI (W1–W4)** phải được nghiệm thu riêng. C1 login; C2 catalog/search; C3 sản phẩm/giỏ; C4 checkout/payment sandbox; C5 lịch sử/chi tiết đơn; C6 theo dõi giao; C7 review. W1–W4 từ V5 giữ yêu cầu lineage, risk sorting, SHAP và bảng thực nghiệm; trong W2/W3 thêm bộ lọc `source_system` để dữ liệu Olist lịch sử không bị nhầm với đơn Commerce mới.

### 5.9.5. Security và mức sẵn sàng vận hành

- Xác thực phiên/token an toàn, phân quyền RBAC theo endpoint và ID ownership; không gửi PII hoặc thông tin thanh toán vào model feature nếu không thuộc hợp đồng.
- Không lưu số thẻ/CVV; thanh toán thật nếu triển khai phải dùng PSP phù hợp, xác minh webhook signature và kiểm tra replay/idempotency. Sandbox là P0; live gateway là giai đoạn khác.
- Audit login, thay đổi catalog/stock, chuyển trạng thái đơn và tác vụ xem/chuyển xử lý risk. Giới hạn tốc độ, validate input, CSRF/CORS khi phù hợp với cơ chế auth, che secrets và có backup/restore.
- Nếu chưa có bằng chứng quy định pháp lý, security review, monitoring và provider approved thì **không** gọi MVP là sản phẩm production-ready dù có thể truy cập từ trình duyệt. Xem tiêu chí G-COMMERCE ở Phụ lục L.

## 5.10. Trạng thái triển khai và nghiệm thu Chương 5

**Quy tắc theo dõi với dữ liệu cố định và hạn nộp hai tuần:** Olist là snapshot lịch sử, nên H=60 của các phân tích Olist được tính hồi cứu từ timestamp và nhãn đã có; không cần chờ thêm 60 ngày kể từ hiện tại. Ngược lại, E19 đo chất lượng trên đơn Commerce mới cần đủ 60 ngày trưởng thành và review hợp lệ. Snapshot Olist không tự sinh thêm đơn Commerce, còn hai tuần không đủ để quan sát cohort mới trưởng thành; do đó E19 giữ `NOT_EVALUABLE_YET`, không báo AP/Brier online. Không thể tạo một test độc lập bằng cách cắt lại test đã phơi nhiễm; khi không có nguồn đơn mới độc lập, kết luận hợp lệ là retrospective với giới hạn được công bố.

**Tiến độ MVP kỹ thuật: 100% theo phạm vi đã chốt.** Mốc này chỉ tính các deliverable triển khai, artifact và acceptance kỹ thuật trên Olist snapshot cùng Commerce fixture; không có nghĩa toàn bộ kết luận nghiên cứu độc lập hoặc chất lượng online đã được nghiệm thu. Người dùng đã chốt fixture/fail-open là đủ cho MVP và không yêu cầu bundle `EVALUATED_V6`.

| Phạm vi | Bằng chứng hiện có | Trạng thái còn mở |
|---|---|---|
| §5.1–5.4 — estimand, cohort, mô hình và calibration | G0/G1 H=60 development; E1/E14/E15 retrospective; E3 retrospective dùng cùng approved repaired lineage; R bundle Chương 4 cùng lineage. | Hoàn tất deliverable kỹ thuật trên snapshot. Giao thức formal `draft`, test `partially_exposed`; không gọi metric test là độc lập hoặc `MEASURED_V6`. |
| §5.5 — model bundle và serving parity | G1 development round-trip; G2 current-lineage technical fixture khớp feature, margin, score, threshold/decision và SHAP; T28 fail-closed gate đã có. | Đạt phạm vi MVP fixture/fail-open đã duyệt. Bundle `DEVELOPMENT_ONLY`; không có release parity hay tuyên bố chất lượng mô hình đã nghiệm thu. `EVALUATED_V6` không phải điều kiện MVP. |
| §5.6 — SHAP và ablation | T12 technical fixture; E3 grouped ablation development + retrospective S_A; E11 20-seed grouped-SHAP stability trên train/`val_tune`; E3/E11 đã hiển thị trên Research UI. | Deliverable và giao diện MVP hoàn tất. E3 retrospective, không độc lập; E11 chỉ seed stability, không phải population stability. Không suy ra SHAP là quan hệ nhân quả. |
| §5.7–5.8 — Research/Admin prototype | W1–W4 có API/fixture và browser evidence: W1 KPI/provenance, W2 facets/pagination/risk-sort bốn trang, W3 chi tiết giả danh, W4 E1/E8; E3/E11 được render cùng provenance/hash. Cache generation có regression API và build evidence. | W1 chưa thử đổi registry thật khi dashboard đang mở; chỉ API fixture/cache và logic polling/build đã được xác minh. Các luồng được nghiệm thu dùng snapshot, fixture hoặc `LEGACY_RUN`, không phải release-bundle parity. |
| §5.9 — Commerce và tích hợp AI | [Commerce MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md) ghi nhận 13/13 mục verified; checkout fail-open độc lập với score. | Phạm vi MVP hoàn tất. E19 live giữ `NOT_EVALUABLE_YET`; security/payment review production nằm ngoài phạm vi. |

**Kết luận trạng thái:** Hoàn tất **100% phạm vi MVP kỹ thuật Chương 5** theo tiêu chí đã chốt: các deliverable phân tích/SHAP, parity fixture, W1–W4 và 13/13 chức năng Commerce đều có code hoặc bằng chứng phù hợp. Đây không phải 100% nghiệm thu khoa học, model release hay hiệu quả production. W1 generation swap qua một lần Admin duyệt thật vẫn chưa được chạy trên browser; không sửa registry đang hoạt động chỉ để tạo bằng chứng này. Exposure audit ghi 8.750/25.844 candidate test order IDs trùng hoặc tái dựng được từ artifact legacy, còn lịch sử con người đã xem metric không biết; E3 đã báo cáo toàn bộ S_A retrospective nên không thể tách phần để gọi là holdout mới. Vì vậy giữ protocol `draft`, test independence `partially_exposed`, bundle `DEVELOPMENT_ONLY`, các kết quả retrospective/development và `E19 NOT_EVALUABLE_YET`. Các giới hạn này được giữ công khai và không làm giả thành PASS; chúng không thuộc điều kiện đóng MVP kỹ thuật đã được người dùng chốt.

---

# CHƯƠNG 6. MÃ NGUỒN VÀ GIAO THỨC ĐÁNH GIÁ SO SÁNH

## 6.1. Mã nguồn hiện có và vị trí triển khai V6

| Hạng mục | Mã nguồn và artifact V6 hiện hành | Trạng thái / ranh giới bằng chứng |
|---|---|---|
| Ingest/profiling và nhãn chuẩn | [`load_to_mongo.py`](../01_ingest/load_to_mongo.py), [`profile_data.py`](../01_ingest/profile_data.py), [`mongo_schema.py`](../01_ingest/mongo_schema.py), [`run_v6_e9.py`](../04_ml/run_v6_e9.py) | Đã có `review_id`, tie-break deterministically theo thời điểm trả lời/ID review/source row, audit review dùng chung và label availability. [E9 current-lineage](../artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/report.md). Timezone timestamp gốc vẫn chưa được nguồn có thẩm quyền xác nhận (`T41 BLOCKED_REFERENCE`). |
| Repair/ETL, feature và split | [`repair.py`](../02_spark/repair.py), [`features.py`](../02_spark/features.py), [`transformers.py`](../02_spark/transformers.py), [`queries.py`](../02_spark/queries.py), [`make_splits.py`](../04_ml/make_splits.py), [`v6_core_data.py`](../04_ml/v6_core_data.py) | Hợp đồng label, A_core/A_extended, temporal split, Raw-vs-Repaired pairing và lineage có implementation cùng artifact G0/E9. [Chương 2 crosswalk v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md). |
| R và phân tích thống kê | [`03_r_analysis/`](../03_r_analysis), [`run_v6_chapter4_r.py`](../04_ml/run_v6_chapter4_r.py) | Bundle current-lineage tái lập EDA, selection, kiểm định, R_A/R_B, ordinal diagnostic, DeLong, paired cluster bootstrap và `sessionInfo`. [Chương 4 current-lineage](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md). |
| ML và hiệu chỉnh | [`common.py`](../04_ml/common.py), [`train_spark.py`](../04_ml/train_spark.py), [`train_serving.py`](../04_ml/train_serving.py), [`evaluate.py`](../04_ml/evaluate.py), [`run_v6_development.py`](../04_ml/run_v6_development.py), [`run_v6_retrospective.py`](../04_ml/run_v6_retrospective.py) | H=60, train/tune/calibration/test flow, top-K và model metrics có code/artifact. Bundle G1 là `DEVELOPMENT_ONLY`; protocol `draft` và exposure `partially_exposed`, nên chưa thể phát hành là model đã đánh giá độc lập. |
| SHAP và read models | [`shap_batch.py`](../02_spark/shap_batch.py), [`precompute_views.py`](../02_spark/precompute_views.py), [`explain_eval.py`](../04_ml/explain_eval.py), [`run_v6_g2_serving_parity.py`](../04_ml/run_v6_g2_serving_parity.py) | T12, E3/E11 và G2 kiểm tra ID/hash/feature/score/SHAP trên fixture, cùng nguồn được duyệt. [G2 current-lineage parity](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md). Đây không phải T28 release parity cho `EVALUATED_V6`. |
| MapReduce/benchmark | [`mapreduce/`](../mapreduce), [`benchmarks/`](../benchmarks), [`run_v6_e10_lite.py`](../04_ml/run_v6_e10_lite.py), [`run_v6_e10_scale.py`](../02_spark/run_v6_e10_scale.py) | E10-lite/full và E12 hiện hành có report/manifest; parity E12 PASS ở ×1, timing 9/9 cells. ×2/×5 chỉ timing và benchmark local một host. |
| API và web | [`api/`](../api), [`web/`](../web), [`compose.commerce.yml`](../compose.commerce.yml), [`stats.py`](../api/app/routers/stats.py), [`ResearchOverviewPage.tsx`](../web/src/pages/ResearchOverviewPage.tsx) | W1–W4 có API/fixture/browser evidence; W1 cache dùng source-generation key và polling, W2/W3/W4 đã có browser acceptance. W1 browser chưa kiểm tra sau lần Admin duyệt generation mới. |
| Commerce | [`compose.commerce.yml`](../compose.commerce.yml), [`services/`](../services), [`contracts/events/`](../contracts/events), [`Commerce_MVP_V6_Chot_2026-12-17.md`](Commerce_MVP_V6_Chot_2026-12-17.md) | 13/13 tiêu chí MVP được VERIFIED theo checklist; T29–T42 có runtime/fixture/browser evidence tùy gate; T43 bổ sung acceptance AI technical fixture. T41 không xác nhận online quality; T42 là sandbox E2E hiện hành. |

Các điểm vào legacy và cách chỉ định đích riêng ở Phụ lục B. Mỗi run V6 phải lưu nhãn, H, cohort, các mốc `t_fit/t_tune/t_lock`, `t_observation_end`, trạng thái khóa và tính độc lập, `feature_tier`, phiên bản dữ liệu và artifact model theo Phụ lục B/G. Đối chiếu source inventory cho thấy các khoảng trống implementation nêu ở bản thiết kế ban đầu đã được lấp bằng runner/artifact được dẫn tại đây; các trạng thái protocol, exposure, release và online-quality vẫn là giới hạn nghiên cứu, không đổi thành PASS kỹ thuật.

## 6.2. Ma trận kiểm thử dữ liệu, mô hình và luồng Commerce

| ID | Kiểm thử | Điều kiện đạt |
|---|---|---|
| T01 | Quy mô 9 file và nạp MongoDB | Có số dòng từng file, record count, log lỗi; số order raw khớp nguồn |
| T02 | Tính duy nhất khóa danh mục | `product_id`, `seller_id` duy nhất; nhận diện khóa thiếu |
| T03 | Tính bất biến JOIN | Một dòng/order; total price/ship/payment không bị nhân bản |
| T04 | Quy tắc chọn review | Chọn phản hồi hợp lệ đầu tiên theo giờ trả lời. Có ca thứ tự gửi khác thứ tự trả lời, cùng giờ, trùng ID và nhiều đơn dùng chung ID. |
| T05 | Nhãn chính/phụ | 3 sao thuộc lớp âm ở `Y_main`, bị loại ở `Y_sens` |
| T06 | Thời điểm feature theo kịch bản | A từ chối payment, kết quả giao và review. B chấp nhận delivery đã xảy ra tại snapshot. Nhánh B bỏ estimate chỉ thêm `delivery_days`. |
| T07 | Mốc B | Có thứ tự `t_A < t_B < label_available_at`. Test ca trả lời trước giao, đúng giờ giao và cùng ngày có giờ xác định. Hai nhánh so sánh dùng chung mã đơn. |
| T08 | Temporal split | Mỗi đơn thuộc một tập. Ghi số nhãn trễ và lọc đúng tại `t_fit`, `t_tune`, `t_lock`. Kiểm tra theo dõi test và biên cuối nguồn. |
| T09 | Preprocessing | Mọi median/category level/capping fit trên train, test chỉ transform |
| T10 | Raw vs Repaired | Cùng tập đã khóa và cùng nhãn theo từng `order_id` ở mỗi split so sánh, kiểm tra bằng assertion trước khi fit/chấm. |
| T11 | Parity mô hình | Batch Spark/Python và API cùng vector, score/calibration/threshold trong tolerance |
| T12 | SHAP | ID bundle khớp với prediction. SHAP cộng đúng trong raw margin và UI ghi rõ không gian giá trị. |
| T13 | Tái lập | Cùng code/data/split/seed cho kết quả giống trong sai số có công bố |
| T14 | API | Read-only MongoDB, score không ghi; keyset pagination không trùng/lặp |
| T15 | Benchmark | Các engine tính **cùng tác vụ** và cùng đầu ra trước khi so thời gian |
| **T16** | Horizon/maturity | Cùng đơn có thể chưa đủ H tại mốc sớm và đủ tại mốc muộn. Membership phải phản ánh đúng `t_eval`, kể cả đúng biên `t_A + H`. |
| **T17** | Censoring/missing label | Không phản hồi trong H hoặc chưa đủ H đều **không** bị gán nhãn 0; số lượng và lý do được lưu |
| **T18** | Test exposure audit | Báo overlap theo từng run và hợp mã đơn, lý do nguồn còn thiếu. Cho phép khóa run hồi cứu khi `unknown`, trường hợp tuyên bố độc lập cần `untouched`. |
| **T19** | A_core/A_extended | Cả hai dùng cùng cohort/test, không chứa biến cấm; hợp đồng feature tier và ablation có parity |
| **T20** | Selection bias | Kiểm tra mẫu số từ toàn bộ đơn. Tách đã giao có/không phản hồi, xác nhận chưa giao trong H và thiếu bằng chứng thời điểm giao. Báo coverage với nhãn thiếu là null. |
| **T21** | Model lineage | `model_id + bundle_hash + feature_version + data_version` thống nhất prediction, SHAP, UI, cache |
| **T22** | Ranking risk | `/orders?sort_by=risk_score&sort_dir=desc` trả đúng thứ tự trên fixture có thứ tự mua khác thứ tự điểm. Kiểm tra tie theo mã đơn, điểm thiếu cuối, lọc và cursor qua trang. |
| **T23** | R development EDA | Báo dữ liệu train/validation cho quyết định trước test; toàn tập chỉ mô tả sau khi khóa |
| **T24** | Early review vs delivery | Ca giao sau review, review đồng thời với giao, review sau H, nhãn xuất hiện trễ được phân loại đúng vào S_A/S_B/censoring |
| **T25** | Empty/null item and payment arrays | `explode_outer` không đếm placeholder thành item/payment; `order_item_id` hợp lệ được đếm đúng và phát hiện trùng |
| **T26** | H feasibility preflight | Tính số mature/labeled/positive theo từng `t_eval`; từ chối khóa khi còn `TBD` hoặc validation không đủ hai lớp |
| **T27** | Selection audit by delivery status | Từ `n_all` phân nhóm rời nhau, có `DELIVERED_AFTER_H`, missing review, unknown delivery; tổng nhóm bằng `n_all` |
| **T28** | Model release gate | Không chấp nhận `EVALUATED_V6` nếu protocol chưa `locked_for_test`, T11/T12/T21/T22 thiếu log PASS đã băm, manifest hash hoặc artifact hash lệch; không chuyển `SERVING_PARITY_PASS` khi thiếu bất kỳ gate nào |

### 6.2.0. Kiểm thử mở rộng V6: T29–T42 — Commerce giao dịch và AI

| ID | Thành phần | Điều kiện PASS | Ưu tiên |
|---|---|---|---|
| **T29** | Registration/Login/RBAC | theo ma trận §5.9.1.1: public registration luôn tạo `USER`; không nhận role từ payload/portal; kiểm thử permission bundle, tài khoản đa role và allow/deny từng nhóm; khách A không đọc/sửa đơn khách B; role thiếu/lạ/bị thu hồi bị deny; Admin không tự cấp `ADMIN`; thay role ghi audit và session cũ bị revoke ngay | P0-C |
| **T30** | Product/Cart | catalog/stock/price hợp lệ; cart không nhận số lượng âm, hàng hết hoặc ID giả | P0-C |
| **T31** | Checkout integrity | server tính lại tổng, snapshot giá/ship/currency; sửa giá client không làm sai order | P0-C |
| **T32** | Concurrency & idempotency | 2 checkout cho tồn kho 1 không oversell; retry cùng key không tạo/trừ hai lần | P0-C |
| **T33** | Payment sandbox | webhook chữ ký hợp lệ, duplicate/replay không nhân giao dịch; thất bại hoàn/release stock đúng policy | P0-C |
| **T34** | Order/shipment state machine | chỉ chuyển trạng thái hợp lệ, ghi audit event; cancel/refund/giao trả tuân policy | P0-C |
| **T35** | Review eligibility | chỉ người mua đã giao được review, score 1–5, một/multiple review theo policy, timestamp đúng | P0-C |
| **T36** | AI fail-open | inference timeout/crash vẫn không làm mất checkout; risk_status=UNAVAILABLE và có retry an toàn | P0-C |
| **T37** | Feature/serving parity | `OrderPlaced` snapshot→A_core vector; cùng bundle, `model_id`, feature order và fallback OOD | P0-C |
| **T38** | Admin risk isolation | lọc nguồn research/commerce; risk sort/tie/pagination; Admin mới xem full queue; Staff chỉ thấy đơn đang được gán và projection giao hàng/risk summary cho phép; Staff không đọc profile/address book/cart, đơn chưa gán, đơn đã hết hạn/thu hồi/chuyển assignment hoặc SHAP/score chi tiết; nếu bật assignment theo nhóm thì kiểm tra membership active và inactive | P0-C |
| **T39** | Research–Commerce data isolation | không nhập order live vào test Olist, không dùng nhãn sau mua để chấm tại checkout | P0-C |
| **T40** | Security & audit | ownership/RBAC theo ma trận; role grant/revoke ghi audit và revoke session ngay; service token sai audience/action, hết hạn hoặc revoked bị deny; append-only payment/review/audit; secret redaction, không lưu card/CVV, log tối thiểu, webhook auth và quyền Mongo runtime | P0-C |
| **T41** | Monitoring/maturity | đơn chưa đủ H hoặc chưa review giữ nhãn null; drift/coverage/score monitor không thành AP giả | P1-C |
| **T42** | Full E2E | customer đăng ký→cart→order→sandbox pay→ship→deliver→review, theo dõi event/correlation ID/receipt cùng 1 đơn | P0-C |

**Acceptance bổ sung T43 sau bảng gốc T29–T42:**

| ID | Thành phần | Điều kiện PASS | Phạm vi |
|---|---|---|---|
| **T43** | Commerce order-to-risk technical fixture | Đơn sandbox qua `OrderPlaced`→worker chấm điểm→Admin risk list/detail; xác minh bundle/input provenance, Staff scope/redaction và monitoring | Chỉ `TECHNICAL_FIXTURE` với bundle development ghim; score `EXPERIMENTAL`, không đánh giá chất lượng online hay thay thế E17/T41/E19 |

**Cập nhật nghiệm thu V6:** bảng trên là điều kiện thiết kế, không phải trạng thái tự động của test. Các gate Commerce có runtime/fixture/browser artifacts được tổng hợp ở [Commerce MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md), hiện 13/13 chức năng được VERIFIED theo scope đã chốt. T36/T37 chỉ xác nhận fail-open và feature/serving parity kỹ thuật. Với T41, focused API regressions xác nhận run R thiếu completion marker không làm lộ bảng và output đã hoàn tất giữ scope/provenance; source review bao phủ quy tắc maturity và loại fixture. Bài Spark kiểm tra biên maturity bị skip vì môi trường audit không có Java, và live Mongo/PySpark reconciliation chưa xác minh. Vì vậy đây chỉ là bằng chứng guard có giới hạn; gate T41 tổng thể vẫn `BLOCKED_REFERENCE` do thiếu baseline V3, R output khớp và calendar attestation. Chưa có cohort Commerce live đủ H=60, nên không chứng minh online AP/Brier hay E19. T28 fail-closed regression không thay release acceptance của một bundle `EVALUATED_V6`, hiện MVP không yêu cầu bundle đó.

### 6.2.0.1. Trạng thái bằng chứng hiện hành T01–T42

Bảng T01–T42 phía trên là **điều kiện cần kiểm tra**. Acceptance dưới đây ghi mức bằng chứng đã có tại 18/12/2026; `PASS` luôn kèm phạm vi, không tự suy rộng sang release hoặc nghiên cứu độc lập.

| Nhóm test | Trạng thái hiện hành | Phạm vi và giới hạn | Bằng chứng chính |
|---|---|---|---|
| T01–T10 — nguồn, khóa, JOIN, nhãn, feature và split | PASS trong implementation/data scope | Crosswalk Chương 2 đạt 18/18 gate trên generation đã duyệt; T01–T10 có trạng thái trong I5. T07 còn giới hạn xác nhận timezone timestamp nguồn; T08 là retrospective, cutoff proxy, protocol `draft`, test `partially_exposed`. | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) · I5 |
| T11–T15 — parity, SHAP, tái lập, Mongo/API và benchmark | PASS có điều kiện theo fixture/run | T11/T12 là technical fixture, chưa phải release-bundle parity; T13 chỉ xác nhận reproducibility cho development G0; T14 là Mongo read-only/API và một đường browser W3; T15 benchmark local, không chứng minh scale-out. | [T13 v2](../artifacts/v6/research/g0-t13-reproducibility-v2/report.md) · [T14](../artifacts/v6/research/g2-t14-readonly-mongo-v1/report.md) · [E10 lặp](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md) · I5 |
| T16–T20 — maturity, censoring, exposure, feature tier, selection | PASS_WITH_SCOPE / audit | Fixture và audit xác nhận các quy tắc kỹ thuật; T18 vẫn `partially_exposed`; T19/T20 giữ các giới hạn đã ghi tại I5. Không tạo test độc lập mới. | T16–T20 trong I5 và các artifact được liên kết tại đó |
| T21–T28 — lineage, ranking, EDA, thời điểm review, arrays, H gate, partition, release | Trạng thái hỗn hợp | T21 `PARTIAL_V6`; T22 technical fixture cùng browser `LEGACY_RUN`; T23 `PARTIAL_V6`; T24 synthetic; T25 technical fixture; T26 `PASS_WITH_OPEN_PROTOCOL`; T27 `PASS_WITH_DOCUMENTED_SCOPE`; T28 `PARTIAL_V6`, chưa có bundle `EVALUATED_V6`. | T21–T28 trong I5 và các artifact được liên kết tại đó |
| T29–T43 — Commerce transaction và AI | Commerce MVP 13/13 VERIFIED; T29–T42 và acceptance bổ sung T43 có trạng thái riêng ở I5 | Crosswalk v10 supersedes earlier source-only/NOT_VERIFIED audits where it reports a current runner pass. T36/T37 remain technical acceptance, T40 is MVP-scoped, T41 `BLOCKED_REFERENCE`; E19 `NOT_EVALUABLE_YET`. T42 passes isolated E2E; T43 is a separate technical fixture, not online model validation. | [Commerce MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md) · [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) · [T42 report](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) · [T43 report](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json) · [T41 reference readiness](../artifacts/v6/commerce/g0-t41-v3-reference-readiness-v1/report.md) |

Mức sẵn sàng tổng thể vẫn là `NOT_READY_FOR_FINAL_EVALUATION`: protocol chưa khóa, test cũ đã lộ một phần, và không có bundle `EVALUATED_V6`. Không cộng 13/13 Commerce MVP thành PASS cho toàn bộ T01–T42.

**Bằng chứng:** test tự động và log E2E có `order_id`, `run_id`/`model_id` khi liên quan, commit, environment, `result=PASS/FAIL`, thời gian, fixture hash; UI screenshot không thay thế đối soát database và API. Các test chưa chạy đều có trạng thái `NOT_VERIFIED`.

### 6.2.1. Hướng dẫn chạy test và mức bằng chứng

- Kế thừa `51/51` là **legacy test status theo V2**; không đồng nhất với việc **T01–T42 đã PASS trong V6**.
- Tập test V6 tối thiểu bao gồm *synthetic fixtures* cho mỗi ranh giới H, các thứ tự thời gian bất thường, JOIN 1×N×M, review ID dùng chung, unknown categorical, stale bundle/cache và pagination theo risk.
- `test_report_v6.json` phải ghi `test_id`, code commit, data fixture hash, expected, actual, status, duration. Không nghiệm thu bằng screenshot hoặc bằng mô tả “đã viết test”.
- Khóa mã xử lý trước khi chấm test; nếu đổi quy tắc nhãn/horizon/cutoff sau đó, tăng `protocol_version` và chạy lại toàn bộ các test bị ảnh hưởng.

## 6.2.2. Tiêu chuẩn triển khai Commerce: phân biệt acceptance và hiệu quả AI

- **Business acceptance (P0-C):** tiêu chí Commerce MVP đã được nghiệm thu **13/13** theo checklist và scope đã duyệt. I5 vẫn giữ trạng thái rộng hơn theo từng test thiết kế: T30–T33/T35 có runtime acceptance trong phạm vi ghi rõ; T34 `PARTIAL_V6` vì chưa nghiệm thu đầy đủ cancel/refund/retry; T40 là MVP-scoped, T42 là một isolated E2E. Vì vậy không hiểu 13/13 MVP là PASS toàn bộ biến thể nghiệp vụ trong T29–T42.
- **AI integration acceptance (P0-C):** scope MVP được chấp nhận bằng technical fixture/fail-open; T36/T37 là kỹ thuật, T38 theo phạm vi fixture đã kiểm tra, T39 `PARTIAL_WITH_SOURCE_FIXTURES`, T43 bổ sung checkout-to-risk fixture. T11/T12/T21/T22 cũng chỉ có parity/lineage fixture và acceptance `LEGACY_RUN` theo I5. Score/bundle giữ `EXPERIMENTAL`/`DEVELOPMENT_ONLY`; đây không phải `EVALUATED_V6`, serving parity release hay model-quality PASS.
- **Offline science acceptance (P0-R):** giữ toàn bộ gate chọn H, temporal, chống leakage, MongoDB/PySpark/R, kết quả E1/E2/E5/E7/E8/E9/E14 theo giao thức V6. Không đổi gate nghiên cứu vì website có thêm trang.
- **Online quality acceptance (P1-C):** T41 và E19 chỉ khi tập đơn thực có nhãn đủ H. Không cho `LIVE_OBSERVATIONAL` bằng chứng thay `MEASURED_V6` Olist.

**Kiến trúc triển khai:** ưu tiên tận dụng các service đang có trong repo; chỉ chia thành microservice mới khi ranh giới ownership, transaction và khả năng vận hành được chứng minh. Một modular backend cũng hợp lệ cho MVP. Không yêu cầu Kafka để nhận PASS P0-C.

## 6.3. Giao thức metric thống nhất

### 6.3.1. Các metric và mục đích

| Metric | Cách đọc | Vai trò |
|---|---|---|
| **AP_low / Average Precision** | Diện tích theo tổng precision tại các mức recall thay đổi, theo định nghĩa `sklearn.average_precision_score` | **Chính** |
| **Recall@K** | Phần trăm đơn low được bắt trong top-K đơn cảnh báo | Chính cho tác nghiệp |
| **Precision@K** | Phần trăm cảnh báo đúng trong top-K | Chính cho chi phí xử lý |
| ROC-AUC | Xếp hạng phân biệt hai lớp | Bắt buộc báo cáo |
| Recall_low, Precision_low, F1_low | Các chỉ số khi chọn ngưỡng | Bắt buộc với ngưỡng đã khóa |
| Brier score, log loss | Độ tin cậy xác suất | Bắt buộc nếu gọi score là xác suất |
| Accuracy, balanced accuracy | Tổng quan | Phụ; không dùng Accuracy để kết luận hơn/kém |
| Latency/memory/throughput | Vận hành | Bảng riêng, không gộp vào metric ML |

- Báo cáo `K ∈ {1%, 5%, 10%, 20%}` của số đơn **đủ nhãn trong quần thể offline** với `k = ceil(K × n_test)`; ghi actual K, prevalence và coverage `n_labeled/n_all`. K=5% là ngân sách **mô phỏng**, không phải bằng chứng chi phí vận hành trên tất cả đơn.
- Nếu top-K có điểm bằng nhau ở biên, đặt tie-breaker cố định theo `order_id`; nêu rõ. Với baseline dự đoán constant, **AP bằng prevalence**, nhưng top-K dựa trên tie-break có thể lệch ranking ngẫu nhiên; chạy thêm nhiều random seed để trình bày kỳ vọng baseline. Với xếp hạng ngẫu nhiên, kỳ vọng Precision@K ≈ prevalence và Recall@K ≈ K%.
- Phải thống nhất `positive_label=1`, quy tắc score càng cao càng rủi ro, và cài đặt AP. Không đặt `Spark areaUnderPR` ngang `sklearn AP` như cùng công thức khi có khác biệt tính toán.
- Khi chọn threshold/K trên validation, khóa lựa chọn trước khi công bố test. Cách tính CI có thể dùng order-bootstrap hoặc customer/review cluster bootstrap khi phụ thuộc đáng kể; giữ nguyên cohort, H và nhãn trong từng bootstrap.

### 6.3.2. Khoảng tin cậy và kiểm định

- Dùng paired bootstrap (ví dụ 1.000 mẫu) để có CI 95% cho AP/Recall@K và hiệu số giữa hai mô hình trên cùng test, công bố đơn vị resampling.
- Nếu các đơn có chung khách hàng/review phụ thuộc đáng kể, dùng cluster bootstrap theo nhóm tương ứng và thảo luận trade-off số lượng nhóm.
- DeLong dùng cho hiệu ROC-AUC của mô hình so trên cùng case; không áp dụng máy móc cho AP.
- McNemar dùng cho quyết định nhị phân của hai model tại threshold đã khóa, không thay thế so sánh score/xếp hạng.
- Với ít mẫu positive tại K=1%, báo cáo CI tương ứng và thận trọng khi diễn giải.

### 6.3.3. Thứ tự ra quyết định không được đảo

```text
1) Khóa định nghĩa population, H/observation_end, label policy và split; hoàn tất test exposure audit
2) Fit preprocess trên train
3) Train + tuning/early stopping trên nội bộ train/validation
4) Chọn model theo validation
5) Fit calibration trên val_calibrate
6) Khóa ngưỡng theo val_calibrate và ngân sách top-K trước test
7) Khóa một artifact duy nhất + code commit + feature contract + model_id/bundle_hash
8) Đánh giá một lần trên test đủ tuổi nhãn, lưu score/coverage; ghi rõ nếu test đã exposed
9) Kiểm định/giải thích và báo cáo, không quay lại tối ưu theo test
```

Nếu cần điều chỉnh sau khi thấy test, phải tạo **phiên bản nghiên cứu mới** với test mới hoặc công khai rằng đánh giá là khám phá, không còn là hold-out độc lập.

### 6.3.4. Báo cáo hiệu năng Big Data tối thiểu (E10-lite)

Chọn **một** phép tổng hợp đủ thực chất, ví dụ doanh thu/đơn theo tháng hoặc số đơn review thấp theo nhóm bang, có JOIN đã kiểm toán; chạy bằng PySpark DataFrame và pandas (hoặc MongoDB aggregation). Hai engine phải có cùng nhóm khóa, điều kiện lọc, mẫu số, phép làm tròn và output đã đối chiếu. Lưu thời gian **đọc/tính/ghi** (không lấy thời gian Spark job thuần so với toàn pipeline pandas), peak RAM và cấu hình máy; có ít nhất 3 lần đo nếu khả thi. Báo trung vị, thứ tự warm/cold và sai số output. Đây là minh chứng thực thi một tác vụ, **không** suy ra Spark scale-out hoặc fault tolerance trong `local[*]`.

E10-lite là P0 minh họa hiệu năng; E10 đầy đủ với ×2/×5/×10 và E12 MapReduce được ưu tiên P1/P2. E10 đầy đủ đã có benchmark trên snapshot hiện hành. E12 current-lineage đã hoàn tất timing ở 9/9 cell scale-worker; parity được kiểm chứng tại ×1, còn ×2/×5 là timing-only. ×5 worker1/2/4 dùng cùng 256 input/RDD partitions. Kết quả E12 đa quy mô trước đây thuộc generation khác nên chỉ giữ làm lịch sử, không ghép số liệu.

Run `v6-e10-lite-spark-pandas-g0-h60-r1` tổng hợp số đơn, doanh thu (centavo) của đơn có đủ giá và cước, matured, có nhãn và review thấp theo tháng mua/bang khách hàng. Dùng cùng 73.577 đơn development và 451 nhóm, gồm một warm-up và ba lần đo luân phiên. Output parity đúng trên 2.706 ô số, sai số tối đa 0. Median read/aggregate/write là Spark 0,2663 giây và pandas 0,0319 giây; SparkSession startup 1,41 giây được báo riêng. Phép đo chỉ local một máy, không đọc MongoDB, không đại diện scale-out. 650 đơn thiếu giá hoặc cước vẫn nằm trong số đếm đơn, được đánh dấu `incomplete_revenue_orders` và không cộng vào tổng doanh thu. [Báo cáo E10-lite](../artifacts/v6/research/e10-lite-v1/report.md) · [Manifest](../artifacts/v6/research/e10-lite-v1/e10_manifest.json).

E10 full trên active approved Olist chạy cùng tác vụ Spark/pandas tại ×1/×2/×5/×10, 99.441 đơn gốc và tối đa 994.410 dòng bản sao benchmark, 565 nhóm, ba lượt đo mỗi engine/scale; toàn bộ đầu ra integer parity đúng, khóa tổng hợp duy nhất và tổng tiền/nhãn tăng tuyến tính đúng theo hệ số nhân. Median Spark `0,1808/0,2013/0,2225/0,1886s`; pandas `0,0328/0,0437/0,0672/0,0922s`. Runtime ghi Spark `local[*]` trên một host Darwin arm64; kết quả chỉ xác nhận correctness và đặc tính phép đo local này, không phải ưu thế hiệu năng hoặc scale-out. Bước tạo tải, Mongo extraction và Spark startup không tính trong thời gian. Bản sao không đại diện mẫu mới hay cỡ mẫu thống kê. [E10 repeated report](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md) · [Runs](../artifacts/v6/research/e10-repeated-current-20261219-v2/runs.csv) · [Acceptance](../artifacts/v6/research/e10-repeated-current-20261219-v2/acceptance.json).

## 6.4. Đối chiếu với nghiên cứu trước: ba mức bằng chứng

| Mức | Điều kiện | Cách diễn giải |
|---|---|---|
| **C1 — tái lập được** | Nhãn, tập test, feature availability và metric giống nhau; có source/đầu ra đủ tái lập | Có thể so trực tiếp có kiểm định nếu cùng test |
| **C2 — cùng Olist nhưng khác giao thức** | Chung data gốc, khác split/nhãn/mốc feature/tiền xử lý | Đặt bảng tham khảo; **không** suy ra mô hình hơn/kém bằng chênh số |
| **C3 — khác nhiệm vụ** | Churn hoặc late delivery, khác target | Chỉ rút phương pháp/hệ thống |

**Phân loại bằng chứng hiện tại:** P1 C2 (chỉ có thể nâng lên C1 nếu tái lập protocol tương thích), P2 C2, P3 C2, P4 C3, P5 C3. Chưa thêm Zaghloul, Barakat & Rezk (2024) vì abstract công khai chưa đủ chứng cứ xác nhận toàn văn dùng chính Olist; chỉ bổ sung sau khi kiểm chứng toàn văn.

### 6.4.1. Ma trận quy chiếu bắt buộc khi viết tổng quan tài liệu

| Paper | Target/label | Prediction moment | Feature availability | Split & metric | Mức so sánh |
|---|---|---|---|---|---|
| [P1 — Madane & Azeroual](https://www.mdpi.com/2673-6470/6/3/57) | Điểm 1–2 trên Olist; 93.663 đơn đã giao/review | At-order và in-fulfillment | At-order dùng thông tin sẵn có khi đặt; mô hình thứ hai thêm thời gian giao/thực giao/trễ | Train trước 01/05/2018, test sau mốc đó (68.892/24.771); at-order RF AUC 0,611, PR-AUC 0,181, Brier 0,087; calibrated GB 0,609/0,178/0,084 | C2; chung nhãn và dữ liệu nhưng khác cohort, feature/split và mức độc lập |
| [P2 — Orman](https://www.sciencedirect.com/science/article/pii/S2590005626004765) | 1–2 vs 3–5; 108.449 đơn | Hồi cứu transaction-stage; có `order_status` | Có fulfillment, payment, seller/location và trạng thái đơn; bỏ review text | Phân tầng ngẫu nhiên 80:20, SMOTE chỉ trên train; GRU-LSTM ở lớp không hài lòng: Recall 0,1435, F1 0,2414 | C2; chung Olist và định nghĩa lớp low-rating nhưng khác thời điểm, đặc trưng và giao thức |
| [P3 — Xu](https://link.springer.com/article/10.1007/s44163-026-02317-6) | Hài lòng nếu điểm ≥4; 96.358 đơn | Hồi cứu sau giao | 23 đặc trưng; có review và 7 tín hiệu hậu sự kiện | Phân tầng ngẫu nhiên 80:20 (77.086/19.272); MM-CrossNet Accuracy 0,8425, F1 0,9059; GBDT có AUC 0,7857 | C2 cho cùng Olist nhưng dùng ngưỡng hài lòng ≥4 (đối lập 1–3) thay vì nhãn low-rating 1–2 của V6 và có feature hậu sự kiện; chỉ tham khảo phương pháp, không so trực tiếp metric |
| [P4 — Lan & Wang](https://www.nature.com/articles/s41598-026-80365-9) | Giao trễ trong số đơn Olist đã giao thành công | Dự báo theo thời gian | Đặc trưng quan sát trước khi hoàn tất outcome; bài tập trung reliability/maintenance | Nghiên cứu bốn dataset–task với đánh giá temporal; không phải low-rating | C3 — khác target |
| [P5 — Zeinali et al.](https://onlinelibrary.wiley.com/doi/10.1155/tswj/1946904) | Churn khách hàng, không có hoạt động mua trong 180 ngày | As-of theo customer | RFM, review/satisfaction và service features trước mốc dự báo | Chia customer-level stratified 80:20; XGBoost AUC 0,85, F1 0,81 | C3 — khác target và đơn vị quan sát |

**Đối chiếu nguồn:** Ngày 18/12/2026, các mục P1–P5 được kiểm tra trên trang nhà xuất bản. Bảng tóm tắt đúng protocol và metric công bố, nhưng không tạo bảng xếp hạng ngang hàng: P1/P2/P3 khác nhãn và thời điểm dự báo, P4 dự đoán giao trễ, P5 dự đoán churn ở cấp khách hàng. Các con số trên chỉ là ngữ cảnh bibliographic; mọi kết luận so sánh mô hình V6 phải giữ phân loại C1/C2/C3.

Những thông tin chưa có trong nguồn hiện đọc phải ghi **“chưa kiểm chứng”**, không viết thành **“tác giả không làm”**. Không gọi một nghiên cứu vượt nghiên cứu khác khi hai nghiên cứu không có cùng cohort, nhãn, split và hàm tính chỉ số. Ghi năm/nơi xếp hạng Q1/Q2 riêng nếu giáo viên yêu cầu.

## 6.4.2. Vì sao Commerce không làm thay đổi kết luận học thuật của Olist

Các bài báo P1–P5 làm cơ sở nghiên cứu **trên Olist**, còn website Commerce là phép thử tích hợp hệ thống trên miền dữ liệu mới. Bằng chứng `COMMERCE_E2E_PASS`/`ONLINE_INFERENCE_TECHNICAL_PASS` không có khả năng chứng minh mô hình V6 vượt các công bố. Muốn so nghiên cứu, phải tái lập giao thức và có điểm/nhãn tương thích; muốn chứng minh ảnh hưởng thực tế đến review xấu, cần dữ liệu khách mua mới, can thiệp có đối chứng và theo dõi H.

## 6.5. Matrix bám yêu cầu giáo viên

| Yêu cầu từ slide | Chương thực hiện | Bằng chứng phải bàn giao |
|---|---|---|
| Choose application to apply Big Data | 1 | bối cảnh, data card, mục tiêu, RQ và giới hạn |
| Database with MongoDB | 2 | collection/index/schema, nguồn và log nạp, screenshot/query mẫu |
| Connect and query by PySpark | 3 | code connector, Q1–Q7, data lineage, kiểm thử JOIN |
| Statistical with R Language | 4 | 4 script R, effect size, CI, bảng & hình |
| Build prototype and repair data | 2, 5 | log R1/R2, Raw vs Repaired, UI/API chạy thật |
| Build source code and evaluation with others | 5, 6 | repo + baseline + bài báo đối chiếu + protocol |
| Experiments and results | 7 | bảng metric thật, kiểm toán test exposure, horizon H, cohort coverage, CI, phân tích lỗi và giới hạn |
| Final project = document + source code | 6–8 | báo cáo + repo + hướng dẫn chạy + demo |

---

## 6.6. Ma trận API/UI và hệ thống nguồn của V6

| Mảng | Chức năng bắt buộc | Route / permission contract | Bằng chứng |
|---|---|---|---|
| Customer | Auth, catalog, cart | Các service route hiện hành: `/api/auth/*`, `/api/user/catalog/*`, `/api/user/cart` | T29–T30; [`customer`](../services/customer/main.py), [`catalog`](../services/catalog/main.py), [`order`](../services/order/main.py) |
| Commerce | Checkout, payments, order status, review | `/api/user/checkout/quote`, `/api/user/orders*`, `/api/user/orders/{id}/reviews`, `/payments/webhooks/provider` | T31–T35, T42; [`order`](../services/order/main.py), [`payment`](../services/payment/main.py) |
| AI | A_core inference từ snapshot sau order commit | Order worker gọi `/internal/commerce-risk/score` qua service token có scope; `/internal/commerce-risk/status` chỉ báo trạng thái bundle; response gắn `model_id`/lineage | T36–T37; [`risk API`](../api/app/routers/commerce_risk.py), [`order worker`](../services/order/risk.py) |
| Admin | order queue/risk alerts, catalog và inventory | `/api/admin/orders*`, `/api/admin/risk-assessments`, `/api/admin/products*`, `/api/admin/inventory*`; server kiểm tra permission theo §5.9 | T38, T40; [`order`](../services/order/main.py), [`risk`](../services/order/risk.py), [`catalog`](../services/catalog/main.py) |
| Admin / duyệt nguồn | Đọc candidate, approve/revoke và xem audit nguồn | `/admin/source-manifests/current`, `/admin/source-manifests/{run_id}/approve` và `/admin/source-manifests/{run_id}/revoke` yêu cầu `research.source.approve`; `/admin/source-manifests/audit` yêu cầu `audit.read` | T01–T02, T40; [`source-manifests`](../api/app/routers/source_manifests.py) |
| Staff/Fulfillment | đơn được gán, xem shipment và cập nhật ship/deliver theo policy | `/api/staff/orders*`; backend kiểm tra active assignment trước khi đọc/cập nhật | T29, T38, T40, T42; [`order`](../services/order/main.py) |
| Research | MongoDB/Spark/R, Q1–Q7, dashboard W1–W4 | FastAPI hiện có các nhóm route `/research/v6*`, `/orders*`, `/stats/*`, `/experiments*`, `/benchmarks/*`, `/xai/*`, `/explain/{order_id}`, `/predict`, `/quality/*`, `/spark/history*`, `/mapreduce/results`, `/geo/*`, `/sellers*`. Mặc định đọc cần `research.read`; `/predict` cần `research.run`; order detail và `/explain/{order_id}` cần thêm `research.order_detail`; `/orders/export` cần thêm `research.export` được cấp tường minh. Role `ADMIN` không tự có quyền Research; khi làm cả hai nhiệm vụ cần principal `ADMIN + RESEARCHER`. Researcher chỉ đọc scope Olist chung đã duyệt, không có quyền ghi Commerce. | T01–T28, E1–E15, T40; browser acceptance `ADMIN + RESEARCHER` |

Các route Commerce/identity ghi trong bảng là service paths; Research paths là FastAPI routes và web client/proxy thêm prefix `/api` ở biên trình duyệt. Permission của route Research được đối chiếu với [`authz.py`](../api/app/authz.py): `RESEARCHER` có `research.read`, `research.run`, `research.order_detail`; `research.export` cần grant tường minh. Route source-review được kiểm tra riêng bằng RBAC Admin. Bất kỳ tên route nào ghi “đề xuất” hoặc “tương đương” vẫn chỉ là hợp đồng hành vi. Phụ lục L mô tả compatibility khi adapt API.

---

# CHƯƠNG 7. THỰC NGHIỆM, KẾT QUẢ VÀ TIÊU CHÍ NGHIỆM THU

## 7.1. Quy tắc ghi nguồn và trạng thái bằng chứng

| Nhãn | Khi sử dụng |
|---|---|
| `PRELIMINARY_FROM_ORIGINAL` | Số liệu kế thừa từ đề cương trước và chưa đối soát lại. |
| `SOURCE_AUDIT` | Số liệu kiểm tra trực tiếp CSV/Parquet, kèm mẫu số và quy tắc kiểm tra. |
| `LEGACY_RUN` | Run hoặc benchmark đã có theo pipeline hiện tại, kèm nhãn, thời điểm, tập chia và nguồn artifact. |
| `MEASURED_RETROSPECTIVE` | Run hồi cứu có artifact, cohort/mẫu số và giới hạn exposure/protocol ghi rõ; không khẳng định độc lập hoặc preregistration. |
| `DEVELOPMENT_ONLY` | Metric chỉ lấy từ train/validation đã dùng cho lựa chọn hoặc phát triển; không thay test evaluation. |
| `TECHNICAL_FIXTURE` | Luồng kỹ thuật trên fixture xác nhận hợp đồng/persistence/guard; không chứng minh chất lượng dự báo hoặc tính đại diện quần thể. |
| `MEASURED_V6` | Chỉ dùng cho run thực sự theo protocol manifest V6 đã khóa, có cohort H, cutoff, test exposure, log, phiên bản dữ liệu/mô hình và bằng chứng tái lập. |
| `EXTERNAL_PUBLISHED` | Kết quả từ công bố bên ngoài, có nguồn và mô tả giao thức. |
| `NOT_RUN` | Phép đo đã được đặc tả nhưng chưa có run/artifact; không điền số thay thế. |
| `NOT_EVALUABLE_YET` | Chưa có quần thể hoặc dữ liệu đủ điều kiện để tính metric; khác với metric bằng 0. |
| `PARTIAL` | Có bằng chứng cho một phần luồng/phạm vi; phần còn lại và giới hạn phải ghi riêng. |
| `BLOCKED_REFERENCE` | Chưa có nguồn/baseline/attestation bắt buộc để so sánh hoặc xác nhận; không thay bằng giả định. |

Các hàng `SOURCE_AUDIT` ở §7.3 kế thừa phép đo V2. Đối chiếu artifact và API ở §0 dựa trên review V3/V4. Mỗi run `MEASURED_V6` cần ghi đồng thời trạng thái khóa giao thức và mức độc lập của test. Dùng `TBD` trong tài liệu và `null` trong artifact khi chưa đo.

**Ranh giới lineage của kết quả hồi cứu:** E1 R1/E14/E15 và bản E1 được R tái lập có hai digest G0/G1 khác nhau nhưng cùng 9/9 SHA-256 CSV nguồn, cùng test membership, nhãn và threshold; 128.885 score theo `scenario/model/order_id` khớp với sai khác tối đa `2,22e−16` ở raw score và `5,00e−16` ở calibrated score. E14/E15 trỏ đúng hash prediction/membership/protocol của E1 R1. Active Chapter 2 hiện là repair `08901c8f…` / feature `d1e9ab9c…`; đây là generation riêng, không được diễn đạt thành generation đã dùng để fit lại E1. Chi tiết và hash nằm trong [lineage audit](../artifacts/v6/research/chapter-7-figures-20261218-v1/lineage_parity_report.md). Protocol vẫn `draft`, test `partially_exposed`.

## 7.2. Danh mục 19 thực nghiệm — E1–E19 (ưu tiên V6)

| Mã | Thiết kế V6 | Đầu ra tối thiểu | Ưu tiên | Bằng chứng kế thừa V2/V4 / còn thiếu |
|---|---|---|---|---|
| **E1** | Constant/LR/RF/GBT/XGB trên **A_core**, `Y_main`, temporal cohorts đủ H. Cặp A_core/B_core trên `S_B` là mở rộng P1. | AP, top-K, ROC-AUC, Brier, CI, coverage, test-exposure | **P0** | Đã đo hồi cứu H60; test `partially_exposed`, giao thức chính thức `draft`. E1/E7 artifact `e1-retrospective-h60-v1`. |
| **E2** | Raw/Repaired cùng tập, cùng nhãn canonical trong H; tách tác động R1/R2. | ΔAP/ΔF1, CI, n trước/sau, nhãn giữ nguyên | **P0** | Đã đo Raw/R1/R1+R2 hồi cứu H60 với 13.558 đơn ghép cặp; test `partially_exposed`, giao thức chính thức `draft`. Artifact `e2-retrospective-h60-v1`. |
| **E3** | Ablation các nhóm biến trong **A_extended**; A_core thử biến giao dự kiến; payment chỉ trong A1 nếu có chứng cứ. | ΔAP theo nhóm và đối chiếu SHAP | P1 | [E3 development-only](../artifacts/v6/research/e3-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) và [retrospective](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) đã chạy trên repaired lineage. A_extended AP: `val_tune` 0,1918; S_A retrospective 0,1864; bỏ basket ΔAP −0,0506 (95% cluster CI [−0,0650; −0,0393]). A_core tái tạo score E1 chính xác. Test `partially_exposed`, nên kết quả chỉ là retrospective proxy, không độc lập. Payment vẫn bị loại khỏi A/B; chỉ xem xét trong A1 nếu chứng minh khả dụng tại `t_A1`. |
| **E4** | Minh họa leakage bằng biến hậu nghiệm **chỉ trong thí nghiệm kiểm soát trên development**, không dùng để quyết định mô hình test. | Chênh metric và kiểm thử hợp đồng feature | P1 | [E4 development-only](../artifacts/v6/research/e4-development-leakage-20261218-v1/report.md): train 14.096, val_tune 8.613; A_core AP 0,1867, thêm độ dài comment review hậu nghiệm AP 0,3684, thêm `review_score` positive control AP 1,0000. Feature contract từ chối cả hai trường; test không được dùng. Audit xác nhận payment CSV không có event timestamp nên availability đúng tại A là `UNKNOWN`; timestamp nguồn/approval được phân loại riêng. Đây là minh họa leakage trên development, không phải kết quả chất lượng mô hình. [Acceptance JSON](../artifacts/v6/research/e4-development-leakage-20261218-v1/acceptance.json). |
| **E5** | Temporal vs random M1 với H, maturity guard, test exposure và nhãn trễ. | Metric theo tháng/cohort, n mature/censored, exposure status | **P0** | Đã đo hồi cứu H60 cho cả 5 model; Spark GBT random split được bổ sung trong artifact v2. Chênh AP chỉ mô tả vì cohort và giai đoạn train khác nhau; random train chứa 70,39% nhãn temporal test. Test `partially_exposed`, protocol `draft`; không kết luận temporal decay hay độc lập. [Artifact E5 v2](../artifacts/v6/research/e5-retrospective-h60-v2/report.md). |
| **E6** | Đối chiếu P1–P5 theo C1/C2/C3 và phạm vi kết luận. | Bảng DOI, nhãn, bộ biến, split, metric | **P0** | Đã cập nhật crosswalk từ nguồn bài báo và ghép E1: V6 RF AP 0,1826; XGB AP 0,1804. P1 cùng ngưỡng nhãn 1–2 và holdout theo thời gian; số liệu chỉ mô tả vì cohort/giao thức khác và V6 test `partially_exposed`, protocol `draft`. P2 cùng nhãn nhưng split/feature khác; P3 ngưỡng ≥4 và hậu nghiệm; P4/P5 khác target. [Báo cáo E6](../artifacts/v6/research/e6-literature-crosswalk-v1/report.md). |
| **E7** | Ngưỡng, top-K mô phỏng cho tập có nhãn trong H, class weight, calibration tách tập. | PR, Recall@K/Precision@K, Brier, reliability, coverage | **P0** | `MEASURED_RETROSPECTIVE` cùng E1: class-weight winner chọn trên G1 development; Platt calibration và ngưỡng 5% fit trên `val_calibrate`; top-K, Brier, reliability và coverage báo trên test H60. Test `partially_exposed`, protocol `draft`. [E1/E7 report](../artifacts/v6/research/e1-retrospective-h60-v1/report.md). |
| **E8** | R mô tả, kiểm định, GLM; **so các nhóm đủ H từ toàn bộ đơn**, ghi riêng thiếu thời điểm giao. Chỉ dùng dev EDA trước khi khóa. | Effect size, OR, CI, selection profile, script/session info | **P0** | Đã đo hồi cứu H60 trên toàn bộ cohort test; test `partially_exposed`, giao thức chính thức `draft`. Artifact `e8-retrospective-h60-v1`. |
| **E9** | Audit repair, cardinality, review canonical, ZIP, thanh toán, maturity H. | Log repair, QA nguồn, lý do loại và coverage theo split | **P0** | Đã audit CSV nguồn, join, nhãn canonical và membership H60 theo G0/E1. Log R1 là số hit audit từ source; chưa chạy ghi repair trên MongoDB. Test `partially_exposed`, formal protocol `draft`. Artifact `e9-retrospective-h60-v1`. |
| **E10** | **P0: E10-lite** một tác vụ PySpark–pandas/MongoDB aggregation có output parity; **P1** benchmark đa quy mô. | Runtime, RAM, I/O, cấu hình chạy, parity | P0-lite / P1-full | E10-lite có parity đúng trên 73.577 đơn G0 development. E10 full chạy ×1/×2/×5/×10 trên 99.441 đơn gốc, 565 nhóm, ba lượt đo/engine/scale; integer parity đúng và tổng bảo toàn tuyến tính. Median Spark `0,1808/0,2013/0,2225/0,1886s`; pandas `0,0328/0,0437/0,0672/0,0922s`. Runtime Spark `local[*]`, một host Darwin arm64, 12 CPU logic và 24 GiB RAM; không chứng minh scale-out; dữ liệu nhân bản không độc lập. [E10 repeated](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md). |
| **E11** | SHAP, feature ablation và parity đúng một bundle; regression test lỗi API cũ. | Additivity log-odds, mismatch count, API ranking, CI phụ | P1 (parity **P0**) | [Seed stability development](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md): 20 seed, AP `val_tune` mean 0,1923/SD 0,0033; median pairwise group-rank ρ=1,000 (P5–P95 0,700–1,000); additivity max `4,77e-7`, 0 violation. T11/T12 technical fixture trên G1 `DEVELOPMENT_ONLY`; W3 lineage regression 14/14; HTTP+Mongo fixture xác nhận persisted pair/mismatch recompute; T22 HTTP fixture và cursor regression 2/2. Release-bundle parity/browser UI còn thiếu; seed stability không chứng minh population stability. [E11 report](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md), [T11](../artifacts/v6/research/g0-t11-spark-api-parity-v1/report.md), [T12](../artifacts/v6/research/g0-t12-shap-audit-v1/report.md) |
| **E12** | So MapReduce Python/RDD/DF theo các mức dữ liệu. | Tính nhất quán, thời gian, bộ nhớ | P1 (J1–J2), P2 (J3–J4) | Trên active lineage, J1–J4 parity PASS tại ×1 trong cả ba lượt; integer diff 0, float max `2,154e-9` dưới tolerance `1e-8`. Có 360 timing rows, 120 median cells và ba lượt/cell. Input/RDD partitions cố định 256; ×2/×5 timing-only, một host. MR-Py chạy một process ở worker=1. [E12 repeated](../artifacts/v6/research/e12-repeated-20261219-v1/report.md) · [Acceptance](../artifacts/v6/research/e12-repeated-20261219-v1/acceptance.json). |
| **E13** | Benchmark API/Redis theo tải đồng thời và trạng thái cache. | p50/p95, throughput, cache hit và DB reads | P2 | E13 v4 lặp đủ bảy route hai lần, tổng 4.080 request và 0 lỗi; H9 PASS cả hai lượt trên cùng host. Tại concurrency 100, lượt 1 C2 Redis warm đạt 319,26 RPS / p95 412,57 ms so C0 32,26 / 7.292,60 ms (9,90×; p95 giảm 94,34%); lượt 2 đạt 182,94 / 1.153,70 ms so C0 33,92 / 7.031,70 ms (5,39×; giảm 83,59%). Q1–Q7 vẫn có current-lineage/hash gate và floor 20; 1.647/2.350 nhóm Q2 bị suppress. Hai lượt là repeatability trên một host, không phải kiểm định thống kê hoặc production/scale-out; độ trễ warm dao động đáng kể. Research browser acceptance đã PASS bằng account `ADMIN + RESEARCHER`; account chỉ có `ADMIN` vẫn bị từ chối Research theo RBAC, đúng policy. [E13 v4 report](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md), [acceptance](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/acceptance.json), [manifest](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/manifest.json). Raw lượt 1: [E13 v3](../artifacts/v6/research/e13-api-cache-bench-20261218-v3/api_cache_benchmarks.json); E13 v1 là run partial lịch sử, không gộp vào hai lượt. |
| **E14** | **A_core vs A_extended** trên cùng temporal cohorts, ablation `estimated_delivery_date`; không chọn tier theo test. | ΔAP, Recall@5%, thiếu dữ liệu, CI, hợp đồng availability | **P0** | Đã đo hồi cứu H60 trên cùng 13.558 đơn test/1.377 dương. A_core AP 0,1804, Recall@5% 0,1358; A_extended AP 0,1864, Recall@5% 0,1496. ΔAP=0,0060, CI cụm 95% [-0,0022; 0,0152]. Thêm ETA vào A_extended giảm AP còn 0,1765; A_extended vẫn là giả định snapshot, không chứng minh availability tại checkout. Test `partially_exposed`, protocol `draft`. Artifact `e14-retrospective-h60-v1`. |
| **E15** | **H và chính sách review**: độ bao phủ theo 30/60/90 ngày (nếu profiling hỗ trợ), first vs last response, test-exposure sensitivity. | `n`, prevalence, coverage, số nhãn đổi, Δmetric kèm CI; kết quả chỉ sensitivity | **P0** audit H / P1 sensitivity | Đã audit development theo rule G1: H=60 là ngắn nhất đạt coverage ≥90% và ≥500 dương mỗi split; H=30 trượt coverage, H=90 thiếu dương ở `val_tune`. Test sensitivity cùng score H60: n có nhãn lần lượt 19.139/13.558/7.448 cho H=30/60/90. H60 first-vs-last đổi 2/13.558 nhãn; ΔAP=-0,0008 (CI 95% [-0,0026; 0,0000]). Test `partially_exposed`, protocol `draft`. Artifact `e15-horizon-audit-h60-v1`. |

### 7.2.1. E1 — giao thức chi tiết

- Dữ liệu chính **A_core, Y_main và temporal split**, trên cohort có H/maturity hợp lệ.
- Các mô hình dùng cùng `order_id`, feature availability và test; tuning ngân sách tương đương được ghi lại.
- Báo cáo full-class, low-class, confusion matrix tại threshold khóa; kèm `H`, `n_test_labeled`, `n_test_all`, cohort coverage và test-exposure status.
- Phần B ở P1 chạy cặp A_core/B_core trên cùng `S_B` ở từng split theo §5.2.5. Nếu chạy, báo `n_B`, tỷ lệ dương, chênh AP và CI theo §6.3.
- Lưu score theo từng đơn, `run_id`, `model_id` và split để tính lại AP, top-K, CI và DeLong.

Run hồi cứu `v6-e1-retrospective-h60-r1` đã chấm năm mô hình trên 13.558 đơn `S_A` ở mốc chính, gồm 1.377 đơn 1–2 sao. [Báo cáo hồi cứu E1/E7](../artifacts/v6/research/e1-retrospective-h60-v1/report.md) ghi mốc proxy, độ phủ nhãn, AP, top-K, calibration, CI và đối chiếu khi lùi mốc bảy ngày. Bundle nghiên cứu vẫn giữ phạm vi development trong cấu hình phục vụ Commerce.

Đối với BL-06, baseline xác suất hằng dùng prevalence trên **train H=60**: `1.563/14.096 = 0,110883`, khớp `train_prior` đã lưu trong G1; không dùng prevalence validation/test để fit. Khi chấm hồi cứu trên cùng 13.558 test orders, Brier của baseline là `0,091335`. Brier sau calibration của Logistic/RF/Spark GBT/XGBoost lần lượt là `0,095305/0,094542/0,093483/0,093352`, đều cao hơn baseline; Brier Spark GBT trước calibration là `0,089312`, nên không trộn so sánh raw với calibrated. [BL-06 acceptance](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md) xác minh lại score từng đơn, metric và hash. Đây là mô tả retrospective trên test `partially_exposed`, không phải căn cứ để đổi model hoặc điều chỉnh theo test.

#### Bảng so sánh cặp XGBoost với ba baseline — kết quả hồi cứu

| Baseline | ΔAP (XGB−base), CI 95% | ΔROC-AUC (XGB−base), CI 95% | ΔRecall@5% (XGB−base), CI 95% | ΔBrier (XGB−base), CI 95% |
|---|---:|---:|---:|---:|
| Logistic Regression | +0,0079 `[-0,0029; +0,0184]` | +0,0027 `[-0,0108; +0,0161]` | +0,0051 `[-0,0072; +0,0206]` | -0,0020 `[-0,0026; -0,0013]` |
| Random Forest | -0,0023 `[-0,0084; +0,0043]` | -0,0061 `[-0,0134; +0,0013]` | -0,0051 `[-0,0137; +0,0051]` | -0,0012 `[-0,0015; -0,0008]` |
| Spark GBT | +0,0089 `[+0,0005; +0,0176]` | +0,0011 `[-0,0084; +0,0105]` | -0,0051 `[-0,0136; +0,0077]` | -0,0001 `[-0,0007; +0,0004]` |

Mọi cặp dùng cùng `evaluation_run_id=v6-e1-retrospective-h60-r1`, `A_core`, `Y_main`, `H=60`, test temporal `S_A`, `n=13.558`, 1.377 positive (prevalence 0,1016), và các model IDs `v6_a_core_dev_890ec4361305` (XGBoost), `v6-e1-retrospective-h60-r1_logistic_08c62034c406`, `v6-e1-retrospective-h60-r1_random_forest_08c62034c406`, `v6-e1-retrospective-h60-r1_spark_gbt_08c62034c406`. File [bảng cặp CSV](../artifacts/v6/research/baseline-comparison-v6/baseline_comparison_v6.csv) lưu đầy đủ split, metric từng model, delta, CI và ID; [bảng chi tiết XGB–RF](../artifacts/v6/research/baseline-comparison-v6/xgb_vs_rf_paired_ci.csv) cùng [script tái tạo phần tổng hợp](../scripts/build_v6_baseline_comparison.py), [report và metadata](../artifacts/v6/research/baseline-comparison-v6/report.md) ghi nguồn, hash, seed và phương pháp. Point metrics được tái tính từ prediction theo từng order rồi đối chiếu bảng R; không fit hay tune lại mô hình.

CI của AP, Recall@5% và Brier dùng paired bootstrap theo connected customer/review components, 1.000 lần, seed 42, 13.418 clusters; ROC-AUC dùng paired DeLong với giả định iid, không điều chỉnh cluster. CI AP cho ba so sánh không hiệu chỉnh multiple comparisons; kết quả Spark GBT là nominal và cần thận trọng. CI XGB−RF bao gồm 0 (`[-0,0084; +0,0043]`), nên dữ liệu này không xác nhận chênh lệch AP giữa hai mô hình. Test vẫn `partially_exposed`, protocol `draft`; bảng là báo cáo retrospective, không phải validation độc lập hay cơ sở để chọn lại mô hình theo test.

#### Vì sao XGBoost không có AP cao nhất?

Trong lần đánh giá này, Random Forest có AP cao nhất (`0,1826`), còn XGBoost đạt `0,1804`; XGB−RF là `-0,0023`, CI paired cluster bootstrap 95% `[-0,0084; +0,0043]`. Logistic Regression đạt AP `0,1725` và Spark GBT `0,1715`. Vì CI XGB−RF chứa 0, kết quả không cho thấy một chênh lệch AP có thể phân biệt rõ trong cohort/run này; cũng không đủ cơ sở để tuyên bố XGBoost thắng hai baseline còn lại một cách tổng quát. Brier của XGBoost thấp hơn RF `0,0012` trong lần đo, nhưng đây là chỉ số khác và không thay đổi kết luận về AP; hơn nữa XGBoost Brier `0,0934` cao hơn Brier của constant dự báo prevalence quan sát trên cohort test này (xấp xỉ `0,0913`). Đây chỉ là tham chiếu retrospective, không phải baseline calibration công bằng được fit trên development, nên chưa thể diễn giải là so sánh hiệu chỉnh xác suất hoàn chỉnh.

Các giới hạn giải thích kết quả đến từ thiết kế và bằng chứng có sẵn. A_core chỉ cho phép dùng thông tin có sẵn ở thời điểm đặt đơn; nó không chứa review hoặc kết quả giao thực tế để tạo tín hiệu dễ phân biệt hơn. Positive chiếm 10,16% trong `S_A`, còn metric chỉ áp dụng cho 13.558 đơn đã trưởng thành, giao trong H và có review hợp lệ. Do vậy, mức AP vừa phải có thể phản ánh bài toán tín hiệu hạn chế và quần thể có nhãn được chọn lọc; các số hiện tại không phân rã được đóng góp riêng của từng yếu tố. Không có phân tích error slice/feature ablation trực tiếp chứng minh một nguyên nhân cụ thể làm RF đứng trên XGBoost, nên không quy kết khác biệt cho thiếu feature, mất cân bằng lớp, overfitting hay cấu hình hyperparameter.

Việc giữ XGBoost làm mô hình chính trong đề cương là quyết định thiết kế ban đầu và nhất quán với pipeline/giải thích đã triển khai, không phải khẳng định nó là mô hình tốt nhất. Với tiêu chí AP trên run hiện tại, RF là mô hình có điểm cao hơn; với Brier, XGBoost thấp hơn RF một lượng nhỏ nhưng vẫn chưa vượt constant benchmark. Nếu mục tiêu chuyển thành chọn mô hình vận hành, cần protocol mới được khóa trước, validation độc lập đại diện đơn hàng mục tiêu, tiêu chí lựa chọn gắn với chi phí/ràng buộc can thiệp, calibration và kiểm tra theo thời gian. Không được dùng test đã xem để tinh chỉnh rồi báo lại như holdout độc lập. Toàn bộ kết quả hiện tại chỉ là hồi cứu (`test_independence_status=partially_exposed`).

### 7.2.2. E2 — bảo toàn ground truth

- Tạo `Y_main` một lần theo policy canonical, đóng băng nhãn và split trước khi chạy Raw/Repaired.
- Raw không có nghĩa là thiếu dữ liệu khiến model chạy lỗi; tối thiểu hóa lỗi kiểu/số và giữ missing flags theo policy tương ứng.
- Khóa cùng danh sách `order_id` và nhãn ở mỗi split trước khi chạy. Nếu một xử lý bắt buộc phải loại đơn, chốt điều kiện loại chung trước khi fit/chấm và báo độ bao phủ của mỗi nhánh. Kiểm tra bằng assertion tập khóa và nhãn giống nhau. Báo R1 và R1+R2 riêng khi cần đo phần đóng góp của R2.
- Báo số dòng bị ảnh hưởng bởi mỗi rule và nhóm nào chịu tác động metric lớn.

### 7.2.3. E5 — kiểm tra tính sử dụng trên dữ liệu tương lai

- Theo tháng mua: vẽ prevalence low, AP, Recall@10% và Brier của từng khoảng thời gian **đủ H ngày và đủ số positive**; vẽ song song tỷ lệ có nhãn/matured.
- So temporal với random trên cùng định nghĩa nhãn và trạng thái matured; ghi overlap với legacy tests và mức `test_independence_status`.
- Không gọi “temporal decay” do model nếu dữ liệu late-label/censoring thay đổi mà chưa kiểm soát.

### 7.2.4. E7 — ngân sách cảnh báo

- `K=5%` nghĩa là đánh dấu top 5% đơn **trong test có nhãn theo H**; đo Recall@5% và Precision@5%; báo denominator và coverage, không diễn giải là 5% tổng đơn sản xuất.
- Có thể mô phỏng quy trình ưu tiên kiểm tra đơn, nhưng không tuyên bố đã đo hiệu quả can thiệp/giảm review xấu khi không có dữ liệu A/B thử nghiệm.
- Đối chiếu với ranking ngẫu nhiên/prevalence hoặc kịch bản đơn giản theo freight/distance nếu cần baseline nghiệp vụ.

### 7.2.5. E10/E12 — tính hợp lệ benchmark

- Đo trên cùng máy, khai báo RAM/core/OS, warm-up, số partition, kích thước vào/ra và ổ đĩa.
- Xác minh các engine tính cùng chỉ số/denominator trước đo tốc độ.
- Dữ liệu ×k dùng khóa được ánh xạ mới, không bị dedup mất tải; ghi rõ dữ liệu tổng hợp.
- Nếu Spark chậm hơn pandas trên dữ liệu gốc, **báo cáo trung thực**. Lợi ích có thể nằm ở quy trình dữ liệu đa bảng và khả năng mở rộng thiết kế, không phải tốc độ tuyệt đối ở 100 nghìn đơn.

### 7.2.6. E14 — giá trị bổ sung của đặc trưng giả định snapshot

- Fit cùng model family và tuning budget đã quy định trên A_core, A_extended; các khác biệt feature được log theo `feature_availability_matrix`.
- Dùng cùng đơn, nhãn và bốn khoảng thời gian cho hai tầng, cùng định nghĩa H.
- Chạy ablation với/không `estimated_delivery_date` vì giả định tại checkout; báo số mẫu mất biến và cách xử lý missing.
- Không chọn A_extended để trình bày là “thực tế tại thời điểm đặt” nếu nó thắng AP mà thiếu lịch sử catalog/seller.

Run hồi cứu `v6-e14-a-core-vs-extended-h60-r1` dùng cùng bốn candidate XGBoost trên `train/val_tune/val_calibrate/test`, cùng nhãn và `order_id`; A_core tái tạo đúng score XGBoost E1. Trên 13.558 đơn `S_A` test (1.377 dương), A_core đạt AP 0,1804 và Recall@5% 0,1358; A_extended đạt 0,1864 và 0,1496. Chênh AP ghép cụm là 0,0060 (CI 95% [-0,0022; 0,0152]), nên chưa có bằng chứng chắc chắn về tăng AP; chênh Recall@5% là 0,0138 (CI 95% [0,0000; 0,0259]). ETA sensitivity cho AP 0,1812 ở A_core+ETA và 0,1765 ở A_extended+ETA. Kết quả là hồi cứu trên test `partially_exposed`, protocol `draft`; extended vẫn là giả định snapshot. [Báo cáo E14](../artifacts/v6/research/e14-retrospective-h60-v1/report.md) · [Manifest](../artifacts/v6/research/e14-retrospective-h60-v1/e14_manifest.json).

### 7.2.7. E15 — phân tích nhãn và thời gian theo dõi

- Chốt H chính trước test; lập bảng coverage trên tập phát triển để lựa chọn và định danh manifest.
- Các H phụ chỉ là sensitivity: thay đổi H có thể thay population, số positive và tỷ lệ đánh giá thấp, nên không diễn giải ΔAP trực tiếp là cải thiện XGBoost.
- So phản hồi đầu và cuối trong chính cửa sổ H đến `t_eval`. Báo số nhãn đổi, n và overlap trên cùng tập đủ H. Giữ chính sách phản hồi đầu cho kết quả chính.
- Kèm kiểm toán run legacy đã xem kết quả trên các đơn test V6.

Run `v6-e15-horizon-audit-h60-r1` tái tính feasibility 30/60/90 trên ba split development và khớp lựa chọn H=60 trong manifest G1. Ở test H=30/60/90 lần lượt có 20.259/13.868/7.616 đơn matured và 19.139/13.558/7.448 đơn `S_A`; số dương lần lượt 1.831/1.377/803. Các AP XGBoost 0,1643/0,1804/0,1877 dùng cùng score model H60 trên các cohort khác nhau, nên chỉ là sensitivity và không so trực tiếp. Trong cohort test H60 cố định, 2 nhãn (0,01%) đổi giữa phản hồi đầu/cuối; chênh AP cuối-trừ-đầu là -0,0008 (CI ghép cụm 95% [-0,0026; 0,0000]). Hồi cứu lùi cutoff 7 ngày còn 12.219 nhãn so với 13.558 ở mốc chính. G0 ghi overlap 8.478 order_id trong artifact test legacy lưu được và 8.750 khi tính cả membership tái dựng từ 32 run; lịch sử xem kết quả của con người không biết. [Báo cáo E15](../artifacts/v6/research/e15-horizon-audit-h60-v1/report.md) · [Manifest](../artifacts/v6/research/e15-horizon-audit-h60-v1/e15_manifest.json).

## 7.2.8. E16–E19 — thực nghiệm/kiểm thử tích hợp Commerce V6

| Mã | Mục tiêu | Dữ liệu | Phương pháp & kết quả tối thiểu | Cấp |
|---|---|---|---|---|
| **E16** | **Luồng Commerce end-to-end** | Fixture người dùng/sản phẩm/stock + sandbox payment | T29–T35/T42: receipt, order state, inventory, replay webhook, idempotency, negative paths; ảnh/video demo + log DB | **P0-C** |
| **E17** | **AI online inference chịu lỗi** | Đơn Commerce tạo mới, model bundle đã đánh giá offline | T36–T39: mapping A_core, model hash parity, inference success/fallback, timeout, duplicate event, không chặn checkout; bảng `risk_assessments` | **P0-C** |
| **E18** | **Tính chuyển giao schema & domain Olist→Commerce** | Feature A_core tập nghiên cứu và order snapshot thực của website | `coverage`, missing/unseen, currency/geo/item/seller statistics, PSI/SMD hoặc kiểm tra phân phối mô tả; OOD gate; không kết luận accuracy online | **P0-C-lite**; P1-C mở rộng |
| **E19** | **Giám sát sau triển khai khi có nhãn mới** | Đơn Commerce đủ H, review đã có và missingness; drift đặc trưng dùng cohort hợp miền, tách nguồn | Latency/availability, sample coverage, review delay, monthly PSI/SMD mô tả theo protocol đã đăng ký; chỉ tính AP/Brier/Recall@K khi có cohort nhãn đủ định nghĩa và CI | **P1-C**, phụ thuộc dữ liệu |

Trạng thái và kết quả E16–E19 hiện có được tổng hợp ở §7.2.9. Mốc `PASS` của một run chỉ áp dụng cho đúng kịch bản và fixture được liệt kê; không nâng thành nghiệm thu production hoặc chất lượng mô hình.

**Phân biệt đơn vị:** E16 đo tính đúng đắn nghiệp vụ trên order mới và payment sandbox; E17 đo tích hợp kỹ thuật; E18 đo rủi ro phân phối khi chuyển miền; E19 đo chất lượng dự báo quan sát sau khi có nhãn. Không đổi tên E16/E17 thành thí nghiệm chứng minh mô hình XGBoost có hiệu quả can thiệp.

Protocol drift E19 v3 dùng `America/Sao_Paulo` để gán `placed_month`; Commerce batch và scoring cùng dùng lịch này. Đây chỉ chứng minh tính nhất quán nội bộ Commerce: G0/G1 Olist hiện lấy `purchase_month` từ timestamp naïve theo lịch nguồn, còn `source_timezone_verified=false`. Vì thế tính tương đương lịch với baseline Olist chưa được chứng minh. Trước khi phê duyệt/phát hành so sánh PSI/SMD với G0, cần xác minh timezone nguồn có thẩm quyền; nếu khác, phải tái tạo feature/reference và các kết quả nghiên cứu bị ảnh hưởng theo protocol được duyệt riêng. Xem [audit tương thích lịch nguồn E19](../artifacts/v6/commerce/g0-e19-source-calendar-compatibility-v1/report.md). Follow-up source-calendar gate yêu cầu protocol G0 và feature contract cùng mang attestation `VERIFIED`, timezone nguồn và `purchase_month_timezone` đều là `America/Sao_Paulo`, chính sách `PRESERVE_SOURCE_CALENDAR`, cùng tham chiếu/hash chứng cứ; reference builder, Spark loader và API từ chối thiếu/mismatch. Các artifact G0 hiện hành chưa có attestation nên bị chặn có chủ đích; chưa có căn cứ nâng trạng thái E19. Các tổng hợp tháng Spark/R dùng cohort Commerce này. Floor 500 snapshot A_core theo tháng/`input_kind`, loại fixture mô phỏng, fixed bins, gộp state hiếm dưới tỷ lệ G0 2%, pseudocount 0,5 và cách diễn giải mô tả giữ nguyên v2. Reference v3 phải có source lineage Olist đã duyệt; hồ sơ approval ghim protocol version, timezone, reference ID và SHA-256 baseline. Spark chỉ nhận allowlist từ approval khớp toàn bộ các trường này; run manifest và marker R cùng ghi protocol/timezone. Completion marker ghim SHA-256 manifest và từng output R, được xuất qua rename nguyên tử; R khóa writer theo run; API xác minh hash trên cùng bytes sẽ parse, kiểm tra schema CSV và ẩn bảng nếu thiếu/mismatch. API chỉ phục vụ bảng tháng khi marker khớp E19 v3/`America/Sao_Paulo` và provenance hợp lệ; v1/v2 và kết quả UTC lịch sử không bị ghi đè hay phục vụ như v3. Cài package R `digest` và `filelock` qua `03_r_analysis/install_packages.R`. Hai biến cấu hình provenance mặc định rỗng. PSI/SMD không có traffic-light hoặc ngưỡng phát hành; baseline G0 vẫn là draft. Batch tách coverage/maturity theo `input_kind`; `SIMULATED_INPUT` và review mang `TECHNICAL_FIXTURE` không vào eligible label count. R chuẩn hóa `input_kind` null, rỗng hoặc chỉ có khoảng trắng trong các CSV trung gian thành `UNKNOWN` trên bảng KPI, coverage, drift, score-operation và review-delay; các dòng đó không đủ điều kiện E19. Chưa chạy lại batch, R hoặc nghiệm thu API/UI sau thay đổi. Xem [protocol E19 v3](../artifacts/v6/research/e19-commerce-drift-protocol-v3.md), [protocol v2 lịch sử](../artifacts/v6/research/e19-commerce-drift-protocol-v2.md), [T41 audit](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md), [unknown-provenance output guard](../artifacts/v6/commerce/g0-e19-unknown-provenance-output-guard-v1/report.md), và [Commerce reference lineage follow-up](../artifacts/v6/commerce/g0-e19-reference-lineage-v1/report.md).

Batch chặn identity không xác định: blank `event_id`/`OrderPlaced.order_id` hoặc cùng `event_id` có payload chiếu mâu thuẫn làm run thất bại; chỉ exact projected duplicate mới được gộp. Một order chỉ vào cohort Commerce khi `source_system` nhất quán, snapshot OrderPlaced không xung đột và có thời điểm đặt hợp lệ. `input_kind` thiếu/lạ/mâu thuẫn được giữ ở nhóm `UNKNOWN`, tách khỏi Commerce/SIMULATED và loại khỏi eligible labels/E19; số đơn source/snapshot/timestamp không hợp lệ bị loại được lưu trong manifest và hiển thị trên trang giám sát. Xem [Commerce OrderPlaced identity gate follow-up](../artifacts/v6/commerce/g0-c4-orderplaced-identity-v1/report.md).

Luồng vận hành trực tiếp cũng fail-closed cho `input_kind`: Order snapshot và worker chỉ giữ `COMMERCE_DEMO`/`SIMULATED_INPUT` chính xác, còn thiếu/lạ thành `UNKNOWN`; thống kê giám sát gom provenance theo order và đưa xung đột vào bucket này. API risk chấp nhận `UNKNOWN`, UI gắn nhãn riêng; matured/eligible review và E19 vẫn chỉ cho phép `COMMERCE_DEMO`. Xem [Live input-kind provenance follow-up](../artifacts/v6/commerce/g0-c5-live-input-kind-v1/report.md).

Order worker chuẩn hóa `input_kind` thiếu/lạ trước khi gọi scorer; scorer nhận `UNKNOWN` như một giá trị hợp lệ ở schema request để trả `UNAVAILABLE/UNKNOWN_INPUT_KIND` thay vì lỗi validation hoặc đi vào dự báo. UI diễn giải nguyên nhân này. Xem [Unknown-kind scoring guard follow-up](../artifacts/v6/commerce/g0-c6-unknown-scoring-guard-v1/report.md).

### 7.2.9. Kết quả Commerce hiện có và điều kiện nghiệm thu còn mở

Các số dưới đây được trích từ artifact run đã lưu; `NOT_MEASURED` nghĩa là không có phép đo đủ điều kiện, không phải kết quả bằng 0. Tất cả là sandbox/fixture và không đại diện traffic production.

| Thí nghiệm | Kết quả đã đo | Trạng thái và phần chưa được chứng minh |
|---|---|---|
| **E16 — luồng Commerce** | Commerce MVP checklist ghi 13/13 chức năng trong phạm vi đã chốt là `VERIFIED`. T42 có một luồng checkout→payment→Staff assignment→ship→deliver→review; `error_count=0`, quote/order khớp, payment `SUCCEEDED`, review có mặt, tồn kho 1→0, correlation/event/audit khớp. T33 có 10/10 check PASS cho HMAC, amount conflict, callback, replay idempotent và review retry. | `PASS_WITHIN_MVP_FIXTURE`. T42 dùng một SKU/một đơn vị trên một stack cô lập; không đo tải, PSP live hay toàn bộ cancel/refund/retry. Xem [MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json), [T33](../artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json). |
| **E17 — inference kỹ thuật** | E17 run tạo 10 đơn checkout và lưu/đọc lại assessment 10/10; SHAP 10/10 với 8 contribution, additivity error lớn nhất `1,6e-6`, một model/bundle. T43 bổ sung 8/8 check PASS cho checkout hai dòng/hai seller, OrderPlaced scoring, Admin list/detail, Staff scope/redaction và monitoring. T36/T37 có fail-open và feature-parity fixture riêng. | `PASS_TECHNICAL_FIXTURE` cho success path và các ca T43; E17/release acceptance vẫn `PARTIAL_V6` vì bundle `DEVELOPMENT_ONLY`/`TECHNICAL_FIXTURE`, chưa có bundle `EVALUATED_V6`, và timeout/retry exhaustion/duplicate-event/OOD không được bao phủ đầy đủ. Không kết luận chất lượng dự báo. Ghi chú E17 về E16/T42 chưa xác minh là trạng thái tại thời điểm run; đã được supersede trong phạm vi T42 bởi acceptance hiện hành. Xem [E17](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json), [T36](../artifacts/v6/commerce/g0-t36-fail-open-v1/report.md), [T37](../artifacts/v6/commerce/g0-t37-feature-parity-v1/report.md). |
| **E18 — tương thích feature/domain** | Fixture E18 so 10/10 snapshot hoàn chỉnh với 14.096 hàng train G0 H60; không có post-order field trong payload scoring; vector 35 chiều hữu hạn; 10/10 ZIP-prefix chưa thấy được map vào `other`. T43 kiểm tra một order hai dòng/hai seller và đối soát `item_count=2`, `seller_count=2`. | `PARTIAL_V6`. Mẫu vẫn chỉ 10 đơn đồng nhất `SIMULATED_INPUT`, một state/ZIP; T43 không xác nhận quantity 2+1 hoặc phân phối rộng. Không tính PSI/SMD; không có traffic Việt Nam/traffic thật; `est_days` chỉ là sensitivity. Xem [E18](../artifacts/v6/research/e18-lite-commerce-fixture-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json). |
| **E19 — chất lượng/monitoring online** | T43 ghi 0 đơn matured và 0 review label đủ điều kiện trong fixture; trạng thái online quality là `NOT_EVALUABLE_YET`. Protocol cohort tháng dùng `America/Sao_Paulo`; các guard provenance/calendar fail-closed đã được đặc tả và audit. | `NOT_EVALUABLE_YET`; không có AP/Brier/Recall@K hoặc PSI/SMD được tính từ traffic eligible. Snapshot Olist cố định không tạo cohort đơn mới trưởng thành H=60; source timezone Olist vẫn `BLOCKED_REFERENCE`/chưa attested nên chưa so sánh drift calendar với baseline. Xem [T41](../artifacts/v6/commerce/g0-t41-v3-reference-readiness-v1/report.md), [timezone protocol E19](../artifacts/v6/commerce/g0-e19-cohort-month-timezone-v3/report.md), [E19 calendar gate](../artifacts/v6/commerce/g0-e19-calendar-compatibility-gate-v1/report.md). |

Khi tạo run mới, ghi `run_id`, commit, environment, model/bundle hash, fixture size, error count và mẫu số theo từng điều kiện. Không dùng latency một luồng demo làm benchmark; không diễn giải điểm từ fixture thành dự báo chính xác; không đổi `NOT_MEASURED` hoặc `NOT_EVALUABLE_YET` thành 0. E18 cần mẫu rộng hơn và miền đầu vào được phê duyệt trước khi tính PSI/SMD. E19 chỉ có thể tính chất lượng sau khi có cohort thật đủ H và review hợp lệ, cùng protocol/reference tương thích.

## 7.3. Đối soát dữ liệu gốc và các số liệu sơ bộ

### 7.3.1. Đã đối soát từ CSV và Parquet (SOURCE_AUDIT)

| Hạng mục | Kết quả | Mẫu số hoặc quy tắc |
|---|---:|---|
| Đơn duy nhất trong CSV | 99.441 | Theo `order_id` trong orders. |
| Đơn `delivered` | 96.478 | Theo trạng thái cuối trong orders. |
| Đã giao và có ít nhất một dòng review 1–5 sao | 95.832 | Chưa áp toàn bộ quy tắc đủ mẫu V6. |
| Có review 1–5 sao và có giờ giao | 95.824 | Trong 95.832 đơn trên, 8 đơn thiếu giờ giao. |
| Đơn đã giao có nhiều dòng review có điểm hợp lệ | 525 | Trong nhóm đã giao, mỗi dòng có điểm thuộc 1–5. |
| Số đơn đổi `M1` khi chuyển từ câu trả lời cuối sang đầu | 86 | So nhãn low/non-low trên 95.832 đơn đã giao có review. |
| Giờ giao trước ngày gửi khảo sát đầu tiên | 87.543 | Trong 95.824 đơn có review và giờ giao, theo thứ tự timestamp nguồn. |
| Giờ giao trước giờ khách trả lời đầu tiên | 91.056 | Cùng mẫu số 95.824. So sánh hai timestamp, trước khi áp đầy đủ điều kiện `S_B`. |
| Nhãn đầu tiên chưa xuất hiện tại cutoff hiện tại | 2.857 | Trong 89.502 đơn đã giao, có review và mua trước 01/08/2018. Tính phản hồi đầu tiên từ cutoff trở đi. |
| Đối soát số mặt hàng, giá và phí ship | 0 sai lệch trên 96.478 đơn Raw | So Parquet Raw với aggregate CSV items cùng đơn, dung sai tiền 0,005 BRL. |
| Đối soát nhãn Raw/Clean hiện tại | 0 chênh trên 95.824 đơn chung có nhãn | So hai Parquet theo `order_id`, dùng nhãn hiện tại. |

Cách đối soát CSV trong bảng dùng orders ghép reviews theo `order_id`, lọc điểm 1–5, nhóm theo đơn và lấy min ngày gửi hoặc min/max giờ trả lời cho từng phép đo. Khi so nhãn, tie-break theo `review_id` tương ứng với thứ tự sắp xếp của nhánh đang đo. Số liệu này mô tả tác động của việc đổi cột thời gian. Số mẫu `S_A` và `S_B` cuối cùng phải chạy đầy đủ §2.4 và §5.2. Tỷ lệ dương cũ khoảng 12,81% trên 95.824 đơn và quy mô `M0` cũ 87.908 là `PRELIMINARY_FROM_ORIGINAL`.

### 7.3.2. Giao trễ và review thấp (PRELIMINARY_FROM_ORIGINAL)

| Nhóm | Số đơn sơ bộ | Điểm trung bình sơ bộ | Tỷ lệ 1–2 sao sơ bộ |
|---|---:|---:|---:|
| Đúng hạn/sớm | 89.443 | 4,29 | 9,3% |
| Trễ hạn | 6.381 | 2,27 | 62,4% |
| Trễ 1–3 ngày | 1.852 | 3,29 | 32,1% |
| Trễ 4–7 ngày | 1.748 | 2,10 | 67,7% |
| Trễ 8–14 ngày | 1.446 | 1,67 | 80,2% |
| Trễ hơn 14 ngày | 1.335 | 1,72 | 78,4% |

**Cách dùng đúng:** Các quan sát cho thấy mối **liên hệ** mạnh giữa giao hàng trễ và đánh giá thấp, không chứng minh quan hệ nhân quả. Hơn nữa, `delay_days` không được đưa vào mốc A.

### 7.3.3. Seller count và địa lý (PRELIMINARY_FROM_ORIGINAL)

- Sơ bộ trong đề cương gốc: 1 seller có 94.563 đơn với low-rating 12,3%; ≥2 seller có 1.261 đơn với low-rating 47,2%.
- Khoảng cách tính được ở khoảng 99,5% đơn, trung vị khoảng 435 km (đề cương gốc). Các con số phụ thuộc quy tắc ZIP và cần tái xác minh.
- Không dùng các tỷ lệ sơ bộ để đặt threshold model hoặc chọn feature trên test một cách hậu nghiệm.

### 7.3.4. Chất lượng dữ liệu (PRELIMINARY_FROM_ORIGINAL)

- 261.831 dòng tọa độ trùng hoàn toàn, 31 điểm ngoài phạm vi địa lý đã xét (cần kiểm tra logic xác định Brazil).
- 814 `review_id` trùng/được dùng nhiều nơi và 547 đơn có nhiều review (mô tả gốc, cần tái đếm với định nghĩa chính xác).
- 1.359 đơn có carrier timestamp trước approval; 610 sản phẩm thiếu category; 249 đơn lệch payment theo tiêu chí gốc.
- Khi tái chạy V6, ghi quy tắc, mẫu số và mã đơn mẫu dùng đối soát để giải thích chênh lệch với số liệu cũ.

## 7.4. Kết quả hồi cứu đã đo và điều kiện để nghiệm thu V6

Các artifact E1–E15 hiện có chứa kết quả **hồi cứu**; chúng không phải kết quả `MEASURED_V6`. Owner review đã chốt một số giả định để ghi nhận phân tích hồi cứu, nhưng protocol chính thức vẫn `draft` và test vẫn `partially_exposed`. Vì vậy mọi metric dưới đây mang nhãn `MEASURED_RETROSPECTIVE`, không được dùng để tuyên bố preregistration, kiểm định độc lập hay hiệu quả dự báo trên đơn Commerce mới.

### 7.4.1. E1 — A_core, H=60, temporal test hồi cứu

Trong 25.844 candidate, 13.868 đơn matured tại H=60 và 13.558 đơn có nhãn trong `S_A`; có 1.377 positive (`Y_main`, 1–2 sao), prevalence 10,16%. Top 5% tương ứng 678 vị trí. Brier trong bảng là sau calibration Platt; Recall/Precision@5% lấy từ ranking trên đúng cohort có nhãn.

| Mô hình | AP | ROC-AUC | Recall@5% | Precision@5% | Brier calibrated |
|---|---:|---:|---:|---:|---:|
| Constant prevalence | 0,1016 | 0,5000 | 0,0530 | 0,1077 | 0,0913 |
| Logistic Regression | 0,1725 | 0,5851 | 0,1307 | 0,2655 | 0,0953 |
| Random Forest | **0,1826** | **0,5939** | **0,1409** | **0,2861** | 0,0945 |
| Spark GBT | 0,1715 | 0,5867 | 0,1409 | 0,2861 | 0,0935 |
| XGBoost | 0,1804 | 0,5878 | 0,1358 | 0,2758 | 0,0934 |

Random Forest có AP lớn nhất trong lần chạy này. Paired customer/review-cluster bootstrap 1.000 lượt cho XGBoost trừ Logistic: ΔAP = +0,0079, CI 95% [−0,0029; +0,0183]; ΔRecall@5% = +0,0051, CI 95% [−0,0073; +0,0206]. Cả hai khoảng đều chứa 0. Đây là bất định lấy mẫu có điều kiện trên các model đã fit; không khắc phục việc test đã partially exposed. Baseline hằng có Brier thấp nhất, nên AP và calibration phải được đọc cùng nhau.

Nguồn: [E1/E7 report](../artifacts/v6/research/e1-retrospective-h60-v1/report.md), [metrics](../artifacts/v6/research/e1-retrospective-h60-v1/results/test_metrics.csv), [top-K](../artifacts/v6/research/e1-retrospective-h60-v1/results/top_k.csv), [paired bootstrap](../artifacts/v6/research/e1-retrospective-h60-v1/results/paired_cluster_bootstrap.csv).

### 7.4.2. E2 — độ nhạy Raw/R1/R1+R2 trên cùng test

Cả ba nhánh có cùng 13.558 đơn và 1.377 positive. Raw và R1 cho cùng điểm số; R1 tác động 0 giá trị test trong cohort này. So với R1, nhánh R1+R2 thay đổi AP không phân biệt được với 0 theo CI; F1 thấp giảm nhẹ còn Brier giảm (thấp hơn là tốt hơn).

| Nhánh | AP low | F1 low | Brier |
|---|---:|---:|---:|
| Raw | 0,1817 | 0,2307 | 0,0946 |
| R1 | 0,1817 | 0,2307 | 0,0946 |
| R1+R2 | 0,1804 | 0,2196 | 0,0934 |

Δ(R1+R2 − R1): AP −0,00135 (CI 95% [−0,00476; +0,00213]); F1 −0,01118 (CI [−0,02347; −0,00020]); Brier −0,00125 (CI [−0,00149; −0,00101]). Bootstrap dùng 13.418 cụm khách hàng/review, 1.000 lượt. CI không bao gồm biến thiên do fit lại model và chưa điều chỉnh nhiều so sánh. Xem [E2 report](../artifacts/v6/research/e2-retrospective-h60-v1/report.md) và [paired deltas](../artifacts/v6/research/e2-retrospective-h60-v1/paired_deltas_cluster_bootstrap.csv).

### 7.4.3. E5 — temporal và random split là hai mô tả khác quần thể

| Model | n temporal / AP temporal | n random / AP random |
|---|---:|---:|
| Constant prevalence | 13.558 / 0,1016 | 16.754 / 0,1335 |
| Logistic Regression | 13.558 / 0,1725 | 16.754 / 0,2236 |
| Random Forest | 13.558 / 0,1826 | 16.754 / 0,2429 |
| Spark GBT | 13.558 / 0,1715 | 16.754 / 0,2555 |
| XGBoost | 13.558 / 0,1804 | 16.754 / 0,2517 |

Tỷ lệ positive là 10,16% temporal và 13,35% random. Có 70,39% đơn `S_A` temporal test nằm trong random train; do cohort, prevalence, giai đoạn train và membership khác nhau, chênh AP chỉ có tính mô tả, không kết luận temporal decay hay khả năng tổng quát hóa. Báo cáo và [biểu đồ theo tháng](../artifacts/v6/research/e5-retrospective-h60-v2/monthly_temporal_metrics.svg) ghi rõ giới hạn này; xem thêm [overlap](../artifacts/v6/research/e5-retrospective-h60-v2/temporal_random_split_overlap.csv).

### 7.4.4. E14 — A_core và A_extended

Trên cùng 13.558 đơn (1.377 positive), A_extended có AP 0,1864 so với 0,1804 của A_core; ΔAP = +0,00605, CI cụm 95% [−0,00216; +0,01520]. Recall@5% lần lượt 0,1496 và 0,1358. Vì CI của ΔAP chứa 0 và A_extended dựa trên snapshot chứ không chứng minh được khả dụng tại thời điểm checkout, không kết luận đây là cải thiện đã xác nhận cho production.

| Variant | AP | Recall@5% | Brier calibrated |
|---|---:|---:|---:|
| A_core | 0,1804 | 0,1358 | 0,0934 |
| A_extended | 0,1864 | 0,1496 | 0,0926 |

ETA sensitivity: A_core+ETA AP 0,1812; A_extended+ETA AP 0,1765. ΔAP A_extended−A_core có CI trên; xem [E14 report](../artifacts/v6/research/e14-retrospective-h60-v1/report.md) và [paired bootstrap](../artifacts/v6/research/e14-retrospective-h60-v1/paired_cluster_bootstrap.csv).

### 7.4.5. E15 — H và quy tắc nhãn

| H | Matured từ 25.844 candidate | Có nhãn | Positive | AP XGBoost dùng score H60 |
|---:|---:|---:|---:|---:|
| 30 ngày | 20.259 | 19.139 | 1.831 | 0,1643 |
| 60 ngày | 13.868 | 13.558 | 1.377 | 0,1804 |
| 90 ngày | 7.616 | 7.448 | 803 | 0,1877 |

Metric theo H là sensitivity trên cohort thay đổi, dùng cùng score model H60; không so như các lần fit/kiểm định riêng. Trong cohort test H60 cố định, 2/13.558 nhãn đổi giữa review đầu và cuối; ΔAP cuối−đầu = −0,0008 (CI ghép cụm 95% [−0,0026; 0,0000]). Xem [E15 report](../artifacts/v6/research/e15-horizon-audit-h60-v1/report.md), [horizon metrics](../artifacts/v6/research/e15-horizon-audit-h60-v1/test_horizons.csv) và [label policy comparison](../artifacts/v6/research/e15-horizon-audit-h60-v1/label_policy_comparison.csv).

### 7.4.6. Trạng thái metric và blocker cho kết luận cuối

- E1/E2/E5/E7/E8/E9/E14/E15 có số liệu hoặc audit hồi cứu; E3/E4/E11 có kết quả retrospective/development-only như đã ghi tại §7.2. Chúng không được đổi nhãn thành `MEASURED_V6`.
- Chưa có protocol lock trước khi xem test; test history `partially_exposed`. Các phê duyệt owner về cutoff proxy và cách giữ calendar timestamp naive chỉ cho phép ghi báo cáo hồi cứu, không làm dữ liệu trở thành độc lập.
- E1 P1 ghép cặp A_core/B_core trên `S_B` chưa có kết quả; không điền giả bằng `TBD` như thể đã chạy. Ghi `NOT_RUN` đến khi có artifact.
- E19 online `NOT_EVALUABLE_YET` vì Olist là snapshot cố định và đơn Commerce hiện chưa đủ H=60 cùng review hợp lệ. T41 vẫn `BLOCKED_REFERENCE`; không suy ra AP/Brier online từ fixture.
- Tiêu chí trong §7.6 là checklist nghiệm thu mục tiêu; việc ghi ra tiêu chí không có nghĩa các gate research độc lập hoặc production đã PASS.

### 7.4.7. Cách điền kết quả và điều kiện chấp nhận hàng metric


- Mỗi hàng chứa `run_id`, `model_id`, `protocol_manifest_sha256`, `scenario`, `data_version`, `H_primary`, `split_version`, `t_observation_end`, `test_independence_status`, `n_test_all`, `n_test_matured`, `n_test_labeled`, `n_test_positive`, `AP_low`, CI, `Recall@5%`, `Precision@5%`, ROC-AUC, Brier và đường dẫn per-order prediction.
- Không chép AP 0,203948 của run `xgb_clean_m0_scena_temporal_s42` sang cột V6; đó là **LEGACY_RUN** với nhãn M0, không đúng estimand mới.
- Không điền `0` cho một phép đo chưa tính; dùng `TBD`/`null` và `status=NOT_RUN` hoặc `METRIC_UNDEFINED` khi thiếu lớp.
- Khi test `exposed/unknown`, ghi nhãn **retrospective** ngay cạnh headline AP/CI. Không dùng p-value/CI để tuyên bố XGBoost xác nhận vượt baseline độc lập.
- Để đánh giá bài toán low rating thay vì chỉ Accuracy: báo `AP/prevalence` theo nghĩa **tỷ số mô tả so với prevalence baseline**, nhưng không coi đây là hiệu quả can thiệp; đưa cả `n_labeled/n_all` vào bảng.

### 7.4.8. Bảng nghiệm thu hệ thống (tách khỏi kết quả học máy)

| Nhóm nghiệm thu | Điều kiện PASS | Trạng thái hiện tại |
|---|---|---|
| MongoDB raw & indexing | T01/T02, schema validator, số bản ghi, khóa danh mục, truy vấn mẫu & explain | `PASS_V6` local deployment; 9 CSV đã đối soát, 5 raw collections strict JSON Schema (1.154.665/1.154.665 khớp); `product_id`/`seller_id` không thiếu/trùng và đã có unique index; insert lỗi bị chặn code 121/11000. Ba pipeline read-only M1–M3 có aggregate output và `executionStats` đóng gói để demo ([T01](../artifacts/v6/research/g0-t01-mongo-raw-v1/report.md), [T02](../artifacts/v6/research/g0-t02-catalog-keys-v1/report.md), [Mongo demo](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md), [hướng dẫn](../docs/mongodb_demo.md)). |
| API Mongo read-only | T14: detail/scoring dùng principal không có quyền ghi | `PASS_V6` trên local deployment; cả Olist API và Commerce Analytics API dùng principal Mongo role `read`; HTTP health xác nhận quyền, insert sentinel bị từ chối code 13 ([T14 report](../artifacts/v6/research/g2-t14-readonly-mongo-v1/report.md)) |
| PySpark ETL & JOIN | T03/T25, Q1–Q7 có đầu ra đối soát | `PASS_IMPLEMENTATION_SCOPE` cho active snapshot: MongoDB→Spark Q1–Q7 khớp pandas, JOIN giữ 99.441 order và tổng item/freight/payment được bảo toàn; T25 vẫn là fixture riêng cho null/empty/duplicate child keys ([Q1–Q7 direct run](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [T25](../artifacts/v6/research/g0-t25-child-arrays-v1/report.md)). |
| R statistics | E8, sessionInfo, effect size và CI theo cohort V6 | `MEASURED_RETROSPECTIVE`; E8, test `partially_exposed`, formal protocol `draft` |
| XGBoost & baseline | E1/E2/E5/E7/E14, metric thật, prediction per-order | `PARTIAL_V6`; E1/E2/E5/E7/E14 đã đo hồi cứu; E5 có đủ 5 model nhưng test `partially_exposed` và formal protocol `draft` |
| Horizon & nhãn | E15 audit lựa chọn H trên development, first/last và test-exposure sensitivity | `MEASURED_RETROSPECTIVE`; H=60 khớp rule G1, phần sensitivity hồi cứu; test `partially_exposed`, formal protocol `draft` |
| Model lineage | T11/T12/T21 có log parity và đúng hash | `PARTIAL_V6`; W3 regression 14/14 pass; HTTP + Mongo technical fixture xác nhận persisted pair, mismatch recompute và `data_version` metadata trên G1 `DEVELOPMENT_ONLY`. Browser smoke đã xác nhận Researcher mở detail bằng reference giả danh; parity T11/T12/T21 trên bundle release vẫn chưa có ([implementation](../artifacts/v6/research/g2-w3-lineage-implementation-v1/report.md), [G1 fixture](../artifacts/v6/research/g2-w3-g1-http-v1/report.md), [browser smoke](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md)) |
| Model release gate | T28: protocol, artifact hash và log T11/T12/T21/T22 phải đạt trước khi nhận bundle | `PARTIAL_V6`; Commerce loader fail-closed trên protocol chưa khóa, gate thiếu/FAIL, path traversal và protocol/release/artifact/evidence hash sai; regression synthetic 11/11 pass. Chưa có bundle `EVALUATED_V6` để xác nhận release manifest thật ([T28 report](../artifacts/v6/research/g2-release-gate-v1/report.md)) |
| Risk ranking | T22: sort đúng trên ít nhất hai trang | `PASS_TECHNICAL_FIXTURE`; HTTP fixture 4 trang xác nhận sort, tie, null/sai lineage cuối, filter/cursor và mẫu số; unit regression cursor 2/2 pass ([fixture report](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md), [test](../api/tests/test_risk_cursor.py)). Browser xác nhận thứ tự `risk_score` qua bốn trang đầu trên `LEGACY_RUN`; bundle release chưa được kiểm tra ([acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md)). |
| Prototype W1–W4 | Demo nguồn V6, ghi mẫu số và bundle | `PARTIAL_V6`; W1–W4 đã có browser evidence riêng: overview KPI/provenance, explorer/pagination, pseudonymous detail, E1/E8 panel; W2 risk-sort trên bốn trang đầu với `LEGACY_RUN`. W4 có timestamp từ artifact V5/V6 và hiển thị prevalence fallback có dấu †. Release bundle parity vẫn mở. Bundle `DEVELOPMENT_ONLY`, protocol `draft`, test `partially_exposed`. Xem [W1/W4 browser acceptance](../artifacts/v6/research/g2-w1-w4-browser-acceptance-20261218-v1/report.md), [W2/W3 browser smoke](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md), [W2 risk-sort acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md), [W1 API report](../artifacts/v6/research/g2-w1-kpi-provenance-v1/report.md), [W4 report](../artifacts/v6/research/g2-w4-research-panel-v1/report.md). |
| E10-lite | Cùng task, output parity và thời gian đo | `MEASURED_V6_DEVELOPMENT`; Spark/pandas parity 0 sai lệch, 3 lần đo/engine; local `local[2]`, không có Mongo connector |

### Benchmark dữ liệu E10/E12 và gói demo Big Data

E10 và E12 dùng cùng source/repair/feature lineage đã duyệt, nhưng trả lời hai tác vụ khác nhau; không xếp hạng engine bằng cách so trực tiếp số ms giữa hai thí nghiệm.

| Thí nghiệm | Quy mô | Thời gian (ms) | Số lần và thống kê | Parity / cấu hình |
|---|---:|---|---|---|
| E10 Spark DF / pandas | ×1 · 99.441 dòng | 180,795 / 32,803 | 3 lượt đo sau 1 warm-up; median | parity tuyệt đối, Spark `local[*]`, shuffle 8; host Darwin arm64, 12 CPU logic, 24 GiB RAM vật lý |
| E10 Spark DF / pandas | ×2 · 198.882 dòng | 201,298 / 43,664 | 3 lượt đo; median | parity tuyệt đối; bản sao tải tổng hợp |
| E10 Spark DF / pandas | ×5 · 497.205 dòng | 222,547 / 67,246 | 3 lượt đo; median | parity tuyệt đối; bản sao tải tổng hợp |
| E10 Spark DF / pandas | ×10 · 994.410 dòng | 188,632 / 92,219 | 3 lượt đo; median | parity tuyệt đối; bản sao tải tổng hợp |
| E12 MR-Py / MR-MP / MR-RDD / Spark DF | ×1, ×2, ×5; workers 1/2/4 | Theo job J1–J4, engine, worker và scale trong CSV | 360 timing rows; 120 median cells, mỗi cell 3 lượt | parity mỗi lượt tại ×1; Spark input/RDD partitions cố định 256; 12 CPU logic, 24 GiB RAM; một host |

E10 đo cùng phép tổng hợp tháng × bang giữa Spark và pandas; tất cả scale có parity số nguyên chính xác. Runtime metadata ghi Spark `local[*]` trên máy Darwin arm64; một mô tả cũ `local[2]`/Docker đã được sửa, không thay đổi timing. E12 đo J1–J4 trên bốn engine; parity ở ×1 đạt trong cả ba lượt, sai số nguyên tối đa 0 và sai số float tối đa `2,15e-9` dưới tolerance `1e-8`. E12 ×2/×5 chỉ đo thời gian trên bản sao tải tổng hợp; không suy diễn ý nghĩa thống kê. E10/E12 là local one-host, các bản sao ×2 trở lên không phải quan sát độc lập và không chứng minh scale-out.

CSV chuẩn hóa 128 hàng cùng với acceptance/manifest tại [benchmark comparison](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md) / [CSV](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/benchmark_comparison.csv). Mỗi workload chỉ so sánh engine trong cùng thí nghiệm/cell; không so trực tiếp thời gian E10 với E12 vì hai tác vụ khác nhau. MongoDB chỉ đọc. Ba query MongoDB có command, output/explain tại [Mongo demo guide](../docs/mongodb_demo.md); ví dụ dữ liệu lỗi raw→repair→clean tại [repair examples](../artifacts/v6/research/repair-examples-20261219-v5/report.md) và CSV. Q1/Q4/Q7 cùng lệnh chạy và output mẫu tại [Spark demo guide](../docs/spark_demo_commands.md); run trực tiếp Q1–Q7 khớp pandas 7/7, 18/18 acceptance checks.

**Không suy ra trạng thái PASS từ việc code hoặc tài liệu có đề cập chức năng.**

### 7.4.9. Bằng chứng Commerce — tách khỏi metric ML

Phạm vi từng chức năng cho mục tiêu Commerce MVP kỹ thuật ngày 17/12/2026, gồm đối chiếu source và điều kiện nghiệm thu còn mở, được chốt riêng tại [đặc tả Commerce MVP](Commerce_MVP_V6_Chot_2026-12-17.md).

Đọc bảng theo từng cấp phạm vi: checklist 13/13 và các run T33/T42/T43 xác nhận những luồng MVP/fixture đã chạy; crosswalk Chương 2 v10 xác nhận 18/18 gate triển khai/dữ liệu của chương đó. Các kết quả này không tự động đóng toàn bộ T39/T40, không thay thế kiểm tra security/production, release parity hay chất lượng dự báo. Khi một audit source/runtime cũ nói `NOT_VERIFIED`, chỉ coi nó được supersede nếu artifact mới kiểm đúng cùng điều kiện; nếu khác scope, giữ cả hai giới hạn.

| Hạng mục | Đơn vị đo/điều kiện nghiệm thu | Trạng thái hiện tại |
|---|---|---|
| Customer→checkout→order | T29–T32 + Order persisted | `VERIFIED trong phạm vi Commerce MVP` theo checklist 13/13 và browser acceptance; T42 isolated sandbox E2E đối soát quote/order/payment/inventory. Không mở rộng thành test tải hay bảo đảm production. Xem [Commerce MVP acceptance](Commerce_MVP_V6_Chot_2026-12-17.md) và [T42 report](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json). |
| Sandbox payment & webhook | T33 + duplicate/replay/failure | `VERIFIED trong phạm vi sandbox MVP`; T33 isolated replay acceptance 10/10 xác nhận HMAC, amount, callback thành công, idempotent replay và payload conflict. Không dùng PSP live; xem [T33 report](../artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json). |
| Fulfillment→review | T34–T35, đúng timestamp và ownership | `VERIFIED trong luồng MVP đã nghiệm thu`; browser và T42 xác nhận Staff ship/deliver, owner review sau giao và event/audit reconciliation. Các nhánh lifecycle rộng như cancel/refund/retry vẫn `PARTIAL_V6`, không được gộp vào PASS này. Xem [T34](../artifacts/v6/commerce/g0-t34-order-state-v1/report.md), [T35](../artifacts/v6/commerce/g0-t35-review-eligibility-v1/report.md) và [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json). |
| Website full E2E | T42 + event/DB reconciliation | `PASS cho isolated sandbox E2E`; run T42 hiện hành có `error_count=0` và đối soát checkout→payment→assignment→ship→deliver→review, inventory, audit/event/correlation. Run dùng fixture 1 SKU/1 unit trên một stack cô lập; không phải load, production hoặc live-payment acceptance. [T42 report](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json). |
| AI integration | T36–T37/T43; fail-open, feature vector, assessment persistence | `ONLINE_INFERENCE_TECHNICAL_PASS` trong phạm vi fixture/fail-open đã chốt; T43 có 8/8 checks cho hai dòng/hai seller, scoring và Admin/Staff scope, T36/T37 có fixture riêng. Chưa có bundle `EVALUATED_V6`; T43 dùng `DEVELOPMENT_ONLY`/`TECHNICAL_FIXTURE`, không chứng minh quality trên đơn thật hoặc mọi failure mode. [T36](../artifacts/v6/commerce/g0-t36-fail-open-v1/report.md), [T37](../artifacts/v6/commerce/g0-t37-feature-parity-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json), [E17 fixture](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md). |
| Admin risk view | T38; Commerce-only queue, safe ranking and role checks | `VERIFIED trong phạm vi chức năng 10 của Commerce MVP`; browser/T38/T43 xác nhận queue/filter/detail/ranking, role denial và Staff summary trên fixture. Đây không phải đánh giá chất lượng dự báo. Các kiểm thử/rủi ro ngoài checklist vẫn được giữ riêng tại [Commerce MVP](Commerce_MVP_V6_Chot_2026-12-17.md) và [T38 audit](../artifacts/v6/commerce/g0-t38-risk-isolation-v1/report.md). |
| Research–Commerce data isolation | T39; no live Commerce orders in Olist cohorts/tests and no post-purchase outcomes at checkout | `PARTIAL_V6`; Spark research extraction allowlists Olist `orders`/`clean_orders`; split building rejects Commerce source labels and explicit non-Olist provenance, including companion data; G0 source-hash tampering is rejected. E18 and checkout API regressions reject post-purchase/payment/delivery outcomes, and a bundle containing `review_score` is unavailable. Compose/user-role source checks and focused synthetic tests pass; runtime DB/cohort reconciliation remains `NOT_VERIFIED` ([T39 audit](../artifacts/v6/commerce/g0-t39-research-commerce-isolation-v1/report.md)). |
| PII/security and audit | T40; no card/CVV, RBAC and tenant/customer isolation | `PARTIAL_V6`; sandbox/payment schemas reject card/CVV, webhook HMAC/replay and minimal rejection audit are covered by focused regressions, request-log canaries show no PII/token/body/query leakage, and admin transition audit is transactional. Mongo bootstrap assigns collection-scoped service roles that omit update/delete on order/payment audit and webhook event collections; Customer identity-role audit is readable through `audit.read` with only `find`/`insert` collection actions (no update/remove). Commerce Mongo bootstrap now replaces existing service-user role assignments on each `mongo-init`, including the analytics outbox reader; the Olist configurator resets existing analytics/source-review users to their declared roles. This is source-only evidence; effective grants remain unverified. Legacy seeded API auth is limited to development/test and requires explicit opt-in plus configured secrets. Live Mongo authorization, Compose auth/session and customer ownership smoke remain `NOT_VERIFIED` ([T40 audit](../artifacts/v6/commerce/g0-t40-security-audit-v1/report.md), [T29 RBAC follow-up](../artifacts/v6/commerce/g0-t29-rbac-role-lifecycle-v1/report.md), [Role audit read follow-up](../artifacts/v6/commerce/g0-role-audit-read-v1/report.md), [Mongo principal role reconciliation](../artifacts/v6/commerce/g0-t40-mongo-principal-rbac-v1/report.md)). |
| RBAC matrix completeness | §5.9.1.1–5.9.1.2, T29/T38/T40 | `PARTIAL_V6` after identity-role lifecycle, Research API guards, Staff assignment, and Admin catalog/inventory source changes: Commerce identity normalizes multi-role accounts, grants/revokes `STAFF`/`RESEARCHER` only with `identity.roles.manage`, rejects self-change, audits changes transactionally and revokes the subject's sessions; Admin does not receive research permissions unless assigned `RESEARCHER`. The Admin customer list displays current roles before grant/revoke and disables role changes when the identity account is missing ([role visibility follow-up](../artifacts/v6/commerce/g0-t29-admin-role-visibility-v1/report.md)). Analytics API resolves Commerce sessions through the internal identity endpoint and fails closed on identity errors; research reads require `research.read`, `/predict` requires `research.run`, and Commerce batch/system diagnostics use Admin permissions. Order Service supports one active Staff assignment per order, Admin assign/revoke with active-role validation and append-only audit, server-filtered Staff list/detail/risk summary, and atomic assignment checks on ship/deliver; Staff responses omit customer ID, prices, payment, history, risk score and SHAP. Staff address snapshots now support recipient name/phone/instructions; older orders may have those fields absent. Catalog Admin list requires `catalog.manage` and `inventory.manage`; product create/rename and seller-offer price/visibility changes use `catalog.manage`, with `inventory.manage` also required to create initial stock. Offer edits check and bump `price_version`. Inventory adjustments require expected stock and a reason, reject reduction below reserved units, and append audit records readable with `audit.read`. Catalog Mongo privileges are collection-scoped in source; audit records allow find/insert and deny update/remove. Product/inventory runtime and Mongo grant verification remain outstanding. The raw Olist loader now records a run-scoped manifest candidate after CSV snapshot/hash and output-count checks; the registry remains `BUILDING`/`RAW_READY` with approval `PENDING_REVIEW`. The repair implementation claims the same writer lock, validates raw run/version membership, stamps clean outputs and repair log, and can advance the registry to `BUILDING`/`REPAIRED`; source execution remains unverified; the API now gates Olist source reads on an approved, unlocked registry and filters current lineage. Olist orders, KPI/time-series, geo, sellers, repair-log, and explain reads now require an approved manifest/feature lineage before cache access; Spark SQL aggregates without lineage fail closed. Source-manifest review API/UI and a scoped Mongo principal are now present in source; runtime Mongo privilege verification remains open. One shared Olist research namespace is now enforced for `RESEARCHER`; per-account/protocol grants are out of scope for the MVP. Field allowlists and browser/runtime acceptance remain tracked separately. Order→Payment/Catalog, Order→Analytics risk, and Order/Catalog/Analytics→Customer session now use short-lived issuer/audience/scope tokens; checkout-address claims bind both customer and address IDs, staff eligibility claims bind account_id to path, customer.session.resolve tokens bind the forwarded session credential hash, Payment claims bind order_id to path and payment.intent.write binds the body digest; reservation claims bind order_id to path/body and reservation-create also binds the canonical item digest, catalog offer reads bind the sorted SKU-list digest, risk.score.run binds the exact request-body digest, and unregistered service calls fail closed. Pair-secret rotation revokes outstanding tokens, but individual jti denylisting and service-token runtime acceptance remain unverified; Mongo privilege runtime checks for Order/Payment also remain outstanding. Customer retains a collection-scoped role with append-only identity-role audit policy, not yet runtime-verified. Full T29/T40 acceptance remains `NOT_VERIFIED`; see [Staff assignment follow-up](../artifacts/v6/commerce/g0-t29-staff-assignment-rbac-v1/report.md), [Staff workspace](../artifacts/v6/commerce/g0-t29-staff-workspace-v1/report.md), [Research API guard follow-up](../artifacts/v6/commerce/g0-t29-research-api-rbac-v1/report.md), [RBAC role lifecycle follow-up](../artifacts/v6/commerce/g0-t29-rbac-role-lifecycle-v1/report.md), [Admin inventory follow-up](../artifacts/v6/commerce/g0-t30-admin-inventory-rbac-v1/report.md), [T29](../artifacts/v6/commerce/g0-t29-auth-rbac-v1/report.md), [T38](../artifacts/v6/commerce/g0-t38-risk-isolation-v1/report.md), and [T40](../artifacts/v6/commerce/g0-t40-security-audit-v1/report.md). |
| Compatibility Olist→Commerce | E18 coverage/OOD/feature mapping | `PARTIAL_V6`; descriptive E18 fixture has 10 one-line orders vs 14,096 G0 H60 train `S_A` rows. A separate T43 runtime fixture passes a two-line/two-seller order with `item_count=2`, `seller_count=2`; quantity 2+1 reconciliation is not recorded. No PSI/SMD or real-traffic conclusion ([E18-lite](../artifacts/v6/research/e18-lite-commerce-fixture-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json)) |
| Commerce monitoring | T41; queue/retry, score-input coverage, H maturity | `PARTIAL_V6`; existing Admin monitoring reports order-worker pending/retry/due counts and oldest pending-state age, risk outbox retry age, last 10 rejected payment webhooks with reason/correlation metadata, input/evidence source counts, and 60-day review-label eligibility. Batch scoring coverage and maturity are now partitioned by `input_kind`; only valid mature 1–5 review labels from non-fixture `COMMERCE_DEMO` count as eligible. E19 provenance approval requires a structured reviewed JSON record and manifest hash. The API suppresses incomplete R tables; R monthly funnel includes payment failures/refunds, shipment, and cancellation. Focused API regressions and frontend build pass; Spark boundary test is present but skipped here because Java is unavailable. Lần chạy R lịch sử dùng snapshot C4 mô phỏng 10 đơn, không phải extraction Mongo mới; T41 audit generator hiện kiểm tra version/timezone và bỏ qua batch E19 v1 này thay vì gửi cho R v3. Live Mongo/PySpark reconciliation remains `NOT_VERIFIED` ([T41 audit](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md)). The reference remains draft, all technical fixture evidence remains excluded, and no order in the local run is delivered/reviewed or H=60 mature. Online AP/Brier is unreported; E19 remains `NOT_EVALUABLE_YET`. See [C4 batch runtime report](../artifacts/v6/commerce-batch/c4-runtime-2026-12-15.md) and [E19 v3 contract audit](../artifacts/v6/commerce/g0-e19-v3-contract-audit-v1/report.md). |
| Live prediction quality | E19 only if sufficient matured, labeled orders | `NOT_EVALUABLE_YET` |

Smoke harness T42 hiện ghi correlation ID của các thao tác tạo đơn, giao hàng và review; đọc lại event/audit của cùng `order_id`, đối chiếu các trạng thái cùng correlation, rồi ghi report JSON gồm test ID, commit, môi trường, thời gian, fixture hash/kích thước, error count, nguồn bằng chứng dự kiến, `expected`, `actual`, `status` và order/receipt/payment ID. README yêu cầu dùng `smoke_sku` và `smoke_product_id` từ seed của stack cô lập vì harness tiêu thụ fixture đúng một đơn vị; audit source kiểm tra hợp đồng fixture, reconciliation, preflight commit sạch và đường dẫn report được ignore. Source contract audit v7 ghi runtime `NOT_VERIFIED` tại thời điểm lập; sau đó [T42 current isolated run](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) đạt PASS, `error_count=0`. Một run sandbox theo fixture một SKU không chứng minh production/load test. Xem [audit khoảng trống ban đầu](../artifacts/v6/commerce/g0-t42-smoke-evidence-audit-v1/report.md), [follow-up harness](../artifacts/v6/commerce/g0-t42-smoke-evidence-v2/report.md), và [source contract audit](../artifacts/v6/commerce/g0-t42-smoke-evidence-v7/report.md).

T42 harness kiểm tra Git working tree sạch trước request đầu tiên; không xác minh được commit hoặc còn thay đổi source thì chỉ ghi report `FAIL`, không chạy smoke. `source_tree_clean_at_start` được lưu cùng commit để người đọc report biết điều kiện này đã thỏa. Thư mục report mặc định `artifacts/v6/commerce/t42-smoke-runs/` được Git ignore để các run sau vẫn bắt đầu từ working tree sạch ([commit-binding source audit](../artifacts/v6/commerce/g0-t42-commit-binding-v1/report.md), [report-output ignore audit](../artifacts/v6/commerce/g0-t42-report-ignore-v1/report.md)).

**Research API outbound HTTP review:** inventory AST chỉ thấy hai HTTPX client trong `api/app`: bridge session Analytics→Customer và probe Spark History. Cả hai tắt `trust_env`, ghép path cố định với base URL cấu hình; link History UI lọc scheme/host/path và bỏ credential/query. Đây là inventory source, không phải network egress policy: URL vẫn do operator cấu hình, không có host allowlist ở API. Không thực hiện request outbound; DNS/TLS/network/runtime destination vẫn `NOT_VERIFIED` ([source audit](../artifacts/v6/commerce/g0-research-api-egress-v1/report.md)).

`GET /quality/profile` đọc báo cáo CSV profiling legacy không mang source manifest/lineage. API gắn `provenance_status=LEGACY_UNVERIFIED`, UI nêu rõ giới hạn này; quyền `research.read` chỉ kiểm soát quyền truy cập, không nâng provenance. Cache key gắn mtime/ctime/kích thước/inode của file để khi profiler ghi đè cùng đường dẫn, report mới không bị che bởi cache TTL 24 giờ. Chưa có profiling report mới gắn với registry Olist được duyệt ([source audit](../artifacts/v6/commerce/g0-quality-profile-provenance-v1/report.md), [cache freshness audit](../artifacts/v6/commerce/g0-quality-profile-cache-freshness-v1/report.md)).

Kiểm kê AST các route API ghi nhận 42 route: 36 có permission/service-token dependency, 6 route đăng nhập/health/logout được phân loại theo chính sách xử lý riêng, không có route chưa phân loại; 14 hợp đồng guard nhạy cảm và 6 hợp đồng RBAC permission/scope khớp yêu cầu. Kiểm tra bundle xác nhận `RESEARCHER` chỉ nhận `research.read`/`research.run`, còn detail/export vẫn chưa được cấp cho role nào; scope Olist chung và trạng thái identity `ACTIVE` cũng được đối chiếu. Fingerprint nguồn hiện tại bao gồm router Quality sau thay đổi cache profile. Đây là đối chiếu source, không chứng minh dependency, identity hoặc MongoDB hoạt động khi chạy. Xem [API route guard coverage](../artifacts/v6/commerce/g0-api-route-guard-coverage-v3/report.md).

**Follow-up RBAC ngày 2026-12-18:** audit route-coverage v3 ở trên phản ánh revision trước khi người dùng cho phép cấp `research.order_detail`. Hiện permission này chỉ nằm trong bundle `RESEARCHER`; API vẫn đòi shared Olist scope, registry approval và source/data-version match. W3 browser smoke xác nhận phiên Researcher mở được một detail từ reference mã hóa và chỉ nhận mã đơn giả danh. `research.export` vẫn chưa cấp. Admin không có role Researcher vẫn không nhận `research.read`/`research.order_detail`.

Standalone Research Compose giữ seeded API login tắt mặc định; chỉ bật cho `development`/`test` với token secret từ 32 byte và mật khẩu cấu hình. UI local không nhúng mật khẩu seed hoặc giả lập gửi email khôi phục; Commerce tích hợp tiếp tục dùng Customer Service. Đây là source contract, chưa xác minh session/browser đang chạy ([local Research auth audit](../artifacts/v6/commerce/g0-local-research-auth-v3/report.md)).

Kiểm kê source bốn service Commerce ghi nhận 63 route đã mount: 55 khai báo trực tiếp trong bốn `main.py` và 8 route thuộc Catalog checkout/Order risk `APIRouter`; 54 có permission/session-role/service-token dependency, 9 endpoint public hoặc handler-gated được phân loại tường minh, không có route chưa phân loại; 38 hợp đồng guard nhạy cảm, 4 hợp đồng role-specific, hợp đồng đăng nhập Researcher, 4 hợp đồng trạng thái identity fail-closed, T29 audit generator role-union và các hợp đồng điều hướng đa role khớp, không route permission nào thiếu khỏi bundle chung. Hai probe `/health/live` và `/health/ready` mỗi service được kế thừa từ `services/common/commerce.py` và được phân loại public trong audit. Mọi account có `USER` trong role union bị từ chối nếu trạng thái thiếu/lạ thay vì mặc định `ACTIVE`; Staff eligibility cũng xét role union và yêu cầu profile `ACTIVE` khi account có `USER`. Researcher-only sau login và qua nút “Tiếp tục” được đưa vào workspace Researcher; redirect role-aware không đưa họ vào route Admin-only; frontend Admin guard cùng Shop Portal preview/storefront Commerce thật nhận role bổ sung như backend; mọi đích Researcher tôn trọng `basename=/admin` hoặc route cùng origin phù hợp. Các cổng mua hàng/hồ sơ/Staff dùng helper hợp role union và không gửi session đang đăng nhập sai role trở lại login shop. Audit riêng xác nhận 17/17 hợp đồng location/gate/upstream NGINX khớp source, gồm cổng Researcher, các ngoại lệ Admin và chặn đường dẫn nội bộ Analytics. Bao gồm quyền catalog/inventory, role assignment, Staff, order ownership và service token có scope. NGINX syntax và runtime gateway/identity/token/Mongo chưa được kiểm tra. Xem [Commerce service RBAC route audit](../artifacts/v6/commerce/g0-commerce-service-rbac-route-audit-v15/report.md) và [Commerce gateway RBAC audit](../artifacts/v6/commerce/g0-commerce-gateway-rbac-v1/report.md).

Khi báo cáo, bổ sung `run_id`, log, fixture size, error count và kết quả đo. Không biến `NOT_VERIFIED` thành PASS chỉ vì có trang web hoặc video giao dịch. Nhãn `MEASURED_V6` dành riêng metric nghiên cứu với protocol khóa; Commerce có trạng thái `COMMERCE_E2E_PASS` / `ONLINE_INFERENCE_TECHNICAL_PASS` riêng.

Follow-up provenance sau audit: Commerce batch hiện từ chối event identity rỗng/trùng nội dung, loại có đếm OrderPlaced sai/mâu thuẫn và giữ `input_kind` thiếu/lạ ở `UNKNOWN`; live worker, dashboard và scorer dùng cùng bucket, scorer không chạy inference cho nguồn chưa xác định. Đây là hardening source-level cho T36/T37/T41. Các report này được lập trước lần T42 E2E hiện hành, nên câu `full T42 NOT_VERIFIED` trong trạng thái lịch sử đã được supersede bởi run sandbox PASS tại I5; E19 batch/R và source-calendar reconciliation vẫn `NOT_VERIFIED`, E19 vẫn `NOT_EVALUABLE_YET`. Xem [batch identity gate](../artifacts/v6/commerce/g0-c4-orderplaced-identity-v1/report.md), [live provenance](../artifacts/v6/commerce/g0-c5-live-input-kind-v1/report.md), [scoring guard](../artifacts/v6/commerce/g0-c6-unknown-scoring-guard-v1/report.md), và [T42 current isolated run](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json).

E19 v3 chốt tháng cohort Commerce theo `America/Sao_Paulo`; R/API cũng chặn PSI/SMD cùng số ngoài phạm vi tham chiếu khi `input_kind` không thuộc approval `COMMERCE_DEMO`. G0/G1 Olist vẫn giữ lịch timestamp nguồn naïve và chưa xác minh timezone, nên hiện chưa có căn cứ để phê duyệt hoặc diễn giải so sánh `purchase_month` với baseline Olist như cùng semantics lịch. Source-calendar compatibility gate hiện chặn reference builder, Spark loader và API khi thiếu/mismatch chứng cứ; các artifact cũ chưa có attestation nên vẫn không đủ điều kiện. E19 giữ `NOT_EVALUABLE_YET` ([timezone protocol](../artifacts/v6/commerce/g0-e19-cohort-month-timezone-v3/report.md), [source-calendar compatibility audit](../artifacts/v6/commerce/g0-e19-source-calendar-compatibility-v1/report.md), [gate follow-up](../artifacts/v6/commerce/g0-e19-calendar-compatibility-gate-v1/report.md), [unknown-provenance output guard](../artifacts/v6/commerce/g0-e19-unknown-provenance-output-guard-v1/report.md)).

## 7.5. Danh mục hình/bảng cho báo cáo và tình trạng artifact

Bảng dưới đây phân biệt hình đã render với dữ liệu đã có nhưng chưa render thành hình. Không ghi “đã có hình” chỉ vì bảng số liệu hoặc giao diện dashboard tồn tại.

| Đầu ra | Artifact hiện có | Trạng thái |
|---|---|---|
| Kiến trúc, cardinality JOIN, S_A/S_B và cohort H | [T03 join invariants](../artifacts/v6/research/g0-t03-join-invariants-v1/report.md), [E1 cohort coverage](../artifacts/v6/research/e1-retrospective-h60-v1/results/cohort_coverage.csv), [Hình 7.11 cohort flow](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_11_e1_test_cohort_flow.png), [Hình 7.12 lineage](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_12_evaluation_and_active_data_lineage.png) | Cohort H=60 và hai nhánh lineage đã render từ manifest/hash. Hình phân biệt evaluation G0/G1 với active repair/feature; không gộp chúng thành một model-fit run. |
| Dòng dữ liệu, phân phối review và độ phủ H | [Hình 7.11 E1 flow](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_11_e1_test_cohort_flow.png), [R sample flow](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/sample_flow.csv) | Cohort E1 test đã render; sample flow của R ghi riêng selection/maturity và phân phối review. Không xem đây là sơ đồ runtime cho từng service. |
| Tỷ lệ review thấp theo độ trễ/khoảng cách | [R figure](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/low_rate_delay_distance.png) | Đã render. |
| Effect size/OR/CI và kiểm định | [Hình 7.15 R associations](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_15_r_associations_forest.png), [R GLM associations](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv), [model cluster CI](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/model_metric_cluster_ci.csv) | Các OR/CI chính của `R_A`/`R_B` trên cùng `S_B` đã chọn và vẽ; CI cắt qua 1 được giữ nguyên. Chỉ diễn giải mô tả, không nhân quả. |
| Precision–Recall curve, AP của các model | [Hình 7.1](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_1_precision_recall.png), [E1 report](../artifacts/v6/research/e1-retrospective-h60-v1/report.md) | Đã render từ 4 model A_core; AP khớp canonical E1 trong sai khác tuyệt đối tối đa 2,22e−16. Hồi cứu, partially exposed. |
| Recall@K/Precision@K | [Hình 7.2](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_2_top_k.png), [E1 top-K](../artifacts/v6/research/e1-retrospective-h60-v1/results/top_k.csv) | Đã render; denominator là test đã gắn nhãn, không phải số đơn live. |
| Reliability/calibration | [Hình 7.3](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_3_reliability.png), [E1 reliability data](../artifacts/v6/research/e1-retrospective-h60-v1/results/reliability.csv) | Đã render; bỏ các bin rỗng, chỉ là retrospective calibration. |
| Confusion matrix low class | [Hình 7.4](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_4_confusion_matrices.png), [E1 test metrics](../artifacts/v6/research/e1-retrospective-h60-v1/results/test_metrics.csv) | Đã render theo threshold đã ghi; hàng là actual, cột là predicted. |
| SHAP toàn cục, một dự đoán và E3 ablation | [Hình 7.5 grouped SHAP](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_5_development_grouped_shap.png), [Hình 7.6 E3](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_6_e3_ablation.png), [Hình 7.13 local SHAP](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_13_single_order_development_shap.png), [E11 stability](../artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) | Hình 7.13 dùng một `val_tune` H=60 được chọn tất định, không đọc test; 35 TreeSHAP được nhóm thành 8 nhóm A_core, additivity error `8,94e−8`, xác suất khớp log prediction. Đây là ví dụ minh họa development, không đại diện quần thể hoặc tác động nhân quả. |
| Runtime/memory E10/E12 | [Hình 7.7 E10](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_7_e10_local_runtime.png), [Hình 7.8 E12](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_8_e12_mapreduce_runtime.png), [bundle/source](../artifacts/v6/research/chapter-7-figures-20261218-v1/report.md) | Đã render; E10 là median 3 lượt; E12 mean theo job, single host, parity chỉ ở ×1. |
| Test exposure và overlap legacy | [Hình 7.14 T18](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_14_test_membership_overlap.png), [T18 report](../artifacts/v6/research/g0-t18-test-exposure-v1/report.md), [E5 overlap](../artifacts/v6/research/e5-retrospective-h60-v2/temporal_random_split_overlap.csv) | Recorded membership overlap là 8.478/25.844; cộng membership tái dựng là 8.750/25.844. Hình ghi rõ lịch sử xem metric/tác động quyết định của con người chưa biết; số overlap không đo trực tiếp việc xem metric. |
| A_core/A_extended và sensitivity H/first-last | [Hình 7.9 E14](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_9_e14_paired_sensitivity.png), [Hình 7.10 E15](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_10_e15_horizon_sensitivity.png), [E14 report](../artifacts/v6/research/e14-retrospective-h60-v1/report.md), [E15 report](../artifacts/v6/research/e15-horizon-audit-h60-v1/report.md) | Paired CI E14 và H/cohort/AP sensitivity E15 đã render; E15 được ghi rõ là cohort khác nhau. |

### Hình đã render

**Hình 7.1.** Đường Precision–Recall cho A_core, H=60. Mọi số liệu là hồi cứu; test `partially_exposed`.

![Hình 7.1 — Precision–Recall](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_1_precision_recall.png)

**Hình 7.2.** Precision và Recall theo ngân sách top-K trên cohort có nhãn.

![Hình 7.2 — Top-K](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_2_top_k.png)

**Hình 7.3.** Calibration reliability theo bin; bin rỗng bị bỏ.

![Hình 7.3 — Reliability](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_3_reliability.png)

**Hình 7.4.** Confusion matrices tại các threshold đã ghi cho test.

![Hình 7.4 — Confusion matrices](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_4_confusion_matrices.png)

**Hình 7.5.** Grouped SHAP reference trên development, raw-margin log-odds; không phải giải thích một đơn test.

![Hình 7.5 — Development grouped SHAP](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_5_development_grouped_shap.png)

**Hình 7.6.** E3 grouped ablation trên retrospective test `partially_exposed`.

![Hình 7.6 — E3 ablation](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_6_e3_ablation.png)

**Hình 7.7.** E10 runtime theo scale trên một host; median của ba lượt.

![Hình 7.7 — E10 runtime](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_7_e10_local_runtime.png)

**Hình 7.8.** E12 MapReduce timing theo scale và worker count; parity chỉ được xác nhận ở ×1.

![Hình 7.8 — E12 timing](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_8_e12_mapreduce_runtime.png)

**Hình 7.9.** Chênh AP và Recall@5% ghép cặp ở E14, kèm CI cụm 95%.

![Hình 7.9 — E14 paired sensitivity](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_9_e14_paired_sensitivity.png)

**Hình 7.10.** Coverage và AP sensitivity theo H; tất cả điểm dùng score H=60 trên quần thể khác nhau.

![Hình 7.10 — E15 horizon sensitivity](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_10_e15_horizon_sensitivity.png)

**Hình 7.11.** Mẫu số E1 test: candidate → matured/right-censored → labeled/ineligible → low/other rating.

![Hình 7.11 — E1 cohort flow](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_11_e1_test_cohort_flow.png)

Trong 25.844 đơn ứng viên của temporal test, 13.868 đơn đã matured tại cutoff; 11.976 đơn còn `RIGHT_CENSORED`. Trong nhóm matured, 13.558 đơn vào S_A và có nhãn (1.377 review 1–2 sao; 12.181 review 3–5 sao). 310 đơn còn lại được tách thành 214 trường hợp chưa quan sát được delivery tại cutoff (`DELIVERY_UNOBSERVED_AT_EVAL`), 11 đơn giao sau H (`DELIVERED_AFTER_H`) và 85 trường hợp thiếu review hợp lệ trong H (`MISSING_REVIEW_IN_H`). Vì vậy không được quy toàn bộ 310 trường hợp cho thiếu review. Tỷ lệ matured vào S_A là 97,76%; định nghĩa và mẫu số được lưu tại [cohort_flow_h60.csv](../docs/cohort_flow_h60.csv). Đây là cohort hồi cứu với test `partially_exposed`, không phải theo dõi online.

**Hình 7.12.** Hai nhánh lineage đo được: evaluation G0/G1 và active Chapter 2 repair/feature; score parity không đồng nghĩa E1 được fit trên feature generation hiện hành.

![Hình 7.12 — Evaluation and active data lineage](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_12_evaluation_and_active_data_lineage.png)

**Hình 7.13.** TreeSHAP một đơn validation `val_tune` H=60; tám nhóm đóng góp trên raw margin, chỉ là ví dụ development.

![Hình 7.13 — Single-order development SHAP](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_13_single_order_development_shap.png)

**Hình 7.14.** Giao của candidate test với membership legacy ghi nhận/tái dựng; không suy ra người dùng đã xem metric.

![Hình 7.14 — Test membership overlap](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_14_test_membership_overlap.png)

**Hình 7.15.** Odds ratio và cluster-robust CI chọn từ `R_A`/`R_B` trên chung quần thể `S_B`; các khoảng cắt qua 1 được giữ nguyên.

![Hình 7.15 — R associations forest plot](../artifacts/v6/research/chapter-7-figures-20261218-v1/fig7_15_r_associations_forest.png)

**Danh mục Commerce mở rộng:** sơ đồ offline/online, sequence checkout–payment–risk, vòng đời đơn, đối soát tồn kho/giao dịch và feature coverage Olist–Commerce chưa được gộp thành hình kết quả trong bundle này; sơ đồ thiết kế có tại §K1/§K5. Hình 7.12 thể hiện lineage evaluation và active generation thành hai nhánh, không che phần khác biệt generation. Chỉ công bố đường cong AP/Brier online nếu E19 đạt đủ cohort mature và review hợp lệ; hiện E19 là `NOT_EVALUABLE_YET`. [Report, lineage audit và manifest figures](../artifacts/v6/research/chapter-7-figures-20261218-v1/report.md) ghi nguồn, phạm vi và hash artifact.

## 7.6. Tiêu chí quyết định đề tài đạt nghiệm thu

**Điều kiện bắt buộc:**

- Có >5.000 bản ghi gốc và minh chứng nạp MongoDB.
- Có ít nhất 3 truy vấn PySpark đúng và có chứng cứ chạy, mục tiêu đủ Q1–Q7.
- Có báo cáo thống kê R và ít nhất hai kiểm định có effect size/CI.
- JOIN, nhãn, feature-as-of, mẫu Raw/Repaired, **H/maturity và test exposure** qua T01–T10, T16–T20, T23–T27. Gắn cùng bundle cho prediction/SHAP, kiểm tra W2/W3 qua T11–T14, T21–T22, T28. Mỗi PASS có log V6; bộ 51/51 test legacy không thay thế được.
- Có XGBoost và các baseline B0/LR/RF/GBT trên test temporal `M1` **A_core đủ H** với AP, top-K, ROC-AUC và Brier; báo n_labeled/n_all, H và mức độc lập test. Báo cả kết quả khi XGBoost thấp hơn baseline. Chỉ kết luận về giá trị tăng thêm của giao vận khi đã có kết quả P1 ghép cặp trên `S_B`.
- Có Raw/Repaired với cùng nhãn/test, E14 A_core vs A_extended, R thống kê selection bias, **E10-lite cùng-tác-vụ đã đối soát**, repo chạy được, prototype dùng bundle thống nhất và báo cáo thực nghiệm không giả số.

**Nghiệm thu nâng cao** gồm đánh giá độ ổn định SHAP, phân tích độ nhạy của hiệu chỉnh, benchmark MapReduce và tải API. Kiểm tra đồng nhất điểm/SHAP và báo cáo chỉ số top-K thuộc phạm vi prototype chính.

---
## 7.7. Hai đường nghiệm thu không thay thế nhau

| Gate | Phạm vi PASS | Điều kiện không được bỏ qua |
|---|---|---|
| **G-RESEARCH** | MongoDB, PySpark, R, nhãn canonical, H, split/test audit, E1/E2/E4/E5/E7/E8/E9/E10-lite/E10-full/E14/E15, Q1–Q7, W1–W4 cùng model | H/cutoff, Q1–Q7, E10 và E12 current-lineage timing 9/9 cell có artifact; parity E12 chỉ xác nhận tại ×1. E3 retrospective, E4 controlled leakage, E11 seed stability có artifact trong phạm vi retrospective/development-only. E13 v4 lặp đủ bảy route hai lượt, 4.080 request, 0 lỗi và H9 PASS ở cả hai lượt trên cùng host; Redis warm vẫn có biến động p95 lớn nên chưa có bằng chứng scale-out/production. Spark SQL response có current-lineage/hash gate và floor 20. Research browser acceptance bằng account `ADMIN + RESEARCHER` đã PASS; account chỉ có `ADMIN` không có quyền Research theo RBAC. Protocol `draft`, test `partially_exposed`, serving/release parity và final research decision còn mở. |
| **G-COMMERCE** | Customer UI C1–C7, backend, payment sandbox, đơn & stock, review, Admin, T29–T35/T40/T42 | payment/idempotency, rollback/release stock, ownership, audit, dữ liệu thật trong sandbox |
| **G-AI-INTEGRATION** | model bundle online parity, fail-open, feature mapping/OOD, risk queue | T11/T12/T21/T22 + T36–T39, không có mismatch |
| **G-ONLINE-QUALITY** | đánh giá mô hình trên đơn Commerce mới khi đủ H và review | E19 với quần thể/CI/selection bias; gate có thể **NOT_EVALUABLE_YET** ở MVP |
| **G-LIVE-DEPLOYMENT** | phục vụ giao dịch thật sau security/payment/privacy/operations review | **Ngoài phạm vi chứng nhận từ đề cương**; không auto PASS từ sandbox |

Nhóm có thể chứng minh website hoạt động mà chưa có đủ nhãn để đo AP online; lúc đó kết luận đúng là **Commerce MVP và tích hợp AI kỹ thuật đã thành công, hiệu quả dự báo trên khách hàng thật chưa được xác minh**. Nếu chưa hoàn tất G-RESEARCH, không coi sản phẩm Commerce là lý do bỏ các yêu cầu giáo viên về PySpark, MongoDB, R và đánh giá mô hình.

## 7.8. Kết luận nghiệm thu Chương 7 theo bằng chứng hiện có

| Trục | Kết luận | Căn cứ và giới hạn |
|---|---|---|
| Tài liệu hóa thiết kế, nguồn, kết quả và trạng thái E1–E19 | **Hoàn tất** | §7.1–7.7 mô tả từng thí nghiệm, kết quả/artifact đã có, phạm vi mẫu, trạng thái chưa chạy/không thể đánh giá và tiêu chí gate. Không còn dùng dòng `TBD` chung để che kết quả Commerce đã đo. |
| Kết quả nghiên cứu hồi cứu | **Đã tổng hợp cho các run hiện có** | E1–E15 được phân loại retrospective/development/technical theo đúng run; lineage và giới hạn exposure được ghi. E1 cặp A_core/B_core P1 trên `S_B` chưa chạy và giữ `NOT_RUN`; H2 chưa được adjudicate. |
| Commerce MVP và inference kỹ thuật | **PASS trong các fixture/checklist đã nêu** | Checklist 13/13, T33/T42/T43 và các audit thành phần chỉ hỗ trợ luồng/kịch bản được kiểm. Không nâng thành production readiness hoặc chất lượng mô hình. |
| Chất lượng dự báo trên traffic mới | **NOT_EVALUABLE_YET** | Chưa có cohort Commerce đủ H=60 và review eligible; E19 không có AP/Brier/Recall@K/PSI/SMD hợp lệ. |
| Nghiệm thu nghiên cứu cuối | **NOT_READY_FOR_FINAL_EVALUATION** | Protocol vẫn `draft`, test `partially_exposed`, không có independent validation; T41 `BLOCKED_REFERENCE`, E1 P1 `S_B` chưa chạy, release/final research decision còn mở. |

Vì vậy Chương 7 **hoàn tất ở mức đặc tả, tổng hợp và công khai trạng thái bằng chứng**; điều đó không có nghĩa mọi thí nghiệm hoặc gate đã PASS. Muốn nâng kết luận nghiên cứu cần dữ liệu/protocol hợp lệ và quyết định nghiệm thu riêng, không thể suy ra bằng cách hoàn thiện thêm văn bản.

---

# CHƯƠNG 8. KẾT LUẬN, GIỚI HẠN VÀ HƯỚNG PHÁT TRIỂN

## 8.1. Kết luận có điều kiện từ bằng chứng hiện có

Chương này tổng kết trạng thái tại ngày 19/12/2026. Kết quả Olist được ghi là hồi cứu/development theo đúng run; kết quả Commerce là nghiệm thu trong phạm vi sandbox/fixture. Protocol chính thức vẫn `draft`, test `partially_exposed`, do đó không có kết luận độc lập hay xác nhận chất lượng online. Bảng dưới đây trả lời RQ1–RQ9 ở mức mà bằng chứng hiện tại cho phép.

### 8.1.1. Đối chiếu kết quả hiện có và câu kết luận được phép dùng

Bảng này tổng hợp kết quả hiện có để viết kết luận sơ bộ trong báo cáo. Các metric Olist là hồi cứu; test `partially_exposed`, formal protocol `draft`. Vì vậy, kể cả kết quả có khoảng tin cậy, chúng không phải xác nhận độc lập hoặc ước lượng production.

| Câu hỏi | Kết quả và bằng chứng hiện có | Kết luận được phép / việc còn thiếu |
|---|---|---|
| **RQ1 / H1 — xếp hạng tại A** | E1 H=60 có 13.558 đơn `S_A` được gắn nhãn, prevalence 10,16%. AP: constant 0,1016; Logistic 0,1725; RF 0,1826; Spark GBT 0,1715; XGBoost 0,1804. Chênh AP XGBoost−Logistic là +0,0079; cluster-bootstrap 95% CI [-0,0029; +0,0183]. [E1](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md) · [R đối chiếu](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md) | XGBoost vượt prevalence baseline trong phép đo hồi cứu này, nhưng chưa đủ bằng chứng để kết luận nó tốt hơn Logistic theo H1 vì CI của ΔAP chứa 0 và test đã `partially_exposed`. Chỉ áp dụng cho cohort giao và có review hợp lệ trong H, không phải mọi đơn đặt. |
| **RQ2 / H2 — thông tin tại B** | Run feasibility ghép cặp development-only trên cùng `S_B` (`val_tune`, 8.357 đơn/736 positive): `A_core` AP_low=0,1663; thêm `delivery_days`, AP_low=0,1830; ΔAP (B−A)=+0,0168. Paired order-bootstrap 95% CI [+0,0041; +0,0297]; paired customer/review cluster-bootstrap 95% CI [+0,0039; +0,0295] trên 8.225 cluster, mỗi cách 2.000 lần lặp. Điều kiện B là `purchase < delivery < first review ≤ purchase + 60 ngày`; không dùng ETA chưa xác minh. [Báo cáo H2](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md) · [Metrics](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/development_metrics.csv) · [Paired CI](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/paired_delta.json) · [Manifest](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/manifest.json) | Kết quả gợi ý mô tả rằng `delivery_days` tăng AP trên lượt phát triển này; **H2 vẫn chưa được adjudicate**. `val_tune` đã tham gia lựa chọn cấu hình G1 nên cả hai CI đều không phải xác nhận độc lập; cluster bootstrap xử lý phụ thuộc customer/review nhưng không loại selection overlap. Test không được đọc và vẫn `partially_exposed`; không dùng OR/hệ số R_A/R_B để thay cho so sánh dự báo, cũng không tuyên bố tổng quát hoặc nhân quả. Cần một protocol đã khóa cùng cohort đánh giá độc lập mới để kết luận xác nhận. |
| **RQ3 / H4 — repair, canonical review và H** | E2: Raw và R1 cùng AP 0,1817; R1+R2 AP 0,1804, Δ so R1 = -0,0013 (95% CI [-0,0048; +0,0021]). Brier giảm 0,0012; F1 giảm 0,0112 (95% CI [-0,0235; -0,0002]). E9/E15 cung cấp audit chất lượng và độ nhạy cohort/H. [E2](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md) · [E9](../artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/report.md) · [E15](../artifacts/v6/research/e15-horizon-audit-h60-v1/report.md) | Không kết luận rằng repair luôn cải thiện mô hình: R1 không đổi các giá trị test được đo; R2 có trade-off giữa AP/F1 và Brier trong cohort này. Các kết quả hồi cứu không tách hoàn toàn tác động biến đổi dữ liệu khỏi fit lại/tiền xử lý. |
| **RQ4 / H3 — yếu tố liên hệ với review thấp** | Trong R_A trên S_A, `multi_seller` có OR 3,59 (95% CI [2,65; 4,87]); `log2_price_plus_one` OR 1,07 [1,02; 1,12]; `log2_freight_plus_one` OR 1,02 [0,96; 1,10], CI chứa 1. Các tương phản nhóm địa lý không đồng nhất. Trong R_B trên S_B, `delivery_weeks` OR 1,38 [1,28; 1,49] mỗi đơn vị biến. Các mô hình dùng cluster-robust SE trên lineage đã ghim. [Kết quả Chương 4](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md) · [OR/CI](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv) | Có liên hệ hồi cứu rõ hơn với số seller và `delivery_weeks`; bằng chứng về phí vận chuyển không tách được khỏi 1 trong khoảng tin cậy này. Không suy ra nguyên nhân hoặc hiệu quả can thiệp; các quan hệ thuộc cohort được chọn theo điều kiện giao/review trong H và không khái quát cho mọi đơn. |
| **H5 — temporal so với random hold-out** | E5 v2 báo XGBoost AP temporal 0,1804 và random 0,2517 (Δ random−temporal +0,0714); cohort, quy mô train và maturity khác nhau. Random train chứa 9.543 nhãn thuộc temporal test, bằng 70,39% S_A temporal. Phép random chia theo `order_id`, không gom cụm customer/review. [E5 report](../artifacts/v6/research/e5-retrospective-h60-v2/report.md) · [E5 summary](../artifacts/v6/research/e5-retrospective-h60-v2/e5_summary.json) | Có chênh lệch mô tả theo hướng random cao hơn, nhưng không quy riêng cho temporal decay: train random có thể học từ đơn muộn thuộc temporal test, và hai quần thể khác nhau. Đây không phải hai hold-out độc lập; protocol `draft`, test `partially_exposed`. |
| **RQ5 / H6 và benchmark — pipeline, calibration** | E10 cùng tác vụ local cho thấy Spark median 0,1808s so với pandas 0,0328s ở ×1, và 0,1886s so với 0,0922s ở ×10; không có lợi thế tốc độ tổng quát ở các scale đã đo. E12 parity bốn engine đạt tại ×1 trong cả ba lượt; ×2/×5 chỉ đo thời gian. E1 XGBoost có AP không đổi sau hiệu chỉnh đơn điệu; Brier 0,2407→0,0934 và log-loss 0,6751→0,3354. BL-06 train-fit constant baseline có `p=0,110883`, Brier `0,091335`; Brier calibrated của cả bốn model cao hơn, còn Spark GBT Brier raw `0,089312` được giữ riêng. [BL-06](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md) · [E10](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md) · [E12](../artifacts/v6/research/e12-repeated-20261219-v1/report.md) · [E13 hai lượt](../artifacts/v6/research/e13-api-cache-bench-20261218-v4/report.md) | Calibration cải thiện Brier/log-loss của XGBoost so với chính XGBoost raw trong run này, nhưng kết quả không chứng minh non-inferiority theo biên đăng ký trước hoặc vượt constant baseline trên Brier; đây là kết quả hồi cứu, không chọn lại model theo test đã xem. Benchmark chỉ là local single-host; E13 hai lượt biến động nên không suy rộng thành SLO, scale-out hoặc khẳng định Spark nhanh hơn pandas/MongoDB. |
| **RQ6 — SHAP và ablation** | E3 retrospective: bỏ basket composition làm ΔAP -0,0506 (95% CI [-0,0650; -0,0393]); thêm ETA vào A_core có ΔAP +0,0008 (CI [-0,0040; +0,0056]). Tương quan thứ hạng SHAP nhóm với ΔAP ablation là 0 trên năm nhóm; E11 stability chỉ dùng development/`val_tune`. [E3](../artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/report.md) | Ablation cho thấy basket composition quan trọng với AP trong phép đo này; SHAP attribution và ablation không đo cùng đại lượng. Đây không phải quan hệ nhân quả; test retrospective và ít nhóm giới hạn độ khái quát. |
| **RQ7 — đối chiếu nghiên cứu và độc lập test** | T18 ghi nhận test `partially_exposed`; một phần membership trùng/tái dựng được từ artifact lịch sử, còn lịch sử người đã xem metric không đầy đủ. [Exposure audit](../artifacts/v6/research/g0-t18-test-exposure-v1/report.md) | Định vị đóng góp ở quy trình tái lập/tích hợp trên Olist và prototype; không tuyên bố nghiên cứu đầu tiên hoặc independent validation. Bảng so sánh nghiên cứu trước cần chỉ đối chiếu task, nhãn, thời điểm, split và metric tương thích. |
| **RQ8 — website và giao dịch sandbox** | Checklist Commerce đã chốt 13/13 mục VERIFIED; T33 10/10 check và T42 một isolated E2E đều PASS trong fixture. T43 bổ sung một kịch bản hai dòng/hai seller cho risk integration. [Commerce MVP](Commerce_MVP_V6_Chot_2026-12-17.md) · [T33](../artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json) · [T42 E2E](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) · [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json) | Có thể kết luận MVP giao dịch sandbox đạt tiêu chí đã chốt. Không đồng nghĩa với thanh toán live, production readiness, tuân thủ pháp lý, test tải hoặc vận hành liên tục. |
| **RQ9 — tích hợp scoring/monitoring Commerce** | G2 current-lineage fixture chấm 12.541/13.558 dòng hợp miền và từ chối 1.017 dòng OOD; E17 lưu/đọc lại assessment 10/10; T36/T37 có fixture fail-open/feature-parity; T43 có 8/8 check fixture. E18-lite mô tả 10 snapshot. E19 online vẫn `NOT_EVALUABLE_YET`; T41 `BLOCKED_REFERENCE`. [G2](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md) · [E17](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md) · [T36](../artifacts/v6/commerce/g0-t36-fail-open-v1/report.md) · [T37](../artifacts/v6/commerce/g0-t37-feature-parity-v1/report.md) · [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json) · [E19 maturity](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md) | Tích hợp kỹ thuật được chứng minh trong fixture và luồng đã chạy; độ chính xác trên đơn Commerce mới chưa biết. Chất lượng online cần cohort thật đủ H=60 và review hợp lệ; snapshot Olist cố định không cung cấp cohort Commerce mới đó. |

**Kết luận tổng hợp:** đề tài đã triển khai pipeline Olist MongoDB–PySpark–R, đánh giá hồi cứu mô hình, phân tích đặc trưng và hoàn thành Commerce MVP sandbox. Trong cohort `S_A` có nhãn, các mô hình học máy xếp hạng tốt hơn baseline prevalence theo AP, nhưng Random Forest có AP cao nhất và CI của chênh lệch XGBoost–Logistic chứa 0; vì vậy chưa xác nhận XGBoost là lựa chọn vượt trội. Repair R1 không làm đổi điểm trên cohort test đo được; R1+R2 tạo trade-off giữa AP/F1/Brier. `delivery_days` có tín hiệu trên development `S_B` nhưng H2 chưa adjudicate. Benchmark Spark tại một host không cho thấy lợi thế thời gian so với pandas ở các scale đo. Commerce MVP và scoring fixture chứng minh được các luồng kỹ thuật đã kiểm; E19 không đánh giá được online quality. Không kết luận quan hệ nhân quả, độc lập test hay chất lượng dự báo trên mọi đơn/traffic mới.

### 8.1.2. Trạng thái giả thuyết H1–H6

| Giả thuyết | Trạng thái | Kết luận từ số liệu hiện có |
|---|---|---|
| **H1 — XGBoost vượt Logistic theo AP trên temporal test** | **Chưa được xác nhận** | ΔAP XGBoost−Logistic = +0,0079; cluster-bootstrap 95% CI [−0,0029; +0,0183] chứa 0. Random Forest có AP lớn nhất (0,1826), nhỉnh hơn XGBoost (0,1804). Đây là so sánh hồi cứu trên nhóm giao và có review trong H, không phải kiểm định độc lập. |
| **H2 — B cải thiện AP so với A trên cùng `S_B`** | **Chưa adjudicate** | Development-only ΔAP = +0,0168 với CI dương; `val_tune` đã tham gia chọn cấu hình. Không có metric test A/B trong artifact hiện tại; không kết luận về lợi ích xác nhận của `delivery_days`. |
| **H3 — địa lý, seller và phí ship liên hệ với review thấp** | **Được ủng hộ một phần** | Một số OR có CI không chứa 1, gồm `multi_seller` và `delivery_weeks`; phí ship không tách rõ khỏi 1 trong phân tích S_A nêu trên, các contrast địa lý không đồng nhất. Các mô hình là quan sát hồi cứu, không chứng minh nguyên nhân. |
| **H4 — repair làm cải thiện/thay đổi AP** | **Chưa được xác nhận cho AP** | Raw và R1 có cùng AP 0,1817; R1+R2 so R1 có ΔAP −0,0013, CI [−0,0048; +0,0021] chứa 0. F1 giảm và Brier giảm trong phép đo này; kết quả không đồng nhất để kết luận repair luôn tốt hơn. |
| **H5 — temporal và random hold-out khác nhau** | **Có chênh lệch mô tả; không adjudicate nguyên nhân** | AP XGBoost random 0,2517 so temporal 0,1804; random train chứa 70,39% nhãn của temporal test. Hai quần thể, maturity và quy mô train khác nhau nên không quy chênh lệch riêng cho temporal decay. |
| **H6 — calibration giảm Brier/log-loss mà không giảm đáng kể ranking** | **Có tín hiệu mô tả; chưa xác nhận** | Với XGBoost, Brier 0,2407→0,0934, log-loss 0,6751→0,3354 và AP giữ 0,1804 sau hiệu chỉnh đơn điệu trong run này. Không có biên non-inferiority được khóa trước test; test đã `partially_exposed`. |

Không gộp các trạng thái “chưa xác nhận”, “chưa adjudicate” và “bị bác bỏ”. H1/H4/H6 không có đủ căn cứ confirmatory; H2 thiếu phép đo test; H3 chỉ được ủng hộ một phần; H5 là khác biệt mô tả có overlap.

## 8.2. Giới hạn nghiên cứu bắt buộc thảo luận

| Giới hạn | Bằng chứng/ảnh hưởng | Cách diễn giải trong báo cáo |
|---|---|---|
| **Thời gian và miền dữ liệu** | Olist là snapshot Brazil 2016–2018; không sinh thêm order Commerce mới để tạo cohort follow-up. | Không đại diện sàn hiện nay/quốc gia khác. Với snapshot cố định, không thể chờ thêm 60 ngày để làm E19 trên đơn mới; online quality giữ `NOT_EVALUABLE_YET`. |
| **Chọn mẫu nhãn** | Nhãn chỉ có khi đơn giao và khách gửi review hợp lệ trong H; nhiều order không có nhãn hoặc chưa đủ maturity. | Kết quả ước lượng trên quần thể `S_A`/`S_B` có review, không phải mọi đơn đặt; báo coverage, maturity và censoring cạnh metric. |
| **Timestamp và cohort** | Timestamp Olist là calendar-naive; cutoff là proxy hồi cứu. Cohort Commerce dùng quy ước tháng `America/Sao_Paulo`, nhưng chưa có owner attestation timezone nguồn Olist. | Không khẳng định hai nguồn có semantics lịch tương đương. T41 giữ `BLOCKED_REFERENCE`; không phát hành so sánh E19 với G0 cho đến khi có chứng cứ nguồn tương thích. |
| **Exposure và protocol** | Test đã `partially_exposed`; formal protocol `draft`. H2 development run sử dụng `val_tune` đã tham gia chọn cấu hình. | CI đo bất định lấy mẫu có điều kiện theo các model/run, không khôi phục tính độc lập, không loại selection bias. H1/H2 không phải kết luận confirmatory; H2 chưa adjudicate. |
| **Feature availability** | Không có event-time/version history đầy đủ cho catalog, seller location và ETA; payment source không có event timestamp đủ để chứng minh availability tại A. | A_core vẫn có giả định snapshot transaction; A_extended là sensitivity; không trình bày chúng như bằng chứng production as-of nếu thiếu nguồn lịch sử. |
| **Nhãn và cơ chế nguyên nhân** | Không quan sát đầy đủ lý do review thấp, trải nghiệm khách, lỗi sản phẩm/đóng gói và các can thiệp service recovery. | R/SHAP thể hiện association/contribution, không chứng minh nguyên nhân hoặc tác động của một chính sách can thiệp. |
| **Metric và so sánh** | AP, Recall@K, CI chỉ tính trên cohort đủ nhãn; E5 random/temporal dùng tập và mức overlap khác nhau; nhiều phép so sánh chưa có biên confirmatory khóa trước. | Không dùng Accuracy/CI đơn lẻ để nói hiệu quả trên mọi order. Không diễn giải chênh lệch temporal–random là temporal decay thuần túy. |
| **Benchmark Big Data** | E10/E12/E13 chạy trên một host; dữ liệu nhân bản là tải tổng hợp, E12 parity chỉ được xác nhận tại ×1; E13 chỉ có hai lượt. | Đây là runtime quan sát ở môi trường local, không chứng minh cluster scale-out, fault tolerance, production SLO hay MongoDB workload lớn. Spark không nhanh hơn pandas ở các cấu hình đã báo. |
| **MVP Commerce/AI** | T33/T42/T43 và checklist 13/13 xác nhận sandbox/fixture. E17 dùng bundle `DEVELOPMENT_ONLY`; E18 chỉ có mẫu nhỏ, đồng nhất. | Có thể kết luận các luồng đã kiểm hoạt động trong scope; không kết luận live payment/security/production readiness hoặc model quality. T41/E19 vẫn mở. |
| **So sánh học thuật** | Nghiên cứu P1 năm 2026 đã dùng cùng bài toán/dữ liệu; các bài khác có thể khác label, cohort, feature và split. | Không tuyên bố “nghiên cứu đầu tiên” hoặc xếp hạng AP giữa các protocol không tương thích. Đối chiếu theo task, label, timing, split và metric. |
| **An toàn và vận hành live** | Chưa nghiệm thu PSP live, pháp lý, privacy/security production, hoàn tiền toàn diện, hỗ trợ khách hàng, khôi phục/backup hay vận hành liên tục. | “Ứng dụng thực tế” trong V6 chỉ là prototype/MVP giao dịch sandbox; không đồng nghĩa được phép thu tiền thật hoặc mở production. |

## 8.3. Hướng phát triển sau đồ án

| Ưu tiên | Hướng phát triển | Điều kiện cần | Đầu ra mong đợi |
|---|---|---|---|
| **1 — đánh giá độc lập** | Thu cohort mới hoặc dataset độc lập; khóa protocol, features, H, cutoff, model-selection/calibration và CI trước khi chạm test. Với S_B, so A/B trên cùng order IDs và cùng quy tắc eligibility. | Dữ liệu event-time đủ; cohort test chưa dùng; review mature theo H. Olist snapshot hiện tại không đáp ứng yêu cầu cohort mới. | Kết quả confirmatory cho H1/H2 với membership, label, prediction và manifest độc lập; ghi cả coverage và test exposure. |
| **2 — provenance thời gian** | Xin xác nhận có thẩm quyền timezone nguồn Olist hoặc duy trì `preserve_source_calendar_naive` và giới hạn so sánh theo tháng. | Chứng cứ owner/source có hash và được gắn với registry/protocol/feature contract. | Có thể đánh giá tương thích calendar cho E19; nếu không có attestation, tiếp tục giữ T41 blocked và không so baseline tháng. |
| **3 — đánh giá online có nhãn** | Tích lũy đơn Commerce thật, theo dõi maturity, review delay/missingness, rồi báo AP/Brier/Recall@K cùng CI và selection profile; không tính fixture. | Luồng có consent/policy phù hợp, domain/feature contract được phê duyệt, một cohort đủ H=60 và review hợp lệ. | E19 đo trên traffic eligible; trước mốc đó chỉ báo monitoring kỹ thuật, không báo model quality. |
| **4 — chuyển miền và vận hành AI** | Mở rộng E18 theo nhiều category/state/currency/seller, kiểm tra OOD, calibration và fallback; kiểm định threshold theo chi phí nghiệp vụ. | Sample đủ lớn, nguồn đầu vào rõ, quy tắc chuyển đổi tiền tệ/địa lý được định nghĩa; bundle đã đánh giá độc lập. | Compatibility report đại diện hơn; quyết định có/không cho scoring theo domain và báo cáo chi phí false positive/false negative. |
| **5 — hiệu quả can thiệp** | Kiểm tra alert top-K/cost-sensitive recovery bằng thử nghiệm can thiệp có đối chứng, nếu được phép. | Có quy trình xử lý, chi phí, quyền can thiệp và thiết kế ngẫu nhiên/đối chứng đã duyệt. | Ước lượng tác động vận hành/kinh doanh; không dùng SHAP hoặc association thay cho causal evidence. |
| **6 — quy mô và độ sẵn sàng production** | Benchmark Spark/MongoDB nhiều node; đo tải, retry, recovery, backup, security/privacy, payment provider và SLO. | Môi trường production-like, baseline tải và tiêu chí chấp nhận được đăng ký trước. | Bằng chứng scale-out và readiness riêng; sandbox/fixture hiện tại không thay thế gate này. |
| **7 — mở rộng bài toán** | Tạo seller-risk feature as-of, streaming event (carrier scan/ETA) hoặc ordinal/multiclass 1–5 nếu nghiệp vụ cần. | Lịch sử sự kiện và lý do nhãn đủ chính xác; protocol riêng cho từng target/horizon. | Model/timing khác biệt có thể tái lập; không trộn kết quả mới với A_core/H=60 hiện tại. |

Do bộ Olist đã cố định và thời gian theo dõi H=60 dài hơn cửa sổ nộp bài hai tuần, các hướng 1 và 3 là công việc sau đồ án nếu không có dataset ngoài đã trưởng thành. Chương trình hiện tại nên nộp kết quả hồi cứu với giới hạn nêu trên, không hạ H sau khi xem test để tạo kết quả E19.

---

# KẾ HOẠCH TRIỂN KHAI, RỦI RO VÀ SẢN PHẨM BÀN GIAO

## K1. Thứ tự triển khai V6 — hai luồng song hành

| Giai đoạn | Công việc | Minh chứng hoàn tất |
|---|---|---|
| G0 — khóa dữ liệu và giao thức | Review canonical, JOIN, A_core/A_extended; khóa H/observation end/cutoff theo phát triển, kiểm toán test legacy. | Label/cohort manifest, feature contract, test exposure audit, T01–T10/T16–T20/T23–T24. |
| G1 — chạy lại thực nghiệm chính | Chạy E1/E2/E5/E7/E14, E15 audit H; cập nhật E6, E8 R selection bias, E9 QA. | Điểm từng đơn, CI, cohort coverage, test exposure, A_core/A_extended, bảng R. |
| G2 — hoàn thiện demo | Xuất đúng một bundle đã đánh giá, tái tính read model/SHAP, hoàn tất kiểm chứng W2 risk sort và khóa ID đồng nhất W3. | Parity T11–T14, T21–T22, W1–W4, báo lỗi khi mismatch. |
| G3 — phần mở rộng | Cặp A/B trên `S_B`, E3/E4/E10/E11/E12/E13, độ nhạy E15 và Commerce theo nguồn lực. | Báo cấu hình, đầu ra, giới hạn còn mở, không ảnh hưởng nghiệm thu P0. |

Bàn giao kết quả chính khi đã kiểm tra JOIN, nhãn canonical, H và trạng thái đủ H, audit test, hợp đồng A_core, E14, E8 và parity. Khi báo kết quả B, kiểm tra thêm mẫu ghép cặp. Hạn nộp do lịch môn học quyết định.

### K1.1. Các bước nghiên cứu kế thừa từ lộ trình V5

**Tuần/đợt 1 — Không chạy test:** dựng bảng nhãn canonical và kiểm toán timezone, JOIN/mảng rỗng; tạo `source_coverage_report`, `temporal_feasibility.csv`, `test_exposure_audit.csv`. Nếu chưa chọn được H và b0..b4 có cỡ mẫu development khả thi, dừng ở `DESIGN_ONLY`.

**Đợt 2 — Khóa manifest:** phê duyệt H, thời gian, feature allowlist, các ngưỡng/policy theo I1–I3; cấp `protocol_manifest_sha256`; đóng băng `data_version`, `feature_version`, code commit. Xác nhận test độc lập ở mức nào, không tự tạo khoảng test “sạch” dựa vào nhãn cũ.

**Đợt 3 — Thực nghiệm có log:** E1/E2/E5/E7/E8/E9/E14 và E10-lite trên đúng cohort; R tính lại CI/DeLong theo `run_id`; lưu per-order predictions. Chỉ chấm test khi gate PASS.

**Đợt 4 — Demo:** xuất **chính bundle đã đánh giá** sang API, tái tính score+SHAP theo bundle, kiểm thử W2/W3 và read-only MongoDB. Nếu không PASS parity, ghi lỗi công khai thay vì demo kết quả không nhất quán.

### K1.2. Lộ trình song song Commerce MVP V6 — không chờ hoàn tất tuning model

| Giai đoạn | Phạm vi | Đầu ra được nghiệm thu |
|---|---|---|
| **C0 — Audit hệ thống hiện có** | kiểm tra service catalog/order/payment/gateway có thực sự hoạt động; khoanh trách nhiệm và namespace DB | API inventory, status code, gaps, repo commit; không suy luận từ V5 |
| **C1 — Storefront & order integrity** | C1–C5, cart, product, stock reservation, checkout idempotency, payment sandbox | T29–T33; trace order + webhook + inventory ledger |
| **C2 — Fulfillment/review/admin** | C6–C7, state machine, review eligibility, admin orders/catalog | T34–T35/T40/T42; E16 end-to-end |
| **C3 — AI shadow integration** | OrderPlaced outbox, A_core mapping, scoring worker/API, risk queue và bundle parity | T36–T39, T11/T12/T21/T22; E17/E18-lite, AI failure không phá checkout |
| **C4 — Monitoring/scale (phụ)** | PySpark batch Commerce, R thống kê, E19 khi có nhãn H; Kafka/Streaming và real gateway chỉ khi phù hợp | T41, logs, drift, release criteria; chưa có nhãn thì không báo AP online |

**Chính sách tiến độ:** C1–C3 là MVP cần đạt nếu tuyên bố website ứng dụng hoàn chỉnh. G0–G3 thuộc nhánh nghiên cứu phải giữ để đáp ứng môn học. Nguồn lực hạn chế thì ưu tiên làm đúng một cửa hàng + sandbox + AI shadow, không mở marketplace multi-seller và streaming phức tạp ngay.

## K2. Ma trận rủi ro và phương án giảm thiểu

| Rủi ro | Mức độ | Dấu hiệu | Biện pháp |
|---|---|---|---|
| Nhân dòng khi JOIN | Rất cao | tổng tiền tăng, nhiều dòng/order | tách aggregate, T03, đối chiếu nguồn |
| Feature leakage tại A | Rất cao | A có biến payment chưa xác minh, delivery hoặc review | Allowlist theo hợp đồng A, T06 và E4. |
| Chọn review làm lệch nhãn | Cao | Đổi ngày gửi thành giờ trả lời hoặc đổi đầu/cuối làm đổi nhãn | Giữ hai timestamp, log canonical và sensitivity S-R. |
| Label chưa có tại thời điểm huấn luyện | Cao | test/val review xuất hiện sau mốc đào tạo | `label_available_at`, mô phỏng as-of |
| Temporal test quá ít positive | Trung bình | CI rộng, metric dao động | kiểm tra phân phối thời gian trước khi khóa, không sửa split dựa vào test score |
| Calibration không ổn định | Trung bình | isotonic overfit, Brier xấu | val calibration riêng, thử Platt, báo raw |
| RF Spark khác RF phục vụ | Cao | score per-order khác | dùng chung artifact hoặc coi là mô hình khác |
| Prediction và SHAP lệch bundle | Cao | ID khác nhau hoặc tổng SHAP lệch raw margin | Khóa theo `model_id`, đối chiếu additivity và parity. |
| Spark không nhanh hơn pandas | Trung bình | runtime lớn hơn ở quy mô gốc | báo cáo trung thực, phân rã I/O và computation |
| Scope 11 màn hình vượt năng lực | Cao | thiếu E1/R vì làm UI | khóa P0 4 màn hình trước |
| Sai/thiếu tài liệu Q1/Q2 | Trung bình | không rõ năm, category, JCR/SJR | kiểm tra trang ranking nguồn; không đoán quartile |
| Không đủ bằng chứng triển khai | Cao | chỉ có đề cương hoặc ảnh UI mock | script tái chạy, log, README, video và sample output |

### K2.1. Các rủi ro bổ sung V4–V5

| Rủi ro | Mức độ | Tín hiệu nhận biết | Biện pháp/điều kiện dừng |
|---|---|---|---|
| H chưa khóa hoặc thiếu cohort trưởng thành | Rất cao | nhiều nhãn xuất hiện sau mốc fit, test cuối kỳ thiếu positive | khóa H trên dev; maturity gap; báo thiếu dữ liệu thay vì nới test sau khi xem metric |
| Test đã được dùng trong V2 | Rất cao | overlap run_id/order_id, quyết định dựa trên AP cũ | audit F, gắn `partially_exposed`/`exposed`, chuyển diễn giải thành exploratory |
| A_extended dùng catalog tương lai | Cao | không có event-time cho products/sellers/geo | coi là giả định snapshot, đánh giá ablation E14 |
| Selection bias bị bỏ qua | Cao | dashboard nói rủi ro “mọi đơn” từ cohort có review | tách nhãn thiếu, báo coverage, hiển thị population |
| H và review policy làm thay nhãn | Cao | n/prevalence biến động mạnh theo 30/60/90, first/last | E15 sensitivity, không dùng H phụ để chọn model chính |
| API dùng prediction và SHAP khác bundle | Rất cao | mismatch ID, cache stale, dữ liệu hiển thị lẫn mốc | T21, fail-closed, tái tạo cùng booster, versioned cache |

### K2.2. Rủi ro bổ sung khi mở rộng thành website bán hàng

| Rủi ro | Mức độ | Phòng ngừa/điều kiện chặn phát hành |
|---|---|---|
| Giá client bị sửa/checkout double-submit | Rất cao | server-side price calculation, idempotency key, T31/T32 |
| Oversell hoặc reservation không release | Rất cao | atomic inventory update, stock invariant, concurrency test, reconciliation |
| Webhook giả/duplicate làm đổi trạng thái payment sai | Rất cao | verify signature + event idempotency + provider state reconcile, T33 |
| Ai cũng đọc được đơn/điểm risk khách khác | Rất cao | RBAC/ownership, audit, tách admin và customer, T29/T38/T40 |
| AI timeout phá checkout | Cao | outbox async/fail-open, retry có giới hạn, T36 |
| Olist→Commerce khác tiền tệ/vùng/danh mục | Cao | mapping gate/coverage/OOD, nhãn `EXPERIMENTAL`, không hiệu chuẩn khi chưa có dữ liệu |
| Nhập nhằng Olist history và đơn Commerce | Cao | `source_system` + namespace DB + dashboard filter + tests T39 |
| Dữ liệu thẻ/PII rò rỉ | Rất cao | không giữ card/CVV, secrets, logs minimization, access policies |
| “Website chạy được” bị nhầm “đã production-ready” | Cao | phân cấp Commerce_E2E vs LiveReady; không dùng PSP thật khi chưa qua gate |
| Phạm vi quá lớn làm trễ nghiên cứu | Cao | P0-R và P0-C độc lập; bỏ multi-seller, Kafka, streaming nếu thiếu nguồn lực |

## K3. Sản phẩm bàn giao chính thức — Research và Commerce

1. **Tài liệu nghiên cứu:** báo cáo 8 chương, quần thể trong H, mốc A_core/A_extended/B, test exposure, bằng chứng và hạn chế.
2. **Source code:** repository có README, environment lockfile, quy trình E1/E2/E8/E9/E14/E15, T01–T42 và Docker Compose MongoDB/API/web.
3. **Kho dữ liệu MongoDB:** raw, clean, labels trong H, feature tiers, repair log, experiment results, model lineage và read views.
4. **Dữ liệu phụ trợ:** Parquet có metadata, `split_manifest`, `test_exposure_audit`, `horizon_selection_report`, `n_eligible/n_labeled` theo cohort, score từng đơn và R output.
5. **Mô hình:** booster XGBoost đã đánh giá, preprocessing train-only, calibration, threshold, feature order, `model_id`/`bundle_hash`, commit và manifest G.
6. **Prototype:** màn hình W1–W4 chạy trên dữ liệu thật cùng API; ảnh/video demo.
7. **Bộ thực nghiệm:** E1, E2, E5, E6, E7, E8, E9, E14 và audit H trong E15 tối thiểu; E10/E11/E12/E13 khi khả thi; ghi rõ phần chưa thực hiện.
8. **Tài liệu tái lập:** lệnh chạy, nguồn dữ liệu, version, seed, hardware, thời gian chạy và các giới hạn đã biết.
9. **Commerce MVP:** source storefront/customer/admin, product/cart/order/checkout/payment-sandbox/fulfillment/review, RBAC, inventory ledger, webhook mock và log E2E T29–T35/T42.
10. **AI phục vụ đơn mới:** `OrderPlaced` event, `risk_assessments`, feature snapshots A_core, cùng model bundle đã đánh giá, fail-open, risk queue, test T36–T39 và tỷ lệ coverage/OOD E18.
11. **Vận hành/giám sát:** monitoring kế thừa PySpark/R; trạng thái Commerce/AI tách khỏi `MEASURED_V6`, runbook recovery/rollback và release decision G-COMMERCE/G-AI. Không điền online AP khi nhãn chưa trưởng thành.

---

# TÀI LIỆU THAM KHẢO

## I. Bộ dữ liệu và các nghiên cứu dùng Olist

**[D1]** Olist. *Brazilian E-Commerce Public Dataset by Olist*. Kaggle. https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce

**[D2]** Từ điển cột reviews của Olist, bản lưu trong dự án phân tích độc lập. [Mô tả ngày gửi khảo sát và giờ trả lời](https://github.com/aduverger/olist/blob/master/data/README.md#olist_order_reviews_dataset). Đối chiếu quy trình gửi khảo sát với nguồn Olist [D1].

**[P1]** Madane, Y., & Azeroual, M. (2026). *Value, Risk, and Recoverability: An Interpretable Order-Level Prioritization Framework for Service Recovery in E-Commerce*. **Digital, 6**(3), 57. [https://doi.org/10.3390/digital6030057](https://www.mdpi.com/2673-6470/6/3/57)

**[P2]** Orman, R. (2026). *Hybrid deep learning for e-commerce customer satisfaction classification*. **Array, 31**. [https://doi.org/10.1016/j.array.2026.101153](https://www.sciencedirect.com/science/article/pii/S2590005626004765)

**[P3]** Xu, Y. (2026). *An ensemble multi-modal cross-attention model for e-commerce customer satisfaction prediction*. **Discover Artificial Intelligence, 6**, Article 1697. [https://doi.org/10.1007/s44163-026-02317-6](https://link.springer.com/article/10.1007/s44163-026-02317-6)

**[P4]** Lan, Z., & Wang, Y. (2026). *When do e-commerce prediction models fail over time? Cross-task evidence on temporal reliability and model maintenance*. **Scientific Reports**. [https://doi.org/10.1038/s41598-026-80365-9](https://www.nature.com/articles/s41598-026-80365-9)

**[P5]** Zeinali, M., Ramezani Asli, L., & Khalili, M. A. (2026). *Integrating Business Intelligence and CRM Systems With a Machine Learning Approach for Predictive Customer Retention in E-Commerce*. **The Scientific World Journal**. [https://doi.org/10.1155/tswj/1946904](https://onlinelibrary.wiley.com/doi/10.1155/tswj/1946904)

**[P6, cần đọc full text để xác nhận dữ liệu]** Zaghloul, M., Barakat, S., & Rezk, A. (2024). *Predicting E-commerce customer satisfaction: Traditional machine learning vs. deep learning approaches*. **Journal of Retailing and Consumer Services, 79**, 103865. https://doi.org/10.1016/j.jretconser.2024.103865 . **Không khẳng định P6 dùng Olist khi chưa xác minh dữ liệu trong phương pháp.**

## II. Học máy, thẩm định dự báo và giải thích

**[M1]** Chen, T., & Guestrin, C. (2016). *XGBoost: A scalable tree boosting system*. Proceedings of KDD 2016. https://doi.org/10.1145/2939672.2939785

**[M2]** Breiman, L. (2001). *Random Forests*. Machine Learning, 45, 5–32. https://doi.org/10.1023/A:1010933404324

**[M3]** Friedman, J. H. (2001). *Greedy function approximation: A gradient boosting machine*. The Annals of Statistics, 29(5), 1189–1232. https://doi.org/10.1214/aos/1013203451

**[M4]** Saito, T., & Rehmsmeier, M. (2015). *The precision-recall plot is more informative than the ROC plot when evaluating binary classifiers on imbalanced datasets*. PLOS ONE, 10(3), e0118432. https://doi.org/10.1371/journal.pone.0118432

**[M5]** DeLong, E. R., DeLong, D. M., & Clarke-Pearson, D. L. (1988). *Comparing the areas under two or more correlated receiver operating characteristic curves: A nonparametric approach*. Biometrics, 44(3), 837–845.

**[M6]** Kaufman, S., Rosset, S., Perlich, C., & Stitelman, O. (2012). *Leakage in data mining: Formulation, detection, and avoidance*. ACM Transactions on Knowledge Discovery from Data, 6(4).

**[M7]** Lundberg, S. M., & Lee, S.-I. (2017). *A unified approach to interpreting model predictions*. Advances in Neural Information Processing Systems, 30.

**[M8]** Lundberg, S. M., et al. (2020). *From local explanations to global understanding with explainable AI for trees*. Nature Machine Intelligence, 2, 56–67. https://doi.org/10.1038/s42256-019-0138-9

## III. Spark, MapReduce và nền tảng

**[S1]** Dean, J., & Ghemawat, S. (2008). *MapReduce: Simplified data processing on large clusters*. Communications of the ACM, 51(1), 107–113. https://doi.org/10.1145/1327452.1327492

**[S2]** Zaharia, M., et al. (2012). *Resilient distributed datasets: A fault-tolerant abstraction for in-memory cluster computing*. NSDI 2012.

**[S3]** Zaharia, M., et al. (2016). *Apache Spark: A unified engine for big data processing*. Communications of the ACM, 59(11), 56–65. https://doi.org/10.1145/2934664

**[S4]** Meng, X., et al. (2016). *MLlib: Machine learning in Apache Spark*. Journal of Machine Learning Research, 17(34), 1–7.

**Tài liệu công nghệ phải tra cứu theo đúng phiên bản đã cài:** MongoDB Data Model/Indexes/Schema Validation; MongoDB Spark Connector 10.x; XGBoost Spark Interface; scikit-learn metrics/calibration; SHAP `TreeExplainer`; PySpark DataFrame/RDD; R `pROC`, `rstatix`, `arrow`; FastAPI, React.

---

# PHỤ LỤC A. HỢP ĐỒNG DỮ LIỆU (DATA CONTRACT) VÀ NGUỒN GỐC

## A1. Ma trận đặc tả trường dữ liệu theo cấp A_core/A_extended

| Trường | Nguồn | A_core | A_extended | B_core | Căn cứ / điều kiện |
|---|---|:---:|:---:|:---:|---|
| `order_id` | orders | Khóa | Khóa | Khóa | Unique; không dùng numeric feature |
| `purchase_ts` | orders | Có | Có | Có | Mốc mua, timezone kiểm toán |
| `customer_zip`, `customer_state` | customers | Có* | Có* | Có* | Snapshot customer được gắn với order |
| `items_total_price`, `freight_total` | items | Có* | Có* | Có* | Cần giả định giá/ship ở checkout và đối soát tổng |
| `item_count`, `seller_count` | items | Có* | Có* | Có* | Tổ hợp item/seller theo order |
| `estimated_delivery_date` | orders | Có*, ablation | Có*, ablation | Có* | Nguồn Olist mô tả lời hứa tại checkout; vẫn đo sensitivity |
| `product_category`, `weight`, `volume` | products | Không | Có** | Không | Không có lịch sử cập nhật catalog |
| `seller_zip`, `distance_km`, `same_state` | sellers, geo | Không | Có** | Không | Không có thời điểm lịch sử seller/geo đầy đủ |
| `main_payment_method`, `max_installments` | payments | Không | Không | Không | Chỉ mốc A1 nếu có chứng cứ |
| `delivered_customer_ts` | orders | Không | Không | Mốc B | Timestamp gốc để kiểm tra thứ tự và tính `delivery_days`. |
| `delivery_days` | orders | Không | Không | Có | Tính từ giờ giao và giờ mua. |
| `delay_days`, `is_late` | orders | Không | Không | Có điều kiện | Hai nhánh A/B phải cùng dùng ngày dự kiến đã xác minh. |
| `review_creation_date`, `review_answer_timestamp` | reviews | Không | Không | Không | Chỉ canonical label, timing audit |
| `review_score` | reviews | Không | Không | Không | Chỉ nhãn |
| `customer_unique_id` | customers | Không | Không | Không | Group audit, không dùng làm numeric feature |
| `delivered_within_H`, `has_review_within_H` | derived outcome | Không | Không | Không | Chỉ cohort eligibility; tuyệt đối không làm predictor A/B |

`*` = giả định dữ liệu giao dịch có thể tái dựng từ snapshot; `**` = giả định thuộc tính catalog/location ổn định chưa kiểm chứng trực tiếp. **A_core không đồng nghĩa 100% có log sự kiện chuẩn ở checkout.** API chỉ chấp nhận các cột trong allowlist của đúng tier; thông tin nhãn, eligibility và hậu nghiệm nằm trong bảng riêng.

## A2. Lược đồ tối thiểu cho đầu ra nghiên cứu

```text
features
  key: (order_id, scenario, data_version, feature_version)
  scenario: A_core | A_extended | A1 | B_core | B_extended
  snapshot_ts: timestamp
  feature_allowlist_version: string
  predictors: approved columns only

labels
  key: (order_id, data_version, label_policy_version)
  review_id_selected: nullable string
  source_row: nullable integer
  label_available_at: nullable timestamp
  review_score: 1..5 | null
  canonical_y_main: 0 | 1 | null
  canonical_y_sens: 0 | 1 | null

split_membership
  key: (order_id, split_version)
  split: train | val_tune | val_calibrate | test
  t_eval: timestamp
  H_primary_days: integer
  followup_end: timestamp
  matured: boolean
  review_in_H: nullable boolean
  delivery_in_H: yes | no | unknown | not_yet_observable
  eligible_a: boolean
  eligible_b: boolean
  exclusion_reason: nullable string
  Y_main: 0 | 1 | null
  Y_sens: 0 | 1 | null
  data_version: string
  label_policy_version: string

predictions / shap_values
  key: (order_id, run_id, model_id, data_version, feature_version)
  bundle_hash: string
  cohort_definition: string
  calibration_version: string
  shap_output_space: raw_margin | other_explicitly_defined_space
```

Bảng `labels` lưu phản hồi canonical và ánh xạ điểm sao theo nguồn. Bảng `split_membership` ghi khả năng quan sát và nhãn dùng trong lần chạy. Khi chưa đủ H tại `t_eval`, `matured=false`, `review_in_H=null`, `delivery_in_H=not_yet_observable` và nhãn dùng trong đánh giá là null. Khi đã đủ H, `Y_main` và `Y_sens` chỉ có giá trị theo ánh xạ canonical trên cohort đủ nhãn. Trạng thái khóa, tính độc lập và mốc quan sát chung nằm trong protocol/split manifest. Transformer và API chỉ nhận predictor được phép.

---

# PHỤ LỤC B. HƯỚNG DẪN ĐÁNH GIÁ VÀ KIỂM THỬ TÁI LẬP

## B1. Điểm vào repo và tái lập legacy với đích ghi riêng

Chạy từ thư mục gốc với `.venv` và CSV đã chuẩn bị theo [README](../README.md). Khối dưới tái dựng pipeline legacy trong một database mới trên MongoDB cục bộ của Analytics Compose. Đích Parquet, CSV, Spark event log và kết quả R đều nằm trong một thư mục tạm riêng. Lưu tên database, đường dẫn và log nếu dùng để đối chiếu. `repair.py` và `features.py` ghi đè trên **đích được chỉ định**, nên các lệnh đặt rõ cả database lẫn thư mục đầu ra. [Code repair](../02_spark/repair.py) · [Code features](../02_spark/features.py)

```bash
(
  set -e
  OLIST_LEGACY_OUT="$(mktemp -d /tmp/olist-legacy.XXXXXXXX)"
  OLIST_LEGACY_DB="olist_legacy_${OLIST_LEGACY_OUT##*.}"
  export MONGO_DATABASE="$OLIST_LEGACY_DB"
  export MONGO_URI="mongodb://127.0.0.1:27017/$OLIST_LEGACY_DB"
  export SPARK_EVENTLOG_DIR="$OLIST_LEGACY_OUT/spark-events"

  docker compose up -d --wait mongodb
  .venv/bin/python 01_ingest/load_to_mongo.py --database "$OLIST_LEGACY_DB"
  .venv/bin/python 01_ingest/profile_data.py --output "$OLIST_LEGACY_OUT/profile_report.csv"
  .venv/bin/python 02_spark/repair.py
  .venv/bin/python 02_spark/features.py --orders-collection orders --output-dir "$OLIST_LEGACY_OUT/spark"
  .venv/bin/python 02_spark/features.py --orders-collection clean_orders --output-dir "$OLIST_LEGACY_OUT/spark"
  .venv/bin/python 02_spark/queries.py --source clean_orders
  .venv/bin/python 04_ml/make_splits.py --spark-output-dir "$OLIST_LEGACY_OUT/spark" \
    --output "$OLIST_LEGACY_OUT/ml/splits.parquet"

  OLIST_LEGACY_R_INPUT="$OLIST_LEGACY_OUT/r/order_features.csv"
  .venv/bin/python 03_r_analysis/export_for_r.py \
    --input "$OLIST_LEGACY_OUT/spark/order_features_clean_orders.parquet" \
    --output "$OLIST_LEGACY_R_INPUT"
  for script in descriptive hypothesis_tests explanatory_models; do
    Rscript "03_r_analysis/${script}.R" --input "$OLIST_LEGACY_R_INPUT" --out-dir "$OLIST_LEGACY_OUT/r"
  done

  printf 'MongoDB %s\nĐầu ra %s\n' "$OLIST_LEGACY_DB" "$OLIST_LEGACY_OUT"
)
```

Các lệnh dưới kiểm tra CLI và bộ test hiện có. Dry-run in kế hoạch năm ứng viên. Bộ test hiện có dùng để kiểm tra baseline repo. T01–T42 cần test và log theo hợp đồng V6.

```bash
.venv/bin/python 04_ml/train_spark.py --models b0,b1,b3,rf,xgb \
  --scenarios A --targets M1 --variants clean --split-mode temporal --dry-run

SPARK_LOCAL_IP=127.0.0.1 .venv/bin/python -m pytest \
  02_spark/tests 04_ml/tests api/tests benchmarks/test_benchmarks.py -q
```

Để chạy V6, cần triển khai hợp đồng ở §2.4, §3.4 và §5.2. Tạo bảng cohort E8 từ toàn bộ đơn, khóa manifest, huấn luyện và xuất đúng booster, sau đó lưu prediction, kết quả R và kiểm thử theo cùng phiên bản. Script `model_comparison.R` hiện trích so sánh `M0` phân tầng; cần cập nhật bộ lọc run để tái tính DeLong cho `M1` temporal V4. Giữ bảng, model và log V4 trong namespace riêng theo Phụ lục G.

## B2. Metadata của mỗi thí nghiệm

```json
{
  "run_id": "example-only",
  "protocol_version": "V6.0",
  "status": "not_run",
  "protocol_lock_status": "draft",
  "protocol_manifest_sha256": null,
  "locked_at": null,
  "artifact_namespace": null,
  "model_id": null,
  "model": "xgboost",
  "scenario": "A_core",
  "label_definition": "Y_main: first review 1-2 vs 3-5 within H on delivered+reviewed cohort",
  "H_primary_days": null,
  "t_fit": null,
  "t_tune": null,
  "t_lock": null,
  "t_observation_end": null,
  "test_independence_status": "unknown",
  "feature_tier": "A_core",
  "bundle_hash": null,
  "data_version": null,
  "feature_version": null,
  "split_version": null,
  "label_policy_version": null,
  "split_manifest": null,
  "git_commit": null,
  "seed": null,
  "n_train": null,
  "n_val_tune": null,
  "n_val_calibrate": null,
  "n_test": null,
  "n_test_matured": null,
  "n_test_labeled": null,
  "n_test_unreviewed_in_H": null,
  "n_test_delivery_time_unknown": null,
  "test_prevalence": null,
  "test_coverage": null,
  "metrics": {
    "average_precision_low": null,
    "roc_auc": null,
    "recall_at_5pct": null,
    "precision_at_5pct": null,
    "brier": null
  }
}
```

**Không dùng `0.0` làm giá trị mặc định cho metric chưa chạy:** `null` và `status=not_run` giúp phân biệt chưa tính với kết quả bằng 0 thật.

## B3. Checklist trước khi “khóa” báo cáo

- [ ] Giá trị `order_id` là duy nhất ở từng bảng feature A_core/A_extended/B.
- [ ] JOIN không nhân bản tổng giá/ship/payment và không tạo nhãn nhiều lần.
- [ ] Canonical review lấy phản hồi hợp lệ đầu tiên từ dữ liệu gốc. Có test đa-review, cùng giờ, bản ghi gửi sớm nhưng trả lời muộn và truy xuất bản ghi đã chọn.
- [ ] 3 sao nằm trong lớp âm của nhãn chính `Y_main`.
- [ ] `features_A_core`, `A_extended` và API áp đúng allowlist, loại payment chưa xác minh, delivery/review/eligibility và thống kê tương lai.
- [ ] B chỉ chứa đơn có `t_A < t_B < label_available_at <= t_A+H`. So A_core/B_core trên cùng mã đơn và nhãn.
- [ ] Train, `val_tune`, `val_calibrate`, test có cửa sổ riêng; đã khóa H, cutoff, t_observation_end và maturity tại từng mốc.
- [ ] Báo cáo tất cả mẫu bị loại theo lý do.
- [ ] Bảng V6 truy ra `run_id`, H, cohort, split, exposure status và hàm tính metric của mọi phép so sánh.
- [ ] Không sử dụng test để tuning, chọn ngưỡng hoặc calibration.
- [ ] SHAP và prediction khớp ID bundle. SHAP cộng tính đúng trong log-odds/raw margin. API sắp xếp được danh sách theo điểm của bundle.
- [ ] R có source, bảng effect size/CI và tệp `sessionInfo`.
- [ ] Có bằng chứng MongoDB + PySpark + prototype thật, không chỉ hình mock.
- [ ] Benchmark dùng phép toán tương đương và không coi bản sao tổng hợp là đơn hàng độc lập.
- [ ] Bảng so sánh bài báo ghi rõ DOI, task, nhãn, thời điểm, split và metric.
- [ ] Kết luận liệt kê RQ1–RQ7 và kết quả ủng hộ/không ủng hộ H1–H6.

---

## B4. Checklist P0 bổ sung từ V4, áp dụng cho V6

- [ ] `H_primary` được chọn trên dữ liệu phát triển, đã khóa trước xem metric test V6.
- [ ] `t_observation_end` được chứng minh bằng độ phủ sự kiện, không nhầm với ngày mua cuối.
- [ ] Không gán `Y_main=0` cho đơn không có review trong H; không dùng đơn chưa mature.
- [ ] Audit ghi các run đối chiếu được và nguồn còn thiếu. Manifest khóa cấu hình riêng với `test_independence_status` trước khi chấm.
- [ ] Bảng E8 giữ toàn bộ đơn đủ H, báo cả nhóm thiếu thời điểm giao. Membership lưu cờ đủ H theo đúng `t_eval`.
- [ ] Chạy E14 trên cùng cohort và test, phân biệt A_core/A_extended.
- [ ] Bundle đang phục vụ là chính booster XGBoost được đánh giá trên cohort V6.
- [ ] T21/T22 có log PASS trước khi demo khả năng xếp hạng rủi ro hoặc waterfall SHAP.
- [ ] Không tuyên bố xác suất/Recall@K trên mọi đơn vận hành khi chỉ đánh giá tập có nhãn.

---

## B5. Lệnh nghiệm thu Commerce V6 — hợp đồng chứ chưa phải lệnh chạy xác minh

- `checkout_e2e`: fixture tồn kho, test thành công + thanh toán lỗi, có các trạng thái order/cart/payment/stock đúng theo một mã đơn; log webhook duplicate/replay.
- `ai_integration_e2e`: mock timeout model, input bị thiếu, mismatch model hash, xử lý outbox trùng, A_core mapping và risk queue; kiểm tra fail-open.
- `data_isolation`: query Olist/Commerce phân biệt `source_system` và namespace; không kết hợp nhãn/review/hậu nghiệm vào vector A.
- `release_summary`: tổng hợp `test_report_v6.json`, `commerce_e2e_report.json`, `risk_integration_report.json`, `commerce_release_decision.md` cùng commit và môi trường.

Những tên trên là **tác vụ cần hiện thực**. Khi repository chưa có lệnh thực chạy thì không được trình bày cú pháp gợi ý như lệnh đã nghiệm thu thành công. Nếu sử dụng pytest/Playwright/Postman/newman để triển khai, kèm code thực và fixture sau khi hoàn tất.

---

# PHỤ LỤC C. THAY ĐỔI TỪ V3 SANG V4

| Hạng mục | Thay đổi V4 | Minh chứng cần bàn giao |
|---|---|---|
| Khóa test | Tách khóa giao thức khỏi mức độc lập. Cho phép chấm hồi cứu với `unknown` đã ghi lý do. | Protocol manifest, audit và hash khóa trước test. |
| Tuổi nhãn | Tính `matured` cho từng `t_eval` trong membership. Kiểm tra cả cỡ mẫu sau khi lọc đủ H. | Split manifest, phân bố theo mốc, T16/T17. |
| Hợp đồng B | Kiểm tra availability theo kịch bản. Khi bỏ ngày giao dự kiến, B chỉ thêm `delivery_days` ở B. | Feature contract và T06/T07. |
| Xếp hạng W2 | Dùng `sort_by` và kiểm thử thứ tự thật, tie, điểm thiếu và phân trang. | T22, dữ liệu fixture và log phản hồi. |
| Tái lập và R | Ghi đích tách riêng, giữ mẫu số toàn bộ đơn đủ H khi đo thiên lệch chọn mẫu. | Namespace, bảng cohort E8 và đầu ra R. |
| Phạm vi và nguồn | E8/E14 thuộc P0. Cặp A/B thuộc P1. Ghi cutoff của P1 và split phân tầng của P2/P3. | Ma trận §7.2, nghiệm thu §7.6 và nguồn §6.4. |

---

# PHỤ LỤC D. QUYẾT ĐỊNH NGHIÊN CỨU TRƯỚC KHI CHẠY

| Quyết định | Giá trị V6 (kế thừa quy tắc V5) | Trạng thái |
|---|---|---|
| Quần thể chính | Đơn giao và có phản hồi hợp lệ trong H, đủ H tại `t_eval` | Chốt định nghĩa, chờ thống kê cohort. |
| Nhãn chính | `Y_main=M1`, phản hồi đầu 1–2 so với 3–5 | Chốt định nghĩa, chờ triển khai. |
| Nhãn phụ | `Y_sens=M0`, loại 3 sao | Chốt cho phân tích độ nhạy. |
| Chọn review | `review_answer_timestamp` tăng dần, tie-break theo `review_id` và thứ tự nguồn | Chốt quy tắc, chờ audit. |
| Mốc A_core | Tại lúc đặt, theo hợp đồng snapshot và allowlist | Chốt cấu trúc, chờ parity. |
| Mốc A_extended | Thêm catalog/seller/geo theo giả định ổn định | E14 đã đo hồi cứu; AP tăng 0,0060 so với A_core nhưng CI 95% cắt qua 0. Vẫn là giả định snapshot, chưa có lịch sử availability tại checkout. |
| Mốc B_core | Tại lúc giao trước phản hồi, trên `S_B` và dùng quy tắc estimate chung | Phần bổ sung P1, chờ eligibility. |
| `H_primary` | Chọn từ dữ liệu phát triển | H=60 ngày theo rule G1; E15 tái audit khớp. Formal protocol vẫn `draft`. |
| `t_observation_end` | Mốc có căn cứ từ độ phủ sự kiện review/delivery | `2018-09-02T23:59:59` theo đồng hồ CSV, retrospective proxy; timezone và thời điểm kết thúc snapshot chưa xác minh, formal protocol `draft`. |
| `b0..b4` và `t_fit/t_tune/t_lock` | Temporal purchase split, kiểm tra đủ H và cỡ mẫu theo mốc | `2016-09-01`, `2017-09-01`, `2018-01-01`, `2018-05-01`, `2018-09-01` trong E1; t_fit/t_tune/t_lock tương ứng ranh giới split. Đồng hồ CSV, protocol `draft`. |
| Trạng thái khóa | `protocol_lock_status=draft` đến khi thỏa §5.2.3 | Chờ chốt và lưu hash/commit. |
| Độc lập test | `test_independence_status=unknown` trước audit theo cohort đã chốt | Chờ audit. Có thể giữ `unknown` nếu bằng chứng còn thiếu, với phạm vi hồi cứu. |
| Metric | AP_low, Recall@5%, Precision@5%, ROC-AUC, Brier và CI | Chốt định nghĩa. |
| Hiệu chỉnh | Platt trên val_calibrate đủ H, isotonic là độ nhạy | Chờ fit và kiểm tra. |
| Model phục vụ | Cùng booster đã đánh giá và cùng ID/hash giữa score–SHAP | T11/T12 PASS technical fixture với bundle `DEVELOPMENT_ONLY`; chờ lặp lại trên bundle `EVALUATED_V6` và T22 để đạt nghiệm thu release. |
| Các bài báo Q | Kiểm theo SJR/JCR, nhóm ngành và năm | Chờ nguồn xếp hạng nếu báo cáo yêu cầu. |

Đặt `locked_for_test` khi đã hoàn tất điều kiện khóa và ghi audit theo §5.2.3. Nếu mức độc lập còn `unknown`, ghi lý do trong manifest và trình bày kết quả như đánh giá hồi cứu.

---

# PHỤ LỤC E. TÓM TẮT QUY TẮC LIÊM CHÍNH KHOA HỌC

- Chỉ coi `Y_main` là nhãn có phản hồi hợp lệ trong H; đơn thiếu review, chưa mature hay không giao trong H không được mặc định hài lòng.
- Không dùng “tất cả review trung bình của seller” tính từ tương lai để dự đoán đơn quá khứ.
- Không gọi việc training XGBoost trên một máy là “huấn luyện phân tán nhiều máy”.
- Không gọi hệ thống có dashboard là hệ thống cảnh báo thực thời gian nếu pipeline chỉ chạy batch và không có event stream.
- Không dùng mô hình/metric của bài báo công bố làm đối chứng trực tiếp khi khác nhãn/test/feature thời gian.
- Không chỉnh lại pipeline vì muốn AP tốt hơn sau khi đã nhìn test; không gọi test cũ là untouched nếu đã từng xem kết quả hoặc ảnh hưởng quyết định.
- Không nói tác động được xác lập nhân quả nếu chỉ có dữ liệu quan sát.
- Không che khuất thất bại thực nghiệm; nếu kết quả thấp, báo nguyên nhân, positive prevalence, coverage, uncertainty và giới hạn dữ liệu.
- Không tuyên bố A_core có log thời gian thực nếu nguồn Olist chỉ là snapshot; không che giấu giả định ổn định catalog/location ở A_extended.
- Không trình bày prediction và SHAP từ hai bundle khác nhau như một lời giải thích hợp lệ.

---

# PHỤ LỤC F. TEST EXPOSURE AUDIT VÀ PHẠM VI TUYÊN BỐ KẾT QUẢ

## F1. Mẫu bảng `test_exposure_audit.csv`

Một hàng cho mỗi lần chạy legacy có bằng chứng. Nếu thiếu trường, để trống kèm lý do thay vì đoán.

| Cột | Nội dung và phép kiểm |
|---|---|
| `legacy_run_id` | ID lần chạy đã tồn tại |
| `protocol_version` | Nhãn, feature/timestamp và split của run cũ |
| `source_artifact` | Đường dẫn file metric, predictions, manifest và hash nếu có |
| `train_period` / `test_period` | Khoảng ngày mua thực sự |
| `test_order_hash` | SHA-256 của danh sách `order_id` đã sắp xếp |
| `n_test_overlap_with_v5` | Số đơn trùng giữa test cũ và mẫu số V6 đã ghi. |
| `pct_overlap_with_v5` | Tỷ lệ trùng theo `n_test_v5`. |
| `overlap_denominator` | Tập test đề xuất trước H hoặc tập có nhãn sau H. |
| `id_evidence` | Danh sách có sẵn, tái dựng có căn cứ, hoặc thiếu kèm lý do. |
| `metrics_viewed` | Chỉ số đã hiển thị trong các run trước V6 (AP, ROC-AUC, F1...) |
| `decision_influenced` | Feature/cutoff/model/hyperparameter/H có chịu ảnh hưởng không? |
| `evidence_of_decision` | Commit, issue, notebook log hoặc biên bản |
| `reviewer` / `audited_at` | Người rà soát và ngày giờ |
| `exposure_level` | none/partial/full/unknown; lý do rõ |

Liệt kê các `LEGACY_RUN` có thể truy vết và nguồn còn thiếu. Đối chiếu theo từng run, rồi theo hợp mã đơn để tránh đếm lặp một đơn. Kiểm tra metric hoặc biểu đồ đã xem và quyết định chịu ảnh hưởng. Overlap bằng 0 chỉ là một bằng chứng về lịch sử sử dụng. Khi chưa đủ căn cứ, ghi `unknown` cùng lý do.

## F2. Quy tắc báo cáo theo mức độ phơi nhiễm

- `untouched`: có bằng chứng lịch sử đủ thuyết phục test không tham gia tuning/quyết định. Có thể trình bày đánh giá độc lập trong giới hạn dataset/selection bias.
- `partially_exposed`: test có thể chịu ảnh hưởng gián tiếp, chỉ trình bày thận trọng như hồi cứu; CI phản ánh bất định mẫu, **không xóa** sai lệch do chọn thiết kế.
- `exposed`: kết quả mang tính exploratory/retrospective, không dùng p-value/CI để tuyên bố xác nhận độc lập một quyết định đã tối ưu trên test.
- `unknown`: dùng mô tả “đánh giá hồi cứu, chưa chứng minh test độc lập”. Có thể chấm theo manifest đã khóa khi audit ghi rõ các nguồn còn thiếu.

**Lối thoát có trách nhiệm:** walk-forward cố định các mốc từ trước, hoặc dữ liệu mới bên ngoài nếu có; giữ nhãn `exploratory` nếu thiết kế đã chịu ảnh hưởng của các kết quả trước. Không được đổi cutoff sau khi thấy AP để gọi là test mới.

## F3. Bảng mẫu báo cáo đủ quan sát nhãn

| Split | Khoảng mua | t_eval | n_all | n_matured | n_delivered_in_H | n_delivery_time_unknown | n_reviewed_in_H | n_labeled | n_low | prevalence | n_right_censored |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Train | TBD | t_fit | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Val_tune | TBD | t_tune | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Val_calibrate | TBD | t_lock | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Test | TBD | t_observation_end | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

`n_all` đếm mọi đơn thuộc cửa sổ mua. `n_matured` đếm các đơn đủ H tại `t_eval`. Trong nhóm này, `n_reviewed_in_H` đếm phản hồi hợp lệ trong H dù có giao trong H hay không. `n_labeled` là số đơn đủ H, giao và có phản hồi hợp lệ trong H theo §2.4. Báo nhóm `n_delivery_time_unknown` độc lập với số xác định chưa giao trong H. Tỷ lệ dương lấy `n_low/n_labeled`. Báo số và coverage theo từng nhóm cho E8.

---

# PHỤ LỤC G. MODEL BUNDLE, LINEAGE VÀ CÁC TÌNH HUỐNG LỖI

## G1. Cấu trúc artifact đề xuất

```text
artifacts/v6/<run_id>/
  protocol_manifest.json    # H, cutoff, observation end, test exposure
  cohort_manifest.json      # S_A, S_B, coverage, label policy
  feature_contract.json     # A_core/A_extended, allowlist, assumptions
  preprocess.json           # train-only transforms và feature order
  booster.json              # XGBoost chính xác đã đánh giá
  calibration.joblib        # nếu có
  threshold.json
  model_manifest.json       # hash, version, provenance, output_space
  predictions_test.parquet  # order_id, raw_score, calibrated_score, model_id
  shap_test.parquet         # order_id, SHAP raw margin, model_id
  metrics.json
  audit_checks.json         # T01–T42, trạng thái và log
```

Các đường dẫn trên là **đề xuất cấu trúc đầu ra**, không khẳng định hiện đã có trên repository.

## G2. Mẫu `model_manifest.json` (schema minh họa, không phải kết quả)

```json
{
  "protocol_version": "V6.0",
  "status": "NOT_TRAINED",
  "run_id": null,
  "model_id": null,
  "bundle_hash": null,
  "git_commit": null,
  "data_version": null,
  "feature_version": null,
  "feature_allowlist_version": null,
  "feature_tier": "A_core",
  "target": "Y_main: first low rating in H; delivered and reviewed in H",
  "H_primary_days": null,
  "label_policy_version": "FIRST_VALID_REVIEW_ANSWER",
  "split_version": null,
  "test_independence_status": "unknown",
  "trained_at": null,
  "score_output": "binary:logistic",
  "shap_output_space": "raw_margin",
  "calibration": null,
  "threshold": null,
  "model_file_sha256": null,
  "preprocess_file_sha256": null
}
```

**Nguyên tắc:** Trường trạng thái/ID chưa có là `null`, không ghi `0.0`. Khi chạy thực tế, `bundle_hash` được tính trên nội dung file và manifest được tổ chức tránh vòng lặp tự băm chính nó. API chỉ phục vụ khi tất cả thành phần cần thiết có hash và version hợp lệ.

## G3. Hợp đồng API và xử lý lỗi

| Tình huống | Phản ứng bắt buộc | Kiểm thử |
|---|---|---|
| Request A chứa review, payment chưa hợp lệ, actual delivery | Trả validation error; không tự bỏ qua biến lạ nếu làm che leakage | T06 |
| Model/feature/schema version không trùng | Không chấm hoặc không hiển thị score cũ như score hiện hành | T11, T21 |
| Prediction và SHAP khác `model_id` | Trả mismatch hoặc tính lại đồng bộ từ cùng bundle | T12, T21 |
| Score đã cache từ bundle cũ | Cache miss/invalidation theo version, không tái sử dụng | T21 |
| `sort_by=risk_score&sort_dir=desc` với điểm bằng nhau hoặc thiếu điểm | Thứ tự điểm giảm dần, mã đơn tăng dần khi bằng điểm, điểm thiếu cuối. Cursor giữ bộ lọc và phiên bản. | T22 |
| Không có nhãn trong H | Không hiển thị là “thực tế đánh giá tốt”; hiển thị thiếu nhãn | T17 |
| Đơn lịch sử có review/delivery được xem trong UI | Hiển thị riêng khu vực hậu nghiệm, không đưa vào dự báo A | T06, T14 |
| Tài khoản MongoDB API thử ghi dữ liệu | Thao tác phải thất bại nếu hệ thống công bố read-only | T14 |

## G4. Ma trận đối chiếu batch và serving

Một mẫu được gọi là **parity-pass** nếu bốn tầng đúng cùng lúc:
1. Dòng `order_id` và vector feature giống nhau (schema + giá trị + thứ tự).
2. `raw_margin`, score sau calibration, threshold quyết định cùng quy tắc/dung sai.
3. `base_value + Σ SHAP_j` bằng raw margin trong sai số đã khóa.
4. `model_id`, `bundle_hash`, `feature_version`, `data_version` trùng ở model, prediction, SHAP, API và read view.

Việc chênh AP dưới 0,01 **không chứng minh** cùng mô hình hoặc lời giải thích đúng. Với các ca mismatch đã được V2 ghi, V6 cần bảng trước/sau kèm `run_id`, mô tả nguyên nhân và test regression chứng minh khắc phục.

---

# PHỤ LỤC H. NHẬT KÝ THAY ĐỔI V3 → V4

| Nhóm | Quyết định từ review | Vị trí |
|---|---|---|
| Test | Khóa cấu hình và phân loại độ độc lập riêng. Thêm phép đối chiếu legacy tháng 8/2018. | §0.2, §5.2.3, Phụ lục D/F |
| Cohort | Tính trạng thái đủ H theo mốc của từng split, phân nhóm thiếu bằng chứng thời điểm giao. | §2.4, Phụ lục A/F |
| Đặc trưng B | Allowlist theo mốc, chỉ dùng độ trễ/cờ giao trễ khi ngày dự kiến có trong cả cặp. | §3.4, T06/T07 |
| Ranking | Sửa thành `sort_by=risk_score`, kiểm thử nội dung và thứ tự cả qua biên trang. | §5.7.3, T22 |
| R và tái lập | Đầu vào toàn đơn cho E8, namespace riêng cho lệnh ghi. | §4.2.1, Phụ lục B |
| Nghiệm thu và tài liệu | Đồng bộ E8/E14 ở P0 và cặp A/B ở P1, cập nhật các thông số đã kiểm chứng của P1–P3. | §1.8, §6.4, §7.2, §7.6 |

Kết quả chính V6 chờ manifest đã khóa, artifact thí nghiệm và kiểm thử cùng bundle. Kết quả hồi cứu được báo theo đúng trạng thái độc lập của test.

# PHỤ LỤC I. TRẠNG THÁI PROTOCOL, BẰNG CHỨNG VÀ ĐIỀU KIỆN KHÓA V6

> Phụ lục tổng hợp bằng chứng hồi cứu, cấu hình hiện hành và điều kiện khóa; đây không phải preregistration hay kết quả đánh giá độc lập. H, cutoff và số liệu đã đo được dẫn từ artifact có hash. Chủ đề tài đã duyệt cutoff proxy và quy tắc giữ timestamp calendar-naive chỉ cho báo cáo hồi cứu. Protocol chính thức vẫn `draft`; timezone timestamp nguồn và thời điểm hoàn tất snapshot vẫn chưa được xác minh.

## I1. Trạng thái cấu hình hiện hành (ghi nhận hồi cứu, chưa khóa)

Đây không còn là phiếu tiền đăng ký: test metrics đã tồn tại và exposure là `partially_exposed`. Bảng dưới chép lại cấu hình được dùng/ghi nhận trong artifact; các giá trị này không chứng minh đã được khóa trước khi test bị xem.

| Trường cần điền | Trạng thái hiện tại | Quy tắc xác nhận |
|---|---|---|
| `protocol_version` | `V6.0` | Chốt khi hash nguồn & code quyết định đã ghi |
| `protocol_lock_status` | `draft` | Chỉ thành `locked_for_test` sau I3 |
| `dataset_sha256` | 9 hash CSV trong G0/G1/E1 manifests | Hash file CSV/Parquet thực dùng |
| `label_policy` | `FIRST_VALID_REVIEW_ANSWER` | T04/T05 pass, thống kê 86 thay đổi được đo lại |
| `Y_main` | `1–2` vs `3–5`, chỉ trên S_A | Nhãn null cho trường hợp không review trong H |
| `H_primary_days` | `60` theo rule G1; E15 tái tính khớp | Chọn từ train/development; coverage tối thiểu 90%, ≥500 positive mỗi split |
| `t_observation_end` | `2018-09-02T23:59:59` — cutoff proxy hồi cứu, chủ đề tài đã duyệt | Chỉ là mốc coverage để phân tích hồi cứu, không tuyên bố snapshot nguồn hoàn tất tại đây; xem [owner decision](../artifacts/v6/research/protocol-owner-decision-20261218-v1/decision.json) |
| `b0,b1,b2,b3,b4` | `2016-09-01`, `2017-09-01`, `2018-01-01`, `2018-05-01`, `2018-09-01` | Ngày mua tăng liên tục, số sample hợp lệ sau embargo |
| `timezone_policy` | `preserve_source_calendar_naive` — chủ đề tài duyệt như quy tắc xử lý hồi cứu | Giữ calendar values như được ghi trong CSV, không đổi múi giờ; không phải attestation về timezone nguồn Brazil. `America/Sao_Paulo` chỉ là quy ước cohort tháng E19. |
| `min_train/tune/cal_pos` | `500` positive mỗi split; coverage ≥90% matured | Khóa ngưỡng theo khả năng ước lượng trước test |
| `feature_tier` | `A_core` | Allowlist và `A_extended` chỉ sensitivity |
| `test_independence_status` | `partially_exposed` | Cập nhật theo audit F; không auto-untouched |
| `tuning_budget` | Candidate grid trong G1 manifest | Bằng chứng cấu hình đã chạy; ghi nhận hồi cứu, không phải preregistration |
| `selection_metric` | `AP_low` | Chọn trên val_tune; baseline cùng cohort |
| `topK_primary` | `5%` | Tỷ lệ giả định trên tập có nhãn; ghi phủ nhãn |
| `calibration` | Platt trên val_calibrate | Phương án fallback nếu mẫu nhỏ ghi trước |
| `decision_threshold_rule` | Score tại ranh giới top 5% trên `val_calibrate` | E1 ghi nhận hồi cứu; không suy ra đã khóa trước khi xem test |
| `code_commit` | G0/G1/E1 không ghi commit ID lúc chạy. Follow-up SHA audit tìm thấy commit khớp nội dung `f3aef1d239cc66bfc525d0e3d4a56a79091aa762`: E1 12/12, G1 4/4 file code | Đây là commit có code content khớp, không chứng minh commit/worktree hoặc thời điểm thực thi lịch sử. Packet khóa mới phải ghi commit thực tế; xem [audit](../artifacts/v6/research/protocol-code-commit-reconstruction-v1/report.md). |
| `approved_by` | `Project owner (explicit approval via conversation)` | Chủ đề tài duyệt gói giả định hồi cứu; danh tính pháp lý/tên riêng không được suy đoán. |
| `approved_at` | `2026-12-18T22:42:43+07:00` | Thời điểm nhận phản hồi duyệt; không phải thời điểm preregistration hay khóa test trước khi xem metric. |

**Quy tắc:** Những trường khóa còn `TBD` → `protocol_lock_status=draft`. Không thay thế `TBD` bằng một ngày ngẫu nhiên để đủ điều kiện khóa. Ngưỡng tối thiểu cho nhóm positive ở test dùng để quyết định cách **báo cáo** sau khóa, không dùng tìm test đẹp hơn.

## I2. Kết quả preflight H và độ trưởng thành (hồi cứu)

| H | Train: matured / labeled / low | Val tune: matured / labeled / low | Val calibrate: matured / labeled / low | Test đủ thời gian theo timestamp | Kết luận theo rule development |
|---:|---:|---:|---:|---:|---|
| 30 ngày | 19.131 / 16.961 / 1.617 (88,66%) | 16.735 / 14.812 / 1.552 (88,51%) | 21.208 / 17.868 / 2.226 (84,25%) | 25.844 | Trượt coverage ≥90% ở cả ba split development |
| 60 ngày | 15.128 / 14.096 / 1.563 (93,18%) | 9.027 / 8.613 / 907 (95,41%) | 14.274 / 13.625 / 2.208 (95,45%) | 19.643 | Chọn là H ngắn nhất đạt coverage ≥90% và ≥500 positive mỗi split development |
| 90 ngày | 11.946 / 11.122 / 1.261 (93,10%) | 4.556 / 4.369 / 448 (95,90%) | 7.013 / 6.734 / 924 (96,02%) | 13.396 | Trượt ngưỡng ≥500 positive tại `val_tune` |

Số liệu lấy từ [bảng H G0](../artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3/horizon_selection_report.md) và [T26 preflight](../artifacts/v6/research/g0-t26-horizon-gate-v1/report.md). `n_test_time_eligible` chỉ tính maturity theo ngày mua/cutoff; T26 không tính test labels/metrics và selector không dùng AP test để chọn H. Các retrospective test outputs từ run khác vẫn tồn tại, vì vậy exposure toàn bộ vẫn `partially_exposed` ([T18 audit](../artifacts/v6/research/g0-t18-test-exposure-v1/report.md)). H=60 là lựa chọn development hồi cứu, không phải preregistration độc lập; cutoff `2018-09-02T23:59:59` vẫn là proxy.

Lần chạy khảo sát đầu tiên được lưu trong [G0 development probe](../artifacts/v6/research/g0-development-probe/horizon_selection_report.md), kèm số liệu Python/R, hash nguồn và audit mã đơn. Cửa sổ test đề xuất được gắn `partially_exposed` theo artifact legacy. Mốc quan sát dùng trong khảo sát là giả định. Cột nhãn test để trống và manifest ở trạng thái `draft`.

Lần chạy development `g1-development-h60-v1` dùng H = 60 theo quy tắc ghi trong [manifest của lần chạy](../artifacts/v6/research/g1-development-h60-v1/protocol_manifest.json). Quy tắc lấy H ngắn nhất giữ ít nhất 90% số đơn đã trưởng thành có nhãn và ít nhất 500 mẫu dương ở mỗi tập development. Quy tắc được ghi sau khi có bảng G0 và trước khi sử dụng nhãn test V6. Mốc theo dõi đề xuất là cuối `2018-09-02` theo đồng hồ CSV, dựa trên [số sự kiện theo tuần](../artifacts/v6/research/g1-development-h60-v1/source_timestamp_coverage.csv). Cấu hình chính thức giữ trạng thái `draft` trong khi múi giờ nguồn và mốc hoàn tất snapshot còn thiếu bằng chứng xác nhận.

### I2.1. Giả mã kiểm soát trưởng thành và nhãn (chỉ đặc tả, chưa chạy)

```python
# Biểu diễn logic, cần triển khai trong repo trước khi gọi đây là code chạy được.

def eligibility(order, h_days, observation_cutoff):
    if order.purchase_ts is None:
        return 'EXCLUDED_BAD_PURCHASE', None
    followup_end = order.purchase_ts + timedelta(days=h_days)
    if followup_end > observation_cutoff:
        return 'RIGHT_CENSORED', None
    if order.delivery_ts_is_unreliable:
        return 'DELIVERY_TIME_UNKNOWN', None
    if order.delivery_ts is None:
        return 'NOT_DELIVERED_IN_H', None
    if order.delivery_ts > followup_end:
        if order.delivery_ts <= observation_cutoff:
            return 'DELIVERED_AFTER_H', None
        return 'NOT_DELIVERED_IN_H', None  # giao muộn chưa quan sát được tại cutoff
    first_valid = order.first_valid_review_answer
    if first_valid is None or first_valid.answer_ts > followup_end:
        return 'MISSING_REVIEW_IN_H', None
    return 'S_A', int(first_valid.score <= 2)
```

Đối với `NOT_DELIVERED_IN_H`, lưu cờ phân biệt chưa giao và hủy; chỉ đưa vào `DELIVERED_AFTER_H` khi thời điểm giao muộn đã khả dụng tại `observation_cutoff`. Chỉ chấm B nếu `order.delivery_ts < first_valid.answer_ts`. Đây là mô phỏng retrospective, không phải function được kiểm thử.

## I3. Mẫu `protocol_manifest.json` **trước khóa**

```json
{
  "protocol_version": "V6.0",
  "protocol_lock_status": "draft",
  "test_independence_status": "partially_exposed",
  "data_sha256": null,
  "label_policy_version": "FIRST_VALID_REVIEW_ANSWER",
  "label_definition": "1=first valid review 1-2; 0=3-5; null if no eligible review in H",
  "population": "delivered and reviewed within H, matured at split evaluation cutoff",
  "H_primary_days": null,
  "timezone_policy": null,
  "t_observation_end": null,
  "boundaries_b0_to_b4": null,
  "min_positive_by_development_split": null,
  "feature_tier_primary": "A_core",
  "feature_contract_hash": null,
  "split_manifest_hash": null,
  "test_exposure_audit_hash": null,
  "selection_metric": "AP_low",
  "topK_primary": 0.05,
  "calibration_policy": "Platt on val_calibrate",
  "decision_threshold_rule": null,
  "hyperparameter_budget": null,
  "seed": null,
  "code_commit": null,
  "approved_at": null,
  "approved_by": null
}
```

Chỉ đặt `locked_for_test` khi đủ các trường khóa, kết quả **G0/G1/G2 PASS về kiểm toán** và `protocol_manifest_sha256` được lưu bất biến. Gate G2 **không** yêu cầu test untouched; yêu cầu công khai trạng thái và không bóp méo bằng chứng.

Trong mẫu I3, `null` chỉ là chỗ trống của packet chưa khóa, không phải giá trị của run lịch sử. Trạng thái exposure hiện biết là `partially_exposed`; G1/E1 manifests giữ nguyên hash/run record của chính chúng và formal protocol vẫn `draft`.

## I4. Cấu trúc đề xuất cho release `EVALUATED_V6` (chưa có bundle hoàn chỉnh)

```text
artifacts/v6/<run_id>/
  source_coverage_report.json
  canonical_labels.parquet
  cohort_manifest.json
  temporal_feasibility.csv
  horizon_selection_report.md
  split_manifest.json
  test_exposure_audit.csv
  protocol_manifest.json
  feature_contract.json
  data_quality_report.json
  preprocessing/
  booster.json
  calibration.joblib
  threshold.json
  model_manifest.json
  predictions_test.parquet
  shap_test.parquet
  metrics.json
  r_analysis/sessionInfo.txt
  r_analysis/tables/
  r_analysis/figures/
  benchmark_lite.json
  test_report_v6.json
  release_decision.md
```

Đây là layout logic cho một release nghiên cứu đã khóa, không phải inventory các file hiện có. Repo có artifact riêng theo run/phase, nhưng hiện chưa có một bundle hoàn chỉnh mang trạng thái `EVALUATED_V6`; G1 vẫn `DEVELOPMENT_ONLY` và protocol `draft`. Các file/metrics đã có không tự ghép thành release nếu thiếu gate/hash/approval tương ứng.

Chỉ số `MEASURED_V6` được điền vào §7.4 khi `metrics.json` và per-order prediction truy ra đúng model/hash/manifest. `LEGACY_RUN` phải được lưu namespace khác.

## I5. Trạng thái nghiệm thu và release decision

| Câu hỏi | Trạng thái V6 trong tài liệu này | Bằng chứng bắt buộc |
|---|---|---|
| H và cutoff đã chọn/đặt theo development chưa? | H=60; cutoff proxy `2018-09-02T23:59:59`; formal protocol chưa khóa | G1, E1, E15 và I1/I2 hiện ghi nhận hồi cứu; bốn trường còn cần giải quyết/ủy quyền ở I6 nên không đổi `draft` |
| Test đã được đánh giá đúng mức độc lập chưa? | `partially_exposed`; không phải hold-out độc lập | Audit F/G0 và E1/E15 manifest |
| Có kết quả `MEASURED_V6` dưới protocol khóa chưa? | Chưa; có kết quả hồi cứu `MEASURED_RETROSPECTIVE` và E10-lite development | Metrics, scores, CI, run_id; formal lock còn `draft` |
| T01 PASS? | PASS cho kiểm kê snapshot 9 CSV, số dòng và lineage full snapshot trong implementation scope; không xác nhận thời điểm hoàn tất nguồn. | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T02 PASS? | PASS cho key/index audit của generation R1 hiện hành; kết luận chỉ áp dụng các collection và workload đã kiểm tra. | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T03 PASS? | PASS cho source JOIN/cardinality audit; full-snapshot MongoDB/PySpark queries và conservation được nghiệm thu riêng trong Chương 2–3. T25 chỉ là fixture kiểm tra child-array edge cases, không thay thế full ETL. | [T03 report](../artifacts/v6/research/g0-t03-join-invariants-v1/report.md), [crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [Q1–Q7 Chương 3](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md) |
| T04 PASS? | PASS cho canonical review selection; regression cover tie, duplicate/shared ID và invalid response | [T04 report](../artifacts/v6/research/g0-t04-review-policy-v1/report.md) |
| T05 PASS? | PASS: 3 sao là lớp 0 của `Y_main` và null trong `Y_sens` | [T05 report](../artifacts/v6/research/g0-t05-review-labels-v1/report.md) |
| T06 PASS? | PASS cho allowlist feature A/B và eligibility B; không đồng nghĩa đã huấn luyện/phát hành model B | [T06 report](../artifacts/v6/research/g0-t06-feature-contract-v1/report.md) |
| T07 PASS? | PASS cho `t_A < t_B < label_available_at` và A/B matched order IDs trên E8; timestamp source timezone chưa xác minh | [T07 report](../artifacts/v6/research/g0-t07-scenario-b-timing-v1/report.md) |
| T08 PASS? | PASS cho temporal split/maturity mechanics và E1 retrospective cohort; protocol còn `draft`, cutoff là proxy, test `partially_exposed` | [T08 report](../artifacts/v6/research/g0-t08-temporal-split-v1/report.md) |
| T09 PASS? | PASS cho A_core train-only fit và test transform bằng bundle; không có capping trong G1. Full G1 run chưa tái lập theo hash lịch sử | [T09 report](../artifacts/v6/research/g0-t09-preprocessing-v1/report.md) |
| T10 PASS? | PASS cho fail-fast pairing Raw/R1 và audit artifacts E2/E1/G1; E2 retrospective không chạy lại | [T10 report](../artifacts/v6/research/g0-t10-paired-membership-v1/report.md) |
| T11 PASS? | PASS trên technical fixture: Spark/Python/API khớp vector, raw/calibrated score, threshold và quyết định trên 12.541 dòng hợp lệ; 1.017 dòng OOD bị loại khỏi parity. Chưa phải gate release vì bundle G1 là `DEVELOPMENT_ONLY` | [T11 report](../artifacts/v6/research/g0-t11-spark-api-parity-v1/report.md) |
| T12 PASS? | PASS trên cùng technical fixture: 12.541 SHAP có model/bundle lineage khớp, `base + ΣSHAP` cộng vào raw margin trong ngưỡng `1e-5`; UI ghi không gian log-odds. Chưa phải gate release | [T12 report](../artifacts/v6/research/g0-t12-shap-audit-v1/report.md) |
| T13 PASS? | `PASS_DEVELOPMENT_REPRODUCIBILITY` sau khi chạy runner mới với G0 approved run `f35607e5ab324790989cc982bf8697b0`, lineage/split hash khớp. Hai lượt có metric delta tối đa 0; score delta raw `2,22e-16`, calibrated `2,78e-16` dưới tolerance `1e-12`. 8/10 output hash khớp; parquet predictions và run record lệch serialization do nhiễu số học. Không đọc test labels/metrics. Chỉ xác nhận runner hiện tại, không khẳng định byte identity với runner G1 lịch sử hoặc nâng bundle khỏi `DEVELOPMENT_ONLY`. | [T13 v2 report](../artifacts/v6/research/g0-t13-reproducibility-v2/report.md), [summary](../artifacts/v6/research/g0-t13-reproducibility-v2/summary.json), [manifest](../artifacts/v6/research/g0-t13-reproducibility-v2/manifest.json), [lineage contract](../artifacts/v6/research/g0-t39-t13-lineage-v1/report.md) |
| T14 PASS? | `PASS_V6` cho Mongo/API read-only trên local fixture và Olist: principal chỉ có role Mongo `read`, phép insert bị mã 13 từ chối. Browser W3 mở được một chi tiết qua pseudonymous reference; UI hiển thị shipment, item, payment, review, không lộ source order ID và để SHAP là chưa có khi không có prediction. T22 keyset traversal riêng xử lý tie/null, không ID trùng/mất. Đây chưa phải release-bundle parity. | [T14 report](../artifacts/v6/research/g2-t14-readonly-mongo-v1/report.md), [T22 report](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md), [W2/W3 browser acceptance](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md) |
| T15 PASS? | PASS cho E10-lite và E10 full hiện hành: Spark/pandas cùng input/tác vụ; E10 full chạy ×1/×2/×5/×10, ba lượt/engine/scale, parity số nguyên đúng và lineage ổn định. Phạm vi local một máy; dữ liệu nhân bản là tải tổng hợp, không phải quan sát độc lập; không chứng minh scale-out | [E10-lite report](../artifacts/v6/research/e10-lite-v1/report.md), [E10 repeated report](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md), [manifest](../artifacts/v6/research/e10-repeated-current-20261219-v2/manifest.json) |
| T16 PASS? | PASS trên synthetic regression: cùng order còn `RIGHT_CENSORED` trước `purchase_time + H`, mature ở đúng biên và vào `S_A` nếu delivery/review đủ điều kiện. T08 cohort audit riêng | [T16 report](../artifacts/v6/research/g0-t16-horizon-maturity-v1/report.md), [T08 report](../artifacts/v6/research/g0-t08-temporal-split-v1/report.md) |
| T17 PASS? | PASS trên synthetic: immature, missing review trong H, delivery sau H và chưa quan sát delivery có nhãn null, reason/count riêng; test candidate không đọc nhãn | [T17 report](../artifacts/v6/research/g0-t17-censoring-v1/report.md) |
| T18 PASS? | PASS cho audit exposure được tái chạy và hash khớp: overlap recorded 8.478/25.844; gồm membership tái dựng là 8.750/25.844. Lịch sử người xem metric/quyết định không có, nên vẫn `partially_exposed`, không gọi `untouched` | [T18 report](../artifacts/v6/research/g0-t18-test-exposure-v1/report.md) |
| T19 PASS? | PASS_WITH_DOCUMENTED_SCOPE: bốn biến thể E14 có cùng 13.558 test IDs/nhãn; A_core vector 35 cột qua Scenario A contract và khớp điểm E1. ETA ablation giữ cùng cohort, chỉ thêm 2 chiều. A_extended kiểm tra theo 8 trường allowlist, chiều và hash code; vector one-hot đầy đủ không được lưu, E3 grouped ablation vẫn P1. Test `partially_exposed`, protocol `draft`. | [T19 report](../artifacts/v6/research/g0-t19-feature-tier-v1/report.md), [audit JSON](../artifacts/v6/research/g0-t19-feature-tier-v1/t19_audit.json) |
| T20 PASS? | PASS_WITH_DOCUMENTED_SCOPE: E8/E9 đối soát hai cutoff trên toàn bộ 25.844 test orders; các nhóm giao/review và partition khớp, label ngoài S_A null. 16 trường hợp có bằng chứng không giao trong H gồm 11 thấy sau H tại cutoff và 5 ngày giao chỉ có trong archive muộn; 5 trường hợp cũng thuộc unknown as-of. E8 Python runner hash đã drift nên audit artifact, không phải rerun byte-identical. Test `partially_exposed`, protocol `draft`. | [T20 report](../artifacts/v6/research/g0-t20-selection-bias-v1/report.md), [audit JSON](../artifacts/v6/research/g0-t20-selection-bias-v1/t20_audit.json) |
| T21 PASS? | PARTIAL_V6: T11/T12 + W3 fixture xác nhận lineage score/SHAP; test focused lineage/cache 15 passed. Cache key đổi theo đủ 4 trường; pair persisted khớp được reuse và mismatch tái tính cả cặp. Chỉ technical fixture G1 `DEVELOPMENT_ONLY`; browser và bundle release chưa kiểm tra. Bài integration cũ còn fail assertion calibration “Platt Scaling” trước phần lineage. | [T21 report](../artifacts/v6/research/g0-t21-lineage-audit-v1/report.md), [W3 G1 fixture](../artifacts/v6/research/g2-w3-g1-http-v1/report.md) |
| T22 PASS? | PASS_TECHNICAL_FIXTURE: HTTP fixture qua 4 trang, tie `order_id ASC`, null-last, điểm sai lineage bị hạ null, M0 loại review 3 sao; denominator 7/5, không trùng/mất ID, cursor đổi filter trả 400. Hai cursor regression pass. Browser W2 xác nhận risk-sort qua bốn trang đầu của `LEGACY_RUN`; bundle V6 release và các trang UI còn lại chưa nghiệm thu. | [T22 report](../artifacts/v6/research/g0-t22-risk-ranking-v1/report.md), [HTTP fixture](../artifacts/v6/research/g2-w2-fixture-http-v1/report.md), [tests](../api/tests/test_risk_cursor.py), [W2/W3 browser smoke](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md), [risk-sort acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md) |
| T23 PASS? | PARTIAL_V6: R chỉ nhận train/`val_tune`/`val_calibrate`, không có test; 9 hàng nhãn/coverage khớp G0 cũ, bổ sung provenance và mẫu số, 45 hàng phân phối số, 534 hàng nhóm. Chưa có nhật ký chứng minh EDA không tác động quyết định sau khi test đã lộ; thiếu category/ZIP và báo cáo toàn tập sau khóa. | [T23 report](../artifacts/v6/research/g0-t23-development-eda-v1/report.md), [audit](../artifacts/v6/research/g0-t23-development-eda-v1/t23_audit.json) |
| T24 PASS? | PASS_SYNTHETIC: 7 ca kiểm tra review trước/bằng/sau giao, đúng biên H, review sau H có/không quan sát tại `t_eval`, và giao sau H. Chỉ review sau giao trong H vào S_B; nhãn ngoài S_A giữ null. Regression tập trung 1 passed; không xác minh timezone hoặc event order dữ liệu nguồn. | [T24 report](../artifacts/v6/research/g0-t24-review-delivery-v1/report.md), [audit](../artifacts/v6/research/g0-t24-review-delivery-v1/t24_audit.json), [regression](../04_ml/tests/test_v6_t24_review_delivery.py) |
| T25 PASS? | PASS_TECHNICAL_FIXTURE: hai regression Spark pass; 4 order fixture được giữ, null/empty array, phần tử null và struct thiếu khóa không tạo item/payment giả; 2 item và 2 payment hợp lệ được đếm, trùng `(order_id, order_item_id)` bị từ chối. Có integration check trên order-feature builder; chưa đo malformed arrays trên toàn snapshot hoặc chạy full Mongo/Spark ETL. | [T25 report](../artifacts/v6/research/g0-t25-child-arrays-v1/report.md), [audit](../artifacts/v6/research/g0-t25-child-arrays-v1/case_results.json), [regression](../02_spark/tests/test_v6_t25_child_arrays.py) |
| T26 PASS? | `PASS_WITH_RETROSPECTIVE_OWNER_DECISIONS`: preflight chọn H=60 là H ngắn nhất đạt coverage ≥90%, ≥500 positive mỗi split và đủ hai lớp; counts khớp membership từng `t_eval`. Owner đã duyệt cutoff proxy và timestamp handling assumption cho retrospective reporting; không xác nhận snapshot completion hoặc source timezone. 8/12 trường lịch sử có evidence; 4 trường còn lại được chốt như quyết định hồi cứu, không phải historical preregistration. G1/E1 không ghi commit ID thực thi; SHA audit tìm thấy content candidate `f3aef1d...` khớp 16/16 file nhưng không chứng minh worktree/time. Protocol chính thức vẫn `draft`; test `partially_exposed`. | [T26 report](../artifacts/v6/research/g0-t26-horizon-gate-v1/report.md), [audit](../artifacts/v6/research/g0-t26-horizon-gate-v1/t26_audit.json), [lock audit lịch sử](../artifacts/v6/research/protocol-lock-readiness-20261218-v1/report.md), [owner decision](../artifacts/v6/research/protocol-owner-decision-20261218-v1/decision.json), [code commit audit](../artifacts/v6/research/protocol-code-commit-reconstruction-v1/report.md) |
| T27 PASS? | PASS_WITH_DOCUMENTED_SCOPE: hai cohort H60 đều phân hoạch rời nhau từ n_all=25.844 theo disposition và selection-group; các tổng khớp E8, T20, E9 independent parser, nhãn chỉ non-null trong S_A. Test historical vẫn `partially_exposed`, protocol `draft`; năm archive delivery sau cutoff nằm ở nhóm unknown as-of và cũng có evidence trong view phụ, không cộng chéo hai view. | [T27 report](../artifacts/v6/research/g0-t27-delivery-partition-v1/report.md), [audit](../artifacts/v6/research/g0-t27-delivery-partition-v1/t27_audit.json), [partition table](../artifacts/v6/research/g0-t27-delivery-partition-v1/delivery_partition.csv) |
| MongoDB, PySpark và R V6 chạy được trong scope hiện hành? | VERIFIED theo phạm vi đã đo: Mongo/source/read-model lineage qua crosswalk Chương 2; Q1–Q7 full snapshot qua PySpark; bundle R current-lineage có report và session info. E12 MongoDB read reconciliation cũng PASS cho các output được kiểm tra. | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [Q1–Q7 Chương 3](../artifacts/v6/research/ch3-spark-queries-20261218-v1/report.md), [bundle R Chương 4](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), [E12 repaired lineage](../artifacts/v6/research/e12-j1-j4-repaired-f35607e5ab324790989cc982bf8697b0-v4/report.md). Giới hạn: đây không phải protocol-locked independent evaluation. |
| T28 PASS? | PARTIAL_V6: Commerce loader fail-closed trên protocol draft/chưa khóa, gate thiếu/FAIL, path traversal và hash sai; regression API 11 passed trên fixture synthetic. G1 thực tế vẫn `DEVELOPMENT_ONLY`, protocol `draft`, chưa có release manifest; checkout tiếp tục `EXPERIMENTAL`, không có trạng thái `SERVING_PARITY_PASS`. Chưa nghiệm thu bundle `EVALUATED_V6` thật. | [T28 report](../artifacts/v6/research/g0-t28-release-gate-v1/report.md), [audit](../artifacts/v6/research/g0-t28-release-gate-v1/t28_audit.json), [gate design](../artifacts/v6/research/g2-release-gate-v1/report.md) |
| W1–W4 có dữ liệu V6 và ghi denominator? | PARTIAL: W1/W4 browser rendering và W2/W3 core flows đã được xác nhận trên Researcher workspace; số mẫu số/provenance và W4 E1/E8 run/hash/timestamp hiện rõ. W2 risk-sort được kiểm tra qua bốn trang đầu trên `LEGACY_RUN`. W1 API cache isolation và UI polling đã qua fixture/build; generation swap thật qua browser và release-bundle parity vẫn mở. Protocol `draft`, test `partially_exposed`, bundle `DEVELOPMENT_ONLY`. | [W1/W4 browser acceptance](../artifacts/v6/research/g2-w1-w4-browser-acceptance-20261218-v1/report.md), [W1 generation-cache acceptance](../artifacts/v6/research/g2-w1-generation-cache-acceptance-20261218-v1/report.md), [W1 generation-refresh follow-up](../artifacts/v6/research/g2-w1-generation-refresh-20261218-v1/report.md), [W2/W3 browser smoke](../artifacts/v6/research/g2-w2-w3-browser-acceptance-20261218-v1/report.md), [W2 risk-sort acceptance](../artifacts/v6/research/g2-w2-risk-sort-browser-acceptance-20261218-v1/report.md), [W1 report](../artifacts/v6/research/g2-w1-kpi-provenance-v1/report.md), [W4 report](../artifacts/v6/research/g2-w4-research-panel-v1/report.md) |
| E10-lite output parity & số đo? | VERIFIED; parity 0 sai lệch, 3 lần đo mỗi engine, local `local[2]` | [E10-lite report](../artifacts/v6/research/e10-lite-v1/report.md) và manifest |
| T29 PASS? | PASS_WITHIN_MVP_SCOPE: account `ADMIN + RESEARCHER` mở được Admin source-review và Research Orders 96.478 dòng; pure `ADMIN` bị deny Research đúng policy. T42 kiểm tra thêm assignment/role lifecycle. Đây không phải exhaustive runtime coverage của mọi route/permission trong thiết kế T29. | [RBAC browser acceptance v2](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) |
| T30 PASS? | PASS cho các ca hiện có trong isolated runner: sản phẩm khả dụng, SKU không tồn tại và số lượng 0/âm/vượt tồn bị chặn (5/5 checks mang nhãn T30); không chứng minh mọi thao tác catalog/admin. | [Runner T30–T35 41/41](../artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T31 PASS? | PASS cho quote/giỏ ở hai khách hàng và hai ca từ chối tổng giá do client sửa (2/2 checks mang nhãn T31); acceptance còn trong sandbox isolated, không phải cổng thanh toán thật. | [Runner T30–T35 41/41](../artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T32 PASS? | PASS cho retry/idempotency và tranh chấp tồn 1 đơn vị trong runner isolated: exactly one confirmed/one cancelled, tồn ghi nhận đúng một lần, same-key trả cùng đơn và thay payment-method với key cũ bị conflict (14/14 checks mang nhãn T32). Không phải benchmark concurrency tải lớn. | [Runner T30–T35 41/41](../artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T33 PASS? | PASS cho isolated real-order sandbox webhook: 10/10 checks gồm chữ ký sai, amount sai, callback hợp lệ, đối soát order/payment/event, replay cùng event id idempotent và payload đổi bị từ chối. Không dùng PSP live. | [T33 replay acceptance](../artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T34 PASS? | PARTIAL_V6: runner isolated chặn giao trước khi ship; focused transition regressions kiểm tra version/history/audit/outbox và stale update; T42 đi qua ship→deliver. Chưa có exhaustive runtime acceptance cho mọi nhánh cancel/refund/retry. | [Runner T30–T35 41/41](../artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json), [T34 regressions](../artifacts/v6/commerce/g0-t34-order-state-v1/report.md), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) |
| T35 PASS? | PASS_WITHIN_MVP_SCOPE cho các luồng đã kiểm tra: từ chối non-owner, review trước giao và score không hợp lệ; T42 xác nhận review sau giao cùng replay idempotent. Không suy rộng thành kiểm thử mọi chính sách review nhiều lần. | [Runner T30–T35 41/41](../artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json), [T35 regressions](../artifacts/v6/commerce/g0-t35-review-eligibility-v1/report.md), [T42](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) |
| T36 PASS? | PASS cho runtime lưu risk-attempt history và synthetic fail-open/retry: mất scorer không làm checkout thất bại; chưa chứng minh chất lượng score hoặc inference bằng bundle `EVALUATED_V6`. | [T36 current acceptance qua crosswalk](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [T36 fail-open audit v4](../artifacts/v6/commerce/g0-t36-fail-open-v4/report.md) |
| T37 PASS? | PASS_TECHNICAL_FIXTURE cho feature-version contract/fail-closed/parity; chưa có online score acceptance với bundle đã đánh giá, nên không là release parity. | [T37 audit v2](../artifacts/v6/commerce/g0-t37-feature-parity-v2/report.md), [T11/T12 parity](../artifacts/v6/research/g0-t11-spark-api-parity-v1/report.md) |
| T38 PASS? | PASS_WITHIN_MVP_SCOPE: browser/MVP evidence xác nhận Admin risk queue/detail và Staff chỉ xem summary trong phạm vi assignment; fixture không xác nhận dự báo đúng hay độ phủ mọi trang/risk score. | [Commerce MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md), [Commerce browser acceptance](../artifacts/v6/commerce/g0-commerce-browser-acceptance-20261217/report.md) |
| T39 PASS? | PARTIAL_WITH_SOURCE_FIXTURES: source/API guards và synthetic regressions phân tách Olist Research scope với `COMMERCE_DEMO`, từ chối đưa nhãn hậu nghiệm vào checkout. Crosswalk v10 xác nhận boundary RBAC hiện hành; live online cohort reconciliation chưa được kiểm tra. Không dùng fixture để tuyên bố E19 đã chạy hoặc Olist test bất khả xâm phạm trước mọi đường dữ liệu. | [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [T39 isolation audit v2](../artifacts/v6/commerce/g0-t39-research-commerce-isolation-v2/report.md) |
| T40 PASS? | VERIFIED trong checklist MVP cho các luồng đã chạy: ownership/RBAC, audit, token scope, webhook/privacy và Mongo reader allowlist. Không phải audit bảo mật production toàn diện; backup/incident response/deployment perimeter không được nghiệm thu ở đây. | [Commerce MVP checklist](Commerce_MVP_V6_Chot_2026-12-17.md), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md), [T42 E2E](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json) |
| T41 PASS? | **Tách hai gate:** focused API regressions/source review có giới hạn về completion marker, provenance và maturity; bài Spark kiểm tra biên maturity bị skip vì thiếu Java, live Mongo/PySpark reconciliation chưa xác minh. Do đó technical guard chưa được coi là nghiệm thu đầy đủ. T41 tổng thể là `BLOCKED_REFERENCE`, ngoài scope MVP: chưa có baseline V3 có thẩm quyền, R output khớp/calendar attestation hoặc eligible live H=60 cohort; không báo AP/Brier online và E19 giữ `NOT_EVALUABLE_YET`. | [T41 maturity guards](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md), [T41 reference readiness](../artifacts/v6/commerce/g0-t41-v3-reference-readiness-v1/report.md), [MVP scope](Commerce_MVP_V6_Chot_2026-12-17.md) |
| T42 PASS? | PASS cho một isolated sandbox E2E: checkout → pay → assign → ship → deliver → review cùng receipt/order/payment; inventory, event/audit, correlation, Staff scope/redaction và role lifecycle reconcile, `error_count=0`. Một run trên fixture một SKU, không bảo đảm tải/production. | [T42 current run](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json), [Crosswalk Chương 2 v10](../artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10/report.md) |
| T43 PASS? | PASS_TECHNICAL_FIXTURE: 8/8 checks trên pinned read-only development fixture; checkout hai item/hai seller → `OrderPlaced` scoring → Admin list/detail, Staff scope/redaction và monitoring reconcile. Điểm giữ `EXPERIMENTAL`, online quality `NOT_EVALUABLE_YET`; không thay release parity hoặc T41/E19. | [T43 latest report](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json), [runner](../scripts/smoke_commerce_risk_fixture.py) |

**Kết luận khi chưa đủ bằng chứng:** `NOT_READY_FOR_FINAL_EVALUATION`. Khi đạt gate nhưng test exposed, dùng `READY_FOR_RETROSPECTIVE_REPORTING`, **không** ghi `INDEPENDENT_VALIDATION_PASS`.

## I6. Audit mức sẵn sàng khóa protocol (18/12/2026)

Audit metadata/hash hiện trạng đối chiếu G0, G1, E1 và blocker packet T26. Tám trong mười hai trường lịch sử có ứng viên được artifact hiện hữu hỗ trợ. Chủ đề tài đã duyệt bốn trường còn lại cho báo cáo hồi cứu lúc 18/12/2026 22:42:43 ICT. Như vậy I6 đủ quyết định để hoàn tất Chương 6 trong phạm vi retrospective reporting; điều này không biến các trường thành bằng chứng lịch sử, preregistration, hay independent validation.

| Trường | Giá trị/ứng viên có bằng chứng | Bằng chứng và giới hạn |
|---|---|---|
| `calibration_policy` | Platt trên `val_calibrate`; identity nếu score hằng hoặc fit suy biến | E1 `evaluation_protocol.json`; mô tả hành vi của run đã chạy. |
| `decision_threshold_rule` | Score tại ranh giới 5% trên `val_calibrate` | E1 `evaluation_protocol.json`; ghi nhận hồi cứu. |
| `feature_contract_hash` | `657d9a6b81bd5bffa3edef0912fecd53183c44d3ae63d82e9cc3b900cf428e02` | Hash feature contract khớp G0 manifest. |
| `hyperparameter_budget` | Candidate grid trong G1 protocol manifest | Chỉ chứng minh budget của development run hiện có; không hồi tố thành preregistration. Xem [acceptance](../artifacts/v6/research/protocol-lock-readiness-20261218-v1/acceptance.json). |
| `seed` | `42` | G1 protocol manifest; seed bootstrap trong E1 cũng là 42. |
| `selection_metric` | `AP_low` trên `val_tune`; hòa tuyệt đối thì lấy cấu hình xuất hiện trước | G1 protocol manifest; ghi nhận lựa chọn của development run. |
| `split_manifest_hash` | `bd5bbb8150c13337494707055545ab646c65be8ff772a8f3783152f73fe79c4f` | Hash split manifest khớp G0 manifest. |
| `topK_primary` | `0.05` | G0 protocol manifest và E1 cùng ghi K chính 5%. |

**Quyết định phạm vi đã có của chủ đề tài:** E19 gom cohort theo tháng bằng `America/Sao_Paulo`; Olist dùng một read scope chung đã duyệt; RBAC Research yêu cầu role `RESEARCHER` (tài khoản cần đồng thời `ADMIN + RESEARCHER` khi làm cả hai nhiệm vụ); và MVP kỹ thuật không bắt buộc bundle `EVALUATED_V6`. E19 giữ `NOT_EVALUABLE_YET` vì snapshot cố định không thể tạo cohort live mới đủ H=60 trong thời gian dự án. Các quyết định này đã được ghi ở phần tương ứng của đề cương và tiến độ, nhưng **không** xác nhận timezone của timestamp CSV Olist, không tạo hold-out độc lập và không phải phê duyệt khóa protocol.

**Ranh giới của readiness audit:** 8/12 là số trường có ứng viên được bằng chứng lịch sử hiện có hỗ trợ; bốn trường còn lại được chủ đề tài chấp thuận rõ như assumptions/signoff hồi cứu, không được tính là historical evidence. Follow-up audit so khớp hash code G1/E1 với Git tree và tìm thấy commit content trùng (`f3aef1d...`, 16/16 file). Manifest lịch sử không lưu commit ID lúc chạy, nên không chứng minh worktree/time. Xem [code audit](../artifacts/v6/research/protocol-code-commit-reconstruction-v1/report.md) và [owner decision record](../artifacts/v6/research/protocol-owner-decision-20261218-v1/decision.json).

Bốn trường từng là blocker được chốt như sau; chỉ hai dòng đầu là giả định/phương án cho báo cáo hồi cứu:

1. `t_observation_end`: `2018-09-02T23:59:59`, được duyệt làm **retrospective coverage proxy**, không phải ngày xác nhận snapshot cuối cùng.
2. `timezone_policy`: `preserve_source_calendar_naive`, được duyệt làm **quy tắc xử lý**; không attests timezone nguồn. Cohort E19 tiếp tục dùng riêng `America/Sao_Paulo`.
3. `approved_by`: `Project owner (explicit approval via conversation)`.
4. `approved_at`: `2026-12-18T22:42:43+07:00`; đây là phê duyệt hồi cứu, không phải tiền đăng ký.

Audit I6 lịch sử không đọc test labels/metrics và không đổi protocol. Sau owner approval, bốn trường đã được quyết định cho báo cáo hồi cứu. Giữ `protocol_lock_status=draft` vì không có tiền đăng ký trước khi test được nhìn; báo cáo E1/E9 vẫn retrospective và test `partially_exposed`. Tài liệu này không gọi kết quả là `MEASURED_V6` độc lập hoặc validation online. T41 vẫn `BLOCKED_REFERENCE`, E19 vẫn `NOT_EVALUABLE_YET`.

**Quyết định chủ đề tài — 18/12/2026 22:19 ICT (đã được cập nhật):** tại thời điểm đó giữ `draft` và chờ owner review.

**Phê duyệt owner — 18/12/2026 22:42:43 ICT:** duyệt gói hồi cứu đề xuất ở trên. Phê duyệt áp dụng cutoff proxy, timestamp handling assumption và signoff cho báo cáo hồi cứu; không xác nhận snapshot completion/timezone nguồn, không tạo preregistration và không đổi test exposure. Chi tiết: [decision record](../artifacts/v6/research/protocol-owner-decision-20261218-v1/decision.json).

Bằng chứng máy đọc được: [report](../artifacts/v6/research/protocol-lock-readiness-20261218-v1/report.md), [acceptance](../artifacts/v6/research/protocol-lock-readiness-20261218-v1/acceptance.json), [manifest/hash](../artifacts/v6/research/protocol-lock-readiness-20261218-v1/manifest.json), [runner](../04_ml/audit_v6_protocol_lock_readiness.py).

---

# PHỤ LỤC J. NHẬT KÝ THAY ĐỔI V4 → V5

| Phản biện V4 | Sửa trong V5 | Đầu ra/kiểm thử mục tiêu |
|---|---|---|
| Chưa khóa H/cutoff/maturity | Bổ sung preflight và gate G1, phiếu I1/I2, không tự điền số | `temporal_feasibility.csv`, T26 |
| Test legacy đã được dùng | Giữ số audit kế thừa, phân biệt lock & independence, quy tắc retrospective | Phụ lục F/I, T18 |
| Selection bias và đơn giao sau H | Thêm phân hoạch cohort, `DELIVERED_AFTER_H`, E8 tất cả đơn đủ H | §2.4.5, §4.2.2, T27 |
| Snapshot A_core còn giả định | Quy định bằng chứng từng feature, chỉ nói "tái dựng" checkout | §3.4.6, E14/T19 |
| W2/W3 và SHAP lệch version | Regression test parity và phát hành fail-closed | §5.5.4, T21/T22/T28 |
| Rủi ro đếm item rỗng | Không dùng `count(*)` sau `explode_outer` để đếm item | §2.5, §3.3.1, T25 |
| P0 quá dàn trải | Phân lớp P0-GATE, P0-ML, P0-STAT/SYSTEM; RQ2/H2 chỉ kết luận nếu P1 chạy | §1.8, §7.2, §7.6 |
| Thiếu benchmark tối thiểu Big Data | Thêm E10-lite cùng tác vụ, parity, đo I/O/memory | §6.3.4, §7.4.8 |
| Chưa có kết quả mô hình V5 | Giữ `TBD` và `MEASURED_V5` chờ thực nghiệm thật; bổ sung mẫu release | §7.4, Phụ lục I |
| Quartile chưa khóa | Bảo lưu cảnh báo SJR/JCR theo năm/nhóm ngành | §1.3, §6.4 và tài liệu tham khảo |

**Bản V5 là đặc tả để triển khai và nghiệm thu có thể kiểm chứng, không phải tuyên bố rằng đã chạy lại pipeline, đã đóng tất cả lỗi hoặc đã đánh giá test độc lập.**

**Ghi chú lịch sử:** Phần J lưu quyết định đã thực hiện khi biên soạn V5; các phụ lục K–M sau đây là nội dung mới V6.

---

# PHỤ LỤC K. ĐẶC TẢ KIẾN TRÚC E-COMMERCE MVP V6 — GIAO DỊCH ĐẦU CUỐI VÀ TÍCH HỢP AI

> **Phạm vi:** Đây là bản thiết kế để bổ sung vào repository hiện có, không phải xác nhận các dịch vụ mới đã được triển khai. Kế thừa nguyên trạng các kết quả/giới hạn offline của V5; các chức năng Commerce cần có log E16–E18 và T29–T42 trước khi công bố PASS.

## K1. Kiến trúc mục tiêu — phân tách rõ giao dịch, nghiên cứu và AI

```mermaid
flowchart TD
  C[Customer Web: React / TypeScript] --> G[Commerce API / Gateway]
  A[Admin Web] --> G
  G --> AU[Auth / RBAC]
  G --> CAT[Catalog + Inventory]
  G --> ORD[Cart + Checkout + Order]
  G --> PAY[Payment Adapter - Sandbox]
  G --> REV[Delivery + Review]
  CAT --> DB[(Commerce MongoDB)]
  ORD --> DB
  PAY --> DB
  REV --> DB
  ORD --> OUT[(Transactional Outbox)]
  OUT --> WRK[Risk Scoring Worker]
  WRK --> FC[Feature Contract A_core + OOD Gate]
  FC --> AI[XGBoost Serving - Immutable Bundle]
  AI --> RISK[(Risk Assessments)]
  RISK --> A
  DB --> BATCH[PySpark Batch ETL]
  BATCH --> R[R Statistics + Monitoring]
  OLIST[(Olist Research MongoDB)] --> SP[PySpark Research ETL]
  SP --> TRAIN[Offline ML + R + Test Protocol]
  TRAIN --> BUNDLE[(Approved Model Bundle)]
  BUNDLE --> AI
```

**Ý nghĩa ranh giới:**

1. **Commerce** quyết định việc tạo đơn, tính tiền, thanh toán và kho. Điểm AI không được tham gia commit giao dịch.
2. **ML offline** chỉ được phát hành bundle từ run đã lưu manifest, không ghi trực tiếp vào payment hoặc inventory.
3. **Risk worker** chỉ đọc snapshot tại `OrderPlaced`, kiểm tra `feature_contract_version` rồi lưu score/thất bại. Có thể chạy retry sau mà không làm biến đổi checkout snapshot.
4. **Analytics** đọc Commerce DB qua tài khoản chỉ đọc hoặc export; PySpark xử lý batch ở P0. Nếu tương lai chọn Kafka, chứng minh luồng vận hành mới trước khi tuyên bố streaming.
5. **Tài khoản/PII** của khách mới ở miền Commerce và không được đổ thẳng vào tập Olist nghiên cứu hoặc các log SHAP công khai.

## K2. Phạm vi sản phẩm, vai trò và mức ưu tiên

| Module | MVP P0-C | Mở rộng P1-C | Không làm ở P0 |
|---|---|---|---|
| Identity | đăng ký, login/logout, Customer/Staff/Admin/Researcher roles, owner/assignment checks, role grant/revoke có audit | email verification, password reset | SSO enterprise |
| Catalog | tìm kiếm, lọc, phân trang, ảnh, chi tiết sản phẩm, giá theo currency | review aggregation, gợi ý | multiple sellers |
| Inventory | tồn kho, cập nhật quản trị, reservation/commit/release | multi-warehouse | đồng bộ ERP thực |
| Cart | item/quantity, tính tổng ước lượng, persist theo user | guest cart merge | recommendation engine |
| Checkout | xác nhận địa chỉ, ship, snapshot giá, idempotency | promotion/coupon nâng cao | checkout qua nhiều seller |
| Payment | sandbox gateway + webhook + retry/fail/cancel/refund demo | provider thật sau security/legal review | tự xử lý card/CVV |
| Fulfillment | state machine chuẩn, shipping status, admin cập nhật, review sau delivered | carrier API | định vị vận chuyển trực tiếp |
| Analytics/AI | order risk shadow mode, Admin risk queue, metadata bundle, coverage | streaming, drift/online quality, model registry UI | tự động từ chối đơn bằng AI |
| Research | E1–E15 offline như V5; MongoDB/PySpark/R và kết quả thật | extended baselines | coi KPI bán hàng là ML metric |

**Lựa chọn kiến trúc:** Ưu tiên kiểm tra các service đã tồn tại trước khi viết mới. Nếu backend hiện là microservices, giữ ranh giới service hiện có; nếu quá phức tạp để bảo đảm transaction, modular monolith với MongoDB và adapter là phương án MVP chấp nhận được. Không được đổi kiến trúc theo trào lưu mà bỏ qua bất biến thanh toán/tồn kho.

## K3. Thiết kế MongoDB Commerce tối thiểu

| Collection | Khóa và trường cốt lõi | Bất biến/chỉ mục chủ đạo |
|---|---|---|
| `commerce.users` | `user_id`, `email`, `password_hash`, `roles`, `created_at`, `status` | unique email canonical; không lưu plaintext password |
| `commerce.products` | `product_id`, `sku`, `title`, `price_minor`, `currency`, `status`, `category`, `images[]` | SKU unique; giá theo đơn vị nhỏ nhất |
| `commerce.inventory` | `sku`, `available_qty`, `reserved_qty`, `version` | qty ≥ 0; update có điều kiện/transaction |
| `commerce.carts` | `cart_id`, `user_id`, `items[]`, `updated_at` | một giỏ active theo policy, giới hạn số lượng |
| `commerce.orders` | `order_id`, `user_id`, `items_snapshot[]`, `amounts`, `currency`, `state`, `order_ts`, `history[]`, `idempotency_key`, `fulfillment_assignment{staff_id/team_id,assigned_by,assigned_at,expires_at,revoked_at,version}` | unique `(user_id,idempotency_key)`; snapshot bất biến theo version; assignment chỉ active trước `expires_at`, chưa bị revoke và khớp Staff/team membership hiện hành; index assignment/status để truy vấn scope Staff |
| `commerce.payments` | `payment_id`, `order_id`, `provider`, `sandbox`, `provider_ref`, `status`, `amount_minor`, `currency`, `processed_events[]` | unique provider event/ref; không lưu thẻ |
| `commerce.shipments` | `shipment_id`, `order_id`, `carrier`, `status`, `estimated_delivery_at`, `delivered_at` | thứ tự sự kiện; dữ liệu hậu nghiệm không xuất hiện tại A |
| `commerce.reviews` | `review_id`, `order_id`, `user_id`, `score`, `review_answer_ts`, `comment` | kiểm tra quyền từ order đã giao, score 1..5 |
| `commerce.outbox_events` | `event_id`, `aggregate_id`, `type`, `payload`, `created_at`, `published_at`, `attempts` | unique event_id; retry, DLQ/status log |
| `commerce.risk_assessments` | `order_id`, `source_system`, `as_of`, `model_id`, `bundle_hash`, `feature_version`, `status`, `score`, `reason` | một assessment theo `(order_id,model_id,as_of,feature_version)` nếu policy idempotent |
| `commerce.audit_events` | `event_id`, `actor_id`, `action`, `target_id`, `at`, `reason`, `correlation_id` | append-only; có retention và phân quyền |
| `commerce_customers.identity_role_audit` | `actor_id`, `subject_id`, `role`, `action`, `roles_before/after`, `reason`, `occurred_at`, `correlation_id` | append-only trong transaction với đổi role và thu hồi session; Mongo runtime role chỉ cho insert |

**Không gộp collection Commerce vào collection Olist `orders_raw`**. Có thể dùng MongoDB cùng instance cho demo, nhưng phải có namespace, user/role và backup khác nhau. Việc xuất dữ liệu để làm analytics chỉ chứa các trường được phép và có metadata `source_system=commerce`.

Role ứng dụng (`USER`/Customer, `STAFF`, `ADMIN`, `RESEARCHER`) và MongoDB service roles là hai lớp khác nhau. Người dùng cuối truy cập MongoDB qua API; chỉ service identity mới nhận principal database với collection/action tối thiểu. Không dùng role `readWrite` của database làm thay thế cho kiểm tra quyền ở endpoint hoặc ownership/assignment ở từng order.

### K3.1. Ví dụ `Order` — chỉ là schema minh họa

```json
{
  "order_id": "sample-commerce-order",
  "source_system": "commerce",
  "customer_id": "sample-user",
  "state": "PENDING_PAYMENT",
  "currency": "VND",
  "amounts": {
    "items_minor": 250000,
    "shipping_minor": 20000,
    "discount_minor": 0,
    "tax_minor": 0,
    "total_minor": 270000
  },
  "items_snapshot": [
    {"sku": "SKU-EXAMPLE", "qty": 1, "unit_price_minor": 250000}
  ],
  "idempotency_key": "example-key",
  "placed_at": null,
  "payment_status": "PENDING",
  "shipment_status": "NOT_SHIPPED",
  "research_label": null
}
```

Các giá trị giá/SKU ở trên là **dữ liệu giả minh họa**, không phải giao dịch hay sản phẩm đang tồn tại. `placed_at` phải được gắn từ clock server khi tạo đơn thực; không tự gán thời điểm từ client làm sự thật. Đồng tiền dùng đúng trong website thực tế; cần audit chuyển miền Olist BRL→Commerce VND trước khi inference.

### K3.2. Ví dụ `RiskAssessment` — không suy ra xác suất online đã được kiểm chứng

```json
{
  "order_id": "sample-commerce-order",
  "source_system": "commerce",
  "scenario": "A_core",
  "model_id": null,
  "bundle_hash": null,
  "feature_version": null,
  "feature_snapshot_hash": null,
  "as_of": null,
  "status": "NOT_SCORED",
  "raw_score": null,
  "calibrated_score": null,
  "population_note": "Model trained on Olist delivered-and-reviewed cohort",
  "online_validation_status": "UNVALIDATED",
  "reason_code": "MODEL_BUNDLE_NOT_DEPLOYED"
}
```

Trong vận hành, mọi score thành công phải đi kèm `model_id` thực, `bundle_hash`, snapshot hash và thời điểm. Nếu chưa có model V6 được xác minh, để score null thay vì lấy model M0 legacy rồi gọi là V6.

## K4. Máy trạng thái đơn hàng, thanh toán và tồn kho

```text
Order:
  CART --quote + place--> PENDING_RESERVATION
  PENDING_RESERVATION --stock-held--> PENDING_PAYMENT
  PENDING_RESERVATION --stock-or-price-rejected--> CANCELLED
  PENDING_PAYMENT --payment-succeeded + consume-stock--> CONFIRMED
  PENDING_PAYMENT --payment-failed + release-stock--> PAYMENT_FAILED
  PENDING_PAYMENT --payment-unknown/reconcile--> PENDING_PAYMENT
  CONFIRMED --ship--> SHIPPED --deliver--> DELIVERED
  CONFIRMED --cancel--> CANCELLATION_PENDING --refund + restore-stock--> CANCELLED
  DELIVERED --customer-review--> DELIVERED (review là tài nguyên riêng)

Payment sandbox:
  No transaction -> SUCCEEDED | FAILED
  SUCCEEDED -> REFUNDED

Inventory reservation:
  AVAILABLE -> RESERVED -> CONSUMED -> RESTORED (sau hoàn tiền)
                         -> RELEASED (sau kết quả thanh toán thất bại)
```

**Quy tắc:**

1. `CONFIRMED` yêu cầu kết quả thanh toán thành công từ Payment backend và Catalog đã ghi nhận trừ tồn. Tích hợp PSP bên ngoài phải xác minh phản hồi/webhook theo hợp đồng provider.
2. Order ghi đơn chờ giữ tồn trước, sau đó worker gọi Catalog theo `order_id`. Catalog giữ tồn bằng transaction trong database của mình. Sau khi Catalog xác nhận, Order ghi `PENDING_PAYMENT` và `OrderPlaced` trong cùng transaction Order.
3. Timeout, mất kết nối hoặc phản hồi chưa xác định giữ nguyên `PENDING_PAYMENT` và lượt giữ tồn. Worker đọc lại Payment theo mã đơn trước khi thử tiếp. Catalog trả tồn đúng một lần sau khi Payment xác nhận thất bại. Webhook của PSP bên ngoài phải xử lý replay theo khóa sự kiện provider.
4. Review 1–5 sao chỉ được nhận từ owner order đã `DELIVERED` và tuân policy số review (MVP một review mỗi đơn; multi-review là P1). Không dùng nội dung review để chấm `A_core` cho đơn đã từng đặt.
5. Không định nghĩa refund/cancel thiếu chính sách: nếu MVP chưa có hoàn tiền thật, mô phỏng trong sandbox và hiển thị trạng thái/chứng từ minh bạch.

## K5. Trình tự checkout và tích hợp scoring

```mermaid
sequenceDiagram
  actor User as Customer
  participant Web as Storefront
  participant API as Commerce API
  participant DB as MongoDB Order
  participant Cat as Catalog Service
  participant PSP as Payment Service Sandbox
  participant Worker as Risk Worker
  participant ML as XGBoost API
  participant Admin as Admin Dashboard
  User->>Web: Confirm checkout
  Web->>API: POST /api/user/checkout/quote
  API->>Cat: Read current offers and availability
  API-->>Web: Quote + totals + ETA
  Web->>API: POST /api/user/orders + Idempotency-Key
  API->>DB: Commit PENDING_RESERVATION + OrderCreated
  API-->>Web: order_id + checkout state
  API->>Cat: Worker reserves stock by order_id
  Cat-->>API: Reservation confirmed
  API->>DB: Commit PENDING_PAYMENT + OrderPlaced
  API->>PSP: Read or simulate payment by order_id
  alt Payment result known
    PSP-->>API: SUCCEEDED or FAILED
    API->>Cat: Consume or release stock by order_id
    API->>DB: Record the verified status
  else Payment result unknown
    API->>DB: Keep waiting and schedule reconciliation
  end
  DB-->>Worker: OrderPlaced event via outbox poll/transport
  Worker->>ML: A_core snapshot + bundle version
  alt valid feature mapping and bundle
    ML-->>Worker: risk + model_id + metadata
    Worker->>DB: Upsert RiskAssessment(EXPERIMENTAL)
  else timeout/OOD/mismatch
    Worker->>DB: Upsert RiskAssessment(UNAVAILABLE + reason)
  end
  DB-->>Admin: New order and risk status
  Web-->>User: Order/payment status independent of AI
```

**Thời điểm:** `OrderPlaced` xảy ra khi order đã commit, trước mọi dữ liệu phản hồi khách và giao hàng. Nếu event worker chạy muộn sau thanh toán, **feature snapshot vẫn là giá trị tại OrderPlaced**, không lấy status/payment hiện tại để đưa vào A_core. Không bảo đảm event bus đúng một lần; thiết kế là *at-least-once + idempotent consumers* khi có retry.

## K6. Hợp đồng ánh xạ Olist `A_core` → dữ liệu Commerce

| Feature research | Nguồn Commerce tại checkout | Điều kiện chấp nhận | Fallback |
|---|---|---|---|
| `purchase_month`, `purchase_weekday` | `orders.placed_at` server time | timezone policy nhất quán | lỗi snapshot → UNAVAILABLE |
| `customer_state`, `customer_zip` | address snapshot do người mua nhập | vùng/ZIP phù hợp từ điển train; không tự map bang Việt Nam thành bang Brazil | `OOD_GEO` / unavailable |
| `items_total_price` | `Σitems_snapshot.unit_price_minor×qty` | quy đổi đơn vị/currency phải có mapping được chứng minh; **không giả định tương đương BRL** | `OOD_CURRENCY` |
| `freight_total` | shipping quote đã xác nhận ở checkout | giá trị cùng định nghĩa với feature train | missing/coverage flag |
| `item_count` | sum qty hoặc dòng item theo chính định nghĩa Olist train | khóa rõ count-of-lines vs count-of-quantities | fail contract nếu sai nghĩa |
| `seller_count` | số seller theo order | MVP một cửa hàng thường =1; variance khác train | ghi drift/coverage, không tạo seller giả |
| `est_days` | ETA đã hiện cho khách nếu có | tính theo checkout + estimated delivery; có test bỏ estimate | missing flag / `A_core_without_estimate` nếu bundle tương ứng tồn tại |
| `review_score` / `delivery_days` | nguồn hậu nghiệm | **CẤM tuyệt đối** tại A_core | reject request |

**Nguyên tắc chuyển miền:** V6 không tự tạo số chuyển đổi VND→BRL, không dùng location Brazil giả hoặc seller count giả chỉ để nhận được risk score. Có thể tạo một mẫu **compatible sandbox** giả lập cấu trúc Olist để kiểm tra inference kỹ thuật, nhưng phải đánh dấu `SIMULATED_INPUT` và tách hẳn khỏi đơn Việt Nam thực. Việc chấm Commerce thật chỉ được bật khi mapping hợp lý và được phê duyệt; nếu không, admin hiển thị `risk_status=UNAVAILABLE/OOD`, nhưng ecommerce vẫn hoạt động.

## K7. Giao diện khách hàng và Admin — tiêu chuẩn nghiệm thu trực quan

| Trang | Tác vụ buộc hoạt động | Thất bại phải được thể hiện |
|---|---|---|
| C1. Authentication | login/registration/logout; điều hướng theo role | sai credentials, session hết hạn |
| C2. Catalog | list/search/filter, giá/currency/tồn kho | sản phẩm không có/ẩn |
| C3. Cart | add/remove/update qty; render tổng ước lượng | sold-out, invalid qty |
| C4. Checkout/payment | snapshot order, tạo payment sandbox | double submit, payment fail/timeout |
| C5. Order history/detail | chỉ order của user, receipt và trạng thái | forbidden khác user |
| C6. Shipping | theo dõi order progression qua dữ liệu backend | không có shipment, status chưa cập nhật |
| C7. Reviews | score 1–5 cho đơn đã giao | submit trước delivery hoặc trùng policy |
| W1. Overview | Olist research KPI **và** Commerce KPI tách nguồn | không trộn denominator |
| W2. Risk queue | source filter, sorting risk descending & null last | phiên bản model/score cũ hoặc chưa có |
| W3. Order detail | score, explanation, model hash, audit; thông tin hậu nghiệm tách vùng | mismatched bundle phải fail-closed |
| W4. Research panel | protocol, metrics, report/CI, historical vs current | không gán `MEASURED_V6` cho legacy |

**Dữ liệu hiển thị:** Risk score của Commerce giai đoạn đầu là *experimental ranking*, không hứa với khách rằng họ “sắp chấm điểm xấu”. Admin có thể ưu tiên kiểm tra vận chuyển; mọi thao tác thực tế phải có audit log và chính sách công bằng phù hợp.

## K8. Bộ triển khai và kiểm soát môi trường

- **Local/sandbox:** web, Commerce API, MongoDB (cấu hình thực sự hỗ trợ transaction nếu dùng), payment sandbox emulator/PSP adapter, background worker, Research API/ML bundle, Redis tùy chọn. Compose và seed tài khoản demo chỉ cho môi trường test.
- **Secrets:** sử dụng biến môi trường/vault, không commit mật khẩu/token/PSP secret. Tài khoản MongoDB API theo least privilege, Research read-only với nguồn Commerce.
- **Observability:** structured logs có request ID/order ID/correlation ID nhưng loại trừ địa chỉ chi tiết, token, thông tin thanh toán. Có metrics tỷ lệ checkout failure, webhook retry, queue lag, AI timeout, model mismatch, risk unavailable và DB errors.
- **Backup/restore:** diễn tập snapshot dữ liệu sandbox, công bố RPO/RTO mục tiêu nếu vận hành thật, không chỉ lưu JSON giả lập.
- **Security/Privacy:** phân quyền người mua, mã hóa kênh, chống rate abuse, retention/delete chính sách rõ; review nội bộ trước kết nối thanh toán thật.
- **Khả năng mở rộng:** Kafka, Spark Structured Streaming, Redis và multi-seller là phần mở rộng sau khi luồng giao dịch tối thiểu đúng và có nhu cầu đo được.

## K9. Tổ chức mã nguồn đề xuất (không khẳng định đã tồn tại)

```text
commerce/
  web/                  # React/Next-like storefront tùy nền hiện có
  backend/
    auth/
    catalog/
    inventory/
    cart/
    checkout/
    orders/
    payment_adapter/
    shipping/
    reviews/
    outbox/
    risk_integration/
    admin/
  tests/
    e2e/
    api/
    contract/
    concurrency/
research/
  ...                   # Giữ các thư mục 01_ingest, 02_spark,
                        # 03_r_analysis, 04_ml đã có ở root nếu phù hợp
artifacts/v6/
  research/             # cohort, protocol, metrics, test-exposure
  commerce/             # sandbox E2E logs, security/stock/payment reports
  ai_integration/       # mapping, parity, model hash, OOD, fail-open
```

Không buộc di chuyển thư mục nghiên cứu hiện có; sơ đồ trên là cấu trúc logic. Khi triển khai phải đối chiếu với repo đang sử dụng, tránh tạo duplicate routes hoặc duplicate order/payment source of truth.

---

# PHỤ LỤC L. HỢP ĐỒNG API, SỰ KIỆN VÀ RELEASE GATES — COMMERCE V6

## L1. API Commerce và điểm tích hợp dự kiến

> Đường dẫn sandbox dưới đây theo gateway và [OpenAPI trong repo](../contracts/openapi/). Webhook của PSP và endpoint experiments là điểm tích hợp dự kiến.

| Method & path | Ai được gọi | Request quan trọng | Đầu ra/điều kiện |
|---|---|---|---|
| `POST /api/auth/register` | guest | email, password, tên | hồ sơ khách, không lộ hash/token trong log |
| `POST /api/auth/login` | registered | credentials, portal | session có thời hạn, role hợp lệ |
| `POST /api/admin/accounts/{account_id}/roles` | Admin có `identity.roles.manage`, subject khác actor | role đích, grant/revoke, lý do, thời hạn nếu có | chỉ cấp/thu hồi `STAFF`/`RESEARCHER`, không cấp `ADMIN`; ghi audit và revoke session/refresh token của subject ngay |
| `GET /api/user/catalog/products` | public | bộ lọc, cursor | sản phẩm và tồn khả dụng, có giới hạn page size |
| `GET /api/user/catalog/products/{product_id}` | public | product id | giá BRL và tồn khả dụng theo SKU |
| `GET /api/user/cart`, `PUT/DELETE /api/user/cart/items/{sku}` | customer | SKU và số lượng khi cập nhật | giỏ hàng theo chủ sở hữu |
| `POST /api/user/checkout/quote` | customer | address_id | báo giá có hạn, phí giao, ETA và tổng tiền BRL |
| `POST /api/user/orders` | customer | quote_id, payment_method, `Idempotency-Key` | order_id, giá snapshot và trạng thái xử lý; retry an toàn |
| `GET /api/admin/products` | Admin có `catalog.manage` + `inventory.manage` | bộ lọc/phân trang | danh mục quản trị gồm số tồn, số đang giữ và số khả dụng |
| `GET /api/admin/products/options` | Admin có `catalog.manage` | — | danh mục và người bán hợp lệ cho form tạo sản phẩm |
| `POST /api/admin/products` | Admin có `catalog.manage` + `inventory.manage` | tên, category, seller, giá BRL minor-unit, tồn đầu, lý do | tạo product/listing/offer/inventory nguyên tử; id/SKU do server sinh; ghi audit |
| `PATCH /api/admin/products/{product_id}` | Admin có `catalog.manage` | tên kỳ vọng, tên mới, lý do | đổi tên product cùng denormalized listings/offers, kiểm tra optimistic name và revision cache; ghi audit |
| `PATCH /api/admin/products/offers/{sku}` | Admin có `catalog.manage` | `expected_price_version`, giá/hiển thị, lý do | cập nhật riêng một seller offer; tăng `price_version` để quote cũ bị từ chối; ghi audit |
| `GET /api/admin/products/{product_id}/audit` | Admin có `catalog.manage` + `inventory.manage` + `audit.read` | product_id | tối đa 50 sự kiện tạo/đổi tên product và cập nhật offer, gồm tồn khởi tạo |
| `PATCH /api/admin/inventory/{sku}` | Admin có `inventory.manage` | `expected_on_hand`, `delta`, lý do | cập nhật nguyên tử có kiểm tra concurrency; không âm tồn/giảm dưới số đang giữ; audit append-only |
| `GET /api/admin/inventory/{sku}/audit` | Admin có `inventory.manage` + `audit.read` | SKU | tối đa 50 điều chỉnh mới nhất; không cho sửa/xóa audit |
| `POST /api/admin/orders/{order_id}/assignment` | Admin có `fulfillment.assignment.manage` | action `assign|revoke`, `staff_id`, `expires_at`, lý do | xác minh tài khoản STAFF active; assignment một nhân viên có hạn; transfer/revoke làm mất quyền nhân viên cũ ngay và ghi audit |
| `GET /api/staff/orders`, `GET /api/staff/orders/{order_id}` | Staff có `order.read_assigned` | cursor, order_id | truy vấn chỉ assignment active; trả tên/số liên hệ người nhận, địa chỉ/chỉ dẫn giao và SKU/tên/số lượng; không trả customer ID/profile, giá/payment, cart hoặc lịch sử order |
| `POST /api/staff/orders/{order_id}/{action}` | Staff có `order.read_assigned` + `fulfillment.transition_assigned`, assignment active | order_id, action `ship` hoặc `deliver` | assignment được kiểm tra lại trong cập nhật trạng thái nguyên tử; ghi actor/role/audit; không cancel/refund |
| `GET/PUT /internal/payments/{order_id}`, `POST /internal/payments/{order_id}/refund` | Order Service; token HMAC `aud=payment`, scope lần lượt `payment.status.read`, `payment.intent.write`, `payment.refund`; TTL tối đa 60 giây | order_id; số tiền, BRL và phương thức mô phỏng khi PUT | tra cứu, tạo kết quả thanh toán hoặc hoàn tiền theo mã đơn; không gọi trực tiếp từ trình duyệt/customer |
| `POST /payments/webhooks/provider` | sandbox PSP | JSON event + `X-Sandbox-Signature: t=<unix>,v1=<HMAC-SHA256>` trên raw body | xác minh chữ ký và cửa sổ 5 phút, đối chiếu số tiền/transaction, khử trùng `provider_event_id`; runtime acceptance vẫn cần log T33 |
| `GET /internal/payments/webhooks/security-monitoring` | Order Service; token HMAC `aud=payment`, scope `payment.webhook_monitor.read` | token scope theo route | số lần webhook bị từ chối trong 24 giờ và tối đa 10 reason/correlation/body-size summaries; không đọc payload/chữ ký |
| `GET /api/user/orders`, `GET /api/admin/orders` | customer/admin theo route | cursor, bộ lọc trạng thái cho Admin | khách xem đơn của mình, Admin theo RBAC |
| `GET /api/user/orders/{order_id}`, `GET /api/admin/orders/{order_id}` | owner/admin theo route | order_id | chi tiết, lịch sử, thanh toán và giao hàng |
| `GET /api/admin/orders/{order_id}/events` | Admin | order_id | event IDs, event time/type, aggregate version và correlation ID; không trả payload |
| `GET /api/admin/orders/{order_id}/audit` | Admin | order_id | transition, actor ID/role, time và correlation ID; không trả địa chỉ hay payload đơn |
| `POST /api/admin/orders/{order_id}/{action}` | Admin | `ship`, `deliver` hoặc `cancel` | chuyển trạng thái hợp lệ, hủy có hoàn tiền trước xuất hàng |
| `POST /api/user/orders/{order_id}/reviews` | owner sau delivered | 1–5 sao và bình luận tùy chọn | review_id, review_answer_ts; từ chối khi chưa đủ điều kiện |
| `GET /api/admin/risk-assessments`, `GET /api/admin/orders/{order_id}/risk` | Admin | status, page/limit hoặc order_id | Bộ chấm điểm và trạng thái của đơn Commerce, điểm giảm dần và giá trị null ở cuối danh sách |
| `GET /api/staff/orders/{order_id}/risk-summary` | Staff có `risk.read_assigned_summary` và assignment đang hiệu lực | order_id | chỉ `risk_status`/reason code đã duyệt; không calibrated score, SHAP hay lịch sử risk ngoài nhiệm vụ |
| `GET /api/admin/monitoring` | Admin | — | operational order/risk/outbox counts, retry lag and mature review-label coverage; no online prediction-quality metric |
| `POST /internal/commerce-risk/score` | Risk worker có service identity/token đúng audience/scope | snapshot `A_CORE_CHECKOUT_V1` | Điểm thử nghiệm hoặc lý do từ chối, chỉ từ bundle có SHA-256 đã cấu hình |
| `GET /admin/source-manifests/current` | Admin có `research.source.approve` | — | metadata/counts/SHA-256 của candidate; không trả raw order |
| `POST /admin/source-manifests/{run_id}/approve` hoặc `/revoke` | Admin có `research.source.approve` | SHA-256 kỳ vọng, lý do | CAS cập nhật registry/manifest, ghi audit; trả 409 nếu candidate hoặc trạng thái đã đổi |
| `GET /admin/source-manifests/audit` | Admin có `audit.read` | giới hạn 1–200 | lịch sử review mới nhất, append-only trong Mongo |
| `GET /orders`, `/stats`, `/experiments`, `/xai/*`, `/quality/*` | `research.read` (`RESEARCHER`; Admin phải được gán thêm role đó) | protocol/source/run filters | metadata, kết quả và Olist view giả danh theo allowlist; không raw PII/detail/export tùy ý |
| `POST /predict`, `/explain/*`, `/spark/*`, `/mapreduce/*` và route chạy job tương đương | `research.run` trong namespace được cấp | protocol/run parameters đã validate | chỉ chạy job trên dataset/view được duyệt; không thay cấu hình release, ghi Commerce hoặc mở rộng data scope |

Order→Payment có thêm route scope `payment.events.read` cho `GET /internal/payments/{order_id}/events`. Token hết hạn sau tối đa 60 giây; xoay khóa riêng thu hồi toàn bộ token đang lưu hành. Order→Catalog có scope riêng cho offer lookup và từng route ghi reservation; Order→Analytics risk chấm điểm và xem bundle cũng có scope riêng. Order, Catalog và Analytics→Customer session đều dùng token theo issuer riêng; Customer không còn nhánh chấp nhận khóa chung.

**HTTP status:** Quy ước `400/422` input lỗi, `401` chưa xác thực, `403` không có quyền, `404` không tồn tại/không được phép tiết lộ, `409` conflict inventory/idempotency/state, `429` rate limit, `5xx` lỗi máy chủ. Trả cùng mã `correlation_id` trong log và phản hồi an toàn. Response không chứa dữ liệu nhạy cảm hoặc stack trace.

## L2. Mẫu contract cho sự kiện `OrderPlaced`

```json
{
  "event_id": "c3778cfe-bbbd-4903-9132-8a82221bf419",
  "event_type": "OrderPlaced",
  "schema_version": 1,
  "aggregate_version": 2,
  "order_id": "8a48cfbc-fdd6-438c-9ac6-e163887bdc8e",
  "occurred_at": "2026-12-14T03:00:00Z",
  "correlation_id": "a64ea386-f722-407a-adea-33758c77733b",
  "payload": {
    "snapshot_version": "A_CORE_CHECKOUT_V1",
    "placed_at": "2026-12-14T03:00:00Z",
    "source_system": "commerce_demo",
    "input_kind": "COMMERCE_DEMO",
    "currency": "BRL",
    "items_total_minor": 25000,
    "shipping_minor": 1200,
    "item_count": 1,
    "seller_count": 1,
    "estimated_delivery_at": "2026-12-21T03:00:00Z",
    "customer_state": "SP",
    "customer_zip_prefix": "01001"
  }
}
```

Ví dụ theo [schema `commerce.orders.v1`](../contracts/events/commerce.orders.v1.schema.json). Order ghi event trong cùng transaction chuyển đơn sang `PENDING_PAYMENT`. Snapshot dùng bang và tiền tố ZIP. Địa chỉ đầy đủ cần quyền truy cập đơn. Mốc E17 kiểm thử và version hóa mapping từ `A_CORE_CHECKOUT_V1` sang feature contract của model bundle.

## L3. Data contracts và compatibility gate

| Gate | Điều kiện chấp nhận | Trạng thái nếu không đạt |
|---|---|---|
| `CURRENCY_MATCH` | currency và scale giá tương thích feature train, hoặc mapping có căn cứ | `OOD_CURRENCY` |
| `GEO_COMPATIBLE` | mã địa lý nằm trong miền/bộ mã có căn cứ, không gán vùng giả | `OOD_GEO` |
| `FEATURE_COMPLETE` | tất cả trường bắt buộc đủ; cột tùy chọn có missing policy đúng | `FEATURE_INCOMPLETE` |
| `AS_OF_VALID` | thời điểm feature không sau `OrderPlaced` | `INVALID_AS_OF` |
| `MODEL_BUNDLE_MATCH` | hash/feature version/transform/calibration thống nhất | `MODEL_VERSION_MISMATCH` |
| `NO_LEAKAGE` | không có review/payment outcome/delivery actual hoặc eligibility hậu nghiệm | `FORBIDDEN_FEATURE` |
| `ONLINE_VALIDATION` | chưa có dữ liệu kiểm chứng online | giữ nhãn `EXPERIMENTAL` dù scoring technically successful |

Khi không đạt gate, `risk_assessments` vẫn được ghi với `status=UNAVAILABLE` và `reason_code`, để tách thất bại tương thích dữ liệu khỏi thất bại HTTP. Không nên trả số giả `0.5` cho các trường hợp unknown vì sẽ làm sai ranking và calibration.

## L4. Test scenarios bắt buộc theo yêu cầu nghiệp vụ

| Scenario | Điều kiện ban đầu | Hành động | Expected result | Test ID |
|---|---|---|---|---|
| Happy path | user valid, tồn kho 2, sandbox sẵn sàng | checkout→webhook success→ship→deliver→review | 1 order, 1 payment state, kho cập nhật, 1 review owner, logs nhất quán | T29–T35/T42 |
| Double checkout | 1 giỏ + 1 idempotency key | gửi hai request đồng thời | không tạo 2 đơn/trừ kho 2 lần | T31/T32 |
| Oversell | tồn kho 1 | hai user checkout đồng thời | tối đa 1 reservation thành công; kho không âm | T32 |
| Modified price | frontend gửi amount thấp hơn server | checkout | server tính lại, client không ghi đè amount | T31 |
| Invalid webhook | chữ ký sai, hoặc event replay | gửi webhook | không đổi order/payment; audit/reject theo policy | T33/T40 |
| Payment fail | đã reserved stock | Payment xác nhận thất bại | đơn sang `PAYMENT_FAILED`, trả tồn một lần | T32/T33/T34 |
| Payment unavailable | đã reserved stock | Payment mất kết nối rồi hoạt động lại | giữ tồn và `PENDING_PAYMENT` đến khi đối soát được kết quả | T32/T33/T34 |
| Review before delivery | order chưa giao | POST review 1–2 sao | reject; không tạo nhãn hoặc event review | T35 |
| Cross-user access | user A truy cập order B | GET order B | deny; không rò rỉ PII | T29/T40 |
| AI timeout | scoring service down | checkout thành công | order/payment bình thường, risk UNAVAILABLE/retry log | T36 |
| Duplicate event | worker nhận `OrderPlaced` 2 lần | xử lý 2 lần | một assessment theo key version; không nhân tác vụ nghiệp vụ | T36/T37 |
| Incompatible geography/currency | order live không khớp Olist | gọi scoring | `OOD_*`/UNAVAILABLE; không gán địa lý/tiền giả | T37/T39 |
| Model mismatch | serving bundle mới, SHAP cache cũ | xem admin detail | fail-closed không hiển thị SHAP cũ | T37/T38 |
| Data source isolation | Olist + Commerce cùng instance | search risk orders | đúng filter, source metadata và denominator | T38/T39 |
| Label delayed | order mới chưa đủ H | chạy monitoring R/PySpark | label null; không báo AP live | T41 |

Các scenario phải có fixture riêng, reset state theo transaction/test namespace, tránh tương tác với dữ liệu người dùng thật. Lưu log `expected`, `actual`, `test_id`, `commit`, `duration`, `fixture_hash` và trạng thái PASS/FAIL.

## L5. Hai gói phát hành độc lập

### L5.1. `research_release_decision.md`

Trạng thái được kế thừa từ V5: `DESIGN_ONLY`, `FROZEN_PROTOCOL`, `MEASURED_RETROSPECTIVE` hoặc `MEASURED_INDEPENDENT`, `SERVING_PARITY_PASS`; yêu cầu H/cutoff/test-exposure/feature manifest, AP/CI, MongoDB–PySpark–R, T01–T28. V6 không nới điều kiện này vì có website mới.

### L5.2. `commerce_release_decision.md`

| Field | Giá trị mặc định V6 | Điều kiện chuyển đổi |
|---|---|---|
| `commerce_release_status` | `COMMERCE_DESIGN_ONLY` | E16 + T29–T35/T40/T42 PASS để thành `COMMERCE_E2E_PASS` |
| `risk_integration_status` | `NOT_VERIFIED` | Để đạt `ONLINE_INFERENCE_TECHNICAL_PASS`, E17 phải có ít nhất một đơn sandbox gắn `SIMULATED_INPUT` đi từ `OrderPlaced` tới điểm hiển thị trên Admin với đúng bundle đã đánh giá. Kiểm tra fallback trên ca timeout/OOD riêng, cùng các test T36–T39, T11/T12/T21/T22. |
| `online_model_validation_status` | `UNVALIDATED` | E19 với data đủ H và kiểm định appropriate |
| `payment_mode` | `SANDBOX_ONLY` | chuyển LIVE phải qua provider/security/legal readiness độc lập |
| `inventory_integrity` | `NOT_VERIFIED` | concurrency, idempotency và payment-failure release PASS |
| `security_status` | `NOT_VERIFIED` | T29/T38/T40 theo matrix role/action/row scope; quyền nghiên cứu và service audience; PII, webhook auth, secrets, logs, backup review và Mongo privilege runtime |
| `live_deployment_status` | `NOT_AUTHORIZED_BY_THIS_DOCUMENT` | external approvals cho payment, privacy và operations |

**Release decision rule:** Nếu E16 PASS nhưng E17 FAIL, có thể demo website Commerce **không có risk score** hoặc hiện `UNAVAILABLE`. Nếu E17 PASS nhưng E16 FAIL, không được tuyên bố website bán hàng đã sẵn sàng. Nếu E19 chưa đủ dữ liệu, không được nói AI dự báo đúng trên người dùng thực. Nếu T33/T40 không PASS, không kết nối cổng thanh toán thật.

## L6. Performance, SLO và kiểm thử phục hồi

- Lưu p50/p95 checkout, tỷ lệ lỗi 4xx/5xx, API catalog latency, event-worker delay, AI scoring latency, risk `UNAVAILABLE`, duplicate webhook, inventory conflicts. Đây là **chỉ số cần đo**, chưa có giá trị tại V6.
- Ngưỡng SLO phải được chọn theo phần cứng và quy mô thử nghiệm **trước** khi làm benchmark; không đặt ngưỡng “Redis nhanh ×5”, “PySpark luôn nhanh hơn” hoặc AI p95 tùy ý chỉ để chứng minh thành công.
- Thử restart worker khi outbox còn pending, duplicate webhook sau restart, replay event và model rollback; order/payment không đổi sai. Đo quy tắc retry/backoff và số dead-letter thực.
- Với sandbox payment, mô phỏng mất kết nối và kiểm tra order giữ `PENDING_PAYMENT` cùng lượt giữ tồn. Sau khi kết nối lại, đối soát kết quả backend rồi mới chuyển trạng thái và cập nhật tồn. Tích hợp PSP bên ngoài cần ca kiểm thử chữ ký webhook và replay riêng.
- Giữ changelog model/feature và khả năng rollback bundle nếu online risk không phù hợp; rollback AI không rollback business order hay làm mất dữ liệu đã ghi.

## L7. Theo dõi dữ liệu live sau khi đủ thời gian H

| Cohort Commerce | Mốc | Metric hợp lệ | Tuyên bố bị cấm |
|---|---|---|---|
| Mới đặt, chưa giao/chưa review | `t_order` | số đơn, score coverage, OOD, latency | Accuracy/AP trên tất cả đơn |
| Đã giao nhưng chưa đủ H | `t_delivery` | giao hàng/trạng thái, pending labels | gán review thấp=0 |
| Đã đủ H, có review | `t_order+H` trở đi | AP/Brier/top-K có điều kiện trên quần thể có nhãn, CI, prevalence | suy ra hiệu quả cho tất cả đơn mà không xét selection bias |
| Đã đủ H, không có review | `t_order+H` trở đi | số thiếu nhãn, đặc trưng khác biệt, coverage | xem như 5 sao hoặc lớp 0 |

Khi lượng dữ liệu live còn ít, báo bảng thống kê mô tả, không tự tạo AP/Brier giả. Mọi dự đoán dùng vào hoạt động hỗ trợ khách hàng phải có log và giới hạn trách nhiệm, ưu tiên đánh giá shadow mode trước can thiệp.

---

# PHỤ LỤC M. NHẬT KÝ THAY ĐỔI V5 → V6 VÀ MA TRẬN TRUY VẾT

## M1. Những nội dung V5 được giữ nguyên (không làm loãng đề tài nghiên cứu)

- 8 chương nghiên cứu, 9 tệp dữ liệu Olist, nhãn `Y_main` 1–2/3–5 và `Y_sens` 1–2/4–5; chính sách review đầu tiên, H/maturity và temporal split.
- Nguyên tắc chỉ fit preprocessing trên train; aggregate trước JOIN; kiểm tra payment/freight và nhãn canonical; `A_core/A_extended/B` theo feature-as-of.
- Giao thức AP/Recall@K/Brier/CI, matched A/B và phân tích selection bias; 5 bài báo Olist theo C1/C2/C3; tất cả số liệu legacy vẫn là legacy.
- `protocol_lock_status=draft` khi chưa có H/cutoff; test exposure phải audit và các run đã xem test báo hồi cứu nếu phù hợp.
- T01–T28 và E1–E15 không được coi là PASS/đã chạy chỉ vì V6 được tạo.
- Đã có sửa mã cho lệch ID prediction–SHAP và ranking W2; cả hai vẫn cần regression test và log hồi quy trước khi đánh dấu đã nghiệm thu.

## M2. Những nội dung mới và vị trí

| Mong muốn mở rộng | Sửa trong V6 | Bằng chứng cần có |
|---|---|---|
| Website bán hàng thực tế | §1 O8, §2.8/2.9, §5.9, Phụ lục K | E16/T29–T35/T42 |
| Checkout và thanh toán | K4/K5, L1/L4 | server-side price, idempotency, stock, webhook sandbox |
| Customer/Admin roles | §5.9.1/5.9.4, K2/K7 | auth ownership, RBAC, C1–C7 và W1–W4 |
| AI chấm đơn mới | §3.8/3.9, §5.9, K5/K6, L3 | E17, T36–T39 và parity T11/T12/T21/T22 |
| Phân tách Olist/Commerce | §2.8, §3.8, §6.6, K1/K3, L3 | namespace/source_system, T39 |
| Dữ liệu lệch miền | §3.8, K6, L3/L7 | E18 coverage/OOD/currency/geo audit |
| R/PySpark theo dữ liệu live | §3.8/3.9, §4.7, L7 | E19 khi có nhãn đủ H; không công bố AP khi chưa đo |
| Nghiệm thu độc lập | §6.2.2, §7.7, L5 | Research vs Commerce vs AI vs Online quality status |
| Kế hoạch hai luồng | K1.2, K2.2, K3 | C0–C4 song song G0–G3 |
| Mở rộng tests | §6.2.0, L4 | T29–T42 với log riêng |

## M3. Tiêu chuẩn đánh giá chất lượng V6 theo yêu cầu giáo viên

| Yêu cầu | Artifact/Phần việc | Bằng chứng tối thiểu |
|---|---|---|
| >5.000 records | Olist hơn 99 nghìn đơn theo nguồn | `source_coverage_report`, MongoDB count |
| MongoDB | raw Olist + Commerce collections | schema, index, queries, nghiệp vụ payment/inventory đúng |
| PySpark | research ETL, Q1–Q7, Commerce batch đọc nguồn mới | script/query log và output parity, E10-lite |
| R statistics | descriptive/inference từ cohort V6, optional Commerce monitoring | report effect size/CI/sessionInfo; không trộn nhãn live chưa mature |
| Repair data + prototype | R1/R2, W1–W4; Commerce C1–C7 | data quality log, API và UI end-to-end |
| Source code + evaluation | XGBoost/baselines + Commerce source + tests | commit, manifest, E1/E2/E16/E17, T01–T42 |
| Experiments/results | E1–E19 với mức ưu tiên | metric thật, CI, status, không đưa TODO thành kết quả |

## M4. Những điều không được tuyên bố từ bản V6

1. Không tuyên bố đã có website live-ready, thanh toán thật, Kafka streaming hoặc AI dự báo tốt cho tất cả khách hàng nếu chưa có bằng chứng.
2. Không gộp dữ liệu Olist Brazil với đơn Commerce khác thị trường rồi công bố AP trên một tập chung.
3. Không hiển thị score `0.5` hoặc xác suất giả khi mapping ngoài miền, model vắng mặt hoặc timeout.
4. Không cho phép dữ liệu review, giao hàng thực hoặc kết quả thanh toán phát sinh sau checkout đi vào feature `A_core`.
5. Không dùng thành công checkout/payment để thay thế bằng chứng Big Data MongoDB/PySpark/R và thực nghiệm XGBoost.
6. Không nói SHAP cho một order đến từ mô hình đó khi `model_id`/hash lệch.
7. Không khẳng định hiệu quả giảm đánh giá thấp nếu chưa có thử nghiệm can thiệp có đối chứng.
8. Không coi trạng thái bảo mật hoặc luật pháp là PASS chỉ vì dùng sandbox.

## M5. Quyết định thiết kế ở thời điểm tạo tài liệu

| Quyết định | Trạng thái V6 |
|---|---|
| Mô hình nghiên cứu chính `A_core`/XGBoost, H chưa khóa | `DESIGN_DEFINED / PROTOCOL_DRAFT` |
| Các kết quả V5 legacy | `LEGACY_RUN`, không chuyển thành `MEASURED_V6` |
| Commerce một cửa hàng, single seller MVP, payment sandbox | `COMMERCE_DESIGN_ONLY` |
| Outbox + worker là thiết kế ưu tiên P0, Kafka/Streaming P1 | `PARTIAL_V6`; success path persisted for 10 fixture orders; retry/failure behavior remains unverified |
| Online feature compatibility Olist→Commerce | `PARTIAL_V6`, descriptive E18-lite only; larger approved sample still needed |
| Online inference technical success | `PARTIAL_V6` observed with a technical fixture; release acceptance remains `NOT_VERIFIED` pending EVALUATED_V6 bundle and T36–T39 |
| Online predictive validity | `UNVALIDATED`, phụ thuộc nhãn H của E19 |
| Production payment/privacy/operations review | `OUT_OF_SCOPE_FOR_AUTOMATIC_PASS` |

**Kết luận V6:** Commerce đã chạy được 10 checkout sandbox và đường `OrderPlaced → worker → risk_assessments → Admin` bằng technical fixture; E18-lite cũng đã mô tả độ phủ trên 10 snapshot. Đây là bằng chứng tích hợp một phần, không phải nghiệm thu E16/E17, không xác nhận độ chính xác dự báo và không thay thế bundle `EVALUATED_V6`. Các gate còn lại cần log cho luồng fulfillment/review, lỗi/retry, duplicate event, isolation/ranking, miền dữ liệu thực và release model.

**KẾT THÚC ĐỀ CƯƠNG CHI TIẾT V6.0**
