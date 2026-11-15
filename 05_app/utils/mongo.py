"""Shared MongoDB configuration and cached client for Streamlit pages."""

from __future__ import annotations

import os

import streamlit as st
from pymongo import MongoClient


MONGO_URI = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "olist")


@st.cache_resource
def get_mongo_client(uri: str = MONGO_URI) -> MongoClient:
    return MongoClient(uri, serverSelectionTimeoutMS=4_000)
