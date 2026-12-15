# Đặc tả API Olist Commerce

Mỗi mục mô tả một API theo cặp HTTP method và path, kèm quy tắc đầu vào, sơ đồ tuần tự, kết quả và lỗi. Khi bổ sung API, thêm một dòng vào danh mục và một mục tương ứng bên dưới.

## Danh mục API

| Service | API | Đặc tả |
|---|---|---|
| Catalog | `GET /api/user/catalog/products` | [Danh sách sản phẩm Storefront](#danh-sách-sản-phẩm-storefront) |

## Danh sách sản phẩm Storefront

API công khai phục vụ trang `/shop/`. Mỗi phần tử đại diện cho một SKU theo cặp sản phẩm và người bán. API trả danh sách SKU đang hiển thị, tồn khả dụng và số SKU theo khoảng giá khi đã có kết quả tổng hợp cho phiên bản danh mục của trang.

```http
GET /api/user/catalog/products?category_id=sports_leisure&sort=price_asc
```

| Tham số | Quy tắc |
|---|---|
| `category_id`, `seller_id` | Lọc theo mã danh mục và mã người bán. Khi có cả hai, số đếm theo khoảng giá áp dụng cho người bán trong danh mục đó. |
| `q` | Tìm theo tiền tố tên đã chuẩn hóa. Khi tìm theo tên, API sắp xếp theo tên và trả `price_facets: []`. |
| `sort` | Mặc định `newest`. Dùng `price_asc` hoặc `price_desc` với danh mục khi duyệt theo giá. |
| `price_band` | Yêu cầu `category_id` và để trống `q`. Các giá trị là `under_50`, `50_to_100`, `100_to_200`, `200_plus`. |
| `limit`, `cursor` | Mặc định 24 SKU, chấp nhận từ 1 đến 100. Gửi lại `next_cursor` cùng bộ lọc, cách sắp xếp và giới hạn của trang trước. |

### Luồng xử lý yêu cầu

```mermaid
sequenceDiagram
    actor Shop as Trình duyệt · Shop
    participant GW as Nginx Gateway
    participant API as Catalog Service
    participant Cache as Redis Catalog
    participant DB as MongoDB · commerce_catalog

    opt Người dùng mở đường dẫn /shop kèm bộ lọc
        Shop->>GW: GET /shop?category_id=sports_leisure&sort=price_asc
        GW-->>Shop: 302 sang /shop/ với nguyên tham số
    end
    Shop->>GW: GET /api/user/catalog/products với bộ lọc và cursor
    GW->>API: Chuyển yêu cầu đến Catalog
    API->>API: Kiểm tra tham số và chữ ký cursor nếu có
    alt Ba trang đầu, không tìm theo tên và Redis hoạt động
        API->>Cache: Đọc phiên bản danh mục
        opt Redis chưa có phiên bản
            API->>DB: Đọc bản ghi revision trong catalog_meta
            DB-->>API: Phiên bản hiện tại
            API->>Cache: Đồng bộ phiên bản với TTL 15 giây
        end
        API->>Cache: Tìm trang theo phiên bản, bộ lọc và vị trí cursor
        alt Cache HIT
            Cache-->>API: Trang đã lưu và catalog_revision
        else Cache MISS
            API->>DB: Trong cùng snapshot, đọc phiên bản và truy vấn catalog_listings
            DB-->>API: Phiên bản và tối đa limit + 1 SKU
            API->>API: Tạo trang và next_cursor nếu còn kết quả
            API->>Cache: Lưu trang theo phiên bản với TTL 45–60 giây
        end
    else Tìm theo tên, từ trang 4 hoặc Redis lỗi
        API->>DB: Đọc phiên bản và truy vấn catalog_listings trong cùng snapshot
        DB-->>API: Phiên bản và tối đa limit + 1 SKU
        API->>API: Tạo trang và next_cursor nếu còn kết quả · BYPASS
    end
    API->>DB: Tra inventory cho các SKU trên trang
    DB-->>API: Tồn vật lý và số lượng đã giữ
    opt Có category_id và q để trống
        API->>DB: Tìm bản công bố theo catalog_revision của trang
        alt Phiên bản đã có kết quả tổng hợp
            DB-->>API: Mã batch đã công bố
            API->>DB: Đọc catalog_price_facets theo batch, danh mục và người bán nếu có
            DB-->>API: Số SKU theo khoảng giá
        else Chưa có kết quả cho phiên bản này
            DB-->>API: Chưa có bản công bố
            API->>API: Dùng price_facets rỗng
        end
    end
    API-->>GW: 200 CatalogPage và header X-Cache
    GW-->>Shop: Danh sách, tồn khả dụng, cursor và số SKU theo khoảng giá
```

- Với `price_asc`, các SKU được sắp theo `(price_minor, _id)`. Cursor lưu vị trí của SKU cuối trang để truy vấn tiếp. Khi chọn khoảng giá, truy vấn áp dụng thêm khoảng `[min_price_minor, max_price_minor)` tính theo centavo BRL. `max_price_minor: null` biểu thị khoảng mở ở cận trên.
- `X-Cache` phản ánh cache của trang SKU. API tính `available = max(on_hand - reserved, 0)` từ `inventory` sau khi lấy trang. Số đếm theo giá gồm cả SKU hết hàng và giữ phạm vi toàn bộ danh mục hoặc người bán khi người dùng chọn một khoảng giá. Nếu phiên bản đã công bố và phạm vi đang lọc không có SKU, số đếm của mỗi khoảng là 0.
- Phản hồi `200` có `items`, `next_cursor`, `has_more`, `catalog_revision`, `price_facets`. Mỗi phần tử trong `price_facets` có `price_band`, hai cận giá và `count`. Xem [hợp đồng OpenAPI của Catalog](../contracts/openapi/catalog.v1.yaml).

| HTTP | Tình huống |
|---|---|
| `400 VALIDATION_ERROR` | Tham số sai hoặc yêu cầu lọc khoảng giá thiếu danh mục hay có từ khóa. |
| `400 INVALID_CURSOR` | Cursor lỗi hoặc thuộc bộ lọc, cách sắp xếp hay giới hạn trang khác. |
| `409 CATALOG_CHANGED` | Phiên bản danh mục trong cursor đã đổi. Shop tải lại trang đầu. |
| `503 DATABASE_UNAVAILABLE` | Catalog gặp lỗi khi truy cập MongoDB. |

### Luồng tính trước số SKU bằng Spark MapReduce

Job Docker Compose `catalog-mapreduce` được chạy sau khi seed hoặc cập nhật catalog. Cấu hình mặc định dùng `local[4]`, tối đa 4 partition đọc qua MongoDB Spark Connector và 4 partition cho bước reduce. Khi phục vụ yêu cầu HTTP, Catalog chỉ đọc kết quả đã công bố trong MongoDB.

```mermaid
sequenceDiagram
    actor Ops as Người vận hành
    participant Job as Spark job · catalog-mapreduce
    participant Conn as MongoDB Spark Connector
    participant RDD as Spark RDD
    participant DB as MongoDB · commerce_catalog

    Ops->>Job: Chạy job sau khi seed hoặc cập nhật catalog
    Job->>DB: Đọc catalog_revision và kiểm tra bản công bố
    alt Phiên bản đã có kết quả
        DB-->>Job: Bản công bố hiện có
        Job-->>Ops: Kết thúc, dùng lại kết quả
    else Phiên bản chưa có kết quả
        DB-->>Job: Phiên bản nguồn
        Job->>Conn: Đọc catalog_listings theo partition
        Conn->>DB: Lọc visible = true và đọc category_id, seller_id, price_minor
        DB-->>Conn: Các SKU theo partition
        Conn-->>RDD: Dữ liệu đầu vào của MapReduce
        RDD->>RDD: flatMap gán mỗi SKU vào một khoảng giá cho hai phạm vi
        Note right of RDD: Toàn danh mục và từng người bán trong danh mục
        RDD->>RDD: reduceByKey cộng số đếm theo từng phạm vi
        RDD-->>Job: Số SKU theo từng khoảng giá
        Job->>DB: Ghi theo lô vào catalog_price_facets với mã batch riêng
        Job->>DB: Đọc lại catalog_revision
        alt Phiên bản nguồn vẫn khớp
            Job->>DB: Tạo bản công bố trong catalog_meta nếu phiên bản chưa có kết quả
            opt Job khác đã công bố cùng phiên bản
                Job->>DB: Xóa dữ liệu tạm của batch hiện tại
            end
            Job-->>Ops: Kết thúc thành công
        else Catalog đã đổi trong lúc chạy
            Job->>DB: Xóa dữ liệu tạm của batch hiện tại
            Job-->>Ops: Báo phiên bản đã đổi để chạy lại
        end
    end
```

[Mã Catalog API](../services/catalog/main.py) · [Mã Spark job](../02_spark/catalog_price_facets.py) · [Lệnh chạy Docker Compose](../README.md#mapreduce-cho-bộ-lọc-khoảng-giá)
