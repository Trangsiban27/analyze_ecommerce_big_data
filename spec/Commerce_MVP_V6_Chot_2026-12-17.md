# Phạm vi Commerce MVP V6 — chốt mục tiêu ngày 17/12/2026

**Trạng thái tài liệu:** đặc tả phạm vi và đối chiếu source hiện tại; chưa phải biên bản nghiệm thu.

## 1. Mục tiêu

Chốt một website giao dịch một cửa hàng chạy trong môi trường sandbox, có quản trị đơn và tồn kho, RBAC, cùng đường tích hợp AI ở chế độ shadow. Khách vẫn có thể mua hàng nếu dịch vụ AI lỗi hoặc chưa có bundle đủ điều kiện. Đây là mục tiêu kỹ thuật của MVP; không đồng nghĩa hệ thống production-ready hay mô hình đã chứng minh hiệu quả trên khách hàng thật.

Các trạng thái dưới đây phân biệt rõ **đã có trong source** với **đã được nghiệm thu khi chạy**. “Có trong source” không tự động được tính là PASS runtime.

## 2. Chức năng trong phạm vi MVP

### Snapshot tiến độ

**Cập nhật:** 17/12/2026. `VERIFIED` chỉ dùng khi có nghiệm thu runtime tương ứng; source code hoặc regression tổng hợp riêng lẻ không đủ điều kiện.

Quy ước: `SOURCE_PRESENT` = có implementation nhưng chưa có acceptance runtime; `PARTIAL` = có implementation và bằng chứng cục bộ/fixture nhưng thiếu E2E; `BLOCKED` = phụ thuộc bắt buộc đang ngăn chức năng được sử dụng hoặc nghiệm thu; `VERIFIED` = tiêu chí runtime đã đạt và có report.

| # | Chức năng | Trạng thái | Bằng chứng hiện có | Còn thiếu để đóng |
|---|---|---|---|---|
| 1 | Cửa hàng và danh mục | `SOURCE_PRESENT` | Storefront triển khai trong `web-user` gọi API danh mục, list, detail và phân trang; UI hiện đồng bộ SKU chọn với route sản phẩm và giữ danh sách khi filter/page refresh ([storefront](../web-user/src/main.tsx), [preview](../web/src/pages/ShopPortalPage.tsx)). Ảnh sản phẩm là placeholder do API chưa có URL ảnh. | Browser acceptance cho category/filter/pagination, route/SKU sync và tồn kho; ảnh placeholder là UX limitation ngoài API contract hiện tại. |
| 2 | Tài khoản khách hàng | `SOURCE_PRESENT` | Login/register/session, hồ sơ và địa chỉ có trong Customer service ([Customer API](../services/customer/main.py)). | Runtime session, ownership và role denial. |
| 3 | Giỏ hàng và checkout | `SOURCE_PRESENT` | Storefront triển khai trong `web-user` dùng `commerceApi` cho cart, quote và place-order; 10 sandbox checkouts lịch sử cùng T30–T32 có trong hồ sơ ([cart/checkout UI](../web-user/src/CheckoutPages.tsx), [API client](../web/src/api/commerce.ts), [T30](../artifacts/v6/commerce/g0-t30-catalog-cart-v1/report.md), [T31](../artifacts/v6/commerce/g0-t31-checkout-integrity-v1/report.md), [T32](../artifacts/v6/commerce/g0-t32-concurrency-idempotency-v1/report.md)). | Runtime E2E trên stack đang chạy, concurrency và duplicate submit. |
| 4 | Thanh toán sandbox | `PARTIAL` | T33 tổng hợp 7/7 cho các ca chữ ký, hết hạn, duplicate và sai thông tin ([T33](../artifacts/v6/commerce/g0-t33-payment-webhook-v1/report.md)). | Chạy webhook trên stack cô lập, đối soát payment/order/inventory. |
| 5 | Lịch sử và trạng thái đơn | `SOURCE_PRESENT` | API history/detail, receipt và lọc owner/assignment có trong source ([Order API](../services/order/main.py)). | Runtime cross-account và browser flow. |
| 6 | Fulfillment và phân công Staff | `PARTIAL` | T34 regression tổng hợp 3/3; assignment/transition guards có trong source; Staff UI xử lý assignment thiếu/hết hạn và risk summary chưa có. T42 harness source qua independent review; lần runtime đầu dừng `FAIL_RUNTIME` tại Admin role grant HTTP 404, trước mọi order/payment/inventory transition. Chỉ tạo ephemeral USER; Staff revoke cleanup cũng 404; fixture khi đó `available=1`. | Stack mới healthy sau rebuild; xác nhận fixture `available=1` ngay trước rerun, rồi chạy/reconcile T42. Chưa có product acceptance. |
| 7 | Review sau giao | `PARTIAL` | T35 eligibility/idempotency regression tổng hợp 11/11; form storefront có trong source ([T35](../artifacts/v6/commerce/g0-t35-review-eligibility-v1/report.md)). | Review HTTP/browser sau delivery trong E2E. |
| 8 | Quản trị catalog và tồn kho | `SOURCE_PRESENT` | Admin endpoints, price version, optimistic stock update và audit có trong source ([Admin Catalog API](../services/catalog/main.py), [T30](../artifacts/v6/commerce/g0-t30-catalog-cart-v1/report.md)). | Runtime Mongo grants, inventory mutation và audit read-back. |
| 9 | AI shadow cho order mới | `PARTIAL` | 10 fixture orders từng đi qua success path; T36/T37 regression tổng hợp có trong hồ sơ ([T36](../artifacts/v6/commerce/g0-t36-fail-open-v1/report.md), [T37](../artifacts/v6/commerce/g0-t37-feature-parity-v1/report.md), [E17](../artifacts/v6/research/e17-commerce-risk-fixture-v1/report.md)). | Bundle `EVALUATED_V6`, T36–T39 full runtime; giữ fallback an toàn. |
| 10 | Admin risk workspace | `PARTIAL` | Risk queue/detail, filter/ranking/source guard có trong source và regression API tổng hợp ([T38](../artifacts/v6/commerce/g0-t38-risk-isolation-v1/report.md)). | Browser, RBAC runtime và đối soát với order Commerce. |
| 11 | RBAC, audit và data isolation | `PARTIAL` | Role/permission/service-token guards và các T29/T38/T39/T40 source audits ([T29](../artifacts/v6/commerce/g0-t29-auth-rbac-v1/report.md), [T39](../artifacts/v6/commerce/g0-t39-research-commerce-isolation-v1/report.md), [T40](../artifacts/v6/commerce/g0-t40-security-audit-v1/report.md)). | Effective Mongo grants, session/gateway và negative-path runtime. |
| 12 | Giám sát vận hành Commerce | `PARTIAL` | Admin monitoring, Spark/R aggregate contracts, provenance/maturity guards ([T41](../artifacts/v6/commerce/g0-t41-monitoring-maturity-v1/report.md)). | Một batch→R→API/UI runtime run mới và Mongo reconciliation. |
| 13 | Research workspace | `BLOCKED` | Workspace và permission/source gates có trong source ([workspace report](../artifacts/v6/commerce/g0-researcher-workspace-v1/report.md)). | Olist source registry đang `PENDING_REVIEW`; cần duyệt nguồn/runtime access. |

**Đếm chức năng:** `VERIFIED` 0 · `SOURCE_PRESENT` 5 · `PARTIAL` 7 · `BLOCKED` 1. **Build `web-user`:** `PASS` (`tsc --noEmit` + Vite, 4.400 modules). **Admin web build:** `PASS` (`npm run build -- --base=/admin/`, `tsc -b` + Vite, 2.928 modules; còn cảnh báo chunk ECharts >500 KB). Hai build pass không thay browser/runtime acceptance. T42 lần đầu `FAIL_RUNTIME` tại Admin role grant HTTP 404; chưa có order/payment/inventory transition hay product acceptance. Import `Card` đã được thêm. Compose dùng các Commerce service source images đã build PASS (`customer/catalog/order/payment/admin/storefront/gateway`); thiếu `return guard` đã được sửa trong source. `analytics-api` không rebuild được vì pip không resolve `orjson>=3.10.0`, nên dùng lại image cũ (FastAPI 0.165.0), không đổi dependency/source. Stack `olist-v6-demo` hiện healthy tại `127.0.0.1:8090`; `mongo-init` rerun thành công sau khi reconcile service roles, Mongo volume không drop/reset. Đây là readiness, chưa phải product PASS. T42 chưa chạy lại sau fix; fixture phải xác nhận `available=1` ngay trước run.

### Agent work queue

| Hạng mục | Trạng thái hiện tại | Quy tắc cập nhật |
|---|---|---|
| Storefront route/SKU sync và trạng thái đang tải | `SOURCE_PRESENT` — UI agent đã đồng bộ SKU theo route và thêm chỉ báo refresh; list giữ nội dung hiện có khi paging/filter. | Browser/E2E chưa chạy; imagery vẫn placeholder do API contract không có URL ảnh. |
| Build storefront | `PASS_BUILD` — sau khi sửa StaffPages để xử lý assignment hết hạn/thiếu và thiếu risk summary, `npm run build` đạt `tsc --noEmit` + Vite (4.400 modules). | Đây là compile/build pass; browser và runtime acceptance vẫn còn mở. |
| Admin web build | `PASS_BUILD` — `npm run build -- --base=/admin/`, `tsc -b` + Vite, 2.928 modules; cảnh báo chunk ECharts >500 KB. | Build pass source; browser/runtime acceptance còn mở. |
| Rebuild Commerce stack | `PASS_BUILD` — source images cho `customer/catalog/order/payment/admin/storefront/gateway` build thành công, sau khi `require_service_auth()` được sửa để return nested guard. `analytics-api` build không resolve được `orjson>=3.10.0`; stack dùng lại image cũ (FastAPI 0.165.0), không sửa dependency/source. | Build pass chỉ xác nhận image build được; runtime acceptance phụ thuộc T42 và reconciliation. |
| Runtime stack / Mongo | `READY_HEALTHY` — `olist-v6-demo` healthy tại `127.0.0.1:8090`; `mongo-init` rerun pass sau khi reconcile service roles. Mongo volume không drop/reset. | Đây là readiness, chưa phải product PASS. Trước T42 cần xác nhận fixture còn `available=1`; chạy lại T42 trên stack này rồi lưu reconciliation. |
| T42 kiểm assignment Staff | `FAIL_RUNTIME` — source/harness đã qua independent review, nhưng lần đầu Admin role grant trả HTTP 404. Chỉ tạo ephemeral USER; STAFF revoke trả 404; không có order/payment/inventory transition; fixture tại lần chạy đó còn `available=1`. | Stack hiện healthy sau rebuild; xác nhận fixture còn `available=1` ngay trước khi chạy lại T42, sau đó đối soát; chưa phải product acceptance. |

| # | Chức năng | MVP phải cung cấp | Đã có trong repo | Trạng thái/việc cần chốt hôm nay |
|---|---|---|---|---|
| 1 | Cửa hàng và danh mục | Khách chưa đăng nhập xem danh mục/sản phẩm, tìm kiếm/lọc, phân trang, giá và tồn khả dụng; xem chi tiết sản phẩm. | Storefront `web-user` gọi API cho categories/list/detail; route/product SKU sync và refreshing indicator vừa được cập nhật. `ShopPortalPage` tại `web` là preview Research tĩnh riêng. | Nghiệm thu trên trình duyệt; `NOT_VERIFIED` hiện tại. |
| 2 | Tài khoản khách hàng | Đăng ký, đăng nhập, đăng xuất; quản lý hồ sơ/địa chỉ của chính mình; điều hướng theo role. | Có Customer API, session, hồ sơ/địa chỉ và role union. | RBAC, ownership và session có source guard; runtime/browser còn `NOT_VERIFIED`. |
| 3 | Giỏ hàng và checkout | Thêm/sửa/xóa dòng hàng; máy chủ tự tính giá; kiểm tra tồn; tạo order snapshot và chống gửi lặp. | Backend và storefront `web-user` có cart/quote/place-order flow qua `commerceApi`; 10 checkout sandbox lịch sử là bằng chứng bổ sung nhưng chưa phải T42. | Runtime customer→cart→quote→checkout, concurrency và duplicate submit trên stack cô lập. |
| 4 | Thanh toán sandbox | Tạo payment intent; nhận webhook có chữ ký; chống replay/duplicate; đối soát số tiền và trạng thái; xử lý thất bại mà không ghi sai order. | Có payment adapter sandbox, HMAC webhook, dedup và audit. Regression tổng hợp T33 trước đây đạt 7/7. | Cần chạy trên stack cô lập và đối soát order/payment/event; live payment không thuộc MVP. |
| 5 | Lịch sử và trạng thái đơn | Customer chỉ xem đơn của mình, receipt và tiến trình; Admin xem queue; Staff chỉ xem đơn đang được phân công. | Có order history/detail, event timeline và server-side owner/assignment filters. | Source đã có; HTTP/browser/Mongo runtime và cross-account denial chưa được xác nhận trong lượt nghiệm thu hiện tại. |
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

T42 harness source gồm STAFF grant/assignment scope và đã qua independent review. Lần runtime đầu dừng `FAIL_RUNTIME` ở Admin role grant HTTP 404 trước khi tạo order hoặc thực hiện payment/inventory transition. Run chỉ tạo ephemeral USER; cleanup STAFF revoke cũng trả 404. Fixture ở lần kiểm tra đó còn `available=1`; không có product acceptance nào được ghi nhận. Import `Card` đã được thêm và Admin `web` build PASS (`npm run build -- --base=/admin/`, `tsc -b` + Vite, 2.928 modules; cảnh báo chunk ECharts >500 KB). Sau đó startup phát hiện `require_service_auth()` không trả nested guard, khiến Catalog/Payment crash khi import; backend đã thêm `return guard`. Các source image Commerce `customer/catalog/order/payment/admin/storefront/gateway` build PASS. `analytics-api` không rebuild được vì pip không resolve `orjson>=3.10.0`; Compose dùng lại image cũ với FastAPI 0.165.0, không đổi dependency/source. Fallback port 8088 bị chiếm nên stack cô lập được chạy tại `127.0.0.1:8090`; hiện `olist-v6-demo` healthy. `mongo-init` rerun thành công sau khi reconcile service roles; Mongo volume không drop/reset. Đây là readiness, chưa phải product PASS. T42 chưa chạy lại sau fix; xác nhận fixture `available=1` ngay trước run rồi mới lưu run ID/reconciliation report.

## 4. Ngoài phạm vi hoàn tất hôm nay

- E19 predictive quality trên khách hàng thật: **`NOT_EVALUABLE_YET`**. H=60 cần đủ 60 ngày trưởng thành và review hợp lệ; dữ liệu hiện có không đáp ứng. Không báo AP/Brier/Recall@K online và không dùng đơn `SIMULATED_INPUT`/`TECHNICAL_FIXTURE` làm nhãn.
- Xác nhận mô hình hợp miền cho khách ngoài Brazil/Olist; không tự đổi tiền, bang/ZIP hoặc seller để tạo score có vẻ hợp lệ.
- Payment provider thật, live deployment, quy trình production/legal/privacy/backup readiness.
- Marketplace nhiều seller, Kafka/streaming, can thiệp tự động dựa trên score.
- Nâng G0/G1 protocol hoặc source timezone lên verified khi chưa có chứng cứ có thẩm quyền. Reference E19 tiếp tục bị chặn cho tới khi nguồn lịch được xác minh và hash-bound.

## 5. Tóm tắt trạng thái tại lúc lập tài liệu

- **Đã có trong source:** backend API và storefront `web-user` cho catalog, cart/checkout, sandbox payment, order/fulfillment/review, Admin, Staff, RBAC, risk và monitoring. `web/src/pages/ShopPortalPage.tsx` là preview Research tĩnh riêng, không phải storefront triển khai.
- **Đã có bằng chứng chạy một phần:** 10 checkout sandbox; success path AI bằng fixture kỹ thuật; một số regression tổng hợp T33–T37; T42 source audit 13/13.
- **Chưa được nghiệm thu:** Commerce full E2E/T42 trên stack cô lập (stack healthy nhưng T42 chưa chạy lại sau fix), browser acceptance, runtime Mongo RBAC và full AI integration với bundle phát hành được đánh giá.
- **Không thể kết luận hôm nay:** predictive quality online/E19; trạng thái giữ `NOT_EVALUABLE_YET` theo lựa chọn đã chốt.

Tham chiếu trạng thái chi tiết: [đề cương V6 §7.4.3, §L5.2](De_Cuong_Nghien_Cuu_Olist_V6.md), [T42 source audit](../artifacts/v6/commerce/g0-t42-smoke-evidence-v7/report.md), [E19 calendar compatibility audit](../artifacts/v6/commerce/g0-e19-source-calendar-compatibility-v1/report.md), [E19 fail-closed gate follow-up](../artifacts/v6/commerce/g0-e19-calendar-compatibility-gate-v1/report.md).
