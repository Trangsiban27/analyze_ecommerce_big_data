# Khảo sát H và mốc thời gian V6

Bản nháp G0. Các mốc dùng để khảo sát độ khả thi, H chính và ngưỡng cỡ mẫu vẫn chờ xác nhận. Thời điểm được giữ theo giờ cục bộ trong nguồn CSV. Mốc kết thúc quan sát là giả định của lần chạy này.

| H ngày | Tập | Số đơn | Đủ H | Có nhãn | Dương | Âm | Đủ điều kiện B |
|---:|---|---:|---:|---:|---:|---:|---:|
| 30 | train | 23.297 | 19.131 | 16.961 | 1.617 | 15.344 | 16.770 |
| 30 | val_tune | 22.133 | 16.735 | 14.812 | 1.552 | 13.260 | 14.472 |
| 30 | val_calibrate | 28.147 | 21.208 | 17.868 | 2.226 | 15.642 | 17.257 |
| 30 | test_candidate | 25.844 | 25.844 | — | — | — | — |
| 60 | train | 23.297 | 15.128 | 14.096 | 1.563 | 12.533 | 13.740 |
| 60 | val_tune | 22.133 | 9.027 | 8.613 | 907 | 7.706 | 8.357 |
| 60 | val_calibrate | 28.147 | 14.274 | 13.625 | 2.208 | 11.417 | 12.576 |
| 60 | test_candidate | 25.844 | 19.643 | — | — | — | — |
| 90 | train | 23.297 | 11.946 | 11.122 | 1.261 | 9.861 | 10.813 |
| 90 | val_tune | 22.133 | 4.556 | 4.369 | 448 | 3.921 | 4.235 |
| 90 | val_calibrate | 28.147 | 7.013 | 6.734 | 924 | 5.810 | 6.433 |
| 90 | test_candidate | 25.844 | 13.396 | — | — | — | — |

Các cột nhãn ở `test_candidate` để trống. `n_matured` của tập này chỉ dựa trên ngày mua và mốc quan sát giả định.

Test đề xuất có 25.844 mã đơn. Có 8.478 mã từng xuất hiện trong artifact test lưu được, và 8.750 mã khi tính cả membership tái dựng. Dùng kết quả hồi cứu nếu giữ cửa sổ này. Lịch sử xem metric và quyết định từ các lần chạy cũ còn thiếu.
