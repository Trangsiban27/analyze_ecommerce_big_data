# T08 · Temporal split và maturity của nhãn

## Kết quả

**PASS cho split/maturity mechanics trên dữ liệu phát triển và cohort E1 hồi cứu.** PASS này không khóa protocol chính thức, không xác nhận test độc lập và không xác minh timezone hoặc thời điểm hoàn tất snapshot nguồn.

### Kiểm tra trên tập phát triển

Chạy `development_data` và `development_membership` với `H=60`, ba cutoff lần lượt là `t_fit=2017-09-01`, `t_tune=2018-01-01`, `t_lock=2018-05-01`. Mỗi khoảng mua dùng biên trái đóng, biên phải mở. Các tập có mã đơn không giao nhau.

| Split | Đơn trong cửa sổ | Mature tại mốc | Có nhãn S_A | Dương | Âm | Chưa đủ H | Giao chưa quan sát tại mốc | Giao sau H | Thiếu review trong H | Review trễ đã quan sát |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Train / `t_fit` | 23.297 | 15.128 | 14.096 | 1.563 | 12.533 | 8.169 | 776 | 31 | 225 | 68 |
| Val_tune / `t_tune` | 22.133 | 9.027 | 8.613 | 907 | 7.706 | 13.106 | 295 | 10 | 109 | 18 |
| Val_calibrate / `t_lock` | 28.147 | 14.274 | 13.625 | 2.208 | 11.417 | 13.873 | 419 | 49 | 181 | 33 |

`S_A` chỉ gồm đơn mature, giao trong H và có phản hồi đầu hợp lệ trong H. Review đã đến trước cutoff nhưng đến sau H được ghi là review trễ, thuộc `MISSING_REVIEW_IN_H`, và không được gán nhãn. Đơn có review nhanh nhưng chưa đủ H vẫn bị loại khỏi mốc fit/tune/calibrate.

### Kiểm tra tập test E1

Test dùng cửa sổ mua `[2018-05-01, 2018-09-01)` và cutoff chính `2018-09-02 23:59:59` theo đồng hồ CSV. Đối soát `test_membership.parquet` với `cohort_coverage.csv`:

| Cutoff | Mã đơn ứng viên | Mature | Right-censored | Có nhãn trong H | Follow-up mature vượt cutoff | Nhãn trên đơn chưa mature |
|---|---:|---:|---:|---:|---:|---:|
| Chính, 2018-09-02 | 25.844 | 13.868 | 11.976 | 13.558 | 0 | 0 |
| Lùi 7 ngày, 2018-08-26 | 25.844 | 12.499 | 13.345 | 12.219 | 0 | 0 |

Mỗi kịch bản có đủ 25.844 `order_id` duy nhất; disposition `S_A` khớp chính xác với các nhãn khác-null. Các cột nhãn ở phần test candidate của preflight vẫn để trống cho đến bước đánh giá hồi cứu E1. Các hash artifact kết quả E1 khớp manifest.

Probe phân hoạch theo cùng các ranh giới có 23.297 train, 22.133 val_tune, 28.147 val_calibrate và 25.844 test candidate; tổng giao giữa mọi cặp tập bằng 0. Mốc cuối `b4=2018-09-01` là biên loại trừ của cửa sổ test, không phải ngày kết thúc quan sát nhãn.

## Regression

Lệnh:

```text
.venv/bin/pytest -q 04_ml/tests/test_v6_temporal_split.py 04_ml/tests/test_v6_preflight.py::test_temporal_maturity_boundaries_b_order_and_label_blind_test
```

Kết quả: **2 passed**. Ca mới kiểm tra biên trái inclusive ở từng split, ba cutoff, nhãn đến nhanh nhưng chưa mature, review quan sát sau H, giao sau H, điều kiện đúng tại H, test không đưa nhãn vào feasibility và lọc maturity tại cutoff quan sát.

## Giới hạn

- `t_observation_end=2018-09-02 23:59:59` là proxy theo độ phủ sự kiện. Timestamp xa nhất trong các nguồn gồm purchase/delivery `2018-10-17` và review answer `2018-10-29`; điều đó không chứng minh nguồn đã hoàn tất tại cutoff đề xuất.
- Timezone nguồn chưa được xác minh; các mốc giữ theo giờ lịch không timezone trong CSV.
- E1 có `test_independence_status=partially_exposed`; báo cáo và metric là hồi cứu.
- Protocol V6 chính thức và bundle G1 vẫn `draft`/`DEVELOPMENT_ONLY`. Chưa đánh dấu T16–T18 hoặc T25–T27 đạt.
