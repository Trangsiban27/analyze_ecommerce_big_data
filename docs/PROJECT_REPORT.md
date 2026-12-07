# Báo cáo Tổng hợp Đồ án Big Data — Phân tích Giao hàng & Dự đoán Rủi ro Đánh giá Kém (Olist E-Commerce)

> **Hệ thống toàn trình 7 Tuần:** MongoDB Document Store · Apache Spark (`DataFrame` & `RDD` + `mapInPandas`) · MapReduce (4 phương án) · Ngôn ngữ R (Thống kê suy luận & DeLong) · Machine Learning & XAI (XGBoost / RF / MLP / SHAP + Platt Calibration) · FastAPI + Redis LRU Read-Only Dashboard (React 19 + ECharts).

---

## 1. Mục tiêu & Kiến trúc Hệ thống

Đồ án giải quyết hai bài toán song hành trên bộ dữ liệu thương mại điện tử **Olist (Brazil)**:
1. **Bài toán Kỹ thuật Dữ liệu & Hệ thống Lớn:** Chuẩn hóa mô hình tài liệu trong MongoDB, thiết kế pipeline tiền xử lý không rò rỉ dữ liệu bằng PySpark, tiền tính toán các read model với chỉ mục ESR, và đánh giá định lượng hiệu năng xử lý phân tán (`Spark DataFrame`, `Spark RDD`, `multiprocessing MapReduce`, `MongoDB Aggregation`) cùng tầng cache API (`Redis`, `in-process LRU`, `no-cache`).
2. **Bài toán Khoa học Dữ liệu & Giải thích Mô hình (XAI):** Xác định các yếu tố quyết định đánh giá thấp (`1–2★`) thông qua thống kê suy luận trong R, huấn luyện mô hình dự đoán rủi ro **tại thời điểm đặt hàng (Scenario A — Pre-delivery)** đối chiếu với **sau giao hàng (Scenario B — Post-delivery)**, giải thích bằng SHAP toàn cục/cục bộ và hiệu chỉnh xác suất thực chiến.

```text
CSV Dataset ─▶ 01_ingest/ (MongoDB: orders, products, sellers, geo_zip)
                   │
                   ▼
             02_spark/repair.py (Tier R1 ─▶ clean_orders)
                   │
                   ├──▶ 02_spark/features.py ─▶ order_features_* (.parquet & MongoDB)
                   ├──▶ 02_spark/queries.py  ─▶ 7 agg_* collections (Spark SQL)
                   ├──▶ 02_spark/precompute_views.py ─▶ orders_view (+ Platt risk_score),
                   │                                    geo_grid, route_matrix, agg_sellers
                   ├──▶ 03_r_analysis/ ─▶ Thống kê mô tả, giả thuyết, Logit/Polr, DeLong
                   ├──▶ 04_ml/ + mapreduce/ + benchmarks/ ─▶ E1–E13, SHAP E11, MR E12, H5/H9
                   └──▶ FastAPI (CACHE_MODE=redis|memory|off) ◀──▶ React 19 + TypeScript Web App
```

---

## 2. Quy trình Dữ liệu & Chuẩn hóa (Tuần 1–4)

### 2.1. Nạp dữ liệu & Kiểm soát chất lượng (`01_ingest/`, `02_spark/repair.py`)
- **Nạp thô (`load_to_mongo.py`):** Tải **99,441 đơn hàng** (`112,650` mục hàng nhúng) vào `olist.orders` cùng `products`, `sellers`, `geo_zip` (bảo toàn timestamp UTC).
- **Sửa lỗi cấp Tier R1 (`02_spark/repair.py`):** Chuẩn hóa mã bưu chính 5 chữ số, tên thành phố có dấu, loại bỏ bất thường logic/thời gian để tạo `olist.clean_orders` (**99,433 tài liệu**).
- **Bảng đặc trưng (`02_spark/features.py`):** Gộp đơn trạng thái `delivered` thành **96,470 đơn hàng chuẩn** (`order_features_clean_orders`), phân tách rõ hai tập đặc trưng:
  - **Kịch bản A (Pre-delivery — không rò rỉ):** giá hàng, phí vận chuyển, tỷ lệ phí/giá, số mặt hàng, số người bán, bang khách hàng, khoảng cách Haversine `max_distance_km`, cờ cùng bang `same_state_flag`, thời gian giao dự kiến `est_days`, danh mục sản phẩm chính, phương thức & kỳ hạn thanh toán.
  - **Kịch bản B (Post-delivery):** bổ sung biến thực tế sau giao (`delivery_days`, `delay_days`, `is_late`).
- **Tách tập nhất quán (`04_ml/make_splits.py`):** Chia train/val/test phân tầng (70%/15%/15%, bảo đảm mọi biến đổi Tier R2 như quantile capping và nhóm danh mục hiếm < 100 chỉ fit trên tập `train`) và thêm nhánh **Temporal Holdout (`E5`)**.

---

## 3. Phân tích Thống kê trong Ngôn ngữ R (`03_r_analysis/`)

Trên **96,470 đơn đã giao** (`95,824` đơn có đánh giá, `646` đơn thiếu đánh giá):
- Tỷ lệ đánh giá kém **M0 (`1–2★ vs 4–5★`)** = **13.96%**; **M1 (`1–2★ vs 3–5★`)** = **12.81%**; tỷ lệ giao trễ = **6.77%**; tỷ lệ giao cùng bang = **35.84%** (`descriptive_overview.json`).

### Kết quả Kiểm định Giả thuyết & Mô hình Giải thích
1. **Tương quan hạng Spearman:**
   - `delivery_days` vs `review_score`: $\rho = -0.2346$ ($p < 10^{-300}$)
   - `delay_days` vs `review_score`: $\rho = -0.1764$ ($p < 10^{-300}$)
   - `max_distance_km` vs `delivery_days`: $\rho = +0.5398$ ($p < 10^{-300}$)
   - `item_count` vs `review_score`: $\rho = -0.1074$ ($p = 8.64 \times 10^{-243}$)
2. **Kiểm định Mann-Whitney U (hiệu chỉnh Holm):**
   - **Đơn giao trễ (`n = 6,381`) vs đúng hạn (`n = 89,443`):** Điểm trung bình giảm mạnh từ **4.29★ (median 5)** xuống **2.27★ (median 1)** ($z = -96.37$, cỡ ảnh hưởng $r = 0.3113$, mức trung bình).
   - **Cùng bang vs khác bang:** Giao cùng bang rút ngắn thời gian giao trung vị từ **12.78 ngày xuống 6.55 ngày** ($r = 0.4933$) và giảm phí vận chuyển trung vị từ **19.06 BRL xuống 12.69 BRL** ($r = 0.5592$).
3. **Mô hình Hồi quy Giải thích (`explanatory_models.R`, nhãn `M0`):**
   - **Kịch bản A (`n = 87,907`):** `AIC = 68,265.97`, `Nagelkerke R² = 0.0601`, `ROC-AUC = 0.6365`.
   - **Kịch bản B (`n = 87,907`):** bổ sung 2 bậc tự do thực tế giao hàng giúp `AIC` giảm **11,091.66** (`LRT χ² = 11,095.66`, `p ≈ 0`), đẩy `Nagelkerke R² = 0.2668` và `ROC-AUC = 0.7665`.
4. **Kiểm định DeLong (1988) ghép cặp (`r_model_comparison_delong.json`, `n = 13,187`):**
   - Trong Kịch bản A: `rf` vượt `b1` có ý nghĩa thống kê sau hiệu chỉnh Holm (`p_holm = 0.0444`), còn `rf` vs `xgb` (`AUC 0.6383 vs 0.6380`, `p_holm = 1.0`) cho hiệu năng phân biệt tương đương.

---

## 4. Học máy, Thực nghiệm ML & XAI SHAP (Tuần 5–7)

### 4.1. So sánh Mô hình E1, E2, E5 (`04_ml/output/experiment_results.json` — 32 runs)
Với lớp thiểu số ~13–14%, **PR-AUC (`AP_low`)** được chọn làm thước đo chính bên cạnh `ROC-AUC` và `F1_low`:

| Kịch bản & Split | `b0` (Tỷ lệ nền) | `b1` (LogReg) | `b3` (HGB) | `rf` (RandomForest) | `xgb` (XGBoost Tuned) | `mlp` (PyTorch Colab) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Scenario A · M0 · Clean · Stratified** | 0.1396 | 0.2501 | **0.2560** | 0.2529 | 0.2519 (`AUC 0.6380`) | 0.2502 |
| **Scenario B · M0 · Clean · Stratified** | 0.1396 | 0.4822 | **0.5130** | 0.5058 | 0.5105 (`AUC 0.7596`) | 0.4939 |
| **Scenario A · M0 · Clean · Temporal (E5)** | 0.1026 | **0.2058** | 0.1969 | 0.2020 | 0.2039 | — |
| **Scenario B · M0 · Clean · Temporal (E5)** | 0.1026 | 0.3739 | 0.4061 | **0.4085** | 0.4038 | — |

### 4.2. Thực nghiệm Tuần 7: E3, E4, E6, E7 (`04_ml/run_week7_experiments.py`)
- **E3 (Ablation 5 nhóm trên Scenario A `M0` clean, baseline `AP_low = 0.254997`):** Loại bỏ nhóm `sellers` (`seller_count`, `item_count`) làm `AP_low` giảm mạnh nhất (**-0.038540** → `0.216457`), kế tiếp là `geo` (`-0.013270`), `est_days` (`-0.007519`), `category` (`-0.004504`), còn `payment` gần như không giảm (`+0.001052`). Thứ hạng Ablation tương quan thuận với tổng `mean(|SHAP|)` nhóm (Spearman $\rho = 0.8$).
- **E4 (Minh họa Rò rỉ dữ liệu có chủ đích):** Guard chống rò rỉ mặc định chặn biến cấm; khi bật `allow_leakage_demo=True`, thêm `review_comment_length` đẩy giả tạo `AP_low` lên `0.456049` (`AUC 0.7909`), thêm `seller_leaky_low_rate` (tính trên toàn tập `train+val+test`) lên `0.317501` (`AUC 0.7153`), và kết hợp cả hai đạt `AP_low = 0.507407` / `ROC-AUC = 0.821550` — chứng minh rủi ro thổi phồng điểm số khi không khóa tách tập và thời điểm dự đoán.
- **E6 (Nhãn `M1` & Đối chiếu 3 tầng tài liệu):** Khi giữ đánh giá 3★ vào lớp 0 (`M1`, tỷ lệ dương `0.1281`), XGBoost đạt `AP_low = 0.2254` / `AUC = 0.6317` ở Scenario A và `AP_low = 0.4585` / `AUC = 0.7506` ở Scenario B; kết quả được đặt trong bảng đối chiếu 3 tầng gồm chuẩn nội bộ có kiểm soát (Tier 1), đối chiếu có điều kiện với Madane & Azeroual (2026) (Tier 2), và đối chiếu phương pháp luận với Zaghloul et al. (2024) (Tier 3).
- **E7 (Quét ngưỡng & Hiệu chỉnh xác suất thực chiến):** Mô hình XGBoost thô dùng `scale_pos_weight` bị lệch xác suất hệ thống (`mean_pred_prob = 0.4441` so với tỷ lệ thật `0.1396`, **10-bin `ECE = 0.304496`**, `Brier = 0.211233`). Fit **Platt Scaling (Sigmoid) hoàn toàn trên tập `val`** (`n = 13,186`) giúp giảm mạnh **10-bin `ECE` xuống `0.006506`** (-97.9%) và **`Brier` xuống `0.114933`** trên `test` (`mean_pred_prob = 0.1381`), đồng thời ánh xạ đơn điệu ngưỡng tối ưu F1 để bảo toàn toàn vẹn năng lực xếp hạng và tỷ lệ cảnh báo khi đưa trực tiếp vào API `/predict` và `orders_view`.

### 4.3. Giải thích Mô hình Toàn cục Spark SHAP & Kiểm chứng E11 (`H6`, `H7`)
- **`02_spark/shap_batch.py`:** Chạy `mapInPandas` phân tán trên tập kiểm thử `13,187` đơn (`shap_values` trong MongoDB).
- **Giả thuyết H6 (Đạt):** Top-5 biến quan trọng nhất theo `|SHAP|` giao **3/5** với Top-5 `|log(OR)|` từ hồi quy logistic của R (`item_count`, `most_expensive_item_category`, `customer_state`).
- **Giả thuyết H7 (Đạt):** Độ ổn định thứ hạng SHAP qua **5 seed** XGBoost đạt Spearman $\rho \in [0.9930, 1.0000]$ (trung bình **0.9972**), và tương quan giữa Random Forest và XGBoost đạt **$\rho = 0.7902$**; đối chiếu với Grouped Permutation Importance cho **$\rho = 0.7832$** ($p = 0.0026$, giao 4/5 biến đầu).

---

## 5. Benchmark Hệ thống Lớn & Tối ưu API (E12, E10, E13)

### 5.1. MapReduce 4 Phương án J1–J4 — E12 (`H8`) (`mapreduce/benchmark.py`)
Qua 3 quy mô `[1×, 2×, 5×]` và số worker `[1, 2, 4]`, cả 4 engine (`Spark DataFrame`, `Spark RDD`, `Python Multiprocessing MR-MP`, `Python Sequential MR-Py`) khớp tuyệt đối giá trị nguyên và sai số thực tối đa `3.49 × 10⁻¹⁰` (`< 1e-9`). Khi quy mô tăng lên `5×`, **Spark DataFrame** tăng tốc cực đại **3.02×**, `MR-MP` đạt **2.24×**, và `Spark RDD` đạt **1.91×** nhờ độ lợi song song vượt chi phí khởi tạo JVM/tiến trình.

### 5.2. Khả năng Mở rộng Pipeline — E10 (`H5`) (`benchmarks/e10_pipeline_scale.py`)
Thử nghiệm tổng hợp 556 nhóm (bang × tháng) lặp lại tại `1×` (`96,470` dòng) đến `10×` (`964,700` dòng), đo 1 warm-up + 3 lượt:
- **Khớp kết quả:** 100% khớp **556 nhóm** giữa `P1` (Spark DF), `P2` (MongoDB Aggregation) và `P3` (`pymongo` + `pandas`) ở mọi quy mô.
- **Tại quy mô `10×` (`964,700` dòng):** `P2` hoàn thành trong **1,007.19 ms** với **0.68 MB RAM Python**, nhanh gấp **6.8×** so với `P3` (**6,850.76 ms**, tiêu tốn **880.36 MB RAM Python** — tăng `10.11×`), còn `P1` đạt **3,404.36 ms** (`0.54 MB` Python / `1,052.16 MB` JVM heap) và mở rộng gần như tuyến tính. **H5 Đạt.**

### 5.3. Hiệu năng Tầng Cache API — E13 (`H9`) (`benchmarks/e13_api_cache_bench.py`)
Đo đồng thời ở `10, 50, 100` concurrent users (`0.0%` lỗi ở mọi cấu hình):
- Tại **`100` concurrent users:**
  - `C0` (`CACHE_MODE=off`): `54.11 RPS` · p95 latency **`3,991.92 ms`**
  - `C1` (`CACHE_MODE=memory` LRU): `452.19 RPS` (`8.36×`) · p95 latency **`548.57 ms`**
  - `C2` (`CACHE_MODE=redis` warm): **`445.67 RPS` (`8.24×`)** · p95 latency **`524.71 ms`** (**giảm 86.86% p95**)
- **H9 Đạt:** Bộ nhớ đệm giúp tăng thông lượng trên 8 lần và cắt giảm gần 87% độ trễ đuôi p95 dưới tải đồng thời cao.

---

## 6. Giao diện Web, API & Đóng gói serving

- **Precomputed Read Models (`orders_view`, `geo_grid`, `route_matrix`, `agg_sellers`):** Nạp sẵn vào MongoDB kèm chỉ mục ESR hỗ trợ phân trang keyset và truy vấn tuyến/bản đồ lưới `0.5° × 0.5°`.
- **FastAPI (`api/`):** Chỉ đọc (`GET`/`POST /predict`), hỗ trợ chuyển đổi `CACHE_MODE=redis|memory|off`, nạp trực tiếp thư mục bundle hoặc checkpoint `best.pt` qua `RestrictedUnpickler` không phụ thuộc PyTorch lúc serving, trả xác suất hiệu chỉnh Platt và phân rã SHAP theo nhóm biến.
- **React 19 + TypeScript (`web/`):** Gồm Dashboard KPI, Danh sách & Chi tiết đơn hàng + SHAP, Chất lượng dữ liệu, Phân tích Spark SQL + Bản đồ lưới `geo_grid`, Lộ trình R / ML / XAI / MapReduce / Tuần 7 (`E3, E4, E6, E7`) / Benchmark Hệ thống (`E10, E13`) và dự đoán What-if tương tác.

---

## 7. Hạn chế & Hướng phát triển

1. **Giới hạn thông tin trước giao hàng (Scenario A):** Khi chưa có diễn biến vận chuyển thực tế sau đặt hàng, `AP_low` tối đa quanh ~0.256 (so với ~0.513 ở Scenario B), phản ánh đúng giới hạn tín hiệu tự nhiên tại thời điểm tạo đơn.
2. **Độ phủ biến thể `MLP` & `M1`:** PyTorch `MLP` mới benchmark trên nhánh `clean stratified` (`M0`), và nhánh `M1` mới đánh giá 4 mô hình chính (`b0, b1, rf, xgb`); có thể mở rộng thêm lên `temporal` nếu cần đối chiếu sâu hơn.
3. **Quan trắc thời gian thực:** Có thể bổ sung Prometheus/Grafana metrics cho FastAPI và kiểm thử E2E tự động (Playwright) vào quy trình CI/CD trong giai đoạn sản xuất hóa.
