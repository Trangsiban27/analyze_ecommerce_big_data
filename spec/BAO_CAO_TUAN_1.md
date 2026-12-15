# Báo cáo Tuần 1 — Nền tảng Olist Commerce

**Ngày lập báo cáo** 13/12/2026  
**Phạm vi** Hạ tầng microservice, tài khoản, danh mục sản phẩm và hai giao diện User, Admin.

## 1. Mục tiêu và kết quả

Tuần 1 xây dựng nền tảng để khách duyệt danh mục Olist và đăng nhập qua một trang chung, đồng thời để quản trị viên xem danh sách sản phẩm và khách hàng. Hai giao diện được đóng gói riêng, chạy qua một gateway trên Docker Compose. Catalog đọc dữ liệu đã nạp từ Olist, phân trang bằng cursor và dùng Redis cho các lượt đọc phổ biến.

**Kết quả** — Hoàn thành các đầu việc trong đặc tả Tuần 1. Môi trường demo nạp **34.448 SKU**, có đăng nhập nội bộ cho cả hai vai trò và đã qua kiểm tra API, Chrome và các tình huống lỗi cache. Order và Payment hoàn thành phần hạ tầng, sẵn sàng cho luồng giao dịch ở Tuần 2. [Đặc tả Tuần 1](./olist-commerce-microservices.md#tuần-1--nền-tảng-tài-khoản-và-catalog)

| Địa chỉ | Chức năng chính |
|---|---|
| [User Storefront](http://localhost:8088/shop/) | Duyệt và tìm sản phẩm, lọc danh mục hoặc người bán, mở chi tiết SKU, quản lý hồ sơ và sổ địa chỉ. |
| [Trang đăng nhập chung](http://localhost:8088/login) | Chọn khu vực Khách mua hàng hoặc Quản trị, rồi đăng nhập bằng email và mật khẩu. Bản demo local có thêm nút đăng nhập nhanh theo tab. |
| [Admin Commerce](http://localhost:8088/admin/) | Xem danh sách sản phẩm, giá, tồn khả dụng và khách hàng. Dashboard giữ quyền truy cập dữ liệu phân tích Olist lịch sử qua Analytics API. |

## 2. Đối chiếu với đặc tả

| Đầu việc | Trạng thái | Sản phẩm bàn giao |
|---|---|---|
| Nền tảng Docker Compose, gateway, MongoDB và Kafka | Hoàn thành | Cấu hình Commerce riêng, MongoDB replica set có tài khoản theo service, Kafka có ba topic và hai Redis instance theo vai trò. Gateway định tuyến hai site và các API. |
| Khung microservice | Hoàn thành | Catalog, Customer, Order và Payment có image riêng, database logic riêng, cấu hình kết nối và endpoint kiểm tra sức khỏe. Catalog có thể được triển khai lại độc lập. |
| Nạp dữ liệu Olist | Hoàn thành | Script tạo danh mục, sản phẩm, người bán, SKU và tồn kho demo. Có số liệu đầu vào, kết quả nạp và danh sách bản ghi thiếu liên kết. |
| Chỉ mục, phân trang và Redis | Hoàn thành | Bản chiếu `catalog_listings`, cursor có chữ ký, chỉ mục theo truy vấn và cache Redis có TTL. Đã kiểm tra đường đọc MongoDB khi cache gián đoạn. |
| Site User | Hoàn thành | Danh sách và chi tiết sản phẩm, lựa chọn người bán, đăng nhập, đăng xuất, hồ sơ và sổ địa chỉ. |
| Site Admin | Hoàn thành | Khung điều hướng, danh sách sản phẩm và khách hàng, truy cập dashboard lịch sử. Gateway và API kiểm tra quyền quản trị viên. |
| Hợp đồng và kiểm thử | Hoàn thành | 5 hợp đồng OpenAPI, 3 schema sự kiện Kafka và smoke test có thể chạy lại trên cả hai hostname local. |

Tham chiếu triển khai gồm [Docker Compose](../compose.commerce.yml), [cấu hình gateway](../infra/commerce/gateway.conf), [hợp đồng OpenAPI](../contracts/openapi/) và [schema sự kiện](../contracts/events/).

## 3. Kiến trúc triển khai

```mermaid
flowchart LR
    U["User Storefront"] --> G["Gateway :8088"]
    A["Admin Console"] --> G
    L["Trang chung /login"] --> G
    G --> C["Catalog Service"]
    G --> S["Customer Service"]
    G --> B["Analytics API"]
    C -->|Kiểm tra phiên Admin| S
    C --> R[("Redis cache danh mục")]
    C --> MC[("commerce_catalog")]
    S --> MS[("commerce_customers")]
    B --> H[("MongoDB Olist lịch sử")]
    O["Order Service"] --> MO[("commerce_orders")]
    P["Payment Service"] --> MP[("commerce_payments")]
```

Catalog sở hữu dữ liệu sản phẩm, SKU và tồn kho. Customer sở hữu tài khoản, phiên đăng nhập, hồ sơ và địa chỉ. Các database nghiệp vụ dùng chung một MongoDB replica set trong demo, với quyền truy cập riêng theo service. Redis danh mục phục vụ cache đọc. Redis khóa và Kafka đã được khởi tạo cho các tuần sau, với ba topic `commerce.catalog.v1`, `commerce.orders.v1` và `commerce.payments.v1`. [Cấu hình triển khai](../compose.commerce.yml)

Dashboard Admin đọc các kết quả Spark SQL đã tính từ MongoDB lịch sử thông qua Analytics API. Trong lần xác minh ở môi trường hiện tại, API trả **7 kết quả truy vấn Spark SQL**, gồm **27 nhóm bang** cho truy vấn tỷ lệ giao trễ. Đây là kết quả từ pipeline Olist lịch sử được tích hợp lại vào Admin. [Báo cáo pipeline Olist](../docs/PROJECT_REPORT.md) · [API thống kê](../api/app/services/stats_service.py)

## 4. Dữ liệu và luồng sử dụng

### 4.1. Kết quả nạp catalog

| Chỉ tiêu | Số lượng ghi nhận |
|---|---:|
| Sản phẩm nguồn | 32.951 |
| Người bán nguồn | 3.095 |
| Dòng mặt hàng trong đơn nguồn | 112.650 |
| SKU hợp lệ được nạp | 34.448 |
| Mã sản phẩm hoặc người bán thiếu liên kết | 0 |
| SKU thêm mới khi chạy seed lần hai | 0 |

Mỗi SKU được định danh theo cặp `product_id + seller_id`. Giá khởi tạo lấy trung vị giá giao dịch lịch sử của cặp đó và lưu bằng số nguyên cent BRL. Tên hiển thị và tồn kho phục vụ demo được tạo theo quy tắc seed. Một SKU có tồn khả dụng bằng 1 để kiểm tra luồng hiển thị tồn. [Script nạp dữ liệu](../services/catalog/seed.py)

### 4.2. Truy vấn danh mục và phân quyền

- Catalog trả từng trang bằng cursor có chữ ký. Các bộ lọc theo tên, danh mục hoặc người bán dùng chỉ mục phù hợp với cách sắp xếp. Redis lưu kết quả truy vấn công khai có TTL. Số lượng tồn hiển thị được lấy từ dữ liệu kho. Khi Redis mất kết nối, API đọc tiếp từ MongoDB. [Mã truy vấn Catalog](../services/catalog/main.py) · [Định nghĩa chỉ mục](../services/catalog/catalog_data.py)
- Người dùng nhập email và mật khẩu tại `/login`. Customer Service xác thực, lưu phiên trong MongoDB và trả mã phiên qua cookie HttpOnly. Đăng xuất thu hồi phiên ở backend. Đăng nhập nhanh dùng đúng tài khoản demo của tab đang chọn, yêu cầu bật cấu hình local và hỗ trợ cả `localhost` lẫn `127.0.0.1` trên cổng gateway. [Trang đăng nhập](../web/src/pages/LoginPage.tsx) · [Mã xác thực Customer Service](../services/customer/main.py)
- Site User xử lý hồ sơ và sổ địa chỉ theo tài khoản đã đăng nhập. Site Admin xem dữ liệu danh mục và khách hàng qua API có kiểm tra vai trò. Yêu cầu từ tài khoản User tới API Admin trả `403`. [OpenAPI Customer](../contracts/openapi/customer.v1.yaml) · [OpenAPI Catalog](../contracts/openapi/catalog.v1.yaml)

| Nhóm API | Tuyến tiêu biểu |
|---|---|
| Đăng nhập và phiên | `POST /api/auth/login`, `GET/POST /api/auth/demo`, `GET /api/auth/me`, `POST /api/auth/logout` |
| Danh mục User | `GET /api/user/catalog/categories`, `GET /api/user/catalog/products`, `GET /api/user/catalog/products/{product_id}` |
| Hồ sơ và sổ địa chỉ | `GET/PATCH /api/user/me`, `GET/POST /api/user/me/addresses`, `PATCH/DELETE /api/user/me/addresses/{id}` |
| Quản trị | `GET /api/admin/products`, `GET /api/admin/customers` |

## 5. Kiểm thử và nghiệm thu

| Hạng mục | Kết quả quan sát |
|---|---|
| Trạng thái Docker và smoke test | Stack Commerce đang chạy. Smoke test qua `localhost` đạt các bước đăng nhập, đăng xuất, phân quyền, phân trang, cache, hồ sơ và CRUD địa chỉ. |
| Giao diện qua Chrome | User duyệt, phân trang, mở chi tiết SKU và vào hồ sơ. Admin đăng nhập và mở danh sách sản phẩm, khách hàng. Cả hai vai trò dùng được nút đăng nhập nhanh qua `localhost`. |
| Bảo vệ API | Mật khẩu sai trả `401`. User truy cập API Admin nhận `403`. Mã phiên đã đăng xuất bị từ chối khi sử dụng lại. |
| Redis cache | Lượt đọc lặp cho cùng kết quả. Đã quan sát cache hit, hết hạn TTL và đọc dự phòng từ MongoDB khi Redis dừng. |
| Kiểm tra chỉ mục MongoDB | Truy vấn danh mục mới nhất, giá theo danh mục và tìm tiền tố tên đều dùng `IXSCAN`. Trong lần kiểm tra, mỗi truy vấn xét 25 document để trả 25 kết quả. |
| Triển khai riêng Catalog | Tạo lại Catalog thành công, các container service khác giữ nguyên. Gateway tiếp tục truy cập Catalog sau cập nhật. |
| Tái lập và kiểm thử hồi quy | Bootstrap MongoDB đạt trên volume thử nghiệm mới. Bộ kiểm thử API hiện có đạt **10/10**. Hai bản build frontend thành công. |

Các phép kiểm tra chỉ mục và cache ở tuần này xác nhận chức năng và đường xử lý trong demo local. Số liệu độ trễ dưới tải và so sánh phân trang ở quy mô lớn sẽ được đo ở mốc benchmark. [Smoke test](../scripts/smoke_commerce.py) · [Bộ kiểm thử API](../api/tests/test_api.py)

## 6. Chạy lại bản demo

Mở Docker Desktop và chuẩn bị CSV Olist trong `dataset/`. Từ thư mục gốc của dự án, chạy các lệnh sau.

```bash
python3 scripts/configure_commerce.py
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --build --wait
docker compose --env-file .env.commerce -f compose.commerce.yml --profile tools run --rm seed
python3 scripts/smoke_commerce.py --host localhost
```

Tài khoản demo là `ana.paula@olist.demo` cho User và `admin.ops@olist.demo` cho Admin. Mật khẩu đọc từ các biến `COMMERCE_USER_PASSWORD` và `COMMERCE_ADMIN_PASSWORD` trong `.env.commerce`. Để trình diễn đăng nhập nhanh trong môi trường local, dùng `COMMERCE_DEMO_QUICK_LOGIN=true`. [Hướng dẫn cài đặt](../README.md#commerce-tuần-1)

Kịch bản trình diễn có thể đi theo một lượt duyệt sản phẩm. Mở Storefront, chọn danh mục, chuyển trang và mở một SKU. Đăng nhập User để mở hồ sơ và sổ địa chỉ. Sau đó đổi sang tài khoản Admin, mở danh sách sản phẩm và khách hàng, rồi kiểm tra dữ liệu lịch sử ở Spark SQL.

## 7. Phạm vi chuyển sang Tuần 2

Nền tảng Order và Payment đã có container, database và readiness. Tuần 2 sử dụng nền tảng đó để triển khai giỏ hàng, báo giá, checkout, giữ tồn, thanh toán mô phỏng và xử lý gửi lặp. Admin tiếp tục bổ sung thao tác cập nhật sản phẩm, giá, tồn kho và trạng thái khách hàng. [Đặc tả Tuần 2](./olist-commerce-microservices.md#tuần-2--mua-hàng-và-quản-trị-sản-phẩm-khách-hàng)
