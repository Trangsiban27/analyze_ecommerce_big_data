# A04 — Ma trận nghiệm thu triển khai Big Data Olist V6

**Cập nhật:** 20/12/2026<br>
**Phạm vi:** đối chiếu artifacts/log đã lưu trong repository; không chạy lại dịch vụ hay test trong lần lập ma trận này.

## Cách đọc trạng thái

- **PASS (phạm vi ghi rõ)**: artifact có acceptance cho đúng phạm vi được nêu. Không đồng nghĩa giảng viên đã nghiệm thu độc lập.
- **PARTIAL**: có bằng chứng cho một phần, nhưng thiếu capture hoặc thiếu bước để tuyên bố trọn luồng.
- **NOT_CAPTURED**: chưa thấy bằng chứng runtime/ảnh/log cho đúng hạng mục hoặc đúng run đó.
- Các artifact dùng hai đăng ký source khác nhau. Không ghép số liệu của chúng thành một lineage duy nhất:
  - **Lineage L1 — benchmark/query/R hiện hành:** source `f35607e5ab324790989cc982bf8697b0`, data version `1`, manifest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`.
  - **Lineage L2 — same-lineage integration ngày 20/12:** source `ca33f828ff3540c19b26aa22150a56ef`, data version `1`, manifest `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5`, repair `599820c54450430f9cf79860f95a361d`, feature `53e11c2b7b8b4d2fb4a3f3ea8807a43d`, precompute `85a99376df1645a18b33aab6616b0c60`, recorded code commit `ce63c7f`.

L2 xác nhận hash của cả 9 CSV đầu vào khớp giữa Mongo source manifest và E8. Nhánh Research dùng đúng snapshot CSV đó để tạo cohort checkout-time; báo cáo không tuyên bố Spark clean features hậu nghiệm đã được dùng để train E1.

## Ma trận nghiệm thu

| Hạng mục | Trạng thái | Artifact, run ID và evidence | Giới hạn / điều chưa được xác nhận |
|---|---|---|---|
| MongoDB — query, index, explain | **PASS — read-only demo** | [Mongo demo v5](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md), artifact ID `v6-mongodb-readonly-demo-v1`; chi tiết M1–M3 và explain trong `mongo_queries.json`. L1, principal `analytics_service`, không ghi Mongo. M1 dùng index `order_status_1, timestamps.purchase_1`; M2 dùng `state_1_city_1`; M3 dùng `location_2dsphere`. | Ba thời gian explain là quan sát đơn lẻ trên máy local, không phải benchmark/SLA. Timestamp lưu trữ không chứng minh timezone nguồn. Đây là run L1, không phải run Mongo mới L2. |
| Raw → repair → clean | **PASS — evidence count/replay scope** | [Repair examples v5](../artifacts/v6/research/repair-examples-20261219-v5/report.md), artifact ID `v6-redacted-repair-examples-v1`, L1/repair `08901c8f5be346f9825c966a4f36670d`: 3 quy tắc và count `8/99,441`, `1,359/99,441`, `610/32,951`, khớp audit E9. Run L2 cũng ghi Spark repair PASS: 99,441 orders, 32,951 products, 3,095 sellers, 19,011 ZIP geo, 6,343 city geo, 16 repair-log rows; repair ID `599820c54450430f9cf79860f95a361d`. | Ví dụ v5 là read-only reconciliation; run L2 là repair runtime riêng, cùng snapshot CSV nhưng source run khác. Không coi repair là bằng chứng làm tăng chất lượng dự báo. T41/timezone nguồn vẫn blocked. |
| PySpark Q1–Q7 | **PASS — query scope trên L1** | [Spark demo](../artifacts/v6/research/spark-demo-bd09-20261219T094500Z/report.md), artifact ID `v6-ch3-spark-queries-20261218-v1`, acceptance `PASS_QUERY_SCOPE`: 7/7 output khớp pandas, 18/18 checks; run log `run.log`, output CSV Q1–Q7, manifest và acceptance cùng thư mục. Rows: Q1 99,441→25 nhóm; Q2 98,245→2,350; Q3 99,441→27; Q4–Q6 96,478→6/5/52; Q7 103,886→5. | Chạy `local[2]` trong một Docker host; không chứng minh cluster scale-out. Q3–Q6 là mô tả hậu nghiệm. L2 same-lineage run chứng minh repair/features/read models, nhưng không ghi acceptance Q1–Q7 cho lineage đó; không gán acceptance L1 sang L2. |
| MapReduce J1–J4 (E12) | **PASS — repeated benchmark** | [E12 repeated v1](../artifacts/v6/research/e12-repeated-20261219-v1/report.md), artifact ID `v6-e12-repeated-current-lineage-v1`, acceptance `PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK`; 360 timing rows, 120 job × engine × scale × worker cells, 3 repeats/cell, cell medians, raw runs và parity theo repeat. J1–J4 parity PASS tại ×1, max integer difference 0, max float difference `2.154e-09`. | ×2/×5 là synthetic load copies, timing-only; MR-Py chỉ có worker 1. Spark workers chạy trên một host Darwin arm64, 12 CPU, RAM host 24 GiB; memory của engine là proxy riêng và không so sánh trực tiếp. Không phải distributed scale-out/SLA. |
| E10 — Spark DataFrame và pandas | **PASS — repeated local benchmark** | [E10 repeated v2](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md), artifact ID `v6-e10-current-lineage-repeated-20261219-v2`, acceptance `PASS_FULL_SNAPSHOT_LOCAL_SCALE_BENCHMARK`; 3 repeats/engine/scale, parity các scale ×1/×2/×5/×10. Median giây Spark/pandas: ×1 `0.1808/0.0328`; ×2 `0.2013/0.0437`; ×5 `0.2225/0.0672`; ×10 `0.1886/0.0922`. | Một máy macOS arm64, Spark `local[*]`, 12 CPU, RAM vật lý 24 GiB. ×2/×5/×10 nhân bản dữ liệu tổng hợp, không tăng cỡ mẫu nghiên cứu. Bộ nhớ đo bằng proxy khác nhau (Python tracemalloc, JVM heap, RSS). |
| E10/E12 comparison package | **PASS — reporting scope** | [Benchmark summary v2](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md) và `benchmark_comparison.csv` chuẩn hóa workload, scale, worker, parity và median; nguồn E10 v2 + E12 repeated v1, cùng lineage L1. | Không so trực tiếp thời gian E10 với E12 vì workload khác. Không suy rộng số liệu một host thành kết quả cluster. |
| R — phân tích và ba kết luận | **PASS — retrospective artifact scope** | [Ch4 R current-lineage v2](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), `e8_r/glm_associations.csv`, `e8_r/sessionInfo.txt`; tóm tắt đóng gói tại [statistical takeaways v1](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md) và CSV. L1, protocol `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`; S_A, H=60, 13,558 labeled, 1,377 low-rating, 13,418 customer/review clusters. | Protocol `draft`; test `partially_exposed`; cutoff là proxy hồi cứu. Các CI được ghi cho hệ số dùng sandwich theo customer/review cluster; kết quả mô tả liên hệ, không nhân quả, không phải independent validation hay hiệu năng online. R summary là L1; không nhập vào R/E1 artifacts L2. |
| E2 — Raw / R1 / R1+R2 (checklist BD-08) | **PASS — retrospective comparison with caveats** | [E2 approved-current report](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md), manifest and paired metric/CI CSVs; L1, protocol `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`, H=60 `S_A` test with 13,558 labeled rows. Raw/R1 AP `0.1817`; R1+R2 AP `0.1804`; ΔAP R1+R2−R1 `-0.0013`, paired cluster-bootstrap 95% CI `[-0.0048, +0.0021]`. | CI for AP crosses 0; R1+R2 Brier decreases `0.0012`, F1 decreases `0.0112`. Raw/R1 are refit and calibrated, R1+R2 reuses frozen E1 predictions, so this is a pipeline-branch comparison and does not isolate causal repair effect. Test is `partially_exposed`, protocol `draft`. |
| Research API + Stats API | **PASS — authenticated API data acceptance, L2** | [Same-lineage run v1](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) và `acceptance.json`: `GET /research/v6` HTTP 200, `available=true`, 1 item, input hashes verified; `/stats/overview` và `/stats/timeseries` HTTP 200. Stats overview trả 99,441 orders, 96,478 delivered, revenue R$16,008,872.12; source generation gắn L2 source/feature/precompute IDs. | Đây là API acceptance; không đồng nghĩa đã chụp/kiểm tra dashboard DOM trong cùng run. Không xác nhận prospective 60-day quality, independent test, production hay multi-node. |
| Research prototype UI | **PARTIAL — earlier visual inspection; current-run screenshot NOT_CAPTURED** | [Protected browser acceptance v3](../artifacts/v6/research/bd09-protected-browser-acceptance-20261219-v3/report.md), run `20261219T094500Z`, route `/admin/research/analytics/ml-r`: trang và card “Liên kết feature Spark → R” được quan sát; lineage hiển thị khớp bridge L1. | Artifact nói rõ **không lưu screenshot file và không capture HTTP status**. Đây là kiểm tra UI riêng trên L1, không phải UI capture của same-lineage run L2 ngày 20/12. Không ghi nhận independent acceptance của giảng viên. |
| Model scoring/API prototype (G2/E17) | **PASS — technical fixture only** | [G2 serving parity](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md), run `v6-g2-serving-parity-fixture-h60-r1`: 12,541 hàng khớp batch/API/E1; 1,017 bị OOD; score, calibration và SHAP khớp theo bundle fixture. [E17](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md): checkout sandbox 10/10 tạo assessment, cùng model/bundle lineage. | Bundle là `TECHNICAL_FIXTURE` từ model `DEVELOPMENT_ONLY`, assessment là `EXPERIMENTAL`. E17 release acceptance `NOT_VERIFIED`; chưa xác nhận retry/fallback/duplicate/OOD worker path hay online quality. Không xem đây là model release. |

## Bàn giao ba kết quả R (checklist BD-08)

Trong checklist ngày 20/12, **BD-06** là sơ đồ hai nhánh dataflow/feature availability, được bàn giao tại [A05](source_lineage_and_feature_availability_V6.md). **BD-08** là ba kết luận thống kê R được ghi trong mục này. Phép so sánh E2 Raw/R1/R1+R2 có dòng riêng trong ma trận.

Mô hình nguồn là logistic binomial R_A, outcome `label_main` (low rating), trên `test_S_A`. Công thức theo [script](../03_r_analysis/v6_selection_audit.R):

```text
label_main ~ log2(1 + total_price) + log2(1 + total_freight)
             + item_count + multi_seller + state_group + purchase_month
```

`multi_seller = 1` khi `seller_count > 1`; hệ số `item_count` là mỗi +1 item. `state_group` giữ SP, RJ, MG, PR, RS và gộp bang khác thành `Other`, với **SP là reference**. Giá và freight được log2-transform sau khi cộng 1. `purchase_month` là factor; output ghi hệ số cho tháng 6 và 7, vì thế tháng 5 là reference trong run này. Các OR dưới đây là adjusted odds ratios; CI 95% dùng sandwich covariance gom theo customer/review cluster, df hiệu chỉnh theo số cluster.

| Kết quả R_A | n / positive / clusters | Reference hoặc bước tăng | OR | CI 95% |
|---|---:|---|---:|---:|
| Nhiều seller | 13,558 / 1,377 / 13,418 | nhiều seller so với một seller | 3.592 | [2.651, 4.868] |
| Số item | 13,558 / 1,377 / 13,418 | mỗi +1 item | 1.514 | [1.380, 1.661] |
| State RJ | 13,558 / 1,377 / 13,418 | RJ so với SP | 1.382 | [1.160, 1.648] |

**Caveat:** đây là ba hệ số điều chỉnh trong GLM hồi cứu, không phải tác động nhân quả hoặc ba chỉ số hiệu năng mô hình. Không khái quát vượt cohort S_A; protocol còn `draft`, test còn `partially_exposed`.

## Gaps còn lại để nghiệm thu đầy đủ

1. Lưu screenshot hoặc browser evidence mới cho route Research/dashboard cùng run L2 nếu cần chứng minh phần UI; artifact hiện tại chỉ ghi nhận API L2 và visual inspection riêng L1.
2. Giữ riêng các dòng evidence theo source run; không gộp benchmark/query/R L1 với integration L2 như thể cùng run ID.
3. Khi trình bày, luôn giữ nhãn retrospective, test `partially_exposed`, protocol `draft`, và giới hạn single-host. Không tuyên bố independent validation, online predictive quality hay cluster scale-out.
