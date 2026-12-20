# Ba kết luận thống kê có thể bảo vệ — Chương 4

**Phạm vi:** tóm tắt ba hệ số đã có trong GLM R_A; script này không fit lại mô hình, không thử giả thuyết mới và không chọn ngưỡng/model từ test.
**Lineage:** source run `f35607e5ab324790989cc982bf8697b0`, data version `1`, source manifest SHA-256 `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`; E1 protocol `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.
**Quần thể:** S_A, H=60 ngày, `FIRST_VALID_REVIEW_ANSWER`, cutoff proxy `2018-09-02T23:59:59`. Mẫu GLM có 13.558 đơn đã gắn nhãn, 1.377 nhãn low-rating và 13.418 customer/review clusters.

| Kết luận | n | Mô hình/kiểm định | Effect size | 95% CI |
|---|---:|---|---:|---:|
| Nhiều seller so với một seller | 13.558 | Logistic R_A, cluster-robust | OR 3,592 | [2,651; 4,868] |
| Mỗi đơn vị tăng của item_count | 13.558 | Logistic R_A, cluster-robust | OR 1,514 | [1,380; 1,661] |
| Nhóm RJ so với SP | 13.558 | Logistic R_A, cluster-robust | OR 1,382 | [1,160; 1,648] |

`R_A` điều chỉnh theo `log2(price + 1)`, `log2(freight + 1)`, `item_count`, `multi_seller`, nhóm bang và tháng mua. Khoảng tin cậy dùng sandwich covariance gom cụm theo customer/review, hiệu chỉnh bậc tự do theo số cụm; xem `03_r_analysis/v6_selection_audit.R` và artifact GLM gốc. OR mô tả odds, không phải risk ratio.

## Diễn giải và giới hạn

- Ba hệ số đều có CI không chứa 1 trong phân tích hồi cứu này. Điều đó không chứng minh quan hệ nhân quả và không phải xác nhận dự báo độc lập.
- `multi_seller`, số mặt hàng và bang có thể đồng biến với nhiều đặc tính không quan sát được; không diễn giải OR là tác động khi can thiệp.
- Test đã `partially_exposed`, protocol vẫn `draft`; cutoff là proxy hồi cứu, timezone nguồn chưa được xác minh độc lập.
- `statistical_takeaways.csv` giữ đủ mẫu số, split, horizon, outcome policy và effect/CI để tái trích xuất. Số liệu gốc cùng model specification nằm tại [Ch4 report](../ch4-r-analysis-current-lineage-v2/report.md) và [GLM CSV](../ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv).

## Tái tạo gói tóm tắt

Từ root repository:

```bash
./.venv/bin/python scripts/build_v6_statistical_takeaways.py
```

Builder xác minh hash của GLM CSV theo manifest Chương 4 và dừng nếu lineage/status thay đổi. Generated at `2026-12-19T07:06:39+00:00`.
