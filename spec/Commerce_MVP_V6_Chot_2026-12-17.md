# Phạm vi và tiến độ Commerce MVP V6

**Cập nhật:** 18/12/2026
**Trạng thái:** 12/13 chức năng VERIFIED (92,3%); 1 chức năng PARTIAL.
**Mục đích:** Theo dõi tiêu chí MVP kỹ thuật và bằng chứng nghiệm thu. VERIFIED không đồng nghĩa production-ready hay mô hình đã chứng minh hiệu quả dự đoán.

## Quyết định phạm vi đã chốt

- Một scope Olist đã duyệt dùng chung cho MVP; access Researcher là chỉ đọc, qua view/field allowlist.
- Tích hợp AI chỉ cần technical fixture và fail-open runtime. Không yêu cầu bundle EVALUATED_V6 và không đưa ra model-quality claim.
- T41 giữ BLOCKED_REFERENCE, nằm ngoài MVP.
- E19 giữ NOT_EVALUABLE_YET; chưa đủ cohort trưởng thành và review hợp lệ để đánh giá online.
- Thanh toán thật, production deployment, marketplace nhiều seller và các cam kết vận hành/pháp lý production nằm ngoài MVP.

## Quy ước trạng thái

- VERIFIED: tiêu chí MVP có bằng chứng runtime tương ứng.
- PARTIAL: chức năng dùng được một phần, còn thiếu điều kiện hoặc artifact được ghi rõ.
- BLOCKED: phụ thuộc bắt buộc đang ngăn sử dụng/nghiệm thu.
- SOURCE_PRESENT: có trong source nhưng chưa có bằng chứng runtime.

## Bảng nghiệm thu

| # | Chức năng | Trạng thái | Bằng chứng / phần còn lại |
|---|---|---|---|
| 1 | Cửa hàng, danh mục, tìm/lọc, phân trang và chi tiết sản phẩm | VERIFIED | Browser acceptance tại storefront xác nhận category pills, lọc, pagination SPA, page size 10/20/50 và product detail. Thêm kiểm tra trên stack riêng xác nhận catalog hiển thị sản phẩm Admin vừa tạo. Placeholder ảnh là giới hạn dữ liệu hiển thị, không chặn luồng mua. |
| 2 | Tài khoản khách, hồ sơ và địa chỉ | VERIFIED | Browser đăng ký/đăng nhập tài khoản thử nghiệm, sửa hồ sơ, tạo và sửa địa chỉ; địa chỉ cập nhật hiện trong checkout và order detail. Xem browser report. |
| 3 | Giỏ hàng và checkout | VERIFIED | Browser xác nhận thêm, đổi số lượng, xóa/thêm lại, quote BRL 68,99 + 12,00 = 80,99, tạo đơn theo cả payment-success và payment-failure path. |
| 4 | Thanh toán sandbox | VERIFIED | T33 webhook runtime: HMAC, replay, conflict, invalid signature/amount; callback thành công đối soát payment/order. Xem run 6aa385da, 4594b186, b58b9530 trong artifacts/v6/commerce. |
| 5 | Lịch sử, chi tiết và trạng thái đơn | VERIFIED | Browser xác nhận customer history chỉ hiện các đơn của tài khoản, mở được chi tiết, trạng thái giao và lịch sử. T42 cũng kiểm tra owner/cross-account và receipt reconciliation. |
| 6 | Fulfillment và phân công Staff | VERIFIED | T42 xác nhận Staff assignment, assignment scope, redaction, SHIPPED/DELIVERED, actor role, audit/correlation và role lifecycle. Browser acceptance bổ sung Admin status controls trên đơn sandbox. |
| 7 | Review sau giao | VERIFIED | Browser gửi review trên đơn DELIVERED và thấy nội dung đã lưu. T42 kiểm tra owner, review sớm bị từ chối, replay idempotent và ReviewSubmitted. |
| 8 | Admin catalog và tồn kho | VERIFIED | Browser tạo/đổi tên sản phẩm, sửa giá, tăng tồn kho và đọc audit 5 → 8. Admin Catalog API smoke kiểm tra stale-write rejection cho tên/giá/tồn kho. |
| 9 | AI shadow cho đơn mới | VERIFIED | Worker technical fixture và T36 bundle-missing/scorer-outage fail-open đều runtime PASS. AI lỗi không chặn thanh toán/đơn; không coi fixture là bằng chứng chất lượng mô hình. |
| 10 | Admin risk workspace | VERIFIED | Risk queue/filter/detail, ranking, Admin-only score, Staff assignment-scoped summary và denial đã được xác nhận bằng browser/T38/T43 trên fixture có nhãn. Không chứng minh chất lượng dự đoán. |
| 11 | RBAC, audit và cô lập dữ liệu | VERIFIED | T29/T39/T40/T42 runtime/source coverage; role grant/revoke audit và session invalidation; Staff/customer ownership scope; customer truy cập /admin/catalog bị 403; Olist reader chỉ đọc đúng allowlist 36 collection và view orders, truy vấn ngoài scope bị từ chối. |
| 12 | Giám sát vận hành Commerce | VERIFIED | Monitoring hiển thị queue/retry, webhook rejection safe fields, risk provenance/input kind và H=60 maturity; fixture không được tính là eligible label. T33/T43 runtime reports. |
| 13 | Research workspace trên Olist đã duyệt | PARTIAL | Repair, clean feature (96.470 dòng, kèm `repair_run_id`) và bốn clean read model đã rebuild/đối chiếu đúng lineage; candidate `REPAIRED / READY / APPROVED`. Còn benchmark J1–J4/E12, tái sinh artifacts theo repaired lineage và live Research acceptance. |

### Các report nghiệm thu trọng yếu

- Browser acceptance customer/Admin: [g0-commerce-browser-acceptance-20261217](../artifacts/v6/commerce/g0-commerce-browser-acceptance-20261217/report.md)
- Core Commerce E2E: [T42 test_report_v6.json](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json)
- Admin Catalog API mutation/stale-write: [test_report_v1.json](../artifacts/v6/commerce/admin-catalog-smoke-runs/e73c37d8-4882-4293-9ba8-bf15901cb5b8/test_report_v1.json)
- Olist source approval and lineage: [source approval report](../artifacts/v6/commerce/g0-source-approval-20261217/report.md)
- Repaired-stage Admin approval: [repaired-source approval report](../artifacts/v6/commerce/g0-source-approval-repaired-20261218/report.md)
- Authenticated Research read: [live-read report](../artifacts/v6/commerce/g0-research-live-read-acceptance-20261217/report.md)
- G0/G1/E1/E8 regenerated from the approved snapshot and shown in the Research dashboard: [artifact-generation report](../artifacts/v6/commerce/g0-research-artifact-generation-20261217/report.md)
- Repair publisher alignment with the approved source and review contract: [repair publisher report](../artifacts/v6/commerce/g0-repair-publisher-compatibility-20261217/report.md)
- Clean feature generation from repaired candidate: [clean feature report](../artifacts/v6/commerce/g0-clean-feature-generation-20261217/report.md)
- Clean read-model precompute and lineage counts: [precompute report](../artifacts/v6/commerce/g0-clean-precompute-20261217/report.md)

## Còn lại để đóng chức năng 13

1. **Hoàn tất:** G0 → G1 → E1 → E8 đã tái sinh theo đúng digest/lineage của snapshot Olist đã duyệt. Research dashboard đọc cặp E1/E8, xác nhận input hashes; protocol vẫn draft, test independence vẫn partially exposed. Timestamp timezone nguồn chưa được xác minh; kết quả retrospective không phải đánh giá online hay bằng chứng chất lượng.
2. **Hoàn tất repair, clean-feature và precompute:** Candidate `REPAIRED / READY / APPROVED`; `source_manifest_contract` hợp lệ, raw counts khớp đủ 5 collection, clean counts: 99.433 orders, 32.951 products, 3.095 sellers, 19.011 ZIP, 6.343 city, 14 repair log. Clean order-feature có 96.470 dòng; bốn read model có 96.470 orders, 410 route pairs, 2.970 seller aggregates, 1.272 geo cells. Chi tiết/hash tại [clean feature](../artifacts/v6/commerce/g0-clean-feature-generation-20261217/report.md) và [precompute](../artifacts/v6/commerce/g0-clean-precompute-20261217/report.md).
3. **Hoàn tất lineage fix:** feature registry clean đã ghi `repair_run_id` trùng active repair; precompute guard mới đã chạy qua và bốn read model đã rebuild. Xem hai report clean-feature/precompute.
4. **Còn lại:** Candidate repaired đã được Admin duyệt; chạy J1–J4/E12, tái sinh G0→G1→E1→E8 với lineage stage `REPAIRED`, xác nhận API/UI Researcher rồi mới nâng chức năng 13 lên VERIFIED.

Không nâng Research lên VERIFIED bằng cách gắn lineage giả cho artifacts cũ hoặc hiển thị output không khớp registry. Candidate/source details và các ranh giới bất biến nằm trong các report dẫn trên.

## MVP status

- Commerce customer/Admin workflows: đã nghiệm thu trên project Docker riêng olist-v6-demo ở cổng 8090; project network và Mongo volumes riêng đã dọn. Gateway dùng chung trên cổng 8088 trả /health status=ok sau cleanup.
- 12/13 mục VERIFIED = 92,3%; mục Research #13 còn chờ E12/J1–J4, tái sinh artifacts repaired-lineage và live acceptance.
- Ước tính toàn đề cương nghiên cứu V6 riêng: khoảng 63% (khoảng 55–68%; không có trọng số chính thức), theo [bảng tiến độ toàn đề cương](V6_Tien_Do_2026-12-18.md).
- Sau khi sửa API base/gateway và rebuild stack, health-check trên Admin source-review báo MongoDB sẵn sàng; `current` và `audit` trả HTTP 200. Đây chưa phải live Researcher acceptance; các flow Commerce trong browser report vẫn là bằng chứng nghiệm thu riêng.
- Hoàn tất MVP kỹ thuật chưa phải kết luận dự báo online đã đạt chất lượng. E19 vẫn NOT_EVALUABLE_YET, T41 vẫn BLOCKED_REFERENCE ngoài phạm vi.
