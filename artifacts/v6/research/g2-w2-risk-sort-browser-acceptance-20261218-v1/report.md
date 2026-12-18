# G2 / W2 — browser acceptance cho sắp xếp điểm rủi ro

**Thời điểm:** 2026-12-18 18:51 ICT
**Môi trường:** `olist-commerce` Compose, `http://localhost:8088/admin/research/orders`, phiên `RESEARCHER`
**Loại bằng chứng:** `BROWSER_ACCEPTANCE`
**Kết quả:** `PASS_BROWSER_RISK_SORT_TWO_PAGES`

## Phạm vi

Chọn chế độ sắp xếp theo điểm rủi ro trong W2, rồi chuyển từ trang 1 sang trang 2. Kiểm tra thứ tự trong từng trang, ranh giới giữa hai trang, và việc lựa chọn model/lineage/mẫu số giữ nguyên sau khi chuyển trang.

## Model và quần thể hiển thị

- Model: `xgb_scenario_a_m0_clean`
- Bundle SHA-256: `09c0eca23337585463c5e7ec62d97a44504e5eb3b13d305ff7f2840b2d9c10e6`
- Target/population: M0; review 1–2 sao so với 4–5 sao, loại 3 sao
- Feature: `A:repaired_r1_r2@1.0`
- Model data version / source data version: `1 / 1`
- Evidence lineage: `LEGACY_RUN`
- Sau bộ lọc: 87.916 đơn đã review, 87.916 đơn có điểm
- Page size: 10

## Điểm rủi ro quan sát được

| Trang | Điểm hiển thị theo thứ tự |
|---|---|
| 1 | 75,7; 75,7; 75,5; 74,9; 74,8; 74,7; 74,3; 73,8; 73,5; 73,5 |
| 2 | 73,4; 73,4; 73,0; 73,0; 72,9; 72,9; 72,8; 72,6; 72,4; 72,2 |

Hai trang đều giảm dần; điểm cuối trang 1 (73,5) lớn hơn hoặc bằng điểm đầu trang 2 (73,4). Chuyển trang giữ nguyên model, bundle hash, feature/data version và mẫu số. Các tham chiếu giả danh hiển thị trên 20 dòng quan sát được là khác nhau.

## Kết luận và giới hạn

Browser acceptance xác nhận thao tác sắp xếp W2 qua hai trang đầu cho dữ liệu/model hiện được chọn. Cùng với HTTP fixture đã kiểm tra tie-break, null-last, filter/cursor binding và bốn trang, đây là bằng chứng giao diện cho luồng ranking.

Điểm đang hiển thị thuộc `LEGACY_RUN`, không phải bundle `EVALUATED_V6` hoặc release đã nghiệm thu. Kiểm tra này không xác nhận mọi trang, calibration, chất lượng dự báo, protocol lock, test independence, hay thứ tự trên mọi trang của tập dữ liệu. Không có claim model-release hoặc `MEASURED_V6`.
