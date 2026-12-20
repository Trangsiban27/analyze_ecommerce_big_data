# V6 · Source lineage và thời điểm khả dụng của feature

**Checklist:** A05<br>
**Cập nhật:** 20/12/2026

Tài liệu này phân biệt hai nhánh cùng dùng một snapshot Olist đã đăng ký: nhánh Big Data phục vụ feature/read model/thống kê và nhánh cohort–ML/R phục vụ nghiên cứu hồi cứu. Cùng source lineage không có nghĩa là E1 được huấn luyện từ các feature hậu mua hàng của Spark.

## Source generation được nghiệm thu

BD-09 same-lineage technical run ghi nhận source sau. Các ID bên dưới thuộc lần nghiệm thu ngày 20/12/2026; không thay bằng ID của các run V6 cũ.

| Trường | Giá trị |
|---|---|
| Source run | `ca33f828ff3540c19b26aa22150a56ef` |
| Data version | `1` |
| SHA-256 source manifest | `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5` |
| Scope / stage / approval | `RAW_DATASET / REPAIRED / APPROVED` |
| Admin approval, raw | `b9e9313a2db446d19cdc375cee96871d` |
| Admin approval, repaired | `7047c6235f4246a3beee519e4450ae61` |
| PySpark repair run | `599820c54450430f9cf79860f95a361d` |
| Clean feature run | `53e11c2b7b8b4d2fb4a3f3ea8807a43d` |
| Precompute run | `85a99376df1645a18b33aab6616b0c60` |
| Commit recorded for the isolated replay | `ce63c7f` |
| E1 evaluation / E1–E8 protocol | `v6-e1-retrospective-h60-r1` / `a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361` |
| Frozen XGBoost bundle SHA-256 | `f3134ea134e5470769eb76238c2c1b5cef093d9c34925782d711a9c1b671d7cc` |
| Research status | `draft` protocol; `partially_exposed` test; retrospective only |

The BD-09 acceptance says the nine checked-in CSV hashes match the registered Mongo manifest. The table gives those file hashes so a reviewer can verify the exact snapshot used by G0/G1/E1/E8.

| Snapshot file | SHA-256 |
|---|---|
| `olist_customers_dataset.csv` | `983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2` |
| `olist_geolocation_dataset.csv` | `b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6` |
| `olist_order_items_dataset.csv` | `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279` |
| `olist_order_payments_dataset.csv` | `4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0` |
| `olist_order_reviews_dataset.csv` | `012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7` |
| `olist_orders_dataset.csv` | `8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf` |
| `olist_products_dataset.csv` | `3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc` |
| `olist_sellers_dataset.csv` | `1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e` |
| `product_category_name_translation.csv` | `a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278` |

## Hai nhánh từ cùng snapshot

```mermaid
flowchart LR
  CSV["Snapshot Olist cố định\n9 CSV · SHA-256 khớp manifest"] --> Registry["Mongo source registry\nca33… · version 1\na03b0cd7…b3d1b5\nREPAIRED / APPROVED"]
  Registry --> Raw["Mongo raw collections"]
  Raw --> Repair["PySpark repair\nrun 599820c5…"]
  Repair --> Clean["Clean collections"]
  Clean --> Feature["order_features_clean_orders\n96.478 rows\nfeature run 53e11c2b…"]
  Feature --> Views["Read models\nprecompute 85a99376…"]
  Views --> Stats["Authenticated stats APIs"]

  CSV --> G0["G0 cohort + temporal split\nA_core contract"]
  G0 --> G1["G1: LR, RF, Spark GBT, XGBoost\nfit/select trên development"]
  G1 --> E1["E1: H=60 retrospective\nmetrics / predictions / CI"]
  CSV --> E8["E8: R selection audit\nraw snapshot features + E1 cohort/scores"]
  E1 --> E8
  Registry --> Research["Protected Research API"]
  E1 --> Research
  E8 --> Research
```

BD-09 nghiệm thu source lineage cho cả hai nhánh. Nhánh Big Data lấy dữ liệu qua Mongo, tạo clean collections, feature và bốn read model; nhánh G0/G1/E1/E8 dùng chính snapshot CSV có hash khớp manifest để giữ hợp đồng feature tại thời điểm đặt hàng. Research API ghép E1/E8 theo source identity và protocol/hash. Stats API dùng read model Mongo.

Không có mũi tên từ `order_features_clean_orders` vào G1/E1 trong lần nghiệm thu source `ca33…`. Spark GBT trong G1 là một thuật toán mô hình được fit trên A_core development matrix; tên “Spark” không có nghĩa là model đó dùng clean feature collection hậu mua hàng.

## Hợp đồng feature A_core

Primary checkout-time model dùng tám predictor sau. Chúng được dựng từ trường mua hàng, mặt hàng và thông tin khách hàng trong snapshot; do snapshot không có lịch sử thay đổi, khả dụng tại checkout là giả định theo hợp đồng nghiên cứu chứ không phải event-time audit độc lập.

| Predictor | Nguồn | Quy tắc | Phạm vi |
|---|---|---|---|
| `purchase_month` | `orders.order_purchase_timestamp` | Tháng lịch nguồn | A_core |
| `purchase_weekday` | `orders.order_purchase_timestamp` | Thứ trong tuần, Monday=0 | A_core |
| `customer_state` | `customers.customer_state` | Ghép theo customer của order | A_core |
| `customer_zip_prefix` | `customers.customer_zip_code_prefix` | ZIP prefix 5 chữ số | A_core |
| `item_count` | `order_items.order_item_id` | Đếm item duy nhất theo order | A_core |
| `seller_count` | `order_items.seller_id` | Đếm seller duy nhất theo order | A_core |
| `total_price` | `order_items.price` | Tổng giá item theo order | A_core |
| `total_freight` | `order_items.freight_value` | Tổng freight theo order | A_core |
| `est_days` | `orders.order_estimated_delivery_date` | Ngày dự kiến trừ ngày mua | Sensitivity-only; thời điểm khả dụng chưa xác minh |

Hợp đồng primary loại khỏi predictor: trạng thái giao đơn, ngày giao thực tế, độ trễ giao hàng, điểm/nội dung review, nhãn `label_main` và dữ liệu phát sinh sau checkout. Chúng có thể dùng làm outcome, maturity/selection evidence hoặc retrospective summaries, không đưa vào vector A_core. Khoảng cách từ geolocation và category theo snapshot cũng không nằm trong A_core vì thời điểm có sẵn tại checkout chưa được chứng minh.

Timestamp nguồn không có attestation timezone. Protocol giữ `preserve_source_calendar_naive`; `America/Sao_Paulo` là lựa chọn bucket/cohort tháng đã ghi, không phải chứng nhận timezone của timestamp nguồn. T41 vẫn `BLOCKED_REFERENCE`.

## Bằng chứng để đối chiếu

- [BD-09 same-lineage report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) và [machine-readable acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json): source/repair/feature/precompute IDs, CSV hash match, E1/E8 protocol và API results.
- [G0 feature contract](../artifacts/v6/research/g0-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1/feature_contract.json) và [availability matrix](../artifacts/v6/research/g0-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1/feature_availability_matrix.csv).
- [G0 protocol](../artifacts/v6/research/g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/protocol_manifest.json), [G1 run](../artifacts/v6/research/g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/development_run.json), [E1 run](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/retrospective_run.json) and [E8 manifest](../artifacts/v6/research/e8-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/e8_manifest.json).
- [API-level acceptance report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md): Research API and stats API returned HTTP 200; staging browser screenshot was not captured for this run.

An earlier [Spark→frozen-XGBoost/R replay](../artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v2/report.md) is a separate `f356…` lineage and a scoring/association parity replay, not evidence that the `ca33…` G1 training path used post-purchase Spark features. It is not the architecture shown above and does not establish one direct Spark-feature-to-ML training feed.
