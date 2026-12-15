# T16 · Maturity theo mốc đánh giá

**Kết quả:** PASS trên synthetic regression. Cùng một đơn được kiểm tra tại hai `t_eval`: ngày trước biên `purchase_time + H` bị `RIGHT_CENSORED`, đúng biên trở thành mature và vào `S_A` khi delivery/review đều trong H.

- `H = 10` ngày trong fixture; sai số biên thời gian: **0 giây**.
- Tại `t_eval = purchase_time + H - 1 ngày`: `matured=false`, nhãn null.
- Tại `t_eval = purchase_time + H`: `matured=true`, `disposition=S_A`, nhãn chính được giữ.
- Regression temporal-split đầy đủ: **2 passed in 0.50s**.

Đây là kiểm tra logic synthetic, không khóa H/protocol chính thức, không xác minh timezone dữ liệu nguồn và không khẳng định test độc lập. T08 vẫn là bằng chứng cohort retrospective; protocol `draft`, test `partially_exposed`.

[T08 cohort report](../g0-t08-temporal-split-v1/report.md) · [Regression source](../../../../04_ml/tests/test_v6_temporal_split.py)
