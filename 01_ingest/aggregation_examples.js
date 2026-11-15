// Chạy bằng:
// docker compose exec -T mongodb mongosh --quiet --file /dev/stdin < 01_ingest/aggregation_examples.js
const olist = db.getSiblingDB("olist");

print("1) Số đơn theo trạng thái");
olist.orders.aggregate([
  { $group: { _id: "$order_status", orders: { $sum: 1 } } },
  { $sort: { orders: -1 } }
]).forEach(printjson);

print("2) Số đơn theo tháng đặt hàng");
olist.orders.aggregate([
  { $match: { "timestamps.purchase": { $ne: null } } },
  {
    $group: {
      _id: { $dateToString: { format: "%Y-%m", date: "$timestamps.purchase" } },
      orders: { $sum: 1 }
    }
  },
  { $sort: { _id: 1 } }
]).forEach(printjson);

print("3) Top 10 danh mục tiếng Anh theo doanh thu mặt hàng");
olist.orders.aggregate([
  { $unwind: "$items" },
  {
    $lookup: {
      from: "products",
      localField: "items.product_id",
      foreignField: "_id",
      as: "product"
    }
  },
  { $unwind: { path: "$product", preserveNullAndEmptyArrays: true } },
  {
    $group: {
      _id: { $ifNull: ["$product.category.name_en", "Sem categoria"] },
      revenue: { $sum: "$items.price" },
      item_count: { $sum: 1 }
    }
  },
  { $sort: { revenue: -1 } },
  { $limit: 10 }
]).forEach(printjson);

print("4) Top 10 sellers theo doanh thu và số mặt hàng bán");
olist.orders.aggregate([
  { $unwind: "$items" },
  { $match: { "items.seller_id": { $ne: null } } },
  {
    $group: {
      _id: "$items.seller_id",
      gross_revenue: { $sum: "$items.price" },
      items_sold: { $sum: 1 }
    }
  },
  { $sort: { gross_revenue: -1 } },
  { $limit: 10 }
]).forEach(printjson);

print("5) Thời gian giao hàng trung bình theo bang của khách hàng");
olist.orders.aggregate([
  {
    $match: {
      order_status: "delivered",
      "customer.state": { $ne: null },
      "timestamps.purchase": { $ne: null },
      "timestamps.delivered_customer": { $ne: null }
    }
  },
  {
    $project: {
      state: "$customer.state",
      delivery_days: {
        $dateDiff: {
          startDate: "$timestamps.purchase",
          endDate: "$timestamps.delivered_customer",
          unit: "day"
        }
      }
    }
  },
  {
    $group: {
      _id: "$state",
      average_delivery_days: { $avg: "$delivery_days" },
      delivered_orders: { $sum: 1 }
    }
  },
  { $sort: { average_delivery_days: 1 } }
]).forEach(printjson);

print("6) Phân bố điểm review");
olist.orders.aggregate([
  { $unwind: "$reviews" },
  { $match: { "reviews.review_score": { $ne: null } } },
  {
    $group: {
      _id: "$reviews.review_score",
      review_count: { $sum: 1 },
      average_score: { $avg: "$reviews.review_score" }
    }
  },
  { $sort: { _id: 1 } }
]).forEach(printjson);

print("7) 10 ZIP centroid gần São Paulo nhất (km)");
olist.geo_zip.aggregate([
  {
    $geoNear: {
      near: { type: "Point", coordinates: [-46.6333, -23.5505] },
      key: "location",
      distanceField: "distance_meters",
      spherical: true
    }
  },
  { $limit: 10 },
  {
    $project: {
      _id: 0,
      zip_code_prefix: 1,
      city: 1,
      state: 1,
      source_rows: 1,
      distance_km: { $divide: ["$distance_meters", 1000] }
    }
  }
]).forEach(printjson);
