# Design Guideline Tổng Thể — Olist Commerce Microservices & Analytics Platform

> Tài liệu chuẩn hóa xuyên suốt từ **Tuần 1 đến Tuần 5** cho toàn bộ hệ thống đặc tả tại [olist-commerce-microservices.md](./olist-commerce-microservices.md). Mọi thay đổi về **UI/UX (`web/`, `web-user/`)**, **API & Contracts (`contracts/`)**, **Microservices (`Catalog`, `Customer`, `Order`, `Payment`)**, **Redis/MongoDB/Kafka** và **PySpark/ML/Analytics** đều phải tuân thủ các quy ước trong tài liệu này.

---

## 1. Nguyên Tắc Cốt Lõi Xuyên Suốt

1. **Tách biệt rạch ròi 2 bề mặt người dùng (`User Storefront` vs `Admin Console`):**
   - `web-user/` (`/shop/`, `/api/user/*`): Tối ưu trải nghiệm mua sắm TMĐT (duyệt nhanh, rõ giá, rõ tồn kho, thanh toán/theo dõi đơn mượt). **Không** đưa bảng điều khiển Big Data, biểu đồ SHAP kỹ thuật hay cấu hình hệ thống vào Storefront.
   - `web/` (`/admin/`, `/api/admin/*`): Kế thừa ứng dụng React hiện có thành trung tâm điều hành hợp nhất gồm 2 phân hệ: **Quản trị Commerce & Rủi ro** và **Phân tích Big Data / ML / R / XAI / Spark UI**.
2. **Sở hữu dữ liệu tuyệt đối theo Service:**
   - Mỗi service nghiệp vụ chỉ kết nối bằng credential riêng vào đúng database của mình (`commerce_catalog`, `commerce_customers`, `commerce_orders`, `commerce_payments`).
   - Không service nào được query/join trực tiếp database của service khác (`T13`); mọi giao tiếp đi qua `/internal/*` hoặc Kafka event (`contracts/`).
3. **Bất biến tiền tệ, thời gian và dữ liệu nguồn:**
   - **Tiền tệ (`BRL`):** Backend, Kafka event và MongoDB nghiệp vụ **luôn lưu số nguyên cent (`int64`)** với hậu tố `_minor` (VD: `price_minor = 12990` tương ứng `R$ 129,90`). **Cấm** dùng số thực (`float`) để cộng/trừ/so sánh tiền hoặc chốt báo giá.
   - **Thời gian:** Toàn bộ API, Kafka và Spark (`SPARK_SQL_TIMEZONE = "UTC"`) dùng **UTC (ISO-8601)**. UI hiển thị định dạng `vi-VN` kèm ghi chú `(UTC)` tại các bảng log kỹ thuật.
   - **Tách nguồn dữ liệu (`data_source`):** Mọi màn hình thống kê và cảnh báo trên Admin phải gắn nhãn và lọc minh bạch giữa **`olist_history`** (dữ liệu lịch sử Olist 2016–2018) và **`commerce_demo`** (đơn phát sinh từ luồng mua hàng microservice). **Không** trộn ngầm hai nguồn nếu không có chọn lọc rõ ràng từ người dùng.
4. **Tính an toàn khi lặp và chịu lỗi (Idempotency & Fault Isolation):**
   - Mọi thao tác thay đổi trạng thái đơn, giữ/tiêu thụ/hoàn tồn, thanh toán/hoàn tiền và xử lý Kafka consumer phải an toàn khi gửi lặp (`T03`, `T06`, `T08`).
   - Hệ thống analytics/chấm điểm ML chạy bất đồng bộ sau `OrderPlaced`; lỗi từ Spark, MongoDB analytics hoặc bundle model **không bao giờ** được làm lỗi bước checkout của khách hàng (`T19`).

---

## 2. Hệ Thống Thiết Kế Giao Diện (`shadcn/ui` + `Tailwind CSS`)

Cả **Site User (`web-user/`)** và **Site Admin (`web/`)** sử dụng **shadcn/ui** (nền tảng Radix UI + `class-variance-authority` + Lucide icons) kết hợp **Tailwind CSS v4** làm bộ khung xây dựng UI chính. Mọi biến CSS của shadcn/ui được neo vào bảng màu thương hiệu Olist hiện có tại [web/src/index.css](../web/src/index.css) và khung [web/src/components/AppShell.tsx](../web/src/components/AppShell.tsx).

### 2.1. UI Stack & Ánh Xạ Token shadcn/ui

- **Thư viện thành phần chuẩn (`shadcn/ui`):** Cài đặt theo chuẩn `components.json` (`New York` / `Default` style, `tailwind.css`, alias `@/components/ui`), ưu tiên tái sử dụng các primitive sau thay vì tự viết component thuần:
  - Bố cục & hiển thị: `Card`, `Badge`, `Separator`, `Skeleton`, `ScrollArea`, `Table`.
  - Điều hướng & lớp phủ: `Tabs`, `Dialog`, `AlertDialog`, `Sheet` (drawer mobile & giỏ hàng nhanh), `DropdownMenu`, `Tooltip`.
  - Biểu mẫu & phản hồi: `Button`, `Input`, `Label`, `Select`, `Textarea`, `Checkbox`, `Switch`, `Sonner` / `Toast` (thông báo trạng thái có `correlation_id`).
- **Mặc định Light Mode**, hỗ trợ chuyển Dark Mode tức thì qua thuộc tính `<html data-theme="light|dark">` (và class `.dark` tương thích shadcn/ui) lưu trong `localStorage`.

| Vai trò shadcn Token | CSS Variable (`shadcn`) | Giá trị Light | Giá trị Dark | Quy tắc sử dụng |
|---|---|---|---|---|
| Nền trang | `--background` (`--bg-canvas`) | `#f8fafc` | `#0b1120` | Nền tổng thể ngoài card |
| Nền thẻ / Bề mặt | `--card` (`--bg-surface`) | `#ffffff` | `#111827` | `Card`, `Table`, `Dialog`, `Sheet` |
| Nền phụ / Active | `--muted` / `--secondary` | `#f1f5f9` | `#1e293b` | Header bảng, mục đang chọn, Skeleton |
| Chữ chính | `--foreground` | `#0f172a` | `#f1f5f9` | Tiêu đề, nội dung bảng, số liệu chính |
| Chữ phụ | `--muted-foreground` | `#475569` | `#94a3b8` | Nhãn KPI, metadata, timestamp phụ |
| Viền / Input | `--border` / `--input` | `#cbd5e1` | `#334155` | Viền `Card`, `Input`, `Select`, đường phân tách |
| Màu nhấn chính | `--primary` / `--ring` | `#0f766e` | `#2dd4bf` | `Button` variant `default`, tab active, focus ring |
| Chữ trên Primary | `--primary-foreground` | `#ffffff` | `#042f2e` | Chữ/icon bên trong nút CTA chính |
| Báo lỗi / Hủy | `--destructive` | `#e11d48` | `#fb7185` | `Button` destructive, lỗi thanh toán, cảnh báo |
| Bo góc chuẩn | `--radius` | `0.5rem` | `0.5rem` | `rounded-lg` (card), `rounded-md` (button/input) |

> **Quy tắc WCAG 1.4.1 & Contrast:** Không bao giờ dùng màu đơn lẻ để biểu thị trạng thái hoặc mục đang chọn. Tab active phải có gạch chân `border-block-end: 3px solid var(--primary)`; nav item đang chọn phải có thanh chỉ báo cạnh trái + đổi trọng lượng chữ; `Badge` trạng thái luôn đi kèm **nhãn văn bản** (và icon khi phù hợp); hỗ trợ `@media (forced-colors: active)`.

### 2.2. Typography & Định Dạng Số

- **Font chữ:** `ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`; tiêu đề dùng `text-wrap: balance`.
- **Monospace (`font-mono`):** Bắt buộc dùng cho `order_id`, `sku`, `product_id`, `seller_id`, `quote_id`, `correlation_id`, `model_id`, `app_id`, thuộc tính cấu hình và log kỹ thuật.
- **Số dạng bảng (`tabular-nums`):** Bắt buộc gắn cho toàn bộ cột giá tiền `BRL`, số lượng, phần trăm, tồn kho, xác suất SHAP/risk score và thời lượng (`ms`/`s`).
- **Ngôn ngữ hiển thị:** Tiếng Việt rõ ràng, ngắn gọn, đi thẳng vào nghiệp vụ. **Tránh** viết đoạn giải thích dài mang tính mô tả thừa ở đầu mỗi trang; ưu tiên đặt nhãn tự giải thích ngay trên control/cột/tooltip.
- **Hàm format chuẩn dùng chung (`lib/format.ts`):**
  - Tiền từ minor unit (`price_minor`): `formatBRLMinor(minor)` → `R$ 123,45` (`minor / 100`, locale `vi-VN`, 2 chữ số thập phân).
  - Giá trị đã quy đổi (`total_price`): `formatBRL(value)`.
  - Kích thước font tối thiểu cho mọi nhãn/badge/cell đọc: **`12px` (`text-xs`)**.

### 2.3. Hệ Thống Badge Trạng Thái (Ánh Xạ 1:1 Với State Machine)

Toàn bộ giao diện User và Admin phải dùng cùng một bộ ánh xạ màu/tên cho 9 trạng thái đơn hàng ở Mục 3.2 của spec:

| Trạng thái hệ thống | Nhãn User (`/shop/`) | Nhãn Admin (`/admin/`) | Nhóm màu chuẩn |
|---|---|---|---|
| `PENDING_RESERVATION` | Đang kiểm tra tồn kho | Chờ giữ tồn | Neutral / Amber (`bg-amber-500/15`, chữ `amber-800`/`300`) |
| `PENDING_PAYMENT` | Đang xử lý thanh toán | Chờ thanh toán | Amber (`bg-amber-500/15`) |
| `CONFIRMED` | Đã xác nhận | Đã xác nhận (chờ giao) | Emerald (`bg-emerald-500/15`, chữ `emerald-700`/`300`) |
| `SHIPPED` | Đang vận chuyển | Đang giao hàng | Sky / Teal (`bg-sky-500/15`, chữ `sky-700`/`300`) |
| `DELIVERED` | Đã giao hàng | Giao thành công | Emerald (`bg-emerald-500/15`) |
| `CANCELLATION_PENDING` | Đang xử lý hủy & hoàn tiền | Chờ hoàn tiền & hoàn tồn | Amber (`bg-amber-500/15`) |
| `CANCELLED` | Đã hủy | Đã hủy | Slate / Rose nhẹ (`bg-slate-500/15` hoặc `rose` nếu hủy do lỗi tồn/giá) |
| `PAYMENT_FAILED` | Thanh toán thất bại | Lỗi thanh toán | Rose (`bg-rose-500/15`, chữ `rose-700`/`300`) |

**Nhãn trạng thái chấm điểm rủi ro (`RiskStatusBadge`) trên Admin:**
- `SCORED`: kèm `alert === true` → Rose (`Cảnh báo rủi ro cao`), `alert === false` → Emerald (`Rủi ro thấp`).
- `PENDING`: Amber (`Đang chờ chấm điểm`).
- `FAILED_MISSING_FEATURES` / `MODEL_UNAVAILABLE`: Slate (`Thiếu đặc trưng` / `Chưa sẵn sàng model`) — hiển thị lý do cụ thể từ API, không che lỗi.

---

## 3. Quy Chuẩn UX Cho Từng Site

### 3.1. Site User — `web-user/` (`/shop/`)

**Cấu trúc điều hướng (Top Navbar đáp ứng + Drawer di động):**
- Trái: Thương hiệu **Olist Shop** (về `/shop/`) + thanh tìm kiếm sản phẩm (debounce 300ms, prefix search trên `name_normalized`).
- Phải: Lọc danh mục nhanh + Nút **Giỏ hàng** (hiển thị badge số lượng item) + Menu tài khoản (`Đăng nhập` / Tên khách → `Hồ sơ`, `Sổ địa chỉ`, `Đơn mua của tôi`, `Đăng xuất`).
- Chuyển chế độ Sáng/Tối đồng bộ token với `web/`.

**Trang Danh sách & Chi tiết Sản phẩm:**
- **Catalog Grid (`catalog_listings`):** Mỗi thẻ hiển thị đúng 1 SKU đại diện hoặc sản phẩm từ `catalog_listings`: Ảnh mặc định theo danh mục, Tên sản phẩm (tối đa 2 dòng `line-clamp-2`, giữ full text trong DOM), Người bán & Bang (`seller_id` / `seller_state`), Giá `R$`, Nhãn tồn (`Còn hàng` / `Còn 1` / `Hết hàng`).
- **Bộ lọc & Sắp xếp:** Chỉ cung cấp đúng các tiêu chí có chỉ mục ghép trong Mục 6.2:
  - Lọc: Danh mục (`category_id`), Người bán (`seller_id`), Tìm tiền tố tên.
  - Sắp xếp: `Mới nhất` (mặc định toàn catalog hoặc trong danh mục/người bán), `Giá tăng dần`, `Giá giảm dần` (kích hoạt trong danh mục/người bán theo index `{category_id, price_minor, _id}`). **Không** cho sort tự do các cột chưa có index.
- **Trang Chi tiết Sản phẩm (`/shop/products/:productId`):**
  - Nhóm các lựa chọn bán (offers/SKU) theo `product_id`, sắp xếp mặc định theo `price_minor` tăng dần.
  - Cho phép người dùng chọn cụ thể **người bán / SKU**, thấy rõ `giá` và `tồn khả dụng` của từng lựa chọn trước khi bấm `Thêm vào giỏ`.
  - Sản phẩm đã bị Admin ẩn (`visible: false`) trả màn hình thông báo gọn kèm link quay lại danh mục, nhưng vẫn mở được trong **lịch sử đơn hàng cũ** từ bản chụp.

**Luồng Giỏ hàng → Báo giá → Checkout An toàn:**
- **Giỏ hàng (`/shop/cart`):** Cho phép sửa số lượng, xóa SKU; hiển thị cảnh báo ngay nếu SKU thay đổi giá hoặc giảm tồn so với lúc thêm vào giỏ. Khách chưa đăng nhập bấm `Thanh toán` sẽ chuyển đến `/login` rồi quay lại đúng `/shop/cart`.
- **Checkout (`/shop/checkout`):**
  1. Chọn địa chỉ giao từ Sổ địa chỉ (hoặc tạo mới ngay trong modal/form ngắn).
  2. Gọi `POST /api/user/checkout/quote` để nhận `quote_id`: hiển thị rõ **Tiền hàng**, **Phí vận chuyển mô phỏng**, **Tổng thanh toán (BRL)**, **Thời gian giao dự kiến (`est_days`)**, **Hiệu lực báo giá (đồng hồ đếm ngược)** và địa chỉ giao sẽ được chụp vào đơn.
  3. Chọn phương thức thanh toán mô phỏng (`credit_card` kèm số kỳ trả góp `1–24`, `boleto`, `voucher`, `debit_card` khớp bộ dữ liệu Olist).
  4. **Quản lý `Idempotency-Key` phía client:**
     - Sinh 1 UUID v4 cho cặp `(quote_id, checkout_attempt)` và lưu tạm trong state/sessionStorage cho đến khi đơn được tạo xong hoặc user tạo `quote_id` mới.
     - Vô hiệu hóa nút `Đặt hàng` khi request đang bay để tránh double-click; nếu mạng lỗi hoặc nhận `409 CHECKOUT_IN_PROGRESS`, hiển thị trạng thái *"Đang xử lý đơn hàng của bạn, vui lòng giữ nguyên..."* và tự thử lại ngắn hạn **với cùng `Idempotency-Key`**.
     - Nếu nhận `409` do **báo giá hết hạn / giá đổi / hết tồn**: hiển thị lý do rõ ràng và cung cấp nút 1 chạm `Cập nhật báo giá mới`.
     - Đơn nhận `202 Accepted` → điều hướng sang `/shop/orders/:orderId`.

**Trang Theo dõi Đơn & Đánh giá (`/shop/orders`, `/shop/orders/:orderId`):**
- Danh sách đơn phân trang keyset theo `(created_at DESC, _id DESC)`.
- Chi tiết đơn **bắt buộc đọc từ bản chụp (`snapshot`)** đã lưu trong đơn (tên sản phẩm, SKU, người bán, đơn giá, phí giao, địa chỉ giao), bất kể Catalog sau này có sửa giá hay ẩn sản phẩm (`T01`, Tuần 2).
- Hiển thị **Stepper Timeline** trực quan theo từng mốc trạng thái thực tế (`OrderCreated` → `Giữ tồn` → `Thanh toán` → `Xác nhận` → `Đang giao` → `Đã giao`), tự polling ngắn (2–3s) khi đơn đang ở `PENDING_RESERVATION`, `PENDING_PAYMENT`, hoặc `CANCELLATION_PENDING`.
- **Hành động theo ngữ cảnh trạng thái:**
  - `CONFIRMED`: Hiện nút `Yêu cầu hủy đơn` (kèm hộp thoại xác nhận lý do, giải thích hoàn tiền & hoàn tồn).
  - `DELIVERED` (và chưa có đánh giá): Hiện form `Đánh giá đơn hàng` (1–5 sao, tiêu đề, nhận xét ngắn). Gửi xong chuyển sang chế độ chỉ đọc hiển thị đánh giá đã lưu.

---

### 3.2. Site Admin — `web/` (`/admin/`)

Kế thừa khung `AppShell` hiện có với Sidebar trái (`240px` trên desktop, overlay drawer trên `< 1024px`).

**Cấu trúc Menu Sidebar thống nhất (khi chạy kiến trúc hợp nhất):**

1. **Nhóm Vận hành Commerce**
   - `Sản phẩm & Tồn kho` (`/admin/catalog`): Danh sách sản phẩm/SKU, tạo/sửa/ẩn sản phẩm, thêm SKU theo người bán, chỉnh giá, điều chỉnh tồn kèm **nhật ký lý do** (hiện tồn thực tế, đang giữ, khả dụng; khóa không cho chỉnh âm tồn khả dụng).
   - `Khách hàng` (`/admin/customers`): Tìm kiếm theo email/ID/tên, xem chi tiết, khóa/kích hoạt lại tài khoản khách (có xác nhận và lý do), liên kết trực tiếp tới danh sách đơn của khách qua Order Service.
   - `Đơn hàng Commerce` (`/admin/orders`): Lọc theo `status`, `customer_id`, khoảng thời gian (keyset pagination). Trang chi tiết hiển thị lịch sử thao tác, phiên bản `version` hiện tại, kết quả thanh toán/hoàn tiền và các nút chuyển trạng thái hợp lệ:
     - `CONFIRMED` → `Xác nhận bàn giao (SHIPPED)`
     - `SHIPPED` → `Xác nhận đã giao (DELIVERED)`
     - Hủy hợp lệ (với cảnh báo xung đột phiên bản `409` nếu thao tác đồng thời với User).
   - `Cảnh báo Rủi ro (1–2★)` (`/admin/risk-alerts`): Danh sách đơn đặt mới kèm điểm rủi ro Scenario A (đã hiệu chỉnh Platt), lọc theo nguồn (`commerce_demo` / `olist_history`), ngưỡng $\theta$, trạng thái chấm điểm (`SCORED`, `PENDING`, `FAILED_*`). Bấm vào từng đơn để xem giải thích SHAP (`ShapExplanationPanel`) và `model_id` / `feature_version`.
2. **Nhóm Phân tích Big Data & ML/XAI** *(kế thừa đầy đủ các trang đã build)*
   - `Tổng quan` (`/admin/`): KPI tổng quan hỗ trợ chọn nguồn **`olist_history` vs `commerce_demo`** rõ ràng, hiển thị thời điểm batch cập nhật cuối (`last_updated_at`).
   - `Khám phá đơn hàng lịch sử` (`/admin/history-orders`)
   - `Spark SQL & Tuyến giao` (`/admin/spark-sql`)
   - `Spark History UI` (`/admin/spark-ui`)
   - `Chất lượng & MongoDB` (`/admin/quality`)
   - `Mô hình ML, R & XAI` (`/admin/analytics/*`, submenu thu gọn như hiện tại)

---

## 4. Quy Chuẩn Component & Tương Tác Hệ Thống (Cross-Cutting UX Rules)

### 4.1. Phân trang Keyset Cursor (Áp dụng cho mọi danh sách)
- **Không dùng số trang `page=1,2,3...` hay `offset`/`skip`.** UI chỉ hiển thị cụm điều hướng `← Trang trước` | `Trang tiếp →` (duy trì ngăn xếp cursor ở client cho nút Quay lại).
- **Trạng thái đặc biệt khi dùng Catalog Cache & Revision:**
  - Nếu API trả `409 CATALOG_CHANGED`: UI không báo lỗi đỏ; hiển thị toast/banner thông tin *"Danh mục vừa cập nhật, đang làm mới danh sách..."* và tự tải lại trang đầu bằng revision mới.
  - Nếu cursor không khớp bộ lọc/chữ ký (`400`): reset stack cursor về `[null]` và nạp lại trang đầu.

### 4.2. Bảng Dữ Liệu & Khả Năng Tiếp Cận (`shadcn/ui` + Modern Web Guidance)
- Mọi bảng dữ liệu dùng shadcn `<Table>` (bên trong `<div tabIndex={0} role="region" aria-labelledby={captionId} className="table-wrapper">`).
- Luôn dùng `<caption className="visually-hidden">`, `<th scope="col">` trên header sticky và `<th scope="row">` trên cột khóa trái sticky.
- Chuỗi dài (`tên sản phẩm`, `Stage Name`) cắt bằng CSS (`text-overflow: ellipsis` hoặc `line-clamp` có parent `min-w-0`), **tuyệt đối không** cắt bằng `.slice()` trong JS làm mất văn bản đầy đủ ở chi tiết / screen reader / Find-in-page.
- Mọi modal/drawer (`Tạo/sửa sản phẩm`, `Điều chỉnh tồn`, `Xác nhận hủy đơn`, `Thêm địa chỉ`) dùng **`Dialog` / `AlertDialog` / `Sheet` của shadcn/ui** (dựa trên Radix UI accessible primitives, đóng bằng `ESC`, bẫy focus tự động).

### 4.3. Trạng thái Loading, Empty, Error & `correlation_id`
- Mọi danh sách và panel chi tiết bắt buộc đủ 4 trạng thái: `Loading`, `Empty` (nêu rõ hành động tiếp theo, VD: *"Chưa có cảnh báo nào vượt ngưỡng 0.50"*), `Success`, và `Error`.
- Khi gọi API gặp lỗi (`4xx`/`5xx`), hiển thị thông báo tiếng Việt dễ hiểu cho người dùng **kèm mã `correlation_id` rút gọn + nút copy** ở Admin (hoặc dưới footer nhỏ khi checkout lỗi ở User) để đối chiếu log giữa Gateway → Service → Kafka Worker.

---

## 5. Hợp Đồng API, Bảo Mật & Sở Hữu Dữ Liệu

### 5.1. Định tuyến Gateway & Tiền tố API
| Tuyến Gateway | Đích đến | Xác thực & Vai trò |
|---|---|---|
| `/shop/*` | `web-user` | Công khai cho duyệt; đăng nhập qua `/login` cho thao tác cá nhân |
| `/admin/*` | `web` (Admin) | Yêu cầu phiên đăng nhập vai trò `ADMIN` |
| `/api/user/catalog/*` | `Catalog Service` | Công khai (không lộ tồn kho nội bộ/nhật ký admin) |
| `/api/user/me*` | `Customer Service` | Token User; kiểm tra `customer_id == token.sub` |
| `/api/user/cart*`, `/api/user/orders*`, `/api/user/checkout/*` | `Order Service` | Token User; kiểm tra quyền sở hữu tài nguyên theo đơn/giỏ (`T02`) |
| `/api/admin/products*`, `/api/admin/offers*` | `Catalog Service` | Token `ADMIN` (`403` nếu là `USER`) |
| `/api/admin/customers*` | `Customer Service` | Token `ADMIN` |
| `/api/admin/orders*` | `Order Service` | Token `ADMIN` |
| `/api/admin/analytics/*`, `/api/admin/risk/*`, `/api/admin/spark/*` | `Analytics API` | Token `ADMIN` |
| `/internal/*` | Giao tiếp nội bộ giữa các service | Không mở qua Gateway công khai; chỉ chấp nhận định danh nội bộ (`X-Service-Token` / mạng nội bộ) |

### 5.2. Định dạng Chuẩn Hóa Request / Response & Error Envelope

- **Header truy vết bắt buộc:** Mọi request đi qua Gateway phải gắn (hoặc giữ nguyên) header `X-Correlation-Id` (UUID) và truyền tiếp sang các cuộc gọi `/internal/*` lẫn Kafka event `correlation_id`.
- **Pagination Response Envelope:**
  ```json
  {
    "items": [],
    "next_cursor": "opaque_signed_token_or_null",
    "has_more": true,
    "catalog_revision": 42
  }
  ```
- **Error Envelope thống nhất trên mọi service:**
  ```json
  {
    "error": {
      "code": "CHECKOUT_IN_PROGRESS",
      "message": "Đơn hàng cho báo giá này đang được xử lý, vui lòng thử lại sau giây lát.",
      "details": { "quote_id": "q_123" }
    },
    "correlation_id": "req-9f8a7b6c-..."
  }
  ```
- **Quy ước mã lỗi trọng tâm:**
  - `400 INVALID_CURSOR` / `VALIDATION_ERROR`
  - `401 UNAUTHORIZED`, `403 FORBIDDEN`
  - `404 NOT_FOUND`
  - `409 CATALOG_CHANGED`, `409 QUOTE_EXPIRED`, `409 PRICE_CHANGED`, `409 INSUFFICIENT_STOCK`, `409 CHECKOUT_IN_PROGRESS`, `409 IDEMPOTENCY_CONFLICT`, `409 INVALID_STATE_TRANSITION`, `409 VERSION_CONFLICT`, `409 REVIEW_CONFLICT`
  - `423 CUSTOMER_BLOCKED` (hoặc `403 CUSTOMER_BLOCKED` — thống nhất một mã rõ ràng trong `contracts/` để checkout UI báo đúng lý do).

### 5.3. Quy tắc Quản Lý Hợp Đồng (`contracts/`)
```text
contracts/
├── openapi/
│   ├── catalog.v1.yaml
│   ├── customer.v1.yaml
│   ├── order.v1.yaml
│   ├── payment.v1.yaml
│   └── analytics.v1.yaml
└── events/
    ├── commerce.orders.v1.schema.json
    ├── commerce.payments.v1.schema.json
    └── commerce.catalog.v1.schema.json
```
- **Backward Compatibility:** Chỉ bổ sung trường `optional` trước; không xóa/đổi kiểu trường đang có trong cùng `v1`. Phải chạy contract test giữa bản đang deploy và bản mới trước khi cập nhật service (`T15`).

---

## 6. Giao Dịch Phân Tán, Kafka, Redis & Hiệu Năng

### 6.1. Envelope Sự Kiện Kafka & Outbox/Inbox Pattern
Mọi sự kiện gửi qua `commerce.orders.v1`, `commerce.payments.v1` và `commerce.catalog.v1` tuân thủ cấu trúc chung:
```json
{
  "event_id": "uuid-v4",
  "event_type": "OrderPlaced",
  "schema_version": 1,
  "aggregate_version": 2,
  "order_id": "ord_...",
  "occurred_at": "2026-12-12T16:00:00Z",
  "correlation_id": "req-...",
  "payload": {}
}
```
- **Partition Key:** `order_id` cho `commerce.orders.v1` và `commerce.payments.v1`; `"catalog"` (hoặc `product_id` khi không phụ thuộc thứ tự toàn cục revision) cho `commerce.catalog.v1`.
- **Publisher (Outbox):** Ghi thay đổi nghiệp vụ + document `outbox` trong cùng giao dịch MongoDB; worker outbox chỉ đánh dấu `published_at` sau khi Kafka broker xác nhận `ack`.
- **Consumer (Inbox chống trùng):** Ghi `{event_id, consumer_group, processed_at, status}` (unique index trên `(event_id, consumer_group)`) trong quy trình xử lý trước khi commit offset Kafka; kiểm tra `aggregate_version` để bỏ qua sự kiện cũ đến trễ (`T08`).
- **DLQ (`*.dlq`):** Sự kiện lỗi schema hoặc vượt số lần thử lại đưa vào topic DLQ kèm CLI/lệnh phát lại theo phạm vi `order_id`.

### 6.2. Tách Biệt Hai Redis Instance (Chống Đẩy Nhầm Key Khóa)
| Thông số | Redis Cache (`redis-cache`) | Redis Lock (`redis-lock`) |
|---|---|---|
| Chức năng | Cache-aside cho Catalog (`categories`, `product`, `page`) | Khóa tạo đơn / chống tranh chấp checkout giữa replica `Order` |
| Eviction Policy | `allkeys-lfu` | **`noeviction`** (bắt buộc) |
| Mẫu Key | `catalog:v1:{rev}:...`, `catalog:v1:revision` | `lock:checkout:v1:{customer_id}:{quote_id}` |
| Cơ chế an toàn | Jitter TTL + đọc fallback trực tiếp MongoDB khi Redis lỗi/chậm | `SET NX PX 8000` + Lua release kiểm tra token + 2 unique index MongoDB (`{customer_id, idempotency_key}`, `{customer_id, quote_id}`) |

### 6.3. Quy Tắc Cô Lập Lỗi & Khả Năng Quan Sát
- **Health Endpoints:** Mỗi service bắt buộc có `GET /health/live` (process sống) và `GET /health/ready` (chỉ kiểm tra dependency trực tiếp như DB/Redis/Kafka của chính service đó — không gọi dây chuyền sang service khác để tránh cascade fail).
- **Internal Call Guards:** Timeout ngắn (VD: 1.5–3s), retry chỉ cho đọc hoặc thao tác có `order_id` idempotent (`/internal/reservations/{order_id}/...`, `PUT /internal/payments/{order_id}`).
- **Structured JSON Logging:** Mọi log dòng ghi `timestamp`, `service`, `version`, `level`, `correlation_id`, `event`/`route`, `order_id` (nếu có), `duration_ms`.

---

## 7. Quy Chuẩn PySpark, ML Serving & Cụm Phân Tán

1. **Spark Session Config Chuẩn (`02_spark/spark_session.py`):**
   - Nhận tham số `--master` hoặc `SPARK_MASTER` (`local[*]` ở dev, `spark://spark-master:7077` ở cụm nhiều worker/VM).
   - Ghim thống nhất phiên bản Python, Java 17, PySpark (`3.5.*`), MongoDB Spark Connector (`10.4.0`), `SPARK_SQL_TIMEZONE="UTC"` và `SPARK_EVENTLOG_ENABLED=true` ghi ra kho chung đọc bởi Spark History Server (`:18080` & `/admin/spark-ui`).
2. **Tránh Nút Thắt Driver Khi Mở rộng (`1×` / `10×` / Multi-VM):**
   - Không thu toàn bộ bảng lớn bằng `toPandas()` trên driver ở các job sản xuất quy mô cụm; xử lý theo partition (`mapPartitions` / `mapInPandas` như [02_spark/shap_batch.py](../02_spark/shap_batch.py)) và ghi theo lô.
3. **Phục vụ Mô hình Scenario A & Nguồn Dữ liệu Analytics:**
   - Worker chấm điểm từ sự kiện `OrderPlaced` (dùng đúng bộ đặc trưng lúc đặt, **không** dùng biến hậu kiểm `delivery_days`/`delay_days`/`review_*`).
   - Sử dụng bản đã hiệu chỉnh Platt từ bundle ghim (`model_id`, `checksum`, `feature_version`) và lưu điểm vào `olist_commerce_analytics` theo khóa duy nhất `{order_id, model_id, feature_version}`.
   - Neo4j (nếu bật ở Tuần 5) đóng vai trò kho đọc đồ thị độc lập cho top-k đồng mua; nếu Neo4j mất kết nối, endpoint gợi ý trả trạng thái degrade an toàn mà không ảnh hưởng mua hàng hay Spark.

---

## 8. Quy Trình Đóng Gói, Triển Khai & Nghiệm Thu Theo Tuần

### 8.1. Quy Chuẩn Container & Repo
- Cấu trúc triển khai commerce dùng `compose.commerce.yml` (tách biệt hoặc kế thừa phần analytics của [docker-compose.yml](../docker-compose.yml)).
- Mỗi service (`catalog`, `customer`, `order`, `payment`, `analytics-api`, `analytics-worker`, `web-user`, `web`, `gateway`) có `Dockerfile` riêng, gắn nhãn `APP_VERSION`, đủ nhỏ gọn để build/recreate **chỉ một service** mà không động tới các container còn lại (`T12`).
- Script seed dữ liệu từ Olist (`product_id + seller_id`, trung vị giá theo cent, ảnh mặc định, tồn kho quy tắc) phải **idempotent** theo khóa SKU và **bảo toàn mọi chỉnh sửa giá/tồn do Admin thực hiện** trừ khi bật cờ reset có chủ đích (`T01`).

### 8.2. Checklist Definition of Done (Áp dụng trước khi chốt từng Tuần 1–5)

Mỗi tính năng hoặc mốc tuần chỉ coi là hoàn thành khi đạt đủ **6 cổng kiểm tra**:

- [ ] **UI & Accessibility:** Đạt Light/Dark contrast, `text >= 12px`, `tabular-nums`, keyboard navigation cho bảng/tab/dialog, đủ 4 trạng thái Loading/Empty/Success/Error, phân biệt rõ `olist_history` vs `commerce_demo`.
- [ ] **Auth & Boundary:** Route User chặn `ADMIN` giả mạo hoặc xem đơn khách khác (`403`); route Admin chặn tài khoản `USER` (`403`); DB credentials chỉ đọc/ghi đúng database của service (`T02`, `T13`).
- [ ] **Concurrency & Idempotency:** API tạo đơn/hủy đơn/giữ tồn/thanh toán/consumer vượt qua bài test gửi lại 2 lần (`idempotent`) và tranh chấp đồng thời (`409` / lock / version check) (`T03`, `T04`, `T07`, `T08`, `T18`).
- [ ] **Index & Cache Proof:** Truy vấn danh sách dùng cursor keyset; có `explain("executionStats")` xác nhận không full collection scan cho tổ hợp bộ lọc hỗ trợ trên UI; cache fallback sạch khi Redis tắt (`T16`, `T17`).
- [ ] **Contracts & Observability:** OpenAPI + Event JSON Schema cập nhật trong `contracts/`, kiểm thử tương thích ngược (`T15`), log có `correlation_id` xuyên suốt từ Gateway tới Worker.
- [ ] **End-to-End Verification:** Chạy được từ `compose.commerce.yml`, pass test tự động + test trên trình duyệt thật (User `/shop/` + Admin `/admin/` + đối chiếu số liệu Spark/History/R), cập nhật runbook chạy lại trong README.
