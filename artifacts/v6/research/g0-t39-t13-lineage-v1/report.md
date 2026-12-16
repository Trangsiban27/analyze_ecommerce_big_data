# G0 T39 — lineage gate cho T13 reproducibility

**Ngày:** 2026-12-16 (Asia/Ho_Chi_Minh)

**Loại thay đổi:** `CODE_CONTRACT`; không chạy lặp mô hình và không tạo artifact T13 mới.

## Thay đổi

- T13 xác thực `source_lineage` của G0 protocol và split manifest, xác nhận hai giá trị trùng nhau, đồng thời kiểm tra G0 protocol hash-pins split manifest.
- Trước khi chấp nhận hai lần development, T13 yêu cầu protocol, run record và bundle metadata của mỗi lần đều mang đúng lineage đã xác thực; protocol phải trỏ về đúng G0 protocol/split hash.
- T13 xác minh run-record artifact hashes, bundle file hashes, bundle digest canonical và protocol hash trong bundle metadata.
- T13 ghi lineage đã xác thực cùng G0 protocol/split digest vào summary và manifest. Giữ nguyên điều kiện development-only và không đọc test labels/metrics.
- Default output đổi sang `g0-t13-reproducibility-v2`; artifact v1 được giữ nguyên.

## Giới hạn

- G0/T13 artifacts đang có trong repository được tạo trước hợp đồng lineage; T13 v1 không xác nhận nguồn đã duyệt. Không chạy lại T13 hoặc ghi artifact mới trong phase này.
- Registry nguồn Olist vẫn `BUILDING`/`PENDING_REVIEW`. Runner T13 mới sẽ từ chối chạy trên G0 thiếu lineage; chỉ chạy lại sau khi nguồn được duyệt và G0 được tái sinh.
- Không chạy tests, build, Spark, Docker, T13 runner hoặc bất kỳ pipeline nghiên cứu nào; không đọc lại metric hay nhãn test.
