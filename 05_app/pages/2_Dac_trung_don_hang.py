"""Browse the order-level feature collection produced by the Spark job."""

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
    page_title="Olist | Đặc trưng đơn hàng",
    page_icon="🧾",
    layout="wide",
)

PAGE_SIZE = 100
FEATURE_COLUMNS = [
    "order_id",
    "source_collection",
    "purchase_timestamp",
    "item_count",
    "seller_count",
    "total_price",
    "total_freight",
    "max_distance_km",
    "most_expensive_item_category",
    "same_state_flag",
    "est_days",
    "delivery_days",
    "delay_days",
    "is_late",
    "order_month",
    "order_day_of_week",
    "review_score",
    "low_score_m0",
    "low_score_m1",
    "main_payment_method",
    "max_installments",
]


@st.cache_data(ttl=60)
def list_sources(uri: str, database_name: str) -> list[str]:
    client = get_mongo_client(uri)
    client.admin.command("ping")
    prefix = "order_features_"
    return sorted(
        name[len(prefix):]
        for name in client[database_name].list_collection_names()
        if name.startswith(prefix)
    )


@st.cache_data(ttl=60)
def load_summary(uri: str, database_name: str, source: str) -> dict[str, float | int | None]:
    collection = get_mongo_client(uri)[database_name][f"order_features_{source}"]
    result = list(
        collection.aggregate(
            [
                {"$match": {"source_collection": source}},
                {
                    "$group": {
                        "_id": None,
                        "orders": {"$sum": 1},
                        "late_orders": {
                            "$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}
                        },
                        "labeled_orders": {
                            "$sum": {
                                "$cond": [{"$in": ["$is_late", [0, 1]]}, 1, 0]
                            }
                        },
                        "average_review": {"$avg": "$review_score"},
                        "average_distance_km": {"$avg": "$max_distance_km"},
                    }
                },
            ]
        )
    )
    return result[0] if result else {
        "orders": 0,
        "late_orders": 0,
        "labeled_orders": 0,
        "average_review": None,
        "average_distance_km": None,
    }


@st.cache_data(ttl=60)
def load_page(
    uri: str,
    database_name: str,
    source: str,
    late_filter: str,
    review_scores: tuple[int, ...],
    page: int,
) -> tuple[int, list[dict]]:
    collection = get_mongo_client(uri)[database_name][f"order_features_{source}"]
    query: dict = {"source_collection": source}
    if late_filter == "Giao trễ":
        query["is_late"] = 1
    elif late_filter == "Đúng hạn":
        query["is_late"] = 0
    elif late_filter == "Thiếu ngày":
        query["is_late"] = None
    if review_scores:
        query["review_score"] = {"$in": list(review_scores)}

    total = collection.count_documents(query)
    projection = {field: 1 for field in FEATURE_COLUMNS}
    cursor = (
        collection.find(query, projection)
        .sort("order_id", 1)
        .skip((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    return total, list(cursor)


st.title("Đặc trưng đơn hàng")
st.caption("Bảng `order_features_<nguồn>` trong MongoDB · kết quả Spark theo từng đơn delivered")

refresh_column, _ = st.columns([1, 8])
with refresh_column:
    if st.button("Làm mới dữ liệu"):
        list_sources.clear()
        load_summary.clear()
        load_page.clear()
        st.rerun()

try:
    sources = list_sources(MONGO_URI, MONGO_DATABASE)
except PyMongoError:
    st.error("Không kết nối được MongoDB. Hãy kiểm tra Docker Desktop và chạy `docker compose up -d`.")
    st.stop()

if not sources:
    st.info("Chưa có dữ liệu. Chạy `.venv/bin/python 02_spark/features.py --orders-collection orders` để tạo bảng đặc trưng.")
    st.stop()

source = st.selectbox("Nguồn đơn hàng", sources)
summary = load_summary(MONGO_URI, MONGO_DATABASE, source)
late_rate = (
    summary["late_orders"] / summary["labeled_orders"] * 100
    if summary["labeled_orders"]
    else None
)

order_col, late_col, review_col, distance_col = st.columns(4)
order_col.metric("Đơn delivered", f"{summary['orders']:,}")
late_col.metric("Giao trễ", f"{late_rate:.2f}%" if late_rate is not None else "—")
review_col.metric(
    "Điểm review trung bình",
    f"{summary['average_review']:.2f} / 5" if summary["average_review"] is not None else "—",
)
distance_col.metric(
    "Khoảng cách lớn nhất TB",
    f"{summary['average_distance_km']:.1f} km"
    if summary["average_distance_km"] is not None
    else "—",
)

filter_col, score_col = st.columns([1, 2])
late_filter = filter_col.selectbox("Trạng thái giao", ["Tất cả", "Giao trễ", "Đúng hạn", "Thiếu ngày"])
review_scores = score_col.multiselect("Điểm review", [1, 2, 3, 4, 5])
page = st.number_input("Trang", min_value=1, value=1, step=1)

try:
    total, rows = load_page(
        MONGO_URI,
        MONGO_DATABASE,
        source,
        late_filter,
        tuple(review_scores),
        int(page),
    )
except PyMongoError as exc:
    st.error(f"Không đọc được collection `order_features_{source}`: {exc}")
    st.stop()

page_count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
st.caption(f"{total:,} kết quả · trang {int(page):,}/{page_count:,} · {PAGE_SIZE} dòng/trang")
if int(page) > page_count:
    st.warning("Trang hiện tại vượt quá số trang sau khi lọc. Hãy chọn trang nhỏ hơn.")
elif rows:
    table = pd.DataFrame(rows)
    visible_columns = [column for column in FEATURE_COLUMNS if column in table.columns]
    st.dataframe(table[visible_columns], use_container_width=True, hide_index=True)
else:
    st.info("Không có đơn phù hợp với bộ lọc hiện tại.")

st.caption(
    "`low_score_m0`: 1–2 sao = 1 (review thấp), 4–5 sao = 0; 3 sao để null. "
    "`low_score_m1`: 1–2 sao = 1 (review thấp), 3–5 sao = 0. "
    "Ngày giao và các biến giao trễ chỉ dùng cho kịch bản B."
)
