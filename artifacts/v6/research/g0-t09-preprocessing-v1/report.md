# T09 · Preprocessing train-only

## Kết quả

**PASS cho preprocessing A_core của G1 và transform trên cohort E1.** Median và category vocabulary được fit từ train; validation/test chỉ được transform bằng artifact đã fit. Pipeline A_core hiện không có bước capping.

### Kiểm tra đường fit/transform

- `run_v6_development.py` gọi `fit_preprocess(frames["train"], predictors)`; chỉ train được truyền vào bước fit.
- Một `FeatureTransformer` được khởi tạo từ artifact đó, sau đó transform train, `val_tune` và `val_calibrate`. E1 nạp `preprocess.json` trong bundle G1 để transform test, không fit lại.
- Bundle G1 ghi `fitted_on: train`, 6 numeric medians, vocabulary category được tạo từ train và `quantile_bounds: {}`.
- Tái dựng cohort train từ 9 CSV theo split/H=60 cho 14.096 đơn S_A. Chạy `fit_preprocess` trên cohort đó với predictor list trong manifest G1 cho kết quả tham số bằng chính xác JSON `xgb_bundle/preprocess.json` đã lưu.
- SHA-256 của `preprocess.json`: `695c5508ae6851788b187970927ad891a0c5c2d3c4cb2c6a847defe616061c14`.

| Numeric feature | Median trong bundle |
|---|---:|
| `purchase_month` | 4,00 |
| `purchase_weekday` | 3,00 |
| `item_count` | 1,00 |
| `seller_count` | 1,00 |
| `total_price` | 84,90 |
| `total_freight` | 16,63 |

State vocabulary lưu các mức quan sát trong train cùng `other`; ZIP prefix chỉ có mức dự phòng `other` do không mức nào đạt ngưỡng 25 đơn trong train. Giá trị category mới khi transform được map vào `other`. Numeric bị thiếu được điền median đã lưu. Transform không thay đổi artifacts đã fit.

### Capping

A_core không dùng capping: bundle có `quantile_bounds` rỗng, nên giá trị ngoài miền không bị chặn trong transform. Kiểm thử riêng của `QuantileCapper` xác nhận khi thành phần này được dùng ở pipeline khác, percentile bounds được fit trên train rồi áp dụng cho test; không xem đó là capping đã chạy trong G1.

## Regression

Lệnh:

```text
.venv/bin/pytest -q 04_ml/tests/test_v6_development.py::test_train_only_preprocess_maps_unknown_zip_and_top_k_breaks_ties_by_id 04_ml/tests/test_ml_prep.py::test_quantile_capper_train_only_bounds_and_null_preservation
```

Kết quả focused: **2 passed**. Chạy toàn bộ `test_v6_development.py` cùng ca capper: **4 passed**. Ca V6 kiểm tra median train, category chưa thấy, metadata `fitted_on`, không có capping A_core và tính stateless khi transform giá trị cực trị. Ca capper kiểm tra bounds lấy từ train, transform test không làm đổi bounds và giữ null.

## Giới hạn lineage

Artifact preprocessing G1 được đối chiếu bằng cách fit lại tham số trên cohort train đã tái dựng; đây không phải tái chạy toàn bộ huấn luyện G1. SHA hiện tại của `04_ml/run_v6_development.py` (`4c36bab3…`) khác SHA được ghim trong manifest G1 (`a7f375d0…`), dù `v6_development_protocol.py` và `features/transform.py` vẫn trùng hash G1. Vì vậy, kết luận T09 chỉ xác nhận đường fit/transform và preprocessing artifact, không xác nhận toàn bộ run G1 được tái lập nguyên trạng.
