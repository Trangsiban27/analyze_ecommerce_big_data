"""Build and audit the draft at-order feature table independently of labels."""

from pathlib import Path

import numpy as np
import pandas as pd

from audit_v6 import ORDERS, PURCHASE, parse_columns

CUSTOMERS = "olist_customers_dataset.csv"
ITEMS = "olist_order_items_dataset.csv"
PAYMENTS = "olist_order_payments_dataset.csv"
PRODUCTS = "olist_products_dataset.csv"
SELLERS = "olist_sellers_dataset.csv"
ESTIMATE = "order_estimated_delivery_date"

FEATURE_SOURCES = {
    "purchase_month": (ORDERS, PURCHASE, "Local calendar month, 1–12", "purchase_timestamp"),
    "purchase_weekday": (ORDERS, PURCHASE, "Local weekday, Monday=0", "purchase_timestamp"),
    "customer_state": (CUSTOMERS, "customer_state", "Order customer_id → state", "order_customer_snapshot"),
    "customer_zip_prefix": (CUSTOMERS, "customer_zip_code_prefix", "Order customer_id → 5-digit prefix", "order_customer_snapshot"),
    "item_count": (ITEMS, "order_item_id", "Count unique item rows per order", "order_item_snapshot"),
    "seller_count": (ITEMS, "seller_id", "Count distinct seller IDs on item rows", "order_item_snapshot"),
    "total_price": (ITEMS, "price", "Sum item price in integer centavos, convert to BRL", "order_item_snapshot"),
    "total_freight": (ITEMS, "freight_value", "Sum freight in integer centavos, convert to BRL", "order_item_snapshot"),
    "est_days": (ORDERS, ESTIMATE, "Positive estimated delivery timestamp minus purchase timestamp in days", "estimate_as_of_unverified"),
}
CORE_FEATURES = tuple(name for name in FEATURE_SOURCES if name != "est_days")


def feature_availability() -> pd.DataFrame:
    return pd.DataFrame([
        {"feature": name, "source_file": source, "source_field": column, "transform": transform,
         "evidence": evidence, "draft_role": "sensitivity_only" if name == "est_days" else "A_core",
         "available_as_of_assumption": "Snapshot represents the value at purchase; source has no change log"}
        for name, (source, column, transform, evidence) in FEATURE_SOURCES.items()
    ])


def require_unique(frame: pd.DataFrame, columns: list[str], source: str) -> None:
    if frame[columns].isna().any().any() or frame.duplicated(columns).any():
        raise ValueError(f"{source} contains missing or duplicate keys: {columns}.")


def money_minor(values: pd.Series, column: str) -> pd.Series:
    scaled = pd.to_numeric(values, errors="coerce") * 100
    rounded = scaled.round()
    valid = (np.isfinite(scaled) & scaled.ge(0) & np.isclose(scaled, rounded, rtol=0, atol=1e-6)).fillna(False)
    if not valid.all():
        raise ValueError(f"{column} contains {int((~valid).sum())} invalid BRL amounts in development.")
    return rounded.astype("Int64")


def audit_core_data(source: Path, dev_ids: pd.Series, all_order_ids: pd.Series) -> tuple[pd.DataFrame, dict]:
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", "customer_id", PURCHASE, ESTIMATE], dtype={"order_id": "string"})
    orders = orders.loc[orders["order_id"].isin(dev_ids)].copy()
    parse_columns(orders, [PURCHASE, ESTIMATE])
    require_unique(orders, ["order_id"], ORDERS)

    customers = pd.read_csv(source / CUSTOMERS, usecols=["customer_id", "customer_unique_id", "customer_state", "customer_zip_code_prefix"], dtype="string")
    products = pd.read_csv(source / PRODUCTS, usecols=["product_id"], dtype="string")
    sellers = pd.read_csv(source / SELLERS, usecols=["seller_id"], dtype="string")
    require_unique(customers, ["customer_id"], CUSTOMERS)
    require_unique(products, ["product_id"], PRODUCTS)
    require_unique(sellers, ["seller_id"], SELLERS)

    items = pd.read_csv(source / ITEMS, usecols=["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"])
    payments = pd.read_csv(source / PAYMENTS, usecols=["order_id", "payment_sequential", "payment_value"])
    orphan_items = int((~items["order_id"].isin(all_order_ids)).sum())
    orphan_payments = int((~payments["order_id"].isin(all_order_ids)).sum())
    items = items.loc[items["order_id"].isin(dev_ids)].copy()
    payments = payments.loc[payments["order_id"].isin(dev_ids)].copy()
    require_unique(items, ["order_id", "order_item_id"], ITEMS)
    require_unique(payments, ["order_id", "payment_sequential"], PAYMENTS)

    sellers_missing = ~items["seller_id"].isin(sellers["seller_id"])
    items["total_price_minor"] = money_minor(items["price"], "price")
    items["total_freight_minor"] = money_minor(items["freight_value"], "freight_value")
    payments["payment_total_minor"] = money_minor(payments["payment_value"], "payment_value")
    items_agg = items.groupby("order_id", as_index=False).agg(
        item_count=("order_item_id", "size"), seller_count=("seller_id", "nunique"),
        total_price_minor=("total_price_minor", "sum"), total_freight_minor=("total_freight_minor", "sum"),
    )
    # A missing seller ID invalidates seller_count for that order. The source rows remain in the ledger.
    incomplete_seller_count = items.loc[items["seller_id"].isna(), "order_id"]
    items_agg["seller_count"] = items_agg["seller_count"].astype("Int64").mask(items_agg["order_id"].isin(incomplete_seller_count))
    payments_agg = payments.groupby("order_id", as_index=False)[["payment_total_minor"]].sum()

    orders = orders.merge(customers, on="customer_id", how="left", validate="many_to_one").merge(
        items_agg, on="order_id", how="left", validate="one_to_one",
    )
    ledger = orders[["order_id", "total_price_minor", "total_freight_minor"]].merge(
        payments_agg, on="order_id", how="left", validate="one_to_one",
    )
    source_totals = {name: int(frame[name].sum()) for frame, name in (
        (items, "total_price_minor"), (items, "total_freight_minor"), (payments, "payment_total_minor"),
    )}
    joined_totals = {name: int(ledger[name].sum()) for name in source_totals}
    if len(ledger) != len(dev_ids) or source_totals != joined_totals:
        raise ValueError("Development JOIN did not conserve order count or monetary sums.")

    orders["purchase_month"] = orders[PURCHASE].dt.month.astype("Int8")
    orders["purchase_weekday"] = orders[PURCHASE].dt.day_of_week.astype("Int8")
    orders["item_count"] = orders["item_count"].astype("Int64")
    orders["customer_zip_prefix"] = orders["customer_zip_code_prefix"].where(
        orders["customer_zip_code_prefix"].str.fullmatch(r"[0-9]{1,5}"),
    ).str.zfill(5)
    orders["total_price"] = orders["total_price_minor"] / 100
    orders["total_freight"] = orders["total_freight_minor"] / 100
    estimate = (orders[ESTIMATE] - orders[PURCHASE]).dt.total_seconds() / 86400
    orders["est_days"] = estimate.where(estimate.gt(0))
    features = orders[["order_id", *FEATURE_SOURCES]].sort_values("order_id", ignore_index=True)

    audit = {
        "development_orders": len(orders), "development_item_rows": len(items), "development_payment_rows": len(payments),
        "distinct_development_orders_with_items": len(items_agg), "distinct_development_orders_with_payments": len(payments_agg),
        "development_orders_without_items": int(orders["item_count"].isna().sum()),
        "development_orders_without_payments": int(ledger["payment_total_minor"].isna().sum()),
        "development_orders_without_customer_match": int(orders["customer_unique_id"].isna().sum()),
        "development_item_rows_without_product_match": int((~items["product_id"].isin(products["product_id"])).sum()),
        "development_item_rows_without_seller_match": int(sellers_missing.sum()),
        "source_item_rows_without_order": orphan_items, "source_payment_rows_without_order": orphan_payments,
        "development_source_totals_minor": source_totals, "development_joined_totals_minor": joined_totals,
        "feature_missing_counts": {name: int(features[name].isna().sum()) for name in FEATURE_SOURCES},
        "orders_with_complete_draft_core": int(features[list(CORE_FEATURES)].notna().all(axis=1).sum()),
    }
    return features, audit
