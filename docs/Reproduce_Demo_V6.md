# V6 · Hướng dẫn tái lập demo read-only

**Checklist:** A08<br>
**Cập nhật:** 20/12/2026

Tài liệu này hướng dẫn đối chiếu các demo MongoDB, PySpark, frozen ML/R và Research API bằng quyền đọc. Các command tạo report/CSV/manifest local; chúng không sửa collection Mongo. Repair/feature/precompute publication là bước ghi riêng, đã có artifact nghiệm thu, và không nằm trong demo read-only.

BD-09 được mô tả trong phạm vi nghiệm thu kỹ thuật có giới hạn. Hướng dẫn này không gộp các nhánh cùng source lineage thành một luồng duy nhất nơi Spark clean features huấn luyện E1.

## Phân biệt hai bộ bằng chứng BD-09

Không ghép hai source generation hoặc hai loại acceptance thành một lần chạy giả định.

| Evidence | Source lineage | Nội dung | Giới hạn |
|---|---|---|---|
| [Read-only cross-stage run](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/report.md) | `f35607e5ab324790989cc982bf8697b0`, version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110` | Spark Q1–Q7/export → frozen XGBoost score replay + R_A parity → dashboard data resolver; run `20261219T094500Z`. | Không fit/tune lại model; không ghi Mongo; resolver là service function, không phải HTTP call. Đây là source generation cũ. |
| [Same-lineage acceptance ngày 20/12](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) | `ca33f828ff3540c19b26aa22150a56ef`, version `1`, digest `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5` | Mongo approval, repair `599820c54450430f9cf79860f95a361d`, feature `53e11c2b7b8b4d2fb4a3f3ea8807a43d`, precompute `85a99376df1645a18b33aab6616b0c60`, E1/E8 and authenticated APIs. | Same source lineage qua hai nhánh; E1/G1 dùng snapshot CSV A_core, không được mô tả là Spark clean features feed model. API acceptance không có browser screenshot staging. |

Current-lineage report xác nhận cả chín CSV hash khớp Mongo manifest. Protocol E1/E8 là `draft`, test `partially_exposed`; toàn bộ kết quả ML/R là hồi cứu.

## Điều kiện trước khi chạy

- Chạy từ thư mục gốc repository.
- MongoDB/API chạy và source registry ở `READY / APPROVED / REPAIRED`, không có writer lock.
- Host `.env` có `MONGO_URI` của principal `analytics_service` read-only trên Olist; không in URI hoặc truyền password trực tiếp lên command line.
- PySpark runner cần Python `.venv`, Java 17 và Mongo Spark connector. R reproduction cần `Rscript` và các input G0/E1/E8 hash-pinned.
- Chọn mã run mới; các runner từ chối overwrite artifact đã có.

Nếu không truy cập được Docker/Mongo, hoặc source ID/digest không khớp với artifact được runner pin, dừng run. Dùng report/acceptance đã lưu làm bằng chứng tĩnh và ghi rõ chưa tái lập live; không bypass registry/hash gate, không dùng writer principal để tiếp tục demo read-only.

## 1. MongoDB query/explain demo

Runner dùng ba aggregate pipeline M1–M3 trên `clean_orders`, `clean_sellers`, `clean_geo_zip`, kiểm tra identity `analytics_service` và registry approval. Output là aggregate-only; không xuất order/customer/seller identifiers.

```bash
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python scripts/build_v6_mongodb_demo.py \
  --output-dir "artifacts/v6/research/mongodb-demo-${RUN_ID}"
```

Lệnh và truy vấn chi tiết ở [MongoDB demo guide](mongodb_demo.md). Bằng chứng tham chiếu: [Mongo demo report](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md), [query JSON](../artifacts/v6/research/mongodb-demo-20261219-v5/mongo_queries.json), [manifest](../artifacts/v6/research/mongodb-demo-20261219-v5/manifest.json). Artifact này dùng source `f356…`, repair `08901c8f5be346f9825c966a4f36670d`; chỉ xem là run hiện hành nếu live registry khớp.

## 2. PySpark Q1–Q7, read-only

Lệnh đầy đủ, Java/Spark setup và acceptance nằm trong [Spark demo commands](spark_demo_commands.md). Runner đọc approved Mongo clean/label/feature views, kiểm tra cardinality, sums, source registry và parity với pandas, rồi ghi output local.

```bash
set -a
. ./.env
set +a
export SPARK_MASTER='local[2]'
export PYSPARK_PYTHON="$PWD/.venv/bin/python"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
set -o pipefail

RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
OUTPUT_DIR="artifacts/v6/research/spark-demo-run-${RUN_ID}"
LOG_FILE="artifacts/v6/research/spark-demo-run-${RUN_ID}.log"
.venv/bin/python 02_spark/run_v6_ch3_queries.py \
  --output-dir "$OUTPUT_DIR" 2>&1 | tee "$LOG_FILE"
```

Tham chiếu output: [Q1–Q7 report](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [manifest](../artifacts/v6/research/spark-demo-20261219-v2/manifest.json), [acceptance](../artifacts/v6/research/spark-demo-20261219-v2/acceptance.json). Run tham chiếu là source `f356…`, repair `08901…`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`; script cũng pin publication/E9 input cụ thể. Nếu live source khác, runner phải dừng ở lineage gate thay vì ghép nhãn hoặc feature cũ.

## 3. R/ML reproduction

Tái lập Chương 4 bằng runner sau; nó xác minh source, protocol, cohort và code/input hashes trước khi tạo report ở thư mục mới. Nó không gọi Mongo và không thay đổi E1/E8.

```bash
.venv/bin/python 04_ml/run_v6_chapter4_r.py \
  --output-dir artifacts/v6/research/ch4-r-reproduction-YYYYMMDD-run01
```

Xem [hướng dẫn R đầy đủ](Reproduce_Chapter_4_R.md), [acceptance 28 metric](../artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1/report.md) và [E1/E8 report dùng trong cùng run cũ](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md). Đó là line `f356…` với E1 `v6-e1-retrospective-h60-r1`, protocol `08c62034…6821`. Các E1/E8 `ca33…` được nghiệm thu riêng trong BD-09 same-lineage artifacts; không gắn report `f356…` sang lineage `ca33…`.

## 4. Frozen XGBoost/R bridge và dashboard resolver

Run read-only đã lưu `20261219T094500Z` gồm:

1. [`scripts/run_v6_bd09_readonly_integration.py`](../scripts/run_v6_bd09_readonly_integration.py) chạy Spark Q1–Q7, export cùng-run features local và kiểm tra nguồn Mongo read-only.
2. [`scripts/build_v6_bd09_spark_r_bridge.py`](../scripts/build_v6_bd09_spark_r_bridge.py) nhận đúng feature export của run Spark đó, replay frozen XGBoost trên 13.558 dòng S_A và so sánh R_A với E8. Không fit hay tune model.
3. Script gọi Research dashboard **service resolver** để kiểm tra item/hash cùng lineage; bước này không phát sinh authenticated HTTP status.

Muốn tạo run mới trong một environment còn đúng source/feature/E1/E8 generation đã pin, dùng run ID duy nhất:

```bash
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
.venv/bin/python scripts/run_v6_bd09_readonly_integration.py --run-id "$RUN_ID"
```

Orchestrator load `MONGO_URI` read-only từ shell hoặc `.env` và tự tạo local outputs:

- `artifacts/v6/research/spark-demo-bd09-${RUN_ID}/`
- `artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v3-${RUN_ID}/`
- `artifacts/v6/research/bd09-integrated-readonly-${RUN_ID}/`

Reference run đã hoàn tất: [integrated report](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/report.md), [acceptance](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/acceptance.json), [Spark report](../artifacts/v6/research/spark-demo-bd09-20261219T094500Z/report.md), [bridge report](../artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v3-20261219T094500Z/report.md).

Run này dùng source `f356…` và ghi feature export SHA-256 `f190a24761e1fd775359888a5262fa5c0970563c91f8f7c904f0530c521001e9`. Nó là một **frozen score replay** cùng R parity trên source generation cũ. Đây là evidence riêng, không chứng minh G1 training dùng Spark export và không phải acceptance `ca33…`. Vì vậy không gọi toàn bộ V6 là một direct Spark-feature-to-ML feed.

## 5. Research API và UI acceptance

API endpoint là `GET /research/v6`, cần quyền `research.read` (role có `RESEARCHER`); workspace route là `/admin/research/analytics/ml-r`.

- **Run `ca33…` ngày 20/12:** [BD-09 report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) ghi authenticated Research API HTTP 200, `available=true`, một item, input hashes verified; stats overview/timeseries cũng HTTP 200. Đây là API/data acceptance. **Không có ảnh chụp UI staging cho run này.**
- **Browser evidence cũ `f356…`:** [protected browser acceptance](../artifacts/v6/research/bd09-protected-browser-acceptance-20261219-v3/report.md) ghi route đã render và lineage bridge card khớp. Báo cáo xác nhận accessibility/DOM inspection, nhưng không lưu screenshot và không capture HTTP status. Evidence này không đại diện cho source run `ca33…`.

Vì vậy API HTTP 200 không được gọi là screenshot/browser acceptance. Khi cần nghiệm thu UI cho `ca33…`, phải mở đúng authenticated Research page trên staging source đó và lưu artifact browser mới; ảnh cũ của `f356…` không thay được.

## Fallback khi môi trường không khớp

- Nếu Docker daemon hoặc Mongo host không khả dụng: không sửa URI bằng quyền cao, không rebuild/reingest; dùng report và acceptance đã lưu, ghi “recorded evidence only”.
- Nếu live registry không khớp source run + version + digest được E1/E8 hoặc Spark runner pin: dừng. Không hạ hash gate và không ghép outputs từ `f356…` với `ca33…`.
- Nếu chỉ cần chứng minh API: dùng `/research/v6` acceptance cho đúng lineage. Không suy ra giao diện đã được chụp/xem nếu chưa có browser acceptance riêng.
- Giữ status `draft / partially_exposed`, historical H=60 và giới hạn snapshot. Run read-only không tạo prospective/online model-quality result.

## Danh sách artifact tham chiếu

- [BD-09 same-lineage `ca33…` report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) · [acceptance JSON](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json)
- [BD-09 read-only run `20261219T094500Z`](../artifacts/v6/research/bd09-integrated-readonly-20261219T094500Z/report.md)
- [Research browser evidence `f356…`](../artifacts/v6/research/bd09-protected-browser-acceptance-20261219-v3/report.md)
- [Source/feature availability notes A05](source_lineage_and_feature_availability_V6.md)
