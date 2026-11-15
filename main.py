"""Streamlit entry point with an explicit multipage registry."""

from pathlib import Path

import streamlit as st


APP_DIR = Path(__file__).resolve().parent / "05_app"
PAGES_DIR = APP_DIR / "pages"

pages = [
    st.Page(APP_DIR / "app.py", title="Tổng quan", icon="📦", default=True),
    st.Page(
        PAGES_DIR / "1_MongoDB_PySpark.py",
        title="MongoDB",
        icon="🗄️",
    ),
    st.Page(
        PAGES_DIR / "2_Dac_trung_don_hang.py",
        title="Đặc trưng đơn hàng",
        icon="🧾",
    ),
    st.Page(
        PAGES_DIR / "3_Phan_tich_Spark_SQL.py",
        title="Phân tích Spark SQL",
        icon="📊",
    ),
]

selected_page = st.navigation(pages)
selected_page.run()
