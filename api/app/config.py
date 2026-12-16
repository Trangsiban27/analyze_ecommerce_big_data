"""Runtime configuration for the Olist analytics and source-review API."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RISK_BUNDLE_DIR = os.getenv("COMMERCE_RISK_BUNDLE_DIR")


class Settings(BaseModel):
    app_name: str = "Olist E-Commerce Analytics API"
    app_version: str = "0.2.0"
    mongo_uri: str = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    source_approval_mongo_uri: str = os.getenv("SOURCE_APPROVAL_MONGO_URI", "")
    mongo_database: str = os.getenv("MONGO_DATABASE", "olist")
    mongo_max_time_ms: int = int(os.getenv("MONGO_MAX_TIME_MS", "10000"))
    research_pseudonym_secret: str = os.getenv("RESEARCH_PSEUDONYM_SECRET", "")
    research_pseudonym_namespace: str = os.getenv("RESEARCH_PSEUDONYM_NAMESPACE", "")
    redis_url: str = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    cache_mode: str = os.getenv("CACHE_MODE", "redis").strip().lower()
    cache_memory_max_items: int = int(os.getenv("CACHE_MEMORY_MAX_ITEMS", "512"))
    data_version: str = os.getenv("DATA_VERSION", "1")
    profile_report_path: Path = Path(
        os.getenv("PROFILE_REPORT_PATH", str(PROJECT_ROOT / "profile_report.csv"))
    )
    models_dir: Path = Path(
        os.getenv("MODELS_DIR", str(PROJECT_ROOT / "04_ml" / "models"))
    )
    commerce_risk_bundle_dir: Path | None = Path(RISK_BUNDLE_DIR) if RISK_BUNDLE_DIR else None
    commerce_risk_bundle_sha256: str | None = os.getenv("COMMERCE_RISK_BUNDLE_SHA256") or None
    commerce_order_risk_token_secret: str = os.getenv("COMMERCE_ORDER_RISK_TOKEN_SECRET", "")
    commerce_analytics_customer_token_secret: str = os.getenv("COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET", "")
    commerce_auth_internal_url: str = os.getenv("COMMERCE_AUTH_INTERNAL_URL", "").rstrip("/")
    ml_output_dir: Path = Path(
        os.getenv("ML_OUTPUT_DIR", str(PROJECT_ROOT / "04_ml" / "output"))
    )
    r_tables_dir: Path = Path(
        os.getenv("R_TABLES_DIR", str(PROJECT_ROOT / "03_r_analysis" / "tables"))
    )
    v6_research_dir: Path = Path(
        os.getenv("V6_RESEARCH_DIR", str(PROJECT_ROOT / "artifacts" / "v6" / "research"))
    )
    commerce_batch_output_dir: Path = Path(
        os.getenv("COMMERCE_BATCH_OUTPUT_DIR", str(PROJECT_ROOT / "artifacts" / "v6" / "commerce-batch"))
    )
    spark_events_dir: Path = Path(
        os.getenv("SPARK_EVENTLOG_DIR", str(PROJECT_ROOT / "spark-events"))
    )
    spark_history_url: str = os.getenv(
        "SPARK_HISTORY_URL", "http://127.0.0.1:18080"
    ).rstrip("/")
    spark_history_public_url: str = os.getenv(
        "SPARK_HISTORY_PUBLIC_URL", "http://127.0.0.1:18080"
    ).rstrip("/")
    auth_token_secret: str = os.getenv("AUTH_TOKEN_SECRET", "")
    auth_demo_password: str = os.getenv("AUTH_DEMO_PASSWORD", "")
    auth_demo_enabled: bool = os.getenv("AUTH_DEMO_ENABLED", "false").strip().lower() == "true"
    app_environment: str = os.getenv("APP_ENV", "production").strip().lower()
    cors_origins: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://localhost:8080",
        ).split(",")
        if origin.strip()
    ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
