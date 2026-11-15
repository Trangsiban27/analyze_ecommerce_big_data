"""Display the report aggregates and Spark SQL timings from MongoDB."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from pymongo.errors import PyMongoError

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from utils.mongo import MONGO_DATABASE, MONGO_URI, get_mongo_client


st.set_page_config(
    page_title="Olist | Phân tích Spark SQL",
    page_icon="📊",
    layout="wide",
)

QUERY_CATALOG = {
    "Doanh thu theo tháng": ("agg_monthly_revenue", "revenue", "order_year_month"),
    "Giao trễ theo bang": ("agg_late_by_state", "late_rate_pct", "customer_state"),
    "Review theo giao hàng": ("agg_review_by_delivery", "average_review_score", "delivery_group"),
    "Đánh giá thấp theo danh mục": (
        "agg_low_rating_by_category",
        "low_rating_rate_pct",
        "category_name_en",
    ),
    "Khoảng cách và giao hàng": (
        "agg_distance_delivery_review",
        "average_delivery_days",
        "distance_band",
    ),
    "Thanh toán và trả góp": ("agg_payment_mix", "order_count", "payment_segment"),
    "Cùng bang / khác bang": (
        "agg_state_comparison",
        "average_total_freight",
        "state_group",
    ),
}


@st.cache_data(ttl=60)
def load_sources(uri: str, database_name: str) -> list[str]:
    client = get_mongo_client(uri)
    client.admin.command("ping")
    sources = client[database_name]["agg_monthly_revenue"].distinct("source_collection")
    if not sources:
        sources = client[database_name]["query_timings"].distinct("source_collection")
    return sorted(sources) or ["orders"]


@st.cache_data(ttl=60)
def load_aggregate(
    uri: str, database_name: str, collection_name: str, source: str
) -> list[dict]:
    collection = get_mongo_client(uri)[database_name][collection_name]
    return list(collection.find({"source_collection": source}, {"_id": 0}).sort("_id", 1))


@st.cache_data(ttl=60)
def load_timings(uri: str, database_name: str, source: str) -> list[dict]:
    collection = get_mongo_client(uri)[database_name]["query_timings"]
    latest_by_query: dict[str, dict] = {}
    for document in collection.find({"source_collection": source}).sort("executed_at", -1):
        latest_by_query.setdefault(document["query_name"], document)
    return list(latest_by_query.values())


st.title("Phân tích Spark SQL")
st.caption("Kết quả tổng hợp và thời gian chạy được đọc trực tiếp từ MongoDB.")

refresh_col, _ = st.columns([1, 8])
with refresh_col:
    if st.button("Làm mới kết quả"):
        load_sources.clear()
        load_aggregate.clear()
        load_timings.clear()
        st.rerun()

try:
    sources = load_sources(MONGO_URI, MONGO_DATABASE)
except PyMongoError:
    st.error("Không kết nối được MongoDB. Hãy kiểm tra Docker Desktop và chạy `docker compose up -d`.")
    st.stop()

source = st.selectbox("Nguồn đặc trưng", sources)
query_label = st.selectbox("Truy vấn", list(QUERY_CATALOG))
collection_name, chart_value, chart_index = QUERY_CATALOG[query_label]

try:
    records = load_aggregate(MONGO_URI, MONGO_DATABASE, collection_name, source)
    timing_records = load_timings(MONGO_URI, MONGO_DATABASE, source)
except PyMongoError as exc:
    st.error(f"Không đọc được kết quả Spark SQL: {exc}")
    st.stop()

timing_by_collection = {
    row["target_collection"]: row for row in timing_records
}
timing = timing_by_collection.get(collection_name)
if timing:
    read_col, result_col, query_col, write_col, total_col = st.columns(5)
    result_col.metric("Số dòng kết quả", f"{timing['result_rows']:,}")
    read_col.metric("Đọc MongoDB", f"{timing['source_read_ms']:.2f} ms")
    query_col.metric("Spark SQL", f"{timing['execution_ms']:.2f} ms")
    write_col.metric("Ghi MongoDB", f"{timing['write_ms']:.2f} ms")
    total_col.metric("Tổng", f"{timing['total_ms']:.2f} ms")
else:
    st.info("Chưa có thời gian chạy cho nguồn này. Chạy `02_spark/queries.py` để tạo kết quả.")

if records:
    frame = pd.DataFrame(records)
    if chart_index in frame.columns and chart_value in frame.columns:
        chart_frame = frame.set_index(chart_index)[[chart_value]]
        st.bar_chart(chart_frame)
    st.dataframe(frame, use_container_width=True, hide_index=True)
else:
    st.info(f"Collection `{collection_name}` chưa có kết quả cho nguồn `{source}`.")

if timing_records:
    st.subheader("Thời gian chạy 7 truy vấn gần nhất")
    timing_frame = pd.DataFrame(timing_records)
    timing_columns = [
        "query_name",
        "target_collection",
        "source_rows",
        "source_read_ms",
        "result_rows",
        "execution_ms",
        "write_ms",
        "total_ms",
        "executed_at",
    ]
    st.dataframe(
        timing_frame[[column for column in timing_columns if column in timing_frame]],
        use_container_width=True,
        hide_index=True,
    )
