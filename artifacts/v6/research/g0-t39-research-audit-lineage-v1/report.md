# G0 T39 — lineage cho các audit và reference artifacts

**Ngày:** 2026-12-16 (Asia/Ho_Chi_Minh)

**Loại thay đổi:** `CODE_CONTRACT`; không tạo lại artifact audit.

## Thay đổi

- T18 kiểm tra lineage G0/split manifest và ghi lineage trong summary/manifest.
- T19 so khớp lineage E14 summary/manifest với G0, G1 và E1; xác minh các seal/hash upstream, gồm cạnh E1 run→evaluation protocol và đối chiếu bản đồ file/digest bundle E1↔G1; đổi tên hash của file E14 manifest thành `e14_manifest_sha256` để phân biệt với approved source manifest. T19 ghi ra mặc định v2 và không ghi đè thư mục audit đã tồn tại.
- T26 yêu cầu source lineage G0 hợp lệ trước khi chạy các regression trong runner, rồi ghi cùng lineage vào audit/manifest.
- T27 xác minh E1/E8/E9 cùng protocol hash. Nếu cả bốn artifact đều có lineage thì so khớp; nếu tất cả cùng thiếu thì giữ lineage null và ghi `LEGACY_LINEAGE_UNAVAILABLE`; lineage thiếu một phần bị từ chối. T20 legacy cũng được giữ nguyên trạng thái.
- T28 nối G1 protocol/run/bundle với G0 và mang lineage vào audit/manifest; gate regression không còn chạy trước khi kiểm tra source lineage.
- Commerce reference distribution kiểm tra protocol/split lineage và ghi source identity trong reference JSON; mặc định chuyển sang artifact v3 và từ chối ghi đè reference artifact đã tồn tại.
- T20 runner hiện kiểm tra E1 protocol thật và lineage khi E1/E8/E9 đã cung cấp. Với artifact cũ cùng thiếu lineage, status được ghi `LEGACY_LINEAGE_UNAVAILABLE`; không retrofit kết luận vào artifact đang lưu. T20 ghi ra mặc định v2 và từ chối ghi đè thư mục audit hiện hữu.

## Phạm vi được giữ nguyên

- Không sửa T21 vì đó là audit model/serving lineage và historical fixture có threshold hash drift đã ghi nhận.
- T22/T24 và T16/T17 là fixture/regression tổng hợp, không đại diện source Olist lineage.
- T23 đọc G0 `DESIGN_ONLY` lịch sử không có source lineage; không backfill provenance vào snapshot đã khóa. T14 chỉ có manual report, không có runner/manifest để truyền lineage.

## Rà soát và giới hạn

- Đã rà source runners và manifest consumers; `git diff --check` đạt.
- Không chạy tests, build, R, Spark, API, MongoDB hoặc runner; không ghi artifact kết quả.
- Registry hiện còn `BUILDING`/`PENDING_REVIEW`. Các runner strict sẽ từ chối G0/G1/E1 đã lưu nếu thiếu lineage. Chỉ tái sinh chuỗi audit sau khi nguồn được duyệt; T20 legacy được giữ là bằng chứng lịch sử riêng.
