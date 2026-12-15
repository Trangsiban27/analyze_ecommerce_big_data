# T12 · SHAP bundle, additivity, and value-space audit

**Kết quả:** PASS trên technical fixture G1 `DEVELOPMENT_ONLY`, với 12,541 dòng SHAP trong ledger G2. Đây là audit lại artifact đã có, không fit model, không tạo score mới và không tính metric test.

| Kiểm tra | Kết quả |
|---|---:|
| SHAP `model_id` lệch bundle | 0 |
| SHAP `bundle_hash` lệch bundle | 0 |
| Không gian khác `log_odds` | 0 |
| Sai khác SHAP nhóm tối đa so native batch | 0 (ngưỡng 1e-06) |
| Sai khác base value tối đa so native batch | 0 |
| Sai số `base + ΣSHAP = raw margin` tối đa, tính lại từ ledger | 2.80759653448e-06 (ngưỡng 1e-05) |

- API chặn trả SHAP nếu additivity sai quá `1e-5`; response ghép score và SHAP trong cùng payload, mang chung model và bundle. HTTP/Order worker fixture G2 xác nhận payload này được parse.
- Admin risk UI ghi rõ SHAP thuộc log-odds. Order detail UI chuyển tiếp `shap_space` và hiển thị `log_odds`, `probability` hoặc trạng thái chưa khai báo.
- Bundle gốc là `DEVELOPMENT_ONLY`; cohort test `partially_exposed`, protocol `draft`. Vì vậy T12 chưa đạt release gate `EVALUATED_V6` và không phải xác nhận độc lập.

Nguồn ledger và lần chạy batch/API: [G2 report](../g2-serving-parity-fixture-v1/report.md). T12 audit manifest khóa hash nguồn, bundle, API và UI.
