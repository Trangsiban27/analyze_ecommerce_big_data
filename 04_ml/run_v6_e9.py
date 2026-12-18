"""Build the V6 source, repair, join and horizon quality audit."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import platform
import unicodedata
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from audit_v6 import ANSWER, DELIVERY, INVITE, ORDERS, PURCHASE, REVIEWS, development_data, parse_columns
from preflight_v6 import DEVELOPMENT_SPLITS, SOURCE_FILES, development_membership, write_json
from run_v6_retrospective import load_json, test_dates, test_snapshot, validate_hashes
from v6_core_data import CORE_FEATURES, CUSTOMERS, ITEMS, PAYMENTS, PRODUCTS, SELLERS, audit_core_data, require_unique
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import hash_ids, sha_file
from v6_retrospective_metrics import cluster_codes

ROOT = Path(__file__).resolve().parents[1]
REPORTING_GROUPS = (
    "RIGHT_CENSORED", "DELIVERY_TIME_UNKNOWN", "DELIVERED_AFTER_H",
    "MISSING_REVIEW_IN_H", "S_A",
)
BRAZIL_BOUNDS = {"latitude": [-33.75, 5.27], "longitude": [-73.99, -32.39]}


def empty(value):
    return value.isna() | value.astype("string").str.strip().eq("")


def normalize_zip(values):
    text = values.astype("string").str.strip()
    valid = text.str.fullmatch(r"[0-9]{1,5}")
    return text.where(valid).str.zfill(5)


def normalize_city(value):
    if pd.isna(value):
        return None
    decomposed = unicodedata.normalize("NFKD", str(value).strip().lower())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.split()) or None


def source_inventory(source):
    keys = {
        ORDERS: ["order_id"], REVIEWS: ["review_id"], CUSTOMERS: ["customer_id"],
        ITEMS: ["order_id", "order_item_id"], PAYMENTS: ["order_id", "payment_sequential"],
        PRODUCTS: ["product_id"], SELLERS: ["seller_id"],
        "olist_geolocation_dataset.csv": [],
        "product_category_name_translation.csv": ["product_category_name"],
    }
    inventory, missingness = [], []
    for filename in SOURCE_FILES:
        frame = pd.read_csv(source / filename, dtype="string")
        key = keys[filename]
        missing_key_rows = int(frame[key].isna().any(axis=1).sum()) if key else None
        duplicate_key_rows = int(frame.duplicated(key, keep=False).sum()) if key else None
        distinct_key_count = int(frame[key].dropna().drop_duplicates().shape[0]) if key else None
        inventory.append({
            "source_file": filename, "n_rows": len(frame), "n_columns": len(frame.columns),
            "key_columns": "|".join(key) if key else "none",
            "n_distinct_keys": distinct_key_count,
            "n_rows_with_missing_key": missing_key_rows,
            "n_rows_in_duplicate_keys": duplicate_key_rows,
        })
        for column in frame.columns:
            missing = empty(frame[column])
            missingness.append({
                "source_file": filename, "column": column, "n_rows": len(frame),
                "n_missing": int(missing.sum()), "missing_rate": float(missing.mean()),
            })
    return pd.DataFrame(inventory), pd.DataFrame(missingness)


def canonical_review_audit(source, source_order_ids, parsed_orders, cutoff):
    reviews = pd.read_csv(source / REVIEWS,
                          usecols=["order_id", "review_id", "review_score", INVITE, ANSWER],
                          dtype={"order_id": "string", "review_id": "string"})
    reviews = reviews.reset_index(names="source_row")
    orders = parsed_orders[["order_id", PURCHASE]]
    joined = reviews.merge(orders, on="order_id", how="left", validate="many_to_one", indicator=True)
    parse_columns(joined, [INVITE, ANSWER])
    scores = pd.to_numeric(joined["review_score"], errors="coerce")
    score_valid = scores.isin([1, 2, 3, 4, 5])
    answer_valid = joined[ANSWER].notna() & joined[ANSWER].le(cutoff)
    order_matched = joined["_merge"].eq("both")
    after_purchase = joined[PURCHASE].notna() & joined[ANSWER].gt(joined[PURCHASE])
    after_invite = joined[INVITE].isna() | joined[ANSWER].ge(joined[INVITE])
    masks = [
        ("raw_review_rows", pd.Series(True, index=joined.index)),
        ("non_null_order_id", joined["order_id"].notna()),
        ("order_id_matched", order_matched),
        ("answer_timestamp_parseable_and_observed", order_matched & answer_valid),
        ("score_in_1_to_5", order_matched & answer_valid & score_valid),
        ("answer_after_purchase", order_matched & answer_valid & score_valid & after_purchase),
        ("answer_not_before_invite_when_invite_present",
         order_matched & answer_valid & score_valid & after_purchase & after_invite),
    ]
    filters = []
    previous = len(joined)
    for name, mask in masks:
        count = int(mask.sum())
        filters.append({"step": name, "n_rows_remaining": count,
                        "n_removed_at_step": previous - count if name != "raw_review_rows" else 0})
        previous = count
    good = order_matched & answer_valid & score_valid & after_purchase & after_invite
    valid = joined.loc[good].copy()
    valid["review_score"] = scores.loc[valid.index].astype("int8")
    raw_counts = joined.loc[order_matched, "order_id"].value_counts()
    valid_counts = valid["order_id"].value_counts()
    sorted_reviews = valid.sort_values([ANSWER, "review_id", "source_row"],
                                       na_position="last", kind="mergesort")
    first = sorted_reviews.drop_duplicates("order_id")
    last = sorted_reviews.drop_duplicates("order_id", keep="last")
    first_label = first.set_index("order_id")["review_score"].le(2)
    last_label = last.set_index("order_id")["review_score"].le(2).reindex(first_label.index)
    label_changes = int(first_label.ne(last_label).sum())
    shared = (valid.dropna(subset=["review_id"]).groupby("review_id")["order_id"].nunique())
    shared = shared[shared.gt(1)]
    latest_for_r1 = (joined.loc[order_matched]
                     .sort_values([ANSWER, "review_id", "source_row"], ascending=[False, False, True],
                                  na_position="last", kind="mergesort")
                     .drop_duplicates("order_id"))
    shared_latest = (latest_for_r1.dropna(subset=["review_id"])
                     .groupby("review_id")["order_id"].nunique())
    shared_latest = shared_latest[shared_latest.gt(1)]
    canonical = first[["order_id", "review_id", "review_score", ANSWER, INVITE, "source_row"]].copy()
    canonical = canonical.rename(columns={"review_id": "review_id_selected", ANSWER: "label_available_at"})
    canonical["label_main"] = canonical["review_score"].le(2).astype("int8")
    stats = {
        "source_review_rows": len(reviews), "review_rows_with_null_order_id": int(reviews["order_id"].isna().sum()),
        "review_rows_without_order_match": int((~order_matched).sum()),
        "review_rows_with_unparseable_answer": int(joined[ANSWER].isna().sum()),
        "review_rows_with_missing_invite": int(joined[INVITE].isna().sum()),
        "review_rows_with_invalid_score": int((~score_valid).sum()),
        "review_rows_answer_not_after_purchase": int((order_matched & answer_valid & score_valid & ~after_purchase).sum()),
        "review_rows_answer_before_invite": int((order_matched & answer_valid & score_valid & after_purchase & ~after_invite).sum()),
        "valid_review_rows": len(valid), "orders_with_multiple_raw_reviews": int(raw_counts.gt(1).sum()),
        "orders_with_multiple_valid_reviews": int(valid_counts.gt(1).sum()),
        "canonical_order_labels": len(canonical),
        "orders_with_first_last_low_label_change": label_changes,
        "review_ids_shared_by_multiple_orders": len(shared),
        "orders_with_shared_review_ids": int(valid.loc[valid["review_id"].isin(shared.index), "order_id"].nunique()),
        "r1_latest_review_ids_shared_by_multiple_orders": len(shared_latest),
        "r1_latest_orders_with_shared_review_ids": int(
            latest_for_r1.loc[latest_for_r1["review_id"].isin(shared_latest.index), "order_id"].nunique(),
        ),
        "source_orders_without_a_valid_review": len(source_order_ids) - len(canonical),
    }
    return pd.DataFrame(filters), canonical, stats


def money_minor(values, column):
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.isna().any() or (~np.isfinite(numeric)).any() or numeric.lt(0).any():
        raise ValueError(f"{column} contains a null, negative or non-finite value.")
    return np.rint(numeric.to_numpy(dtype=np.float64) * 100).astype(np.int64)


def relation_audit(source, order_ids, source_join_audit):
    items = pd.read_csv(source / ITEMS, usecols=["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"],
                        dtype={"order_id": "string", "product_id": "string", "seller_id": "string"})
    payments = pd.read_csv(source / PAYMENTS,
                           usecols=["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"],
                           dtype={"order_id": "string", "payment_type": "string"})
    customers = pd.read_csv(source / CUSTOMERS, usecols=["customer_id"], dtype="string")
    products = pd.read_csv(source / PRODUCTS, usecols=["product_id"], dtype="string")
    sellers = pd.read_csv(source / SELLERS, usecols=["seller_id"], dtype="string")
    item_counts = items.groupby("order_id", dropna=False).agg(
        n_item_rows=("order_item_id", "size"), n_distinct_item_keys=("order_item_id", "nunique"),
        price_minor=("price", lambda x: money_minor(x, "item.price").sum()),
        freight_minor=("freight_value", lambda x: money_minor(x, "item.freight").sum()),
    )
    payment_counts = payments.groupby("order_id", dropna=False).agg(
        n_payment_rows=("payment_sequential", "size"), n_distinct_payment_keys=("payment_sequential", "nunique"),
        payment_minor=("payment_value", lambda x: money_minor(x, "payment.value").sum()),
    )
    relations = []
    n_orders = len(order_ids)
    for name, child, key in (("order_items", items, "order_id"), ("order_payments", payments, "order_id")):
        child_group = child.groupby(key, dropna=False).size()
        joined_rows = int(child_group.reindex(order_ids).fillna(0).gt(0).sum())
        relations.append({
            "relation": name, "parent_orders": n_orders, "child_rows": len(child),
            "distinct_child_order_keys": int(child[key].nunique()),
            "orphan_child_rows": int((~child[key].isin(order_ids)).sum()),
            "parent_orders_with_child": joined_rows,
            "parent_orders_without_child": n_orders - joined_rows,
            "max_child_rows_per_order": int(child_group.reindex(order_ids).fillna(0).max()),
            "duplicate_child_order_keys": int(child.duplicated([key, "order_item_id" if name == "order_items" else "payment_sequential"], keep=False).sum()),
        })
    item_key_dups = int(items.duplicated(["order_id", "order_item_id"], keep=False).sum())
    payment_key_dups = int(payments.duplicated(["order_id", "payment_sequential"], keep=False).sum())
    if item_key_dups or payment_key_dups:
        raise ValueError("Duplicate child relation keys prevent money-conservation checks.")
    ledger = item_counts.join(payment_counts, how="outer")
    ledger["total_order_minor"] = ledger["price_minor"].fillna(0) + ledger["freight_minor"].fillna(0)
    ledger["difference_minor"] = ledger["payment_minor"].fillna(0) - ledger["total_order_minor"]
    abs_diff = ledger["difference_minor"].abs()
    denominator = ledger["total_order_minor"].where(ledger["total_order_minor"].gt(0))
    relative = abs_diff.div(denominator)
    relative = relative.mask(denominator.isna() | denominator.eq(0),
                             np.where(ledger["payment_minor"].fillna(0).gt(0), 1.0, 0.0))
    mismatch = ledger["n_item_rows"].gt(0) & ledger["n_payment_rows"].gt(0) & abs_diff.gt(100) & relative.gt(.01)
    payment_anomaly = payments.assign(
        anomaly=payments["payment_type"].str.strip().str.lower().eq("not_defined") |
        pd.to_numeric(payments["payment_value"], errors="coerce").eq(0),
    ).groupby("order_id")["anomaly"].any()
    mismatch_table = pd.DataFrame([{
        "n_orders_with_items_and_payments": int((ledger["n_item_rows"].gt(0) & ledger["n_payment_rows"].gt(0)).sum()),
        "n_payment_mismatch_abs_over_1_brl_and_relative_over_1pct": int(mismatch.sum()),
        "n_orders_with_payment_anomaly_not_defined_or_zero": int(payment_anomaly.sum()),
        "r1_payment_mismatch_counted_using_minor_units": True,
    }])
    if int(items["price"].isna().sum()) or int(items["freight_value"].isna().sum()) or int(payments["payment_value"].isna().sum()):
        raise ValueError("Raw money fields contain missing values; inspect before exact conservation.")
    orders_by_id = pd.Index(order_ids, name="order_id")
    order_items = item_counts.reindex(orders_by_id)
    order_payments = payment_counts.reindex(orders_by_id)
    left_join = pd.DataFrame(index=orders_by_id).join(order_items, how="left").join(order_payments, how="left")
    if len(left_join) != n_orders or not left_join.index.is_unique:
        raise ValueError("Order-level left joins changed order cardinality.")
    check = {
        "n_source_orders": n_orders,
        "n_item_source_rows": len(items), "n_item_aggregated_order_rows": len(item_counts),
        "n_payment_source_rows": len(payments), "n_payment_aggregated_order_rows": len(payment_counts),
        "item_order_composite_key_duplicate_rows": item_key_dups,
        "payment_order_sequential_duplicate_rows": payment_key_dups,
        "order_item_seller_ids_without_source_match": int((items["seller_id"].notna() & ~items["seller_id"].isin(sellers["seller_id"])).sum()),
        "order_item_product_ids_without_source_match": int((items["product_id"].notna() & ~items["product_id"].isin(products["product_id"])).sum()),
        "source_orders_without_items": int(order_items["n_item_rows"].isna().sum()),
        "source_orders_without_payments": int(order_payments["n_payment_rows"].isna().sum()),
        "customer_id_source_duplicate_rows": int(customers["customer_id"].duplicated(keep=False).sum()),
        "source_join_money_totals_minor": source_join_audit["development_source_totals_minor"],
        "order_join_money_totals_minor": source_join_audit["development_joined_totals_minor"],
        "order_join_preserves_total_orders": len(left_join) == n_orders,
        "money_totals_exactly_conserved": source_join_audit["development_source_totals_minor"] == source_join_audit["development_joined_totals_minor"],
    }
    if not check["money_totals_exactly_conserved"]:
        raise ValueError("Source and order-level amount sums differ.")
    return pd.DataFrame(relations), mismatch_table, check


def _zip_coordinate_profiles(frame):
    """Match repair.py's coordinate-wise median/MAD summary for each ZIP."""
    columns = [
        "coordinate_count", "latitude_median", "longitude_median", "latitude_mad",
        "longitude_mad", "latitude_robust_sigma", "longitude_robust_sigma",
        "robust_outlier_count", "robust_outlier_fraction",
    ]
    if frame.empty:
        return pd.DataFrame(columns=columns).rename_axis("zip_normalized")
    profiles = frame.groupby("zip_normalized", sort=True).agg(
        coordinate_count=("latitude", "size"),
        latitude_median=("latitude", "median"),
        longitude_median=("longitude", "median"),
    )
    deviations = frame.join(profiles[["latitude_median", "longitude_median"]], on="zip_normalized")
    deviations["_latitude_abs_deviation"] = (
        deviations["latitude"] - deviations["latitude_median"]
    ).abs()
    deviations["_longitude_abs_deviation"] = (
        deviations["longitude"] - deviations["longitude_median"]
    ).abs()
    dispersions = deviations.groupby("zip_normalized", sort=True).agg(
        latitude_mad=("_latitude_abs_deviation", "median"),
        longitude_mad=("_longitude_abs_deviation", "median"),
    )
    deviations = deviations.join(dispersions, on="zip_normalized")
    latitude_outlier = np.where(
        deviations["latitude_mad"].eq(0),
        deviations["_latitude_abs_deviation"].gt(0),
        deviations["_latitude_abs_deviation"].gt(3.5 * 1.4826 * deviations["latitude_mad"]),
    )
    longitude_outlier = np.where(
        deviations["longitude_mad"].eq(0),
        deviations["_longitude_abs_deviation"].gt(0),
        deviations["_longitude_abs_deviation"].gt(3.5 * 1.4826 * deviations["longitude_mad"]),
    )
    deviations["_coordinate_outlier"] = latitude_outlier | longitude_outlier
    outliers = deviations.groupby("zip_normalized", sort=True)["_coordinate_outlier"].agg(
        robust_outlier_count="sum",
    )
    profiles = profiles.join(dispersions).join(outliers)
    profiles["latitude_robust_sigma"] = profiles["latitude_mad"] * 1.4826
    profiles["longitude_robust_sigma"] = profiles["longitude_mad"] * 1.4826
    profiles["robust_outlier_fraction"] = (
        profiles["robust_outlier_count"] / profiles["coordinate_count"]
    )
    profiles["robust_outlier_count"] = profiles["robust_outlier_count"].astype("int64")
    return profiles


def geography_audit(source, customers, all_orders, test_labeled):
    geo = pd.read_csv(source / "olist_geolocation_dataset.csv", dtype="string")
    geo["zip_normalized"] = normalize_zip(geo["geolocation_zip_code_prefix"])
    geo["latitude"] = pd.to_numeric(geo["geolocation_lat"], errors="coerce")
    geo["longitude"] = pd.to_numeric(geo["geolocation_lng"], errors="coerce")
    geo["state_normalized"] = geo["geolocation_state"].astype("string").str.strip()
    geo["city_normalized"] = geo["geolocation_city"].map(normalize_city)
    duplicate_key = ["zip_normalized", "latitude", "longitude", "geolocation_city", "state_normalized"]
    exact_dup_mask = geo.duplicated(duplicate_key, keep="first")
    geo_unique = geo.loc[~exact_dup_mask].copy()
    lat_min, lat_max = BRAZIL_BOUNDS["latitude"]
    lng_min, lng_max = BRAZIL_BOUNDS["longitude"]
    raw_coords_present = geo["latitude"].notna() & geo["longitude"].notna()
    raw_in_bounds = (raw_coords_present & geo["latitude"].between(lat_min, lat_max) &
                     geo["longitude"].between(lng_min, lng_max))
    coords_present = geo_unique["latitude"].notna() & geo_unique["longitude"].notna()
    in_bounds = (coords_present & geo_unique["latitude"].between(lat_min, lat_max) &
                 geo_unique["longitude"].between(lng_min, lng_max))
    bounded = geo_unique.loc[in_bounds & geo_unique["zip_normalized"].notna()].copy()
    raw_bounded = geo.loc[raw_in_bounds & geo["zip_normalized"].notna()].copy()
    centroids = _zip_coordinate_profiles(bounded)
    raw_profiles = _zip_coordinate_profiles(raw_bounded)
    sensitivity = centroids.join(raw_profiles.add_suffix("_raw"), how="left")
    sensitivity["dedup_sensitivity_latitude_degrees"] = (
        sensitivity["latitude_median"] - sensitivity["latitude_median_raw"]
    )
    sensitivity["dedup_sensitivity_longitude_degrees"] = (
        sensitivity["longitude_median"] - sensitivity["longitude_median_raw"]
    )
    lat1 = np.radians(sensitivity["latitude_median"].to_numpy(dtype=float))
    lat2 = np.radians(sensitivity["latitude_median_raw"].to_numpy(dtype=float))
    dlat = lat1 - lat2
    dlon = np.radians(sensitivity["dedup_sensitivity_longitude_degrees"].to_numpy(dtype=float))
    haversine_a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    sensitivity["dedup_sensitivity_km"] = 2 * 6371.0088 * np.arcsin(
        np.sqrt(np.clip(haversine_a, 0.0, 1.0))
    )
    sensitivity.index.name = "zip_normalized"
    zip_sensitivity = sensitivity.reset_index()[[
        "zip_normalized", "coordinate_count", "coordinate_count_raw", "latitude_median",
        "longitude_median", "latitude_median_raw", "longitude_median_raw",
        "latitude_mad", "longitude_mad", "latitude_robust_sigma", "longitude_robust_sigma",
        "robust_outlier_count", "robust_outlier_fraction", "dedup_sensitivity_latitude_degrees",
        "dedup_sensitivity_longitude_degrees", "dedup_sensitivity_km",
    ]]
    customer_zip = customers.set_index("customer_id")["customer_zip_code_prefix"]
    customer_zip = normalize_zip(customer_zip)
    known_zips = set(centroids.index.astype(str))
    customer_ids_to_zip = customers.set_index("customer_id")["customer_zip_code_prefix"]
    order_customer = pd.read_csv(source / ORDERS, usecols=["order_id", "customer_id"], dtype="string")
    order_customer["zip_normalized"] = order_customer["customer_id"].map(customer_ids_to_zip)
    order_customer["zip_normalized"] = normalize_zip(order_customer["zip_normalized"])
    order_customer["has_valid_coordinates"] = order_customer["zip_normalized"].isin(known_zips)
    unmatched_distinct = set(customer_zip.dropna().astype(str)) - known_zips
    test_orders = order_customer[order_customer["order_id"].isin(test_labeled)]
    summary = {
        "source_geolocation_rows": len(geo), "exact_duplicate_rows_removed_by_r1_11": int(exact_dup_mask.sum()),
        "rows_without_parseable_coordinates": int((~raw_coords_present).sum()),
        "out_of_brazil_bounds_after_exact_dedup_r1_12": int((coords_present & ~in_bounds).sum()),
        "brazil_bounds": BRAZIL_BOUNDS,
        "valid_in_bounds_coordinate_rows": int(in_bounds.sum()),
        "rows_with_zip_changed_by_normalization": int(geo["geolocation_zip_code_prefix"].astype("string").str.strip().fillna("<missing>").ne(
            geo["zip_normalized"].fillna("<missing>")).sum()),
        "clean_zip_centroid_count_r1_13": len(centroids),
        "coordinatewise_median_used": True,
        "mad_outlier_threshold_multiplier": 3.5,
        "robust_outlier_count": int(centroids["robust_outlier_count"].sum()),
        "robust_outlier_fraction": float(
            centroids["robust_outlier_count"].sum() / centroids["coordinate_count"].sum()
        ) if int(centroids["coordinate_count"].sum()) else 0.0,
        "zip_profiles_with_nonzero_dedup_sensitivity": int(
            zip_sensitivity["dedup_sensitivity_km"].gt(0).sum()
        ),
        "max_dedup_sensitivity_km": float(zip_sensitivity["dedup_sensitivity_km"].max()) if len(zip_sensitivity) else 0.0,
        "median_dedup_sensitivity_km": float(zip_sensitivity["dedup_sensitivity_km"].median()) if len(zip_sensitivity) else 0.0,
        "customer_rows": len(customers), "customer_rows_with_missing_zip": int(customer_zip.isna().sum()),
        "customer_distinct_zip_count": int(customer_zip.nunique(dropna=True)),
        "customer_distinct_zips_without_clean_geolocation": len(unmatched_distinct),
        "orders_with_customer_zip": int(order_customer["zip_normalized"].notna().sum()),
        "orders_with_clean_coordinate_match": int(order_customer["has_valid_coordinates"].sum()),
        "orders_with_clean_coordinate_match_rate": float(order_customer["has_valid_coordinates"].mean()),
        "test_sa_orders_with_clean_coordinate_match": int(test_orders["has_valid_coordinates"].sum()),
        "test_sa_n": len(test_orders),
        "test_sa_clean_coordinate_match_rate": float(test_orders["has_valid_coordinates"].mean()),
        "customer_zip_distinct_n_unmatched": len(unmatched_distinct),
        "geo_city_values_changed_by_r1_14": int(geo["geolocation_city"].fillna("<missing>").ne(
            geo["city_normalized"].fillna("<missing>")).sum()),
    }
    zip_match = pd.DataFrame([{
        "population": population, "n_orders": len(frame),
        "n_customer_zip_missing": int(frame["zip_normalized"].isna().sum()),
        "n_orders_without_clean_geolocation": int((~frame["has_valid_coordinates"]).sum()),
        "n_orders_with_clean_geolocation": int(frame["has_valid_coordinates"].sum()),
        "match_rate_of_population": float(frame["has_valid_coordinates"].mean()),
    } for population, frame in (("all_source_orders", order_customer), ("test_S_A", test_orders))])
    return summary, zip_match, zip_sensitivity


def repair_rules(source, orders, review_stats, join_stats, payment_summary, geo_summary, missingness):
    rules = []
    v6_crosswalk = {
        "R1.1": "V6 R1.1",
        "R1.2": "V6 R1.2",
        "R1.3": "V6 R1.2",
        "R1.4": "V6 R1.2",
        "R1.5": "V6 R1.3",
        "R1.6": "V6 R1.4",
        "R1.7": "V6 R1.5",
        "R1.8": "SUPPLEMENTARY_PAYMENT_QA",
        "R1.9": "V6 R1.6",
        "R1.10": "V6 R1.12",
        "R1.11": "V6 R1.9",
        "R1.12": "V6 R1.8",
        "R1.13": "V6 R1.9_CENTROID_CONSTRUCTION",
        "R1.14": "V6 R1.12",
        "V6_R1.7_ZIP": "V6 R1.7",
    }
    policy_status = {
        "R1.5": "METHOD_DIVERGENCE",
        "R1.11": "IMPLEMENTED_WITH_RAW_VS_DEDUP_SENSITIVITY",
        "R1.13": "IMPLEMENTED_MEDIAN_MAD",
    }
    def add(rule, source_name, action, affected, denominator, note):
        rules.append({"implementation_rule": rule, "v6_spec_rule": v6_crosswalk[rule],
                      "policy_status": policy_status.get(rule, "MAPPED"),
                      "source_table": source_name, "action": action,
                      "n_affected": int(affected), "n_denominator": int(denominator),
                      "affected_rate": float(affected / denominator) if denominator else None,
                      "execution_status": "AUDITED_FROM_SOURCE_CSV", "note": note})

    n_orders = len(orders)
    add("R1.1", "orders", "drop delivered rows without delivery timestamp",
        (orders["order_status"].str.strip().str.lower().eq("delivered") & orders[DELIVERY].isna()).sum(), n_orders,
        "Source rule hit count. The audit does not apply the destructive drop.")
    add("R1.2", "orders", "drop delivery timestamp before purchase",
        (orders[DELIVERY].notna() & orders[PURCHASE].notna() & orders[DELIVERY].lt(orders[PURCHASE])).sum(), n_orders,
        "Source rule hit count. V6 membership handles delivery evidence independently.")
    add("R1.3", "orders", "nullify approval before purchase and flag",
        (orders["order_approved_at"].notna() & orders[PURCHASE].notna() & orders["order_approved_at"].lt(orders[PURCHASE])).sum(), n_orders,
        "Prospective R1 hit count. Raw timestamps remain unchanged.")
    add("R1.4", "orders", "nullify carrier handoff before approval and flag",
        (orders["order_delivered_carrier_date"].notna() & orders["order_approved_at"].notna() &
         orders["order_delivered_carrier_date"].lt(orders["order_approved_at"])).sum(), n_orders,
        "Prospective R1 hit count. Raw timestamps remain unchanged.")
    add("R1.5", "reviews", "keep latest review in clean-order array",
        review_stats["orders_with_multiple_raw_reviews"], n_orders,
        f"V6 canonical labels use first valid review; this repair action retains latest. First versus latest changed {review_stats['orders_with_first_last_low_label_change']} low-rating labels.")
    add("R1.6", "reviews", "flag review_id shared across orders",
        review_stats["r1_latest_orders_with_shared_review_ids"], n_orders,
        "Counts the review_id retained by the R1 latest-review rule. V6 label dependence is also profiled separately.")
    add("R1.7", "orders/payments/items", "flag payment total mismatch",
        payment_summary.iloc[0]["n_payment_mismatch_abs_over_1_brl_and_relative_over_1pct"], n_orders,
        "Both absolute difference > 1 BRL and relative difference > 1% are required.")
    add("R1.8", "payments", "flag not_defined type or zero payment value",
        payment_summary.iloc[0]["n_orders_with_payment_anomaly_not_defined_or_zero"], n_orders,
        "An order is affected if any payment row meets either condition.")
    products = pd.read_csv(source / PRODUCTS, dtype="string")
    missing_category = empty(products["product_category_name"])
    add("R1.9", "products", "fill missing category with unknown", missing_category.sum(), len(products),
        "Category translation does not infer values from reviews.")
    translations = pd.read_csv(source / "product_category_name_translation.csv", dtype="string")
    mapping = dict(zip(translations["product_category_name"], translations["product_category_name_english"], strict=True))
    overrides = {"pc_gamer": "pc_gamer", "portateis_cozinha_e_preparadores_de_alimentos": "kitchen_portables_and_food_preparers"}
    english = products["product_category_name"].map(mapping)
    expected = products["product_category_name"].map(overrides)
    r1_10 = expected.notna() & (english.isna() | english.ne(expected)) & ~missing_category
    add("R1.10", "products/translations", "apply fixed English category override", r1_10.sum(), len(products),
        "Counts rows using the two fixed override mappings in repair.py.")
    add("R1.11", "geolocation", "deduplicate exact zip/coordinate/city/state rows",
        geo_summary["exact_duplicate_rows_removed_by_r1_11"], geo_summary["source_geolocation_rows"],
        "Exact deduplication is measured as one profile; a parallel raw profile is retained to quantify its effect on the ZIP coordinate median.")
    add("R1.12", "geolocation", "drop out-of-bounds coordinates after deduplication",
        geo_summary["out_of_brazil_bounds_after_exact_dedup_r1_12"], geo_summary["source_geolocation_rows"],
        "Missing coordinates are counted separately.")
    add("R1.13", "geolocation", "aggregate valid coordinates to ZIP medians and MAD dispersion",
        geo_summary["clean_zip_centroid_count_r1_13"], geo_summary["valid_in_bounds_coordinate_rows"],
        "The active repair uses coordinate-wise medians, 3.5 × 1.4826 × MAD outlier summaries, and stores raw-vs-deduplicated centroid sensitivity. Affected counts output ZIP profiles; source denominator is valid in-bounds coordinate rows.")
    seller = pd.read_csv(source / SELLERS, dtype="string")
    seller_changed = seller["seller_city"].fillna("<missing>").ne(seller["seller_city"].map(normalize_city).fillna("<missing>"))
    customer = pd.read_csv(source / CUSTOMERS, dtype="string")
    customer_changed = customer["customer_city"].fillna("<missing>").ne(customer["customer_city"].map(normalize_city).fillna("<missing>"))
    add("R1.14", "customers/sellers/geolocation", "normalize city strings",
        seller_changed.sum() + customer_changed.sum() + geo_summary["geo_city_values_changed_by_r1_14"],
        len(seller) + len(customer) + geo_summary["source_geolocation_rows"],
        "Combined normalization counts across customer, seller and geolocation rows.")
    for name, rows, col in (("customers", customer, "customer_zip_code_prefix"),
                             ("sellers", seller, "seller_zip_code_prefix")):
        normalized = normalize_zip(rows[col])
        changed = rows[col].fillna("<missing>").ne(normalized.fillna("<missing>"))
        add("V6_R1.7_ZIP", name, "normalize ZIP prefix as five-character string", changed.sum(), len(rows),
            "V6 design rule for preserving a lost leading zero; separate from implementation R1.7 payment flag.")
    return pd.DataFrame(rules)


def coverage_tables(source, g0, protocol, e1_dir):
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    horizon = protocol["H_primary_days"]
    boundaries = list(map(pd.Timestamp, protocol["boundaries_b0_to_b4"]))
    max_dev = boundaries[3]
    development, canonical_stats = development_data(source, max_dev)
    saved = pd.read_parquet(g0 / "development_membership.parquet")
    saved = saved.loc[saved["horizon_days"].eq(horizon)]
    rows, labels = [], []
    memberships = {}
    for i, split in enumerate(DEVELOPMENT_SPLITS):
        begin, cutoff = boundaries[i], boundaries[i + 1]
        cohort = development.loc[development[PURCHASE].ge(begin) & development[PURCHASE].lt(cutoff)]
        member = development_membership(cohort, split, cutoff, horizon)
        expected = saved.loc[saved["split"].eq(split)]
        compare_membership(member, expected, split)
        memberships[split] = member
        rows.append(coverage_row(split, member, cutoff.isoformat()))
        labels.extend(label_rows(split, cohort, member))

    order_ids, candidate, mature_ids = test_dates(source, protocol)
    e1_membership = pd.read_parquet(e1_dir / "test_membership.parquet")
    for scenario, end in protocol["scenarios"].items():
        cutoff = pd.Timestamp(end)
        scenario_mature = candidate.loc[(candidate[PURCHASE] + pd.Timedelta(days=horizon)).le(cutoff), "order_id"]
        snapshot = test_snapshot(candidate, scenario_mature, source, cutoff)
        member = development_membership(snapshot, "test", cutoff, horizon)
        expected = e1_membership.loc[e1_membership["scenario"].eq(scenario)]
        compare_membership(member, expected, f"test/{scenario}")
        key = f"test_{scenario}"
        memberships[key] = member
        rows.append(coverage_row(key, member, cutoff.isoformat()))
        labels.extend(label_rows(key, snapshot, member))
    return pd.DataFrame(rows), pd.DataFrame(labels), memberships, canonical_stats, g0_manifest, candidate


def compare_membership(current, expected, key):
    columns = ["order_id", "disposition", "matured", "eligible_b", "label_main"]
    left = current[columns].sort_values("order_id").reset_index(drop=True)
    right = expected[columns].sort_values("order_id").reset_index(drop=True)
    pd.testing.assert_frame_equal(left, right, check_dtype=False, check_exact=True,
                                 obj=f"E9 vs sealed membership for {key}")


def coverage_row(name, member, observation_end):
    counts = member["disposition"].value_counts()
    summary = {
        "split_or_scenario": name, "H_days": int(member["horizon_days"].iloc[0]),
        "t_eval": observation_end, "n_all": len(member), "n_matured": int(member["matured"].sum()),
        "n_labeled_S_A": int(member["disposition"].eq("S_A").sum()),
        "n_positive_low": int(member["label_main"].eq(1).sum()),
        "n_negative_non_low": int(member["label_main"].eq(0).sum()),
        "n_S_B": int(member["eligible_b"].sum()), "n_right_censored": int(counts.get("RIGHT_CENSORED", 0)),
        "n_delivery_time_unknown": int(counts.get("DELIVERY_UNOBSERVED_AT_EVAL", 0)),
        "n_delivered_after_H": int(counts.get("DELIVERED_AFTER_H", 0)),
        "n_not_delivered_in_H_with_delivery_after_H_evidence": int(counts.get("DELIVERED_AFTER_H", 0)),
        "n_known_delivered_in_H": int(counts.get("S_A", 0) + counts.get("MISSING_REVIEW_IN_H", 0)),
        "n_missing_review_in_H": int(counts.get("MISSING_REVIEW_IN_H", 0)),
        "partition_sum_matches_all": int(counts.sum()) == len(member),
        "labeled_only_in_S_A": bool(member["label_main"].notna().eq(member["disposition"].eq("S_A")).all()),
    }
    return summary


def label_rows(name, cohort, member):
    row_map = cohort.set_index("order_id")["review_score"]
    stars = member["order_id"].map(row_map).where(member["disposition"].eq("S_A"))
    result = []
    coverage = coverage_row(name, member, member["t_eval"].iloc[0].isoformat())
    for score in range(1, 6):
        result.append({"split_or_scenario": name, "review_score": score,
                       "n_all": coverage["n_all"], "n_matured": coverage["n_matured"],
                       "n_S_A": coverage["n_labeled_S_A"],
                       "n_orders_with_score": int(stars.eq(score).sum()),
                       "n_low_in_S_A": int((stars.eq(score) & member["label_main"].eq(1)).sum())})
    return result


def feature_missingness(features, memberships, boundaries, candidate):
    rows = []
    split_windows = {}
    for index, split in enumerate(DEVELOPMENT_SPLITS):
        start, end = boundaries[index], boundaries[index + 1]
        ids = set(features.loc[features["order_id"].isin(memberships[split]["order_id"]), "order_id"])
        split_windows[split] = ids
    split_windows["test_primary"] = set(candidate["order_id"])
    for split, ids in split_windows.items():
        frame = features.loc[features["order_id"].isin(ids)]
        member = memberships["test_primary"] if split == "test_primary" else memberships[split]
        sa_ids = set(member.loc[member["disposition"].eq("S_A"), "order_id"])
        for feature in ("purchase_month", "purchase_weekday", "customer_state", "customer_zip_prefix",
                        "item_count", "seller_count", "total_price", "total_freight"):
            sa = frame.loc[frame["order_id"].isin(sa_ids), feature]
            rows.append({"split_or_scenario": split, "feature": feature, "n_all": len(frame),
                         "n_missing_all": int(frame[feature].isna().sum()),
                         "missing_rate_all": float(frame[feature].isna().mean()) if len(frame) else None,
                         "n_S_A": len(sa), "n_missing_S_A": int(sa.isna().sum()),
                         "missing_rate_S_A": float(sa.isna().mean()) if len(sa) else None})
    return pd.DataFrame(rows)


def json_safe(data):
    return json.loads(json.dumps(data, default=lambda value: value.item() if isinstance(value, np.generic) else str(value)))


def verify_current_repair_generation(r1_audit_dir, active_generation_dir):
    r1_audit_path = r1_audit_dir / "audit.json"
    active_audit_path = active_generation_dir / "audit.json"
    r1 = load_json(r1_audit_path)
    active = load_json(active_audit_path)
    pointer = active.get("active_registry", {})
    source_lineage = r1.get("source_lineage", {})
    counts = r1.get("counts", {})
    checks = {
        "full_snapshot_r1_audit_passes": r1.get("status") == "PASS" and all(r1.get("checks", {}).values()),
        "active_generation_audit_passes": (
            active.get("status") == "PASS_CURRENT_GENERATION"
            and all(active.get("checks", {}).values())
        ),
        "active_code_hash_matches_workspace": (
            pointer.get("repair_code_sha256")
            == r1.get("repair_code_sha256")
            == sha_file(ROOT / "02_spark/repair.py")
        ),
        "active_repair_run_matches_transform": (
            pointer.get("repair_run_id") == source_lineage.get("repair_run_id")
        ),
        "active_source_lineage_matches_transform": all(
            source_lineage.get(source_key) == pointer.get(pointer_key)
            for source_key, pointer_key in (
                ("source_run_id", "run_id"),
                ("source_data_version", "data_version"),
                ("source_manifest_sha256", "source_manifest_sha256"),
            )
        ),
        "active_counts_match_transform": all(
            active.get("active_clean_counts", {}).get(collection) == counts.get(transform_key)
            for collection, transform_key in (
                ("clean_orders", "clean_orders"),
                ("clean_products", "clean_products"),
                ("clean_sellers", "clean_sellers"),
                ("clean_geo_zip", "clean_geo_zip"),
                ("clean_geo_city", "clean_geo_city"),
                ("repair_log", "repair_log_entries"),
            )
        ),
    }
    if not all(checks.values()):
        raise ValueError(f"Current approved repair generation does not match E9 inputs: {checks!r}")
    return {
        "status": "PASS_CURRENT_GENERATION",
        "checks": checks,
        "source_run_id": pointer.get("run_id"),
        "source_data_version": pointer.get("data_version"),
        "source_manifest_sha256": pointer.get("source_manifest_sha256"),
        "repair_run_id": pointer.get("repair_run_id"),
        "repair_code_sha256": pointer.get("repair_code_sha256"),
        "active_clean_counts": active.get("active_clean_counts"),
        "r1_audit_dir": str(r1_audit_dir.relative_to(ROOT)),
        "r1_audit_sha256": sha_file(r1_audit_path),
        "active_generation_audit_dir": str(active_generation_dir.relative_to(ROOT)),
        "active_generation_audit_sha256": sha_file(active_audit_path),
    }


def report_text(report, inventory, coverage, join, geo, payment):
    source_order = inventory.loc[inventory["source_file"].eq(ORDERS)].iloc[0]
    source_reviews = inventory.loc[inventory["source_file"].eq(REVIEWS)].iloc[0]
    primary = coverage.loc[coverage["split_or_scenario"].eq("test_primary")].iloc[0]
    payment = payment.iloc[0]
    rows = [
        "| Cohort | Tất cả | Đủ H | `S_A` có nhãn | Dương 1–2 sao | `S_B` | Giao trong H | Không giao trong H, có bằng chứng | Không rõ giờ giao |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, row in coverage.iterrows():
        rows.append(f"| {row.split_or_scenario} | {int(row.n_all):,} | {int(row.n_matured):,} | {int(row.n_labeled_S_A):,} | {int(row.n_positive_low):,} | {int(row.n_S_B):,} | {int(row.n_known_delivered_in_H):,} | {int(row.n_not_delivered_in_H_with_delivery_after_H_evidence):,} | {int(row.n_delivery_time_unknown):,} |")
    missing = report["review_audit"]
    return f"""# E9 V6 · Audit nguồn, repair, JOIN và H60

E9 dùng đúng hash nguồn trong protocol E1, H = {report['H_primary_days']} ngày và hai mốc quan sát đã khóa. Mỗi mã đơn có một phân hoạch duy nhất ở từng cohort. Nhãn và membership tính lại từ CSV phải khớp artifact G0/E1 theo từng `order_id`. Active R1 run `{report['active_repair_generation']['repair_run_id']}` và code hash `{report['active_repair_generation']['repair_code_sha256']}` khớp full-snapshot/active-generation audits. Test vẫn là đánh giá hồi cứu, `partially_exposed`; giao thức chính thức còn `draft`. [Manifest E9](e9_manifest.json)

## Nguồn và nhãn canonical

Orders có {int(source_order.n_rows):,} dòng và {int(source_order.n_distinct_keys):,} mã đơn duy nhất. Reviews có {int(source_reviews.n_rows):,} dòng nguồn. Có {missing['orders_with_multiple_raw_reviews']:,} đơn với nhiều review gốc; {missing['orders_with_multiple_valid_reviews']:,} đơn có nhiều phản hồi hợp lệ sau lọc. Quy tắc nhãn chọn phản hồi hợp lệ đầu tiên. So với review cuối, lớp low rating đổi ở {missing['orders_with_first_last_low_label_change']:,} đơn. Có {missing['review_ids_shared_by_multiple_orders']:,} `review_id` xuất hiện trên nhiều đơn. [Các bước lọc review](review_pipeline.csv) · [Missingness theo trường nguồn](source_missingness.csv)

## Coverage và nhãn theo H

{chr(10).join(rows)}

Ở test chính, membership khớp E1 trên {int(primary.n_all):,} đơn. Trong đó {int(primary.n_matured):,} đơn đủ H và {int(primary.n_labeled_S_A):,} đơn có nhãn canonical `S_A`. Nhóm thiếu thời điểm giao có {int(primary.n_delivery_time_unknown):,} đơn. Các trường hợp giao sau H, thiếu review đúng H và chưa đủ theo dõi được báo riêng trong bảng cohort. [Coverage và lý do phân hoạch](split_coverage.csv) · [Phân phối điểm sao](label_distribution.csv)

## JOIN, số tiền và cờ thanh toán

Left JOIN order-level items, payments và features giữ nguyên {join['n_source_orders']:,} dòng đơn. Khóa tổng hợp items/payments là duy nhất theo mã đơn và khóa con, tổng giá, phí ship và thanh toán giữ nguyên khi chuyển sang ledger cents BRL. Có {payment['n_payment_mismatch_abs_over_1_brl_and_relative_over_1pct']:,} đơn thỏa đồng thời chênh payment lớn hơn 1 BRL và 1% tương đối. Có {payment['n_orders_with_payment_anomaly_not_defined_or_zero']:,} đơn có một payment `not_defined` hoặc bằng 0. Những cờ này được ghi audit, không sửa số tiền nguồn. [Cardinality và conservation](join_cardinality.csv) · [Payment audit](payment_mismatch.csv)

## ZIP và tọa độ

Sau loại tọa độ ngoài bounding box Brazil, implementation tạo {geo['clean_zip_centroid_count_r1_13']:,} ZIP centroid bằng median riêng cho vĩ độ/kinh độ. MAD × 1,4826 và ngưỡng 3,5 được dùng để tóm tắt độ phân tán/ngoại lai; {geo['robust_outlier_count']:,} coordinate rows được đánh dấu. So profile có/không exact-dedup, {geo['zip_profiles_with_nonzero_dedup_sensitivity']:,} ZIP có centroid dịch chuyển; độ dịch chuyển lớn nhất là {geo['max_dedup_sensitivity_km']:.3f} km. Có {geo['customer_distinct_zips_without_clean_geolocation']:,} ZIP khách hàng không khớp centroid sạch. Tọa độ ZIP khớp trên {geo['orders_with_clean_coordinate_match_rate']:.2%} đơn nguồn và {geo['test_sa_clean_coordinate_match_rate']:.2%} đơn test `S_A`. Đây là phương pháp hiện hành theo V6 R1.9, được tái lập trên CSV và đối chiếu với full-snapshot R1/active-generation audits. [Coverage ZIP](zip_geography.csv) · [Sensitivity theo ZIP](zip_centroid_sensitivity.csv) · [Chi tiết địa lý](geography.json)

## Phạm vi và đối chiếu repair log

`repair_log.csv` đếm số hàng thỏa điều kiện R1 trên snapshot CSV; trạng thái này không tự xác nhận lần chạy MongoDB/Spark. Bằng chứng generation thực tế nằm trong full-snapshot và active-generation audits. Cột `v6_spec_rule` đối chiếu mã trong `02_spark/repair.py` với mã ở V6 §2.6 vì hai bộ số hiệu khác nhau; `policy_status` ghi divergence còn lại và cách đáp ứng R1.9. Cụ thể, code R1.5 giữ review cuối trong clean-order array trong khi nhãn canonical V6 dùng review hợp lệ đầu tiên; labels/splits vì vậy dựa trên bảng nhãn chuẩn riêng. R1.11/R1.13 hiện tạo median/MAD và sensitivity profile có/không exact-dedup. `V6_R1.7_ZIP` là audit riêng cho chuẩn hóa ZIP; code R1.7 là cờ payment mismatch. R1.13 đếm số ZIP centroid output; R1.14 đếm số tên thành phố được chuẩn hóa ở customer, seller và geolocation. [Repair rule hits](repair_log.csv) · [Kiểm tra, version và khác biệt chính sách](data_quality_report.json)
"""


def run(source, g0, g1, retrospective, e2_dir, e8_dir, output, protocol_sha,
        r1_audit_dir, active_generation_dir):
    (source, g0, g1, retrospective, e2_dir, e8_dir, output,
     r1_audit_dir, active_generation_dir) = tuple(
        argument if argument.is_absolute() else ROOT / argument
        for argument in (source, g0, g1, retrospective, e2_dir, e8_dir, output,
                         r1_audit_dir, active_generation_dir)
    )
    if output.exists():
        raise FileExistsError(f"An E9 audit already exists: {output}")
    active_repair_generation = verify_current_repair_generation(r1_audit_dir, active_generation_dir)
    lock_path = retrospective / "evaluation_protocol.json"
    validate_hashes(retrospective, {lock_path.name: protocol_sha})
    protocol = load_json(lock_path)
    e1_dir = retrospective / "results"
    e1_run = load_json(e1_dir / "retrospective_run.json")
    e2_manifest = load_json(e2_dir / "e2_manifest.json")
    e8_manifest = load_json(e8_dir / "e8_manifest.json")
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    g1_manifest = load_json(g1 / "development_run.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    if (e1_run["evaluation_protocol_sha256"] != protocol_sha or
            e2_manifest["evaluation_protocol_sha256"] != protocol_sha or
            e8_manifest["evaluation_protocol_sha256"] != protocol_sha):
        raise ValueError("E1, E2 or E8 artifacts differ from the requested E1 protocol.")
    source_lineage = validate_source_lineage(g0_manifest.get("source_lineage"), "G0")
    for value, role in (
        (protocol.get("source_lineage"), "E1 protocol"),
        (e1_run.get("source_lineage"), "E1 run record"),
        (g1_manifest.get("source_lineage"), "G1 run record"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (e2_manifest.get("source_lineage"), "E2 manifest"),
        (e8_manifest.get("source_lineage"), "E8 manifest"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    validate_hashes(ROOT, protocol["evaluation_code_sha256"])
    validate_hashes(source, protocol["source_sha256"])
    validate_hashes(e1_dir, e1_run["artifact_sha256"])
    for directory, manifest in ((e2_dir, e2_manifest), (e8_dir, e8_manifest)):
        validate_hashes(directory, manifest["artifact_sha256"])
        validate_hashes(ROOT, manifest["code_sha256"])
    validate_hashes(g1, g1_manifest["artifact_sha256"])
    validate_hashes(g1 / "xgb_bundle", g1_manifest["bundle"]["files_sha256"])
    if (sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"] or
            sha_file(g0 / "protocol_manifest.json") != protocol["g0_protocol_sha256"]):
        raise ValueError("G0/G1 lineage differs from the sealed E1 protocol.")
    _, _, development_protocol = prepare_development(g0, source)
    if validate_source_lineage(development_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise ValueError("Prepared development data does not match E9 source lineage.")
    if (development_protocol["H_primary_days"] != protocol["H_primary_days"] or
            development_protocol["predictors"] != protocol["feature_columns"]):
        raise ValueError("Development contract differs from E1.")

    inventory, missingness = source_inventory(source)
    orders = pd.read_csv(source / ORDERS, dtype={"order_id": "string", "customer_id": "string"})
    original_order_rows = len(orders)
    orders["source_row"] = np.arange(len(orders))
    parse_columns(orders, [PURCHASE, DELIVERY, "order_approved_at", "order_delivered_carrier_date"])
    source_order_ids = orders["order_id"].dropna()
    require_unique(orders.dropna(subset=["order_id"]), ["order_id"], ORDERS)
    cutoff_for_labels = pd.Timestamp("2100-01-01")
    review_pipeline, canonical, review_stats = canonical_review_audit(
        source, source_order_ids, orders[["order_id", PURCHASE]], cutoff_for_labels,
    )
    all_labels, label_stats = development_data(source, cutoff_for_labels)
    canonical_join = canonical[["order_id", "label_main", "review_score", "label_available_at"]].merge(
        all_labels[["order_id", "label_main", "review_score", "label_available_at"]],
        on="order_id", suffixes=("_audit", "_canonical"), how="outer", validate="one_to_one", indicator=True,
    )
    paired_labels = canonical_join.loc[canonical_join["_merge"].eq("both")]
    canonical_equal = (
        not canonical_join["_merge"].eq("left_only").any() and
        paired_labels["label_main_audit"].astype(int).equals(paired_labels["label_main_canonical"].astype(int)) and
        paired_labels["review_score_audit"].astype(int).equals(paired_labels["review_score_canonical"].astype(int)) and
        paired_labels["label_available_at_audit"].equals(paired_labels["label_available_at_canonical"])
    )
    if not canonical_equal:
        raise ValueError("Independent canonical-review audit differs from the locked source parser.")
    all_order_ids = orders["order_id"].dropna()
    if len(all_order_ids) != original_order_rows:
        raise ValueError("Source order IDs are missing.")
    features, join_audit = audit_core_data(source, all_order_ids, all_order_ids)
    join_table, payment_table, relation_stats = relation_audit(source, all_order_ids, join_audit)
    customers = pd.read_csv(source / CUSTOMERS,
                            usecols=["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_state", "customer_city"],
                            dtype="string")
    require_unique(customers, ["customer_id"], CUSTOMERS)
    order_ids, candidate, _ = test_dates(source, protocol)
    coverage, label_distribution, memberships, full_label_stats, g0_manifest, candidate = coverage_tables(
        source, g0, protocol, e1_dir,
    )
    expected_development_orders = int(orders[PURCHASE].notna().mul(orders[PURCHASE].lt(pd.Timestamp(protocol["boundaries_b0_to_b4"][3]))).sum())
    if (full_label_stats["orders_in_source"] != original_order_rows or
            full_label_stats["development_orders"] != expected_development_orders):
        raise ValueError("Unexpected source or canonical review counts.")
    boundaries = list(map(pd.Timestamp, protocol["boundaries_b0_to_b4"]))
    miss = feature_missingness(features, memberships, boundaries, candidate)
    primary_test_ids = set(memberships["test_primary"].loc[
        memberships["test_primary"]["label_main"].notna(), "order_id",
    ])
    geography, zip_coverage, zip_sensitivity = geography_audit(
        source, customers, all_order_ids, primary_test_ids,
    )
    repair_log = repair_rules(source, orders, review_stats, relation_stats, payment_table, geography, missingness)
    coverage_stats = {
        "n_source_order_rows": original_order_rows, "n_source_unique_order_ids": int(orders["order_id"].nunique()),
        "n_orders_with_unparseable_purchase_timestamp": int(orders[PURCHASE].isna().sum()),
        "n_review_rows": review_stats["source_review_rows"], "review_audit": review_stats,
        "label_parser_stats": label_stats, "join_audit": relation_stats,
        "geography": geography, "payment_audit": payment_table.iloc[0].to_dict(),
        "scope": protocol["scope"], "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
        "test_independence_status": protocol["test_independence_status"],
        "source_lineage": source_lineage,
        "H_primary_days": protocol["H_primary_days"], "t_observation_end": protocol["scenarios"],
        "label_policy_version": protocol["label_policy"], "data_version": protocol["run_id"],
        "source_sha256": protocol["source_sha256"],
        "repair_execution_claim": "E9 is a CSV source audit; current full-snapshot Spark transform and active Mongo generation are separately verified by linked audits.",
        "active_repair_generation": active_repair_generation,
        "policy_divergences": [
            {
                "implementation_rule": "R1.5", "v6_spec_rule": "V6 R1.3",
                "status": "METHOD_DIVERGENCE",
                "finding": "repair.py keeps the latest review in the clean-order array; the V6 canonical label uses the first valid review.",
                "impact": "Keep canonical labels sourced from the frozen label table for Raw/Repaired comparisons.",
            },
            {
                "implementation_rule": "R1.11", "v6_spec_rule": "V6 R1.9",
                "status": "IMPLEMENTED_WITH_RAW_VS_DEDUP_SENSITIVITY",
                "finding": "The repair stores coordinate profiles with and without exact-row deduplication and reports their distance by ZIP.",
                "impact": "Duplicate frequency is preserved in the raw profile; the selected clean point uses the documented deduplicated profile.",
            },
            {
                "implementation_rule": "R1.13", "v6_spec_rule": "V6 R1.9",
                "status": "IMPLEMENTED_MEDIAN_MAD",
                "finding": "The repair aggregates latitude and longitude with coordinate-wise medians and reports MAD-based dispersion/outliers.",
                "impact": "Robust dispersion and raw-vs-deduplicated coordinate deltas are retained for uncertainty review.",
            },
        ],
    }
    summary = json_safe(coverage_stats)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e9-", dir=output.parent) as temp_dir:
        stage = Path(temp_dir)
        inventory.to_csv(stage / "source_inventory.csv", index=False)
        missingness.to_csv(stage / "source_missingness.csv", index=False)
        review_pipeline.to_csv(stage / "review_pipeline.csv", index=False)
        coverage.to_csv(stage / "split_coverage.csv", index=False)
        label_distribution.to_csv(stage / "label_distribution.csv", index=False)
        miss.to_csv(stage / "feature_missingness.csv", index=False)
        join_table.to_csv(stage / "join_cardinality.csv", index=False)
        payment_table.to_csv(stage / "payment_mismatch.csv", index=False)
        zip_coverage.to_csv(stage / "zip_geography.csv", index=False)
        zip_sensitivity.to_csv(stage / "zip_centroid_sensitivity.csv", index=False)
        repair_log.to_csv(stage / "repair_log.csv", index=False)
        write_json(stage / "data_quality_report.json", summary)
        write_json(stage / "geography.json", geography)
        write_json(stage / "source_join_qa.json", join_audit)
        check_rows = [
            ("canonical_labels_match_independent_parser", bool(canonical_equal)),
            ("money_totals_exactly_conserved", relation_stats["money_totals_exactly_conserved"]),
            ("all_order_joins_preserve_cardinality", relation_stats["order_join_preserves_total_orders"]),
            ("membership_matches_g0_and_e1_all_splits", True),
            ("each_split_partition_sums_to_candidate", bool(coverage["partition_sum_matches_all"].all())),
            ("labels_non_null_only_in_S_A", bool(coverage["labeled_only_in_S_A"].all())),
            ("review_labels_unique_per_order", bool(canonical["order_id"].is_unique)),
            ("candidate_test_ids_match_e1_seal", True),
        ]
        checks = pd.DataFrame(check_rows, columns=["check", "passed"])
        if not checks["passed"].all():
            raise ValueError("At least one E9 integrity check failed.")
        checks.to_csv(stage / "integrity_checks.csv", index=False)
        report = report_text(summary, inventory, coverage, relation_stats, geography, payment_table)
        (stage / "report.md").write_text(report, encoding="utf-8")
        code_files = (Path(__file__), ROOT / "02_spark/repair.py", ROOT / "02_spark/features.py",
                      ROOT / "04_ml/audit_v6.py", ROOT / "04_ml/preflight_v6.py", ROOT / "04_ml/v6_core_data.py",
                      ROOT / "04_ml/run_v6_retrospective.py", ROOT / "04_ml/v6_development_protocol.py",
                      ROOT / "04_ml/run_v6_ch2_r1_transform_audit.py",
                      ROOT / "04_ml/run_v6_ch2_active_repair_generation_audit.py")
        manifest = {
            "run_id": "v6-e9-retrospective-h60-r1", "evaluation_protocol_sha256": protocol_sha,
            "evaluation_run_id": protocol["run_id"], "scope": protocol["scope"],
            "source_lineage": source_lineage,
            "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
            "test_independence_status": protocol["test_independence_status"],
            "H_primary_days": protocol["H_primary_days"], "t_observation_end": protocol["scenarios"],
            "label_policy_version": protocol["label_policy"], "source_sha256": protocol["source_sha256"],
            "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
            "source_pipeline_mode": "CSV source audit; repair rules counted but no MongoDB writes",
            "active_repair_generation": active_repair_generation,
            "pipeline_code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in code_files},
            "input_artifacts_sha256": {"e1": e1_run["artifact_sha256"],
                                       "e2_manifest_sha256": sha_file(e2_dir / "e2_manifest.json"),
                                       "e8_manifest_sha256": sha_file(e8_dir / "e8_manifest.json"),
                                       "r1_audit_sha256": active_repair_generation["r1_audit_sha256"],
                                       "active_generation_audit_sha256": active_repair_generation["active_generation_audit_sha256"]},
            "environment": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
            "integrity_checks": dict(check_rows),
            "artifact_sha256": {path.name: sha_file(path) for path in sorted(stage.iterdir()) if path.is_file()},
        }
        write_json(stage / "e9_manifest.json", manifest)
        stage.rename(output)
    print(coverage[["split_or_scenario", "n_all", "n_matured", "n_labeled_S_A", "n_positive_low"]].to_string(index=False))
    print(f"E9 source and cohort audit → {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--g0-dir", type=Path, default=ROOT / "artifacts/v6/research/g0-development-probe")
    parser.add_argument("--g1-dir", type=Path, default=ROOT / "artifacts/v6/research/g1-development-h60-v1")
    parser.add_argument("--retrospective-dir", type=Path, default=ROOT / "artifacts/v6/research/e1-retrospective-h60-v1")
    parser.add_argument("--e2-dir", type=Path, default=ROOT / "artifacts/v6/research/e2-retrospective-h60-v1")
    parser.add_argument("--e8-dir", type=Path, default=ROOT / "artifacts/v6/research/e8-retrospective-h60-v1")
    parser.add_argument(
        "--r1-audit-dir", type=Path,
        default=ROOT / "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v6",
    )
    parser.add_argument(
        "--active-generation-audit-dir", type=Path,
        default=ROOT / "artifacts/v6/research/g0-ch2-active-repair-generation-20261218-v5",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--protocol-sha256", required=True)
    args = parser.parse_args()
    run(args.source, args.g0_dir, args.g1_dir, args.retrospective_dir,
        args.e2_dir, args.e8_dir, args.output_dir, args.protocol_sha256,
        args.r1_audit_dir, args.active_generation_audit_dir)
