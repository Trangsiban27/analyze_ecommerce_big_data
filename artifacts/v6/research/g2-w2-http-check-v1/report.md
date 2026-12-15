# G2 W2 — HTTP đối soát ranking hai trang

**Thời điểm:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Môi trường:** API local qua Docker Compose; MongoDB local, read-only request.

**Code/data version:** commit `14d289b`; `DATA_VERSION=1`.

## Request

- `GET /orders/risk-models?source=auto` trả về một model có thể chọn: `xgb_scenario_a_m0_clean`, evidence `LEGACY_RUN`.
- Gọi `GET /orders` với `sort_by=risk_score`, `sort_dir=desc`, `source=auto`, `limit=5`, `customer_state=SP`, cùng `risk_model_id` và `risk_bundle_hash` trả trang đầu và cursor.
- Dùng cursor và giữ nguyên các bộ lọc/version đó để lấy trang kế tiếp.

## Kết quả quan sát

| Điều kiện | Kết quả |
|---|---|
| Số trang / số dòng | 2 trang / 5 + 5 |
| Filter SP còn nguyên ở trang kế tiếp | Đạt |
| ID trùng giữa hai trang | 0 |
| `risk_score DESC` trên 10 dòng trả về | Đạt |
| Thứ tự các cặp trả về | Phù hợp với comparator; chưa tạo fixture tie qua biên trang |
| Model/bundle lineage của dòng có điểm | Khớp model đã chọn |
| Quần thể sau lọc / có điểm | 37.080 / 37.080 |
| Source data version | `1` |

## Giới hạn

Mongo hiện có 96.470/96.470 rows với `risk_score` dạng số; không có dòng null để kích hoạt ca null-last. Chưa có fixture cố định tie qua ranh giới trang và chưa chạy browser check. Vì vậy đây là đối soát HTTP một phần, **không** phải T22 PASS. Điểm đang dùng `LEGACY_RUN`, không phải kết quả bundle đã nghiệm thu V6.
