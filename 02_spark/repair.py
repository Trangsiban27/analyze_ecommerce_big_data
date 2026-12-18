"""Tier R1 deterministic data repair pipeline from raw Olist collections."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import os
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pymongo import MongoClient
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StructType
from pyspark.storagelevel import StorageLevel

from spark_session import MONGO_DATABASE, URI, create_spark_session, read

REPAIR_URI = os.getenv("REPAIR_MONGO_URI", URI)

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

DELIVERY_CALENDAR_TIMEZONE = "America/Sao_Paulo"
V6_RULE_CROSSWALK: dict[str, tuple[str, str]] = {
    "R1.1": ("V6 R1.1", "retain_and_flag_missing_delivery_timestamp"),
    "R1.2": ("V6 R1.2", "retain_and_flag_invalid_delivery_order"),
    "R1.3": ("V6 R1.2", "flag_invalid_approval_order_and_preserve_original"),
    "R1.4": ("V6 R1.2", "flag_invalid_carrier_order_and_preserve_original"),
    "R1.5": ("V6 R1.3", "preserve_all_source_reviews"),
    "R1.6": ("V6 R1.4", "flag_shared_review_dependency"),
    "R1.7": ("V6 R1.5", "flag_payment_mismatch_without_rewrite"),
    "R1.8": ("SUPPLEMENTARY_PAYMENT_QA", "flag_payment_anomaly"),
    "R1.9": ("V6 R1.6", "fill_missing_category_with_unknown"),
    "R1.10": ("V6 R1.12", "apply_fixed_category_translation"),
    "R1.11": ("V6 R1.9", "deduplicate_exact_rows_and_measure_sensitivity"),
    "R1.12": ("V6 R1.8", "exclude_out_of_bounds_coordinates"),
    "R1.13": ("V6 R1.9", "robust_zip_median_mad_and_dedup_sensitivity"),
    "R1.14": ("V6 R1.12", "normalize_city_names_with_fixed_rule"),
    "R1.15": ("V6 R1.11", "compare_brazil_calendar_dates_not_instants"),
    "R1.16": ("V6 R1.10", "attach_zip_city_match_tier_and_uncertainty"),
}

RAW_SOURCE_COLLECTIONS = (
    "orders",
    "products",
    "sellers",
    "geo_zip",
    "geolocation_raw",
)
CLEAN_OUTPUT_COLLECTIONS = (
    "clean_orders",
    "clean_products",
    "clean_sellers",
    "clean_geo_zip",
    "clean_geo_city",
)
SOURCE_MANIFESTS = "source_manifests"
SOURCE_MANIFEST_REGISTRY = "source_manifest_registry"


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
    v6_spec_rule, v6_action = V6_RULE_CROSSWALK.get(
        rule_id, ("UNMAPPED", "UNMAPPED")
    )
    return {
        "_id": rule_id,
        "rule_id": rule_id,
        "implementation_rule": rule_id,
        "v6_spec_rule": v6_spec_rule,
        "v6_action": v6_action,
        "tier": "R1",
        "collection": collection,
        "action": action,
        "description": description,
        "affected": int(affected),
        "details": details,
        "executed_at": executed_at or datetime.now(timezone.utc),
    }


def _claim_raw_source_for_repair(database: Any) -> dict[str, Any]:
    """Claim the approved source before building a first or refreshed R1 generation."""
    registry = database[SOURCE_MANIFEST_REGISTRY]
    pointer = registry.find_one({"_id": "olist"})
    if not isinstance(pointer, dict):
        raise RuntimeError("Olist raw source registry is unavailable; refusing repair.")
    source_run_id = pointer.get("run_id")
    data_version = pointer.get("data_version")
    manifest_sha256 = pointer.get("source_manifest_sha256")
    previous_stage = pointer.get("stage_status")
    if (
        pointer.get("status") != "READY"
        or pointer.get("scope") != "RAW_DATASET"
        or previous_stage not in {"RAW_READY", "REPAIRED"}
        or pointer.get("approval_status") != "APPROVED"
        or not isinstance(source_run_id, str)
        or not isinstance(data_version, str)
        or not isinstance(manifest_sha256, str)
    ):
        raise RuntimeError("Olist registry is not an approved RAW_READY source; refusing repair.")

    manifest = database[SOURCE_MANIFESTS].find_one(
        {
            "_id": source_run_id,
            "build_status": "READY",
            "scope": "RAW_DATASET",
            "data_version": data_version,
            "approval_status": "APPROVED",
            "source_manifest_sha256": manifest_sha256,
        }
    )
    if not isinstance(manifest, dict):
        raise RuntimeError("The current raw source manifest is missing or does not match the registry.")
    if set(manifest.get("output_collections", [])) != set(RAW_SOURCE_COLLECTIONS):
        raise RuntimeError("The current raw source manifest does not cover every required collection.")
    expected_counts = manifest.get("output_collection_counts")
    if (
        not isinstance(expected_counts, dict)
        or pointer.get("output_collection_counts") != expected_counts
        or any(type(expected_counts.get(name)) is not int for name in RAW_SOURCE_COLLECTIONS)
    ):
        raise RuntimeError("The current raw source manifest has incomplete or inconsistent collection counts.")

    # A refreshed repair replaces the fixed clean collection names. Verify the
    # currently approved generation first, then archive it before any overwrite
    # so a failed build can restore the exact previously active data.
    previous_clean_counts = pointer.get("repair_output_collection_counts")
    if previous_stage == "REPAIRED":
        if (
            not isinstance(previous_clean_counts, dict)
            or set(previous_clean_counts) != {*CLEAN_OUTPUT_COLLECTIONS, "repair_log"}
            or any(type(previous_clean_counts[name]) is not int for name in previous_clean_counts)
        ):
            raise RuntimeError("The current repaired generation is incomplete; refusing refresh.")
        for name, expected in previous_clean_counts.items():
            total = int(database[name].count_documents({}))
            matching = int(database[name].count_documents({
                "source_run_id": source_run_id,
                "data_version": data_version,
            }))
            if total != expected or matching != total:
                raise RuntimeError(
                    f"Approved collection {name!r} no longer matches its registered count or source lineage; refusing refresh."
                )

    # Validate the complete raw generation before taking the writer lock. A
    # count/lineage mismatch must not leave the Research source unavailable.
    for name in RAW_SOURCE_COLLECTIONS:
        expected = expected_counts.get(name)
        total = int(database[name].count_documents({}))
        matching = int(
            database[name].count_documents(
                {"source_run_id": source_run_id, "data_version": data_version}
            )
        )
        if not isinstance(expected, int) or total != expected or matching != total:
            raise RuntimeError(
                f"Raw collection {name!r} does not match source run {source_run_id}."
            )

    repair_run_id = uuid4().hex
    claimed = registry.update_one(
        {
            "_id": "olist",
            "status": "READY",
            "scope": "RAW_DATASET",
            "stage_status": previous_stage,
            "approval_status": "APPROVED",
            "run_id": source_run_id,
            "data_version": data_version,
            "source_manifest_sha256": manifest_sha256,
            "writer_lock_owner": {"$exists": False},
        },
        {
            "$set": {
                "stage_status": "REPAIR_BUILDING",
                "writer_lock_owner": repair_run_id,
                "writer_lock_acquired_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {
                "feature_outputs.clean": "",
                "precompute_outputs": "",
            },
        },
    )
    if claimed.matched_count != 1:
        raise RuntimeError("Olist source changed or another writer holds the lock; refusing repair.")
    return {
        "source_run_id": source_run_id,
        "repair_run_id": repair_run_id,
        "data_version": data_version,
        "source_manifest_sha256": manifest_sha256,
        "raw_collection_counts": expected_counts,
        "source_approval_record": manifest.get("approval_record"),
        "registry_approval_record": pointer.get("approval_record"),
        "previous_stage_status": previous_stage,
        "previous_pointer": deepcopy(pointer),
        "previous_manifest": deepcopy(manifest),
        "previous_clean_counts": previous_clean_counts,
        "archive_collections": {},
    }


def _archive_approved_repair_generation(database: Any, context: dict[str, Any]) -> None:
    """Copy the active clean collections to immutable archive collections."""
    if context["previous_stage_status"] != "REPAIRED":
        return
    archive_map: dict[str, str] = {}
    created: list[str] = []
    try:
        for name in (*CLEAN_OUTPUT_COLLECTIONS, "repair_log"):
            # Fixed archive names allow a narrowly scoped Mongo writer role;
            # the associated metadata binds their contents to one prior run.
            archive_name = f"archive_{name}"
            database[name].aggregate([{"$match": {}}, {"$out": archive_name}], allowDiskUse=True)
            if archive_name not in created:
                created.append(archive_name)
            expected = context["previous_clean_counts"][name]
            actual = int(database[archive_name].count_documents({}))
            if actual != expected:
                raise RuntimeError(
                    f"Archived collection {name!r} has {actual} rows; expected {expected}."
                )
            archive_map[name] = archive_name
    except Exception:
        for name in created:
            database.drop_collection(name)
        database["repair_generation_archives"].update_many(
            {"state": "ROLLBACK_READY"},
            {"$set": {"state": "ARCHIVE_INVALIDATED", "invalidated_at": datetime.now(timezone.utc)}},
        )
        raise
    context["archive_collections"] = archive_map
    database["repair_generation_archives"].update_many(
        {"state": "ROLLBACK_READY"},
        {"$set": {"state": "SUPERSEDED_BY_NEW_REFRESH", "superseded_at": datetime.now(timezone.utc)}},
    )
    database["repair_generation_archives"].insert_one({
        "_id": context["repair_run_id"],
        "source_run_id": context["source_run_id"],
        "data_version": context["data_version"],
        "source_manifest_sha256": context["source_manifest_sha256"],
        "archived_repair_run_id": context["previous_pointer"].get("repair_run_id"),
        "archived_repair_code_sha256": context["previous_pointer"].get("repair_code_sha256"),
        "repair_candidate_run_id": context["repair_run_id"],
        "collection_map": archive_map,
        "collection_counts": context["previous_clean_counts"],
        "archived_at": datetime.now(timezone.utc),
        "state": "ROLLBACK_READY",
    })


def _restore_archived_repair_generation(database: Any, context: dict[str, Any]) -> None:
    """Restore every archived clean collection after an unsuccessful refresh."""
    archive_map = context.get("archive_collections") or {}
    if not archive_map:
        return
    for name in (*CLEAN_OUTPUT_COLLECTIONS, "repair_log"):
        archive_name = archive_map.get(name)
        if not isinstance(archive_name, str):
            raise RuntimeError(f"Repair rollback archive for {name!r} is missing.")
        database[archive_name].aggregate([{"$match": {}}, {"$out": name}], allowDiskUse=True)
        actual = int(database[name].count_documents({}))
        expected = context["previous_clean_counts"][name]
        if actual != expected:
            raise RuntimeError(f"Restored collection {name!r} has {actual} rows; expected {expected}.")
    create_clean_indexes(database)


def _filter_source_frame(
    dataframe: DataFrame,
    *,
    collection: str,
    source_run_id: str,
    data_version: str,
    expected_count: int,
) -> DataFrame:
    required = {"source_run_id", "data_version"}
    if not required.issubset(dataframe.columns):
        raise RuntimeError(f"Spark source {collection!r} is missing provenance columns.")
    current = dataframe.filter(
        (F.col("source_run_id") == F.lit(source_run_id))
        & (F.col("data_version") == F.lit(data_version))
    )
    actual_count = current.count()
    if actual_count != expected_count:
        raise RuntimeError(
            f"Spark source {collection!r} has {actual_count} rows for this run; expected {expected_count}."
        )
    return current


def _stamp_source_lineage(
    dataframe: DataFrame, source_run_id: str, data_version: str
) -> DataFrame:
    return dataframe.withColumn("source_run_id", F.lit(source_run_id)).withColumn(
        "data_version", F.lit(data_version)
    )


def _verify_clean_outputs(
    database: Any, written_counts: dict[str, int], source_run_id: str, data_version: str
) -> dict[str, int]:
    verified: dict[str, int] = {}
    for name in CLEAN_OUTPUT_COLLECTIONS:
        total = int(database[name].count_documents({}))
        matching = int(
            database[name].count_documents(
                {"source_run_id": source_run_id, "data_version": data_version}
            )
        )
        if total != written_counts[name] or matching != total:
            raise RuntimeError(f"Repaired collection {name!r} is not bound to the current source run.")
        verified[name] = total
    repair_log_total = int(database["repair_log"].count_documents({}))
    repair_log_count = int(
        database["repair_log"].count_documents(
            {"source_run_id": source_run_id, "data_version": data_version}
        )
    )
    if repair_log_total != written_counts["repair_log"] or repair_log_count != repair_log_total:
        raise RuntimeError("Repair log provenance does not match the current source run.")
    return {**verified, "repair_log": repair_log_count}


def _publish_repair_ready(database: Any, context: dict[str, Any], output_counts: dict[str, int]) -> None:
    manifest_result = database[SOURCE_MANIFESTS].update_one(
        {
            "_id": context["source_run_id"],
            "build_status": "READY",
            "scope": "RAW_DATASET",
            "data_version": context["data_version"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            "approval_status": "APPROVED",
        },
        {
            "$set": {"approval_status": "PENDING_REVIEW"},
            "$unset": {"approval_record": ""},
        },
    )
    if manifest_result.matched_count != 1:
        raise RuntimeError("The approved source manifest changed before repaired outputs could be reviewed.")

    result = database[SOURCE_MANIFEST_REGISTRY].update_one(
        {
            "_id": "olist",
            "status": "READY",
            "stage_status": "REPAIR_BUILDING",
            "approval_status": "APPROVED",
            "run_id": context["source_run_id"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            "writer_lock_owner": context["repair_run_id"],
        },
        {
            "$set": {
                "status": "BUILDING",
                "stage_status": "REPAIRED",
                "approval_status": "PENDING_REVIEW",
                "repair_run_id": context["repair_run_id"],
                "repair_code_sha256": context["repair_code_sha256"],
                "repair_output_collection_counts": output_counts,
                "repair_ready_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {
                "writer_lock_owner": "",
                "writer_lock_acquired_at": "",
                "approval_record": "",
            },
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Current Olist source changed before repair could publish; registry remains unavailable.")


def _restore_raw_source_after_repair_failure(database: Any, context: dict[str, Any]) -> None:
    """Restore the prior approved generation and exact registry after a failed build."""
    registry = database[SOURCE_MANIFEST_REGISTRY]
    pointer = registry.find_one({"_id": "olist"})
    if (
        not isinstance(pointer, dict)
        or pointer.get("run_id") != context["source_run_id"]
        or pointer.get("source_manifest_sha256") != context["source_manifest_sha256"]
    ):
        raise RuntimeError("Repair failed after the source identity changed; manual recovery is required.")
    is_locked_build = (
        pointer.get("stage_status") == "REPAIR_BUILDING"
        and pointer.get("writer_lock_owner") == context["repair_run_id"]
    )
    is_pending_candidate = (
        pointer.get("stage_status") == "REPAIRED"
        and pointer.get("status") == "BUILDING"
        and pointer.get("approval_status") == "PENDING_REVIEW"
        and pointer.get("repair_run_id") == context["repair_run_id"]
    )
    if not (is_locked_build or is_pending_candidate):
        raise RuntimeError("Repair failed after registry ownership changed; manual recovery is required.")

    # Keep readers fail-closed until all data and both registry documents have
    # been restored. A first-ever repair has no prior clean generation to copy.
    _restore_archived_repair_generation(database, context)
    previous_manifest = context.get("previous_manifest")
    if not isinstance(previous_manifest, dict):
        raise RuntimeError("Previous source manifest snapshot is unavailable for repair rollback.")
    manifest_restored = database[SOURCE_MANIFESTS].replace_one(
        {
            "_id": context["source_run_id"],
            "source_manifest_sha256": context["source_manifest_sha256"],
            "approval_status": {"$in": ["APPROVED", "PENDING_REVIEW"]},
        },
        previous_manifest,
    )
    if manifest_restored.matched_count != 1:
        raise RuntimeError("Could not restore the previous source-manifest state after repair failure.")
    previous_pointer = context.get("previous_pointer")
    if not isinstance(previous_pointer, dict):
        raise RuntimeError("Previous registry snapshot is unavailable for repair rollback.")
    current_filter = {
        "_id": "olist",
        "run_id": context["source_run_id"],
        "source_manifest_sha256": context["source_manifest_sha256"],
        "stage_status": pointer["stage_status"],
        "status": pointer["status"],
        "approval_status": pointer["approval_status"],
    }
    if is_locked_build:
        current_filter["writer_lock_owner"] = context["repair_run_id"]
    else:
        current_filter["repair_run_id"] = context["repair_run_id"]
    restored = registry.replace_one(current_filter, previous_pointer)
    if restored.matched_count != 1:
        raise RuntimeError("Could not restore the previous approved registry after repair failure.")
    archive_id = context.get("repair_run_id")
    if context.get("archive_collections"):
        database["repair_generation_archives"].update_one(
            {"_id": archive_id},
            {"$set": {"state": "RESTORED_AFTER_FAILED_CANDIDATE", "restored_at": datetime.now(timezone.utc)}},
        )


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
    """Apply deterministic repair rules and retain original timestamp evidence."""
    ts = executed_at or datetime.now(timezone.utc)
    df = _ensure_id_column(orders_df, "order_id")
    if "timestamps_original" not in df.columns:
        df = df.withColumn("timestamps_original", F.col("timestamps"))
    original_ts = F.col("timestamps_original")

    # R1.1/R1.2 are quality signals, not grounds to remove source orders. Keep
    # rows and original timestamps so later pipelines can apply their own policy.
    is_delivered = F.lower(F.trim(F.col("order_status"))) == F.lit("delivered")
    r1_1_cond = F.coalesce(
        is_delivered & original_ts.getField("delivered_customer").isNull(), F.lit(False)
    )
    r1_2_cond = F.coalesce(
        ~r1_1_cond
        & original_ts.getField("delivered_customer").isNotNull()
        & original_ts.getField("purchase").isNotNull()
        & (original_ts.getField("delivered_customer") < original_ts.getField("purchase")),
        F.lit(False),
    )
    existing_delivery_missing = _existing_flag(df, "delivered_customer_missing")
    existing_delivery_before_purchase = _existing_flag(df, "delivered_before_purchase")
    r1_1_new = ~existing_delivery_missing & r1_1_cond
    r1_2_new = ~existing_delivery_before_purchase & r1_2_cond
    existing_approved_before_purchase = _existing_flag(df, "approved_before_purchase")
    existing_carrier_before_approved = _existing_flag(df, "carrier_before_approved")
    df = df.withColumn("_r1_2_hit", r1_2_new)
    timestamps_after_r1_2 = F.when(
        F.col("_r1_2_hit"),
        F.col("timestamps").withField(
            "delivered_customer", F.lit(None).cast("timestamp")
        ),
    ).otherwise(F.col("timestamps"))
    df = df.withColumn("timestamps", timestamps_after_r1_2)

    # R1.3 & R1.4: validate against originals, retain them in timestamps_original,
    # and null invalid values only in the downstream-safe timestamps struct.
    r1_3_cond = (
        original_ts.getField("approved").isNotNull()
        & original_ts.getField("purchase").isNotNull()
        & (original_ts.getField("approved") < original_ts.getField("purchase"))
    )
    df = df.withColumn("_r1_3_hit", ~existing_approved_before_purchase & r1_3_cond)
    timestamps_after_r1_3 = F.when(
        F.col("_r1_3_hit"),
        F.col("timestamps").withField("approved", F.lit(None).cast("timestamp")),
    ).otherwise(F.col("timestamps"))
    df = df.withColumn("timestamps", timestamps_after_r1_3)

    r1_4_cond = (
        original_ts.getField("delivered_carrier").isNotNull()
        & original_ts.getField("approved").isNotNull()
        & (original_ts.getField("delivered_carrier") < original_ts.getField("approved"))
    )
    df = df.withColumn("_r1_4_hit", ~existing_carrier_before_approved & r1_4_cond)
    timestamps_after_r1_4 = F.when(
        F.col("_r1_4_hit"),
        F.col("timestamps").withField(
            "delivered_carrier", F.lit(None).cast("timestamp")
        ),
    ).otherwise(F.col("timestamps"))
    df = df.withColumn("timestamps", timestamps_after_r1_4)

    # R1.5 preserves the source array; canonical label selection belongs to the
    # separate versioned label pipeline.
    empty_reviews = F.array().cast(df.schema["reviews"].dataType)
    reviews_arr = F.coalesce(F.col("reviews"), empty_reviews)
    r1_5_cond = F.size(reviews_arr) > 1
    existing_multiple_reviews = _existing_flag(df, "multiple_reviews")
    r1_5_new = ~existing_multiple_reviews & r1_5_cond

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

    # V6 R1.11: expected delivery is a source calendar date, commonly encoded
    # at 00:00. Preserve that calendar date and convert the delivered timestamp
    # from UTC to the Brazil calendar before comparing days. The Olist source
    # timezone is not attested, so the UTC interpretation remains an explicit
    # assumption in each row and in the repair log.
    expected_delivery_calendar_date = F.to_date(
        original_ts.getField("estimated_delivery")
    )
    delivered_customer_brazil_date = F.to_date(
        F.from_utc_timestamp(
            original_ts.getField("delivered_customer"), DELIVERY_CALENDAR_TIMEZONE
        )
    )
    delivery_calendar_comparable = (
        is_delivered
        & ~r1_2_cond
        & expected_delivery_calendar_date.isNotNull()
        & delivered_customer_brazil_date.isNotNull()
    )
    late_days_brazil = F.when(
        delivery_calendar_comparable,
        F.datediff(delivered_customer_brazil_date, expected_delivery_calendar_date),
    ).cast("int")
    delivered_late_brazil = F.when(
        delivery_calendar_comparable, late_days_brazil > F.lit(0)
    ).otherwise(F.lit(None).cast("boolean"))
    existing_late = _existing_flag(df, "delivered_after_estimated_date")
    late_new = F.coalesce(delivered_late_brazil, F.lit(False)) & ~existing_late
    late_flag = F.coalesce(existing_late, F.lit(False)) | F.coalesce(
        delivered_late_brazil, F.lit(False)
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
    existing_timestamp_delivery_issue = (
        existing_delivery_missing
        | existing_delivery_before_purchase
        | existing_approved_before_purchase
        | existing_carrier_before_approved
    )

    df = (
        df.withColumn("_r1_6_new", ~existing_shared & F.col("_r1_6_hit"))
        .withColumn("_r1_7_new", ~existing_mismatch & r1_7_cond)
        .withColumn("_r1_8_new", ~existing_anomaly & r1_8_cond)
        .withColumn("_r1_1_new", r1_1_new)
        .withColumn("_r1_2_new", r1_2_new)
        .withColumn("_r1_5_new", r1_5_new)
        .withColumn("_r1_14_hit", cust_city_changed)
        .withColumn("customer", updated_customer)
        .withColumn(
            "delivery_calendar",
            F.struct(
                F.lit(DELIVERY_CALENDAR_TIMEZONE).alias("timezone"),
                expected_delivery_calendar_date.alias("expected_delivery_date"),
                delivered_customer_brazil_date.alias("delivered_customer_date"),
                late_days_brazil.alias("late_days"),
                delivered_late_brazil.alias("is_late"),
                F.lit("EXPECTED_DATE_PRESERVED_AS_SOURCE_CALENDAR").alias(
                    "expected_date_policy"
                ),
                F.lit("UTC_INSTANT_TO_BRAZIL_CALENDAR_ASSUMED").alias(
                    "delivery_timestamp_policy"
                ),
                F.lit("BLOCKED_REFERENCE").alias(
                    "source_timezone_attestation"
                ),
            ),
        )
        .withColumn(
            "flags",
            F.struct(
                (
                    existing_ts_issue
                    | existing_timestamp_delivery_issue
                    | r1_1_cond
                    | r1_2_cond
                    | F.col("_r1_3_hit")
                    | F.col("_r1_4_hit")
                ).alias("timestamp_order_issue"),
                (existing_delivery_missing | r1_1_cond).alias("delivered_customer_missing"),
                (existing_delivery_before_purchase | r1_2_cond).alias("delivered_before_purchase"),
                (existing_approved_before_purchase | F.col("_r1_3_hit")).alias(
                    "approved_before_purchase"
                ),
                (existing_carrier_before_approved | F.col("_r1_4_hit")).alias(
                    "carrier_before_approved"
                ),
                late_flag.alias("delivered_after_estimated_date"),
                (existing_shared | F.col("_r1_6_hit")).alias("shared_review_id"),
                (existing_multiple_reviews | r1_5_cond).alias("multiple_reviews"),
                (existing_mismatch | r1_7_cond).alias("payment_mismatch"),
                (existing_anomaly | r1_8_cond).alias("payment_anomaly"),
            ),
        )
        .persist(StorageLevel.MEMORY_AND_DISK)
    )

    stats = (
        df.agg(
            F.sum(F.when(F.col("_r1_1_new"), 1).otherwise(0)).alias("r1_1"),
            F.sum(F.when(F.col("_r1_2_new"), 1).otherwise(0)).alias("r1_2"),
            F.sum(F.when(F.col("_r1_3_hit"), 1).otherwise(0)).alias("r1_3"),
            F.sum(F.when(F.col("_r1_4_hit"), 1).otherwise(0)).alias("r1_4"),
            F.sum(F.when(F.col("_r1_5_new"), 1).otherwise(0)).alias("r1_5"),
            F.sum(F.when(F.col("_r1_6_new"), 1).otherwise(0)).alias("r1_6"),
            F.sum(F.when(F.col("flags.shared_review_id"), 1).otherwise(0)).alias(
                "r1_6_total"
            ),
            F.sum(F.when(F.col("_r1_7_new"), 1).otherwise(0)).alias("r1_7"),
            F.sum(F.when(F.col("_r1_8_new"), 1).otherwise(0)).alias("r1_8"),
            F.sum(F.when(F.col("_r1_14_hit"), 1).otherwise(0)).alias("r1_14_cust"),
            F.sum(F.when(late_new, 1).otherwise(0)).alias("r1_15_late"),
            F.sum(F.when(delivery_calendar_comparable, 1).otherwise(0)).alias(
                "r1_15_comparable"
            ),
        ).collect()[0]
    )

    clean_orders = df.drop(
        "_r1_2_hit",
        "_r1_3_hit",
        "_r1_4_hit",
        "_r1_6_hit",
        "_r1_6_new",
        "_r1_7_new",
        "_r1_8_new",
        "_r1_1_new",
        "_r1_2_new",
        "_r1_5_new",
        "_r1_14_hit",
    )

    logs = [
        _make_log_entry(
            "R1.1",
            "clean_orders",
            "set_flag",
            "Retain delivered orders missing timestamps.delivered_customer; flag delivered_customer_missing and timestamp_order_issue",
            int(stats["r1_1"] or 0),
            f"Retained rows and flagged {int(stats['r1_1'] or 0):,} delivered orders without delivered_customer timestamp; original timestamps preserved",
            ts,
        ),
        _make_log_entry(
            "R1.2",
            "clean_orders",
            "set_flag",
            "Retain the original timestamps_original.delivered_customer; null the downstream-safe timestamps.delivered_customer when it precedes purchase and flag the invalid order",
            int(stats["r1_2"] or 0),
            f"Retained rows and original timestamps; flagged {int(stats['r1_2'] or 0):,} delivery-before-purchase orders and nullified only the downstream-safe timestamp",
            ts,
        ),
        _make_log_entry(
            "R1.3",
            "clean_orders",
            "null_invalid_usable_value_preserve_original",
            "Retain the original approval timestamp in timestamps_original; null the downstream-safe timestamps.approved field and flag invalid order",
            int(stats["r1_3"] or 0),
            "Original event remains in timestamps_original.approved; the invalid value is null only in timestamps.approved and flags.approved_before_purchase is set",
            ts,
        ),
        _make_log_entry(
            "R1.4",
            "clean_orders",
            "null_invalid_usable_value_preserve_original",
            "Retain the original carrier timestamp in timestamps_original; null the downstream-safe timestamps.delivered_carrier field and flag invalid order",
            int(stats["r1_4"] or 0),
            "Original event remains in timestamps_original.delivered_carrier; the invalid value is null only in timestamps.delivered_carrier and flags.carrier_before_approved is set",
            ts,
        ),
        _make_log_entry(
            "R1.15",
            "clean_orders",
            "derive_brazil_calendar_lateness",
            "Compare the delivered Brazil calendar date with the preserved expected-delivery source calendar date; do not treat expected midnight as an instant",
            int(stats["r1_15_late"] or 0),
            (
                f"Compared {int(stats['r1_15_comparable'] or 0):,} rows using "
                f"{DELIVERY_CALENDAR_TIMEZONE}; expected delivery was compared as a calendar date, "
                "delivery timestamps were interpreted as UTC instants, and source-owner timezone "
                "attestation remains BLOCKED_REFERENCE"
            ),
            ts,
        ),
        _make_log_entry(
            "R1.5",
            "clean_orders",
            "preserve_source_array",
            "Preserve all source reviews and flag orders with multiple reviews; canonical label selection is handled by the separate label pipeline",
            int(stats["r1_5"] or 0),
            f"Preserved every source review in {int(stats['r1_5'] or 0):,} multi-review orders",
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


def _robust_coordinate_summary(df: DataFrame) -> DataFrame:
    """Summarize ZIP coordinates with exact medians and MAD outlier counts."""
    zip_col = "zip_code_prefix"
    centers = df.groupBy(zip_col).agg(
        F.expr("percentile(lat, 0.5)").cast("double").alias("latitude_median"),
        F.expr("percentile(lng, 0.5)").cast("double").alias("longitude_median"),
    )
    deviations = (
        df.join(centers, on=zip_col, how="inner")
        .withColumn("_latitude_abs_deviation", F.abs(F.col("lat") - F.col("latitude_median")))
        .withColumn("_longitude_abs_deviation", F.abs(F.col("lng") - F.col("longitude_median")))
    )
    dispersions = deviations.groupBy(zip_col).agg(
        F.expr("percentile(_latitude_abs_deviation, 0.5)").cast("double").alias("latitude_mad"),
        F.expr("percentile(_longitude_abs_deviation, 0.5)").cast("double").alias("longitude_mad"),
    )
    scored = (
        deviations.join(dispersions, on=zip_col, how="inner")
        .withColumn(
            "_latitude_outlier",
            F.when(F.col("latitude_mad") == 0, F.col("_latitude_abs_deviation") > 0).otherwise(
                F.col("_latitude_abs_deviation") > (F.lit(3.5 * 1.4826) * F.col("latitude_mad"))
            ),
        )
        .withColumn(
            "_longitude_outlier",
            F.when(F.col("longitude_mad") == 0, F.col("_longitude_abs_deviation") > 0).otherwise(
                F.col("_longitude_abs_deviation") > (F.lit(3.5 * 1.4826) * F.col("longitude_mad"))
            ),
        )
        .withColumn("_coordinate_outlier", F.col("_latitude_outlier") | F.col("_longitude_outlier"))
    )
    outlier_sum = F.sum(F.when(F.col("_coordinate_outlier"), 1).otherwise(0))
    return scored.groupBy(zip_col).agg(
        F.count(F.lit(1)).cast("int").alias("coordinate_count"),
        F.first("latitude_median").alias("latitude_median"),
        F.first("longitude_median").alias("longitude_median"),
        F.first("latitude_mad").alias("latitude_mad"),
        F.first("longitude_mad").alias("longitude_mad"),
        (F.first("latitude_mad") * F.lit(1.4826)).alias("latitude_robust_sigma"),
        (F.first("longitude_mad") * F.lit(1.4826)).alias("longitude_robust_sigma"),
        outlier_sum.cast("int").alias("robust_outlier_count"),
        (outlier_sum / F.count(F.lit(1))).cast("double").alias("robust_outlier_fraction"),
    )


def repair_geolocation(
    geo_raw_df: DataFrame, executed_at: datetime | None = None
) -> tuple[DataFrame, DataFrame, list[dict[str, Any]], int, int]:
    """Apply R1.11-R1.14 and build robust ZIP locations from geolocation_raw."""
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
    dedup_count = int(dedup_stats["dedup_count"] or 0)
    dedup_oob = int(dedup_stats["dedup_oob"] or 0)
    r1_11_affected = raw_count - dedup_count

    # Keep both profiles to quantify the effect of exact-row deduplication on
    # ZIP locations. These summaries use only in-country points with a ZIP.
    raw_coordinate_summary = _robust_coordinate_summary(
        base_df.filter(in_bounds_expr & F.col("zip_code_prefix").isNotNull())
    ).select(
        "zip_code_prefix",
        F.col("coordinate_count").alias("coordinate_count_raw"),
        F.col("latitude_median").alias("_raw_median_lat"),
        F.col("longitude_median").alias("_raw_median_lng"),
    )
    dedup_coordinate_summary = _robust_coordinate_summary(
        dedup_df.filter(in_bounds_expr & F.col("zip_code_prefix").isNotNull())
    )
    base_df.unpersist()

    # R1.12: drop coordinates outside Brazil bounding box.
    bounded_df = dedup_df.filter(in_bounds_expr)

    # Measure how many ZIP mode-city labels would change before normalizing names.
    raw_mode_city = _deterministic_mode(bounded_df, "zip_code_prefix", "city")
    raw_zip_city_changed = int(
        raw_mode_city.filter(
            ~(F.col("city").eqNullSafe(normalize_city_col(F.col("city"))))
        ).count()
    )

    # R1.14: normalize city names before building ZIP and city summaries.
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

    # R1.13: use coordinate-wise medians for ZIP locations and retain the city
    # fallback table as a mean-based summary. Exact-dedup sensitivity is exposed.
    valid_zip_rows = geo_clean_rows.filter(F.col("zip_code_prefix").isNotNull())
    zip_agg = valid_zip_rows.groupBy("zip_code_prefix").agg(
        F.min("lat").cast("double").alias("_min_lat"),
        F.max("lat").cast("double").alias("_max_lat"),
        F.min("lng").cast("double").alias("_min_lng"),
        F.max("lng").cast("double").alias("_max_lng"),
    ).join(dedup_coordinate_summary, on="zip_code_prefix", how="inner").join(
        raw_coordinate_summary, on="zip_code_prefix", how="left"
    )
    delta_lat = F.col("latitude_median") - F.col("_raw_median_lat")
    delta_lng = F.col("longitude_median") - F.col("_raw_median_lng")
    haversine_a = (
        F.pow(F.sin(F.radians(delta_lat) / F.lit(2.0)), 2)
        + F.cos(F.radians(F.col("latitude_median")))
        * F.cos(F.radians(F.col("_raw_median_lat")))
        * F.pow(F.sin(F.radians(delta_lng) / F.lit(2.0)), 2)
    )
    sensitivity_km = F.lit(2.0 * 6371.0088) * F.asin(
        F.sqrt(F.least(F.lit(1.0), haversine_a))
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
                F.array(F.col("longitude_median"), F.col("latitude_median")).alias("coordinates"),
            ).alias("location"),
            F.col("coordinate_count_raw"),
            F.struct(
                F.lit("Point").alias("type"),
                F.array(F.col("_raw_median_lng"), F.col("_raw_median_lat")).alias("coordinates"),
            ).alias("location_without_exact_dedup"),
            delta_lat.alias("dedup_sensitivity_latitude_degrees"),
            delta_lng.alias("dedup_sensitivity_longitude_degrees"),
            sensitivity_km.alias("dedup_sensitivity_km"),
            "latitude_mad",
            "longitude_mad",
            "latitude_robust_sigma",
            "longitude_robust_sigma",
            "robust_outlier_count",
            "robust_outlier_fraction",
            F.lit(3.5).alias("robust_outlier_threshold_mad"),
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
    """Measure trusted city fallback candidates and avoid unsafe state-only guesses."""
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
            ).alias("state_only_candidate_unapplied"),
        ).collect()[0]
        return {
            "missing_total": int(row["missing_total"] or 0),
            "city_fallback": int(row["city_fallback"] or 0),
            "state_only_candidate_unapplied": int(
                row["state_only_candidate_unapplied"] or 0
            ),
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
        "orders_state_only_candidate_unapplied": ord_stats[
            "state_only_candidate_unapplied"
        ],
        "sellers_missing": sell_stats["missing_total"],
        "sellers_city_fallback": sell_stats["city_fallback"],
        "sellers_state_only_candidate_unapplied": sell_stats[
            "state_only_candidate_unapplied"
        ],
        "total_missing": ord_stats["missing_total"] + sell_stats["missing_total"],
    }


def annotate_geography_match(
    entities_df: DataFrame,
    clean_geo_zip_df: DataFrame,
    clean_geo_city_df: DataFrame,
    *,
    zip_prefix_col: str,
    city_col: str,
    state_col: str,
    output_col: str,
) -> tuple[DataFrame, dict[str, int]]:
    """Attach a row-level trusted location tier and explicit uncertainty metadata.

    ZIP matches use the robust ZIP point and its 3.5-sigma MAD radius. A city+state
    centroid is a medium-quality fallback with unquantified spread. State-only
    guesses are intentionally not applied because they are not a reliable mapping
    for a customer or seller address.
    """
    zip_lookup = F.broadcast(
        clean_geo_zip_df.select(
            F.col("zip_code_prefix").alias("_v6_zip_key"),
            F.col("location").alias("_v6_zip_location"),
            F.col("latitude_robust_sigma").alias("_v6_lat_sigma"),
            F.col("longitude_robust_sigma").alias("_v6_lng_sigma"),
            F.col("coordinate_count").alias("_v6_zip_coordinate_count"),
            F.upper(F.trim(F.col("state"))).alias("_v6_zip_state"),
            normalize_city_col(F.col("city")).alias("_v6_zip_city"),
        )
    )
    city_lookup = F.broadcast(
        clean_geo_city_df.select(
            F.upper(F.trim(F.col("state"))).alias("_v6_city_state_key"),
            normalize_city_col(F.col("city")).alias("_v6_city_key"),
            F.col("location").alias("_v6_city_location"),
            F.col("coordinate_count").alias("_v6_city_coordinate_count"),
        )
    )
    base = (
        entities_df.withColumn("_v6_input_zip", normalize_zip(F.col(zip_prefix_col)))
        .withColumn("_v6_input_city", normalize_city_col(F.col(city_col)))
        .withColumn("_v6_input_state", F.upper(F.trim(F.col(state_col).cast("string"))))
    )
    joined = (
        base.join(zip_lookup, F.col("_v6_input_zip") == F.col("_v6_zip_key"), "left")
        .join(
            city_lookup,
            (F.col("_v6_input_state") == F.col("_v6_city_state_key"))
            & (F.col("_v6_input_city") == F.col("_v6_city_key")),
            "left",
        )
    )
    zip_exists = F.col("_v6_zip_location").isNotNull()
    zip_state_conflict = (
        zip_exists
        & F.col("_v6_input_state").isNotNull()
        & F.col("_v6_zip_state").isNotNull()
        & (F.col("_v6_input_state") != F.col("_v6_zip_state"))
    )
    zip_city_conflict = (
        zip_exists
        & F.col("_v6_input_city").isNotNull()
        & F.col("_v6_zip_city").isNotNull()
        & (F.col("_v6_input_city") != F.col("_v6_zip_city"))
    )
    zip_metadata_conflict = zip_state_conflict | zip_city_conflict
    exact_zip = zip_exists & ~zip_metadata_conflict
    city_match = ~exact_zip & F.col("_v6_city_location").isNotNull()
    zip_uncertainty_measured = (
        F.col("_v6_zip_coordinate_count") >= 2
    ) & F.col("_v6_lat_sigma").isNotNull() & F.col("_v6_lng_sigma").isNotNull()
    zip_latitude = F.col("_v6_zip_location.coordinates").getItem(1)
    radius_lat_km = F.abs(F.col("_v6_lat_sigma")) * F.lit(3.5 * 111.32)
    radius_lng_km = (
        F.abs(F.col("_v6_lng_sigma"))
        * F.lit(3.5 * 111.32)
        * F.abs(F.cos(F.radians(zip_latitude)))
    )
    zip_uncertainty_km = F.greatest(radius_lat_km, radius_lng_km).cast("double")
    selected_location = F.when(exact_zip, F.col("_v6_zip_location")).when(
        city_match, F.col("_v6_city_location")
    )
    geography = F.struct(
        F.when(F.col("_v6_input_zip").isNull(), F.lit("MISSING"))
        .when(zip_metadata_conflict, F.lit("CONFLICT"))
        .when(zip_exists, F.lit("MATCHED"))
        .otherwise(F.lit("UNMATCHED"))
        .alias("zip_match_status"),
        F.when(exact_zip, F.lit("ZIP_EXACT"))
        .when(city_match, F.lit("CITY_STATE_FALLBACK"))
        .when(zip_metadata_conflict, F.lit("ZIP_METADATA_CONFLICT_UNRESOLVED"))
        .otherwise(F.lit("UNRESOLVED"))
        .alias("match_tier"),
        F.when(city_match, F.lit("CITY_STATE"))
        .otherwise(F.lit("NONE"))
        .alias("fallback_tier"),
        selected_location.alias("location"),
        F.when(exact_zip, F.col("_v6_zip_key"))
        .when(city_match, F.lit(None).cast("string"))
        .otherwise(F.lit(None).cast("string"))
        .alias("matched_zip_prefix"),
        F.col("_v6_input_state").alias("reported_state"),
        F.col("_v6_zip_state").alias("zip_metadata_state"),
        F.col("_v6_zip_city").alias("zip_metadata_city"),
        zip_state_conflict.alias("zip_state_conflict"),
        zip_city_conflict.alias("zip_city_conflict"),
        F.when(exact_zip & zip_uncertainty_measured, zip_uncertainty_km)
        .otherwise(F.lit(None).cast("double"))
        .alias("uncertainty_km"),
        F.when(exact_zip & zip_uncertainty_measured, F.lit("ZIP_ROBUST_RADIUS_3_5_SIGMA"))
        .when(exact_zip, F.lit("ZIP_SPREAD_UNQUANTIFIED"))
        .when(city_match, F.lit("CITY_STATE_SPREAD_UNQUANTIFIED"))
        .otherwise(F.lit("UNRESOLVED_HIGH_UNCERTAINTY"))
        .alias("uncertainty_level"),
        F.when(exact_zip & zip_uncertainty_measured, F.lit("ZIP_COORDINATE_MAD"))
        .when(exact_zip, F.lit("ZIP_COORDINATE_MAD_INSUFFICIENT_SUPPORT"))
        .when(city_match, F.lit("CITY_STATE_CENTROID_NO_SPREAD_ESTIMATE"))
        .when(zip_metadata_conflict, F.lit("ZIP_METADATA_CONFLICT_NO_TRUSTED_FALLBACK"))
        .otherwise(F.lit("NO_TRUSTED_MAPPING"))
        .alias("uncertainty_method"),
        F.when(exact_zip, F.col("_v6_zip_coordinate_count"))
        .when(city_match, F.col("_v6_city_coordinate_count"))
        .otherwise(F.lit(None).cast("int"))
        .alias("supporting_coordinate_count"),
        F.lit(False).alias("state_only_fallback_applied"),
    )
    enriched = (
        joined.withColumn(output_col, geography)
        .drop(
            "_v6_input_zip",
            "_v6_input_city",
            "_v6_input_state",
            "_v6_zip_key",
            "_v6_zip_location",
            "_v6_lat_sigma",
            "_v6_lng_sigma",
            "_v6_zip_coordinate_count",
            "_v6_zip_state",
            "_v6_zip_city",
            "_v6_city_state_key",
            "_v6_city_key",
            "_v6_city_location",
            "_v6_city_coordinate_count",
        )
    )
    tier_counts = {
        row["tier"]: int(row["count"])
        for row in enriched.groupBy(F.col(f"{output_col}.match_tier").alias("tier"))
        .count()
        .collect()
    }
    return enriched, tier_counts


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
    database.clean_orders.create_index("source_run_id")
    database.clean_orders.create_index("order_status")
    database.clean_orders.create_index("timestamps.purchase")
    database.clean_orders.create_index("customer.customer_unique_id")
    database.clean_orders.create_index("items.product_id")
    database.clean_orders.create_index("items.seller_id")
    database.clean_orders.create_index("reviews.review_id")
    database.clean_products.create_index("category.name_en")
    database.clean_products.create_index("category.name_pt")
    database.clean_products.create_index("source_run_id")
    database.clean_sellers.create_index([("state", 1), ("city", 1)])
    database.clean_sellers.create_index("zip_code_prefix")
    database.clean_sellers.create_index("source_run_id")
    database.clean_geo_zip.create_index([("location", "2dsphere")])
    database.clean_geo_zip.create_index("state")
    database.clean_geo_zip.create_index([("state", 1), ("city", 1)])
    database.clean_geo_zip.create_index("source_run_id")
    database.clean_geo_city.create_index([("location", "2dsphere")])
    database.clean_geo_city.create_index([("state", 1), ("city", 1)])
    database.clean_geo_city.create_index("source_run_id")
    database.repair_log.create_index("rule_id")
    database.repair_log.create_index("source_run_id")


def run_repair(spark: SparkSession, mongo_uri: str = REPAIR_URI) -> list[dict[str, Any]]:
    """Repair only the currently registered raw run and hold its writer lock."""
    # Keep the Spark connector on the same Mongo deployment whose registry and
    # output collections are checked through PyMongo below.
    spark.conf.set("spark.mongodb.read.connection.uri", mongo_uri)
    spark.conf.set("spark.mongodb.write.connection.uri", mongo_uri)
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        client.admin.command("ping")
        database = client[MONGO_DATABASE]
        context = _claim_raw_source_for_repair(database)
        context["repair_code_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        try:
            _archive_approved_repair_generation(database, context)
            return _run_repair_locked(spark, database, context)
        except Exception:
            _restore_raw_source_after_repair_failure(database, context)
            raise


def _run_repair_locked(
    spark: SparkSession, database: Any, context: dict[str, Any]
) -> list[dict[str, Any]]:
    """Run transformations and publish repaired outputs while the shared lock is held."""
    executed_at = datetime.now(timezone.utc)
    source_run_id = context["source_run_id"]
    data_version = context["data_version"]
    expected_counts = context["raw_collection_counts"]

    orders_df = _filter_source_frame(
        read(spark, "orders"),
        collection="orders",
        source_run_id=source_run_id,
        data_version=data_version,
        expected_count=expected_counts["orders"],
    )
    products_df = _filter_source_frame(
        read(spark, "products"),
        collection="products",
        source_run_id=source_run_id,
        data_version=data_version,
        expected_count=expected_counts["products"],
    )
    sellers_df = _filter_source_frame(
        read(spark, "sellers"),
        collection="sellers",
        source_run_id=source_run_id,
        data_version=data_version,
        expected_count=expected_counts["sellers"],
    )
    geo_raw_df = _filter_source_frame(
        read(spark, "geolocation_raw"),
        collection="geolocation_raw",
        source_run_id=source_run_id,
        data_version=data_version,
        expected_count=expected_counts["geolocation_raw"],
    )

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

    clean_orders_before_geo = clean_orders
    clean_orders, order_geo_tiers = annotate_geography_match(
        clean_orders,
        clean_geo_zip,
        clean_geo_city,
        zip_prefix_col="customer.zip_code_prefix",
        city_col="customer.city",
        state_col="customer.state",
        output_col="customer_geography",
    )
    clean_orders_before_geo.unpersist()
    clean_sellers_before_geo = clean_sellers
    clean_sellers, seller_geo_tiers = annotate_geography_match(
        clean_sellers,
        clean_geo_zip,
        clean_geo_city,
        zip_prefix_col="zip_code_prefix",
        city_col="city",
        state_col="state",
        output_col="seller_geography",
    )
    clean_sellers_before_geo.unpersist()

    clean_orders = _stamp_source_lineage(clean_orders, source_run_id, data_version)
    clean_products = _stamp_source_lineage(clean_products, source_run_id, data_version)
    clean_sellers = _stamp_source_lineage(clean_sellers, source_run_id, data_version)
    clean_geo_zip = _stamp_source_lineage(clean_geo_zip, source_run_id, data_version)
    clean_geo_city = _stamp_source_lineage(clean_geo_city, source_run_id, data_version)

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
        "build_robust_zip_medians_and_fallback",
        "Build clean_geo_zip locations with coordinate-wise medians, MAD dispersion and outlier summaries; expose exact-dedup sensitivity and city/state fallback for missing ZIP prefixes",
        fallback_stats["total_missing"],
        (
            f"Built {zip_count:,} robust-median ZIP locations and {city_count:,} (state, city) fallback centroids; "
            "ZIP outliers use 3.5 × 1.4826 × MAD; raw vs exact-deduplicated location sensitivity is included; "
            f"missing ZIPs: {fallback_stats['orders_missing']:,} orders "
            f"({fallback_stats['orders_city_fallback']:,} city+state, "
            f"{fallback_stats['orders_state_only_candidate_unapplied']:,} state-only candidates left unresolved), "
            f"{fallback_stats['sellers_missing']:,} sellers "
            f"({fallback_stats['sellers_city_fallback']:,} city+state, "
            f"{fallback_stats['sellers_state_only_candidate_unapplied']:,} state-only candidates left unresolved)"
        ),
        executed_at,
    )
    r1_16_log = _make_log_entry(
        "R1.16",
        "clean_orders, clean_sellers",
        "attach_zip_match_tier_and_uncertainty",
        "Attach ZIP match status, trusted city+state fallback tier, point uncertainty, and explicit unresolved state-only cases to each customer and seller",
        sum(
            count
            for tier_counts in (order_geo_tiers, seller_geo_tiers)
            for tier, count in tier_counts.items()
            if tier != "ZIP_EXACT"
        ),
        (
            f"Customer geography tiers: {order_geo_tiers}; seller geography tiers: {seller_geo_tiers}. "
            "ZIP matches report a 3.5-sigma MAD radius; city+state fallback is marked with unquantified spread; "
            "state-only fallback is not applied when no trusted city match exists."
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
        [*order_logs, *product_logs, *geo_logs, r1_13_log, r1_14_log, r1_16_log],
        key=lambda entry: (int(entry["rule_id"].split(".")[1]), entry["rule_id"]),
    )
    all_logs = [
        {
            **entry,
            "source_run_id": source_run_id,
            "data_version": data_version,
            "source_manifest_sha256": context["source_manifest_sha256"],
        }
        for entry in all_logs
    ]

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

    database.drop_collection("repair_log")
    database.repair_log.insert_many(all_logs)
    written_counts["repair_log"] = len(all_logs)
    verified_counts = _verify_clean_outputs(database, written_counts, source_run_id, data_version)
    create_clean_indexes(database)
    _publish_repair_ready(database, context, verified_counts)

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
        default=REPAIR_URI,
        help="MongoDB URI (defaults to the scoped repair writer URI)",
    )
    args = parser.parse_args()

    spark = create_spark_session("olist-tier-r1-repair", mongo_uri=args.mongo_uri)
    try:
        run_repair(spark, mongo_uri=args.mongo_uri)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
