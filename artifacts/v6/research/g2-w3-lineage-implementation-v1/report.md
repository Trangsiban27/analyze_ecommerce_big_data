# G2 W3 — khóa lineage score và SHAP

**Thời điểm:** 2026-12-15 (Asia/Ho_Chi_Minh)

## Phát hiện

Rà soát `get_order_detail` cho thấy checker cũ chỉ so `model_id`/`run_id` và `bundle_hash`. Nó có thể chấp nhận score và SHAP thiếu hoặc lệch `feature_version` hay `data_version`, chưa đáp ứng T21.

## Thay đổi

- Checker so đủ `model_id`, `bundle_hash`, `feature_version` và `data_version`, hỗ trợ alias `run_id`, `risk_bundle_hash`, `risk_feature_version`, `risk_data_version`.
- Thiếu bất kỳ thành phần nào trả `MODEL_LINEAGE_UNVERIFIED`; giá trị khác nhau trả `MODEL_VERSION_MISMATCH`. Luồng hiện có sẽ tính lại score cùng SHAP từ serving bundle nếu có feature snapshot, nếu không thì giữ fail-closed.
- Serving bundle dùng `feature_version` khai báo trong metadata nếu có. Với bundle cũ chưa khai báo, mã tạo fingerprint SHA-256 ổn định từ scenario và `preprocess` artifact để gắn cùng lần tính score/SHAP.
- Cache order detail khóa thêm feature version và model data version; source data version tiếp tục được khóa bởi cache service.
- Order detail hiển thị model ID, bundle hash, feature version và model data version.

## Trạng thái nghiệm thu

Regression chạy ngày 2026-12-15 bằng `.venv/bin/python -m pytest -q api/tests/test_order_lineage.py api/tests/test_api.py::test_predict_explain_and_experiments_with_synthetic_bundle`: **12 passed** (1 cảnh báo deprecation từ Starlette/httpx). Test bao phủ mismatch/missing từng trường, alias lineage, fingerprint ổn định, `/predict` và detail synthetic xác nhận cặp score/SHAP cùng lineage; thiếu lineage khiến endpoint tính lại cả cặp.

Đây là bằng chứng regression kỹ thuật với bundle synthetic, chưa phải parity trên bundle `EVALUATED_V6` hoặc kiểm tra persistence MongoDB. Không có browser runtime trong môi trường này. Vì vậy T21/T12 parity và browser UI vẫn cần log nghiệm thu trước khi đánh dấu PASS. [Checker lineage](../../../../api/app/services/orders_service.py) · [Bundle serving](../../../../api/app/ml/predictor.py) · [Order detail UI](../../../../web/src/pages/OrderDetailPage.tsx) · [Regression lineage](../../../../api/tests/test_order_lineage.py) · [Regression endpoint](../../../../api/tests/test_api.py)
