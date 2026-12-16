# G0 T39 — lineage cho các nhánh nghiên cứu còn lại

**Ngày:** 2026-12-16 (Asia/Ho_Chi_Minh)

**Loại thay đổi:** `CODE_CONTRACT`; chưa chạy thực nghiệm hoặc tái tạo artifact.

## Thay đổi

- E5 kiểm tra `source_lineage` giữa G0 protocol/split, G1 protocol/run/bundle và E1 protocol/run; lưu lineage trong summary và random-model protocol. Bổ sung hash đầu vào cho split manifest, G1 protocol và bundle metadata.
- E10-lite và E18-lite xác minh nguồn G0 đã duyệt, so khớp protocol với split manifest rồi ghi lineage lồng nhau vào summary/manifest. E18-lite còn đối soát G1/E1 hashes với seal và lineage G0; xác minh hash summary/report/score, code hash và bundle digest của G2 trước khi dùng.
- G2 serving parity xác minh G1 run/artifact hashes khớp seal E1 trước khi tính parity; đối chiếu lineage G1/E1 và ghi lineage vào summary/manifest.
- Đổi tên hash của map SHA-256 các CSV trong G2 từ `source_manifest_sha256` sang `source_csv_digest_map_sha256`; đây không phải hash manifest authoritative. T11 xác minh lại hash map này từ seal E1 và giữ lineage nguồn riêng.
- T11 kiểm tra và ghi lineage của E1/G1/G2; T12 kiểm tra lineage trong cả G2 manifest, summary và bundle rồi ghi vào summary/manifest.
- T13 đã được audit: runner lặp hai lần development, so sánh `source_lineage` cùng G0/source/code/cohort fields; không cần sửa trong phase này.

## Rà soát

- Đọc tĩnh các runner và manifest consumers cho E5, E10-lite, E18-lite, G2, T11, T12 và T13.
- `git diff --check` đạt.
- Không chạy tests, build, Spark, API, MongoDB hoặc runner; không tạo kết quả đo lường mới.

## Giới hạn

Các artifact hiện lưu được tạo trước hợp đồng lineage đầy đủ này. Chúng sẽ bị runner mới từ chối nếu thiếu lineage; cần sinh lại theo chuỗi G0/G1/E1 sau khi nguồn được duyệt. Registry vẫn `BUILDING`/`PENDING_REVIEW` và chưa có workflow phê duyệt được ủy quyền, nên phase này không tự duyệt nguồn hoặc ghi đè artifact lịch sử. G2/T11/T12 tiếp tục là technical fixtures trên bundle `DEVELOPMENT_ONLY`; không nâng release gate hay trạng thái nghiên cứu.
