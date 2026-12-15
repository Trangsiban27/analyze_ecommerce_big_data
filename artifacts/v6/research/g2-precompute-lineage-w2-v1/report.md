# G2 W2 — Precompute lineage vào `orders_view`

**Thời điểm:** 2026-12-15 (Asia/Ho_Chi_Minh)

**Mục tiêu:** Gắn lineage model/bundle/feature/data cho điểm rủi ro đã lưu để W2 chỉ xếp hạng trên một cohort có provenance rõ ràng.

## Thực hiện

- Chạy dry-run trước khi ghi: `.venv/bin/python 02_spark/precompute_views.py --dry-run`.
- Dry-run cho số lượng `orders_view=96.470`, `route_matrix=410`, `agg_sellers=2.970`, `geo_grid=1.272`.
- Chạy precompute với `--write-mongo`; các nguồn `clean_orders`, feature, seller và geo không bị sửa. Bốn read model được dựng lại từ nguồn.
- Kiểm tra Mongo read-only sau khi ghi: cả 96.470 rows có `risk_score`, `risk_model_id`, `risk_bundle_hash`, `risk_feature_version`, `risk_data_version`, target, population label và evidence.
- Rebuild và khởi động lại API/web local bằng `docker compose up -d --build api web`. TypeScript và Vite production build hoàn tất.

## Lineage đang có

| Trường | Giá trị |
|---|---|
| `model_id` | `xgb_scenario_a_m0_clean` |
| `bundle_hash` | `09c0eca23337585463c5e7ec62d97a44504e5eb3b13d305ff7f2840b2d9c10e6` |
| `feature_version` | `A:repaired_r1_r2@1.0` — suy ra từ `preprocess_tier` và version preprocessing vì metadata bundle chưa khai báo `feature_version` |
| Model `data_version` | `1` |
| Target/population | `M0`; review 1–2 sao so với 4–5 sao, loại 3 sao |
| Evidence | `LEGACY_RUN` |
| Threshold | `0.154307`; calibrated bằng Platt |
| Số điểm / cảnh báo | 96.470 / 26.684 |

Hash được tính bằng cùng quy tắc canonical với API bundle hash, gồm metadata, model, preprocess và threshold. Vì bundle được đánh dấu `LEGACY_RUN`, các điểm này có lineage nhưng không được xem là bằng chứng đánh giá V6.

## Giới hạn nghiệm thu

Đây là biên bản cập nhật read model, không phải log T22. Chưa chạy HTTP/browser regression cho thứ tự, tie-break, null cuối, filter/cursor hoặc phân trang qua hai trang. Vì vậy W2/G2 vẫn `PARTIAL_V6` và chưa được tuyên bố PASS.
