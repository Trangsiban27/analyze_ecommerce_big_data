"""Runtime configuration for the read-only Olist FastAPI service."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseModel):
    app_name: str = "Olist E-Commerce Analytics API"
    app_version: str = "0.2.0"
    mongo_uri: str = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    mongo_database: str = os.getenv("MONGO_DATABASE", "olist")
    mongo_max_time_ms: int = int(os.getenv("MONGO_MAX_TIME_MS", "10000"))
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
    ml_output_dir: Path = Path(
        os.getenv("ML_OUTPUT_DIR", str(PROJECT_ROOT / "04_ml" / "output"))
    )
    r_tables_dir: Path = Path(
        os.getenv("R_TABLES_DIR", str(PROJECT_ROOT / "03_r_analysis" / "tables"))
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
