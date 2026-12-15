# Đặc tả triển khai Olist Commerce theo kiến trúc microservice

## 1. Mục tiêu và phạm vi

Xây dựng marketplace nhiều người bán dựa trên dữ liệu Olist. Site **User** phục vụ mua hàng. Site **Admin** phục vụ quản trị sản phẩm, khách hàng, đơn hàng và theo dõi rủi ro đơn nhận đánh giá 1–2 sao.

Kế hoạch gồm **5 tuần**, giả định một người triển khai và demo bằng Docker Compose. Thanh toán và giao hàng được mô phỏng. Quản trị viên vận hành danh mục nhiều người bán và cập nhật tiến độ giao hàng ở cấp đơn. Tiền tệ sử dụng BRL.

| Site | Vai trò | Chức năng phải có |
|---|---|---|
| **User** | Khách truy cập | Duyệt, tìm kiếm, lọc sản phẩm và xem các lựa chọn theo người bán. |
| **User** | Khách đã đăng nhập | Quản lý hồ sơ, địa chỉ và giỏ hàng. Xem báo giá, đặt hàng, thanh toán mô phỏng, theo dõi đơn, yêu cầu hủy đơn trong trạng thái cho phép và đánh giá sau giao. |
| **Admin** | Quản trị viên | Tạo và cập nhật sản phẩm, quản lý giá và tồn kho, tìm khách hàng và quản lý trạng thái tài khoản, xử lý đơn hàng và xem cảnh báo rủi ro. |

Hai site có bản build độc lập. Dự kiến bổ sung `web-user/` cho User và phát triển `web/` hiện có thành Admin. Bản demo định tuyến `/shop/` và `/admin/` qua gateway, với API theo tiền tố `/api/user/` và `/api/admin/`. File triển khai commerce dự kiến là `compose.commerce.yml`. Các lệnh triển khai và vận hành được bổ sung vào README khi từng mốc hoàn thành.

## 2. Kiến trúc và quyền sở hữu dữ liệu

```mermaid
flowchart LR
    U["Site User"] --> G["API Gateway"]
    A["Site Admin"] --> G
    G --> C["Catalog Service"]
    G --> V["Customer Service"]
    G --> O["Order Service"]
    G --> X["Analytics API"]
    C --> RC[("Redis cache danh mục")]
    O --> RL[("Redis khóa checkout")]
    O -->|"Kiểm tra khách hàng"| V
    O -->|"Giữ tồn kho và chốt giá"| C
    O -->|"Yêu cầu giao dịch"| P["Payment Service"]
    P -->|"Kết quả thanh toán"| K["Kafka"]
    K -->|"Cập nhật đơn"| O
    O -->|"Sự kiện đơn hàng"| K
    K --> W["Analytics Worker"]
    H[("Dữ liệu lịch sử Olist")] --> S["PySpark theo lô"]
    W --> S
    S --> M[("MongoDB phân tích")]
    W -->|"Chấm điểm lúc đặt"| X
    X --> M
```

| Thành phần | Dữ liệu sở hữu và giao diện |
|---|---|
| **Catalog Service** | MongoDB `commerce_catalog`. Danh mục, sản phẩm, người bán, SKU theo người bán, giá, tồn kho, lượt giữ hàng và nhật ký điều chỉnh tồn. Bản chiếu `catalog_listings` phục vụ phân trang. Redis cache lưu tạm các trang phổ biến. |
| **Customer Service** | MongoDB `commerce_customers`. Hồ sơ, địa chỉ, trạng thái khách hàng, tài khoản và phiên đăng nhập. Quản trị viên có thể khóa hoặc kích hoạt lại khách. |
| **Order Service** | MongoDB `commerce_orders`. Giỏ theo khách, báo giá có hạn, đơn hàng, trạng thái, bản chụp giá và địa chỉ giao tại lúc đặt, lịch sử thao tác và đánh giá. Điều phối checkout, giữ tồn và hủy đơn. Redis khóa giảm tranh chấp ở bước tạo đơn. |
| **Payment Service** | MongoDB `commerce_payments`. Giao dịch thanh toán mô phỏng, trạng thái thanh toán, hoàn tiền và khóa chống ghi trùng. |
| **Analytics Worker và Analytics API** | Dữ liệu lịch sử tiếp tục ở MongoDB `olist`. Sự kiện, bản chiếu đơn demo, điểm rủi ro và KPI demo được ghi vào `olist_commerce_analytics`. Tái sử dụng `api/`, `02_spark/`, `03_r_analysis/` và mô hình phục vụ trong `04_ml/`. |
| **Gateway và xác thực** | Gateway phục vụ trang chung `/login` và chuyển yêu cầu xác thực đến Customer Service. Customer Service xác thực email, mật khẩu và quản lý phiên. Các API kiểm tra vai trò và quyền tài nguyên ở phía dịch vụ. |

Các service nghiệp vụ dùng thông tin truy cập MongoDB riêng và làm việc với dữ liệu của service khác qua API hoặc sự kiện. Môi trường demo có thể dùng một replica set commerce cho các database nghiệp vụ. Tác vụ ghi trạng thái cùng outbox và giữ nhiều SKU sử dụng giao dịch trong database của service sở hữu chúng. Kafka chuyển sự kiện giữa các service và cấp dữ liệu cho phân tích. Redis hiện có phục vụ cache của Analytics API. Cấu hình commerce có hai Redis instance cho cache danh mục và khóa checkout, với giới hạn bộ nhớ và chính sách đẩy key riêng.

### 2.1. Tiêu chí triển khai microservice

| Tiêu chí | Yêu cầu triển khai |
|---|---|
| **Build và triển khai độc lập** | Catalog, Customer, Order, Payment, Analytics API và Analytics Worker là các đơn vị triển khai riêng. Mỗi đơn vị có Dockerfile, khai báo phụ thuộc, cấu hình và phiên bản image riêng. Pipeline phát hành cho phép build, kiểm thử và cập nhật một đơn vị từ cùng repo. Ví dụ, khi cập nhật Catalog, container của các service còn lại giữ nguyên phiên bản. |
| **Sở hữu dữ liệu** | Mỗi service nghiệp vụ chỉ được cấp quyền đọc và ghi database của mình. Giao dịch, chỉ mục và thay đổi schema do service sở hữu thực hiện. Analytics nhận dữ liệu nghiệp vụ qua Kafka. Chia sẻ MongoDB vật lý trong môi trường demo tạo một điểm sự cố hạ tầng chung. |
| **Hợp đồng giao tiếp** | Lưu OpenAPI của từng API và JSON Schema của từng sự kiện trong `contracts/`. Các service tiêu thụ hợp đồng qua HTTP hoặc Kafka và giữ logic nghiệp vụ trong đơn vị sở hữu. Thêm trường tương thích trước, duy trì phiên bản cũ trong lúc chuyển consumer khi có thay đổi phá vỡ tương thích. Kiểm thử hợp đồng giữa phiên bản đang triển khai và phiên bản mới trước khi phát hành. |
| **Cô lập lỗi** | Mỗi service kiểm tra tiến trình và điều kiện sẵn sàng của các tài nguyên trực tiếp mà nó cần. Các cuộc gọi HTTP nội bộ có timeout và chỉ thử lại với thao tác an toàn khi lặp. Catalog tiếp tục phục vụ danh mục khi Payment dừng. Order giữ trạng thái chờ để đối soát và tiếp tục xử lý sau khi Payment hoạt động trở lại. |
| **Quan sát và khôi phục** | Ghi phiên bản image, `correlation_id`, trạng thái giao dịch, thời gian gọi phụ thuộc và độ trễ consumer. Runbook nêu cách khôi phục riêng từng service về image trước đó. Thay đổi schema theo từng bước để phiên bản cũ và mới có thể cùng đọc dữ liệu trong thời gian cập nhật. |

## 3. Quy tắc nghiệp vụ dùng xuyên suốt

### 3.1. Dữ liệu Olist và dữ liệu demo

- Seed sản phẩm, danh mục, người bán và các cặp `product_id + seller_id` từ Olist. Tạo khóa SKU ổn định và chạy seed theo cơ chế upsert.
- Dùng trung vị giá lịch sử của từng SKU làm giá khởi tạo. Lưu tiền theo số nguyên cent BRL. Tạo tên hiển thị, ảnh mặc định và tồn kho demo có quy tắc. Tạo tài khoản User và Admin demo bằng thông tin riêng của môi trường.
- Seed giữ giá trị đã được Admin chỉnh về giá và tồn kho. Chế độ khởi tạo lại toàn bộ dữ liệu demo cần tách thành thao tác có chủ đích. Trước khi bàn giao, kiểm tra chạy seed hai lần cho cùng số SKU và giữ được các chỉnh sửa đã thực hiện.
- Phân biệt nguồn `olist_history` và `commerce_demo`. Đơn hàng trong Olist được xem qua phần phân tích lịch sử. Đơn mới mở được trong màn hình quản trị nghiệp vụ và có thể đi vào dashboard sau khi tổng hợp.

### 3.2. Tồn kho, checkout và thanh toán

1. User chọn SKU và số lượng. API trả tổng hàng, phí giao mô phỏng, tổng tiền, địa chỉ giao, ngày giao dự kiến và mã báo giá có hạn.
2. Checkout nhận `quote_id`, lựa chọn thanh toán mô phỏng và `Idempotency-Key`. Order Service tra lần đặt trước, kiểm tra khách và báo giá, rồi lấy khóa Redis theo khách và báo giá trước khi tạo đơn. Yêu cầu hợp lệ trả `202` kèm mã đơn và trạng thái. Cùng khách và cùng báo giá chỉ tạo một đơn. Yêu cầu lặp cùng nội dung trả lại đơn cũ. Dùng lại khóa hoặc báo giá với nội dung khác, hoặc tạo mới từ báo giá hết hạn, trả `409`. Cơ chế fallback và xử lý khóa bận nằm ở mục 6.3.
3. Order Service tạo đơn `PENDING_RESERVATION` và ghi `OrderCreated` vào outbox. Catalog Service xác nhận giá và giữ toàn bộ SKU trong một giao dịch. Thiếu hàng hoặc giá đổi thì kết thúc đơn với lý do để User tạo báo giá mới. Mỗi đơn chỉ có một lượt giữ tồn hợp lệ.
4. Sau khi giữ tồn, đơn chuyển `PENDING_PAYMENT`. Payment Service ghi kết quả theo khóa giao dịch ổn định. Khi thanh toán thành công và Catalog xác nhận tiêu thụ lượt giữ, Order Service chuyển đơn sang `CONFIRMED`. Khi thanh toán thất bại, hệ thống giải phóng lượt giữ rồi ghi `PAYMENT_FAILED`.
5. Nếu phản hồi thanh toán bị gián đoạn, Worker truy vấn lại trạng thái giao dịch theo mã đơn. Lượt giữ chỉ được giải phóng sau khi xác nhận thất bại hoặc hủy. Mỗi yêu cầu giữ, tiêu thụ và giải phóng tồn hỗ trợ gửi lại an toàn.
6. Admin chuyển đơn từ `CONFIRMED` sang `SHIPPED`, rồi `DELIVERED`. Yêu cầu hủy khi đơn còn `CONFIRMED` đưa đơn vào `CANCELLATION_PENDING`. Khi hoàn tiền mô phỏng và hoàn tồn hoàn tất, đơn chuyển `CANCELLED`. Chuyển trạng thái dùng kiểm tra phiên bản để xử lý hai yêu cầu đến cùng lúc.
7. User đánh giá từ 1 đến 5 sao sau khi đơn được giao. Một đơn có tối đa một đánh giá. Gửi lại cùng nội dung trả về đánh giá đã lưu, gửi nội dung khác sau khi đã ghi trả `409`. Đơn và màn hình chi tiết sử dụng tên, giá và thông tin giao hàng đã lưu khi đặt.

```mermaid
stateDiagram-v2
    [*] --> PENDING_RESERVATION
    PENDING_RESERVATION --> PENDING_PAYMENT: Giữ tồn thành công
    PENDING_RESERVATION --> CANCELLED: Hết hàng hoặc giá thay đổi
    PENDING_PAYMENT --> CONFIRMED: Thanh toán và ghi nhận tồn thành công
    PENDING_PAYMENT --> PAYMENT_FAILED: Thanh toán thất bại và đã giải phóng tồn
    CONFIRMED --> SHIPPED: Admin xác nhận bàn giao
    SHIPPED --> DELIVERED: Admin xác nhận giao thành công
    CONFIRMED --> CANCELLATION_PENDING: Yêu cầu hủy hợp lệ
    CANCELLATION_PENDING --> CANCELLED: Đã hoàn tiền và hoàn tồn
```

Tồn khả dụng bằng tồn thực tế trừ lượng đang giữ. Điều chỉnh tồn từ Admin cần giữ cho tồn khả dụng không âm và ghi người thực hiện, thời điểm, số lượng và lý do. Sản phẩm ẩn khỏi cửa hàng vẫn hiện trong đơn cũ. Khách bị khóa giữ được lịch sử tài khoản và đơn cũ, đồng thời checkout mới bị từ chối. Admin chỉ cập nhật trạng thái đơn qua thao tác nghiệp vụ tương ứng.

### 3.3. Giao diện nội bộ của luồng mua hàng

| Dịch vụ nhận | API dự kiến | Quy ước |
|---|---|---|
| Customer | `GET /internal/customers/{id}/status` | Order kiểm tra trạng thái khách trước khi tạo đơn. |
| Catalog | `POST /internal/reservations`, `POST /internal/reservations/{order_id}/consume`, `POST /internal/reservations/{order_id}/release`, `POST /internal/reservations/{order_id}/restore` | Order gửi SKU, số lượng và phiên bản giá. Catalog thực hiện từng thao tác một lần theo mã đơn, trả trạng thái lượt giữ khi gửi lại. |
| Payment | `PUT /internal/payments/{order_id}`, `GET /internal/payments/{order_id}`, `POST /internal/payments/{order_id}/refund` | Tạo giao dịch theo tổng tiền đã chốt. Order đọc trạng thái để đối soát và yêu cầu hoàn khi đơn đủ điều kiện. |

Các API nội bộ chỉ dành cho service gọi đã được định danh. Order lưu bước nghiệp vụ đang chờ để Worker có thể tiếp tục sau khi khởi động lại. Khi một bước thay đổi dữ liệu của service khác, Worker gửi lại với cùng khóa nghiệp vụ và chỉ đánh dấu hoàn tất sau khi nhận xác nhận.

### 3.4. Sự kiện và đồng bộ dữ liệu

| Topic | Sự kiện | Bên phát và bên nhận |
|---|---|---|
| `commerce.orders.v1` | `OrderCreated`, `OrderPlaced`, `OrderConfirmed`, `OrderPaymentFailed`, `OrderShipped`, `OrderDelivered`, `OrderCancelled`, `ReviewSubmitted` | Order Service phát. Analytics Worker nhận. `OrderPlaced` được ghi sau khi giữ tồn thành công và là tín hiệu chấm điểm rủi ro. |
| `commerce.payments.v1` | `PaymentSucceeded`, `PaymentFailed`, `PaymentRefunded` | Payment Service phát. Order Service nhận. |
| `commerce.catalog.v1` | `CatalogChanged` | Catalog phát và tiến trình đồng bộ cache của Catalog nhận. Dùng catalog làm khóa và gửi `catalog_revision` trong payload. |

- Sự kiện đơn và thanh toán dùng `order_id` làm khóa Kafka. Envelope chung gồm `event_id`, `event_type`, `schema_version`, `aggregate_version`, `occurred_at`, `correlation_id` và payload nghiệp vụ. Sự kiện theo đơn bổ sung `order_id`. Payload phân tích giới hạn ở trạng thái, mốc thời gian và đặc trưng cần thiết như bang, phí và số lượng.
- Publisher gửi từ outbox và đánh dấu sau khi broker xác nhận. Consumer chống ghi trùng theo `event_id` và ghi nhận sự kiện cùng kết quả xử lý trước khi xác nhận offset. Rule chuyển trạng thái và phiên bản aggregate xử lý sự kiện đến trễ hoặc nhận lặp.
- Đơn lỗi tạm thời được thử lại. Sự kiện không đọc được đưa vào topic lỗi để kiểm tra và phát lại có kiểm soát. Khi dựng lại bản chiếu, dùng tập đích và sổ xử lý sự kiện riêng rồi đối chiếu số đơn và KPI trước khi thay bản đang phục vụ.
- Các API danh sách hỗ trợ phân trang, lọc, trạng thái rỗng, đang tải và lỗi. User kiểm tra quyền sở hữu đơn và địa chỉ theo danh tính từ token. Admin dùng tài khoản có vai trò `ADMIN`. Các thao tác ghi giá, tồn, khách hàng và đơn đều có nhật ký.

## 4. Công việc theo từng tuần

### Tuần 1 — Nền tảng, tài khoản và catalog

**Mục tiêu** — Mở được hai site qua gateway và xem danh mục Olist đã seed.

- [x] Tạo cấu hình Compose commerce, MongoDB replica set cho các service ghi dữ liệu, Kafka và cấu hình đăng nhập nội bộ. Chuẩn bị biến môi trường mẫu, kiểm tra readiness của từng service và tuyến gateway cho User, Admin.
- [x] Tạo khung Catalog, Customer, Order và Payment Service. Khai báo Dockerfile, phụ thuộc, cấu hình, database, tài khoản truy cập và chỉ mục riêng của từng service. Tạo thư mục hợp đồng và quy ước OpenAPI, lỗi nghiệp vụ và mã tương quan request.
- [x] Tạo script seed lặp lại được cho danh mục, sản phẩm, người bán, SKU và tồn demo. Xuất số dòng đầu vào, số SKU hợp lệ và mã sản phẩm thiếu liên kết.
- [x] Tạo `catalog_listings`, chỉ mục và API cursor theo mục 6.2. Tích hợp Redis cache-aside cho trang danh mục đầu tiên và chi tiết sản phẩm. Kiểm tra TTL và luồng đọc MongoDB khi cache ngừng hoạt động.
- [x] Làm site User với trang danh sách, tìm kiếm theo tên, lọc danh mục hoặc người bán, chi tiết sản phẩm và lựa chọn SKU. Thêm đăng nhập bằng email và mật khẩu tại `/login`, đăng xuất, hồ sơ và sổ địa chỉ.
- [x] Làm site Admin với khung trang điều hướng và màn hình danh sách sản phẩm, khách hàng. Áp dụng kiểm tra vai trò ở giao diện và API.
- [x] Hoàn thành hợp đồng API đọc catalog và quản lý hồ sơ. Chuẩn bị dữ liệu smoke test có một SKU còn 1 sản phẩm, một khách hoạt động và một Admin.

| API dự kiến | Phạm vi |
|---|---|
| `GET /api/user/catalog/products`, `GET /api/user/catalog/products/{product_id}` | Tìm, lọc và xem các lựa chọn của từng người bán. |
| `GET/PATCH /api/user/me`, `GET/POST /api/user/me/addresses`, `PATCH/DELETE /api/user/me/addresses/{id}` | Hồ sơ và địa chỉ của khách đang đăng nhập. |
| `GET /api/admin/products`, `GET /api/admin/customers` | Danh sách quản trị có phân trang. |

**Nghiệm thu** — Mở được cả hai site. User tìm, phân trang và mở chi tiết một sản phẩm seed từ Olist. Hai lượt đọc cùng một trang phổ biến cho kết quả tương đương khi cache miss và cache hit. Seed lần hai giữ nguyên các SKU. Khách thường gọi API quản trị nhận `403`. Build và tạo lại Catalog riêng, rồi kiểm tra các container nghiệp vụ còn lại giữ nguyên.

**Kết quả triển khai** — Gateway commerce có hai site ở cổng 8088. Seed 34.448 SKU và chạy lại thêm 0 SKU. Đã kiểm tra đăng nhập User/Admin trên Chrome, API quản trị trả 403 với User, TTL và fallback Redis, truy vấn phân trang dùng IXSCAN và việc tạo lại Catalog riêng. Xem [cách chạy và kiểm thử](../README.md#commerce).

### Tuần 2 — Mua hàng và quản trị sản phẩm, khách hàng

**Mục tiêu** — User đặt được đơn và Admin quản lý được danh mục, tồn kho, khách hàng.

- [ ] Hoàn thành trang giỏ hàng với thêm SKU, đổi số lượng, xóa dòng và hiển thị tổng tiền. Tạo báo giá lúc checkout theo SKU, số lượng và địa chỉ hợp lệ.
- [ ] Thực hiện tạo đơn, ghi bản chụp giá và địa chỉ, giữ hàng đồng thời cho nhiều SKU, thanh toán mô phỏng và phát kết quả từ outbox. Hiển thị đơn chờ xử lý, đã xác nhận hoặc lỗi thanh toán cho User.
- [ ] Tích hợp Redis lease và hai ràng buộc duy nhất trong MongoDB cho checkout. Bổ sung keyset cho danh sách đơn và khách hàng. Nối sự kiện thay đổi catalog với invalidation cache sau khi cập nhật giá hoặc trạng thái sản phẩm.
- [ ] Hoàn thành Admin sản phẩm với tạo, sửa, ẩn, thêm SKU, chỉnh giá và điều chỉnh tồn có lý do. Giữ lại lịch sử đơn theo bản chụp giá.
- [ ] Hoàn thành Admin khách hàng với tìm theo hồ sơ, xem chi tiết, khóa và kích hoạt lại. Màn hình chi tiết liên kết tới đơn theo khách qua Order Service.
- [ ] Thêm Admin danh sách đơn và chi tiết ban đầu. Hiển thị trạng thái, SKU, thanh toán, thời điểm tạo và các mốc đã ghi nhận.
- [ ] Viết kiểm thử checkout gửi lại, hai khách tranh SKU cuối, đổi giá sau khi tạo báo giá, khách bị khóa và thanh toán thất bại.

| API dự kiến | Phạm vi |
|---|---|
| `GET /api/user/cart`, `PUT/DELETE /api/user/cart/items/{sku}` | Xem giỏ, đặt số lượng và xóa SKU. |
| `POST /api/user/checkout/quote`, `POST /api/user/orders` | Báo giá và đặt hàng với khóa chống tạo trùng. |
| `GET /api/user/orders`, `GET /api/user/orders/{id}` | Danh sách và chi tiết đơn thuộc khách hiện tại. |
| `POST /api/admin/products`, `GET/PATCH /api/admin/products/{id}`, `POST /api/admin/products/{id}/offers` | Tạo, sửa, ẩn sản phẩm và thêm lựa chọn bán. |
| `PATCH /api/admin/offers/{sku}`, `POST /api/admin/offers/{sku}/inventory-adjustments` | Cập nhật giá, trạng thái SKU và tồn kho. |
| `GET /api/admin/customers/{id}`, `PATCH /api/admin/customers/{id}/status` | Xem hồ sơ quản trị, khóa hoặc kích hoạt khách. |
| `GET /api/admin/orders`, `GET /api/admin/orders/{id}` | Lọc đơn theo trạng thái, khách và thời gian, rồi xem chi tiết. |

**Nghiệm thu** — Đặt đơn từ catalog và thấy đơn trên cả hai site. Gửi lại checkout cho cùng mã đơn. Hai request cạnh tranh chỉ giữ được tối đa một đơn với SKU còn 1 hàng. Thanh toán thất bại giải phóng tồn. Admin sửa giá và thấy giá mới ở cửa hàng, trong khi đơn đã đặt hiển thị giá đã chốt.

### Tuần 3 — Giao hàng, hủy đơn và phục hồi khi lỗi

**Mục tiêu** — Hoàn thành vòng đời đơn hàng và xác minh xử lý lặp qua Kafka.

- [ ] Hoàn thành Admin thao tác bàn giao, xác nhận giao thành công và hủy đơn. Dùng các nút nghiệp vụ theo trạng thái, ghi người thao tác và lịch sử thời gian.
- [ ] Hoàn thành User xem timeline, yêu cầu hủy đơn đủ điều kiện và gửi đánh giá sau giao. Hiển thị tiến trình hoàn tiền khi đơn đang hủy.
- [ ] Hoàn thành hoàn tiền mô phỏng và hoàn tồn theo mã đơn. Xử lý yêu cầu hủy và gửi hàng đến đồng thời bằng cập nhật có điều kiện trên phiên bản đơn.
- [ ] Hoàn thành publisher outbox và consumer với kiểm tra phiên bản schema, lưu sự kiện đã xử lý, thử lại và chuyển sự kiện lỗi vào topic lỗi. Tạo lệnh phát lại phạm vi sự kiện theo mã đơn để hỗ trợ demo.
- [ ] Liên kết log bằng `correlation_id`. Cấu hình timeout và thử lại cho các cuộc gọi nội bộ. Chuẩn bị kịch bản dừng Payment hoặc consumer và xác minh trạng thái chờ cùng khả năng xử lý tiếp qua màn hình Admin.
- [ ] Chạy hai replica Order để kiểm thử checkout khi khóa bận, khóa hết hạn, Redis bị ngắt và request cũ trả kết quả muộn. Đối chiếu đơn, thanh toán và số tồn trong MongoDB sau từng tình huống.

| API dự kiến | Phạm vi |
|---|---|
| `POST /api/user/orders/{id}/cancel`, `PUT /api/user/orders/{id}/review` | Hủy đơn đủ điều kiện và ghi đánh giá sau giao. |
| `POST /api/admin/orders/{id}/ship`, `POST /api/admin/orders/{id}/deliver`, `POST /api/admin/orders/{id}/cancel` | Điều phối giao và hủy đơn, kèm kiểm tra trạng thái. |

**Nghiệm thu** — User thấy tiến trình đặt, giao và đánh giá. Hủy đơn hợp lệ tạo đúng một hoàn tiền và một lần hoàn tồn. Tắt rồi bật lại consumer vẫn xử lý sự kiện đang chờ. Gửi cùng sự kiện hai lần giữ nguyên trạng thái và số tiền.

**Phạm vi đã triển khai cho V6** — Checkout, Payment sandbox, xuất hàng, xác nhận giao, hủy và hoàn tiền từ Admin hoạt động qua gateway. Shop gửi đánh giá qua `POST /api/user/orders/{order_id}/reviews`. Order lấy quyền mua hiện hành từ Customer khi xác thực phiên và tra địa chỉ qua `/internal/customers/{customer_id}/addresses/{address_id}`. Lượt kiểm thử dừng Payment xác nhận worker giữ tồn và đối soát sau khi Payment hoạt động trở lại. Tự hủy từ Shop, thao tác ghi catalog/khách hàng từ Admin và chuyển tiếp Kafka vẫn thuộc các hạng mục tiếp theo. Xem [checkout sandbox V6](../README.md#checkout-sandbox-v6).

### Tuần 4 — PySpark, dashboard Admin và dự báo rủi ro

**Mục tiêu** — Đơn mới đi từ giao dịch qua pipeline Spark đến dashboard, với điểm rủi ro tại thời điểm đặt.

- [ ] Xây bản chiếu đơn demo từ sự kiện Kafka, với khóa theo nguồn và mã đơn. Ghi `last_processed_event_version` và mốc xử lý để theo dõi độ trễ, chạy lại và đối soát.
- [ ] Tạo adapter đưa bản chiếu đơn demo về các trường cần cho PySpark. Tách đầu ra theo nguồn dữ liệu. Dùng lại logic làm sạch, tạo đặc trưng, Spark SQL và thống kê R hiện có. Với đơn chưa giao, hiển thị số liệu đơn mới từ bản chiếu trạng thái. Dùng các đơn đã giao đủ mốc thời gian để tính tỷ lệ giao trễ.
- [ ] Làm batch tổng hợp có mốc dữ liệu đầu vào, chỉ công bố kết quả khi chạy thành công và lưu thời gian cập nhật cuối. Chạy lại cùng dữ liệu để kiểm tra số đơn, tử số, mẫu số và tỷ lệ theo từng bang.
- [ ] Tạo bộ đặc trưng từ bản chụp đơn lúc giữ hàng thành công. Gồm số mặt hàng, số người bán, giá, phí, bang, khoảng cách, ngày giao dự kiến, danh mục và phương thức thanh toán. Chấm điểm qua mô hình Scenario A và lưu `order_id`, `model_id`, phiên bản đặc trưng, điểm đã hiệu chỉnh, ngưỡng và thời điểm chấm. Dùng đầu ra đã hiệu chỉnh của API để lưu điểm.
- [ ] Chấm điểm theo luồng bất đồng bộ. Nếu bộ đặc trưng thiếu trường quan trọng hoặc mô hình tạm thời chưa sẵn sàng, lưu trạng thái tương ứng và hiển thị trong Admin. Luồng mua hàng hoàn tất theo kết quả tồn kho và thanh toán.
- [ ] Làm màn hình Admin cảnh báo rủi ro với bộ lọc ngưỡng, trạng thái và nguồn. Trang chi tiết đơn hiển thị điểm, phiên bản mô hình và giải thích SHAP khi có. Cảnh báo đưa đơn vào danh sách theo dõi của Admin.
- [ ] Mở rộng dashboard Admin để lọc lịch sử Olist và demo. Hiển thị tỷ lệ giao trễ theo bang, thời điểm cập nhật và trạng thái batch.
- [ ] Chuẩn hóa cấu hình datastore và phiên bản bundle dự báo. Thử profile MongoDB analytics độc lập nếu đủ tài nguyên. Đo ảnh hưởng của Spark và chấm điểm đến độ trễ checkout để quyết định có tách instance trong lần triển khai tiếp theo.

| API dự kiến | Phạm vi |
|---|---|
| `GET /api/admin/analytics/overview`, `GET /api/admin/analytics/late-by-state` | Đọc KPI và bảng kết quả theo nguồn. |
| `GET /api/admin/risk/alerts`, `GET /api/admin/orders/{id}/risk` | Danh sách cảnh báo và kết quả chấm điểm một đơn. |

**Nghiệm thu** — Mở Admin xem điểm rủi ro và phiên bản mô hình của đơn mới. Giao đơn, chạy batch và kiểm tra đúng bang, số đơn đủ dữ liệu và tỷ lệ trên dashboard. Chạy lại batch hoặc phát lại sự kiện cho cùng kết quả. Khi mô hình gặp lỗi tạm thời, User vẫn hoàn tất checkout và Admin thấy trạng thái chấm điểm.

### Tuần 5 — Kiểm thử, benchmark và bàn giao

**Mục tiêu** — Chạy được hệ thống từ bản clone mới, demo trọn luồng và lưu bằng chứng đánh giá.

- [ ] Viết runbook với thứ tự chuẩn bị dữ liệu, tạo biến môi trường, khởi động, seed, tạo tài khoản demo, chạy Spark và R, nạp mô hình và dừng hệ thống. Ghi rõ tệp nào tải riêng và tệp nào sinh từ lệnh. Chạy bước tạo dự báo kiểm thử trước khi chạy R DeLong.
- [ ] Chạy kiểm thử API, kiểm thử hợp đồng qua OpenAPI và JSON Schema, kiểm thử quyền truy cập database theo service, kiểm thử MongoDB/Kafka và luồng đầu cuối trên hai site. Kiểm thử cả dữ liệu lịch sử lẫn dữ liệu demo.
- [ ] Đo p50/p95 của API danh sách, checkout và tỷ lệ lỗi dưới tải demo. Đo thời gian từ khi phát sự kiện đến lúc có thể đọc bản chiếu, và thời gian từ batch hoàn tất đến khi KPI xuất hiện trên Admin.
- [ ] Chạy benchmark Spark theo quy mô 1× và 10×. Ghi cấu hình máy, kích thước dữ liệu, thời gian và số dòng mỗi giây. Đối chiếu chỉ số theo từng khóa bang–tháng giữa các engine. Nếu có hai VM dành cho worker, chạy thêm cùng job với 1 và 2 worker, ghi rõ cấu hình và cách cân bằng tài nguyên.
- [ ] Đo API catalog khi tắt cache, cache lạnh và cache nóng. Đối chiếu keyset với offset trên cùng tập dữ liệu và bộ lọc. Lưu execution plan cho các truy vấn phân trang chính.
- [ ] Chuẩn bị runbook nhiều VM theo mục 9. Nếu có hạ tầng AWS hoặc VPS, xác minh hai worker trên hai VM riêng. Thử Neo4j theo mục 8 sau khi hoàn tất phần mua hàng, cache và benchmark chính.
- [ ] Chuẩn bị tài liệu kiến trúc, hợp đồng API, bảng trạng thái đơn, kết quả kiểm thử và benchmark. Cập nhật báo cáo với số liệu đối chứng có nguồn và ghi rõ khác biệt giữa các thiết lập đánh giá.
- [ ] Thực hiện buổi demo từ bản clone mới. Kiểm tra Docker Compose, lần chạy Spark batch, đầu ra R, hai site và khả năng phục hồi khi phát lại sự kiện.

**Nghiệm thu** — Người khác có thể làm theo runbook để mở cả hai site, đặt một đơn, cập nhật giao hàng, xem cảnh báo và đối soát KPI theo bang. Kết quả benchmark và kiểm thử được đính kèm báo cáo. Các bước cài đặt được xác nhận trên môi trường mới trước khi nộp.

## 5. Ma trận kiểm thử cuối kỳ

| Mã | Kịch bản | Kết quả mong đợi | Tuần |
|---|---|---|---|
| T01 | Seed hai lần và truy vấn theo danh mục hoặc người bán | Cùng tập SKU, giữ được điều chỉnh của Admin. | 1–2 |
| T02 | User mở API Admin hoặc thử đọc đơn của khách khác | API từ chối theo vai trò hoặc theo chủ sở hữu tài nguyên. | 1–2 |
| T03 | Checkout gửi lại với cùng khóa | Cùng đơn hàng và giao dịch. Cùng khóa với nội dung khác trả `409`. | 2 |
| T04 | Hai khách đặt cùng SKU còn 1 hàng | Chỉ một đơn giữ tồn thành công và tồn khả dụng luôn từ 0 trở lên. | 2 |
| T05 | Khách bị khóa hoặc báo giá hết hạn | Trả lý do từ chối để khách xử lý, số tiền và tồn giữ đúng. | 2 |
| T06 | Thanh toán thất bại hoặc mất phản hồi | Đơn đối soát được. Lượt giữ được giải phóng khi xác nhận thất bại. | 2–3 |
| T07 | Hủy và gửi hàng cùng lúc | Một chuyển trạng thái hợp lệ thắng. Hoàn tiền và hoàn tồn tối đa một lần. | 3 |
| T08 | Gửi lại sự kiện và khởi động lại consumer | Đơn, thanh toán, bản chiếu và số liệu giữ đúng, sự kiện chờ được xử lý. | 3–4 |
| T09 | Chấm điểm một đơn lúc đặt | Admin thấy điểm và phiên bản hoặc lý do chưa có điểm. Dữ liệu đầu vào có mốc tại thời điểm đặt. | 4 |
| T10 | Giao đơn, đánh giá và chạy Spark hai lần | User thấy đánh giá, Admin thấy đóng góp đúng của đơn trong KPI. Chạy lại cho cùng kết quả. | 3–4 |
| T11 | Khởi chạy từ một bản clone mới | Hai site, MongoDB, Kafka, Spark, kết quả R và mô hình được chuẩn bị theo runbook. | 5 |
| T12 | Triển khai riêng Catalog với phiên bản mới | Chỉ Catalog thay đổi phiên bản. User duyệt được sản phẩm sau cập nhật và các service còn lại giữ nguyên container. | 1, 5 |
| T13 | Dùng thông tin truy cập MongoDB của Order để đọc hoặc ghi vào database Catalog trong kiểm thử | MongoDB từ chối cả hai thao tác. Các thao tác giữ tồn hợp lệ qua Catalog API vẫn thành công. | 2, 5 |
| T14 | Tạm dừng Payment trong lúc một đơn đang chờ thanh toán | Trang catalog vẫn phục vụ. Đơn tiếp tục xử lý sau khi Payment hoạt động, với một giao dịch cho mã đơn. | 3 |
| T15 | Chạy hợp đồng của bên tiêu thụ đang triển khai với API và sự kiện của phiên bản kế tiếp | Các yêu cầu và sự kiện thuộc phiên bản hiện hành tiếp tục hoạt động trong thời gian cập nhật. | 5 |
| T16 | Đọc danh mục trước và sau khi cache hết TTL, Admin sửa giá hoặc Redis cache dừng | Cache được làm mới. Catalog vẫn đọc được từ MongoDB và checkout kiểm tra giá nguồn. | 1–2, 5 |
| T17 | Duyệt trang sâu với nhiều SKU trùng giá, đổi bộ lọc hoặc đổi phiên bản danh mục | Tập tĩnh được duyệt đủ và đúng thứ tự. Cursor sai bộ lọc bị từ chối. Cursor phiên bản cũ được yêu cầu bắt đầu lại. | 2, 5 |
| T18 | Tranh checkout từ hai replica Order, làm hết hạn khóa và mô phỏng Redis mất kết nối | Một báo giá tạo tối đa một đơn và một giao dịch. Client giữ khóa cũ không thể giải phóng khóa mới. Tồn không âm. | 2–3 |
| T19 | Cắt kết nối datastore analytics rồi phục hồi trong profile thử nghiệm | Checkout tiếp tục hoạt động. Sự kiện được xử lý lại và điểm rủi ro, KPI xuất hiện sau phục hồi. | 4 |
| T20 | Chạy thử truy vấn đồng mua trên Neo4j nếu bật profile đồ thị | Kết quả top-k khớp với đối chứng trên cùng dữ liệu, bộ lọc và cách xử lý điểm hòa. | 5 |
| T21 | Chạy cùng Spark job với 1 và 2 worker trên VM riêng khi có hạ tầng | Spark History ghi executor trên các máy tương ứng và kết quả theo nhóm khớp. Báo cáo lưu cấu hình, thời gian và thông lượng. | 5 |

## 6. Redis và cấu trúc phân trang

### 6.1. Cache-aside và TTL cho danh mục

Catalog Service đọc Redis trước. Khi miss, service chạy truy vấn keyset có chỉ mục trên MongoDB, lưu payload trả về với TTL rồi trả kết quả. Cache dành cho dữ liệu công khai. Giá và tồn dùng trong checkout được xác nhận qua Catalog Service từ dữ liệu nghiệp vụ MongoDB.

| Dữ liệu | Mẫu key | TTL khởi điểm |
|---|---|---|
| Cây danh mục | `catalog:v1:{rev}:categories` | 300 giây cộng ngẫu nhiên 0–30 giây |
| Chi tiết sản phẩm và các lựa chọn bán công khai | `catalog:v1:{rev}:product:{product_id}` | 90 giây cộng ngẫu nhiên 0–15 giây |
| Trang danh mục phổ biến | `catalog:v1:{rev}:page:{query_hash}:{position_hash}` | 45 giây cộng ngẫu nhiên 0–15 giây |

- Chuẩn hóa bộ lọc, sort, locale nếu hỗ trợ nhiều ngôn ngữ và kích thước trang trước khi băm. `position_hash` lấy từ vị trí đã giải mã trong cursor. Cache trang đầu và tối đa hai trang kế tiếp của truy vấn danh mục phổ biến. Tìm kiếm tự do và các trang sâu dùng MongoDB có chỉ mục. Payload cache gồm dữ liệu hiển thị và thông tin phân trang. Lượt chọn số lượng xác nhận tồn bằng dữ liệu nghiệp vụ.
- Mỗi thay đổi công khai của sản phẩm, giá, danh mục hoặc trạng thái hiển thị cập nhật bản chiếu, tăng `catalog_revision` trong MongoDB và ghi outbox `CatalogChanged` trong cùng giao dịch. Bộ xử lý đồng bộ so sánh và chỉ nâng revision Redis trong một thao tác nguyên tử. Khi key revision vắng, lấy revision từ MongoDB để khởi tạo, kể cả lúc xử lý sự kiện đến muộn. Khi điền cache từ MongoDB, đọc revision và các dòng của trang trong cùng snapshot để gắn cache key với đúng dữ liệu.
- Sau khi revision đổi, request mới dùng namespace mới và các key trước tự hết hạn. Key revision có TTL tái xác nhận ngắn, khởi điểm 15 giây. Khi key hết hạn hoặc bị đẩy khỏi cache, Catalog lấy revision từ MongoDB trước khi truy cập cache trang. Tác vụ đối soát cập nhật định kỳ từ MongoDB và sự kiện đến muộn không kéo dài TTL của revision cũ. UI Admin đọc MongoDB sau thao tác ghi. Các thay đổi tồn kho trong checkout được kiểm tra trực tiếp và giữ nguyên revision danh mục.
- Dùng jitter và gom request trùng key trong cùng instance để giảm tải khi nhiều trang hết hạn đồng thời. Khi Redis chậm hoặc mất kết nối, đặt timeout ngắn rồi đọc MongoDB. Redis cache có thể dùng chính sách `allkeys-lfu` với ngân sách bộ nhớ cấu hình riêng. Theo dõi hit/miss, eviction, tỷ lệ fallback, truy vấn MongoDB mỗi giây và p95 của API catalog.

[Redis cache-aside](https://redis.io/docs/latest/develop/use-cases/cache-aside/) · [Chính sách bộ nhớ Redis](https://redis.io/docs/latest/develop/reference/eviction/)

### 6.2. MongoDB và phân trang keyset

Dùng bản chiếu `catalog_listings` với **một document cho một SKU**. Danh sách có thể hiển thị cùng một sản phẩm do hai người bán khác nhau cung cấp. Trang chi tiết nhóm các lựa chọn bán theo `product_id`. Bản chiếu lưu `_id` là SKU ổn định, `product_id`, `seller_id`, `category_id`, `name`, `name_normalized`, thumbnail, `visible`, `price_minor` và `published_at`. API danh sách chỉ đọc các cột hiển thị trong một lần truy vấn.

| Collection và truy vấn | Chỉ mục ghép đề xuất |
|---|---|
| `catalog_listings` · mới nhất toàn catalog | `{published_at: -1, _id: -1}` |
| `catalog_listings` · mới nhất theo danh mục, người bán hoặc cả hai | Tiền tố lần lượt là `{category_id: 1}`, `{seller_id: 1}` hoặc `{category_id: 1, seller_id: 1}`, sau đó `{published_at: -1, _id: -1}` |
| `catalog_listings` · giá theo danh mục, có hoặc không lọc người bán | Tiền tố `{category_id: 1}` hoặc `{category_id: 1, seller_id: 1}`, sau đó `{price_minor: 1, _id: 1}`. Đảo cả hai chiều sắp xếp cho thứ tự giá giảm. |
| `catalog_listings` · tìm theo tiền tố tên hoặc xem các lựa chọn của một sản phẩm | `{name_normalized: 1, _id: 1}` cho tìm tên có sort tương ứng. `{product_id: 1, price_minor: 1, _id: 1}` cho lựa chọn bán. |
| `orders` · lịch sử của User hoặc danh sách Admin | `{customer_id: 1, created_at: -1, _id: -1}` cho lịch sử. `{created_at: -1, _id: -1}` và `{status: 1, created_at: -1, _id: -1}` cho Admin. |
| `customers` · danh sách Admin | `{created_at: -1, _id: -1}` cho danh sách. Dùng `{status: 1, created_at: -1, _id: -1}` khi lọc trạng thái. |

Chỉ mục trên `catalog_listings` là partial index cho `visible: true`. Endpoint danh mục bổ sung điều kiện này ở mỗi truy vấn. Giao diện sắp xếp theo giá hiển thị trong từng danh mục. Tìm kiếm theo tên dùng tiền tố trên giá trị đã chuẩn hóa và sắp xếp theo tên. Tạo chỉ mục theo các tổ hợp bộ lọc và thứ tự thực tế mà UI gửi, sau đó dùng `explain("executionStats")` để kiểm tra truy vấn phục vụ các tổ hợp đó. Màn hình Admin sửa sản phẩm đọc collection nghiệp vụ. [Partial index](https://www.mongodb.com/docs/manual/core/index-partial/) · [Sắp xếp bằng chỉ mục MongoDB](https://www.mongodb.com/docs/manual/tutorial/sort-results-with-indexes/)

- API trả `items`, `next_cursor` và `has_more`. Dùng `limit + 1`, kích thước mặc định 24, giới hạn 100. Cursor có chữ ký và chứa bộ lọc chuẩn hóa hoặc hash của bộ lọc, thứ tự, cặp giá trị cuối, phiên bản danh mục và độ sâu trang.
- Ví dụ với giá tăng, trang sau lọc `price_minor > last_price` hoặc `price_minor = last_price AND _id > last_sku`. Cả hai nhánh dùng cùng bộ lọc ban đầu, rồi sắp xếp theo `price_minor, _id`. Các SKU trùng giá được phân biệt bằng `_id`. User và Admin dùng cùng nguyên tắc qua cặp `created_at, _id` trên danh sách đơn và khách hàng.
- Cursor sai bộ lọc, chữ ký hoặc thứ tự trả `400`. Nếu revision của danh mục đã đổi, trả `409 CATALOG_CHANGED` và UI tải lại trang đầu. Danh sách đơn và khách hàng dùng khóa thời gian tạo cố định. Các trang trước được mở lại từ cursor mà UI đã lưu.
- Với các query chính, lưu `nReturned`, `totalKeysExamined`, `totalDocsExamined`, stage sắp xếp và thời gian thực thi trên trang đầu lẫn trang sâu. Dùng truy vấn offset làm đối chứng. Benchmark 1× và 10× cần tạo khóa bản ghi khác nhau và giữ phân phối bộ lọc có ý nghĩa. [Range query và phân trang MongoDB](https://www.mongodb.com/docs/manual/reference/method/cursor.skip/)

### 6.3. Khóa Redis trong checkout

Order Service dùng Redis riêng với `maxmemory-policy noeviction`. Khóa dùng chung giữa các replica Order cho bước ngắn **tạo đơn và ghi outbox**. Catalog vẫn dùng giao dịch MongoDB để giữ tồn theo SKU, và hoạt động thanh toán tiếp tục qua Worker dựa trên trạng thái đã ghi.

1. Tìm đơn theo khách và `Idempotency-Key` hoặc `quote_id` trước khi chạy luồng tạo mới. Khóa Redis có dạng `lock:checkout:v1:{customer_id}:{quote_id}`. Dùng `SET key token NX PX 8000` với token ngẫu nhiên riêng cho lần giữ. **8 giây** là giá trị thử nghiệm cho đoạn tạo đơn, cần chỉnh theo thời gian p99. Lấy khóa sau khi xác thực và chuẩn bị báo giá. Truy vấn lại đơn sau khi đã giữ khóa.
2. Khi khóa bận, thử đọc lại đơn đã ghi. Nếu có, trả cùng đơn. Nếu lượt tạo đang diễn ra, trả `409 CHECKOUT_IN_PROGRESS` để UI thử lại bằng cùng khóa. Khi Redis quá hạn I/O hoặc mất kết nối, Order dùng đường ghi MongoDB có ràng buộc duy nhất và ghi log fallback.
3. Trong MongoDB, tạo hai unique index `{customer_id, idempotency_key}` và `{customer_id, quote_id}`. Ghi đơn và outbox trong cùng giao dịch. Khi gặp duplicate key hoặc kết quả commit chưa rõ, đọc lại bản ghi theo khóa nghiệp vụ, kiểm tra fingerprint của request rồi trả kết quả nhất quán.
4. Nhả khóa bằng Lua theo phép kiểm tra token và xóa nguyên tử. Nếu lease đã hết và client khác lấy được khóa, client cũ chỉ có thể hoàn tất qua các ràng buộc MongoDB và bước xử lý theo phiên bản. Mất khóa khi failover hoặc hết TTL vì vậy có thể làm tăng tranh chấp, còn việc chống trùng đơn, thanh toán và vượt tồn do hệ thống nghiệp vụ kiểm soát.

Đo số lần khóa bận, thời gian giữ, timeout, fallback và duplicate key được phục hồi. Kiểm thử hai replica Order cùng đặt một báo giá, một tiến trình dừng lâu hơn TTL và hai khách tranh SKU cuối. [Redis distributed locks và giải phóng theo token](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/) · [Redis noeviction](https://redis.io/docs/latest/develop/reference/eviction/)

## 7. Datastore thứ hai cho phân tích và dự báo

**Phương án triển khai thử** — Tách MongoDB analytics lên instance hoặc cụm riêng, cấp kết nối `ANALYTICS_MONGO_URI` cho Spark, Analytics Worker và Analytics API. Instance này lưu bản chiếu đơn, KPI, trạng thái chấm và `risk_scores`. MongoDB commerce phục vụ giao dịch của các service. Dữ liệu cần cho dự báo đi từ Order sang analytics qua sự kiện Kafka.

| Thành phần | Cách tách |
|---|---|
| **Bundle XGBoost và bộ hiệu chỉnh** | Đóng gói theo `model_id`, checksum và phiên bản đặc trưng. Dùng volume chỉ đọc trong demo hoặc object storage khi chạy nhiều VM. Khởi động tiến trình dự báo bằng phiên bản đã ghim và nạp bundle vào bộ nhớ. |
| **Tiến trình chấm điểm** | Worker xử lý bất đồng bộ sau `OrderPlaced`. Cấu hình API chấm điểm riêng khi cần tăng replica chấm điểm độc lập với API dashboard. Đơn vẫn theo luồng nghiệp vụ khi analytics hoặc kho bundle gián đoạn. |
| **Điểm và cảnh báo** | Lưu theo khóa duy nhất `{order_id, model_id, feature_version}`, với trạng thái, thời điểm chấm, điểm, ngưỡng và giải thích. Chỉ mục cảnh báo theo `data_source`, trạng thái, mức rủi ro và mã bản ghi. Admin đọc từ Analytics API. |

Đối chiếu p95 checkout khi chạy Spark và chấm nhiều đơn trong cấu hình dùng chung hạ tầng và cấu hình hai datastore. Đo thêm độ trễ cảnh báo, CPU, I/O và khả năng hồi phục sau khi ngắt datastore phân tích. Dùng kết quả để quyết định tách instance analytics cho đợt triển khai tiếp theo. Khả năng tăng thông lượng chấm điểm đến từ việc chạy thêm tiến trình dự báo. Datastore riêng giúp cô lập lưu trữ và I/O.

## 8. Thử nghiệm Neo4j cho truy vấn đồ thị

**Phạm vi thử nghiệm** — Dựng Neo4j Community một instance như kho đọc phụ cho tính năng gợi ý đồng mua hoặc khám phá quan hệ sản phẩm–người bán. Nguồn giao dịch đọc qua bản xuất Olist và các sự kiện đơn hàng. MongoDB sở hữu giao dịch, PySpark tổng hợp KPI.

- Định danh node `Order` theo mã đơn và nguồn, `OrderItem` theo mã đơn và dòng hàng, `Product` theo mã sản phẩm, `Seller` theo mã người bán và `Category` theo mã danh mục. Dùng quan hệ `CONTAINS`, `OF_PRODUCT`, `SOLD_BY` và `IN_CATEGORY`. Đặt ràng buộc duy nhất theo khóa node để import lặp lại được.
- Chạy thử truy vấn **top-k sản phẩm thường được mua cùng sản phẩm P**. Dùng cùng khoảng thời gian, trạng thái đơn và cách đếm số đơn phân biệt để so sánh với Spark hoặc MongoDB. Đo độ trễ p95, thời gian dựng đồ thị, dung lượng và độ trễ cập nhật. Nếu giữ tính năng, đưa vào endpoint đọc gợi ý riêng với khả năng bỏ qua gợi ý khi đồ thị mất kết nối.
- Chỉ đưa Neo4j vào bản demo chính khi truy vấn quan hệ mang lại tính năng cụ thể và kết quả đối chiếu đạt yêu cầu. Hướng cluster Neo4j cần đánh giá riêng về Enterprise Edition, tài nguyên và chi phí vận hành.

[Neo4j uniqueness constraints](https://neo4j.com/docs/cypher-manual/current/schema/constraints/create-constraints/) · [Neo4j Community và Enterprise](https://neo4j.com/docs/operations-manual/current/introduction/) · [Kiến trúc cluster Neo4j](https://neo4j.com/docs/operations-manual/current/clustering/)

## 9. Triển khai nhiều VM trên AWS hoặc VPS

### 9.1. Topology thử nghiệm

| Máy | Vai trò ban đầu |
|---|---|
| **VM A · ứng dụng và điều phối** | Gateway HTTPS, hai site, service nghiệp vụ, Analytics API, MongoDB, Redis, Kafka, Spark Master và nơi chạy Spark Driver. Dùng cấu hình này để giới hạn số máy cho demo. |
| **VM B · xử lý dữ liệu** | Spark Worker 1, executor và bộ phụ thuộc PySpark của dự án. |
| **VM C · xử lý dữ liệu** | Spark Worker 2 với cấu hình tương đương VM B. |
| **VM D · dữ liệu tùy chọn** | Tách datastore analytics hoặc cụm datastore phục vụ benchmark khi VM A bị nghẽn CPU, I/O hoặc mạng. |

| Môi trường | Kết nối và lưu trữ |
|---|---|
| **AWS** | Dùng EC2 trong một VPC. Gateway nhận HTTPS công khai. Worker và datastore dùng IP riêng. Security Group chỉ mở luồng cần thiết giữa nhóm máy. Dùng EBS cho dữ liệu gắn máy, S3 cho Parquet, event log và bundle mô hình. Cấp quyền đọc hoặc ghi từng prefix bằng IAM role của EC2. Nếu dùng private subnet, chuẩn bị đường tới registry và S3 phù hợp với cấu hình mạng. [AWS VPC và private subnet](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-example-private-subnets-nat.html) · [Security Group](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-security-groups.html) · [IAM role cho EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html) |
| **VPS** | Chọn máy có mạng riêng cùng vùng hoặc dùng VPN riêng giữa các VM. Triển khai gateway công khai tương tự. Dùng object storage tương thích S3 hoặc hệ thống lưu trữ chia sẻ truy cập được từ mọi worker. Mỗi máy chạy Compose theo vai trò, các service liên lạc qua DNS hoặc IP riêng. [Mạng Docker Compose](https://docs.docker.com/compose/how-tos/networking/) |

Topology ba VM chứng minh **xử lý Spark trên nhiều máy**. VM A vẫn là điểm sự cố chung của ứng dụng và datastore trong cấu hình demo. Nếu đưa vào vận hành lâu dài, cần thiết kế riêng dự phòng gateway, datastore và khôi phục dữ liệu.

### 9.2. Công việc để Spark chạy trên cụm

1. Cho phép Spark job nhận `--master` và cấu hình theo môi trường. Dùng `local[*]` cho máy phát triển. Khi chạy Spark Standalone qua mạng riêng, nộp PySpark bằng `spark-submit --master spark://<private-master>:7077 --deploy-mode client` từ máy đặt driver. Quảng bá địa chỉ riêng của driver để executor kết nối được.
2. Ghim cùng phiên bản Spark, Java, Python, MongoDB Spark Connector và các thư viện cần thiết trên driver và worker. Khi dùng URI `s3a://`, đóng gói connector S3A tương thích với Hadoop trong bản Spark đang dùng. Kiểm tra quyền truy cập MongoDB, Parquet và kho event log từ mỗi máy. Đổi các đường dẫn chỉ có trên máy phát triển sang URI dùng chung. Với các job dự kiến chạy ở quy mô lớn, thay việc thu toàn bộ đơn về driver qua `toPandas()` bằng biến đổi theo partition và ghi kết quả theo lô.
3. Chuẩn bị cấu hình riêng cho master, worker và ứng dụng. Spark UI, datastore, Kafka và quản trị máy truy cập qua mạng riêng. Dùng tên DNS ổn định, cấu hình cổng driver có thể truy cập giữa các VM và lưu event log ngoài container.
4. Dùng cùng dữ liệu, truy vấn Spark SQL và cấu hình chỉ mục để đo `local[*]`, cụm 1 worker và cụm 2 worker. Ghi kết quả vào collection thử nghiệm riêng. Ghi CPU, bộ nhớ, số partition, thời gian đọc MongoDB, shuffle, ghi kết quả, số dòng/giây và tối thiểu ba lượt đo sau lượt làm nóng. Trong Spark History, xác minh executor có mặt trên hai host và đối chiếu đầu ra theo từng nhóm.
5. Triển khai thêm hai replica Catalog hoặc Order ở mạng riêng nếu muốn đo phân tán tầng API. Gateway phân phối request tới các replica, cùng dùng datastore của service và Redis tương ứng. Chạy lại kiểm thử checkout tranh chấp và ghi khả năng phục hồi khi dừng một replica.

[Nộp ứng dụng Spark 3.5.3](https://archive.apache.org/dist/spark/docs/3.5.3/submitting-applications.html) · [Spark Standalone](https://spark.apache.org/docs/3.5.6/spark-standalone.html) · [Cấu hình Hadoop S3A](https://hadoop.apache.org/docs/current/hadoop-aws/tools/hadoop-aws/index.html) · [Spark session hiện tại](../02_spark/spark_session.py) · [Job tiền tính toán hiện tại](../02_spark/precompute_views.py)

## 10. Tài liệu trong dự án

- [README và quy trình chạy hiện tại](../README.md)
- [Báo cáo, kiến trúc và benchmark Olist](../docs/PROJECT_REPORT.md)
- [Bộ dữ liệu Olist trên Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
