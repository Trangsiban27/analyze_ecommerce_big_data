"""Build order-level modeling features from an orders MongoDB collection."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.storagelevel import StorageLevel

from repair import normalize_city_col, normalize_zip
from spark_session import MONGO_DATABASE, create_spark_session, read

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "output"
EARTH_RADIUS_KM = 6371.0088
VALID_VARIANTS = ("raw", "clean")


def resolve_variant_and_orders_collection(
    orders_collection: str | None = None,
    variant: str | None = None,
) -> tuple[str, str]:
    """Resolve source orders collection and raw|clean variant with backward compatibility."""
    if variant is not None and variant not in VALID_VARIANTS:
        raise ValueError(f"Unsupported variant: {variant!r}. Expected one of {VALID_VARIANTS}.")

    resolved_orders = orders_collection
    if resolved_orders is None:
        resolved_orders = "clean_orders" if variant == "clean" else "orders"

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
    exploded = (
        delivered_orders.select(
            "order_id",
            F.trim(F.col("customer.state").cast("string")).alias("buyer_state"),
            F.col("customer.city").alias("buyer_city"),
            F.col("customer.zip_code_prefix").alias("buyer_zip_code_prefix"),
            F.explode("items").alias("item"),
        )
        .select(
            "order_id",
            "buyer_state",
            "buyer_city",
            "buyer_zip_code_prefix",
            F.col("item.order_item_id").cast("int").alias("order_item_id"),
            F.col("item.product_id").cast("string").alias("product_id"),
            F.col("item.seller_id").cast("string").alias("seller_id"),
            F.col("item.price").cast("double").alias("item_price"),
            F.col("item.freight_value").cast("double").alias("freight_value"),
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
        F.count(F.lit(1)).cast("int").alias("item_count"),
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
    payment_rows = (
        delivered_orders.select(
            "order_id", F.explode_outer("payments").alias("payment")
        )
        .select(
            "order_id",
            F.col("payment.payment_type").alias("payment_type"),
            F.col("payment.payment_value").cast("double").alias("payment_value"),
            F.col("payment.payment_installments")
            .cast("int")
            .alias("payment_installments"),
        )
    )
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

    return features.select(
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


def build_order_features(
    spark: SparkSession,
    orders_collection: str = "orders",
    variant: str | None = None,
) -> DataFrame:
    """Build one feature row per delivered order from the named MongoDB collection."""
    resolved_orders, resolved_variant = resolve_variant_and_orders_collection(
        orders_collection=orders_collection,
        variant=variant,
    )
    if resolved_variant == "clean":
        products_coll = "clean_products"
        sellers_coll = "clean_sellers"
        geo_zip_coll = "clean_geo_zip"
        geo_city_df: DataFrame | None = read(spark, "clean_geo_city")
    else:
        products_coll = "products"
        sellers_coll = "sellers"
        geo_zip_coll = "geo_zip"
        geo_city_df = None

    return build_order_features_from_frames(
        orders_df=read(spark, resolved_orders),
        products_df=read(spark, products_coll),
        sellers_df=read(spark, sellers_coll),
        geo_zip_df=read(spark, geo_zip_coll),
        source_collection=resolved_orders,
        variant=resolved_variant,
        geo_city_df=geo_city_df,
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
    args = parser.parse_args()

    orders_collection, variant = resolve_variant_and_orders_collection(
        orders_collection=args.orders_collection,
        variant=args.variant,
    )

    spark = create_spark_session(f"features-{orders_collection}")
    try:
        features = build_order_features(
            spark,
            orders_collection=orders_collection,
            variant=variant,
        )
        output_collection = (
            args.output_collection
            or f"order_features_{orders_collection}"
        )
        parquet_path, row_count = write_order_features(
            features,
            orders_collection=orders_collection,
            output_dir=args.output_dir,
            output_collection=output_collection,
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
