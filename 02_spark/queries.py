"""Run report-oriented Spark SQL aggregates over source-specific order features."""

from __future__ import annotations

import argparse
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from pymongo import MongoClient
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.storagelevel import StorageLevel

from spark_session import MONGO_DATABASE, URI, create_spark_session, read


@dataclass(frozen=True)
class AggregateQuery:
    name: str
    collection: str
    purpose: str
    sql: str


QUERIES = (
    AggregateQuery(
        name="monthly_revenue",
        collection="agg_monthly_revenue",
        purpose="Biểu đồ xu hướng doanh thu và số đơn theo tháng",
        sql="""
            SELECT
                CONCAT('month:', COALESCE(order_year_month, 'unknown')) AS _id,
                order_year_month,
                SUM(COALESCE(total_price, 0.0) + COALESCE(total_freight, 0.0)) AS revenue,
                COUNT(DISTINCT order_id) AS order_count
            FROM order_features
            WHERE order_year_month IS NOT NULL
            GROUP BY order_year_month
            ORDER BY order_year_month
        """,
    ),
    AggregateQuery(
        name="late_by_state",
        collection="agg_late_by_state",
        purpose="Tỷ lệ giao trễ theo bang của người mua",
        sql="""
            SELECT
                CONCAT('state:', COALESCE(customer_state, 'unknown')) AS _id,
                COALESCE(customer_state, 'unknown') AS customer_state,
                SUM(CASE WHEN is_late = 1 THEN 1 ELSE 0 END) AS late_order_count,
                SUM(CASE WHEN is_late IN (0, 1) THEN 1 ELSE 0 END) AS eligible_order_count,
                CASE
                    WHEN SUM(CASE WHEN is_late IN (0, 1) THEN 1 ELSE 0 END) > 0
                    THEN 100.0 * SUM(CASE WHEN is_late = 1 THEN 1 ELSE 0 END)
                         / SUM(CASE WHEN is_late IN (0, 1) THEN 1 ELSE 0 END)
                    ELSE NULL
                END AS late_rate_pct
            FROM order_features
            GROUP BY COALESCE(customer_state, 'unknown')
        """,
    ),
    AggregateQuery(
        name="review_by_delivery",
        collection="agg_review_by_delivery",
        purpose="So sánh điểm review giữa giao trễ và đúng hạn",
        sql="""
            SELECT
                CONCAT('delivery:', delivery_group) AS _id,
                delivery_group,
                COUNT(*) AS reviewed_order_count,
                AVG(review_score) AS average_review_score
            FROM (
                SELECT
                    CASE WHEN is_late = 1 THEN 'late' ELSE 'on_time' END AS delivery_group,
                    review_score
                FROM order_features
                WHERE is_late IN (0, 1) AND review_score IS NOT NULL
            ) delivery_reviews
            GROUP BY delivery_group
        """,
    ),
    AggregateQuery(
        name="low_rating_by_category",
        collection="agg_low_rating_by_category",
        purpose="Top 10 danh mục theo tỷ lệ review thấp (1–2 sao)",
        sql="""
            WITH category_reviews AS (
                SELECT
                    most_expensive_item_category AS category_name_en,
                    COUNT(*) AS reviewed_order_count,
                    SUM(CASE WHEN review_score <= 2 THEN 1 ELSE 0 END) AS low_rating_count,
                    AVG(review_score) AS average_review_score
                FROM order_features
                WHERE most_expensive_item_category IS NOT NULL
                  AND review_score IS NOT NULL
                GROUP BY most_expensive_item_category
                HAVING COUNT(*) >= 100
            )
            SELECT
                CONCAT('category:', category_name_en) AS _id,
                category_name_en,
                reviewed_order_count,
                low_rating_count,
                100.0 * low_rating_count / reviewed_order_count AS low_rating_rate_pct,
                average_review_score
            FROM category_reviews
            ORDER BY low_rating_rate_pct DESC, reviewed_order_count DESC
            LIMIT 10
        """,
    ),
    AggregateQuery(
        name="distance_delivery_review",
        collection="agg_distance_delivery_review",
        purpose="Khoảng cách theo nhóm so với ngày giao và điểm review",
        sql="""
            WITH distance_groups AS (
                SELECT
                    CASE
                        WHEN max_distance_km < 100 THEN '00-100 km'
                        WHEN max_distance_km < 500 THEN '100-500 km'
                        WHEN max_distance_km < 1000 THEN '500-1000 km'
                        WHEN max_distance_km < 2000 THEN '1000-2000 km'
                        ELSE '2000+ km'
                    END AS distance_band,
                    max_distance_km,
                    delivery_days,
                    review_score
                FROM order_features
                WHERE max_distance_km >= 0
            )
            SELECT
                CONCAT('distance:', distance_band) AS _id,
                distance_band,
                COUNT(*) AS order_count,
                AVG(max_distance_km) AS average_max_distance_km,
                AVG(delivery_days) AS average_delivery_days,
                COUNT(review_score) AS reviewed_order_count,
                AVG(review_score) AS average_review_score
            FROM distance_groups
            GROUP BY distance_band
            ORDER BY CASE distance_band
                WHEN '00-100 km' THEN 1
                WHEN '100-500 km' THEN 2
                WHEN '500-1000 km' THEN 3
                WHEN '1000-2000 km' THEN 4
                ELSE 5
            END
        """,
    ),
    AggregateQuery(
        name="payment_mix",
        collection="agg_payment_mix",
        purpose="Cơ cấu phương thức thanh toán và số kỳ trả góp",
        sql="""
            WITH payment_groups AS (
                SELECT
                    COALESCE(main_payment_method, 'unknown') AS main_payment_method,
                    max_installments,
                    COUNT(*) AS order_count
                FROM order_features
                GROUP BY COALESCE(main_payment_method, 'unknown'), max_installments
            ), total_orders AS (
                SELECT SUM(order_count) AS all_orders
                FROM payment_groups
            )
            SELECT
                CONCAT(
                    'payment:', main_payment_method,
                    '|installments:', COALESCE(CAST(max_installments AS STRING), 'unknown')
                ) AS _id,
                main_payment_method,
                max_installments,
                CONCAT(
                    main_payment_method, ' / ',
                    COALESCE(CAST(max_installments AS STRING), 'unknown'), ' kỳ'
                ) AS payment_segment,
                order_count,
                100.0 * payment_groups.order_count / total_orders.all_orders AS share_pct
            FROM payment_groups CROSS JOIN total_orders
            ORDER BY payment_groups.order_count DESC,
                     payment_groups.main_payment_method,
                     payment_groups.max_installments
        """,
    ),
    AggregateQuery(
        name="same_vs_cross_state",
        collection="agg_state_comparison",
        purpose="So sánh phí ship, ngày giao và điểm review cùng bang/khác bang",
        sql="""
            SELECT
                CONCAT('state_group:', state_group) AS _id,
                state_group,
                COUNT(*) AS order_count,
                AVG(total_freight) AS average_total_freight,
                AVG(delivery_days) AS average_delivery_days,
                COUNT(review_score) AS reviewed_order_count,
                AVG(review_score) AS average_review_score
            FROM (
                SELECT
                    CASE WHEN same_state_flag = 1 THEN 'same_state' ELSE 'cross_state' END AS state_group,
                    total_freight,
                    delivery_days,
                    review_score
                FROM order_features
                WHERE same_state_flag IN (0, 1)
            ) state_orders
            GROUP BY state_group
        """,
    ),
)


def _write_mongo(dataframe: DataFrame, collection: str, mode: str = "overwrite") -> None:
    (
        dataframe.write.format("mongodb")
        .mode(mode)
        .option("database", MONGO_DATABASE)
        .option("collection", collection)
        .save()
    )


def run_queries(spark: SparkSession, source_collection: str = "orders") -> list[dict]:
    """Run all report queries, replace their Mongo collections, and append timings."""
    feature_collection = f"order_features_{source_collection}"
    source_read_started = time.perf_counter()
    cached_source = (
        read(spark, feature_collection)
        .filter(F.col("source_collection") == source_collection)
        .persist(StorageLevel.MEMORY_AND_DISK)
    )
    try:
        source_rows = cached_source.count()
        source_read_ms = round((time.perf_counter() - source_read_started) * 1000, 2)
        cached_source.createOrReplaceTempView("order_features")
        print(
            f"Source read: {MONGO_DATABASE}.{feature_collection}; "
            f"rows={source_rows:,}, time={source_read_ms:.2f} ms"
        )
        return _run_report_queries(
            spark,
            source_collection=source_collection,
            feature_collection=feature_collection,
            source_rows=source_rows,
            source_read_ms=source_read_ms,
        )
    finally:
        cached_source.unpersist()


def _run_report_queries(
    spark: SparkSession,
    source_collection: str,
    feature_collection: str,
    source_rows: int,
    source_read_ms: float,
) -> list[dict]:
    print(
        f"Spark SQL source: {MONGO_DATABASE}.{feature_collection} "
        f"(source_collection={source_collection})"
    )

    timing_records: list[dict] = []
    for query in QUERIES:
        query_started = time.perf_counter()
        cached_result = spark.sql(query.sql).persist(StorageLevel.MEMORY_AND_DISK)
        try:
            result_rows = cached_result.count()
            execution_ms = round((time.perf_counter() - query_started) * 1000, 2)

            write_started = time.perf_counter()
            output = cached_result.withColumn(
                "source_collection", F.lit(source_collection)
            )
            _write_mongo(output, query.collection)
            write_ms = round((time.perf_counter() - write_started) * 1000, 2)
        finally:
            cached_result.unpersist()

        timing_records.append(
            {
                "_id": str(uuid.uuid4()),
                "query_name": query.name,
                "target_collection": query.collection,
                "purpose": query.purpose,
                "source_collection": source_collection,
                "source_rows": source_rows,
                "source_read_ms": source_read_ms,
                "result_rows": result_rows,
                "execution_ms": execution_ms,
                "write_ms": write_ms,
                "total_ms": round(source_read_ms + execution_ms + write_ms, 2),
                "executed_at": datetime.now(timezone.utc),
            }
        )
        print(
            f"{query.name}: {result_rows:,} rows -> {MONGO_DATABASE}.{query.collection}; "
            f"query={execution_ms:.2f} ms, write={write_ms:.2f} ms"
        )

    if timing_records:
        with MongoClient(URI, serverSelectionTimeoutMS=4_000) as client:
            client.admin.command("ping")
            client[MONGO_DATABASE]["query_timings"].insert_many(timing_records)
        print(
            f"Appended {len(timing_records)} timing records to "
            f"{MONGO_DATABASE}.query_timings"
        )
    return timing_records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run seven Spark SQL report queries from order_features_<source>."
    )
    parser.add_argument(
        "--source",
        default="orders",
        help="Value of source_collection to aggregate (default: orders).",
    )
    args = parser.parse_args()

    spark = create_spark_session(f"olist-report-queries-{args.source}")
    try:
        run_queries(spark, source_collection=args.source)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
