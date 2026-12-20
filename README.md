# Olist Big Data Project

## Commerce

Môi trường commerce có gateway và hai frontend độc lập. Mở [Olist Shop](http://127.0.0.1:8088/shop/) để duyệt catalog và [Đăng nhập](http://127.0.0.1:8088/login) để vào cửa hàng hoặc quản trị. Gateway chỉ lắng nghe trên loopback cho môi trường demo.

Mở Docker Desktop và chạy các lệnh sau từ thư mục gốc.

```bash
.venv/bin/python scripts/configure_commerce.py
.venv/bin/python scripts/configure_olist_mongo.py
docker compose up -d mongodb
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --build
docker compose --env-file .env.commerce -f compose.commerce.yml --profile tools run --rm seed
docker compose --env-file .env.commerce -f compose.commerce.yml run --rm --no-deps --build catalog-mapreduce
python3 scripts/smoke_commerce.py
```

Seed yêu cầu các CSV nêu ở mục 2. Script dùng `product_id + seller_id` để định danh SKU, lấy trung vị giá lịch sử theo cent BRL và tạo tồn kho demo. Chạy lại giữ nguyên giá, tồn và SKU đã lưu. Kết quả JSON ghi số bản ghi nguồn, SKU hợp lệ, liên kết thiếu và SKU dùng để kiểm tra tồn bằng 1.

Đăng nhập bằng email và mật khẩu tại `/login`, rồi chọn tab Khách mua hàng hoặc Quản trị. Mật khẩu demo được tạo theo môi trường và lưu trong `.env.commerce`. Customer Service xác thực tài khoản và lưu phiên trong MongoDB. Trình duyệt giữ mã phiên trong cookie HttpOnly.

Trong bản demo local, đặt `COMMERCE_DEMO_QUICK_LOGIN=true` trong `.env.commerce` để hiện nút **Đăng nhập nhanh**. Tab Khách mua hàng dùng tài khoản User demo và tab Quản trị dùng tài khoản Admin demo. Tính năng yêu cầu gateway loopback và mặc định tắt trong Compose.

Có thể mở trang đăng nhập bằng `localhost` hoặc `127.0.0.1` trên cùng cổng gateway. Dùng `python3 scripts/smoke_commerce.py --host localhost` để kiểm tra qua hostname `localhost`.

| Site | Email | Biến mật khẩu |
|---|---|---|
| User | `ana.paula@olist.demo` | `COMMERCE_USER_PASSWORD` |
| Admin | `admin.ops@olist.demo` | `COMMERCE_ADMIN_PASSWORD` |

Admin Commerce có danh sách sản phẩm, khách hàng và đơn hàng. Các trang phân tích Olist sử dụng Analytics API cũ qua gateway có kiểm tra quyền Admin. Chạy `.venv/bin/python scripts/configure_olist_mongo.py` sau `configure_commerce.py`; script ghi URI Olist đã xác thực vào `.env.commerce` để Commerce Analytics kết nối tới Mongo Olist riêng, không cần `ANALYTICS_DB_PASSWORD` trong `.env.commerce`. Principal `analytics_service` có role collection-scoped `olist_analytics_reader`: `find` và `listIndexes` trên 36 collection Analytics đã rà soát, cùng `listCollections` ở cấp database để kiểm tra metadata/tên collection; không có quyền ghi và không đọc collection ngoài allowlist. Manifest Olist đã được duyệt; role `RESEARCHER` và authenticated read trên approved `orders` đã được xác nhận. Các artifact phân tích V6/MapReduce còn thiếu.

Analytics API cần `RESEARCH_PSEUDONYM_SECRET`, được tạo bởi hai script cấu hình trên. `RESEARCH_PSEUDONYM_NAMESPACE` cùng `DATA_VERSION` tạo phạm vi tham chiếu; hãy tăng `DATA_VERSION` khi thay snapshot Olist. Xoay secret sẽ đổi mã tham chiếu và làm cursor cũ hết hiệu lực.

Các lệnh sau xem trạng thái và xuất lại OpenAPI từ các service đang chạy.

```bash
docker compose --env-file .env.commerce -f compose.commerce.yml ps -a
.venv/bin/python scripts/export_commerce_contracts.py
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --no-deps --build catalog
```

Các hợp đồng sự kiện nằm trong [contracts/events](contracts/events). Tham khảo [đặc tả microservice](spec/olist-commerce-microservices.md) và [kế hoạch V6](spec/De_Cuong_Nghien_Cuu_Olist_V6.md).

### Checkout sandbox V6

Mở [Shop](http://127.0.0.1:8088/shop/), đăng ký hoặc đăng nhập, thêm SKU vào giỏ, chọn địa chỉ Brazil và lấy báo giá BRL. Shop có hai lựa chọn mô phỏng thanh toán thành công và thất bại. Khách theo dõi giao dịch trong [Đơn hàng](http://127.0.0.1:8088/shop/orders). Admin dùng [Đơn hàng Commerce](http://127.0.0.1:8088/admin/commerce-orders) để hủy và hoàn tiền trước giao, xuất hàng, hoặc xác nhận đã giao. Sau khi giao, chủ đơn có thể gửi một đánh giá.

Order lấy giá và phiên bản giá từ Catalog, lập báo giá có hạn 10 phút và nhận `Idempotency-Key` khi đặt đơn. Catalog giữ hoặc trả tồn kho theo mã đơn. Order ghi `OrderPlaced` vào MongoDB trong cùng transaction chuyển đơn sang `PENDING_PAYMENT` sau khi Catalog xác nhận giữ tồn. Khi Payment gián đoạn, worker giữ đơn ở trạng thái chờ và đối soát trước khi tiếp tục. Phí giao và ETA là quy tắc demo. Thanh toán và webhook chạy trong sandbox nội bộ; tích hợp PSP thật và chuyển tiếp sự kiện sang Kafka thuộc các mốc tiếp theo.

### PySpark batch analytics cho Commerce

Job batch đọc metadata từ outbox Order/Payment và trạng thái risk assessment bằng tài khoản chỉ có quyền `find` trên ba collection được allowlist. Job xuất event theo ngày, funnel tháng, coverage snapshot feature, độ phủ/latency đặt→assessment, thời gian giao→review, độ trưởng thành nhãn H=60 theo `input_kind`, và fixed-bin drift aggregates; không xuất mã đơn, định danh khách, địa chỉ, ZIP, điểm từng đơn hay payload. Batch từ chối event ID thiếu/trùng nội dung; order có source system/snapshot đặt hàng mâu thuẫn hoặc timestamp không hợp lệ bị loại có đếm, còn `input_kind` thiếu hoặc xung đột được giữ ở bucket `UNKNOWN` và không đủ điều kiện E19. Mọi cohort tháng dùng `America/Sao_Paulo`, cùng lịch địa phương với feature `purchase_month`; các thời lượng/H-window vẫn tính theo timestamp gốc. Nhãn từ `SIMULATED_INPUT`, `UNKNOWN` và `TECHNICAL_FIXTURE` không được tính vào eligible review labels. R tính PSI/SMD chỉ khi có tối thiểu 500 snapshot A_core hoàn chỉnh mỗi tháng/nguồn, `COMMERCE_DRIFT_APPROVED_INPUT_KINDS` allowlist nguồn và `COMMERCE_DRIFT_APPROVAL_REFERENCE` trỏ đến hồ sơ JSON đã duyệt, có reviewer/provenance/thời gian, `protocol_version=E19_COMMERCE_DRIFT_V3`, timezone cohort và đúng tham chiếu baseline; cả hai cấu hình để trống mặc định, `SIMULATED_INPUT` luôn bị loại. Bản so sánh chỉ mô tả, baseline G0 vẫn draft, không có traffic-light/release threshold. Trang quản trị **Giám sát Commerce** hiển thị PSI/SMD cùng mẫu số và trạng thái đủ điều kiện, chỉ dưới dạng aggregate-only; per-bin counts không được trả về UI. API chỉ đọc bảng R khi marker hoàn tất E19 v3 ghim SHA-256 của manifest và từng output, được công bố nguyên tử; R khóa writer theo run, còn API xác minh hash trên chính bytes sẽ parse và kiểm tra schema CSV trước khi hiển thị. Nguồn hiện đọc một partition cho mỗi collection; chưa đo scale-out. Kết quả mỗi lần chạy được ghi vào thư mục con riêng trong `artifacts/v6/commerce-batch/`. T41 audit generator v3 hiện bỏ qua archived E19 v1 thay vì đưa vào R v3; contract timezone đa thành phần được rà soát tại [E19 v3 source audit](artifacts/v6/commerce/g0-e19-v3-contract-audit-v1/report.md). Việc chạy batch không tự tạo bằng chứng E19 và không tính AP/Brier online.

```bash
python3 scripts/configure_commerce.py
docker compose --env-file .env.commerce -f compose.commerce.yml --profile tools run --rm --build commerce-analytics-batch
Rscript 03_r_analysis/install_packages.R
Rscript 03_r_analysis/commerce_monitoring.R artifacts/v6/commerce-batch/<run_id>
```

Thay `<run_id>` bằng thư mục do lệnh batch in ra. R ghi funnel rate mô tả với tử số/mẫu số, `r_sessionInfo.txt` và trạng thái `NOT_EVALUABLE_YET`; chỉ cập nhật kết luận chất lượng online sau khi có cohort nhãn đủ điều kiện và protocol E19.

Baseline G0 H60 train S_A v3 chỉ được tái tạo từ G0 có source lineage đã duyệt bằng `.venv/bin/python 04_ml/run_v6_commerce_reference_distribution.py`; batch ghim đúng SHA-256 baseline trong hồ sơ drift approval và manifest. Compose mount thư mục reference chỉ đọc; đặt approval JSON tại đó và cấu hình `COMMERCE_DRIFT_APPROVAL_REFERENCE=/app/commerce-reference/<approval-file>.json`. Hồ sơ mới phải ghim cả E19 v3 và `America/Sao_Paulo`; approval cũ không được tái sử dụng. Artifact không chứa ZIP-prefix hay dữ liệu từng đơn. Điều kiện và estimator PSI/SMD được ghi tại [E19 Commerce drift protocol v3](artifacts/v6/research/e19-commerce-drift-protocol-v3.md); protocol chỉ mô tả, không phải ngưỡng phát hành. Các artifact v2 được giữ làm lịch sử; không dùng `SIMULATED_INPUT` làm eligible cohort.

Chạy smoke test checkout trên một project Compose riêng. Script tạo khách và đơn thử, đồng thời dùng hết một SKU seed có đúng một đơn vị tồn kho khi kiểm thử giao hàng và review.

```bash
export COMMERCE_PORT=8090 COMMERCE_ORIGIN=http://127.0.0.1:8090
docker compose --env-file .env.commerce -f compose.commerce.yml -p olist-v6-demo up -d --wait --build gateway payment redis-lock redis-catalog
docker compose --env-file .env.commerce -f compose.commerce.yml -p olist-v6-demo --profile tools run --rm seed
```

Lệnh seed in JSON có `smoke_sku` và `smoke_product_id`; truyền đúng hai giá trị đó vào harness để nó chỉ dùng fixture một đơn vị được tạo riêng trong project Compose này:

```bash
python3 scripts/smoke_commerce_checkout.py --port 8090 \
  --sku "<smoke_sku>" --product-id "<smoke_product_id>"
```

Harness cần `.env.commerce` do `scripts/configure_commerce.py` tạo và tài khoản Admin sandbox trong cấu hình đó; không cần thêm biến secret cho Staff. Nó tạo một customer tạm, Admin cấp role `STAFF`, gán order cho tài khoản này, kiểm tra Staff chỉ thấy order được gán và thực hiện ship/deliver. Sau luồng, harness thu hồi `STAFF` và xác minh audit cùng session revocation; khi scenario lỗi, cleanup vẫn được thử trong `finally`.

Harness ghi report tại `artifacts/v6/commerce/t42-smoke-runs/<run_id>/test_report_v6.json`. Ngoài event/audit/correlation reconciliation, report ghi `staff_role_lifecycle`, `staff_assignment_verified`, `staff_scope_verified`, `staff_projection_verified` và `fulfillment_transition_actor_roles`. Smoke này tạo khách/đơn, tiêu thụ fixture SKU và cập nhật thanh toán, tồn kho, giao hàng, review; chỉ chạy với stack demo cô lập. SKU một đơn vị chỉ dùng một lần trong stack đó; nếu cần chạy lại, reset/reseed stack demo cô lập trước, không reset kho của môi trường dùng chung.
Hãy chạy từ working tree Git sạch; harness sẽ ghi `FAIL` và dừng trước mọi request nếu không xác minh được commit hoặc còn file thay đổi.

Luồng chấm điểm trực tiếp dùng cùng quy tắc provenance: chỉ `COMMERCE_DEMO` và `SIMULATED_INPUT` được nhận diện; nguồn thiếu/lạ thành `UNKNOWN`, được hiển thị riêng và scorer trả `UNAVAILABLE/UNKNOWN_INPUT_KIND` trước inference. `UNKNOWN` không được tính vào mature/eligible review hoặc E19.

### Chấm điểm thử nghiệm đơn Commerce V6

[Rủi ro đơn Commerce](http://127.0.0.1:8088/admin/commerce-risk) hiển thị kết quả từ snapshot `OrderPlaced`. Worker xử lý độc lập với thanh toán, ghi kết quả theo mã đơn và thử lại tối đa tổng cộng ba lần khi dịch vụ chấm điểm gián đoạn. Bảng quản trị sắp xếp theo điểm giảm dần, các đơn chưa có điểm nằm cuối. API và dữ liệu của màn hình này thuộc Commerce.

Cấu hình mặc định hiển thị lý do `BUNDLE_NOT_CONFIGURED`. Để kích hoạt bộ `A_core` đã đánh giá, gắn thư mục bundle chứa `model.json`, `preprocess.json`, `threshold.json` và `metadata.json` ở chế độ đọc trong Analytics API. Đặt `COMMERCE_RISK_BUNDLE_DIR` theo đường dẫn bên trong container và `COMMERCE_RISK_BUNDLE_SHA256` theo giá trị do `artifact_digest` tính. Digest là SHA-256 của JSON UTF-8 gồm tên tệp và SHA-256 từng tệp, khóa sắp xếp tăng dần và không có khoảng trắng ngoài giá trị JSON. Metadata phải khai báo `feature_tier=A_core`, `feature_version=A_CORE_CHECKOUT_V1`, `target=Y_main`, `evidence=EVALUATED_V6`, hash protocol và miền hợp lệ cho đặc trưng số. Bundle Scenario A/M0 legacy tiếp tục phục vụ các trang phân tích trước đây.

Compose hỗ trợ bind mount bundle riêng, chỉ đọc: đặt `COMMERCE_RISK_BUNDLE_HOST_DIR` là thư mục bundle trên host, `COMMERCE_RISK_BUNDLE_DIR=/app/commerce-risk-bundle` và hash tương ứng trong `.env.commerce`. Màn **Giám sát Commerce** hiển thị cấu hình bundle đang nạp, model ID, data version, loại bằng chứng và hash; điều này không thay thế nghiệm thu T36–T39. Xem [runbook vận hành và rollback bundle](docs/commerce-operations-runbook.md) trước khi đổi cấu hình.

Fixture `TECHNICAL_FIXTURE` chỉ nhận đơn có dấu `SIMULATED_INPUT`. Với project local `olist-commerce`, `.env.commerce.example` cấu hình bundle fixture và `COMMERCE_RISK_SIMULATED_INPUT=true`; Compose mount bundle ở chế độ chỉ đọc. Giao diện đánh dấu kết quả `Fixture kỹ thuật · chưa nghiệm thu`. Kết quả này không phải mô hình đã đánh giá. Đổi bundle không tính lại assessment đã lưu; cần tạo đơn mô phỏng mới để xem điểm mới. Với MVP kỹ thuật đã chốt, fixture và fail-open được chấp nhận; không yêu cầu bundle `EVALUATED_V6` và không suy ra chất lượng mô hình. Kiểm thử ánh xạ, score và calibration bằng fixture nằm trong `api/tests/test_commerce_risk.py`.

Đã đo parity kỹ thuật batch/API trên 12.541 đơn H60 `S_A` nằm trong miền số của bundle development: vector, raw probability, raw margin, calibrated score, ngưỡng và SHAP khớp; additivity SHAP lớn nhất `2,81e-6`, mọi giải thích cùng `model_id`/bundle hash với điểm. Response cũng parse qua schema Order `ScoreResult`/`RiskAssessment`. ZIP hợp lệ ngoài vocab train được map vào `other` đúng với transformer. Đây chỉ là `TECHNICAL_FIXTURE` dẫn xuất từ G1 `DEVELOPMENT_ONLY`, không phải bundle release; outbox worker end-to-end, Mongo persistence, W2/W3 trên dữ liệu thật và parity trên `EVALUATED_V6` còn chờ. Xem [báo cáo parity G2](artifacts/v6/research/g2-serving-parity-fixture-v1/report.md) và [manifest](artifacts/v6/research/g2-serving-parity-fixture-v1/g2_parity_manifest.json).

### Audit Research V6

Preflight G0 kiểm tra chín CSV, nhãn từ phản hồi hợp lệ đầu tiên, tính bảo toàn JOIN, đặc trưng `A_core` và số mẫu đủ H tại từng mốc development. Trước khi đọc dữ liệu, công cụ dùng tài khoản Mongo chỉ đọc để xác minh registry và manifest Olist cùng ở trạng thái `READY`/`APPROVED`, đối chiếu hash CSV với manifest, rồi ghi `source_run_id`, `data_version` và manifest hash vào G0. Công cụ kiểm tra lại CSV và registry trước khi xuất artifact. `--source-run-id` có thể dùng để ghim một run cụ thể. R tổng hợp cơ cấu mẫu và độ phủ nhãn theo từng tập development. Với test đề xuất, công cụ đối chiếu mã đơn với các lần chạy legacy và chỉ dùng ngày mua để tính số đơn đủ thời gian theo dõi. Snapshot hiện đã được duyệt qua luồng có thẩm quyền; G0 vẫn phải tự xác minh registry, manifest và hash đầu vào trước khi xuất artifact.

```bash
.venv/bin/python 04_ml/preflight_v6.py \
  --boundaries 2016-09-01 2017-09-01 2018-01-01 2018-05-01 2018-09-01 \
  --observation-end 2018-10-01 --horizons 30 60 90 --run-r \
  --output-dir /tmp/olist-v6-g0-dev-audit
```

Các mốc trên dùng để khảo sát. Mốc kết thúc quan sát vẫn cần căn cứ về độ phủ nguồn. Thư mục [G0 development probe](artifacts/v6/research/g0-development-probe/) có bảng nhãn và membership development, bảng đặc trưng, ma trận nguồn, kết quả R, audit overlap và manifest `draft`. Lệnh kiểm tra nhanh nhãn `04_ml/audit_v6.py --development-end 2018-05-01 --output-dir /tmp/olist-v6-label-audit` cũng xác minh manifest được duyệt và ghi lineage vào Parquet.

### Thực nghiệm A_core trên development

Chạy constant, Logistic Regression, Random Forest, Spark GBT và XGBoost trên cùng cohort development. Công cụ chọn H ngắn nhất có ít nhất 500 mẫu dương và nhãn trên ít nhất 90% số đơn đủ H ở cả ba tập development. Lần chạy sử dụng H = 60 ngày. Tiền xử lý fit trên train, chọn mô hình theo AP trên `val_tune`, rồi fit Platt và ngưỡng top 5% trên `val_calibrate`.

```bash
JAVA_HOME="$(brew --prefix openjdk@17)" SPARK_LOCAL_IP=127.0.0.1 \
  PYSPARK_PYTHON="$PWD/.venv/bin/python" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
  .venv/bin/python 04_ml/run_v6_development.py \
  --preflight-dir artifacts/v6/research/g0-development-probe \
  --output-dir /tmp/olist-v6-g1-development
```

Mốc theo dõi đề xuất là cuối ngày `2018-09-02` theo đồng hồ CSV. Từ tuần `2018-09-03`, số lượt giao và phản hồi giảm mạnh. Dữ liệu công khai mô tả ý nghĩa các trường ngày giờ nhưng chưa xác nhận múi giờ hoặc thời điểm snapshot ngừng ghi đầy đủ. Manifest vì vậy giữ `draft` và bundle đánh dấu `DEVELOPMENT_ONLY`. [Dữ liệu do Olist công bố](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) · [Từ điển trường ngày giờ](https://github.com/aduverger/olist/blob/master/data/README.md#olist_orders_dataset)

Xem [metric development](artifacts/v6/research/g1-development-h60-v1/development_metrics.csv) và [manifest](artifacts/v6/research/g1-development-h60-v1/protocol_manifest.json). Các metric sau Platt trên `val_calibrate` mô tả chính tập đã fit calibration. Các file `xgb_bundle` đã được nạp lại và đối chiếu đúng vector, điểm thô và điểm hiệu chỉnh trên 1.000 đơn development.

### Đánh giá hồi cứu A_core

Lần chạy hồi cứu sử dụng H = 60 ngày và giữ nguyên cửa sổ mua cùng các quyết định mô hình đã ghi từ development. Mốc theo dõi chính là cuối ngày `2018-09-02` theo đồng hồ CSV. Phân tích độ nhạy lùi mốc đúng bảy ngày và dùng cùng điểm dự báo. Giao thức chính thức vẫn ở trạng thái `draft`.

Chạy `freeze` để ghi hash cấu hình trước khi chạy `measure`. Lệnh đo kiểm tra hash nguồn, mã và bundle. Nó tái tạo score development của bốn baseline, nạp booster XGBoost đã lưu, rồi tính điểm trước khi dựng nhãn test. Spark chạy local với Java 17.

```bash
RUN_DIR=/tmp/olist-v6-e1-retrospective
PROTOCOL_SHA="$(.venv/bin/python 04_ml/run_v6_retrospective.py freeze \
  --g0-dir artifacts/v6/research/g0-development-probe \
  --g1-dir artifacts/v6/research/g1-development-h60-v1 --output-dir "$RUN_DIR")"

JAVA_HOME="$(brew --prefix openjdk@17)" SPARK_LOCAL_IP=127.0.0.1 \
  PYSPARK_PYTHON="$PWD/.venv/bin/python" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
  .venv/bin/python 04_ml/run_v6_retrospective.py measure \
  --g0-dir artifacts/v6/research/g0-development-probe \
  --g1-dir artifacts/v6/research/g1-development-h60-v1 --output-dir "$RUN_DIR" \
  --protocol-sha256 "$PROTOCOL_SHA"
```

[Artifact đánh giá hồi cứu](artifacts/v6/research/e1-retrospective-h60-v1/) gồm manifest đã niêm phong, phân rã cohort, AP/ROC-AUC, top-K, calibration, score từng đơn và CI paired bootstrap theo cụm khách hoặc review dùng chung. Kết quả thuộc quần thể đơn đủ H đã giao và có review. Lịch sử overlap được giữ từ G0.

### Kiểm toán sai lệch chọn mẫu E8 bằng R

[Báo cáo E8](artifacts/v6/research/e8-retrospective-h60-v1/report.md) mô tả toàn bộ cửa sổ mua của test hồi cứu. Các bảng độ phủ, SMD, điểm XGBoost và hồi quy giải thích dùng cùng cấu hình H = 60 ngày với E1. Bảng cohort giữ nhãn ML trống ngoài `S_A` và ghi riêng bằng chứng giờ giao trong dữ liệu lưu trữ.

Lệnh chạy cần Python với môi trường dự án và R 4.x. Python kiểm tra hash, đối chiếu membership và điểm đã ghi ở E1, rồi xuất Parquet. R tính thống kê từ bản CSV nén tạm của cùng bảng cohort và lưu thông tin phiên chạy. Mỗi lần chạy ghi vào một thư mục mới.

```bash
OMP_NUM_THREADS=1 .venv/bin/python 04_ml/run_v6_e8.py \
  --retrospective-dir artifacts/v6/research/e1-retrospective-h60-v1 \
  --g1-dir artifacts/v6/research/g1-development-h60-v1 \
  --output-dir /tmp/olist-v6-e8-rerun \
  --protocol-sha256 3f9074699dca837d9fc35dc3f7cddd3a11ca7bdafbd216b5aec84cd6cb2b616d
```

### So sánh Raw, R1 và R1+R2 bằng E2

[Báo cáo E2](artifacts/v6/research/e2-retrospective-h60-v1/report.md) dùng chung membership, nhãn canonical và các split V6. Raw và R1 huấn luyện cùng cấu hình XGBoost trên train, hiệu chỉnh trên `val_calibrate`. R1+R2 dùng điểm đã lưu trong E1. Khoảng tin cậy chênh AP, F1 và Brier dùng bootstrap theo cụm khách/review trên đúng các đơn test ghép cặp.

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python 04_ml/run_v6_e2.py \
  --output-dir /tmp/olist-v6-e2-rerun \
  --protocol-sha256 3f9074699dca837d9fc35dc3f7cddd3a11ca7bdafbd216b5aec84cd6cb2b616d \
  --bootstrap-replicates 1000
```

### Kiểm toán dữ liệu E9

[Báo cáo E9](artifacts/v6/research/e9-retrospective-h60-v1/report.md) đối soát nguồn CSV, review canonical, cardinality, tổng tiền, ZIP/tọa độ và coverage H theo đúng hash E1. Các dòng `repair_log.csv` đếm trường hợp thỏa quy tắc R1 trên CSV nguồn; lần chạy này không ghi dữ liệu vào MongoDB.

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python 04_ml/run_v6_e9.py \
  --output-dir /tmp/olist-v6-e9-rerun \
  --protocol-sha256 3f9074699dca837d9fc35dc3f7cddd3a11ca7bdafbd216b5aec84cd6cb2b616d
```

### Temporal so với random bằng E5

[Báo cáo E5 v2](artifacts/v6/research/e5-retrospective-h60-v2/report.md) so sánh H=60 và nhãn canonical trên test temporal với random split của cùng cửa sổ dữ liệu; cả năm mô hình đã có kết quả. Bảng theo tháng giữ riêng số mature, coverage nhãn và metric khi đủ ít nhất 200 mẫu mỗi lớp. Random train chứa nhiều đơn thuộc temporal test nên chênh lệch chỉ mô tả, không phải ước lượng độc lập về temporal decay. Test `partially_exposed`, protocol `draft`.

```bash
JAVA_HOME="$(brew --prefix openjdk@17)/libexec/openjdk.jdk/Contents/Home" \
PATH="$(brew --prefix openjdk@17)/libexec/openjdk.jdk/Contents/Home/bin:$PATH" \
SPARK_LOCAL_IP=127.0.0.1 PYSPARK_PYTHON="$PWD/.venv/bin/python" \
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 .venv/bin/python 04_ml/run_v6_e5.py \
  --output-dir /tmp/olist-v6-e5-rerun
```

### So sánh A_core và A_extended bằng E14

[Báo cáo E14](artifacts/v6/research/e14-retrospective-h60-v1/report.md) so sánh bốn biến thể A_core, A_core+ETA, A_extended và A_extended+ETA trên cùng các cohort temporal H=60. A_extended tăng AP từ 0,1804 lên 0,1864 trên test; CI 95% ghép cụm của chênh lệch AP là [-0,0022; 0,0152], nên kết quả chưa khẳng định mức tăng. ETA làm AP của A_extended giảm còn 0,1765. A_extended dùng catalog/seller/geolocation từ snapshot tĩnh, vì vậy không chứng minh các giá trị này có sẵn tại checkout. Test `partially_exposed`, protocol `draft`.

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python 04_ml/run_v6_e14.py \
  --output-dir /tmp/olist-v6-e14-rerun \
  --bootstrap-replicates 1000
```

### Audit H và chính sách review bằng E15

[Báo cáo E15](artifacts/v6/research/e15-horizon-audit-h60-v1/report.md) tái tính rule chọn H chỉ trên development rồi kiểm tra membership H=60 khớp E1. Theo rule G1, H=30 không đạt coverage nhãn tối thiểu 90%, còn H=90 thiếu 500 positive ở `val_tune`; H=60 là H ngắn nhất đạt cả hai điều kiện. Trong test H=60, first-vs-last đổi 2/13.558 nhãn (0,01%), chênh AP -0,0008 (CI 95% [-0,0026; 0,0000]). Sensitivity H=30/60/90 không dùng để chọn model. E1 test overlap với 8.478 order_id trong 32 artifact legacy đã ghi nhận; test `partially_exposed`, protocol `draft`.

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python 04_ml/run_v6_e15.py \
  --output-dir /tmp/olist-v6-e15-rerun \
  --bootstrap-replicates 1000
```

### E10-lite: tổng hợp tháng/bang bằng Spark và pandas

[Báo cáo E10-lite](artifacts/v6/research/e10-lite-v1/report.md) đối chiếu cùng aggregation trên 73.577 đơn development H=60, gồm 451 nhóm tháng mua/bang khách hàng. 2.706 ô số khớp tuyệt đối. Median read/aggregate/write là 0,2663 giây với Spark và 0,0319 giây với pandas; thời gian tạo SparkSession 1,41 giây không nằm trong số đo. Doanh thu chỉ cộng đơn có đủ giá và cước; 650 đơn thiếu một trong hai vẫn được tính vào số đơn và đánh dấu riêng. Đây là phép đo local, không dùng MongoDB và không đại diện scale-out.

```bash
JAVA_HOME="$(brew --prefix openjdk@17)/libexec/openjdk.jdk/Contents/Home" \
SPARK_LOCAL_IP=127.0.0.1 PYSPARK_PYTHON="$PWD/.venv/bin/python" \
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
.venv/bin/python 04_ml/run_v6_e10_lite.py --repeats 3 \
  --output-dir /tmp/olist-v6-e10-lite-rerun
```

### MapReduce cho bộ lọc khoảng giá

Job `catalog-mapreduce` đọc SKU đang hiển thị từ MongoDB bằng MongoDB Spark Connector. Spark dùng `flatMap` để gán mỗi SKU vào một khoảng giá trong danh mục và phạm vi người bán, rồi dùng `reduceByKey` để cộng số SKU. Kết quả được lưu vào `commerce_catalog.catalog_price_facets` và công bố khi phiên bản catalog vẫn khớp phiên bản đầu vào.

Catalog API đọc số đếm đã tính trước qua trường `price_facets`. Khi chọn một khoảng giá, Shop gửi thêm `price_band` và dùng truy vấn MongoDB có phân trang cursor để lấy các SKU phù hợp. Số đếm bao gồm SKU đang hiển thị, kể cả SKU hết hàng. Giá tính theo centavo BRL, gồm cận dưới và loại trừ cận trên.

```bash
curl 'http://localhost:8088/api/user/catalog/products?category_id=sports_leisure&sort=price_asc&price_band=50_to_100'
```

Chạy lại lệnh `catalog-mapreduce` sau khi cập nhật catalog. Trong lúc phiên bản mới chưa có số đếm, API vẫn trả danh sách và gửi `price_facets: []`. Mặc định Docker chạy Spark với bốn luồng trên một máy.

Hướng dẫn thiết lập môi trường, chạy profiling, nạp dữ liệu vào MongoDB và mở database trong MongoDB Compass trên macOS.

## 1. Cài công cụ cần thiết

Cần có Python 3, Homebrew, Docker Desktop và MongoDB Compass. PySpark cần Java 17:

```bash
brew install python openjdk@17
```

Trong terminal hiện tại, cấu hình Java:

```bash
export JAVA_HOME="$(brew --prefix openjdk@17)"
export PATH="$JAVA_HOME/bin:$PATH"
java -version
```

Nếu muốn giữ cấu hình Java cho các terminal zsh sau này, thêm hai dòng `export` trên vào `~/.zshrc`, rồi chạy `source ~/.zshrc`.

Mở Docker Desktop và chờ Docker chạy xong trước khi khởi động MongoDB.

## 2. Chuẩn bị dữ liệu

Đặt các CSV trong thư mục `dataset/` ở thư mục gốc dự án. Thư mục này bị `.gitignore` loại khỏi Git, nên khi clone repository cần tự sao chép hoặc tải dữ liệu vào đây.

Các file cần có:

- `olist_customers_dataset.csv`
- `olist_geolocation_dataset.csv`
- `olist_order_items_dataset.csv`
- `olist_order_payments_dataset.csv`
- `olist_order_reviews_dataset.csv`
- `olist_orders_dataset.csv`
- `olist_products_dataset.csv`
- `olist_sellers_dataset.csv`
- `product_category_name_translation.csv`

## 3. Tạo môi trường Python

Chạy các lệnh từ thư mục gốc `project/`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

### Cấu hình timezone cho Spark

Mọi Spark job trong dự án cần tạo session qua `02_spark/spark_session.py`. Factory này đặt `spark.sql.session.timeZone=UTC` và `spark.sql.shuffle.partitions=8` cả khi tạo session mới lẫn khi dùng lại session hiện có. Nếu `JAVA_HOME` chưa được đặt, factory tự dò OpenJDK 17 cài bằng Homebrew:

```python
from spark_session import create_spark_session

spark = create_spark_session("olist-job")
```

Khi chạy một script từ thư mục gốc, thêm `02_spark/` vào `PYTHONPATH` để import được factory:

```bash
PYTHONPATH=02_spark .venv/bin/python path/to/job.py
```

Các script local đọc Mongo dùng `MONGO_URI` từ `.env` sau khi nạp file. Pipeline ghi dữ liệu dùng writer riêng có quyền giới hạn khi đã được cấu hình; chỉ tác vụ ingest/quản trị cần quyền rộng mới dùng `MONGO_ADMIN_URI`. API luôn dùng principal chỉ đọc.

`02_spark/spark_session.py` cũng có lệnh đọc `olist.orders` và in schema. Khi MongoDB đang chạy, gọi:

```bash
.venv/bin/python scripts/configure_olist_mongo.py
set -a; source .env; set +a
.venv/bin/python 02_spark/spark_session.py
```

Spark Connector được khai báo trong Spark session và sẽ tải package Maven ở lần chạy đầu.

## 4. Khởi động MongoDB bằng Docker Compose

```bash
.venv/bin/python scripts/configure_olist_mongo.py
docker compose up -d mongodb
docker compose ps
```

MongoDB bind tại `127.0.0.1:27017`, bật authentication và giữ dữ liệu trong named volume `olist_mongo_data`. Trên volume Olist hiện có, script tạo/cập nhật `olist_root`, `analytics_service` và `source_approval_service` trước khi Compose recreate Mongo với authentication; volume dữ liệu không bị xóa. Trên volume mới, Mongo init script tạo root, principal analytics với role chỉ đọc theo allowlist 36 collection và principal review có quyền giới hạn theo collection ngay lần khởi động đầu.

Commerce có Mongo riêng cho dữ liệu Commerce. Mongo bootstrap của Commerce không còn tạo `analytics_service` trên database `olist` của volume Commerce; nếu còn account legacy, bootstrap gọi `dropUser` có điều kiện để xóa đúng user record đó. Thao tác này không drop database, volume, collection hay documents. Commerce Analytics tiếp tục dùng URI `ANALYTICS_MONGO_URI` tới Mongo Olist riêng; role `olist_analytics_reader` trên Mongo Olist không bị ảnh hưởng.

Với volume cũ, hãy để container Mongo hiện tại chạy trong lúc gọi `configure_olist_mongo.py`; script từ chối tạo credentials mới nếu volume đã tồn tại nhưng Mongo đang dừng. Sau khi script provision xong mới chạy Compose để bật auth.

Với raw collections đã nạp, `.venv/bin/python scripts/configure_olist_schema.py` audit schema và khóa catalog ở chế độ chỉ đọc; thêm `--apply` để cài validator strict cùng unique index cho `product_id`/`seller_id` sau khi dữ liệu khớp. Loader `01_ingest/load_to_mongo.py` kiểm tra khóa CSV trước khi thay collection, rồi tạo collection mới kèm validator và index.

Compose API và Commerce Analytics API dùng principal `analytics_service` với role `olist_analytics_reader`: `find` và `listIndexes` chỉ trên 36 collection Analytics đã rà soát, cùng quyền database-level `listCollections` phục vụ kiểm tra metadata/tên collection. Role này không cấp `insert`, `update`, `remove` hay quyền đọc dữ liệu ngoài allowlist; Admin Mongo Inspector cũng chỉ đếm/index collection trong allowlist. Commerce Analytics nhận `ANALYTICS_MONGO_URI` trỏ tới Mongo Olist riêng; `.env.commerce` không còn biến `ANALYTICS_DB_PASSWORD`. Mongo bootstrap của Commerce chỉ xóa có điều kiện user legacy `analytics_service` trong database `olist` của Mongo Commerce nếu còn tồn tại; thao tác không xóa database, volume hay dữ liệu. Workflow duyệt nguồn dùng kết nối riêng với principal `source_approval_service`, giới hạn quyền `find/update` trên registry/manifests và `find/insert/createCollection` trên audit collection; không dùng quyền này cho query dữ liệu đơn. `.env` giữ `SOURCE_APPROVAL_MONGO_URI` cho tiến trình trên host và `SOURCE_APPROVAL_API_URI` cho API trong Docker network (`mongodb`); Compose Commerce dùng URI `host.docker.internal` riêng trong `.env.commerce`. E12 dùng principal riêng `mapreduce_publisher_service`, chỉ có `find/insert/remove/createCollection` trên `mapreduce_results` và `mapreduce_benchmarks`; URI `MAPREDUCE_PUBLISHER_MONGO_URI` chỉ dành cho publication, còn `MONGO_URI` đọc các source/feature inputs. `/health` trả `mongo_authenticated` và `mongo_read_only_principal` cho kết nối analytics; trạng thái URI review chỉ được biết qua endpoint source-review có permission. `read_only=false` vì API có route review metadata được RBAC bảo vệ, còn kết nối Mongo analytics chỉ có quyền đọc. Mật khẩu nằm trong `.env` và `.env.commerce` (đều bị ignore), không commit vào repository. Có thể đặt `MONGO_API_URI` trong `.env` để đổi URI của API container; URI này vẫn phải dùng principal chỉ đọc. `MONGO_ADMIN_URI` trong `.env` chỉ dùng cho tác vụ ingest/quản trị cần quyền rộng. Source approval chưa đồng nghĩa Research sẵn sàng: nếu `current_source_manifest()` chưa có manifest hiện hành được duyệt, workspace tiếp tục trả trạng thái fail closed.

Trong Admin, trang **Duyệt nguồn Olist** hiển thị manifest hiện hành, collection counts và SHA-256; người có permission `research.source.approve` phải nhập lại digest cùng lý do để duyệt hoặc thu hồi. `GET /admin/source-manifests/audit` cần `audit.read`. Review chỉ nhận manifest `RAW_DATASET` ở stage `RAW_READY`/`REPAIRED`, xác minh lại digest/lineage rồi ghi audit. Trạng thái trung gian giữ registry fail-closed. Nếu tiến trình dừng giữa chừng, chỉ cùng tài khoản, action, digest và lý do ban đầu có thể tiếp tục; trường hợp không thể tiếp tục cần operator xử lý registry có kiểm soát. Thu hồi chặn request đọc mới khi registry chuyển sang trạng thái thu hồi; request đã bắt đầu có thể hoàn tất. Mongo runtime scopes đã được kiểm tra. Snapshot local `dataset/` đã được nạp; source hiện hành là run `f35607e5ab324790989cc982bf8697b0`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, stage `REPAIRED`, approval `APPROVED` (`RAW_READY` là trạng thái trước repair). Candidate/report ingest: [raw-ingest report](artifacts/v6/commerce/g0-raw-ingest-candidate-v1/report.md); Admin approval/audit: [approval report](artifacts/v6/commerce/g0-source-approval-20261217/report.md). Raw feature và bốn precompute read model đã được tạo và đối chiếu lineage/hash cho run trên; raw collections không đổi. Precompute không tạo risk score do chưa có bundle `EVALUATED_V6`. Tài khoản được chỉ định hiện có role `USER + RESEARCHER`, cấp qua Admin role lifecycle và ghi audit ([report](artifacts/v6/commerce/g0-researcher-role-grant-20261217/report.md)). Researcher dashboard API acceptance trên repaired lineage trả HTTP 200, `available=true`, một item và năm model metrics; input hashes đã được xác minh. Xem [E1 retrospective report](artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md), [E8 audit report](artifacts/v6/research/e8-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md) và [E12 benchmark report](artifacts/v6/research/e12-j1-j4-repaired-f35607e5ab324790989cc982bf8697b0-v4/report.md). Đây là bằng chứng hồi cứu; protocol vẫn draft và test partially exposed.

Candidate cùng run và source digest được duyệt lại sau khi repair. Pointer hiện tại là `READY / APPROVED / REPAIRED`; xem [báo cáo duyệt stage repaired](artifacts/v6/commerce/g0-source-approval-repaired-20261218/report.md). Researcher API và cặp E1/E8 matching-lineage đã được nghiệm thu cho MVP; xem checklist và tiến độ để biết các giới hạn nghiên cứu còn lại.

MVP gán cho mọi tài khoản có role `RESEARCHER` cùng một scope `olist-approved`; API yêu cầu scope này cho `research.read`/`research.run` và cả các permission nhạy cảm `research.order_detail`/`research.export`. Detail/export hiện không được cấp cho role nào và tiếp tục bị deny-by-default. Scope chỉ trỏ tới registry Olist toàn cục đã duyệt và các view `auto`, `orders`, `clean_orders`, `repaired`, `orders_view`; view khác hoặc manifest chưa duyệt bị chặn. Chưa có quyền theo từng tài khoản hay protocol. Scope không làm artifact legacy thành bằng chứng có lineage: `/stats/r` và `/quality/profile` đều `LEGACY_UNVERIFIED`; trang profiling hiển thị nhãn này cho người đọc. `research.read` chỉ kiểm soát quyền truy cập, không xác minh lineage của CSV profiling ([provenance audit](artifacts/v6/commerce/g0-quality-profile-provenance-v1/report.md)). Cache profiling thay đổi theo metadata file để bản ghi mới ghi đè cùng đường dẫn được nạp ngay ([cache audit](artifacts/v6/commerce/g0-quality-profile-cache-freshness-v1/report.md)). Spark History cũng được gắn nhãn `OPERATIONAL_UNSCOPED` vì thư mục event log chưa có lineage/namespace Olist; UI nêu rõ metadata này không phải bằng chứng cohort ([source audit](artifacts/v6/commerce/g0-spark-history-provenance-v1/report.md)).

Tài khoản `USER + RESEARCHER` có thể đăng nhập qua cổng **Quản trị / Nghiên cứu** để mở `/research`; đăng nhập mặc định và nút “Tiếp tục” đưa họ vào workspace Researcher. Shop Portal preview và storefront Commerce thật nhận role bổ sung, hiển thị lối vào Admin/Researcher và giữ trạng thái đăng nhập cùng nút đăng xuất cho mọi tổ hợp role. Các cổng mua hàng, hồ sơ và giao hàng kiểm tra role union; session khác USER thấy thông báo truy cập phù hợp thay vì bị gửi lại login shop. `RequireAdmin` và API vẫn từ chối quyền Admin nếu thiếu role/permission. Cổng đăng nhập không tự cấp quyền ([Researcher portal login](artifacts/v6/commerce/g0-t29-researcher-login-v1/report.md), [basename route follow-up](artifacts/v6/commerce/g0-t29-researcher-login-v4/report.md), [Shop Portal preview navigation](artifacts/v6/commerce/g0-t29-researcher-login-v5/report.md), [deployed storefront role navigation](artifacts/v6/commerce/g0-t29-researcher-login-v6/report.md), [storefront role-access guards](artifacts/v6/commerce/g0-t29-rbac-storefront-access-v1/report.md)).

Kiểm kê source hiện tại: [42 route API Research/Admin](artifacts/v6/commerce/g0-api-route-guard-coverage-v3/report.md) và [63 route Commerce đã mount](artifacts/v6/commerce/g0-commerce-service-rbac-route-audit-v15/report.md) đều không có route chưa phân loại; con số Commerce gồm 55 route trực tiếp và 8 route từ Catalog/Order `APIRouter`. API có 36 route khai báo dependency permission/service-token, 6 route handler/public policy được phân loại tường minh, 14 hợp đồng guard nhạy cảm và 6 hợp đồng RBAC permission/scope được kiểm tra. Commerce có 54 route có guard, 9 policy public/handler-gated tường minh, 38 hợp đồng guard nhạy cảm và T29 audit generator theo role union. [17 hợp đồng route/gate tại Commerce gateway](artifacts/v6/commerce/g0-commerce-gateway-rbac-v1/report.md) khớp cấu hình source. Mongo user-role bootstrap/provisioning đã được rà soát ở mức source ([T40 Mongo principal RBAC audit](artifacts/v6/commerce/g0-t40-mongo-principal-rbac-v1/report.md)); runtime `usersInfo` xác nhận `olist_analytics_reader` chỉ có `find/listIndexes` trên 36 collection, một quyền DB-level `listCollections` và không có quyền ghi hoặc role `read` rộng. `source_approval_service` vẫn giới hạn ở ba collection riêng. Manifest repaired hiện hành đã được duyệt; role Researcher và approved-order live read đã xác nhận. G0/G1/E1/E8 theo repaired lineage và E12/J1–J4 hiện có artifact; Research dashboard API trả payload khớp lineage/hash. Đây không phải nghiệm thu browser rendering, protocol độc lập hay chất lượng online. Hai probe health kế thừa mỗi service được phân loại public. Kiểm tra account status áp dụng khi `USER` xuất hiện ở bất kỳ vị trí nào trong role union, không chỉ role chính; Staff eligibility cũng kiểm tra profile khi account có role `USER`. NGINX syntax, identity/gateway/token runtime và T29 vẫn `NOT_VERIFIED`.

## 5. Tạo báo cáo profiling

```bash
.venv/bin/python 01_ingest/profile_data.py
```

Script đọc từng CSV và xuất `profile_report.csv` ở thư mục gốc. Có thể đổi thư mục dữ liệu hoặc đường dẫn output:

```bash
.venv/bin/python 01_ingest/profile_data.py --data-dir dataset --output profile_report.csv
```

### Baseline cho Giai đoạn 3 – Repair Data

Kết quả hiện tại trong `profile_report.csv`:

- `olist_geolocation_dataset`: **261.831** dòng trùng chính xác theo cả năm cột; **31** tọa độ ngoài khung giới hạn gần đúng của Brazil.
- `olist_order_reviews_dataset`: **814** dòng lặp `review_id`; **547** đơn có nhiều `review_id` khác nhau.
- `olist_orders_dataset`: **8** đơn `delivered` thiếu ngày giao.
- `olist_products_dataset`: **610** sản phẩm thiếu danh mục.
- Ngày giao sớm hơn ngày đặt: hiện đã được đo trong profiler; kết quả **0** trên **96.476** dòng có đủ hai ngày.

Việc cần tích hợp vào Repair Data:

1. Hiển thị và xử lý ngày giao sớm hơn ngày đặt (chỉ số profiling hiện có, kết quả hiện tại bằng 0).
2. Kiểm tra tổng `payment_value` có lệch tổng `price + freight_value` hay không.
3. Kiểm tra danh mục sản phẩm không có trong `product_category_name_translation`.

Lưu ý: kiểm tra tọa độ đang dùng bounding box, chưa xác định điểm nằm ngoài đa giác biên giới chính xác.

## 6. Nạp dữ liệu vào MongoDB

```bash
set -a; source .env; set +a
.venv/bin/python 01_ingest/load_to_mongo.py --mongo-uri "$MONGO_ADMIN_URI"
```

Loader dùng admin URI cho thao tác ghi và database `olist`. Full run thay thế tối đa năm collection raw mục tiêu:

- `orders`: đơn hàng cùng customer, items, payments, reviews và timestamps.
- `products`: sản phẩm cùng tên danh mục tiếng Bồ Đào Nha và tiếng Anh.
- `sellers`: thông tin người bán.
- `geo_zip`: gom tọa độ theo mã bưu chính, lưu centroid và số dòng nguồn.
- `geolocation_raw`: từng dòng geolocation gốc, giữ `source_run_id` để kiểm tra lineage.

Loader ghi theo batch 5.000 document, tạo index và kiểm tra **99.441 đơn**, **112.650 item nhúng** cùng **1.000.163 dòng `geolocation_raw`**. Timestamps trong CSV không có múi giờ; loader giữ nguyên giờ nguồn và lưu BSON Date với UTC.

Để nạp lại, thêm `--replace`. Lệnh này xóa năm collection mục tiêu (`orders`, `products`, `sellers`, `geo_zip`, `geolocation_raw`) trong database `olist` trước khi nạp dữ liệu mới:

```bash
set -a; source .env; set +a
.venv/bin/python 01_ingest/load_to_mongo.py --mongo-uri "$MONGO_ADMIN_URI" --replace
```

## 7. Xem database trong MongoDB Compass

1. Mở MongoDB Compass.
2. Chọn **New Connection**.
3. Nhập URI:

   Nhập URI `MONGO_URI` từ file `.env` local. Tài khoản `analytics_service` đọc được 36 collection trong allowlist và metadata/tên collection; không có quyền ghi hoặc đọc nội dung collection khác. URI chỉ rõ database `olist`, nên có thể kết nối trực tiếp database này thay vì dùng quyền liệt kê database.

4. Chọn **Connect**.
5. Mở database **`olist`** đã khai báo trong URI rồi chọn `orders`, `products`, `sellers` hoặc `geo_zip`. Role không cấp `listDatabases`, nên dựa vào database trực tiếp từ URI thay vì danh sách database toàn máy chủ.

Nếu `olist` chưa xuất hiện, hãy xác nhận container đang chạy bằng `docker compose ps`, chạy bước nạp dữ liệu, rồi làm mới danh sách database trong Compass.

## 8. Chạy các truy vấn aggregation mẫu

File `01_ingest/aggregation_examples.js` có 7 pipeline aggregation. Nạp URI read-only từ `.env` rồi chạy:

```bash
set -a; source .env; set +a
mongosh "$MONGO_URI" --quiet --file 01_ingest/aggregation_examples.js
```

Các truy vấn gồm số đơn theo trạng thái, xu hướng đơn theo tháng, danh mục và seller có doanh thu cao, thời gian giao hàng theo bang, phân bố review và ZIP gần São Paulo.

## 9. Mở giao diện Streamlit

```bash
.venv/bin/python scripts/configure_olist_mongo.py
set -a; source .env; set +a
.venv/bin/streamlit run 05_app/app.py
```

Mở địa chỉ local được in ra trong terminal (mặc định `http://localhost:8501`). Trang Tổng quan đọc KPI trực tiếp từ MongoDB. Kết nối MongoDB và cache client được dùng chung từ `05_app/utils/mongo.py`. Có thể chạy `main.py` thay thế; entrypoint này đăng ký rõ các trang bằng `st.Page` và `st.navigation`.

## 10. Tạo bảng đặc trưng Spark theo đơn hàng

Khi MongoDB đang chạy và đã có các collection `orders`, `products`, `sellers`, `geo_zip`, chạy:

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/features.py --orders-collection orders
```

Script chỉ lấy đơn `delivered`, nối thông tin sản phẩm, người bán và vị trí ZIP, rồi tạo một dòng đặc trưng cho mỗi đơn. Kết quả được ghi ra:

- Parquet: `02_spark/output/order_features_orders.parquet/`
- MongoDB: `olist.order_features_orders`

Có thể chọn collection nguồn khác, ví dụ bản đã sửa dữ liệu:

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/features.py --orders-collection clean_orders
```

Tên collection MongoDB mặc định gắn với nguồn: `order_features_orders` hoặc `order_features_clean_orders`, nên chạy bản Repaired không ghi đè bản Raw. Parquet cũng được lưu theo tên nguồn để hai bản cùng tồn tại. Có thể đổi thư mục Parquet hoặc tên collection đích bằng `--output-dir` và `--output-collection`.

`est_days` là số ngày từ lúc đặt đến ngày giao dự kiến. `delivery_days`, `delay_days` và `is_late` dùng ngày giao thực tế nên chỉ dành cho kịch bản B. `delay_days` là chênh lệch ngày lịch giữa ngày giao và ngày dự kiến, nên giao đúng ngày dự kiến có `delay_days = 0` và `is_late = 0`. `order_day_of_week` dùng thứ Hai = 1 đến Chủ nhật = 7. Với review, chọn bản có `answer_timestamp` mới nhất; nếu bằng nhau thì dùng `review_id` giảm dần. `low_score_m0` đánh dấu review thấp (1–2 sao = 1, 4–5 sao = 0; 3 sao = null). `low_score_m1` cũng đánh dấu review thấp là 1, còn mọi review 3–5 sao là 0. Phương thức thanh toán chính là loại có tổng `payment_value` lớn nhất; nếu hòa, chọn tên loại theo thứ tự alphabet. Cờ cùng bang để null nếu thiếu bang của người mua hoặc mọi người bán.

Trong Streamlit, mở trang **Đặc trưng đơn hàng** để xem KPI, lọc theo trạng thái giao/review và duyệt bảng MongoDB theo từng trang.

## 11. Chạy 7 truy vấn Spark SQL cho báo cáo

Sau khi đã tạo `olist.order_features_orders` (hoặc collection tương ứng cho nguồn Repaired), chạy:

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/queries.py --source orders
```

Tham số `--source` chọn collection đặc trưng cần phân tích. Script đọc `order_features_<source>`, tạo temp view `order_features`, chạy bảy truy vấn SQL và thay thế các collection kết quả:

- `agg_monthly_revenue`
- `agg_late_by_state`
- `agg_review_by_delivery`
- `agg_low_rating_by_category`
- `agg_distance_delivery_review`
- `agg_payment_mix`
- `agg_state_comparison`

Nguồn được `persist()` và `count()` một lần trước truy vấn; thời gian đọc MongoDB, thời gian thực thi SQL, thời gian ghi kết quả, tổng thời gian và số dòng được append vào `query_timings`. Truy vấn danh mục chỉ xét nhóm có ít nhất 100 review. Doanh thu tháng được tính từ `total_price + total_freight`; tỷ lệ review thấp dùng điểm 1–2 sao và danh mục của item đắt nhất trong đơn. Tỷ lệ giao trễ chỉ tính các đơn có đủ ngày giao thực tế và ngày dự kiến. Thời gian SQL được đo sau khi nguồn đã cache, đến lúc Spark materialize kết quả; thời gian ghi MongoDB được đo riêng.

Trang Streamlit **Phân tích Spark SQL** đọc các collection aggregate và hiển thị bảng, biểu đồ, thời gian đọc MongoDB, thời gian Spark SQL và thời gian ghi. Nguồn được cache trong Spark trong suốt lượt chạy để mỗi truy vấn không đọc lại MongoDB.

Trang **MongoDB** (`05_app/pages/1_MongoDB_PySpark.py`) tập trung vào một document `orders` dạng JSON, schema BSON suy ra từ document mẫu, index và số document của các collection. Trang **Phân tích Spark SQL** dành riêng cho bảy aggregate, dropdown, biểu đồ và thời gian chạy.

## Dừng MongoDB

```bash
docker compose down
```

## 12. Chạy ứng dụng FastAPI + React App

Ứng dụng Streamlit trong `05_app/` vẫn được giữ nguyên làm công cụ kiểm tra nội bộ trong lúc phát triển. Giao diện web chính đã được chuyển sang React + TypeScript (`web/`) kết nối qua API chỉ đọc FastAPI (`api/`) và cache Redis.

### Chạy phát triển trên máy local

1. Khởi động MongoDB và Redis:

```bash
.venv/bin/python scripts/configure_olist_mongo.py
docker compose up -d mongodb redis
```

> Lưu ý: Trên macOS, `mongodb` dùng Docker named volume `olist_mongo_data` để tránh lỗi phân quyền `Operation not permitted` của VirtioFS với `WiredTiger.wt`, và `redis` ánh xạ ra host tại cổng `127.0.0.1:6380` (để không xung đột nếu máy đã có Redis trên `6379`).

2. Chạy FastAPI (`http://127.0.0.1:8000`, tài liệu OpenAPI tại `/docs`):

```bash
set -a; source .env; set +a
REDIS_URL=redis://127.0.0.1:6380/0 PYTHONPATH=api .venv/bin/uvicorn app.main:app --reload --port 8000
```

3. Chạy React dev server (`http://localhost:5173`, tự proxy `/api` sang `:8000`):

```bash
npm --prefix web run dev
```

### Chạy toàn bộ bằng Docker Compose (`http://127.0.0.1:8080`)

```bash
.venv/bin/python scripts/configure_olist_mongo.py
docker compose up -d --build
```

FastAPI hỗ trợ `CACHE_MODE=redis|memory|off` (mặc định `redis` trong Docker Compose, dùng LRU TTL nội bộ khi `memory` và bỏ qua cache khi `off`).

Đăng nhập của stack nghiên cứu độc lập mặc định bị tắt. Để thử local, chỉ bật demo trên môi trường `development`/`test`: trong `.env`, đặt `AUTH_DEMO_ENABLED=true`, `APP_ENV=development`, `AUTH_DEMO_PASSWORD` thành mật khẩu demo riêng và `AUTH_TOKEN_SECRET` thành secret ngẫu nhiên tối thiểu 32 byte. Tạo secret bằng `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))'`, rồi chép kết quả vào `.env`; không đưa secret hoặc mật khẩu vào Git. Sau khi cập nhật, tạo lại API bằng `docker compose up -d --no-deps --force-recreate api`, rồi mở [Research UI](http://127.0.0.1:8080/login).

Stack này dùng cùng `AUTH_DEMO_PASSWORD` cho các tài khoản seed sau:

| Email | Quyền trong API nghiên cứu |
|---|---|
| `ana.paula@olist.demo` | `USER`, không có quyền nghiên cứu |
| `carlos.silva@olist.demo` | `USER` bị `BLOCKED`; đăng nhập không cấp quyền nghiên cứu |
| `admin.ops@olist.demo` | `ADMIN` và `RESEARCHER` |

Tắt lại bằng `AUTH_DEMO_ENABLED=false` sau khi demo. API và Web Compose chỉ bind vào loopback; không bật demo auth hoặc công khai các cổng này trên mạng dùng chung.

## 13. Repair Data, Tách tập ML & Tiền tính toán Read Models (Tuần 4–7)

1. Sửa dữ liệu cấp Tier R1 và tạo bảng đặc trưng `clean_orders`:

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/repair.py
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/features.py --orders-collection clean_orders
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/queries.py --source clean_orders
```

2. Tạo chia tập phân tầng & theo thời gian (`splits.parquet` + `olist.splits`):

```bash
set -a; source .env; set +a
.venv/bin/python 04_ml/make_splits.py --write-mongo --mongo-uri "$MONGO_ADMIN_URI"
```

Feature registry lưu content hash của Parquet file/directory khi extraction hoàn tất. Split CLI yêu cầu bốn trường lineage trên Parquet, khớp source manifest và feature pointer đã duyệt, row count và content hash; nếu ghép raw/clean, hai đầu vào phải cùng source manifest. CLI băm file/directory trước và sau khi đọc. Các trường nguồn và feature run được giữ trên từng hàng trong Parquet/Mongo, còn `splits_summary.json` ghi hash đầu vào/đầu ra.

3. Phân tích thống kê bằng R (`03_r_analysis/`):

```bash
set -a; source .env; set +a
.venv/bin/python 03_r_analysis/export_for_r.py
Rscript 03_r_analysis/descriptive.R
Rscript 03_r_analysis/hypothesis_tests.R
Rscript 03_r_analysis/explanatory_models.R
Rscript 03_r_analysis/model_comparison.R
```

4. Tiền tính toán 4 MongoDB read models kèm xác suất rủi ro từ mô hình Scenario A `M0` clean (`orders_view`, `route_matrix`, `agg_sellers`, `geo_grid`) và chỉ mục ESR:

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/precompute_views.py --write-mongo
```

## 14. Huấn luyện ML, XAI SHAP & Thực nghiệm Tuần 5–7 (`04_ml/`, `mapreduce/`)

1. Đóng gói lên Google Colab hoặc huấn luyện trực tiếp mô hình serving (`04_ml/models/xgb_scenario_a_m0_clean/`):

```bash
.venv/bin/python 04_ml/train_serving.py --model-type auto --scenario A --target M0 --variant clean
```

2. Tính SHAP toàn cục bằng Spark `mapInPandas` + kiểm chứng XAI E11 (`H6`, `H7`):

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 02_spark/shap_batch.py --write-mongo
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 04_ml/explain_eval.py --write-mongo
```

3. Chạy 4 tác vụ MapReduce (`J1–J4`) và benchmark E12 (`H8`):

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_URI" .venv/bin/python mapreduce/benchmark.py --mongo-uri "$MONGO_URI" --mongo-write-uri "$MAPREDUCE_PUBLISHER_MONGO_URI" --scales 1,2,5 --workers 1,2,4 --write-mongo
```

4. Chạy bộ thí nghiệm Tuần 7 (`E3` Ablation 5 nhóm, `E4` Rò rỉ dữ liệu có chủ đích, `E6` Nhãn `M1` & đối chiếu 3 tầng tài liệu, `E7` Quét ngưỡng & hiệu chỉnh Platt/Isotonic):

```bash
set -a; source .env; set +a
MONGO_URI="$MONGO_ADMIN_URI" .venv/bin/python 04_ml/run_week7_experiments.py --write-mongo
```

## 15. Benchmark Hệ thống E10 & E13 (`benchmarks/`)

1. **E10 (H5) — Pipeline Scale (`P1` Spark DataFrame vs `P2` MongoDB Aggregation vs `P3` PyMongo + pandas)** tại các hệ số `1, 2, 5, 10`:

```bash
.venv/bin/python benchmarks/e10_pipeline_scale.py --scales 1,2,5,10 --write-mongo
```

2. **E13 (H9) — API Cache Benchmark (`C0 off` vs `C1 memory` vs `C2 redis` cold/warm)** tại `10, 50, 100` người dùng đồng thời:

```bash
.venv/bin/python benchmarks/e13_api_cache_bench.py --users 10,50,100 --write-mongo
# Hoặc chạy kịch bản Locust khi đã cài `locust`:
# locust -f benchmarks/locustfile.py --host http://127.0.0.1:8000
```

## 16. Kiểm thử tự động & Build Frontend

```bash
.venv/bin/pytest 02_spark/tests/ 04_ml/tests/ benchmarks/test_benchmarks.py api/tests/test_api.py -v
npm --prefix web run lint && npm --prefix web run build
```

## 17. Báo cáo tổng hợp đồ án

Xem báo cáo phân tích và kết quả tổng hợp 7 tuần tại [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md).
