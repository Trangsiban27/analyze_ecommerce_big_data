"""Tier R1 deterministic data repair pipeline from raw Olist collections."""

from __future__ import annotations

import argparse
import unicodedata
from datetime import datetime, timezone
from typing import Any

from pymongo import MongoClient
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StructType
from pyspark.storagelevel import StorageLevel

from spark_session import MONGO_DATABASE, URI, create_spark_session, read

BRAZIL_LAT_MIN = -33.75
BRAZIL_LAT_MAX = 5.27
BRAZIL_LNG_MIN = -73.99
BRAZIL_LNG_MAX = -32.39

CATEGORY_TRANSLATION_OVERRIDES: dict[str, str] = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": (
        "kitchen_portables_and_food_preparers"
    ),
}

_TRANSLATE_SRC = "áàâãäåéèêëíìîïóòôõöøúùûüçñýÿšž´º³ª²¹"
_TRANSLATE_DST = "aaaaaaeeeeiiiioooooouuuucnyysz o3a21"


def normalize_zip(value: Column) -> Column:
    """Normalize postal prefixes to five-character zero-padded strings."""
    trimmed = F.trim(value.cast("string"))
    return F.when(
        trimmed.isNull() | (trimmed == ""), F.lit(None).cast("string")
    ).otherwise(F.lpad(trimmed, 5, "0"))


def normalize_city_text(value: str | None) -> str | None:
    """Trim, lowercase, strip diacritics, and collapse whitespace on a city string."""
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    decomposed = unicodedata.normalize("NFKD", cleaned)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    normalized = " ".join(stripped.split())
    return normalized or None


def normalize_city_col(value: Column) -> Column:
    """Spark SQL equivalent of NFKD city normalization without Python UDF overhead."""
    cleaned = F.lower(F.trim(value.cast("string")))
    without_combining = F.regexp_replace(cleaned, r"\p{M}+", "")
    translated = F.translate(without_combining, _TRANSLATE_SRC, _TRANSLATE_DST)
    collapsed = F.trim(F.regexp_replace(translated, r"\s+", " "))
    return F.when(
        collapsed.isNull() | (collapsed == ""), F.lit(None).cast("string")
    ).otherwise(collapsed)


def _make_log_entry(
    rule_id: str,
    collection: str,
    action: str,
    description: str,
    affected: int,
    details: str = "",
    executed_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "_id": rule_id,
        "rule_id": rule_id,
        "tier": "R1",
        "collection": collection,
        "action": action,
        "description": description,
        "affected": int(affected),
        "details": details,
        "executed_at": executed_at or datetime.now(timezone.utc),
    }


def _existing_flag(df: DataFrame, flag_name: str) -> Column:
    """Return an existing boolean flag inside `flags` if present, else false."""
    if "flags" not in df.columns:
        return F.lit(False)
    flags_type = df.schema["flags"].dataType
    if not isinstance(flags_type, StructType) or flag_name not in flags_type.fieldNames():
        return F.lit(False)
    return F.coalesce(F.col(f"flags.{flag_name}").cast("boolean"), F.lit(False))


def _ensure_id_column(df: DataFrame, id_source_col: str) -> DataFrame:
    if "_id" in df.columns:
        return df
    return df.withColumn("_id", F.col(id_source_col))


def repair_orders(
    orders_df: DataFrame, executed_at: datetime | None = None
) -> tuple[DataFrame, list[dict[str, Any]], int]:
    """Apply Tier R1 deterministic repair rules R1.1-R1.8 and R1.14 to orders."""
    ts = executed_at or datetime.now(timezone.utc)
    df = _ensure_id_column(orders_df, "order_id")

    # Count and filter R1.1 and R1.2 in a single pass before downstream transforms.
    is_delivered = F.lower(F.trim(F.col("order_status"))) == F.lit("delivered")
    r1_1_cond = is_delivered & F.col("timestamps.delivered_customer").isNull()
    r1_2_cond = (
        ~r1_1_cond
        & F.col("timestamps.delivered_customer").isNotNull()
        & F.col("timestamps.purchase").isNotNull()
        & (F.col("timestamps.delivered_customer") < F.col("timestamps.purchase"))
    )

    drop_counts = (
        df.agg(
            F.sum(F.when(r1_1_cond, 1).otherwise(0)).alias("r1_1"),
            F.sum(F.when(r1_2_cond, 1).otherwise(0)).alias("r1_2"),
        ).collect()[0]
    )
    r1_1_affected = int(drop_counts["r1_1"] or 0)
    r1_2_affected = int(drop_counts["r1_2"] or 0)

    df = df.filter(~r1_1_cond & ~r1_2_cond)

    # R1.3 & R1.4: materialize hit flags BEFORE mutating `timestamps` (Spark columns are lazy).
    r1_3_cond = (
        F.col("timestamps.approved").isNotNull()
        & F.col("timestamps.purchase").isNotNull()
        & (F.col("timestamps.approved") < F.col("timestamps.purchase"))
    )
    df = df.withColumn("_r1_3_hit", r1_3_cond)
    timestamps_after_r1_3 = F.when(
        F.col("_r1_3_hit"),
        F.col("timestamps").withField("approved", F.lit(None).cast("timestamp")),
    ).otherwise(F.col("timestamps"))
    df = df.withColumn("timestamps", timestamps_after_r1_3)

    r1_4_cond = (
        F.col("timestamps.delivered_carrier").isNotNull()
        & F.col("timestamps.approved").isNotNull()
        & (F.col("timestamps.delivered_carrier") < F.col("timestamps.approved"))
    )
    df = df.withColumn("_r1_4_hit", r1_4_cond)
    timestamps_after_r1_4 = F.when(
        F.col("_r1_4_hit"),
        F.col("timestamps").withField(
            "delivered_carrier", F.lit(None).cast("timestamp")
        ),
    ).otherwise(F.col("timestamps"))
    df = df.withColumn("timestamps", timestamps_after_r1_4)

    # R1.5: keep only the latest review per order (answer_timestamp desc, review_id desc).
    empty_reviews = F.array().cast(df.schema["reviews"].dataType)
    reviews_arr = F.coalesce(F.col("reviews"), empty_reviews)
    r1_5_cond = F.size(reviews_arr) > 1

    latest_reviews = (
        df.select("order_id", F.explode(reviews_arr).alias("_rev"))
        .withColumn(
            "_rk",
            F.row_number().over(
                Window.partitionBy("order_id").orderBy(
                    F.col("_rev.answer_timestamp").desc_nulls_last(),
                    F.col("_rev.review_id").desc_nulls_last(),
                )
            ),
        )
        .filter(F.col("_rk") == 1)
        .select("order_id", F.array(F.col("_rev")).alias("_dedup_reviews"))
    )
    df = (
        df.withColumn("_r1_5_hit", r1_5_cond)
        .join(latest_reviews, on="order_id", how="left")
        .withColumn(
            "reviews",
            F.when(F.col("_dedup_reviews").isNotNull(), F.col("_dedup_reviews")).otherwise(
                empty_reviews
            ),
        )
        .drop("_dedup_reviews")
    )

    # R1.6: flag orders whose kept review_id is shared by >1 order (do not drop reviews).
    shared_review_ids = (
        df.select("order_id", F.explode(F.col("reviews")).alias("_rev"))
        .select("order_id", F.col("_rev.review_id").alias("_rid"))
        .filter(F.col("_rid").isNotNull())
        .groupBy("_rid")
        .agg(F.countDistinct("order_id").alias("_order_cnt"))
        .filter(F.col("_order_cnt") > 1)
        .select("_rid")
    )
    shared_orders = (
        df.select("order_id", F.explode(F.col("reviews")).alias("_rev"))
        .select("order_id", F.col("_rev.review_id").alias("_rid"))
        .join(F.broadcast(shared_review_ids), on="_rid", how="inner")
        .select("order_id")
        .distinct()
        .withColumn("_r1_6_hit", F.lit(True))
    )
    df = df.join(F.broadcast(shared_orders), on="order_id", how="left").withColumn(
        "_r1_6_hit", F.coalesce(F.col("_r1_6_hit"), F.lit(False))
    )

    # R1.7: payment mismatch where |pay - item_total| > 1.0 AND rel diff > 1%.
    empty_items = F.array().cast(df.schema["items"].dataType)
    empty_payments = F.array().cast(df.schema["payments"].dataType)
    items_arr = F.coalesce(F.col("items"), empty_items)
    payments_arr = F.coalesce(F.col("payments"), empty_payments)
    total_payment = F.aggregate(
        payments_arr,
        F.lit(0.0),
        lambda acc, p: acc + F.coalesce(p["payment_value"].cast("double"), F.lit(0.0)),
    )
    total_order = F.aggregate(
        items_arr,
        F.lit(0.0),
        lambda acc, it: (
            acc
            + F.coalesce(it["price"].cast("double"), F.lit(0.0))
            + F.coalesce(it["freight_value"].cast("double"), F.lit(0.0))
        ),
    )
    abs_diff = F.abs(total_payment - total_order)
    rel_diff = (
        F.when(total_order > F.lit(0.0), abs_diff / total_order)
        .when(total_payment > F.lit(0.0), F.lit(1.0))
        .otherwise(F.lit(0.0))
    )
    r1_7_cond = (
        (F.size(items_arr) > 0)
        & (F.size(payments_arr) > 0)
        & (abs_diff > F.lit(1.0))
        & (rel_diff > F.lit(0.01))
    )

    # R1.8: payment_type == "not_defined" or payment_value == 0.
    r1_8_cond = F.exists(
        payments_arr,
        lambda p: F.coalesce(
            (F.lower(F.trim(p["payment_type"])) == F.lit("not_defined"))
            | (p["payment_value"].cast("double") == F.lit(0.0)),
            F.lit(False),
        ),
    )

    # R1.14 (customer.city normalization).
    norm_cust_city = normalize_city_col(F.col("customer.city"))
    cust_city_changed = F.col("customer").isNotNull() & ~(
        F.col("customer.city").eqNullSafe(norm_cust_city)
    )
    updated_customer = F.when(
        F.col("customer").isNotNull(),
        F.col("customer").withField("city", norm_cust_city),
    ).otherwise(F.col("customer"))

    existing_ts_issue = _existing_flag(df, "timestamp_order_issue")
    existing_shared = _existing_flag(df, "shared_review_id")
    existing_mismatch = _existing_flag(df, "payment_mismatch")
    existing_anomaly = _existing_flag(df, "payment_anomaly")

    df = (
        df.withColumn("_r1_6_new", ~existing_shared & F.col("_r1_6_hit"))
        .withColumn("_r1_7_new", ~existing_mismatch & r1_7_cond)
        .withColumn("_r1_8_new", ~existing_anomaly & r1_8_cond)
        .withColumn("_r1_14_hit", cust_city_changed)
        .withColumn("customer", updated_customer)
        .withColumn(
            "flags",
            F.struct(
                (existing_ts_issue | F.col("_r1_3_hit") | F.col("_r1_4_hit")).alias("timestamp_order_issue"),
                (existing_shared | F.col("_r1_6_hit")).alias("shared_review_id"),
                (existing_mismatch | r1_7_cond).alias("payment_mismatch"),
                (existing_anomaly | r1_8_cond).alias("payment_anomaly"),
            ),
        )
        .persist(StorageLevel.MEMORY_AND_DISK)
    )

    stats = (
        df.agg(
            F.sum(F.when(F.col("_r1_3_hit"), 1).otherwise(0)).alias("r1_3"),
            F.sum(F.when(F.col("_r1_4_hit"), 1).otherwise(0)).alias("r1_4"),
            F.sum(F.when(F.col("_r1_5_hit"), 1).otherwise(0)).alias("r1_5"),
            F.sum(F.when(F.col("_r1_6_new"), 1).otherwise(0)).alias("r1_6"),
            F.sum(F.when(F.col("flags.shared_review_id"), 1).otherwise(0)).alias(
                "r1_6_total"
            ),
            F.sum(F.when(F.col("_r1_7_new"), 1).otherwise(0)).alias("r1_7"),
            F.sum(F.when(F.col("_r1_8_new"), 1).otherwise(0)).alias("r1_8"),
            F.sum(F.when(F.col("_r1_14_hit"), 1).otherwise(0)).alias("r1_14_cust"),
        ).collect()[0]
    )

    clean_orders = df.drop(
        "_r1_3_hit",
        "_r1_4_hit",
        "_r1_5_hit",
        "_r1_6_hit",
        "_r1_6_new",
        "_r1_7_new",
        "_r1_8_new",
        "_r1_14_hit",
    )

    logs = [
        _make_log_entry(
            "R1.1",
            "clean_orders",
            "drop_rows",
            "Drop delivered orders missing timestamps.delivered_customer",
            r1_1_affected,
            f"Removed {r1_1_affected:,} delivered orders without delivered_customer timestamp",
            ts,
        ),
        _make_log_entry(
            "R1.2",
            "clean_orders",
            "drop_rows",
            "Drop orders with timestamps.delivered_customer < timestamps.purchase",
            r1_2_affected,
            f"Removed {r1_2_affected:,} orders where delivered_customer preceded purchase",
            ts,
        ),
        _make_log_entry(
            "R1.3",
            "clean_orders",
            "nullify_and_flag",
            "Nullify timestamps.approved < timestamps.purchase and flag timestamp_order_issue",
            int(stats["r1_3"] or 0),
            "Set timestamps.approved = null and flags.timestamp_order_issue = true",
            ts,
        ),
        _make_log_entry(
            "R1.4",
            "clean_orders",
            "nullify_and_flag",
            "Nullify timestamps.delivered_carrier < timestamps.approved and flag timestamp_order_issue",
            int(stats["r1_4"] or 0),
            "Set timestamps.delivered_carrier = null and flags.timestamp_order_issue = true",
            ts,
        ),
        _make_log_entry(
            "R1.5",
            "clean_orders",
            "deduplicate_array",
            "Keep only latest review per order (answer_timestamp desc, review_id desc)",
            int(stats["r1_5"] or 0),
            f"Reduced multi-review orders ({int(stats['r1_5'] or 0):,}) to 1 latest review",
            ts,
        ),
        _make_log_entry(
            "R1.6",
            "clean_orders",
            "set_flag",
            "Flag orders sharing a review_id across >1 order (flags.shared_review_id = true)",
            int(stats["r1_6"] or 0),
            (
                f"Total orders flagged with shared review_id in clean_orders: "
                f"{int(stats['r1_6_total'] or 0):,} (reviews kept intact)"
            ),
            ts,
        ),
        _make_log_entry(
            "R1.7",
            "clean_orders",
            "set_flag",
            "Flag orders with payment mismatch (>1.0 BRL and >1% relative diff)",
            int(stats["r1_7"] or 0),
            "Set flags.payment_mismatch = true without dropping rows",
            ts,
        ),
        _make_log_entry(
            "R1.8",
            "clean_orders",
            "set_flag",
            "Flag orders with payment_type == 'not_defined' or payment_value == 0",
            int(stats["r1_8"] or 0),
            "Set flags.payment_anomaly = true",
            ts,
        ),
    ]
    return clean_orders, logs, int(stats["r1_14_cust"] or 0)


def repair_products(
    products_df: DataFrame, executed_at: datetime | None = None
) -> tuple[DataFrame, list[dict[str, Any]]]:
    """Apply Tier R1 rules R1.9 and R1.10 to products."""
    ts = executed_at or datetime.now(timezone.utc)
    df = _ensure_id_column(products_df, "product_id")

    missing_cat_cond = (
        F.col("category").isNull()
        | F.col("category.name_pt").isNull()
        | (F.trim(F.col("category.name_pt")) == F.lit(""))
    )
    after_r1_9 = F.when(
        missing_cat_cond,
        F.struct(
            F.lit("unknown").alias("name_pt"),
            F.lit("unknown").alias("name_en"),
        ),
    ).otherwise(F.col("category"))

    override_entries = []
    for pt_name, en_name in CATEGORY_TRANSLATION_OVERRIDES.items():
        override_entries.extend([F.lit(pt_name), F.lit(en_name)])
    override_map = F.create_map(*override_entries)

    df = df.withColumn("_r1_9_hit", missing_cat_cond).withColumn("category", after_r1_9)

    mapped_en = override_map[F.col("category.name_pt")]
    r1_10_cond = (
        ~F.col("_r1_9_hit")
        & mapped_en.isNotNull()
        & (
            F.col("category.name_en").isNull()
            | (F.trim(F.col("category.name_en")) == F.lit(""))
            | (F.col("category.name_en") != mapped_en)
        )
    )
    after_r1_10 = F.when(
        r1_10_cond,
        F.struct(
            F.col("category.name_pt").alias("name_pt"),
            mapped_en.alias("name_en"),
        ),
    ).otherwise(F.col("category"))

    df = (
        df.withColumn("_r1_10_hit", r1_10_cond)
        .withColumn("category", after_r1_10)
        .persist(StorageLevel.MEMORY_AND_DISK)
    )
    counts = df.agg(
        F.sum(F.when(F.col("_r1_9_hit"), 1).otherwise(0)).alias("r1_9"),
        F.sum(F.when(F.col("_r1_10_hit"), 1).otherwise(0)).alias("r1_10"),
    ).collect()[0]

    clean_products = df.drop("_r1_9_hit", "_r1_10_hit")
    logs = [
        _make_log_entry(
            "R1.9",
            "clean_products",
            "fill_default",
            "Set missing product category to {name_pt: 'unknown', name_en: 'unknown'}",
            int(counts["r1_9"] or 0),
            "Populated missing product categories with 'unknown'",
            ts,
        ),
        _make_log_entry(
            "R1.10",
            "clean_products",
            "fill_translation",
            "Populate missing category translations (pc_gamer, portateis_cozinha_e_preparadores_de_alimentos)",
            int(counts["r1_10"] or 0),
            "Applied deterministic English translations for unmapped Portuguese categories",
            ts,
        ),
    ]
    return clean_products, logs


def repair_sellers(sellers_df: DataFrame) -> tuple[DataFrame, int]:
    """Normalize seller city names (R1.14) and 5-char zip prefixes."""
    df = _ensure_id_column(sellers_df, "seller_id")
    norm_city = normalize_city_col(F.col("city"))
    changed_cond = ~(F.col("city").eqNullSafe(norm_city))
    df = (
        df.withColumn("_city_changed", changed_cond)
        .withColumn("city", norm_city)
        .withColumn("zip_code_prefix", normalize_zip(F.col("zip_code_prefix")))
        .persist(StorageLevel.MEMORY_AND_DISK)
    )
    changed_count = int(
        df.agg(F.sum(F.when(F.col("_city_changed"), 1).otherwise(0)).alias("c")).collect()[0]["c"]
        or 0
    )
    return df.drop("_city_changed"), changed_count


def _deterministic_mode(df: DataFrame, key_col: str, value_col: str) -> DataFrame:
    counts = (
        df.filter(F.col(value_col).isNotNull())
        .groupBy(key_col, value_col)
        .count()
    )
    win = Window.partitionBy(key_col).orderBy(
        F.col("count").desc(), F.col(value_col).asc()
    )
    return (
        counts.withColumn("_rk", F.row_number().over(win))
        .filter(F.col("_rk") == 1)
        .select(key_col, value_col)
    )


def repair_geolocation(
    geo_raw_df: DataFrame, executed_at: datetime | None = None
) -> tuple[DataFrame, DataFrame, list[dict[str, Any]], int, int]:
    """Apply R1.11, R1.12, R1.14, and R1.13 centroid aggregation from geolocation_raw."""
    ts = executed_at or datetime.now(timezone.utc)
    base_df = geo_raw_df.select(
        normalize_zip(F.col("zip_code_prefix")).alias("zip_code_prefix"),
        F.col("lat").cast("double").alias("lat"),
        F.col("lng").cast("double").alias("lng"),
        F.col("city").cast("string").alias("city"),
        F.trim(F.col("state").cast("string")).alias("state"),
    ).persist(StorageLevel.MEMORY_AND_DISK)

    in_bounds_expr = (
        F.col("lat").isNotNull()
        & F.col("lng").isNotNull()
        & F.col("lat").between(BRAZIL_LAT_MIN, BRAZIL_LAT_MAX)
        & F.col("lng").between(BRAZIL_LNG_MIN, BRAZIL_LNG_MAX)
    )
    raw_stats = base_df.agg(
        F.count(F.lit(1)).alias("raw_count"),
        F.sum(F.when(~in_bounds_expr, 1).otherwise(0)).alias("raw_oob"),
    ).collect()[0]
    raw_count = int(raw_stats["raw_count"] or 0)
    raw_oob = int(raw_stats["raw_oob"] or 0)

    # R1.11: deduplicate exact duplicate rows on (zip_code_prefix, lat, lng, city, state).
    dedup_df = base_df.dropDuplicates(
        ["zip_code_prefix", "lat", "lng", "city", "state"]
    ).persist(StorageLevel.MEMORY_AND_DISK)
    dedup_stats = dedup_df.agg(
        F.count(F.lit(1)).alias("dedup_count"),
        F.sum(F.when(~in_bounds_expr, 1).otherwise(0)).alias("dedup_oob"),
    ).collect()[0]
    base_df.unpersist()
    dedup_count = int(dedup_stats["dedup_count"] or 0)
    dedup_oob = int(dedup_stats["dedup_oob"] or 0)
    r1_11_affected = raw_count - dedup_count

    # R1.12: drop coordinates outside Brazil bounding box.
    bounded_df = dedup_df.filter(in_bounds_expr)

    # Measure how many zip centroids would have changed before normalizing city names.
    raw_mode_city = _deterministic_mode(bounded_df, "zip_code_prefix", "city")
    raw_zip_city_changed = int(
        raw_mode_city.filter(
            ~(F.col("city").eqNullSafe(normalize_city_col(F.col("city"))))
        ).count()
    )

    # R1.14: normalize city names prior to centroid aggregation.
    norm_city = normalize_city_col(F.col("city"))
    geo_clean_rows = (
        bounded_df.withColumn("_city_changed", ~(F.col("city").eqNullSafe(norm_city)))
        .withColumn("city", norm_city)
        .persist(StorageLevel.MEMORY_AND_DISK)
    )
    geo_rows_changed = int(
        geo_clean_rows.agg(
            F.sum(F.when(F.col("_city_changed"), 1).otherwise(0)).alias("c")
        ).collect()[0]["c"]
        or 0
    )
    dedup_df.unpersist()

    # R1.13: compute clean_geo_zip centroids (GeoJSON Point) and clean_geo_city fallback table.
    valid_zip_rows = geo_clean_rows.filter(F.col("zip_code_prefix").isNotNull())
    zip_agg = valid_zip_rows.groupBy("zip_code_prefix").agg(
        F.count(F.lit(1)).cast("int").alias("coordinate_count"),
        F.avg("lat").cast("double").alias("_avg_lat"),
        F.avg("lng").cast("double").alias("_avg_lng"),
        F.min("lat").cast("double").alias("_min_lat"),
        F.max("lat").cast("double").alias("_max_lat"),
        F.min("lng").cast("double").alias("_min_lng"),
        F.max("lng").cast("double").alias("_max_lng"),
    )
    mode_city = _deterministic_mode(valid_zip_rows, "zip_code_prefix", "city")
    mode_state = _deterministic_mode(valid_zip_rows, "zip_code_prefix", "state")

    clean_geo_zip = (
        zip_agg.join(mode_city, on="zip_code_prefix", how="left")
        .join(mode_state, on="zip_code_prefix", how="left")
        .select(
            F.col("zip_code_prefix").alias("_id"),
            "zip_code_prefix",
            "coordinate_count",
            F.struct(
                F.lit("Point").alias("type"),
                F.array(F.col("_avg_lng"), F.col("_avg_lat")).alias("coordinates"),
            ).alias("location"),
            F.array(F.col("_min_lat"), F.col("_max_lat")).alias("latitude_range"),
            F.array(F.col("_min_lng"), F.col("_max_lng")).alias("longitude_range"),
            "city",
            "state",
        )
    )

    clean_geo_city = (
        geo_clean_rows.filter(F.col("state").isNotNull() & F.col("city").isNotNull())
        .groupBy("state", "city")
        .agg(
            F.count(F.lit(1)).cast("int").alias("coordinate_count"),
            F.avg("lat").cast("double").alias("_avg_lat"),
            F.avg("lng").cast("double").alias("_avg_lng"),
        )
        .select(
            F.concat_ws("|", F.col("state"), F.col("city")).alias("_id"),
            "state",
            "city",
            "coordinate_count",
            F.struct(
                F.lit("Point").alias("type"),
                F.array(F.col("_avg_lng"), F.col("_avg_lat")).alias("coordinates"),
            ).alias("location"),
        )
    )

    logs = [
        _make_log_entry(
            "R1.11",
            "clean_geo_zip",
            "deduplicate_rows",
            "Deduplicate exact duplicate rows in geolocation_raw on (zip_code_prefix, lat, lng, city, state)",
            r1_11_affected,
            f"Deduplicated {raw_count:,} raw rows -> {dedup_count:,} unique rows",
            ts,
        ),
        _make_log_entry(
            "R1.12",
            "clean_geo_zip",
            "drop_out_of_bounds",
            "Drop coordinates outside Brazil bounding box lat [-33.75, 5.27], lng [-73.99, -32.39]",
            dedup_oob,
            (
                f"Dropped {dedup_oob:,} deduplicated out-of-bounds rows "
                f"({raw_oob:,} total raw rows before R1.11 deduplication)"
            ),
            ts,
        ),
    ]
    return clean_geo_zip, clean_geo_city, logs, raw_zip_city_changed, geo_rows_changed


def normalize_clean_geo_zip(clean_geo_zip_df: DataFrame) -> tuple[DataFrame, int]:
    """Idempotently normalize city and zip_code_prefix on an existing clean_geo_zip table."""
    df = _ensure_id_column(clean_geo_zip_df, "zip_code_prefix")
    norm_city = normalize_city_col(F.col("city"))
    changed_cond = ~(F.col("city").eqNullSafe(norm_city))
    df = (
        df.withColumn("_city_changed", changed_cond)
        .withColumn("city", norm_city)
        .withColumn("zip_code_prefix", normalize_zip(F.col("zip_code_prefix")))
        .persist(StorageLevel.MEMORY_AND_DISK)
    )
    changed_count = int(
        df.agg(F.sum(F.when(F.col("_city_changed"), 1).otherwise(0)).alias("c")).collect()[0]["c"]
        or 0
    )
    return df.drop("_city_changed"), changed_count


def compute_missing_zip_fallback_stats(
    clean_orders_df: DataFrame,
    clean_sellers_df: DataFrame,
    clean_geo_zip_df: DataFrame,
    clean_geo_city_df: DataFrame,
) -> dict[str, int]:
    """Measure missing-zip counts across clean_orders & clean_sellers and fallback coverage."""
    known_zips = F.broadcast(
        clean_geo_zip_df.select(F.col("zip_code_prefix").alias("_known_zip")).distinct()
    )
    known_cities = F.broadcast(
        clean_geo_city_df.select(
            F.col("state").alias("_city_state"),
            F.col("city").alias("_city_name"),
        )
        .distinct()
        .withColumn("_has_city_fallback", F.lit(True))
    )
    known_states = F.broadcast(
        clean_geo_zip_df.filter(F.col("state").isNotNull())
        .select(F.col("state").alias("_known_state"))
        .distinct()
        .withColumn("_has_state_fallback", F.lit(True))
    )

    def _entity_stats(entity_df: DataFrame) -> dict[str, int]:
        missing = (
            entity_df.join(known_zips, entity_df["_zip"] == known_zips["_known_zip"], "left")
            .filter(F.col("_known_zip").isNull())
            .join(
                known_cities,
                (entity_df["_state"] == known_cities["_city_state"])
                & (entity_df["_city"] == known_cities["_city_name"]),
                "left",
            )
            .join(
                known_states,
                entity_df["_state"] == known_states["_known_state"],
                "left",
            )
        )
        row = missing.agg(
            F.count(F.lit(1)).alias("missing_total"),
            F.sum(F.when(F.coalesce(F.col("_has_city_fallback"), F.lit(False)), 1).otherwise(0)).alias(
                "city_fallback"
            ),
            F.sum(
                F.when(
                    ~F.coalesce(F.col("_has_city_fallback"), F.lit(False))
                    & F.coalesce(F.col("_has_state_fallback"), F.lit(False)),
                    1,
                ).otherwise(0)
            ).alias("state_fallback"),
        ).collect()[0]
        return {
            "missing_total": int(row["missing_total"] or 0),
            "city_fallback": int(row["city_fallback"] or 0),
            "state_fallback": int(row["state_fallback"] or 0),
        }

    order_entities = clean_orders_df.select(
        normalize_zip(F.col("customer.zip_code_prefix")).alias("_zip"),
        F.trim(F.col("customer.state").cast("string")).alias("_state"),
        normalize_city_col(F.col("customer.city")).alias("_city"),
    )
    seller_entities = clean_sellers_df.select(
        normalize_zip(F.col("zip_code_prefix")).alias("_zip"),
        F.trim(F.col("state").cast("string")).alias("_state"),
        normalize_city_col(F.col("city")).alias("_city"),
    )

    ord_stats = _entity_stats(order_entities)
    sell_stats = _entity_stats(seller_entities)
    return {
        "orders_missing": ord_stats["missing_total"],
        "orders_city_fallback": ord_stats["city_fallback"],
        "orders_state_fallback": ord_stats["state_fallback"],
        "sellers_missing": sell_stats["missing_total"],
        "sellers_city_fallback": sell_stats["city_fallback"],
        "sellers_state_fallback": sell_stats["state_fallback"],
        "total_missing": ord_stats["missing_total"] + sell_stats["missing_total"],
    }


def _write_mongo(dataframe: DataFrame, collection: str) -> int:
    cached = dataframe.persist(StorageLevel.MEMORY_AND_DISK)
    try:
        count = cached.count()
        (
            cached.write.format("mongodb")
            .mode("overwrite")
            .option("database", MONGO_DATABASE)
            .option("collection", collection)
            .save()
        )
        return count
    finally:
        cached.unpersist()


def create_clean_indexes(database: Any) -> None:
    """Create MongoDB indexes on repaired collections."""
    database.clean_orders.create_index("order_status")
    database.clean_orders.create_index("timestamps.purchase")
    database.clean_orders.create_index("customer.customer_unique_id")
    database.clean_orders.create_index("items.product_id")
    database.clean_orders.create_index("items.seller_id")
    database.clean_orders.create_index("reviews.review_id")
    database.clean_products.create_index("category.name_en")
    database.clean_products.create_index("category.name_pt")
    database.clean_sellers.create_index([("state", 1), ("city", 1)])
    database.clean_sellers.create_index("zip_code_prefix")
    database.clean_geo_zip.create_index([("location", "2dsphere")])
    database.clean_geo_zip.create_index("state")
    database.clean_geo_zip.create_index([("state", 1), ("city", 1)])
    database.clean_geo_city.create_index([("location", "2dsphere")])
    database.clean_geo_city.create_index([("state", 1), ("city", 1)])
    database.repair_log.create_index("rule_id")


def run_repair(spark: SparkSession, mongo_uri: str = URI) -> list[dict[str, Any]]:
    """Run Tier R1 repair reading raw collections and writing clean collections + repair_log."""
    executed_at = datetime.now(timezone.utc)

    orders_df = read(spark, "orders")
    products_df = read(spark, "products")
    sellers_df = read(spark, "sellers")
    geo_raw_df = read(spark, "geolocation_raw")

    clean_orders, order_logs, orders_city_changed = repair_orders(
        orders_df, executed_at=executed_at
    )
    clean_products, product_logs = repair_products(
        products_df, executed_at=executed_at
    )
    clean_sellers, sellers_city_changed = repair_sellers(sellers_df)
    clean_geo_zip, clean_geo_city, geo_logs, geo_zip_city_changed, geo_rows_changed = (
        repair_geolocation(geo_raw_df, executed_at=executed_at)
    )

    clean_orders = clean_orders.persist(StorageLevel.MEMORY_AND_DISK)
    clean_sellers = clean_sellers.persist(StorageLevel.MEMORY_AND_DISK)
    clean_geo_zip = clean_geo_zip.persist(StorageLevel.MEMORY_AND_DISK)
    clean_geo_city = clean_geo_city.persist(StorageLevel.MEMORY_AND_DISK)

    fallback_stats = compute_missing_zip_fallback_stats(
        clean_orders, clean_sellers, clean_geo_zip, clean_geo_city
    )

    zip_count = clean_geo_zip.count()
    city_count = clean_geo_city.count()

    r1_13_log = _make_log_entry(
        "R1.13",
        "clean_geo_zip",
        "build_centroids_and_fallback",
        "Build clean_geo_zip and clean_geo_city centroids with city/state fallback for missing ZIP prefixes",
        fallback_stats["total_missing"],
        (
            f"Built {zip_count:,} ZIP centroids and {city_count:,} (state, city) centroids; "
            f"missing ZIPs: {fallback_stats['orders_missing']:,} orders "
            f"({fallback_stats['orders_city_fallback']:,} city+state, "
            f"{fallback_stats['orders_state_fallback']:,} state), "
            f"{fallback_stats['sellers_missing']:,} sellers "
            f"({fallback_stats['sellers_city_fallback']:,} city+state, "
            f"{fallback_stats['sellers_state_fallback']:,} state)"
        ),
        executed_at,
    )
    r1_14_log = _make_log_entry(
        "R1.14",
        "clean_orders, clean_sellers, clean_geo_zip",
        "normalize_text",
        "Normalize city names (trim, lowercase, strip diacritics) across customer, seller, and geo collections",
        orders_city_changed + sellers_city_changed + geo_zip_city_changed,
        (
            f"clean_orders.customer.city: {orders_city_changed:,}; "
            f"clean_sellers.city: {sellers_city_changed:,}; "
            f"clean_geo_zip.city centroids: {geo_zip_city_changed:,} "
            f"({geo_rows_changed:,} deduplicated geolocation rows normalized)"
        ),
        executed_at,
    )

    all_logs = sorted(
        [*order_logs, *product_logs, *geo_logs, r1_13_log, r1_14_log],
        key=lambda entry: (int(entry["rule_id"].split(".")[1]), entry["rule_id"]),
    )

    written_counts = {
        "clean_orders": _write_mongo(clean_orders, "clean_orders"),
        "clean_products": _write_mongo(clean_products, "clean_products"),
        "clean_sellers": _write_mongo(clean_sellers, "clean_sellers"),
        "clean_geo_zip": _write_mongo(clean_geo_zip, "clean_geo_zip"),
        "clean_geo_city": _write_mongo(clean_geo_city, "clean_geo_city"),
    }

    clean_orders.unpersist()
    clean_products.unpersist()
    clean_sellers.unpersist()
    clean_geo_zip.unpersist()
    clean_geo_city.unpersist()
    spark.catalog.clearCache()

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        client.admin.command("ping")
        database = client[MONGO_DATABASE]
        database.drop_collection("repair_log")
        database.repair_log.insert_many(all_logs)
        create_clean_indexes(database)

    print("Written repaired collections:")
    for coll_name, doc_count in written_counts.items():
        print(f"  {MONGO_DATABASE}.{coll_name}: {doc_count:,} documents")
    print(f"  {MONGO_DATABASE}.repair_log: {len(all_logs)} rules")
    for entry in all_logs:
        print(f"  [{entry['rule_id']}] affected={entry['affected']:,} — {entry['description']}")
    return all_logs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Tier R1 deterministic repair from raw MongoDB collections."
    )
    parser.add_argument(
        "--mongo-uri",
        default=URI,
        help=f"MongoDB URI (default: {URI})",
    )
    args = parser.parse_args()

    spark = create_spark_session("olist-tier-r1-repair")
    try:
        run_repair(spark, mongo_uri=args.mongo_uri)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
