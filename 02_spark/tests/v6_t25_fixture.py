"""Shared Spark fixture for T25 null/empty child-array checks."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.types import ArrayType, DoubleType, IntegerType, StringType, StructField, StructType

from child_arrays import explode_valid_items, explode_valid_payments


ITEM_SCHEMA = StructType([
    StructField("order_item_id", IntegerType(), True),
    StructField("product_id", StringType(), True),
    StructField("seller_id", StringType(), True),
    StructField("price", DoubleType(), True),
    StructField("freight_value", DoubleType(), True),
])
PAYMENT_SCHEMA = StructType([
    StructField("payment_sequential", IntegerType(), True),
    StructField("payment_type", StringType(), True),
    StructField("payment_value", DoubleType(), True),
    StructField("payment_installments", IntegerType(), True),
])
ORDER_SCHEMA = StructType([
    StructField("order_id", StringType(), False),
    StructField("items", ArrayType(ITEM_SCHEMA), True),
    StructField("payments", ArrayType(PAYMENT_SCHEMA), True),
])

NULL_ITEM = (None, None, None, None, None)
ITEM_1 = (1, "p1", "s1", 10.0, 2.0)
ITEM_2 = (2, "p2", "s2", 20.0, 3.0)
NULL_PAYMENT = (None, None, None, None)
PAYMENT_1 = (1, "credit_card", 12.0, 1)
PAYMENT_2 = (2, "voucher", 23.0, 2)


def run_child_array_fixture(spark: SparkSession) -> dict:
    orders = spark.createDataFrame([
        ("null_arrays", None, None),
        ("empty_arrays", [], []),
        ("placeholders_only", [None, NULL_ITEM], [None, NULL_PAYMENT]),
        ("mixed", [None, NULL_ITEM, ITEM_1, ITEM_2], [None, NULL_PAYMENT, PAYMENT_1, PAYMENT_2]),
    ], ORDER_SCHEMA)
    items = explode_valid_items(orders)
    payments = explode_valid_payments(orders)
    item_rows = items.orderBy("order_item_id").collect()
    payment_rows = payments.orderBy("payment_sequential").collect()

    duplicate_order = spark.createDataFrame([
        ("duplicate", [ITEM_1, ITEM_1], []),
    ], ORDER_SCHEMA)
    duplicate_rejected = False
    duplicate_error = None
    try:
        explode_valid_items(duplicate_order)
    except ValueError as exc:
        duplicate_rejected = True
        duplicate_error = str(exc)

    return {
        "input_order_count": orders.count(),
        "valid_item_rows": len(item_rows),
        "valid_item_ids": [int(row.order_item_id) for row in item_rows],
        "item_rows_by_order": {row.order_id: sum(item.order_id == row.order_id for item in item_rows)
                                for row in item_rows},
        "valid_payment_rows": len(payment_rows),
        "valid_payment_sequences": [int(row.payment_sequential) for row in payment_rows],
        "payment_rows_by_order": {row.order_id: sum(payment.order_id == row.order_id for payment in payment_rows)
                                   for row in payment_rows},
        "duplicate_item_id_rejected": duplicate_rejected,
        "duplicate_error": duplicate_error,
    }
