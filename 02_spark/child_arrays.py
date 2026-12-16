"""Safe Spark expansion of order child arrays used by feature and read-model ETL."""

from __future__ import annotations

from pyspark.sql import DataFrame, functions as F


def _raise_for_invalid_item_ids(rows: DataFrame) -> None:
    invalid = rows.filter(F.col("order_item_id").isNotNull() & (F.col("order_item_id") <= 0)).limit(1).collect()
    if invalid:
        raise ValueError(f"order_item_id must be positive: {invalid[0].asDict()}")


def explode_valid_items(orders: DataFrame) -> DataFrame:
    """Expand actual item records, ignore null/empty-array placeholders, and reject duplicate item keys."""
    rows = (
        orders.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.explode_outer("items").alias("_item"),
        )
        .select(
            "order_id",
            F.col("_item.order_item_id").cast("int").alias("order_item_id"),
            F.col("_item.product_id").cast("string").alias("product_id"),
            F.col("_item.seller_id").cast("string").alias("seller_id"),
            F.col("_item.price").cast("double").alias("item_price"),
            F.col("_item.freight_value").cast("double").alias("freight_value"),
        )
    )
    _raise_for_invalid_item_ids(rows)
    valid = rows.filter(F.col("order_item_id").isNotNull())
    duplicate = (
        valid.groupBy("order_id", "order_item_id")
        .count()
        .filter(F.col("count") > 1)
        .limit(1)
        .collect()
    )
    if duplicate:
        pair = duplicate[0].asDict()
        raise ValueError(f"Duplicate (order_id, order_item_id) in item array: {pair}")
    return valid


def explode_valid_payments(orders: DataFrame) -> DataFrame:
    """Expand actual payment records while dropping explode_outer null placeholders."""
    rows = orders.select(
        F.col("order_id").cast("string").alias("order_id"),
        F.explode_outer("payments").alias("_payment"),
    ).select(
        "order_id",
        F.col("_payment.payment_sequential").cast("int").alias("payment_sequential"),
        F.col("_payment.payment_type").cast("string").alias("payment_type"),
        F.col("_payment.payment_value").cast("double").alias("payment_value"),
        F.col("_payment.payment_installments").cast("int").alias("payment_installments"),
    )
    return rows.filter(F.col("payment_sequential").isNotNull())
