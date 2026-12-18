# Phạm vi và tiến độ Commerce MVP V6

**Cập nhật:** 18/12/2026 — sau repaired-lineage G0/G1/E1/E8 và Research dashboard API acceptance.
**Trạng thái:** 13/13 chức năng VERIFIED (100%) theo tiêu chí MVP đã chốt.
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
| 13 | Research workspace trên Olist đã duyệt | VERIFIED | Repaired candidate, G0/G1/E1/E8 và E12/J1–J4 đều có lineage `REPAIRED / APPROVED`. Session Researcher tạm thời xác nhận dashboard API HTTP 200, `available=true`, 1 item, 5 model metrics và `input_hashes_verified=true`; protocol hash khớp. Browser acceptance sau đó dùng principal `ADMIN + RESEARCHER`: Admin source-review tải được và Research Orders mở được với 96.478 dòng. Điều này xác nhận quyền và trang Research Orders; màn dashboard API riêng chưa được pixel-acceptance. Không phải model-quality claim; tài khoản chỉ có `ADMIN` vẫn bị chặn Research đúng policy. Xem [browser acceptance v2](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md). |

### Các report nghiệm thu trọng yếu

- Browser acceptance customer/Admin: [g0-commerce-browser-acceptance-20261217](../artifacts/v6/commerce/g0-commerce-browser-acceptance-20261217/report.md)
- Core Commerce E2E: [T42 test_report_v6.json](../artifacts/v6/commerce/t42-smoke-runs/ecd771ac-7cb7-4bd5-82fa-546659b0f8df/test_report_v6.json)
- Admin Catalog API mutation/stale-write: [test_report_v1.json](../artifacts/v6/commerce/admin-catalog-smoke-runs/e73c37d8-4882-4293-9ba8-bf15901cb5b8/test_report_v1.json)
- Olist source approval and lineage: [source approval report](../artifacts/v6/commerce/g0-source-approval-20261217/report.md)
- Repaired-stage Admin approval: [repaired-source approval report](../artifacts/v6/commerce/g0-source-approval-repaired-20261218/report.md)
- Earlier authenticated Research read on `RAW_READY` (superseded for current acceptance): [live-read report](../artifacts/v6/commerce/g0-research-live-read-acceptance-20261217/report.md)
- G0 repaired development: [protocol manifest](../artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3/protocol_manifest.json), [coverage report](../artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3/source_coverage_report.json), [H selection report](../artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3/horizon_selection_report.md)
- G1 repaired development-only: [protocol manifest](../artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4/protocol_manifest.json), [development run](../artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4/development_run.json)
- E1 repaired retrospective and dashboard API acceptance: [E1 report](../artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md)
- E8 repaired selection audit and dashboard API hash verification: [E8 report](../artifacts/v6/research/e8-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/report.md)
- Repaired-stage E12 benchmark: [report](../artifacts/v6/research/e12-j1-j4-repaired-f35607e5ab324790989cc982bf8697b0-v4/report.md), [benchmarks JSON](../artifacts/v6/research/e12-j1-j4-repaired-f35607e5ab324790989cc982bf8697b0-v4/mapreduce_benchmarks.json) (SHA-256 `8f25db2c5399ac79f0548f74d05f0b44afd678de8dbc4645da97a3cd2a08156d`) and [results JSON](../artifacts/v6/research/e12-j1-j4-repaired-f35607e5ab324790989cc982bf8697b0-v4/mapreduce_results.json) (SHA-256 `b3c9854c2370ff6959a0c4f7f665fbe4e4fc8d6778fba1a6af089d86f42894dc`)
- Repair publisher alignment with the approved source and review contract: [repair publisher report](../artifacts/v6/commerce/g0-repair-publisher-compatibility-20261217/report.md)
- Clean feature generation from repaired candidate: [clean feature report](../artifacts/v6/commerce/g0-clean-feature-generation-20261217/report.md)
- Clean read-model precompute and lineage counts: [precompute report](../artifacts/v6/commerce/g0-clean-precompute-20261217/report.md)

## Bằng chứng và giới hạn của chức năng 13

1. **Repaired-source lineage:** source run `f35607e5ab324790989cc982bf8697b0`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`, stage `REPAIRED`, approval `APPROVED`. G0 có 73.577 development rows và 25.844 candidate test orders. G1 là `DEVELOPMENT_ONLY` và không tính test metrics.
2. **E1/E8 retrospective:** H=60; cohort có 13.558 nhãn trong `S_A`, 1.377 positive. AP: logistic 0,1725; Random Forest 0,1826; Spark GBT 0,1715; XGBoost 0,1804. E8 được gắn cùng source, E1 run và protocol hash; dashboard API xác nhận input hashes khớp. Protocol hash `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`; trạng thái `draft`, test `partially_exposed`, scope `RETROSPECTIVE_OBSERVATION_PROXY`.
3. **E12/J1–J4:** scales 1/2/5, workers 1/2/4, 120 benchmark rows; parity PASS, max integer diff `0`, max float diff `1.7462298274040222e-10`. MongoDB read-only reconciliation PASS: 5 `mapreduce_results` và 121 `mapreduce_benchmarks`; nested source/feature/repair lineage đều khớp. Feature run `c004184c89e1455bb2b2148967a26b80`, repair run `e7fb235783874f9baaf44c5084c18d6e`.
4. **Research dashboard API acceptance:** temporary Researcher session nhận HTTP 200 từ `GET /api/admin/analytics/research/v6`; payload `available=true`, 1 item, 5 model metric rows, `input_hashes_verified=true`, lineage `REPAIRED / APPROVED` và protocol hash khớp. Session logout trả HTTP 200. Browser acceptance sau đó xác nhận tài khoản `ADMIN + RESEARCHER` vào được Admin source-review và Research Orders (96.478 dòng). Chưa pixel-acceptance riêng màn analytics dashboard; mục MVP được VERIFIED theo tiêu chí API/dashboard-data, không suy ra model quality. Tài khoản chỉ có `ADMIN` tiếp tục bị từ chối Research theo RBAC. Chi tiết: [browser acceptance v2](../artifacts/v6/research/g2-admin-research-rbac-browser-check-20261218-v2/report.md).
5. **Giới hạn nghiên cứu:** kết quả E1/E8 là retrospective với protocol `draft` và test `partially_exposed`; không phải independent validation hay chất lượng dự đoán online. E19 vẫn `NOT_EVALUABLE_YET`; T41 vẫn `BLOCKED_REFERENCE` ngoài MVP.

Mục 13 được VERIFIED dựa trên artifact lineage mới cùng API/dashboard-data acceptance; không dùng lineage gắn thêm vào artifact cũ. Candidate/source details và các ranh giới bất biến nằm trong các report dẫn trên.

## MVP status

- Commerce customer/Admin workflows: đã nghiệm thu trên project Docker riêng olist-v6-demo ở cổng 8090; project network và Mongo volumes riêng đã dọn. Gateway dùng chung trên cổng 8088 trả /health status=ok sau cleanup.
- 13/13 mục VERIFIED = 100% theo các tiêu chí API/runtime đã chốt; Research #13 được xác nhận bằng session Researcher tạm thời trên repaired scope.
- Ước tính toàn đề cương nghiên cứu V6 riêng: khoảng 90% (khoảng 88–92%, theo trọng số ước tính; không phải metric nghiệm thu), theo [bảng tiến độ toàn đề cương](V6_Tien_Do_2026-12-18.md).
- Researcher live API acceptance đã chạy bằng session tạm riêng và logout thành công; browser acceptance sau đó dùng principal `ADMIN + RESEARCHER` xác nhận Admin source-review và Research Orders. Màn analytics dashboard riêng chưa pixel-acceptance; tiêu chí MVP vẫn là API/dashboard-data acceptance. Pure `ADMIN` bị từ chối Research theo RBAC.
- Hoàn tất MVP kỹ thuật chưa phải kết luận dự báo online đã đạt chất lượng. E19 vẫn NOT_EVALUABLE_YET, T41 vẫn BLOCKED_REFERENCE ngoài phạm vi.
