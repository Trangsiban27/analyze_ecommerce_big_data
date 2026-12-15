# G2 W3 — HTTP + Mongo với bundle G1 A_core

**Ngày kiểm tra:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Loại bằng chứng:** `TECHNICAL_FIXTURE` trên bundle `DEVELOPMENT_ONLY`

## Phát hiện và sửa lineage

Bundle G1 `v6_a_core_dev_4a498bda7d57` khai báo `data_version=v6_g0_development` trong `metadata.json`, trong khi `threshold.json` để trường này là `null`. Loader trước đó gọi `str(threshold_cfg.get("data_version", metadata...))`, vì vậy ghi lineage thành chuỗi sai `"None"` thay vì lấy version từ metadata.

Loader hiện ưu tiên `threshold.json` khi giá trị có nội dung, sau đó fallback về metadata; chỉ dùng `"1"` nếu cả hai đều thiếu. Regression bao phủ null/rỗng, ưu tiên threshold và default. Chạy:

```text
.venv/bin/python -m pytest -q api/tests/test_order_lineage.py api/tests/test_api.py::test_predict_explain_and_experiments_with_synthetic_bundle
14 passed, 1 warning
```

## HTTP + Mongo fixture

- API tạm dùng code hiện tại, `CACHE_MODE=off`, database cô lập `olist_w3_g1_fixture` và bundle chỉ đọc `artifacts/v6/research/g1-development-h60-v1/xgb_bundle`.
- Fixture có một order `W3-G1-F001` cùng feature snapshot đủ cho hợp đồng A_core.
- Bundle hash: `a0ea0ec1a7ec7d310c6332679389357efe673d892eb114d984e27ded52b04449`.
- Feature version: `A_CORE_CHECKOUT_V1`; data version trả về từ metadata: `v6_g0_development`.

| Ca | Kết quả |
|---|---|
| Chưa có prediction/SHAP đã lưu | API chấm score và SHAP trực tiếp, đủ 4 lineage field bằng nhau |
| Prediction và SHAP persisted có lineage khớp | API đọc lại cả cặp persisted |
| `feature_version` của SHAP persisted bị đổi | API tính lại cả score và SHAP; response mang cùng lineage của bundle G1 |

Container API tạm đã xóa, database fixture đã drop. Sau cleanup, `olist.orders_view` production vẫn có 96.470 đơn.

## Giới hạn

Bundle G1 có evidence `DEVELOPMENT_ONLY`; manifest của run còn `draft`, test exposure `partially_exposed`. Fixture này xác nhận hành vi W3 và lineage cho bundle A_core thực tế của G1, nhưng không nâng bundle thành `EVALUATED_V6`, không đóng T11/T12/T21/T28 và không thay browser acceptance. Production serving model không bị đổi.
