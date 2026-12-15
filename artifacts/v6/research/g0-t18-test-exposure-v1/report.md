# T18 · Audit việc sử dụng test legacy

**Kết quả:** PASS cho audit và phân loại mức độc lập. Bằng chứng hiện có kết luận `partially_exposed`; không đủ căn cứ gọi test là `untouched`.

- Mẫu số: **25,844** mã đơn trong cửa sổ test mua hàng đề xuất, trước maturity H và lọc nhãn. Hash khớp split manifest G0.
- Audit theo run: **32** hàng membership có ID ghi nhận, **11** hàng tái dựng từ split/manifest; bảng có 44 hàng gồm cả union.
- Overlap unique với nguồn recorded: **8,478/25,844 (32.80%)**.
- Overlap unique sau khi thêm membership reconstructed: **8,750/25,844 (33.86%)**; tăng 272 mã. Overlap riêng từng run và hash membership được lưu trong `test_exposure_audit.csv`.
- Mọi nguồn legacy đang dùng cục bộ khớp hash đã lưu trong G0. Không có hàng `MISSING`/`UNVERIFIED` trong 43 run/entry đã truy vết; điều đó không chứng minh lịch sử đầy đủ.
- Audit đọc ID/split từ projection prediction legacy, split, timestamp mua và `n_test` cùng cấu hình stratified trong Week 7 manifest; không lấy raw scores hoặc nhãn để tính overlap. **Audit không thể xác nhận con người đã xem metric nào hay quyết định nào bị ảnh hưởng**; lịch sử đó vẫn unavailable/unknown.
- Protocol giữ `draft`, independence giữ `partially_exposed`; nếu tiếp tục báo kết quả dùng ngôn ngữ retrospective. Không tuyên bố validation độc lập.

[Frozen G0 protocol](../g0-development-probe/protocol_manifest.json) · [T08 report](../g0-t08-temporal-split-v1/report.md)
