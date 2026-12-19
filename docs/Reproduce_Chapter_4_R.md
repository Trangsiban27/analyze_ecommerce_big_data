# Tái lập phân tích R Chương 4

## Phạm vi

Hướng dẫn chạy lại gói R hồi cứu hiện hành từ snapshot, Parquet và kết quả E1/E8 đã được hash-pin trong repository. Runner không nạp hoặc sửa MongoDB; nó dừng nếu source run, digest, protocol, file đầu vào hay mã nguồn khác với manifest. Đây là tái lập trên cùng dữ liệu lịch sử, không phải kiểm định độc lập mới.

## Môi trường đã ghi nhận

- macOS arm64; Python `3.14.5`; R `4.6.2`.
- Python dependencies: [`requirements.txt`](../requirements.txt), gồm pandas, NumPy, PyArrow, scikit-learn và PyMongo cùng các package dự án.
- R: base R; `MASS` được dùng cho phân tích ordinal nếu có. Xem [sessionInfo đã lưu](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/sessionInfo.txt).
- Bản chụp package Python cài đặt trên máy này: [`python-packages.txt`](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/python-packages.txt), [environment record](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/environment.json) và [package manifest](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/manifest.json). Builder xác minh hash code Chương 4 trước khi ghi nhận môi trường.
- Snapshot lineage: source run `f35607e5ab324790989cc982bf8697b0`, data version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- E1: `v6-e1-retrospective-h60-r1`; H=60; `FIRST_VALID_REVIEW_ANSWER`; protocol SHA-256 `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.
- Seed `42` cho bootstrap và metric bootstrap trong R; hai R script dùng `Rscript --vanilla`. Seed được cố định trong runner/script, không có flag chọn seed.

## Lệnh chạy

Từ root repository, chọn một thư mục output mới để không ghi đè bundle đã lưu:

```bash
./.venv/bin/python 04_ml/run_v6_chapter4_r.py \
  --output-dir artifacts/v6/research/ch4-r-reproduction-YYYYMMDD-run01
```

Thay `YYYYMMDD-run01` bằng mã run duy nhất. Không dùng `ch4-r-analysis-current-lineage-v2` làm output vì thư mục này là bằng chứng tham chiếu đã lưu. Runner cần các thư mục G0/E1/E8 cùng dataset CSV gốc đang có trong repository.

## Acceptance và sai số cho phép

**Điều kiện phải khớp tuyệt đối:** source run/data version/digest, protocol hash, hash tất cả input/code, số hàng mỗi split, số đơn/nhãn của S_A và S_B, danh sách bốn model và số prediction theo model.

**Kết quả số:** với cùng phiên bản Python/R và dependency snapshot, metric được làm tròn tối đa 4 chữ số trong report phải lệch không quá `0.0001` (absolute) so với bảng tham chiếu. Không so sánh hash output giữa ngày chạy khác nhau vì `created_on`, `generated_at` và session metadata có thể đổi; thay vào đó xác minh manifest input/code hashes và số liệu số. Nếu phiên bản môi trường khác, ghi rõ phiên bản và xem các khác biệt như sai lệch cần review, không tự động gắn PASS.

| Kỳ vọng | Giá trị tham chiếu |
|---|---|
| Development orders | train 23.297; val_tune 22.133; val_calibrate 28.147 |
| Test candidate / mature / S_B eligible | 25.844 / 13.868 / 13.246 |
| S_A labeled / low-rating | 13.558 / 1.377 |
| Model IDs | logistic, random_forest, spark_gbt, xgboost |
| XGBoost ROC-AUC / AP | 0,5878 / 0,1804 |
| Random Forest ROC-AUC / AP | 0,5939 / 0,1826 |

Các số trên có thể đối chiếu trong [Ch4 report](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), [sample flow](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/sample_flow.csv) và [model metrics](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/model_metrics.csv). Một lần chạy đạt acceptance vẫn là đánh giá hồi cứu: protocol `draft`, test `partially_exposed`; không diễn giải là independent validation hoặc hiệu năng online.

## Hồ sơ cần lưu khi tái chạy

Giữ nguyên `manifest.json`, `sessionInfo.txt`, `report.md`, bảng `sample_flow.csv`, `model_metrics.csv`, log stdout/stderr và mã thư mục output. Trước khi chia sẻ, kiểm tra manifest vẫn ghi đúng trạng thái `draft` / `partially_exposed` và các caveat snapshot/timezone.
