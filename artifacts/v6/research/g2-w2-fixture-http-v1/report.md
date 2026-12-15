# G2 W2 — HTTP kiểm chứng tie, null và cursor trên fixture

**Thời điểm:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Code:** `047cd34` + `14d289b`; kiểm tra bổ sung sau commit `99381e7`

**Loại bằng chứng:** `TECHNICAL_FIXTURE`, gọi HTTP thật tới API local; kèm unit regression cho cursor.

## Cô lập dữ liệu

Khởi động API tạm trên cổng `8001`, trỏ tới MongoDB database `olist_t22_fixture` và Redis DB `5`. Fixture có 8 đơn, một model M0 chọn được (`t22-fixture-m0`), các trường bundle/feature/data version cố định. Không ghi vào database `olist`. Sau khi kiểm tra, đã xóa container và database fixture; xác nhận `olist.orders_view` vẫn có 96.470 dòng.

Các ca trong fixture:

| Đơn | Điểm lưu | Ca cần kiểm tra |
|---|---:|---|
| `T22-F001` | 0,99 | Điểm cao nhất |
| `T22-F002` | 0,90 | Điểm hòa ở cuối trang 1 |
| `T22-F003` | 0,90 | Điểm hòa ở đầu trang 2 |
| `T22-F004` | 0,80 | Điểm kế tiếp |
| `T22-F005` | 0,70 | Điểm thấp nhất có lineage đúng |
| `T22-F006` | 0,999 | Điểm lưu cao nhưng sai model/thiếu lineage |
| `T22-F007` | null | Không có điểm |
| `T22-F008` | 0,995 | Review 3 sao, phải bị loại khỏi quần thể M0 |

Thời gian mua tăng theo mã fixture; xếp hạng điểm giảm dần cho kết quả khác với thứ tự mặc định theo thời gian mua giảm dần.

## Request và kết quả

Gọi `GET /orders/risk-models?source=auto`, sau đó gọi `GET /orders` với `sort_by=risk_score`, `sort_dir=desc`, `customer_state=SP`, `limit=2` và cursor kế tiếp cho tới hết dữ liệu.

| Kiểm tra | Kết quả |
|---|---|
| Model chọn được | 1: `t22-fixture-m0` |
| Các trang | `[F001,F002]`, `[F003,F004]`, `[F005,F006]`, `[F007]` |
| Thứ tự điểm hiệu lực | `0,99`, `0,90`, `0,90`, `0,80`, `0,70`, null, null |
| Tie qua biên trang | Đạt; `F002` trước `F003` theo `order_id ASC` |
| Điểm sai lineage | Đạt; `F006` trả điểm và alert null dù điểm lưu là 0,999 |
| Null-last | Đạt; `F006` và `F007` ở cuối, theo `order_id ASC` |
| M0 review 3 sao | `F008` bị loại |
| `total_matching` / `risk_scored_matching` | `7 / 5` |
| ID trùng hoặc thiếu trong quần thể đã lọc | Không có |
| Lineage response | Model, bundle hash, feature version, model data version và source data version được trả về |
| Dùng cursor cũ sau khi đổi filter SP → RJ | HTTP `400`, cursor bị từ chối |

## Regression tự động

Thêm [unit regression cho W2 cursor](../../../../api/tests/test_risk_cursor.py), chạy bằng `.venv/bin/python -m pytest -q api/tests/test_risk_cursor.py`: **2 passed**. Ca này khóa comparator tie/null và từ chối cursor khi filter hash hoặc bundle hash đổi. Nó kiểm tra logic cursor trong service; kết quả phân trang aggregation thực tế vẫn dựa trên HTTP fixture ở trên.

## Kết luận và giới hạn

Các điều kiện API của T22 đã đạt trên fixture cô lập và có unit regression bảo vệ logic cursor. Không có công cụ browser hoặc browser runtime cài trong môi trường này nên chưa kiểm tra giao diện W2 trên browser. Vì vậy T22 API có bằng chứng fixture, còn nghiệm thu toàn màn hình W2 vẫn chưa hoàn tất.
