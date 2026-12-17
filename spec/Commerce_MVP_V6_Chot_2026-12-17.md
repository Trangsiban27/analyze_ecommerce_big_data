# Phạm vi Commerce MVP V6 — chốt mục tiêu ngày 17/12/2026

**Trạng thái tài liệu:** đặc tả phạm vi và đối chiếu source hiện tại; chưa phải biên bản nghiệm thu.

## 1. Mục tiêu

Chốt một website giao dịch một cửa hàng chạy trong môi trường sandbox, có quản trị đơn và tồn kho, RBAC, cùng đường tích hợp AI ở chế độ shadow. Khách vẫn có thể mua hàng nếu dịch vụ AI lỗi hoặc chưa có bundle đủ điều kiện. Đây là mục tiêu kỹ thuật của MVP; không đồng nghĩa hệ thống production-ready hay mô hình đã chứng minh hiệu quả trên khách hàng thật.

Các trạng thái dưới đây phân biệt rõ **đã có trong source** với **đã được nghiệm thu khi chạy**. “Có trong source” không tự động được tính là PASS runtime.

## 2. Chức năng trong phạm vi MVP

| # | Chức năng | MVP phải cung cấp | Đã có trong repo | Trạng thái/việc cần chốt hôm nay |
|---|---|---|---|---|
| 1 | Cửa hàng và danh mục | Khách chưa đăng nhập xem danh mục/sản phẩm, tìm kiếm/lọc, phân trang, giá và tồn khả dụng; xem chi tiết sản phẩm. | Có API catalog công khai và giao diện Shop Portal/storefront. | Cần nghiệm thu trên trình duyệt và API; `NOT_VERIFIED` theo hồ sơ hiện tại. |
| 2 | Tài khoản khách hàng | Đăng ký, đăng nhập, đăng xuất; quản lý hồ sơ/địa chỉ của chính mình; điều hướng theo role. | Có Customer API, session, hồ sơ/địa chỉ và role union. | RBAC, ownership và session có source guard; runtime/browser còn `NOT_VERIFIED`. |
| 3 | Giỏ hàng và checkout | Thêm/sửa/xóa dòng hàng; máy chủ tự tính giá; kiểm tra tồn; tạo order snapshot và chống gửi lặp. | Có cart/quote/checkout API, reservation và các source guard về giá, tồn và idempotency. | 10 checkout sandbox mô phỏng đã được ghi nhận; concurrency, duplicate submit và kiểm tra toàn luồng hiện chưa được nghiệm thu lại. |
| 4 | Thanh toán sandbox | Tạo payment intent; nhận webhook có chữ ký; chống replay/duplicate; đối soát số tiền và trạng thái; xử lý thất bại mà không ghi sai order. | Có payment adapter sandbox, HMAC webhook, dedup và audit. Regression tổng hợp T33 trước đây đạt 7/7. | Cần chạy trên stack cô lập và đối soát order/payment/event; live payment không thuộc MVP. |
| 5 | Lịch sử và trạng thái đơn | Customer chỉ xem đơn của mình, receipt và tiến trình; Admin xem queue; Staff chỉ xem đơn đang được phân công. | Có order history/detail, event timeline và server-side owner/assignment filters. | Source đã có; HTTP/browser/Mongo runtime và cross-account denial chưa được xác nhận trong lượt nghiệm thu hiện tại. |
| 6 | Fulfillment và phân công Staff | Admin gán/thu hồi một Staff cho đơn; Staff được ship/deliver đơn còn assignment; trạng thái theo state machine và có audit. | Có assignment, expiry/revoke, role check, audit append-only và các handler chuyển trạng thái. Regression T34 trước đây đạt 3/3. | Cần nghiệm thu Admin→Staff→ship→deliver trên một order sandbox và xác minh audit/row scope. |
| 7 | Review sau giao | Customer là chủ đơn đã giao mới được gửi review; chặn gửi sớm hoặc lặp theo policy. | Có API/UI review và eligibility/idempotency guard. Regression T35 trước đây đạt 11/11. | Cần hoàn tất flow runtime cùng order ở mục 6; chưa được xem là E2E PASS. |
| 8 | Quản trị catalog và tồn kho | Admin tạo/đổi sản phẩm, giá/visibility; điều chỉnh tồn có expected-stock/reason, không giảm dưới lượng đã reserve; ghi audit. | Có Admin catalog/inventory endpoints, role checks, price version và audit source. | Runtime Mongo grants, cập nhật tồn và audit chưa được xác nhận. |
| 9 | AI shadow cho order mới | Sau khi order đã lưu, `OrderPlaced` kích hoạt worker; tạo feature snapshot A_core; chấm bằng bundle có lineage; ghi assessment để Admin xem. AI timeout/OOD/mismatch trả `UNAVAILABLE`, không chặn checkout và không giả score. | Có outbox/worker, risk API, feature mapping, idempotency/fail-open và Admin risk queue. 10 order mô phỏng đã đi qua success path bằng `TECHNICAL_FIXTURE`; synthetic parity/fallback evidence có sẵn. | Chưa có `EVALUATED_V6` bundle và full T36–T39 runtime acceptance; risk integration hiện `PARTIAL_V6`/`NOT_VERIFIED`. MVP phải giữ fail-open khi bundle chưa đạt release gate. |
| 10 | Admin risk workspace | Xem order Commerce, lọc/sắp xếp score giảm dần, score thiếu ở cuối; chỉ Admin xem chi tiết score; Staff chỉ thấy reason summary theo assignment. | Có Admin risk page/API, source isolation, ranking/cursor guards và Staff summary. | API regression tổng hợp đã có; browser, service authorization và full-stack acceptance còn `NOT_VERIFIED`. |
| 11 | RBAC, audit và data isolation | Role `USER`, `STAFF`, `ADMIN`, `RESEARCHER`; customer ownership và Staff assignment kiểm tra ở server; service token theo audience/scope; Olist và Commerce không trộn cohort. | Source có role lifecycle, permission guards, scoped service tokens, order audit và Olist namespace dùng chung `olist-approved`. | T29/T38/T39/T40 mới ở mức `PARTIAL_V6`; effective Mongo privileges, session/gateway/runtime và full negative-path acceptance còn mở. |
| 12 | Giám sát vận hành Commerce | Admin thấy queue/retry, payment webhook bị từ chối, risk coverage, provenance và maturity theo `input_kind`; fixture không được tính là eligible label. | Có Admin monitoring, Spark batch/R aggregate contract, input-kind partition và output integrity guards. | Batch/R/API UI chưa được chạy lại end-to-end sau các thay đổi gần nhất; trạng thái runtime `NOT_VERIFIED`. |
| 13 | Research workspace | Researcher có workspace riêng; chỉ đọc/chạy trên Olist source/view đã duyệt; không tự có quyền đọc PII hay sửa order Commerce. | Có workspace, permission guards và source registry gate. Scope một namespace Olist dùng chung được chốt cho MVP. | Registry hiện `PENDING_REVIEW`; nguồn Olist chưa được phê duyệt nên một số trang/query sẽ fail closed. Research runtime acceptance vẫn cần kiểm tra. |

## 3. Điều kiện để gọi là “MVP kỹ thuật hoàn tất”

MVP chỉ được đánh dấu `COMMERCE_E2E_PASS` khi có bằng chứng chạy trên Commerce stack cô lập, gắn với commit sạch và seed fixture riêng:

1. Customer đăng nhập, xem sản phẩm, thêm vào giỏ và tạo một order; giá, reservation, receipt và order state đối soát được.
2. Payment sandbox có ít nhất một luồng thành công và một luồng thất bại/duplicate webhook; trạng thái order và tồn kho đúng.
3. Admin phân công Staff; Staff xử lý ship/deliver đúng order; Customer gửi được review sau khi giao và không gửi trùng.
4. Các event, payment, inventory, order, review và audit khớp cùng `order_id`/correlation ID trong báo cáo T42.
5. Kiểm tra quyền tối thiểu: customer không đọc đơn người khác; Staff không đọc đơn ngoài assignment; role không có quyền bị từ chối; AI không làm checkout thất bại.
6. Nếu có chấm AI trong demo, request phải dùng đúng bundle được phép và snapshot A_core; khi không có bundle hợp lệ, giao diện/API hiển thị `UNAVAILABLE` thay vì score giả. `ONLINE_INFERENCE_TECHNICAL_PASS` chỉ cấp khi thỏa release gate và T36–T39.
7. Commit, run ID, môi trường sandbox, fixture size, lỗi, kết quả expected/actual và report được lưu để bàn giao.

T42 harness hiện có source contract audit `PASS_SOURCE_AUDIT` (13/13 hợp đồng); điều này chưa phải lần chạy T42. Trong lượt kiểm tra hiện tại, Compose không đọc được cấu hình vì thiếu `COMMERCE_ORDER_CATALOG_TOKEN_SECRET`, còn truy vấn Docker daemon bị từ chối quyền socket. Không có stack nào được khởi động; các điều kiện trên hiện **chưa được coi là hoàn tất**.

## 4. Ngoài phạm vi hoàn tất hôm nay

- E19 predictive quality trên khách hàng thật: **`NOT_EVALUABLE_YET`**. H=60 cần đủ 60 ngày trưởng thành và review hợp lệ; dữ liệu hiện có không đáp ứng. Không báo AP/Brier/Recall@K online và không dùng đơn `SIMULATED_INPUT`/`TECHNICAL_FIXTURE` làm nhãn.
- Xác nhận mô hình hợp miền cho khách ngoài Brazil/Olist; không tự đổi tiền, bang/ZIP hoặc seller để tạo score có vẻ hợp lệ.
- Payment provider thật, live deployment, quy trình production/legal/privacy/backup readiness.
- Marketplace nhiều seller, Kafka/streaming, can thiệp tự động dựa trên score.
- Nâng G0/G1 protocol hoặc source timezone lên verified khi chưa có chứng cứ có thẩm quyền. Reference E19 tiếp tục bị chặn cho tới khi nguồn lịch được xác minh và hash-bound.

## 5. Tóm tắt trạng thái tại lúc lập tài liệu

- **Đã có trong source:** phần lớn giao diện và API storefront, cart/checkout, sandbox payment, order/fulfillment/review, Admin, Staff, RBAC, risk workspace và monitoring.
- **Đã có bằng chứng chạy một phần:** 10 checkout sandbox; success path AI bằng fixture kỹ thuật; một số regression tổng hợp T33–T37; T42 source audit 13/13.
- **Chưa được nghiệm thu:** Commerce full E2E/T42 trên stack cô lập, browser acceptance, runtime Mongo RBAC và full AI integration với bundle phát hành được đánh giá.
- **Không thể kết luận hôm nay:** predictive quality online/E19; trạng thái giữ `NOT_EVALUABLE_YET` theo lựa chọn đã chốt.

Tham chiếu trạng thái chi tiết: [đề cương V6 §7.4.3, §L5.2](De_Cuong_Nghien_Cuu_Olist_V6.md), [T42 source audit](../artifacts/v6/commerce/g0-t42-smoke-evidence-v7/report.md), [E19 calendar compatibility audit](../artifacts/v6/commerce/g0-e19-source-calendar-compatibility-v1/report.md), [E19 fail-closed gate follow-up](../artifacts/v6/commerce/g0-e19-calendar-compatibility-gate-v1/report.md).
