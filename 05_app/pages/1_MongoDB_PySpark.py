"""Inspect MongoDB documents, inferred schema, indexes, and collection sizes."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from bson import ObjectId, json_util
from bson.decimal128 import Decimal128
from pymongo.errors import PyMongoError

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from utils.mongo import MONGO_DATABASE, MONGO_URI, get_mongo_client


st.set_page_config(
    page_title="Olist | MongoDB",
    page_icon="🗄️",
    layout="wide",
)


def bson_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, ObjectId):
        return "ObjectId"
    if isinstance(value, Decimal128):
        return "Decimal128"
    if isinstance(value, datetime):
        return "Date"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "double"
    if isinstance(value, str):
        return "string"
    return type(value).__name__


def infer_schema(document: dict) -> list[dict[str, str]]:
    fields: list[dict[str, str]] = []

    def visit(value: object, path: str) -> None:
        fields.append({"field": path, "bson_type": bson_type(value)})
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}")
        elif isinstance(value, list) and value:
            visit(value[0], f"{path}[]")

    visit(document, "$")
    return fields


@st.cache_data(ttl=60)
def load_sample_order(uri: str, database_name: str) -> tuple[dict | None, list[dict[str, str]]]:
    client = get_mongo_client(uri)
    client.admin.command("ping")
    document = client[database_name]["orders"].find_one(sort=[("order_id", 1)])
    if document is None:
        return None, []
    schema = infer_schema(document)
    # Extended JSON keeps BSON ObjectId and Date values displayable in st.json.
    document_json = json.loads(json_util.dumps(document))
    return document_json, schema


@st.cache_data(ttl=60)
def load_collection_metadata(uri: str, database_name: str) -> tuple[list[dict], list[dict]]:
    client = get_mongo_client(uri)
    client.admin.command("ping")
    database = client[database_name]
    count_rows: list[dict] = []
    index_rows: list[dict] = []

    for collection_name in sorted(database.list_collection_names()):
        collection = database[collection_name]
        count_rows.append(
            {
                "collection": collection_name,
                "document_count": collection.count_documents({}),
            }
        )
        for index in collection.list_indexes():
            keys = ", ".join(
                f"{field}: {direction}" for field, direction in index["key"].items()
            )
            index_rows.append(
                {
                    "collection": collection_name,
                    "index": index["name"],
                    "keys": keys,
                    "unique": bool(index.get("unique", False)),
                }
            )
    return count_rows, index_rows


st.title("MongoDB")
st.caption(f"Database `{MONGO_DATABASE}` · document mẫu, schema suy ra, index và số document")

refresh_column, _ = st.columns([1, 8])
with refresh_column:
    if st.button("Làm mới dữ liệu"):
        load_sample_order.clear()
        load_collection_metadata.clear()
        st.rerun()

try:
    sample_order, schema_rows = load_sample_order(MONGO_URI, MONGO_DATABASE)
    collection_counts, index_rows = load_collection_metadata(MONGO_URI, MONGO_DATABASE)
except PyMongoError as exc:
    st.error(
        "Không kết nối được MongoDB. Hãy kiểm tra Docker Desktop và chạy "
        f"`docker compose up -d`. Chi tiết: {exc}"
    )
    st.stop()

document_col, schema_col = st.columns([3, 2])
with document_col:
    st.subheader("Document mẫu trong `orders`")
    if sample_order is None:
        st.info("Collection `orders` chưa có document.")
    else:
        st.json(sample_order, expanded=1)

with schema_col:
    st.subheader("Schema của document mẫu")
    st.caption("MongoDB không bắt buộc schema; các kiểu BSON được suy ra từ document đang hiển thị.")
    if schema_rows:
        st.dataframe(pd.DataFrame(schema_rows), use_container_width=True, hide_index=True)
    else:
        st.info("Chưa có schema để hiển thị.")

st.subheader("Số document theo collection")
if collection_counts:
    st.dataframe(pd.DataFrame(collection_counts), use_container_width=True, hide_index=True)
else:
    st.info("Database chưa có collection nào.")

st.subheader("Index MongoDB")
if index_rows:
    st.dataframe(pd.DataFrame(index_rows), use_container_width=True, hide_index=True)
else:
    st.info("Chưa có index trong database.")
