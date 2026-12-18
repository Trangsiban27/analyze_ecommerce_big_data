"""Precompute Week 7 MongoDB read models (`orders_view`, `route_matrix`, `agg_sellers`, `geo_grid`).

Builds four denormalized/pre-aggregated MongoDB collections from Spark DataFrames
over `clean_orders`, `order_features_clean_orders`, `clean_sellers`, `clean_geo_zip`,
and `clean_geo_city`, enriching `orders_view` with real Scenario A `M0` clean
serving probabilities (`risk_score`, `alert`) and ESR compound indexes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
from uuid import uuid4

import numpy as np
import pandas as pd
import xgboost as xgb
from pymongo import ASCENDING, DESCENDING, MongoClient
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.storagelevel import StorageLevel

SPARK_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SPARK_DIR.parent
for _p in (str(SPARK_DIR), str(PROJECT_DIR)):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from features.calibration import apply_platt_array  # noqa: E402
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint  # noqa: E402
from features.transform import FeatureTransformer  # noqa: E402
from child_arrays import explode_valid_items  # noqa: E402
from mapreduce_rdd import ensure_pyspark_python314_compat  # noqa: E402
from repair import normalize_city_col, normalize_zip  # noqa: E402
from spark_session import MONGO_DATABASE, URI, create_spark_session  # noqa: E402

BRAZIL_LAT_MIN = -34.0
BRAZIL_LAT_MAX = 5.5
BRAZIL_LNG_MIN = -74.0
BRAZIL_LNG_MAX = -34.0

ORDERS_VIEW_FIELDS: tuple[str, ...] = (
    "_id",
    "order_id",
    "source_collection",
    "source_run_id",
    "data_version",
    "source_manifest_sha256",
    "feature_run_id",
    "order_status",
    "customer_state",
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
    "review_score",
    "low_score_m0",
    "low_score_m1",
    "main_payment_method",
    "max_installments",
    "risk_score",
    "risk_model_id",
    "risk_bundle_hash",
    "risk_feature_version",
    "risk_data_version",
    "risk_target",
    "risk_population_label",
    "risk_evidence",
    "alert",
)

RISK_POPULATION_LABELS = {
    "M0": "M0 · review 1–2 sao so với 4–5 sao; loại 3 sao",
    "M1": "M1/Y_main · review 1–2 sao so với 3–5 sao",
    "Y_main": "Y_main · review 1–2 sao so với 3–5 sao",
}

SOURCE_MANIFESTS = "source_manifests"
SOURCE_MANIFEST_REGISTRY = "source_manifest_registry"


def _source_approval_state(pointer: dict[str, Any]) -> tuple[str, str]:
    """Accept only the paired pre-review or approved registry states."""
    state = (pointer.get("status"), pointer.get("approval_status"))
    if state not in {("BUILDING", "PENDING_REVIEW"), ("READY", "APPROVED")}:
        raise RuntimeError("Olist source is not in a recognized review state.")
    return state
PRECOMPUTE_OUTPUTS = ("orders_view", "route_matrix", "agg_sellers", "geo_grid")


def _scoring_bundle_hash(
    *,
    source_path: Path,
    model_file_name: str,
    model_bytes: bytes | None,
    preprocess: dict[str, Any],
    threshold_cfg: dict[str, Any],
    metadata: dict[str, Any],
) -> str:
    """Match the API bundle hash so batch scores retain exact scoring lineage."""
    names = ("metadata.json", model_file_name, "preprocess.json", "threshold.json")
    if source_path.is_dir():
        blobs = {
            name: (source_path / name).read_bytes()
            for name in names
            if (source_path / name).is_file()
        }
    else:
        blobs = {
            "metadata.json": json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode(),
            model_file_name: model_bytes if model_bytes is not None else source_path.read_bytes(),
            "preprocess.json": json.dumps(preprocess, sort_keys=True, separators=(",", ":")).encode(),
            "threshold.json": json.dumps(threshold_cfg, sort_keys=True, separators=(",", ":")).encode(),
        }
    hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in blobs.items()}
    canonical = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _scoring_feature_version(
    metadata: dict[str, Any], preprocess: dict[str, Any]
) -> str | None:
    declared = metadata.get("feature_version")
    if isinstance(declared, str) and declared.strip():
        return declared.strip()
    tier = metadata.get("feature_tier") or preprocess.get("preprocess_tier")
    preprocess_version = preprocess.get("version")
    if isinstance(tier, str) and tier.strip() and preprocess_version is not None:
        scenario = metadata.get("scenario") or "A"
        return f"{scenario}:{tier.strip()}@{preprocess_version}"
    return None


def _clean_scalar(val: Any) -> Any:
    """Normalize pandas/numpy scalars into strict Python/BSON-safe values."""
    if val is None:
        return None
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None
        dt = val.to_pydatetime()
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    if isinstance(val, (np.bool_, bool)):
        return bool(val)
    if isinstance(val, np.integer):
        return int(val)
    if isinstance(val, (np.floating, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return val


def _df_to_clean_records(pdf: pd.DataFrame, int_cols: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Convert a pandas DataFrame into MongoDB-safe dicts without NaN or numpy scalars."""
    int_set = set(int_cols)
    records = pdf.to_dict(orient="records")
    cleaned: list[dict[str, Any]] = []
    for row in records:
        doc: dict[str, Any] = {}
        for k, v in row.items():
            c = _clean_scalar(v)
            if c is not None and k in int_set:
                c = int(round(float(c)))
            doc[str(k)] = c
        cleaned.append(doc)
    return cleaned


def _load_serving_scoring_artifacts(models_dir: Path) -> dict[str, Any] | None:
    """Load active Scenario A M0 clean model artifacts for vectorized batch scoring."""
    if not models_dir.is_dir():
        return None

    bundle_dir: Path | None = None
    active_file = models_dir / "active.json"
    if active_file.is_file():
        try:
            active_meta = json.loads(active_file.read_text(encoding="utf-8"))
            candidate = models_dir / str(active_meta.get("active_model", ""))
            if candidate.is_dir():
                bundle_dir = candidate
        except (OSError, ValueError):
            bundle_dir = None

    if bundle_dir is None:
        for sub in sorted(p for p in models_dir.iterdir() if p.is_dir()):
            if (sub / "preprocess.json").is_file() and (sub / "threshold.json").is_file():
                bundle_dir = sub
                break

    if bundle_dir is not None and (bundle_dir / "preprocess.json").is_file():
        preprocess = json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8"))
        threshold_cfg = json.loads((bundle_dir / "threshold.json").read_text(encoding="utf-8"))
        meta_path = bundle_dir / "metadata.json"
        metadata = (
            json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        )
        json_model = bundle_dir / "model.json"
        joblib_model = bundle_dir / "model.joblib"
        if json_model.is_file():
            booster = xgb.Booster()
            booster.load_model(str(json_model))
            return {
                "model_id": str(metadata.get("model_id", bundle_dir.name)),
                "bundle_hash": _scoring_bundle_hash(
                    source_path=bundle_dir,
                    model_file_name="model.json",
                    model_bytes=None,
                    preprocess=preprocess,
                    threshold_cfg=threshold_cfg,
                    metadata=metadata,
                ),
                "preprocess": preprocess,
                "threshold": float(threshold_cfg["threshold"]),
                "data_version": str(
                    threshold_cfg.get("data_version", metadata.get("data_version", "1"))
                ),
                "calibration": threshold_cfg.get("calibration"),
                "metadata": metadata,
                "kind": "xgboost",
                "estimator": booster,
            }
        if joblib_model.is_file():
            import joblib

            return {
                "model_id": str(metadata.get("model_id", bundle_dir.name)),
                "bundle_hash": _scoring_bundle_hash(
                    source_path=bundle_dir,
                    model_file_name="model.joblib",
                    model_bytes=None,
                    preprocess=preprocess,
                    threshold_cfg=threshold_cfg,
                    metadata=metadata,
                ),
                "preprocess": preprocess,
                "threshold": float(threshold_cfg["threshold"]),
                "data_version": str(
                    threshold_cfg.get("data_version", metadata.get("data_version", "1"))
                ),
                "calibration": threshold_cfg.get("calibration"),
                "metadata": metadata,
                "kind": "sklearn",
                "estimator": joblib.load(joblib_model),
            }

    pt_path = models_dir / "best.pt"
    if pt_path.is_file():
        ckpt = load_pt_checkpoint(pt_path)
        if ckpt.get("format_version") == CHECKPOINT_FORMAT_VERSION and isinstance(
            ckpt.get("model_bytes"), (bytes, bytearray)
        ):
            model_file = str(ckpt.get("model_file", "model.json"))
            if model_file.endswith(".json"):
                booster = xgb.Booster()
                booster.load_model(bytearray(ckpt["model_bytes"]))
                return {
                    "model_id": str(ckpt.get("model_id", "best")),
                    "bundle_hash": _scoring_bundle_hash(
                        source_path=models_dir / "best.pt",
                        model_file_name=model_file,
                        model_bytes=bytes(ckpt["model_bytes"]),
                        preprocess=dict(ckpt["preprocess"]),
                        threshold_cfg=dict(ckpt["threshold"]),
                        metadata=dict(ckpt.get("metadata") or {}),
                    ),
                    "preprocess": dict(ckpt["preprocess"]),
                    "threshold": float(ckpt["threshold"]["threshold"]),
                    "data_version": str(
                        ckpt["threshold"].get(
                            "data_version", (ckpt.get("metadata") or {}).get("data_version", "1")
                        )
                    ),
                    "calibration": ckpt["threshold"].get("calibration"),
                    "metadata": dict(ckpt.get("metadata") or {}),
                    "kind": "xgboost",
                    "estimator": booster,
                }
    return None


def score_orders_batch(
    pdf: pd.DataFrame,
    models_dir: Path,
) -> tuple[list[float | None], list[bool | None], dict[str, Any]]:
    """Compute Scenario A M0 clean `risk_score` and `alert` flags for all rows in `pdf`."""
    if pdf.empty:
        return [], [], {"scored": False, "model_id": None, "threshold": None}

    artifacts = _load_serving_scoring_artifacts(models_dir)
    if artifacts is None:
        return (
            [None] * len(pdf),
            [None] * len(pdf),
            {
                "scored": False,
                "model_id": None,
                "bundle_hash": None,
                "feature_version": None,
                "data_version": None,
                "threshold": None,
            },
        )

    transformer = FeatureTransformer(artifacts["preprocess"], scenario="A")
    records = pdf.to_dict(orient="records")
    X_mat = transformer.transform_batch(records)

    if artifacts["kind"] == "xgboost":
        booster: xgb.Booster = artifacts["estimator"]
        dmat = xgb.DMatrix(X_mat, feature_names=transformer.feature_names)
        best_iter_attr = booster.attr("best_iteration")
        if best_iter_attr is not None:
            iter_range: tuple[int, int] | None = (0, int(best_iter_attr) + 1)
        else:
            best_iter_meta = artifacts["metadata"].get("hyperparameters", {}).get("best_iteration")
            iter_range = (0, int(best_iter_meta) + 1) if best_iter_meta is not None else None
        predict_kwargs = {"iteration_range": iter_range} if iter_range is not None else {}
        probs = np.asarray(booster.predict(dmat, **predict_kwargs), dtype=np.float64)
    else:
        raw_probs = artifacts["estimator"].predict_proba(X_mat)
        probs = (
            np.asarray(raw_probs[:, 1], dtype=np.float64)
            if raw_probs.ndim == 2 and raw_probs.shape[1] >= 2
            else np.asarray(raw_probs.reshape(-1), dtype=np.float64)
        )

    probs = apply_platt_array(np.clip(probs, 0.0, 1.0), artifacts.get("calibration"))
    threshold = float(artifacts["threshold"])
    risk_scores = [round(float(p), 6) for p in probs]
    alerts = [bool(p >= threshold) for p in probs]
    target = artifacts["metadata"].get("target")
    return risk_scores, alerts, {
        "scored": True,
        "model_id": artifacts["model_id"],
        "bundle_hash": artifacts["bundle_hash"],
        "feature_version": _scoring_feature_version(
            artifacts["metadata"], artifacts["preprocess"]
        ),
        "data_version": str(
            artifacts["data_version"]
        ),
        "target": target,
        "population_label": (
            artifacts["metadata"].get("population_label")
            or RISK_POPULATION_LABELS.get(str(target))
        ),
        "evidence": artifacts["metadata"].get("evidence") or "LEGACY_RUN",
        "threshold": threshold,
        "calibrated": bool(artifacts.get("calibration")),
        "alert_count": int(sum(1 for a in alerts if a)),
    }


def build_orders_view_df(
    features_df: DataFrame,
    source_collection: str = "clean_orders",
) -> DataFrame:
    """Project `order_features_*` onto the 22 base fields of `orders_view` (before scoring)."""
    return features_df.select(
        F.col("order_id").cast("string").alias("_id"),
        F.col("order_id").cast("string").alias("order_id"),
        F.lit(source_collection).cast("string").alias("source_collection"),
        F.col("order_status").cast("string").alias("order_status"),
        F.col("customer_state").cast("string").alias("customer_state"),
        F.col("purchase_timestamp").alias("purchase_timestamp"),
        F.coalesce(F.col("item_count").cast("int"), F.lit(0)).alias("item_count"),
        F.coalesce(F.col("seller_count").cast("int"), F.lit(0)).alias("seller_count"),
        F.coalesce(F.col("total_price").cast("double"), F.lit(0.0)).alias("total_price"),
        F.coalesce(F.col("total_freight").cast("double"), F.lit(0.0)).alias("total_freight"),
        F.col("max_distance_km").cast("double").alias("max_distance_km"),
        F.col("most_expensive_item_category").cast("string").alias("most_expensive_item_category"),
        F.col("same_state_flag").cast("int").alias("same_state_flag"),
        F.col("est_days").cast("double").alias("est_days"),
        F.col("delivery_days").cast("double").alias("delivery_days"),
        F.col("delay_days").cast("int").alias("delay_days"),
        F.col("is_late").cast("int").alias("is_late"),
        F.col("review_score").cast("int").alias("review_score"),
        F.col("low_score_m0").cast("int").alias("low_score_m0"),
        F.col("low_score_m1").cast("int").alias("low_score_m1"),
        F.col("main_payment_method").cast("string").alias("main_payment_method"),
        F.col("max_installments").cast("int").alias("max_installments"),
        F.col("seller_state").cast("string").alias("seller_state"),
    )


def build_route_matrix_df(
    features_df: DataFrame, source_collection: str | None = None
) -> DataFrame:
    """Aggregate seller_state -> customer_state delivery and rating KPIs."""
    eligible = features_df.filter(
        F.col("seller_state").isNotNull() & F.col("customer_state").isNotNull()
    )
    grouped = eligible.groupBy("seller_state", "customer_state").agg(
        F.count(F.lit(1)).cast("long").alias("order_count"),
        F.round(F.avg("delivery_days"), 2).alias("avg_delivery_days"),
        F.sum(F.when(F.col("is_late").isin(0, 1), 1).otherwise(0)).alias("_eligible_late"),
        F.sum(F.when(F.col("is_late") == 1, 1).otherwise(0)).alias("_late_orders"),
        F.sum(F.when(F.col("review_score").isNotNull(), 1).otherwise(0)).alias("_review_count"),
        F.sum(
            F.when(F.col("review_score").isNotNull() & (F.col("review_score") <= 2), 1).otherwise(0)
        ).alias("_low_reviews"),
    )
    routes = (
        grouped.withColumn(
            "_id",
            F.concat(F.col("seller_state"), F.lit("->"), F.col("customer_state")),
        )
        .withColumn(
            "late_rate_pct",
            F.when(
                F.col("_eligible_late") > 0,
                F.round(F.lit(100.0) * F.col("_late_orders") / F.col("_eligible_late"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "low_rating_rate_pct",
            F.when(
                F.col("_review_count") > 0,
                F.round(F.lit(100.0) * F.col("_low_reviews") / F.col("_review_count"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .select(
            "_id",
            "seller_state",
            "customer_state",
            "order_count",
            "avg_delivery_days",
            "late_rate_pct",
            "low_rating_rate_pct",
        )
        .orderBy(F.col("order_count").desc(), F.col("seller_state").asc(), F.col("customer_state").asc())
    )
    if source_collection:
        routes = routes.withColumn("source_collection", F.lit(source_collection))
    return routes


def build_agg_sellers_df(
    orders_df: DataFrame,
    features_df: DataFrame,
    sellers_df: DataFrame,
) -> DataFrame:
    """Aggregate seller-level volume, revenue, rating, and delivery KPIs."""
    delivered = orders_df.filter(F.lower(F.trim(F.col("order_status"))) == "delivered")
    exploded = (
        explode_valid_items(delivered)
        .select(
            "order_id", "order_item_id", "seller_id",
            F.coalesce(F.col("item_price"), F.lit(0.0)).alias("price"),
        )
        .filter(F.col("seller_id").isNotNull())
    )
    seller_order_agg = exploded.groupBy("seller_id", "order_id").agg(
        F.countDistinct("order_item_id").cast("long").alias("item_count"),
        F.sum("price").alias("gross_revenue"),
    )

    order_meta = features_df.select(
        F.col("order_id").cast("string").alias("order_id"),
        F.col("review_score").cast("double").alias("review_score"),
        F.col("is_late").cast("int").alias("is_late"),
        F.col("delivery_days").cast("double").alias("delivery_days"),
    )
    joined = seller_order_agg.join(order_meta, on="order_id", how="left")

    seller_stats = joined.groupBy("seller_id").agg(
        F.count(F.lit(1)).cast("long").alias("order_count"),
        F.sum("item_count").cast("long").alias("item_count"),
        F.round(F.sum("gross_revenue"), 2).alias("gross_revenue"),
        F.round(F.avg("review_score"), 3).alias("avg_review_score"),
        F.sum(F.when(F.col("review_score").isNotNull(), 1).otherwise(0)).alias("_review_count"),
        F.sum(
            F.when(F.col("review_score").isNotNull() & (F.col("review_score") <= 2), 1).otherwise(0)
        ).alias("_low_reviews"),
        F.sum(F.when(F.col("is_late").isin(0, 1), 1).otherwise(0)).alias("_eligible_late"),
        F.sum(F.when(F.col("is_late") == 1, 1).otherwise(0)).alias("_late_orders"),
        F.round(F.avg("delivery_days"), 2).alias("avg_delivery_days"),
    )

    seller_meta = sellers_df.select(
        F.col("_id").cast("string").alias("seller_id"),
        F.col("state").cast("string").alias("seller_state"),
        F.col("city").cast("string").alias("seller_city"),
    )

    return (
        seller_stats.join(F.broadcast(seller_meta), on="seller_id", how="left")
        .withColumn("_id", F.col("seller_id"))
        .withColumn(
            "low_rating_rate_pct",
            F.when(
                F.col("_review_count") > 0,
                F.round(F.lit(100.0) * F.col("_low_reviews") / F.col("_review_count"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "late_rate_pct",
            F.when(
                F.col("_eligible_late") > 0,
                F.round(F.lit(100.0) * F.col("_late_orders") / F.col("_eligible_late"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .select(
            "_id",
            "seller_id",
            "seller_state",
            "seller_city",
            "order_count",
            "item_count",
            "gross_revenue",
            "avg_review_score",
            "low_rating_rate_pct",
            "late_rate_pct",
            "avg_delivery_days",
        )
        .orderBy(F.col("order_count").desc(), F.col("seller_id").desc())
    )


def build_geo_grid_df(
    features_df: DataFrame,
    orders_df: DataFrame,
    geo_zip_df: DataFrame,
    geo_city_df: DataFrame | None = None,
    bin_size: float = 0.5,
) -> DataFrame:
    """Aggregate delivered orders into 0.5-degree `(lat_bin, lng_bin)` spatial buckets."""
    cust_city_df = orders_df.select(
        F.col("order_id").cast("string").alias("order_id"),
        F.col("customer.city").cast("string").alias("customer_city"),
    )
    geo_zip_lookup = geo_zip_df.select(
        normalize_zip(F.col("zip_code_prefix")).alias("_gz_zip"),
        F.col("location.coordinates").getItem(1).cast("double").alias("_gz_lat"),
        F.col("location.coordinates").getItem(0).cast("double").alias("_gz_lng"),
        F.trim(F.col("state").cast("string")).alias("_gz_state"),
    )
    state_centroids = geo_zip_lookup.filter(
        F.col("_gz_state").isNotNull() & F.col("_gz_lat").isNotNull() & F.col("_gz_lng").isNotNull()
    ).groupBy(F.col("_gz_state").alias("_gs_state")).agg(
        F.avg("_gz_lat").alias("_gs_lat"),
        F.avg("_gz_lng").alias("_gs_lng"),
    )

    base = (
        features_df.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.col("customer_state").cast("string").alias("customer_state"),
            normalize_zip(F.col("customer_zip_code_prefix")).alias("_zip_key"),
            F.coalesce(F.col("total_price").cast("double"), F.lit(0.0)).alias("total_price"),
            F.coalesce(F.col("total_freight").cast("double"), F.lit(0.0)).alias("total_freight"),
            F.col("review_score").cast("double").alias("review_score"),
            F.col("is_late").cast("int").alias("is_late"),
            F.col("delivery_days").cast("double").alias("delivery_days"),
        )
        .join(cust_city_df, on="order_id", how="left")
        .join(F.broadcast(geo_zip_lookup), F.col("_zip_key") == F.col("_gz_zip"), "left")
        .join(F.broadcast(state_centroids), F.col("customer_state") == F.col("_gs_state"), "left")
    )

    lat_candidates: list[Column] = [F.col("_gz_lat")]
    lng_candidates: list[Column] = [F.col("_gz_lng")]

    if geo_city_df is not None:
        city_lookup = geo_city_df.select(
            F.trim(F.col("state").cast("string")).alias("_gc_state"),
            normalize_city_col(F.col("city")).alias("_gc_city"),
            F.col("location.coordinates").getItem(1).cast("double").alias("_gc_lat"),
            F.col("location.coordinates").getItem(0).cast("double").alias("_gc_lng"),
        )
        base = (
            base.withColumn("_cust_city_norm", normalize_city_col(F.col("customer_city")))
            .join(
                F.broadcast(city_lookup),
                (F.col("customer_state") == F.col("_gc_state"))
                & (F.col("_cust_city_norm") == F.col("_gc_city")),
                "left",
            )
        )
        lat_candidates.append(F.col("_gc_lat"))
        lng_candidates.append(F.col("_gc_lng"))

    lat_candidates.append(F.col("_gs_lat"))
    lng_candidates.append(F.col("_gs_lng"))

    with_coords = (
        base.withColumn("lat", F.coalesce(*lat_candidates))
        .withColumn("lng", F.coalesce(*lng_candidates))
        .filter(
            F.col("lat").between(BRAZIL_LAT_MIN, BRAZIL_LAT_MAX)
            & F.col("lng").between(BRAZIL_LNG_MIN, BRAZIL_LNG_MAX)
        )
        .withColumn("lat_bin", F.round(F.floor(F.col("lat") / F.lit(bin_size)) * F.lit(bin_size), 4))
        .withColumn("lng_bin", F.round(F.floor(F.col("lng") / F.lit(bin_size)) * F.lit(bin_size), 4))
    )

    state_counts = with_coords.filter(F.col("customer_state").isNotNull()).groupBy(
        "lat_bin", "lng_bin", "customer_state"
    ).agg(F.count(F.lit(1)).alias("_st_cnt"))
    dom_win = Window.partitionBy("lat_bin", "lng_bin").orderBy(
        F.col("_st_cnt").desc(), F.col("customer_state").asc()
    )
    dominant_states = (
        state_counts.withColumn("_rn", F.row_number().over(dom_win))
        .filter(F.col("_rn") == 1)
        .select("lat_bin", "lng_bin", F.col("customer_state").alias("dominant_state"))
    )

    agg = with_coords.groupBy("lat_bin", "lng_bin").agg(
        F.count(F.lit(1)).cast("long").alias("order_count"),
        F.round(F.sum("total_price"), 2).alias("total_price"),
        F.round(F.sum(F.col("total_price") + F.col("total_freight")), 2).alias("total_revenue"),
        F.round(F.avg("review_score"), 3).alias("avg_review_score"),
        F.sum(F.when(F.col("review_score").isNotNull(), 1).otherwise(0)).alias("_review_count"),
        F.sum(
            F.when(F.col("review_score").isNotNull() & (F.col("review_score") <= 2), 1).otherwise(0)
        ).alias("_low_reviews"),
        F.sum(F.when(F.col("is_late").isin(0, 1), 1).otherwise(0)).alias("_eligible_late"),
        F.sum(F.when(F.col("is_late") == 1, 1).otherwise(0)).alias("_late_orders"),
        F.round(F.avg("delivery_days"), 2).alias("avg_delivery_days"),
    )

    return (
        agg.join(dominant_states, on=["lat_bin", "lng_bin"], how="left")
        .withColumn("_id", F.format_string("%.2f_%.2f", F.col("lat_bin"), F.col("lng_bin")))
        .withColumn("lat_center", F.round(F.col("lat_bin") + F.lit(bin_size / 2.0), 4))
        .withColumn("lng_center", F.round(F.col("lng_bin") + F.lit(bin_size / 2.0), 4))
        .withColumn(
            "low_rating_rate_pct",
            F.when(
                F.col("_review_count") > 0,
                F.round(F.lit(100.0) * F.col("_low_reviews") / F.col("_review_count"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "late_rate_pct",
            F.when(
                F.col("_eligible_late") > 0,
                F.round(F.lit(100.0) * F.col("_late_orders") / F.col("_eligible_late"), 2),
            ).otherwise(F.lit(None).cast("double")),
        )
        .select(
            "_id",
            "lat_bin",
            "lng_bin",
            "lat_center",
            "lng_center",
            "dominant_state",
            "order_count",
            "total_price",
            "total_revenue",
            "avg_review_score",
            "low_rating_rate_pct",
            "late_rate_pct",
            "avg_delivery_days",
        )
        .orderBy(F.col("order_count").desc(), F.col("lat_bin").asc(), F.col("lng_bin").asc())
    )


def _replace_mongo_collection(
    db: Any,
    collection_name: str,
    records: list[dict[str, Any]],
    indexes: Sequence[tuple[list[tuple[str, int]], dict[str, Any]]],
    batch_size: int = 5_000,
) -> int:
    """Replace a precomputed MongoDB view collection cleanly and rebuild its ESR indexes."""
    coll = db[collection_name]
    coll.drop()
    if records:
        for idx in range(0, len(records), batch_size):
            coll.insert_many(records[idx : idx + batch_size], ordered=False)
    for keys, opts in indexes:
        coll.create_index(keys, **opts)
    return len(records)


def _claim_precompute_source(
    db: Any,
    *,
    variant: str,
    features_collection: str,
) -> dict[str, Any]:
    """Claim the registered raw/clean feature run before building shared read models."""
    registry = db[SOURCE_MANIFEST_REGISTRY]
    pointer = registry.find_one({"_id": "olist"})
    if not isinstance(pointer, dict):
        raise RuntimeError("Olist source registry is unavailable; refusing precompute.")

    source_run_id = pointer.get("run_id")
    data_version = pointer.get("data_version")
    manifest_sha256 = pointer.get("source_manifest_sha256")
    base_stage = pointer.get("stage_status")
    source_status, approval_status = _source_approval_state(pointer)
    allowed_stages = {"RAW_READY", "REPAIRED"} if variant == "raw" else {"REPAIRED"}
    if (
        pointer.get("scope") != "RAW_DATASET"
        or base_stage not in allowed_stages
        or not isinstance(source_run_id, str)
        or not isinstance(data_version, str)
        or not isinstance(manifest_sha256, str)
    ):
        raise RuntimeError(f"Olist registry is not ready for {variant} precompute.")

    manifest = db[SOURCE_MANIFESTS].find_one(
        {
            "_id": source_run_id,
            "build_status": "READY",
            "scope": "RAW_DATASET",
            "data_version": data_version,
            "approval_status": approval_status,
            "source_manifest_sha256": manifest_sha256,
        }
    )
    raw_counts = manifest.get("output_collection_counts") if isinstance(manifest, dict) else None
    if (
        not isinstance(manifest, dict)
        or manifest.get("output_collections")
        != ["orders", "products", "sellers", "geo_zip", "geolocation_raw"]
        or not isinstance(raw_counts, dict)
        or raw_counts != pointer.get("output_collection_counts")
    ):
        raise RuntimeError("The current READY raw source manifest is missing or inconsistent.")

    feature_record = pointer.get("feature_outputs", {}).get(variant)
    expected_feature_collection = (
        "order_features_orders" if variant == "raw" else "order_features_clean_orders"
    )
    if (
        not isinstance(feature_record, dict)
        or feature_record.get("run_id") != source_run_id
        or feature_record.get("data_version") != data_version
        or feature_record.get("source_manifest_sha256") != manifest_sha256
        or feature_record.get("source_collection")
        != ("orders" if variant == "raw" else "clean_orders")
        or feature_record.get("output_collection") != expected_feature_collection
        or features_collection != expected_feature_collection
        or not isinstance(feature_record.get("feature_run_id"), str)
        or type(feature_record.get("row_count")) is not int
        or not isinstance(feature_record.get("feature_code_sha256"), str)
        or (
            variant == "clean"
            and feature_record.get("repair_run_id") != pointer.get("repair_run_id")
        )
    ):
        raise RuntimeError("A current, lineage-matched feature output is required for precompute.")

    if variant == "raw":
        source_collections = ("orders", "sellers", "geo_zip")
        source_counts = raw_counts
        repair_run_id = None
    else:
        source_collections = (
            "clean_orders",
            "clean_sellers",
            "clean_geo_zip",
            "clean_geo_city",
        )
        source_counts = pointer.get("repair_output_collection_counts")
        repair_run_id = pointer.get("repair_run_id")
        if (
            not isinstance(source_counts, dict)
            or not isinstance(repair_run_id, str)
            or not isinstance(pointer.get("repair_code_sha256"), str)
        ):
            raise RuntimeError("Repaired source lineage is missing for clean precompute.")

    if any(type(source_counts.get(name)) is not int for name in source_collections):
        raise RuntimeError("Precompute source collection counts are incomplete.")

    for name in source_collections:
        expected = source_counts[name]
        total = int(db[name].count_documents({}))
        matching = int(
            db[name].count_documents(
                {"source_run_id": source_run_id, "data_version": data_version}
            )
        )
        if total != expected or matching != total:
            raise RuntimeError(f"Precompute input {name!r} does not match the current source run.")

    feature_collection = db[expected_feature_collection]
    feature_total = int(feature_collection.count_documents({}))
    feature_matching = int(
        feature_collection.count_documents(
            {
                "source_run_id": source_run_id,
                "data_version": data_version,
                "source_manifest_sha256": manifest_sha256,
                "feature_run_id": feature_record["feature_run_id"],
            }
        )
    )
    if feature_total != feature_record["row_count"] or feature_matching != feature_total:
        raise RuntimeError("Feature collection changed after its registry output was published.")

    precompute_run_id = uuid4().hex
    claimed = registry.update_one(
        {
            "_id": "olist",
            "status": source_status,
            "scope": "RAW_DATASET",
            "approval_status": approval_status,
            "stage_status": base_stage,
            "run_id": source_run_id,
            "data_version": data_version,
            "source_manifest_sha256": manifest_sha256,
            f"feature_outputs.{variant}.run_id": source_run_id,
            f"feature_outputs.{variant}.data_version": data_version,
            f"feature_outputs.{variant}.source_manifest_sha256": manifest_sha256,
            f"feature_outputs.{variant}.feature_run_id": feature_record["feature_run_id"],
            "writer_lock_owner": {"$exists": False},
        },
        {
            "$set": {
                "stage_status": "PRECOMPUTE_BUILDING",
                "writer_lock_owner": precompute_run_id,
                "writer_lock_acquired_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            },
        },
    )
    if claimed.matched_count != 1:
        raise RuntimeError("Olist source changed or another writer holds the lock; refusing precompute.")

    return {
        "source_run_id": source_run_id,
        "precompute_run_id": precompute_run_id,
        "data_version": data_version,
        "source_manifest_sha256": manifest_sha256,
        "source_status": source_status,
        "approval_status": approval_status,
        "feature_run_id": feature_record["feature_run_id"],
        "feature_collection": expected_feature_collection,
        "feature_row_count": feature_record["row_count"],
        "feature_code_sha256": feature_record["feature_code_sha256"],
        "variant": variant,
        "base_stage": base_stage,
        "source_collections": source_collections,
        "source_counts": source_counts,
        "repair_run_id": repair_run_id,
    }


def _read_precompute_input(
    spark: SparkSession,
    collection: str,
    database: str,
    context: dict[str, Any],
    expected_count: int,
    *,
    is_feature: bool = False,
) -> DataFrame:
    """Read one collection and retain only rows bound to the claimed source run."""
    dataframe = (
        spark.read.format("mongodb")
        .option("database", database)
        .option("collection", collection)
        .option("sampleSize", 20_000)
        .load()
    )
    required = {"source_run_id", "data_version"}
    if is_feature:
        required.update({"source_manifest_sha256", "feature_run_id"})
    if not required.issubset(dataframe.columns):
        raise RuntimeError(f"Precompute input {collection!r} is missing lineage columns.")
    predicate = (
        (F.col("source_run_id") == F.lit(context["source_run_id"]))
        & (F.col("data_version") == F.lit(context["data_version"]))
    )
    if is_feature:
        predicate = (
            predicate
            & (F.col("source_manifest_sha256") == F.lit(context["source_manifest_sha256"]))
            & (F.col("feature_run_id") == F.lit(context["feature_run_id"]))
        )
    current = dataframe.filter(predicate)
    actual_count = current.count()
    if actual_count != expected_count:
        raise RuntimeError(
            f"Precompute input {collection!r} has {actual_count} current rows; expected {expected_count}."
        )
    return current


def _stamp_precompute_lineage(dataframe: DataFrame, context: dict[str, Any]) -> DataFrame:
    return (
        dataframe.withColumn("source_run_id", F.lit(context["source_run_id"]))
        .withColumn("data_version", F.lit(context["data_version"]))
        .withColumn("source_manifest_sha256", F.lit(context["source_manifest_sha256"]))
        .withColumn("feature_run_id", F.lit(context["feature_run_id"]))
    )


def _verify_precompute_outputs(
    db: Any,
    output_counts: dict[str, int],
    context: dict[str, Any],
) -> None:
    lineage = {
        "source_run_id": context["source_run_id"],
        "data_version": context["data_version"],
        "source_manifest_sha256": context["source_manifest_sha256"],
        "feature_run_id": context["feature_run_id"],
    }
    for name in PRECOMPUTE_OUTPUTS:
        total = int(db[name].count_documents({}))
        matching = int(db[name].count_documents(lineage))
        if total != output_counts[name] or matching != total:
            raise RuntimeError(f"Precompute output {name!r} does not match the current source lineage.")


def _release_precompute_claim(db: Any, context: dict[str, Any]) -> None:
    result = db[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": context["source_status"],
            "scope": "RAW_DATASET",
            "approval_status": context["approval_status"],
            "stage_status": "PRECOMPUTE_BUILDING",
            "run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            f"feature_outputs.{context['variant']}.feature_run_id": context["feature_run_id"],
            "writer_lock_owner": context["precompute_run_id"],
        },
        {
            "$set": {
                "stage_status": context["base_stage"],
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {"writer_lock_owner": "", "writer_lock_acquired_at": ""},
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Precompute lock could not be safely released; registry remains unavailable.")


def _invalidate_precompute_outputs(db: Any, context: dict[str, Any]) -> None:
    result = db[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": context["source_status"],
            "scope": "RAW_DATASET",
            "approval_status": context["approval_status"],
            "stage_status": "PRECOMPUTE_BUILDING",
            "run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            f"feature_outputs.{context['variant']}.feature_run_id": context["feature_run_id"],
            "writer_lock_owner": context["precompute_run_id"],
        },
        {
            "$unset": {"precompute_outputs": ""},
            "$set": {"updated_at": datetime.now(timezone.utc)},
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Precompute output pointer could not be invalidated under the claimed lock.")


def _publish_precompute_ready(
    db: Any,
    context: dict[str, Any],
    output_counts: dict[str, int],
) -> None:
    record = {
        "run_id": context["source_run_id"],
        "data_version": context["data_version"],
        "source_manifest_sha256": context["source_manifest_sha256"],
        "feature_run_id": context["feature_run_id"],
        "feature_code_sha256": context["feature_code_sha256"],
        "precompute_run_id": context["precompute_run_id"],
        "repair_run_id": context["repair_run_id"],
        "variant": context["variant"],
        "output_collection_counts": output_counts,
        "precompute_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "ready_at": datetime.now(timezone.utc),
    }
    result = db[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": context["source_status"],
            "scope": "RAW_DATASET",
            "approval_status": context["approval_status"],
            "stage_status": "PRECOMPUTE_BUILDING",
            "run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            f"feature_outputs.{context['variant']}.feature_run_id": context["feature_run_id"],
            "writer_lock_owner": context["precompute_run_id"],
        },
        {
            "$set": {
                "stage_status": context["base_stage"],
                "precompute_outputs": record,
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {"writer_lock_owner": "", "writer_lock_acquired_at": ""},
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Current Olist source changed before precompute output could be published.")


def run_precompute(
    *,
    mongo_uri: str = URI,
    database: str = MONGO_DATABASE,
    orders_collection: str = "clean_orders",
    features_collection: str = "order_features_clean_orders",
    sellers_collection: str | None = None,
    geo_zip_collection: str | None = None,
    geo_city_collection: str | None = None,
    models_dir: Path = PROJECT_DIR / "04_ml" / "models",
    write_mongo: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Compute all 4 precomputed read models via Spark and optionally persist to MongoDB."""
    supported_pairs = {
        ("orders", "order_features_orders"),
        ("clean_orders", "order_features_clean_orders"),
    }
    if (orders_collection, features_collection) not in supported_pairs:
        raise ValueError("orders and feature collections must use one matching Olist source pair")
    variant = "raw" if orders_collection == "orders" else "clean"
    expected_dimensions = (
        ("sellers", "geo_zip", None)
        if variant == "raw"
        else ("clean_sellers", "clean_geo_zip", "clean_geo_city")
    )
    supplied_dimensions = (sellers_collection, geo_zip_collection, geo_city_collection)
    if any(
        supplied is not None and supplied != expected
        for supplied, expected in zip(supplied_dimensions, expected_dimensions)
    ):
        raise ValueError("Seller and geo collections must match the selected Olist source pair.")
    sellers_collection, geo_zip_collection, geo_city_collection = expected_dimensions

    t0 = time.perf_counter()
    ensure_pyspark_python314_compat()
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000)
    context = None
    lock_active = False
    try:
        client.admin.command("ping")
        db = client[database]
        context = _claim_precompute_source(
            db, variant=variant, features_collection=features_collection
        )
        lock_active = True
        context["expected_source_counts"] = {
            name: context["source_counts"][name] for name in context["source_collections"]
        }
        spark = create_spark_session(
            "olist-precompute-views", mongo_uri=mongo_uri,
        )
        try:
            spark.conf.set("spark.mongodb.read.connection.uri", mongo_uri)
            spark.conf.set("spark.mongodb.write.connection.uri", mongo_uri)
            features_df = _read_precompute_input(
                spark,
                features_collection,
                database,
                context,
                context["feature_row_count"],
                is_feature=True,
            ).persist(StorageLevel.MEMORY_AND_DISK)
            orders_df = _read_precompute_input(
                spark,
                orders_collection,
                database,
                context,
                context["expected_source_counts"][orders_collection],
            ).persist(StorageLevel.MEMORY_AND_DISK)
            sellers_df = _read_precompute_input(
                spark,
                sellers_collection,
                database,
                context,
                context["expected_source_counts"][sellers_collection],
            )
            geo_zip_df = _read_precompute_input(
                spark,
                geo_zip_collection,
                database,
                context,
                context["expected_source_counts"][geo_zip_collection],
            )
            geo_city_df: DataFrame | None = None
            if geo_city_collection is not None:
                geo_city_df = _read_precompute_input(
                    spark,
                    geo_city_collection,
                    database,
                    context,
                    context["expected_source_counts"][geo_city_collection],
                )

            orders_view_sdf = build_orders_view_df(
                features_df, source_collection=orders_collection
            )
            route_matrix_sdf = build_route_matrix_df(
                features_df, source_collection=orders_collection
            )
            agg_sellers_sdf = build_agg_sellers_df(orders_df, features_df, sellers_df)
            geo_grid_sdf = build_geo_grid_df(
                features_df, orders_df, geo_zip_df, geo_city_df=geo_city_df
            )

            if dry_run:
                summary = {
                    "dry_run": True,
                    "write_mongo": False,
                    "source_run_id": context["source_run_id"],
                    "data_version": context["data_version"],
                    "variant": variant,
                    "counts": {
                        "orders_view": int(orders_view_sdf.count()),
                        "route_matrix": int(route_matrix_sdf.count()),
                        "agg_sellers": int(agg_sellers_sdf.count()),
                        "geo_grid": int(geo_grid_sdf.count()),
                    },
                    "elapsed_seconds": round(time.perf_counter() - t0, 2),
                }
                _release_precompute_claim(db, context)
                lock_active = False
                return summary

            orders_pdf = orders_view_sdf.toPandas()
            risk_scores, alerts, scoring_info = score_orders_batch(orders_pdf, models_dir=models_dir)
            orders_pdf["risk_score"] = risk_scores
            orders_pdf["risk_model_id"] = scoring_info.get("model_id")
            orders_pdf["risk_bundle_hash"] = scoring_info.get("bundle_hash")
            orders_pdf["risk_feature_version"] = scoring_info.get("feature_version")
            orders_pdf["risk_data_version"] = scoring_info.get("data_version")
            orders_pdf["risk_target"] = scoring_info.get("target")
            orders_pdf["risk_population_label"] = scoring_info.get("population_label")
            orders_pdf["risk_evidence"] = scoring_info.get("evidence")
            orders_pdf["alert"] = alerts
            orders_pdf["source_run_id"] = context["source_run_id"]
            orders_pdf["data_version"] = context["data_version"]
            orders_pdf["source_manifest_sha256"] = context["source_manifest_sha256"]
            orders_pdf["feature_run_id"] = context["feature_run_id"]
            orders_pdf = orders_pdf[list(ORDERS_VIEW_FIELDS)]

            lineage_frames = {
                "route": _stamp_precompute_lineage(route_matrix_sdf, context),
                "sellers": _stamp_precompute_lineage(agg_sellers_sdf, context),
                "geo_grid": _stamp_precompute_lineage(geo_grid_sdf, context),
            }
            route_pdf = lineage_frames["route"].toPandas()
            sellers_pdf = lineage_frames["sellers"].toPandas()
            geo_grid_pdf = lineage_frames["geo_grid"].toPandas()
        finally:
            spark.stop()

        orders_records = _df_to_clean_records(
            orders_pdf,
            int_cols=(
                "item_count",
                "seller_count",
                "same_state_flag",
                "delay_days",
                "is_late",
                "review_score",
                "low_score_m0",
                "low_score_m1",
                "max_installments",
            ),
        )
        route_records = _df_to_clean_records(route_pdf, int_cols=("order_count",))
        seller_records = _df_to_clean_records(sellers_pdf, int_cols=("order_count", "item_count"))
        grid_records = _df_to_clean_records(geo_grid_pdf, int_cols=("order_count",))
        output_counts = {
            "orders_view": len(orders_records),
            "route_matrix": len(route_records),
            "agg_sellers": len(seller_records),
            "geo_grid": len(grid_records),
        }

        if write_mongo:
            _invalidate_precompute_outputs(db, context)
            lineage_index = [
                ("source_run_id", ASCENDING),
                ("data_version", ASCENDING),
                ("feature_run_id", ASCENDING),
            ]
            _replace_mongo_collection(
                db,
                "orders_view",
                orders_records,
                indexes=[
                    (
                        [
                            ("customer_state", ASCENDING),
                            ("purchase_timestamp", DESCENDING),
                            ("_id", DESCENDING),
                        ],
                        {},
                    ),
                    (
                        [
                            ("review_score", ASCENDING),
                            ("purchase_timestamp", DESCENDING),
                            ("_id", DESCENDING),
                        ],
                        {},
                    ),
                    ([("order_id", ASCENDING)], {"unique": True}),
                    ([("purchase_timestamp", DESCENDING), ("_id", DESCENDING)], {}),
                    (lineage_index, {}),
                ],
            )
            _replace_mongo_collection(
                db,
                "route_matrix",
                route_records,
                indexes=[
                    ([("order_count", DESCENDING)], {}),
                    ([("seller_state", ASCENDING), ("customer_state", ASCENDING)], {"unique": True}),
                    (lineage_index, {}),
                ],
            )
            _replace_mongo_collection(
                db,
                "agg_sellers",
                seller_records,
                indexes=[
                    ([("order_count", DESCENDING), ("seller_id", DESCENDING)], {}),
                    ([("seller_state", ASCENDING), ("order_count", DESCENDING)], {}),
                    ([("seller_id", ASCENDING)], {"unique": True}),
                    (lineage_index, {}),
                ],
            )
            _replace_mongo_collection(
                db,
                "geo_grid",
                grid_records,
                indexes=[
                    ([("order_count", DESCENDING)], {}),
                    ([("dominant_state", ASCENDING), ("order_count", DESCENDING)], {}),
                    ([("lat_bin", ASCENDING), ("lng_bin", ASCENDING)], {"unique": True}),
                    (lineage_index, {}),
                ],
            )
            _verify_precompute_outputs(db, output_counts, context)
            _publish_precompute_ready(db, context, output_counts)
            lock_active = False
        else:
            _release_precompute_claim(db, context)
            lock_active = False

        return {
            "dry_run": False,
            "write_mongo": bool(write_mongo),
            "database": database,
            "source_run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "variant": variant,
            "scoring": scoring_info,
            "counts": output_counts,
            "elapsed_seconds": round(time.perf_counter() - t0, 2),
        }
    finally:
        if lock_active and context is not None:
            try:
                _release_precompute_claim(db, context)
            except Exception as cleanup_exc:
                active_exception = sys.exception()
                if active_exception is None:
                    raise
                active_exception.add_note(
                    f"Precompute registry lock cleanup failed: {type(cleanup_exc).__name__}."
                )
        client.close()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Precompute MongoDB read models (orders_view, route_matrix, agg_sellers, geo_grid)."
    )
    parser.add_argument("--mongo-uri", default=URI, help="MongoDB URI.")
    parser.add_argument("--database", default=MONGO_DATABASE, help="MongoDB database name.")
    parser.add_argument("--orders-collection", default="clean_orders")
    parser.add_argument("--features-collection", default="order_features_clean_orders")
    parser.add_argument("--models-dir", type=Path, default=PROJECT_DIR / "04_ml" / "models")
    parser.add_argument(
        "--write-mongo",
        action="store_true",
        help="Persist precomputed collections and ESR indexes to MongoDB.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate Spark aggregations and print counts without writing MongoDB.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    summary = run_precompute(
        mongo_uri=args.mongo_uri,
        database=args.database,
        orders_collection=args.orders_collection,
        features_collection=args.features_collection,
        models_dir=args.models_dir,
        write_mongo=args.write_mongo,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
