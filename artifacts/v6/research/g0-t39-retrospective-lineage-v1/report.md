# G0 T39 — truyền source lineage qua nhánh retrospective

**Ngày:** 2026-12-16 (Asia/Ho_Chi_Minh)

**Loại thay đổi:** `CODE_CONTRACT`; chưa tạo artifact thực nghiệm mới.

## Thay đổi

- Thêm validator dùng chung cho `source_lineage`: yêu cầu đủ run ID, data version, manifest SHA-256, scope, stage và approval status; chỉ chấp nhận nguồn Olist raw đã `APPROVED` ở stage `RAW_READY` hoặc `REPAIRED`.
- G1 development protocol xác minh lineage giữa G0 protocol và split manifest trước khi truyền lineage vào protocol phát triển.
- E1 freeze đối chiếu lineage giữa G0, G1 protocol/run và bundle metadata, rồi đóng dấu lineage trong evaluation protocol. E1 measure kiểm tra lại lineage và ghi cùng giá trị vào run record.
- E2, E8, E9, E14 và E15 kiểm tra lineage của các đầu vào liên quan trước khi phân tích; manifest/summary đầu ra ghi nested `source_lineage` để các bước sau tiếp tục xác minh.
- Mở rộng code hash của các runner để bao gồm module retrospective/development-protocol có ảnh hưởng tới kết quả.
- Giữ nguyên ý nghĩa riêng của `data_version` trong evaluation/model artifacts; lineage nguồn nằm trong object `source_lineage`.

## Kiểm tra trong phase

- Đã rà soát luồng tạo và đọc artifact cùng các điều kiện hash/run/protocol bằng source inspection.
- `git diff --check` đạt.
- Không chạy tests, build, runner, MongoDB, R hoặc Spark; không tạo lại G0/G1/E1/E2/E8/E9/E14/E15 artifacts.

## Giới hạn

Các artifact đã lưu trong repository được tạo trước hợp đồng lineage mới. Writer MongoDB hiện giữ registry ở `BUILDING` với `approval_status=PENDING_REVIEW`, chưa có workflow phê duyệt được ủy quyền; vì vậy không được tự duyệt hoặc chạy lại pipeline để tạo snapshot mới. Khi có nguồn được phê duyệt, cần tái sinh chuỗi artifact theo đúng thứ tự rồi mới có thể dùng E2/E8/E9/E14/E15 mới. T20 không đổi vì phụ thuộc một baseline kiểm toán lịch sử riêng.

Phase này hoàn tất việc ràng buộc lineage trong code, nhưng **không** chứng minh snapshot hiện có đã được duyệt, không nâng trạng thái protocol/test/bundle và không tạo bằng chứng đo lường mới.
