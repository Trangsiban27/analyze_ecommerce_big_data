# G2 / W2 — browser acceptance cho sắp xếp điểm rủi ro

**Thời điểm:** 2026-12-18 18:56 ICT
**Môi trường:** `olist-commerce` Compose, `http://localhost:8088/admin/research/orders`, phiên `RESEARCHER`
**Loại bằng chứng:** `BROWSER_ACCEPTANCE`
**Kết quả:** `PASS_BROWSER_RISK_SORT_FOUR_PAGES`

## Phạm vi

Chọn chế độ sắp xếp theo điểm rủi ro trong W2, rồi lần lượt chuyển từ trang 1 đến trang 4. Kiểm tra thứ tự trong từng trang, ranh giới giữa các trang, và việc lựa chọn model/lineage/mẫu số giữ nguyên sau khi chuyển trang.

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
| 3 | 72,2; 72,1; 72,0; 72,0; 72,0; 72,0; 71,9; 71,9; 71,9; 71,8 |
| 4 | 71,7; 71,5; 71,3; 71,3; 71,2; 71,2; 71,1; 71,0; 70,9; 70,9 |

Bốn trang đều giảm dần. Các ranh giới lần lượt là 73,5 → 73,4; 72,2 → 72,2; và 71,8 → 71,7, nên không có điểm tăng khi chuyển trang. Chuyển trang giữ nguyên model, bundle hash, feature/data version và mẫu số 87.916/87.916. HTTP fixture riêng xác nhận tie-break theo `order_id ASC`; UI chỉ hiển thị tham chiếu giả danh nên không tự xác nhận thứ tự tie theo ID gốc.

## Kết luận và giới hạn

Browser acceptance xác nhận thao tác sắp xếp W2 qua bốn trang đầu cho dữ liệu/model hiện được chọn. Cùng với HTTP fixture đã kiểm tra tie-break, null-last, filter/cursor binding và bốn trang fixture, đây là bằng chứng giao diện cho luồng ranking trên nhiều trang.

Điểm đang hiển thị thuộc `LEGACY_RUN`, không phải bundle `EVALUATED_V6` hoặc release đã nghiệm thu. Kiểm tra này không xác nhận các trang còn lại, calibration, chất lượng dự báo, protocol lock hay test independence. Không có claim model-release hoặc `MEASURED_V6`.
