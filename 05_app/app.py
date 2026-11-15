"""Streamlit dashboard for the Olist project."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from pymongo.errors import PyMongoError

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from utils.mongo import MONGO_DATABASE, MONGO_URI, get_mongo_client


st.set_page_config(
    page_title="Olist | Tổng quan",
    page_icon="📦",
    layout="wide",
)

@st.cache_data(ttl=60)
def load_kpis(uri: str, database_name: str) -> dict[str, float | int | None]:
    client = get_mongo_client(uri)
    client.admin.command("ping")
    database = client[database_name]
    orders = database.orders

    order_count = orders.count_documents({})

    revenue_result = list(
        orders.aggregate(
            [
                {"$unwind": "$payments"},
                {
                    "$group": {
                        "_id": None,
                        "revenue": {"$sum": "$payments.payment_value"},
                    }
                },
            ]
        )
    )
    revenue = float(revenue_result[0]["revenue"]) if revenue_result else 0.0

    late_result = list(
        orders.aggregate(
            [
                {
                    "$match": {
                        "order_status": "delivered",
                        "timestamps.delivered_customer": {"$type": "date"},
                        "timestamps.estimated_delivery": {"$type": "date"},
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "eligible_orders": {"$sum": 1},
                        "late_orders": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$gt": [
                                            "$timestamps.delivered_customer",
                                            "$timestamps.estimated_delivery",
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                    }
                },
            ]
        )
    )
    eligible_orders = late_result[0]["eligible_orders"] if late_result else 0
    late_orders = late_result[0]["late_orders"] if late_result else 0
    late_percentage = (
        late_orders / eligible_orders * 100 if eligible_orders else None
    )

    review_result = list(
        orders.aggregate(
            [
                {"$unwind": "$reviews"},
                {"$match": {"reviews.review_score": {"$type": "number"}}},
                {
                    "$group": {
                        "_id": None,
                        "average_score": {"$avg": "$reviews.review_score"},
                        "review_count": {"$sum": 1},
                    }
                },
            ]
        )
    )
    average_score = (
        float(review_result[0]["average_score"]) if review_result else None
    )
    review_count = review_result[0]["review_count"] if review_result else 0

    return {
        "order_count": order_count,
        "revenue": revenue,
        "late_percentage": late_percentage,
        "eligible_orders": eligible_orders,
        "late_orders": late_orders,
        "average_score": average_score,
        "review_count": review_count,
    }


st.title("Tổng quan")
st.caption(f"Dữ liệu trực tiếp từ MongoDB · database `{MONGO_DATABASE}`")

navigation_col, _ = st.columns([2, 6])
with navigation_col:
    if st.button(
        "Mở trang MongoDB",
        icon="🗄️",
        type="primary",
        use_container_width=True,
    ):
        mongo_page = Path(__file__).resolve().parent / "pages" / "1_MongoDB_PySpark.py"
        st.switch_page(mongo_page)

refresh_column, _ = st.columns([1, 8])
with refresh_column:
    if st.button("Làm mới KPI"):
        load_kpis.clear()
        st.rerun()

try:
    kpis = load_kpis(MONGO_URI, MONGO_DATABASE)
except PyMongoError:
    st.error("Không kết nối được MongoDB. Hãy kiểm tra Docker Desktop và chạy `docker compose up -d`.")
    st.stop()

st.success("MongoDB đã kết nối")

order_value = f"{kpis['order_count']:,}"
revenue_value = f"R$ {kpis['revenue']:,.2f}"
late_value = (
    f"{kpis['late_percentage']:.2f}%"
    if kpis["late_percentage"] is not None
    else "—"
)
review_value = (
    f"{kpis['average_score']:.2f} / 5"
    if kpis["average_score"] is not None
    else "—"
)

order_col, revenue_col, late_col, review_col = st.columns(4)
order_col.metric("Số đơn", order_value)
revenue_col.metric("Doanh thu thanh toán", revenue_value)
late_col.metric("Tỷ lệ giao trễ", late_value)
review_col.metric("Điểm đánh giá trung bình", review_value)

st.caption(
    f"Doanh thu là tổng payment_value. Tỷ lệ giao trễ: {kpis['late_orders']:,} / "
    f"{kpis['eligible_orders']:,} đơn delivered có đủ ngày giao thực tế và dự kiến. "
    f"Điểm trung bình tính trên {kpis['review_count']:,} review có điểm hợp lệ. "
    "KPI được cache tối đa 60 giây; nhấn Làm mới KPI để truy vấn lại ngay."
)
