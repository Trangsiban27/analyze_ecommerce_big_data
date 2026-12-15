# T10 · Raw/Repaired cùng membership và nhãn

## Kết quả

**PASS cho assertion trước fit/chấm và audit cohort E2 đã lưu.** Assertion mới kiểm tra Raw/R1 ở train, val_tune, val_calibrate và test; mọi split phải không rỗng, có `order_id` duy nhất, nhãn không null, đúng tên split, cùng ID và cùng label theo ID. Thứ tự dòng có thể khác vì việc ghép cặp theo khóa.

Guard được gọi ngay sau khi dựng `branch_frames` và trước `score_custom_branch`, nên sai khác ID/label làm dừng run trước khi fit Raw hoặc R1. Tập R1+R2 tiếp tục dùng bundle/prediction E1 đã niêm phong.

### Audit artifacts E2/E1/G1

| Kiểm tra | Kết quả |
|---|---:|
| Order hash train khớp G1 | Có |
| Order hash val_tune khớp G1 | Có |
| Order hash val_calibrate khớp G1 | Có |
| Test có nhãn trong E2 | 13.558 mã đơn duy nhất |
| Positive / negative | 1.377 / 12.181 |
| ID test E2 so với E1 XGBoost primary | Khớp toàn bộ; chênh lệch 0 |
| Label test E2 so với E1 XGBoost primary | Khớp toàn bộ; sai khác 0 |
| E2 output hash so với manifest | Tất cả khớp |

E2 ghi một cột `label_main` chung cùng ba cột score trong mỗi hàng prediction; ba metric branch đều dùng 13.558 nhãn. `test_membership_sha256` E2 khớp artifact membership E1. Regression test chấp nhận reorder dòng nhưng từ chối ID lệch, label lệch, ID trùng, split sai hoặc split rỗng.

## Regression

Lệnh:

```text
.venv/bin/pytest -q 04_ml/tests/test_v6_e2.py
```

Kết quả: **4 passed**.

## Giới hạn

- E2 đã lưu được tạo trước khi assertion mới được thêm. Artifact hiện có được audit theo hash và đối chiếu với E1; E2 không được chạy lại vì test đã được xem trong đánh giá hồi cứu.
- Hash code `run_v6_e2.py` trong manifest mô tả phiên bản đã tạo artifact cũ; code hiện tại có thêm guard. Không gán guard mới cho lần fit/chấm lịch sử.
- E2/E1 vẫn là retrospective, test `partially_exposed`, formal protocol `draft`. PASS T10 không chuyển chúng thành holdout độc lập.
