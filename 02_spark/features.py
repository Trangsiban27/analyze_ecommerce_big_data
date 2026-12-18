"""Build order-level modeling features from an orders MongoDB collection."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pymongo import MongoClient
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.storagelevel import StorageLevel

from child_arrays import explode_valid_items, explode_valid_payments
from repair import normalize_city_col, normalize_zip
from spark_session import MONGO_DATABASE, URI, create_spark_session, read

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "output"
EARTH_RADIUS_KM = 6371.0088
VALID_VARIANTS = ("raw", "clean")
SOURCE_MANIFESTS = "source_manifests"
SOURCE_MANIFEST_REGISTRY = "source_manifest_registry"
RAW_FEATURE_INPUTS = ("orders", "products", "sellers", "geo_zip")
RAW_SOURCE_COLLECTIONS = (*RAW_FEATURE_INPUTS, "geolocation_raw")
CLEAN_FEATURE_INPUTS = (
    "clean_orders",
    "clean_products",
    "clean_sellers",
    "clean_geo_zip",
    "clean_geo_city",
)


def _source_approval_state(pointer: dict[str, Any]) -> tuple[str, str]:
    """Accept only the paired pre-review or approved registry states."""
    state = (pointer.get("status"), pointer.get("approval_status"))
    if state not in {("BUILDING", "PENDING_REVIEW"), ("READY", "APPROVED")}:
        raise RuntimeError("Olist source is not in a recognized review state.")
    return state


def _parquet_artifact_sha256(path: Path) -> str:
    """Hash a Parquet file or Spark output directory through a canonical file manifest."""
    files = [path] if path.is_file() else sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise ValueError(f"Feature Parquet artifact is missing or empty: {path}")
    entries = []
    for file_path in files:
        relative = file_path.name if path.is_file() else file_path.relative_to(path).as_posix()
        file_digest = hashlib.sha256()
        with file_path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                file_digest.update(chunk)
        entries.append({
            "path": relative,
            "size_bytes": file_path.stat().st_size,
            "sha256": file_digest.hexdigest(),
        })
    manifest = json.dumps(entries, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()


def _claim_feature_source(database: Any, variant: str) -> dict[str, Any]:
    """Claim the current Olist source while a raw or clean feature set is rebuilt."""
    registry = database[SOURCE_MANIFEST_REGISTRY]
    pointer = registry.find_one({"_id": "olist"})
    if not isinstance(pointer, dict):
        raise RuntimeError("Olist source registry is unavailable; refusing feature extraction.")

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
        raise RuntimeError(
            f"Olist registry is not ready for {variant} feature extraction."
        )

    manifest = database[SOURCE_MANIFESTS].find_one(
        {
            "_id": source_run_id,
            "build_status": "READY",
            "scope": "RAW_DATASET",
            "data_version": data_version,
            "approval_status": approval_status,
            "source_manifest_sha256": manifest_sha256,
        }
    )
    output_collections = manifest.get("output_collections") if isinstance(manifest, dict) else None
    if not isinstance(manifest, dict) or not isinstance(output_collections, list) or set(
        output_collections
    ) != {"orders", "products", "sellers", "geo_zip", "geolocation_raw"}:
        raise RuntimeError("The current READY raw source manifest is missing or incomplete.")
    raw_counts = manifest.get("output_collection_counts")
    if (
        not isinstance(raw_counts, dict)
        or raw_counts != pointer.get("output_collection_counts")
        or any(type(raw_counts.get(name)) is not int for name in RAW_SOURCE_COLLECTIONS)
    ):
        raise RuntimeError("Raw source manifest counts are incomplete or inconsistent.")

    if variant == "clean":
        expected_counts = pointer.get("repair_output_collection_counts")
        required_inputs = CLEAN_FEATURE_INPUTS
        if (
            not isinstance(expected_counts, dict)
            or any(type(expected_counts.get(name)) is not int for name in required_inputs)
            or not isinstance(pointer.get("repair_run_id"), str)
            or not isinstance(pointer.get("repair_code_sha256"), str)
        ):
            raise RuntimeError("The current repaired source lineage is incomplete.")
    else:
        expected_counts = raw_counts
        required_inputs = RAW_FEATURE_INPUTS

    for name in required_inputs:
        expected = expected_counts[name]
        total = int(database[name].count_documents({}))
        matching = int(
            database[name].count_documents(
                {"source_run_id": source_run_id, "data_version": data_version}
            )
        )
        if total != expected or matching != total:
            raise RuntimeError(f"Feature input {name!r} does not match the current source run.")

    feature_run_id = uuid4().hex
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
            "writer_lock_owner": {"$exists": False},
        },
        {
            "$set": {
                "stage_status": "FEATURE_BUILDING",
                "writer_lock_owner": feature_run_id,
                "writer_lock_acquired_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {
                f"feature_outputs.{variant}": "",
                "precompute_outputs": "",
            },
        },
    )
    if claimed.matched_count != 1:
        raise RuntimeError("Olist source changed or another writer holds the lock; refusing feature extraction.")

    return {
        "source_run_id": source_run_id,
        "feature_run_id": feature_run_id,
        "data_version": data_version,
        "source_manifest_sha256": manifest_sha256,
        "source_status": source_status,
        "approval_status": approval_status,
        "source_collection": "orders" if variant == "raw" else "clean_orders",
        "variant": variant,
        "base_stage": base_stage,
        "expected_input_counts": expected_counts,
        "repair_run_id": pointer.get("repair_run_id") if variant == "clean" else None,
    }


def _release_feature_claim(database: Any, context: dict[str, Any]) -> None:
    result = database[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": context["source_status"],
            "scope": "RAW_DATASET",
            "approval_status": context["approval_status"],
            "stage_status": "FEATURE_BUILDING",
            "run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            "writer_lock_owner": context["feature_run_id"],
        },
        {
            "$set": {"stage_status": context["base_stage"], "updated_at": datetime.now(timezone.utc)},
            "$unset": {"writer_lock_owner": "", "writer_lock_acquired_at": ""},
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Feature build failed and its registry lock could not be safely released.")


def _filter_feature_input(
    dataframe: DataFrame,
    collection: str,
    context: dict[str, Any],
) -> DataFrame:
    if not {"source_run_id", "data_version"}.issubset(dataframe.columns):
        raise RuntimeError(f"Feature input {collection!r} is missing provenance columns.")
    current = dataframe.filter(
        (F.col("source_run_id") == F.lit(context["source_run_id"]))
        & (F.col("data_version") == F.lit(context["data_version"]))
    )
    expected = context["expected_input_counts"][collection]
    actual = current.count()
    if actual != expected:
        raise RuntimeError(
            f"Feature input {collection!r} has {actual} rows for this source run; expected {expected}."
        )
    return current


def _verify_feature_output(
    database: Any,
    output_collection: str,
    row_count: int,
    context: dict[str, Any],
) -> None:
    total = int(database[output_collection].count_documents({}))
    matching = int(
        database[output_collection].count_documents(
            {
                "source_run_id": context["source_run_id"],
                "data_version": context["data_version"],
                "feature_run_id": context["feature_run_id"],
                "source_manifest_sha256": context["source_manifest_sha256"],
            }
        )
    )
    if total != row_count or matching != total:
        raise RuntimeError("Feature Mongo output does not match the current source run and row count.")


def _feature_pipeline_sha256() -> str:
    """Hash the feature module and directly imported project modules that shape its inputs."""
    module_dir = Path(__file__).resolve().parent
    modules = (
        module_dir / "child_arrays.py",
        module_dir / "features.py",
        module_dir / "repair.py",
        module_dir / "spark_session.py",
    )
    digest = hashlib.sha256()
    for path in sorted(modules, key=lambda item: item.name):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _publish_feature_ready(
    database: Any,
    context: dict[str, Any],
    output_collection: str,
    row_count: int,
    parquet_path: Path,
    parquet_artifact_sha256: str,
) -> None:
    output_record = {
        "run_id": context["source_run_id"],
        "data_version": context["data_version"],
        "source_manifest_sha256": context["source_manifest_sha256"],
        "feature_run_id": context["feature_run_id"],
        "source_collection": context["source_collection"],
        "output_collection": output_collection,
        "row_count": row_count,
        "feature_code_sha256": context["feature_code_sha256"],
        "parquet_path": str(parquet_path),
        "parquet_artifact_sha256": parquet_artifact_sha256,
        "ready_at": datetime.now(timezone.utc),
    }
    if isinstance(context.get("repair_run_id"), str):
        output_record["repair_run_id"] = context["repair_run_id"]
    result = database[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": context["source_status"],
            "scope": "RAW_DATASET",
            "approval_status": context["approval_status"],
            "stage_status": "FEATURE_BUILDING",
            "run_id": context["source_run_id"],
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            "writer_lock_owner": context["feature_run_id"],
        },
        {
            "$set": {
                "stage_status": context["base_stage"],
                f"feature_outputs.{context['variant']}": output_record,
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {"writer_lock_owner": "", "writer_lock_acquired_at": ""},
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Current Olist source changed before feature output could be published.")


def resolve_variant_and_orders_collection(
    orders_collection: str | None = None,
    variant: str | None = None,
    database: str = MONGO_DATABASE,
) -> tuple[str, str]:
    """Resolve source orders collection and raw|clean variant with backward compatibility."""
    if database != "olist":
        raise ValueError("Research feature extraction only accepts the olist database.")
    if variant is not None and variant not in VALID_VARIANTS:
        raise ValueError(f"Unsupported variant: {variant!r}. Expected one of {VALID_VARIANTS}.")

    resolved_orders = orders_collection
    if resolved_orders is None:
        resolved_orders = "clean_orders" if variant == "clean" else "orders"

    if resolved_orders not in {"orders", "clean_orders"}:
        raise ValueError("Research feature extraction only accepts Olist orders or clean_orders.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", resolved_orders):
        raise ValueError("Tên collection chỉ được gồm chữ, số, dấu gạch ngang hoặc gạch dưới.")

    resolved_variant = variant
    if resolved_variant is None:
        resolved_variant = (
            "clean"
            if resolved_orders == "clean_orders" or resolved_orders.startswith("clean_")
            else "raw"
        )
    return resolved_orders, resolved_variant


def haversine_km(
    latitude_1: Column,
    longitude_1: Column,
    latitude_2: Column,
    longitude_2: Column,
) -> Column:
    """Return great-circle distance between two coordinate pairs in km."""
    lat_1 = F.radians(latitude_1)
    lat_2 = F.radians(latitude_2)
    delta_lat = lat_2 - lat_1
    delta_lng = F.radians(longitude_2) - F.radians(longitude_1)
    haversine = (
        F.pow(F.sin(delta_lat / F.lit(2.0)), F.lit(2.0))
        + F.cos(lat_1)
        * F.cos(lat_2)
        * F.pow(F.sin(delta_lng / F.lit(2.0)), F.lit(2.0))
    )
    # Clamp for floating-point safety before sqrt/asin.
    haversine = F.least(F.lit(1.0), F.greatest(F.lit(0.0), haversine))
    has_coordinates = (
        latitude_1.isNotNull()
        & longitude_1.isNotNull()
        & latitude_2.isNotNull()
        & longitude_2.isNotNull()
    )
    return F.when(
        has_coordinates,
        F.lit(2.0 * EARTH_RADIUS_KM) * F.asin(F.sqrt(haversine)),
    ).otherwise(F.lit(None).cast("double"))


def _attach_party_coordinates(
    joined: DataFrame,
    party: str,
    geo_zip: DataFrame,
    geo_city: DataFrame | None = None,
    geo_state: DataFrame | None = None,
) -> DataFrame:
    """Attach ZIP coordinates and optional R1.13 city/state fallback coordinates for a party."""
    zip_lookup = geo_zip.select(
        F.col("geo_zip_key").alias(f"_{party}_geo_zip_key"),
        F.col("geo_latitude").alias(f"_{party}_zip_lat"),
        F.col("geo_longitude").alias(f"_{party}_zip_lng"),
    )
    df = joined.join(
        F.broadcast(zip_lookup),
        joined[f"{party}_zip_key"] == zip_lookup[f"_{party}_geo_zip_key"],
        "left",
    ).drop(f"{party}_zip_key", f"_{party}_geo_zip_key")

    lat_candidates: list[Column] = [F.col(f"_{party}_zip_lat")]
    lng_candidates: list[Column] = [F.col(f"_{party}_zip_lng")]
    temp_cols = [f"_{party}_zip_lat", f"_{party}_zip_lng"]

    if geo_city is not None:
        city_lookup = geo_city.select(
            F.col("geo_city_state").alias(f"_{party}_geo_city_state"),
            F.col("geo_city_name").alias(f"_{party}_geo_city_name"),
            F.col("geo_city_lat").alias(f"_{party}_city_lat"),
            F.col("geo_city_lng").alias(f"_{party}_city_lng"),
        )
        df_with_city = df.withColumn(
            f"_{party}_city_norm", normalize_city_col(F.col(f"{party}_city"))
        )
        df = (
            df_with_city.join(
                F.broadcast(city_lookup),
                (df_with_city[f"{party}_state"] == city_lookup[f"_{party}_geo_city_state"])
                & (df_with_city[f"_{party}_city_norm"] == city_lookup[f"_{party}_geo_city_name"]),
                "left",
            )
            .drop(f"_{party}_city_norm", f"_{party}_geo_city_state", f"_{party}_geo_city_name")
        )
        lat_candidates.append(F.col(f"_{party}_city_lat"))
        lng_candidates.append(F.col(f"_{party}_city_lng"))
        temp_cols.extend([f"_{party}_city_lat", f"_{party}_city_lng"])

    if geo_state is not None:
        state_lookup = geo_state.select(
            F.col("geo_state").alias(f"_{party}_geo_state_key"),
            F.col("geo_state_lat").alias(f"_{party}_state_lat"),
            F.col("geo_state_lng").alias(f"_{party}_state_lng"),
        )
        df = df.join(
            F.broadcast(state_lookup),
            df[f"{party}_state"] == state_lookup[f"_{party}_geo_state_key"],
            "left",
        ).drop(f"_{party}_geo_state_key")
        lat_candidates.append(F.col(f"_{party}_state_lat"))
        lng_candidates.append(F.col(f"_{party}_state_lng"))
        temp_cols.extend([f"_{party}_state_lat", f"_{party}_state_lng"])

    return (
        df.withColumn(f"{party}_latitude", F.coalesce(*lat_candidates))
        .withColumn(f"{party}_longitude", F.coalesce(*lng_candidates))
        .drop(*temp_cols)
    )


def _item_features_from_frames(
    delivered_orders: DataFrame,
    products_df: DataFrame,
    sellers_df: DataFrame,
    geo_zip_df: DataFrame,
    variant: str = "raw",
    geo_city_df: DataFrame | None = None,
) -> DataFrame:
    buyer = delivered_orders.select(
        "order_id",
        F.trim(F.col("customer.state").cast("string")).alias("buyer_state"),
        F.col("customer.city").alias("buyer_city"),
        F.col("customer.zip_code_prefix").alias("buyer_zip_code_prefix"),
    )
    exploded = (
        explode_valid_items(delivered_orders)
        .join(buyer, on="order_id", how="inner")
        .select(
            "order_id", "buyer_state", "buyer_city", "buyer_zip_code_prefix",
            "order_item_id", "product_id", "seller_id", "item_price", "freight_value",
        )
    )

    products = products_df.select(
        F.col("_id").cast("string").alias("product_id"),
        F.col("category.name_en").alias("category_name_en"),
        F.col("weight_g").cast("double").alias("product_weight_g"),
        (
            F.col("length_cm").cast("double")
            * F.col("height_cm").cast("double")
            * F.col("width_cm").cast("double")
        ).alias("product_volume_cm3"),
        F.col("photos_qty").cast("int").alias("product_photos_qty"),
    )
    sellers = sellers_df.select(
        F.col("_id").cast("string").alias("seller_id"),
        F.col("zip_code_prefix").alias("seller_zip_code_prefix"),
        F.col("city").alias("seller_city"),
        F.trim(F.col("state").cast("string")).alias("seller_state"),
    )

    coordinates = F.col("location.coordinates")
    geo = geo_zip_df.select(
        normalize_zip(F.col("zip_code_prefix")).alias("geo_zip_key"),
        F.trim(F.col("state").cast("string")).alias("geo_state"),
        F.col("city").alias("geo_city"),
        coordinates.getItem(1).cast("double").alias("geo_latitude"),
        coordinates.getItem(0).cast("double").alias("geo_longitude"),
    )

    city_lookup: DataFrame | None = None
    state_lookup: DataFrame | None = None
    if variant == "clean":
        if geo_city_df is not None:
            city_coords = geo_city_df.select(
                F.trim(F.col("state").cast("string")).alias("geo_city_state"),
                normalize_city_col(F.col("city")).alias("geo_city_name"),
                F.col("location.coordinates").getItem(1).cast("double").alias("geo_city_lat"),
                F.col("location.coordinates").getItem(0).cast("double").alias("geo_city_lng"),
            )
        else:
            city_coords = (
                geo.filter(
                    F.col("geo_state").isNotNull()
                    & F.col("geo_city").isNotNull()
                    & F.col("geo_latitude").isNotNull()
                    & F.col("geo_longitude").isNotNull()
                )
                .groupBy(
                    F.col("geo_state").alias("geo_city_state"),
                    normalize_city_col(F.col("geo_city")).alias("geo_city_name"),
                )
                .agg(
                    F.avg("geo_latitude").cast("double").alias("geo_city_lat"),
                    F.avg("geo_longitude").cast("double").alias("geo_city_lng"),
                )
            )
        city_lookup = city_coords
        state_lookup = (
            geo.filter(
                F.col("geo_state").isNotNull()
                & F.col("geo_latitude").isNotNull()
                & F.col("geo_longitude").isNotNull()
            )
            .groupBy("geo_state")
            .agg(
                F.avg("geo_latitude").cast("double").alias("geo_state_lat"),
                F.avg("geo_longitude").cast("double").alias("geo_state_lng"),
            )
        )

    joined = (
        exploded.join(F.broadcast(products), on="product_id", how="left")
        .join(F.broadcast(sellers), on="seller_id", how="left")
        .withColumn("buyer_zip_key", normalize_zip(F.col("buyer_zip_code_prefix")))
        .withColumn("seller_zip_key", normalize_zip(F.col("seller_zip_code_prefix")))
    )
    for party in ("buyer", "seller"):
        joined = _attach_party_coordinates(
            joined,
            party=party,
            geo_zip=geo,
            geo_city=city_lookup,
            geo_state=state_lookup,
        )

    same_state_item = (
        F.when(
            F.col("buyer_state").isNull() | F.col("seller_state").isNull(),
            F.lit(None).cast("int"),
        )
        .when(F.col("buyer_state") == F.col("seller_state"), F.lit(1))
        .otherwise(F.lit(0))
    )
    joined = joined.withColumn(
        "distance_km",
        haversine_km(
            F.col("buyer_latitude"),
            F.col("buyer_longitude"),
            F.col("seller_latitude"),
            F.col("seller_longitude"),
        ),
    ).withColumn("_same_state_item", same_state_item)

    item_aggregates = joined.groupBy("order_id").agg(
        F.countDistinct("order_item_id").cast("int").alias("item_count"),
        F.countDistinct("seller_id").cast("int").alias("seller_count"),
        F.sum("item_price").alias("total_price"),
        F.sum("freight_value").alias("total_freight"),
        F.max("distance_km").alias("max_distance_km"),
        F.min("_same_state_item").alias("_same_state_value"),
        F.sum(F.when(F.col("_same_state_item").isNull(), 1).otherwise(0)).alias(
            "_unknown_state_item_count"
        ),
    ).withColumn(
        "same_state_flag",
        F.when(
            F.col("_unknown_state_item_count") > 0,
            F.lit(None).cast("int"),
        ).otherwise(F.col("_same_state_value")),
    ).drop("_same_state_value", "_unknown_state_item_count")

    expensive_window = Window.partitionBy("order_id").orderBy(
        F.col("item_price").desc_nulls_last(),
        F.col("order_item_id").asc_nulls_last(),
    )
    expensive_item = (
        joined.withColumn("_item_rank", F.row_number().over(expensive_window))
        .filter(F.col("_item_rank") == 1)
        .select(
            "order_id",
            F.col("category_name_en").alias("most_expensive_item_category"),
            F.col("seller_state").alias("seller_state"),
            F.col("product_weight_g"),
            F.col("product_volume_cm3"),
            F.col("product_photos_qty"),
        )
    )
    return item_aggregates.join(expensive_item, on="order_id", how="left")


def _latest_review_features(
    delivered_orders: DataFrame,
) -> DataFrame:
    review_rows = (
        delivered_orders.select(
            "order_id", F.explode_outer("reviews").alias("review")
        )
        .select(
            "order_id",
            F.col("review.review_id").alias("review_id"),
            F.col("review.review_score").cast("int").alias("review_score"),
            F.col("review.answer_timestamp").alias("answer_timestamp"),
        )
    )
    latest_window = Window.partitionBy("order_id").orderBy(
        F.col("answer_timestamp").desc_nulls_last(),
        F.col("review_id").desc_nulls_last(),
    )
    latest = (
        review_rows.withColumn("_review_rank", F.row_number().over(latest_window))
        .filter(F.col("_review_rank") == 1)
        .select("order_id", "review_score")
    )
    score = F.col("review_score")
    return (
        latest.withColumn(
            "low_score_m0",
            F.when(score.isin(1, 2), F.lit(1))
            .when(score.isin(4, 5), F.lit(0)),
        )
        .withColumn(
            "low_score_m1",
            F.when(score.isin(1, 2), F.lit(1))
            .when(score.isin(3, 4, 5), F.lit(0)),
        )
    )


def _payment_features(delivered_orders: DataFrame) -> DataFrame:
    payment_rows = explode_valid_payments(delivered_orders)
    max_installments = payment_rows.groupBy("order_id").agg(
        F.max("payment_installments").alias("max_installments")
    )
    method_totals = payment_rows.groupBy("order_id", "payment_type").agg(
        F.sum("payment_value").alias("_method_payment_value")
    )
    method_window = Window.partitionBy("order_id").orderBy(
        F.col("_method_payment_value").desc_nulls_last(),
        F.col("payment_type").asc_nulls_last(),
    )
    main_method = (
        method_totals.withColumn("_method_rank", F.row_number().over(method_window))
        .filter(F.col("_method_rank") == 1)
        .select("order_id", F.col("payment_type").alias("main_payment_method"))
    )
    return max_installments.join(main_method, on="order_id", how="left")


def build_order_features_from_frames(
    orders_df: DataFrame,
    products_df: DataFrame,
    sellers_df: DataFrame,
    geo_zip_df: DataFrame,
    source_collection: str = "orders",
    variant: str = "raw",
    geo_city_df: DataFrame | None = None,
    source_run_id: str | None = None,
    data_version: str | None = None,
    feature_run_id: str | None = None,
    source_manifest_sha256: str | None = None,
) -> DataFrame:
    """Build one feature row per delivered order from provided Spark DataFrames."""
    delivered_orders = orders_df.filter(
        F.lower(F.trim(F.col("order_status"))) == "delivered"
    )
    base = delivered_orders.select(
        "order_id",
        "order_status",
        F.trim(F.col("customer.state").cast("string")).alias("customer_state"),
        F.col("customer.zip_code_prefix").alias("customer_zip_code_prefix"),
        F.col("timestamps.purchase").alias("purchase_timestamp"),
        F.col("timestamps.estimated_delivery").alias("estimated_delivery_timestamp"),
        F.col("timestamps.delivered_customer").alias("delivered_customer_timestamp"),
    )

    item_feats = _item_features_from_frames(
        delivered_orders,
        products_df=products_df,
        sellers_df=sellers_df,
        geo_zip_df=geo_zip_df,
        variant=variant,
        geo_city_df=geo_city_df,
    )

    features = (
        base.join(item_feats, on="order_id", how="left")
        .join(_latest_review_features(delivered_orders), on="order_id", how="left")
        .join(_payment_features(delivered_orders), on="order_id", how="left")
        .withColumn("source_collection", F.lit(source_collection))
        .withColumn(
            "item_count", F.coalesce(F.col("item_count"), F.lit(0).cast("int"))
        )
        .withColumn(
            "seller_count", F.coalesce(F.col("seller_count"), F.lit(0).cast("int"))
        )
        .withColumn("total_price", F.coalesce(F.col("total_price"), F.lit(0.0)))
        .withColumn("total_freight", F.coalesce(F.col("total_freight"), F.lit(0.0)))
        .withColumn(
            "freight_ratio",
            F.when(
                F.col("total_price") > F.lit(0.0),
                F.col("total_freight") / F.col("total_price"),
            ).otherwise(F.lit(None).cast("double")),
        )
    )

    purchase = F.col("purchase_timestamp")
    estimated = F.col("estimated_delivery_timestamp")
    delivered = F.col("delivered_customer_timestamp")
    features = (
        features.withColumn(
            "est_days", (estimated.cast("long") - purchase.cast("long")) / 86400.0
        )
        .withColumn(
            "delivery_days", (delivered.cast("long") - purchase.cast("long")) / 86400.0
        )
        .withColumn(
            "delay_days",
            F.datediff(F.to_date(delivered), F.to_date(estimated)),
        )
        .withColumn(
            "is_late",
            (F.col("delay_days") > 0).cast("int"),
        )
        .withColumn("order_month", F.month(purchase))
        .withColumn("order_year_month", F.date_format(purchase, "yyyy-MM"))
        .withColumn(
            "order_day_of_week",
            F.pmod(F.dayofweek(purchase) + F.lit(5), F.lit(7)) + F.lit(1),
        )
        .withColumn("_id", F.col("order_id"))
    )

    selected = features.select(
        "_id",
        "order_id",
        "source_collection",
        "order_status",
        "customer_state",
        "customer_zip_code_prefix",
        "purchase_timestamp",
        "estimated_delivery_timestamp",
        "delivered_customer_timestamp",
        "item_count",
        "seller_count",
        "total_price",
        "total_freight",
        "freight_ratio",
        "max_distance_km",
        "most_expensive_item_category",
        "seller_state",
        "product_weight_g",
        "product_volume_cm3",
        "product_photos_qty",
        "same_state_flag",
        "est_days",
        "delivery_days",
        "delay_days",
        "is_late",
        "order_month",
        "order_year_month",
        "order_day_of_week",
        "review_score",
        "low_score_m0",
        "low_score_m1",
        "main_payment_method",
        "max_installments",
    )
    lineage_values = (source_run_id, data_version, feature_run_id, source_manifest_sha256)
    if any(value is None for value in lineage_values) and any(
        value is not None for value in lineage_values
    ):
        raise ValueError(
            "source_run_id, data_version, feature_run_id, and source_manifest_sha256 must be provided together."
        )
    if source_run_id is not None and data_version is not None:
        selected = selected.withColumn("source_run_id", F.lit(source_run_id)).withColumn(
            "data_version", F.lit(data_version)
        ).withColumn("feature_run_id", F.lit(feature_run_id)).withColumn(
            "source_manifest_sha256", F.lit(source_manifest_sha256)
        )
    return selected


def build_order_features(
    spark: SparkSession,
    orders_collection: str = "orders",
    variant: str | None = None,
    source_context: dict[str, Any] | None = None,
) -> DataFrame:
    """Build one feature row per delivered order from the named MongoDB collection."""
    resolved_orders, resolved_variant = resolve_variant_and_orders_collection(
        orders_collection=orders_collection,
        variant=variant,
        database=MONGO_DATABASE,
    )
    if resolved_variant == "clean":
        products_coll = "clean_products"
        sellers_coll = "clean_sellers"
        geo_zip_coll = "clean_geo_zip"
        geo_city_df: DataFrame | None = None
    else:
        products_coll = "products"
        sellers_coll = "sellers"
        geo_zip_coll = "geo_zip"
        geo_city_df = None

    if source_context is not None:
        expected_orders = "orders" if resolved_variant == "raw" else "clean_orders"
        if resolved_orders != expected_orders or source_context.get("source_collection") != expected_orders:
            raise ValueError("Feature source collection and variant do not match the registered snapshot.")
        orders_df = _filter_feature_input(read(spark, resolved_orders), resolved_orders, source_context)
        products_df = _filter_feature_input(read(spark, products_coll), products_coll, source_context)
        sellers_df = _filter_feature_input(read(spark, sellers_coll), sellers_coll, source_context)
        geo_zip_df = _filter_feature_input(read(spark, geo_zip_coll), geo_zip_coll, source_context)
        if resolved_variant == "clean":
            geo_city_df = _filter_feature_input(read(spark, "clean_geo_city"), "clean_geo_city", source_context)
    else:
        orders_df = read(spark, resolved_orders)
        products_df = read(spark, products_coll)
        sellers_df = read(spark, sellers_coll)
        geo_zip_df = read(spark, geo_zip_coll)
        if resolved_variant == "clean":
            geo_city_df = read(spark, "clean_geo_city")

    return build_order_features_from_frames(
        orders_df=orders_df,
        products_df=products_df,
        sellers_df=sellers_df,
        geo_zip_df=geo_zip_df,
        source_collection=resolved_orders,
        variant=resolved_variant,
        geo_city_df=geo_city_df,
        source_run_id=source_context.get("source_run_id") if source_context else None,
        data_version=source_context.get("data_version") if source_context else None,
        feature_run_id=source_context.get("feature_run_id") if source_context else None,
        source_manifest_sha256=(
            source_context.get("source_manifest_sha256") if source_context else None
        ),
    )


def write_order_features(
    features: DataFrame,
    orders_collection: str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    output_collection: str | None = None,
) -> tuple[Path, int]:
    """Write features to a source-specific Parquet directory and MongoDB collection."""
    output_collection = output_collection or f"order_features_{orders_collection}"
    output_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = output_dir / f"order_features_{orders_collection}.parquet"
    cached = features.persist(StorageLevel.MEMORY_AND_DISK)
    try:
        row_count = cached.count()
        cached.write.mode("overwrite").parquet(str(parquet_path))
        (
            cached.write.format("mongodb")
            .mode("overwrite")
            .option("database", MONGO_DATABASE)
            .option("collection", output_collection)
            .save()
        )
    finally:
        cached.unpersist()
    return parquet_path, row_count


def run_feature_extraction(
    spark: SparkSession,
    *,
    orders_collection: str,
    variant: str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    output_collection: str | None = None,
    mongo_uri: str = URI,
) -> tuple[Path, int]:
    """Build and publish one lineage-checked feature variant from the current source run."""
    expected_source = "orders" if variant == "raw" else "clean_orders"
    if variant not in VALID_VARIANTS or orders_collection != expected_source:
        raise ValueError(
            "Registered feature extraction requires a matching raw/orders or clean/clean_orders pair."
        )
    expected_output = f"order_features_{expected_source}"
    output_collection = output_collection or expected_output
    if output_collection != expected_output:
        raise ValueError(f"Feature output collection must be {expected_output!r} for this source.")

    spark.conf.set("spark.mongodb.read.connection.uri", mongo_uri)
    spark.conf.set("spark.mongodb.write.connection.uri", mongo_uri)
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        client.admin.command("ping")
        database = client[MONGO_DATABASE]
        context = _claim_feature_source(database, variant)
        try:
            context["feature_code_sha256"] = _feature_pipeline_sha256()

            features = build_order_features(
                spark,
                orders_collection=orders_collection,
                variant=variant,
                source_context=context,
            )
            parquet_path, row_count = write_order_features(
                features,
                orders_collection=orders_collection,
                output_dir=output_dir,
                output_collection=output_collection,
            )

            parquet_rows = spark.read.parquet(str(parquet_path))
            parquet_total = parquet_rows.count()
            parquet_matching = parquet_rows.filter(
                (F.col("source_run_id") == F.lit(context["source_run_id"]))
                & (F.col("data_version") == F.lit(context["data_version"]))
                & (F.col("feature_run_id") == F.lit(context["feature_run_id"]))
                & (
                    F.col("source_manifest_sha256")
                    == F.lit(context["source_manifest_sha256"])
                )
            ).count()
            if parquet_total != row_count or parquet_matching != parquet_total:
                raise RuntimeError("Feature Parquet output does not match the current source run and row count.")
            parquet_artifact_sha256 = _parquet_artifact_sha256(parquet_path)

            database[output_collection].create_index(
                [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)]
            )
            _verify_feature_output(database, output_collection, row_count, context)
            _publish_feature_ready(
                database,
                context,
                output_collection,
                row_count,
                parquet_path,
                parquet_artifact_sha256,
            )
            return parquet_path, row_count
        except Exception as exc:
            try:
                _release_feature_claim(database, context)
            except Exception as release_exc:
                exc.add_note(f"Feature registry lock cleanup failed: {type(release_exc).__name__}.")
            raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build and persist order-level features from MongoDB."
    )
    parser.add_argument(
        "--orders-collection",
        default=None,
        help="Source orders collection, for example orders or clean_orders.",
    )
    parser.add_argument(
        "--variant",
        choices=VALID_VARIANTS,
        default=None,
        help="Dimension/geo lookup variant (raw or clean; auto-detected from --orders-collection if omitted).",
    )
    parser.add_argument(
        "--output-collection",
        default=None,
        help="MongoDB collection (default: order_features_<orders-collection>).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Parquet output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--mongo-uri",
        default=URI,
        help="MongoDB URI for both registry checks and Spark input/output.",
    )
    args = parser.parse_args()

    orders_collection, variant = resolve_variant_and_orders_collection(
        orders_collection=args.orders_collection,
        variant=args.variant,
        database=MONGO_DATABASE,
    )
    if ("orders" if variant == "raw" else "clean_orders") != orders_collection:
        raise ValueError("Feature source collection and variant must match.")

    spark = create_spark_session(
        f"features-{orders_collection}", mongo_uri=args.mongo_uri,
    )
    try:
        output_collection = (
            args.output_collection
            or f"order_features_{orders_collection}"
        )
        parquet_path, row_count = run_feature_extraction(
            spark,
            orders_collection=orders_collection,
            variant=variant,
            output_dir=args.output_dir,
            output_collection=output_collection,
            mongo_uri=args.mongo_uri,
        )
        print(f"Feature rows: {row_count:,} (variant: {variant})")
        print(f"Parquet: {parquet_path}")
        print(
            f"MongoDB: {MONGO_DATABASE}.{output_collection} "
            f"(source: {orders_collection})"
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
