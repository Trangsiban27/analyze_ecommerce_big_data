# G2 W3 — kiểm tra HTTP và Mongo lineage

**Ngày kiểm tra:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Mã nguồn:** `ca95fcb` (lineage checker), `e8f7f4e` (regression)  
**Loại bằng chứng:** `TECHNICAL_FIXTURE`

## Mục tiêu

Kiểm tra qua order detail API rằng score và SHAP được đọc như một cặp khi lineage khớp, và cả hai được tái tính khi SHAP đã lưu có `feature_version` sai.

## Cấu hình fixture

- Mongo database cô lập: `olist_w3_fixture`, một order `W3-F001` cùng feature snapshot.
- API tạm chạy trên cổng `8002`; database production không được dùng làm nơi ghi fixture.
- Serving bundle có sẵn trong môi trường là `xgb_scenario_a_m0_clean`, evidence `LEGACY_RUN`; không có bundle `EVALUATED_V6` để kiểm tra.
- Bundle hash: `09c0eca23337585463c5e7ec62d97a44504e5eb3b13d305ff7f2840b2d9c10e6`.
- Feature version do transformer fingerprint tạo: `transformer-sha256:5596ffde9cdc819bef872735d3f88595493f6ab14c93d1239a51d3afe0a3d211`.
- Model data version: `1`; fixture source data version: `w3-fixture-v2`.

## Kết quả

1. Detail request không có prediction/SHAP persisted trả về score và explanation được phục vụ cùng lúc; bốn trường `model_id`, `bundle_hash`, `feature_version`, `data_version` khớp nhau.
2. Sau khi ghi cặp prediction/SHAP có lineage khớp vào Mongo fixture, detail request với source query khác đọc lại cặp persisted đó (`matching_persisted_pair_reused=true`).
3. Khi chỉ đổi `feature_version` của SHAP persisted, detail request kế tiếp không ghép explanation cũ với prediction mới: API tính lại cả score lẫn SHAP (`feature_mismatch_recomputed_both=true`), trả `live_serving_model` và bốn trường lineage đồng nhất.

## Dọn fixture và kiểm tra dữ liệu

Đã xóa API container tạm và drop database `olist_w3_fixture`. Xác nhận database fixture không còn; `olist.orders_view` còn 96.470 đơn sau cleanup.

## Giới hạn nghiệm thu

Đây là kiểm tra đường đi HTTP + Mongo kỹ thuật với bundle `LEGACY_RUN`, không xác nhận parity T11/T12/T21 trên bundle `EVALUATED_V6`, không chứng minh browser UI, và không thay thế bộ parity T21/T28 theo tập đã khóa. Vì vậy G2/W3 vẫn `PARTIAL_V6`; cần chạy lại cùng kiểm tra trên bundle V6 đã đánh giá và nghiệm thu giao diện trước khi đóng.
