"""Readers and live inference services for R analysis, ML experiments, SHAP, MapReduce, and /predict."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import (
    resolve_approved_source_context,
    serialize_bson,
    source_lineage_filter,
)
from app.ml.predictor import (
    ServingBundle,
    load_serving_bundle,
    predict_record_with_shap,
    serving_bundle_shap_filter,
)
from app.research_views import (
    RESEARCH_MONGO_PROJECTIONS,
    SHAP_ORDER_PROJECTION,
    sanitize_research_document,
)
from app.research_scope import OLIST_V6_RESEARCH_COLLECTIONS
from app.schemas.models import PredictRequest
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint

COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"
COMMERCE_BATCH_COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"
COMMERCE_REFERENCE_CALENDAR_POLICY = "PRESERVE_SOURCE_CALENDAR"


async def fetch_collection_items(
    db: AsyncDatabase,
    collection_name: str,
    module_label: str,
    missing_message: str,
    limit: int = 500,
    max_time_ms: int = 10_000,
    query: dict[str, Any] | None = None,
) -> dict[str, Any]:
    projection = RESEARCH_MONGO_PROJECTIONS.get(collection_name)
    if projection is None:
        return {
            "module": module_label,
            "available": False,
            "message": "Collection chưa có Research field allowlist.",
            "items": [],
        }
    names = set(await db.list_collection_names())
    if collection_name not in names:
        return {
            "module": module_label,
            "available": False,
            "message": missing_message,
            "items": [],
        }
    docs = []
    async for doc in db[collection_name].find(
        query or {}, projection, max_time_ms=max_time_ms
    ).limit(limit):
        safe_doc = sanitize_research_document(collection_name, serialize_bson(doc))
        if safe_doc is not None:
            docs.append(safe_doc)
    if not docs:
        return {
            "module": module_label,
            "available": False,
            "message": missing_message,
            "items": [],
        }
    return {
        "module": module_label,
        "available": True,
        "message": f"Đã nạp {len(docs)} bản ghi từ `{collection_name}`.",
        "items": docs,
    }


async def fetch_v6_research_collection(
    db: AsyncDatabase,
    *,
    collection_name: str,
    source_lineage: dict[str, str],
    repair_run_id: str,
    snapshot_id: str | None = None,
    page_size: int = 50,
    after_order_id: str | None = None,
    split: str | None = None,
    scenario: str | None = None,
) -> dict[str, Any]:
    """Read only rows from the latest matching V6 snapshot with a COMPLETE marker."""
    if collection_name not in OLIST_V6_RESEARCH_COLLECTIONS:
        raise ValueError("Collection is outside the V6 Research read allowlist.")
    if not 1 <= page_size <= 200:
        raise ValueError("page_size must be between 1 and 200.")
    if collection_name != "v6_split_membership" and (split is not None or scenario is not None):
        raise ValueError("split/scenario filters only apply to v6_split_membership.")

    lineage_filter = {
        f"source_lineage.{key}": value for key, value in source_lineage.items()
    }
    lineage_filter["repair_run_id"] = repair_run_id
    marker_filter: dict[str, Any] = {
        "status": "COMPLETE",
        "record_type": "V6_LABEL_SPLIT_PUBLICATION_COMPLETE",
        **lineage_filter,
    }
    if snapshot_id:
        marker_filter["snapshot_id"] = snapshot_id

    marker = await db["v6_quality_reports"].find_one(
        marker_filter,
        RESEARCH_MONGO_PROJECTIONS["v6_quality_reports"],
        sort=[("generated_at", -1), ("_id", -1)],
        max_time_ms=10_000,
    )
    safe_marker = sanitize_research_document(
        "v6_quality_reports", serialize_bson(marker) if marker is not None else None
    )
    if not isinstance(safe_marker, dict) or not isinstance(safe_marker.get("snapshot_id"), str):
        return {
            "module": f"v6_{collection_name}",
            "available": False,
            "message": "Chưa có snapshot V6 COMPLETE khớp nguồn Olist đã duyệt.",
            "items": [],
            "snapshot_id": None,
            "page_size": page_size,
            "next_after_order_id": None,
        }

    selected_snapshot = safe_marker["snapshot_id"]
    if collection_name == "v6_quality_reports":
        return {
            "module": "v6_quality_reports",
            "available": True,
            "message": "Đã nạp quality report của snapshot V6 COMPLETE.",
            "items": [safe_marker],
            "snapshot_id": selected_snapshot,
            "page_size": 1,
            "next_after_order_id": None,
        }

    query: dict[str, Any] = {"snapshot_id": selected_snapshot, **lineage_filter}
    if collection_name == "v6_split_membership":
        query["scenario"] = scenario or "primary"
        if split is not None:
            query["split"] = split
    if after_order_id:
        query["order_id"] = {"$gt": after_order_id}

    cursor = (
        db[collection_name]
        .find(query, RESEARCH_MONGO_PROJECTIONS[collection_name], max_time_ms=10_000)
        .sort("order_id", 1)
        .limit(page_size + 1)
    )
    rows: list[dict[str, Any]] = []
    async for document in cursor:
        safe_document = sanitize_research_document(
            collection_name, serialize_bson(document)
        )
        if safe_document is not None:
            rows.append(safe_document)
    has_more = len(rows) > page_size
    items = rows[:page_size]
    return {
        "module": f"v6_{collection_name}",
        "available": True,
        "message": f"Đã nạp {len(items)} bản ghi trong snapshot V6 COMPLETE.",
        "items": items,
        "snapshot_id": selected_snapshot,
        "page_size": page_size,
        "next_after_order_id": items[-1].get("order_id") if has_more and items else None,
    }


def _safe_load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


async def fetch_experiments_overview(
    db: AsyncDatabase,
    ml_output_dir: Path,
    models_dir: Path | None = None,
    max_time_ms: int = 10_000,
    source_lineage: dict[str, str] | None = None,
    feature_run_ids: dict[str, str] | None = None,
    repair_run_id: str | None = None,
) -> dict[str, Any]:
    """Load experiment results from MongoDB, local JSON export, or `04_ml/models/best.pt`."""
    if (
        not isinstance(source_lineage, dict)
        or not source_lineage
        or not isinstance(feature_run_ids, dict)
        or set(feature_run_ids) != {"raw", "clean"}
        or any(not isinstance(value, str) or not value for value in feature_run_ids.values())
        or not isinstance(repair_run_id, str)
        or not repair_run_id
    ):
        return {
            "module": "experiments",
            "available": False,
            "message": "Thiếu lineage nguồn, feature hoặc repair đã duyệt cho kết quả thực nghiệm.",
            "items": [],
        }

    lineage_filter = {
        **{f"source_lineage.{key}": value for key, value in source_lineage.items()},
        "repair_run_id": repair_run_id,
        "$or": [
            {"variant": variant, "feature_run_id": feature_run_id}
            for variant, feature_run_id in feature_run_ids.items()
        ],
    }
    res = await fetch_collection_items(
        db,
        "experiment_results",
        "experiments",
        "Chưa có kết quả thực nghiệm trong `experiment_results` (sẵn sàng chạy `04_ml/train_spark.py`).",
        max_time_ms=max_time_ms,
        query=lineage_filter,
    )
    if res["available"]:
        res["items"] = sorted(
            res["items"],
            key=lambda x: (
                str(x.get("scenario", "")),
                str(x.get("target", "")),
                str(x.get("variant", "")),
                -float(x.get("ap_low") or 0.0),
            ),
        )
        return res

    def _package_payload(payload: dict[str, Any], source_label: str) -> dict[str, Any] | None:
        if (
            not _matches_source_lineage(payload, source_lineage)
            or payload.get("feature_run_ids") != feature_run_ids
            or payload.get("feature_run_id") != feature_run_ids["clean"]
            or payload.get("repair_run_id") != repair_run_id
            or not isinstance(payload.get("experiments"), list)
        ):
            return None
        items = sorted(
            [
                safe
                for row in payload["experiments"]
                if isinstance(row, dict)
                and _matches_source_lineage(row, source_lineage)
                and row.get("feature_run_id") == feature_run_ids.get(str(row.get("variant", "")).lower())
                and row.get("repair_run_id") == repair_run_id
                and (safe := sanitize_research_document("experiment_results", row))
            ],
            key=lambda x: (
                str(x.get("scenario", "")),
                str(x.get("target", "")),
                str(x.get("variant", "")),
                -float(x.get("ap_low") or 0.0),
            ),
        )
        if not items:
            return None
        return {
            "module": "experiments",
            "available": True,
            "message": f"Đã nạp {len(items)} kết quả thực nghiệm từ `{source_label}`.",
            "items": [
                sanitize_research_document(
                    "experiment_results",
                    {"kind": "pairwise_comparisons", "comparisons": payload.get("pairwise_comparisons", [])},
                ),
                *items,
            ],
        }

    local_json = ml_output_dir / "experiment_results.json"
    if local_json.is_file():
        payload = _safe_load_json(local_json)
        if isinstance(payload, dict):
            packaged = _package_payload(payload, local_json.name)
            if packaged is not None:
                return packaged

    if models_dir is not None and (models_dir / "best.pt").is_file():
        try:
            ckpt = load_pt_checkpoint(models_dir / "best.pt")
            if ckpt.get("format_version") == CHECKPOINT_FORMAT_VERSION and isinstance(
                ckpt.get("experiment_results"), dict
            ):
                packaged = _package_payload(ckpt["experiment_results"], "best.pt")
                if packaged is not None:
                    return packaged
        except Exception:
            pass

    return res


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            return list(csv.DictReader(csv_file))
    except (OSError, csv.Error):
        return []


def _csv_value(value: str | None) -> Any:
    if value is None or value == "":
        return None
    if value in {"True", "False"}:
        return value == "True"
    try:
        number = float(value)
    except ValueError:
        return value
    return int(number) if number.is_integer() else number


def _typed_csv_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{key: _csv_value(value) for key, value in row.items()} for row in rows]


def _sha256_matches(path: Path, expected: Any) -> bool:
    if not isinstance(expected, str) or not expected:
        return False
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return False
    return digest == expected


def _artifact_sort_key(path: Path, metadata: dict[str, Any]) -> tuple[bool, str, int, str]:
    generated_at = metadata.get("generated_at_utc")
    version_match = re.search(r"-v(\d+)$", path.name)
    version = int(version_match.group(1)) if version_match else 0
    return (isinstance(generated_at, str), generated_at if isinstance(generated_at, str) else "", version, path.name)


def _latest_complete_e1_e8_pair(
    research_dir: Path,
    source_lineage: dict[str, str],
) -> tuple[Path, Path, dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    e1_candidates: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    for e1_dir in research_dir.glob("e1-retrospective-h60-*"):
        if not e1_dir.is_dir():
            continue
        protocol = _safe_load_json(e1_dir / "evaluation_protocol.json")
        run = _safe_load_json(e1_dir / "results" / "retrospective_run.json")
        if (
            isinstance(protocol, dict)
            and isinstance(run, dict)
            and protocol.get("source_lineage") == source_lineage
            and run.get("source_lineage") == source_lineage
        ):
            e1_candidates.append((e1_dir, protocol, run))

    e1_candidates.sort(key=lambda row: _artifact_sort_key(row[0], row[1] | row[2]), reverse=True)
    for e1_dir, protocol, run in e1_candidates:
        matching_e8: list[tuple[Path, dict[str, Any]]] = []
        for e8_dir in research_dir.glob("e8-retrospective-h60-*"):
            if not e8_dir.is_dir():
                continue
            manifest = _safe_load_json(e8_dir / "e8_manifest.json")
            if (
                isinstance(manifest, dict)
                and manifest.get("evaluation_run_id") == protocol.get("run_id")
                and manifest.get("evaluation_protocol_sha256") == run.get("evaluation_protocol_sha256")
                and manifest.get("source_lineage") == source_lineage
            ):
                matching_e8.append((e8_dir, manifest))
        matching_e8.sort(key=lambda row: _artifact_sort_key(row[0], row[1]), reverse=True)
        if matching_e8:
            e8_dir, manifest = matching_e8[0]
            return e1_dir, e8_dir, protocol, run, manifest
    return None


def _matching_spark_r_bridge(
    research_dir: Path,
    source_lineage: dict[str, str],
    evaluation_run_id: Any,
    evaluation_protocol_sha256: Any,
) -> dict[str, Any] | None:
    """Expose a Spark-to-R reproduction only when its source, E8 run, and files match."""
    candidates = sorted(
        (path for path in research_dir.glob("bd09-spark-ml-r-bridge-*") if path.is_dir()),
        key=lambda path: path.name,
        reverse=True,
    )
    for bridge_dir in candidates:
        acceptance_path = bridge_dir / "acceptance.json"
        manifest = _safe_load_json(bridge_dir / "manifest.json")
        acceptance = _safe_load_json(acceptance_path)
        if not isinstance(manifest, dict) or not isinstance(acceptance, dict):
            continue
        files = manifest.get("files_sha256")
        if not isinstance(files, dict):
            continue
        if (
            acceptance.get("status") != "PASS_SPARK_FEATURES_REPLAYED_THROUGH_XGBOOST_AND_R"
            or acceptance.get("source_lineage") != source_lineage
            or manifest.get("source_lineage", {}).get("source_run_id") != source_lineage.get("source_run_id")
            or manifest.get("source_lineage", {}).get("source_data_version") != source_lineage.get("source_data_version")
            or manifest.get("source_lineage", {}).get("source_manifest_sha256") != source_lineage.get("source_manifest_sha256")
        ):
            continue
        evaluation = acceptance.get("evaluation_lineage")
        spark = acceptance.get("spark_lineage")
        checks = acceptance.get("checks")
        if (
            not isinstance(evaluation, dict)
            or not isinstance(spark, dict)
            or not isinstance(checks, dict)
            or evaluation.get("evaluation_run_id") != evaluation_run_id
            or evaluation.get("evaluation_protocol_sha256") != evaluation_protocol_sha256
            or evaluation.get("formal_protocol_lock_status") != "draft"
            or evaluation.get("test_independence_status") != "partially_exposed"
            or not all(checks.get(name) is True for name in (
                "spark_feature_rows_have_single_approved_lineage",
                "spark_features_joined_one_to_one_to_e8_membership",
                "spark_features_cover_all_labeled_e8_primary_sa_rows",
                "feature_values_match_e8_reference_within_1e-8",
                "r_uses_spark_feature_export_as_predictor_source",
                "r_a_coefficients_and_cluster_ci_match_pinned_e8",
                "frozen_xgboost_bundle_hash_matches_e1",
                "spark_features_directly_scored_by_frozen_xgboost",
                "xgboost_raw_and_calibrated_scores_match_e1",
            ))
        ):
            continue
        if checks.get("order_ids_written_to_r_input_or_outputs") is not False:
            continue
        if not all(
            _sha256_matches(bridge_dir / name, files.get(name))
            for name in ("acceptance.json", "spark_features_to_r_input.csv", "glm_associations.csv", "ml_score_parity.csv", "report.md", "sessionInfo.txt")
        ):
            continue
        repair_run_id = spark.get("repair_run_id")
        feature_run_id = spark.get("feature_run_id")
        feature_hash = spark.get("feature_artifact_sha256")
        xgb_bundle_hash = manifest.get("source_lineage", {}).get("xgb_bundle_sha256")
        xgb_parity = acceptance.get("parity", {}).get("xgboost_scores_vs_e1")
        if (
            not all(isinstance(value, str) and value for value in (repair_run_id, feature_run_id, feature_hash, xgb_bundle_hash))
            or not isinstance(xgb_parity, dict)
            or xgb_parity.get("passed") is not True
        ):
            continue
        return {
            "status": acceptance["status"],
            "source_run_id": source_lineage["source_run_id"],
            "source_data_version": source_lineage["source_data_version"],
            "source_manifest_sha256": source_lineage["source_manifest_sha256"],
            "repair_run_id": repair_run_id,
            "feature_run_id": feature_run_id,
            "feature_artifact_sha256": feature_hash,
            "xgb_bundle_sha256": xgb_bundle_hash,
            "xgboost_raw_score_max_abs_difference": xgb_parity.get("raw_score_max_absolute_difference"),
            "xgboost_calibrated_score_max_abs_difference": xgb_parity.get("calibrated_score_max_absolute_difference"),
            "xgboost_rows_compared": xgb_parity.get("rows_compared"),
            "frozen_xgboost_replay_passed": True,
            "evaluation_run_id": evaluation_run_id,
            "n_labeled": evaluation.get("n_labeled"),
            "n_clusters": evaluation.get("n_clusters"),
            "r_output_matches_e8_reference": True,
            "artifact_paths": [
                f"artifacts/v6/research/{bridge_dir.name}/report.md",
                f"artifacts/v6/research/{bridge_dir.name}/glm_associations.csv",
                f"artifacts/v6/research/{bridge_dir.name}/ml_score_parity.csv",
            ],
        }
    return None


def fetch_v6_research_dashboard(
    research_dir: Path,
    source_lineage: dict[str, str],
) -> dict[str, Any]:
    """Read E1/E8 artifacts only when they match the approved source identity."""
    required_lineage_fields = {
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    }
    if (
        not isinstance(source_lineage, dict)
        or not required_lineage_fields.issubset(source_lineage)
        or any(
            not isinstance(source_lineage.get(field), str) or not source_lineage[field].strip()
            for field in required_lineage_fields
        )
        or source_lineage.get("source_scope") != "RAW_DATASET"
        or source_lineage.get("source_stage_status") not in {"RAW_READY", "REPAIRED"}
        or source_lineage.get("source_approval_status") != "APPROVED"
        or re.fullmatch(r"[0-9a-fA-F]{64}", source_lineage.get("source_manifest_sha256", "")) is None
    ):
        return {
            "module": "v6_research",
            "available": False,
            "message": "Nguồn Olist chưa được phê duyệt hoặc thiếu lineage hợp lệ.",
            "items": [],
            "cached": False,
        }
    pair = _latest_complete_e1_e8_pair(research_dir, source_lineage)
    if pair is None:
        return {
            "module": "v6_research",
            "available": False,
            "message": "Chưa tìm thấy cặp E1/E8 V6 khớp lineage của nguồn Olist đã duyệt.",
            "items": [],
            "cached": False,
        }
    e1_dir, e8_dir, protocol, run, e8_manifest = pair
    run_path = e1_dir / "results" / "retrospective_run.json"
    metrics_raw = _read_csv_rows(e1_dir / "results" / "test_metrics.csv")
    top_k_raw = _read_csv_rows(e1_dir / "results" / "top_k.csv")
    coverage_raw = _read_csv_rows(e1_dir / "results" / "cohort_coverage.csv")
    bootstrap_raw = _read_csv_rows(e1_dir / "results" / "paired_cluster_bootstrap.csv")
    associations_raw = _read_csv_rows(e8_dir / "glm_associations.csv")
    spearman_raw = _read_csv_rows(e8_dir / "spearman_associations.csv")
    prevalence_raw = _read_csv_rows(e8_dir / "selection_prevalence.csv")

    required = [metrics_raw, top_k_raw, coverage_raw, bootstrap_raw]
    if not all(required):
        return {
            "module": "v6_research",
            "available": False,
            "message": "Chưa có đủ artifact E1/E8 V6 để dựng bảng nghiên cứu.",
            "items": [],
            "cached": False,
        }

    protocol_sha = run.get("evaluation_protocol_sha256")
    if (
        not _sha256_matches(e1_dir / "evaluation_protocol.json", protocol_sha)
        or not _sha256_matches(run_path, e8_manifest.get("retrospective_run_sha256"))
        or e8_manifest.get("evaluation_run_id") != protocol.get("run_id")
        or e8_manifest.get("evaluation_protocol_sha256") != protocol_sha
        or run.get("test_independence_status") != protocol.get("test_independence_status")
        or run.get("formal_protocol_lock_status") != protocol.get("formal_protocol_lock_status")
    ):
        return {
            "module": "v6_research",
            "available": False,
            "message": "Lineage E1/E8 không khớp; không hiển thị để tránh ghép sai run hoặc protocol.",
            "items": [],
            "cached": False,
        }

    e1_hashes = run.get("artifact_sha256", {})
    e8_hashes = e8_manifest.get("artifact_sha256", {})
    checked_hashes = {
        **{
            f"E1/{name}": _sha256_matches(e1_dir / "results" / name, e1_hashes.get(name))
            for name in ("cohort_coverage.csv", "test_metrics.csv", "top_k.csv", "paired_cluster_bootstrap.csv")
        },
        **{
            f"E8/{name}": _sha256_matches(e8_dir / name, e8_hashes.get(name))
            for name in ("glm_associations.csv", "spearman_associations.csv", "selection_prevalence.csv")
        },
    }
    invalid_hashes = [name for name, valid in checked_hashes.items() if not valid]
    if invalid_hashes:
        return {
            "module": "v6_research",
            "available": False,
            "message": f"Hash artifact không khớp manifest: {', '.join(invalid_hashes)}.",
            "items": [],
            "cached": False,
        }

    primary_metrics = {
        row.get("model"): row
        for row in metrics_raw
        if row.get("scenario") == "primary" and row.get("model")
    }
    primary_top_k = {
        row.get("model"): row
        for row in top_k_raw
        if row.get("scenario") == "primary"
        and row.get("model")
        and row.get("top_fraction") is not None
        and abs(float(row["top_fraction"]) - 0.05) < 1e-9
    }
    metric_rows: list[dict[str, Any]] = []
    model_ids = run.get("model_ids", {})
    for model_name, raw_row in primary_metrics.items():
        row = {key: _csv_value(value) for key, value in raw_row.items()}
        top_row = primary_top_k.get(model_name, {})
        metric_rows.append(
            {
                "model": model_name,
                "model_id": model_ids.get(model_name),
                "n_test": row.get("n_labeled"),
                "n_positive": row.get("n_positive"),
                "prevalence": row.get("prevalence"),
                "ap_calibrated": row.get("ap_calibrated"),
                "roc_auc": row.get("roc_auc"),
                "precision_at_5pct": _csv_value(top_row.get("precision_at_k")),
                "recall_at_5pct": _csv_value(top_row.get("recall_at_k")),
                "top_k_count": _csv_value(top_row.get("k")),
                "brier_calibrated": row.get("brier_calibrated"),
                "threshold": row.get("threshold"),
                "precision_low": row.get("precision_low"),
                "recall_low": row.get("recall_low"),
                "confusion_matrix": {
                    "true_positive": row.get("true_positive"),
                    "false_positive": row.get("false_positive"),
                    "false_negative": row.get("false_negative"),
                    "true_negative": row.get("true_negative"),
                },
            }
        )

    coverage_rows = _typed_csv_rows(coverage_raw)
    primary_coverage = next((row for row in coverage_rows if row.get("scenario") == "primary"), {})
    paired_ci = [
        row
        for row in _typed_csv_rows(bootstrap_raw)
        if row.get("model_or_contrast") == "xgboost_minus_logistic"
    ]
    primary_r_rows = [
        row
        for row in _typed_csv_rows(associations_raw)
        if row.get("scenario") == "primary"
        and row.get("dataset_slice") == "test_S_A"
        and row.get("term") in {"log2_price_plus_one", "log2_freight_plus_one", "item_count", "multi_seller"}
    ]
    primary_spearman = [
        row
        for row in _typed_csv_rows(spearman_raw)
        if row.get("scenario") == "primary"
    ]
    primary_r_dates = [
        row.get("created_on")
        for row in [*_typed_csv_rows(prevalence_raw), *primary_r_rows, *primary_spearman]
        if row.get("created_on")
    ]
    e1_artifact_prefix = f"artifacts/v6/research/{e1_dir.name}"
    e8_artifact_prefix = f"artifacts/v6/research/{e8_dir.name}"

    item = {
        "kind": "v6_research_dashboard",
        "run_id": protocol.get("run_id"),
        "e8_evaluation_run_id": e8_manifest.get("evaluation_run_id"),
        "evaluation_status": run.get("evaluation_status"),
        "analysis_scope": protocol.get("scope"),
        "formal_protocol_lock_status": protocol.get("formal_protocol_lock_status"),
        "test_independence_status": protocol.get("test_independence_status"),
        "source_lineage": source_lineage,
        "input_hashes_verified": True,
        "evaluation_protocol_sha256": run.get("evaluation_protocol_sha256"),
        "bundle_sha256": run.get("xgb_bundle_sha256"),
        "h_primary_days": protocol.get("H_primary_days"),
        "split": "test",
        "dataset_slice": "S_A",
        "observation_end": protocol.get("scenarios", {}).get("primary"),
        "label_policy": protocol.get("label_policy"),
        "population": protocol.get("population"),
        "created_on": max(primary_r_dates) if primary_r_dates else None,
        "e1_run_timestamp": run.get("generated_at_utc"),
        "e8_generated_at_utc": e8_manifest.get("generated_at_utc"),
        "sample": primary_coverage,
        "metrics": metric_rows,
        "paired_ci": paired_ci,
        "r_associations": primary_r_rows,
        "r_spearman": primary_spearman,
        "missing_r_artifacts": [
            name
            for name, rows in (
                ("glm_associations.csv", associations_raw),
                ("spearman_associations.csv", spearman_raw),
                ("selection_prevalence.csv", prevalence_raw),
            )
            if not rows
        ],
        "artifact_paths": [
            f"{e1_artifact_prefix}/evaluation_protocol.json",
            f"{e1_artifact_prefix}/results/test_metrics.csv",
            f"{e1_artifact_prefix}/results/top_k.csv",
            f"{e1_artifact_prefix}/results/paired_cluster_bootstrap.csv",
            f"{e1_artifact_prefix}/report.md",
            f"{e8_artifact_prefix}/e8_manifest.json",
            f"{e8_artifact_prefix}/glm_associations.csv",
            f"{e8_artifact_prefix}/spearman_associations.csv",
            f"{e8_artifact_prefix}/report.md",
        ],
    }
    spark_feature_bridge = _matching_spark_r_bridge(
        research_dir,
        source_lineage,
        protocol.get("run_id"),
        protocol_sha,
    )
    if spark_feature_bridge is not None:
        item["spark_feature_bridge"] = spark_feature_bridge
    return {
        "module": "v6_research",
        "available": True,
        "message": "Đã nạp artifact E1/E8 V6; đây là kết quả hồi cứu, không phải nghiệm thu độc lập.",
        "items": [item],
        "cached": False,
    }


def _expand_shap_summary_json(raw_summary: dict[str, Any], raw_validation: dict[str, Any] | None) -> list[dict[str, Any]]:
    meta_keys = ("model_id", "model_family", "shap_space", "scenario", "target", "variant", "n_test", "generated_at", "source_lineage")
    common = {k: raw_summary.get(k) for k in meta_keys if k in raw_summary}
    docs: list[dict[str, Any]] = []
    if isinstance(raw_summary.get("global_importance"), list):
        docs.append(
            {
                "doc_type": "global_importance",
                **common,
                "threshold": raw_summary.get("threshold"),
                "base_value": raw_summary.get("base_value"),
                "additivity": raw_summary.get("additivity"),
                "features": raw_summary["global_importance"],
            }
        )
    if isinstance(raw_summary.get("beeswarm_sample"), dict):
        docs.append({"doc_type": "beeswarm_sample", **common, **raw_summary["beeswarm_sample"]})
    if isinstance(raw_summary.get("dependence"), dict):
        docs.append({"doc_type": "dependence", **common, **raw_summary["dependence"]})
    if isinstance(raw_summary.get("outcome_groups"), dict):
        docs.append(
            {
                "doc_type": "outcome_groups",
                **common,
                "threshold": raw_summary.get("threshold"),
                "groups": raw_summary["outcome_groups"],
            }
        )
    if isinstance(raw_summary.get("timing_benchmark"), dict):
        docs.append({"doc_type": "timing_benchmark", **common, **raw_summary["timing_benchmark"]})
    if isinstance(raw_validation, dict):
        docs.append(raw_validation)
    return docs


async def fetch_xai_global(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
    bundle_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load SHAP summaries pinned to the active source and exact serving bundle."""
    if not isinstance(bundle_filter, dict) or not bundle_filter:
        return {
            "module": "xai", "available": False,
            "message": "Thiếu lineage nguồn và bundle serving đã duyệt cho SHAP.", "items": [],
        }

    items: list[dict[str, Any]] = []
    if db is not None:
        names = set(await db.list_collection_names())
        if "shap_summary" in names:
            async for doc in db["shap_summary"].find(
                _mongo_artifact_filter(bundle_filter),
                RESEARCH_MONGO_PROJECTIONS["shap_summary"],
                max_time_ms=max_time_ms,
            ).limit(50):
                safe_doc = sanitize_research_document("shap_summary", serialize_bson(doc))
                if safe_doc is not None:
                    items.append(safe_doc)
    if items:
        res = {
            "module": "xai", "available": True,
            "message": f"Đã nạp {len(items)} tài liệu SHAP khớp source lineage đã duyệt.",
            "items": items,
        }
        has_val = any(it.get("doc_type") == "validation_e11" for it in res["items"])
        if not has_val:
            val_json = _safe_load_json(ml_output_dir / "xai_validation.json")
            if _matches_artifact_filter(val_json, bundle_filter):
                safe_val = sanitize_research_document("shap_summary", val_json)
                if safe_val is not None:
                    res["items"].append(safe_val)
        return res

    raw_sum = _safe_load_json(ml_output_dir / "shap_summary.json")
    raw_val = _safe_load_json(ml_output_dir / "xai_validation.json")
    if _matches_artifact_filter(raw_sum, bundle_filter):
        if not _matches_artifact_filter(raw_val, bundle_filter):
            raw_val = None
        docs = [
            safe
            for doc in _expand_shap_summary_json(raw_sum, raw_val if isinstance(raw_val, dict) else None)
            if (safe := sanitize_research_document("shap_summary", doc)) is not None
        ]
        if docs:
            return {
                "module": "xai",
                "available": True,
                "message": f"Đã nạp {len(docs)} tài liệu SHAP khớp bundle từ `{ml_output_dir.name}/shap_summary.json`.",
                "items": docs,
            }
    return {
        "module": "xai", "available": False,
        "message": "Chưa có SHAP artifact khớp source, feature, repair và bundle đang duyệt; artifact legacy hoặc thiếu lineage bị ẩn.",
        "items": [],
    }


def _matches_source_lineage(document: Any, source_lineage: dict[str, str]) -> bool:
    if not isinstance(document, dict):
        return False
    lineage = document.get("source_lineage")
    return isinstance(lineage, dict) and all(lineage.get(key) == value for key, value in source_lineage.items())


def _matches_artifact_filter(document: Any, expected: dict[str, Any]) -> bool:
    return isinstance(document, dict) and all(document.get(key) == value for key, value in expected.items())


def _mongo_artifact_filter(expected: dict[str, Any]) -> dict[str, Any]:
    """Use dotted predicates for nested metadata so matching ignores embedded key order."""
    query: dict[str, Any] = {}
    for key, value in expected.items():
        if key in {"source_lineage", "feature_run_ids"} and isinstance(value, dict):
            query.update({f"{key}.{field}": item for field, item in value.items()})
        else:
            query[key] = value
    return query


async def fetch_xai_validation(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
    bundle_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load E11 SHAP cross-validation document (`H6`, `H7`, grouped permutation importance)."""
    missing_msg = "Chưa có kết quả kiểm chứng XAI E11 (chạy `04_ml/explain_eval.py`)."
    if not isinstance(bundle_filter, dict) or not bundle_filter:
        return {"module": "xai_validation", "available": False,
                "message": "Thiếu lineage nguồn và bundle serving đã duyệt cho SHAP E11.", "items": []}
    if db is not None:
        names = set(await db.list_collection_names())
        if "shap_summary" in names:
            doc = await db["shap_summary"].find_one(
                {
                    "doc_type": "validation_e11",
                    **_mongo_artifact_filter(bundle_filter),
                },
                RESEARCH_MONGO_PROJECTIONS["shap_summary"],
                max_time_ms=max_time_ms,
            )
            if doc:
                safe_doc = sanitize_research_document("shap_summary", serialize_bson(doc))
                if safe_doc is None:
                    doc = None
            if doc:
                return {
                    "module": "xai_validation",
                    "available": True,
                    "message": "Đã nạp kết quả kiểm chứng E11 từ `shap_summary`.",
                    "items": [safe_doc],
                }

    val_json = _safe_load_json(ml_output_dir / "xai_validation.json")
    if _matches_artifact_filter(val_json, bundle_filter):
        safe_val = sanitize_research_document("shap_summary", val_json)
        if safe_val is not None:
            return {
                "module": "xai_validation",
                "available": True,
                "message": "Đã nạp kết quả kiểm chứng E11 từ `xai_validation.json`.",
                "items": [safe_val],
            }
    return {
        "module": "xai_validation", "available": False,
        "message": f"{missing_msg} Artifact phải khớp source, feature, repair và bundle đang duyệt; legacy hoặc thiếu lineage bị ẩn.",
        "items": [],
    }


async def fetch_mapreduce_overview(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
    source_lineage: dict[str, str] | None = None,
    feature_run_id: str | None = None,
    repair_run_id: str | None = None,
) -> dict[str, Any]:
    """Load MapReduce outputs that match the currently approved Olist source."""
    if (
        not isinstance(source_lineage, dict)
        or not source_lineage
        or not isinstance(feature_run_id, str)
        or not feature_run_id
        or not isinstance(repair_run_id, str)
        or not repair_run_id
    ):
        return {
            "module": "mapreduce",
            "available": False,
            "message": "Thiếu lineage nguồn, feature hoặc repair đã duyệt cho MapReduce.",
            "items": [],
        }

    lineage_filter = {
        f"source_lineage.{key}": value for key, value in source_lineage.items()
    }
    lineage_filter.update({
        "feature_run_id": feature_run_id,
        "repair_run_id": repair_run_id,
    })
    bench_res = await fetch_collection_items(
        db,
        "mapreduce_benchmarks",
        "mapreduce",
        "Chưa có kết quả MapReduce (chạy `mapreduce/benchmark.py`).",
        limit=500,
        max_time_ms=max_time_ms,
        query=lineage_filter,
    )
    jobs_res = await fetch_collection_items(
        db,
        "mapreduce_results",
        "mapreduce_jobs",
        "",
        limit=50,
        max_time_ms=max_time_ms,
        query=lineage_filter,
    )

    bench_items = bench_res["items"] if bench_res["available"] else []
    job_items = jobs_res["items"] if jobs_res["available"] else []

    if not bench_items:
        mb_json = _safe_load_json(ml_output_dir / "mapreduce_benchmarks.json")
        if (
            isinstance(mb_json, dict)
            and _matches_source_lineage(mb_json, source_lineage)
            and mb_json.get("feature_run_id") == feature_run_id
            and mb_json.get("repair_run_id") == repair_run_id
        ):
            summary = mb_json.get("summary")
            runs = mb_json.get("benchmarks") or []
            if isinstance(summary, dict):
                safe_summary = sanitize_research_document("mapreduce_benchmarks", summary)
                if safe_summary is not None:
                    bench_items.append(safe_summary)
            bench_items.extend(
                safe
                for row in runs
                if (safe := sanitize_research_document("mapreduce_benchmarks", row)) is not None
            )

    if not job_items:
        mr_json = _safe_load_json(ml_output_dir / "mapreduce_results.json")
        if (
            isinstance(mr_json, dict)
            and _matches_source_lineage(mr_json, source_lineage)
            and mr_json.get("feature_run_id") == feature_run_id
            and mr_json.get("repair_run_id") == repair_run_id
            and isinstance(mr_json.get("results"), list)
        ):
            job_items = [
                safe
                for row in mr_json["results"]
                if (safe := sanitize_research_document("mapreduce_results", row)) is not None
            ]

    if not bench_items and not job_items:
        return {
            "module": "mapreduce",
            "available": False,
            "message": (
                "Chưa có kết quả MapReduce khớp source lineage đã duyệt; "
                "artifact legacy hoặc thiếu lineage bị ẩn."
            ),
            "items": [],
        }

    summary_docs = [it for it in bench_items if it.get("kind") == "summary"]
    run_docs = [it for it in bench_items if it.get("kind") != "summary"]
    parity_doc = next((j for j in job_items if j.get("job") == "PARITY"), None)
    only_jobs = [j for j in job_items if j.get("job") in {"J1", "J2", "J3", "J4"}]

    combined_items: list[dict[str, Any]] = []
    combined_items.extend(summary_docs)
    if only_jobs or parity_doc:
        combined_items.append({"kind": "mapreduce_jobs", "jobs": only_jobs, "parity": parity_doc})
    combined_items.extend(run_docs)

    return {
        "module": "mapreduce",
        "available": True,
        "message": f"Đã nạp {len(only_jobs)} tác vụ MapReduce (J1–J4) và {len(run_docs)} lượt đo hiệu năng E12.",
        "items": combined_items,
    }


R_SUMMARY_FILES = (
    "descriptive_overview.json",
    "explanatory_model_comparison.json",
    "r_model_comparison_delong.json",
    "explanatory_logit_m1_scenario_b_or.json",
)
R_MODEL_COMPARISON_FIELDS = (
    "model_family", "target", "scenario", "n_obs", "aic", "mcfadden_r2", "roc_auc", "delta_aic_vs_A",
)
R_DELONG_FIELDS = (
    "comparison_id", "context", "auc_a", "auc_b", "auc_diff", "z_stat", "p_value", "p_value_holm",
)
R_ODDS_RATIO_FIELDS = ("term", "odds_ratio", "or_ci_low_95", "or_ci_high_95", "p_value")


def _sanitize_r_scalar(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, (str, bool, int)):
        return value[:256] if isinstance(value, str) else value
    if isinstance(value, float) and math.isfinite(value):
        return value
    return None


def _sanitize_r_row(value: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {
        field: safe_value
        for field in fields
        if (safe_value := _sanitize_r_scalar(value.get(field))) is not None
    }


def _sanitize_r_rows(value: Any, fields: tuple[str, ...], limit: int = 200) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    rows = [_sanitize_r_row(row, fields) for row in value[:limit]]
    return [row for row in rows if row]


def list_r_outputs(r_tables_dir: Path) -> dict[str, Any]:
    if not r_tables_dir.is_dir():
        return {
            "module": "r_analysis",
            "available": False,
            "message": "Chưa có kết quả thống kê R trong `03_r_analysis/tables/` (kế hoạch Tuần 5–6).",
            "items": [],
        }
    overview = _safe_load_json(r_tables_dir / "descriptive_overview.json")
    model_comp = _safe_load_json(r_tables_dir / "explanatory_model_comparison.json")
    delong_comp = _safe_load_json(r_tables_dir / "r_model_comparison_delong.json")
    logit_b = _safe_load_json(r_tables_dir / "explanatory_logit_m1_scenario_b_or.json")
    logit_b_m1 = [
        row
        for row in logit_b
        if isinstance(row, dict)
        and row.get("model_family") == "logistic_glm"
        and row.get("target") == "low_score_m1"
        and row.get("scenario") == "B"
    ] if isinstance(logit_b, list) else []
    top_or = [
        row
        for row in _sanitize_r_rows(logit_b_m1, R_ODDS_RATIO_FIELDS)
        if row.get("term") != "(Intercept)"
        and not str(row.get("term", "")).startswith("category_grouped")
    ][:12]

    safe_overview = _sanitize_r_row(
        overview,
        (
            "total_orders", "reviewed_orders", "missing_review_orders", "low_score_m1_rate_pct",
            "low_score_m0_rate_pct", "late_rate_pct", "same_state_rate_pct",
        ),
    )
    safe_model_comp = _sanitize_r_rows(model_comp, R_MODEL_COMPARISON_FIELDS)
    safe_delong_comp = _sanitize_r_rows(delong_comp, R_DELONG_FIELDS)
    has_summary = bool(safe_overview or safe_model_comp or safe_delong_comp or top_or)
    items: list[dict[str, Any]] = []
    if has_summary:
        items.insert(
            0,
            {
                "kind": "summary",
                "descriptive_overview": safe_overview,
                "model_comparison": safe_model_comp,
                "delong_comparison": safe_delong_comp,
                "top_odds_ratios_b": top_or,
                "evidence_status": "LEGACY_UNVERIFIED",
            },
        )
    available_file_count = sum((r_tables_dir / name).is_file() for name in R_SUMMARY_FILES)
    return {
        "module": "r_analysis",
        "available": has_summary,
        "message": (
            f"Đã tổng hợp {available_file_count} đầu ra R được hỗ trợ; đây là artifact legacy, lineage chưa xác minh."
            if has_summary
            else "Chưa có đầu ra R được hỗ trợ trong `03_r_analysis/tables/`."
        ),
        "items": items,
    }


def _read_batch_csv(content: bytes | None, fields: tuple[str, ...]) -> list[dict[str, Any]] | None:
    if content is None:
        return None
    try:
        handle = io.StringIO(content.decode("utf-8-sig"), newline="")
        reader = csv.DictReader(handle, strict=True)
        if (
            not reader.fieldnames
            or len(reader.fieldnames) != len(set(reader.fieldnames))
            or not set(fields).issubset(reader.fieldnames)
        ):
            return None
        rows = []
        for row in reader:
            if None in row or any(row.get(field) is None for field in fields):
                return None
            if len(rows) < 120:
                rows.append({field: row.get(field) for field in fields})
        return rows
    except (UnicodeDecodeError, csv.Error):
        return None


def _optional_number(value: Any, *, integer: bool = False) -> int | float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if integer:
        return int(number) if number.is_integer() else None
    return number


def list_commerce_batch_report(output_dir: Path) -> dict[str, Any]:
    """Read the newest complete Commerce batch and expose only allowlisted aggregates."""
    unavailable = {
        "available": False,
        "message": "Chưa có kết quả PySpark/R Commerce batch.",
        "run_id": None,
        "generated_at": None,
        "cohort_month_timezone": None,
        "source_integrity": None,
        "online_quality_status": "NOT_EVALUABLE_YET",
        "risk_coverage": None,
        "label_maturity": None,
        "drift_protocol": None,
        "monthly_kpis": [],
        "feature_coverage_by_month": [],
        "feature_drift_by_month": [],
        "score_operations_by_month": [],
        "review_delay_by_month": [],
        "r_report_available": False,
    }
    if not output_dir.is_dir():
        return unavailable

    runs: list[tuple[str, Path, dict[str, Any], bytes]] = []
    try:
        children = list(output_dir.iterdir())
    except OSError:
        return unavailable
    for child in children:
        if not child.is_dir():
            continue
        try:
            manifest_bytes = (child / "run_manifest.json").read_bytes()
            manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(manifest, dict) and manifest.get("run_id") == child.name:
            runs.append((str(manifest.get("generated_at") or ""), child, manifest, manifest_bytes))
    if not runs:
        return unavailable

    _, run_dir, manifest, manifest_bytes = max(runs, key=lambda item: (item[0], item[1].name))
    risk = _safe_load_json(run_dir / "risk_coverage.json")
    maturity = _safe_load_json(run_dir / "label_maturity.json")
    risk = risk if isinstance(risk, dict) else {}
    maturity = maturity if isinstance(maturity, dict) else {}
    drift = manifest.get("drift_protocol")
    drift = drift if isinstance(drift, dict) else {}
    cohort_month_timezone = manifest.get("cohort_month_timezone")
    raw_source_integrity = manifest.get("source_integrity")
    source_integrity = {
        "invalid_source_system_placed_orders": _optional_number(
            raw_source_integrity.get("invalid_source_system_placed_orders"), integer=True
        ),
        "ambiguous_order_snapshot_placed_orders": _optional_number(
            raw_source_integrity.get("ambiguous_order_snapshot_placed_orders"), integer=True
        ),
        "invalid_placed_timestamp_orders": _optional_number(
            raw_source_integrity.get("invalid_placed_timestamp_orders"), integer=True
        ),
        "unknown_input_kind_placed_orders": _optional_number(
            raw_source_integrity.get("unknown_input_kind_placed_orders"), integer=True
        ),
    } if isinstance(raw_source_integrity, dict) else None
    current_cohort_protocol = (
        drift.get("version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION
        and drift.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
        and cohort_month_timezone == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
    )

    r_outputs = (
        "commerce_kpi_by_month.csv",
        "commerce_feature_coverage_by_month.csv",
        "commerce_feature_drift_by_month.csv",
        "commerce_score_operations_by_month.csv",
        "commerce_review_delay_by_month.csv",
        "commerce_kpi_by_input_kind.csv",
        "r_report_status.txt",
        "r_sessionInfo.txt",
    )
    marker_path = run_dir / "r_complete.txt"
    try:
        marker_lines = marker_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        marker_lines = []
    marker_values: dict[str, str] = {}
    marker_outputs: list[str] = []
    marker_hashes: dict[str, str] = {}
    marker_is_unambiguous = True
    for line in marker_lines:
        if line.startswith("output="):
            marker_outputs.append(line.removeprefix("output="))
        elif line.startswith("output_sha256="):
            filename, separator, digest = line.removeprefix("output_sha256=").partition(":")
            if not separator or filename in marker_hashes:
                marker_is_unambiguous = False
            else:
                marker_hashes[filename] = digest
        elif "=" in line:
            key, value = line.split("=", 1)
            if key in marker_values:
                marker_is_unambiguous = False
            marker_values[key] = value
        else:
            marker_is_unambiguous = False
    marker_metadata_matches = (
        marker_is_unambiguous
        and set(marker_values) == {
            "status", "run_id", "protocol_version", "cohort_month_timezone", "manifest_sha256"
        }
        and marker_values.get("status") == "COMPLETE"
        and marker_values.get("run_id") == run_dir.name
        and marker_values.get("protocol_version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION
        and marker_values.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
        and re.fullmatch(r"[0-9a-f]{64}", marker_values.get("manifest_sha256", "")) is not None
        and hashlib.sha256(manifest_bytes).hexdigest() == marker_values.get("manifest_sha256")
        and marker_outputs == list(r_outputs)
        and set(marker_hashes) == set(r_outputs)
        and all(re.fullmatch(r"[0-9a-f]{64}", marker_hashes[name]) for name in r_outputs)
    )
    r_output_bytes: dict[str, bytes] = {}
    if marker_metadata_matches:
        try:
            r_output_bytes = {filename: (run_dir / filename).read_bytes() for filename in r_outputs}
        except OSError:
            r_output_bytes = {}
    r_outputs_match = (
        marker_metadata_matches
        and len(r_output_bytes) == len(r_outputs)
        and all(
            hashlib.sha256(r_output_bytes[filename]).hexdigest() == marker_hashes[filename]
            for filename in r_outputs
        )
    )
    r_csv_fields = {
        "commerce_kpi_by_month.csv": (
            "period", "input_kind", "metric", "numerator", "denominator", "rate", "interpretation",
        ),
        "commerce_feature_coverage_by_month.csv": (
            "placed_month", "input_kind", "placed_orders", "complete_core_snapshots",
            "missing_or_invalid_zip_prefix", "unsupported_customer_state", "unsupported_currency",
            "invalid_delivery_estimate", "outside_reference_range_orders", "reference_baseline",
            "complete_snapshot_rate", "coverage_interpretation", "drift_status",
        ),
        "commerce_feature_drift_by_month.csv": (
            "placed_month", "input_kind", "cohort_month_timezone", "reference_baseline", "reference_status",
            "protocol_version", "feature", "feature_type", "metric_status", "eligibility_reason",
            "n_cohort", "n_reference", "psi", "smd", "smd_status", "bin_count", "smoothing_alpha",
            "interpretation",
        ),
        "commerce_score_operations_by_month.csv": (
            "placed_month", "input_kind", "placed_orders", "assessed_orders", "scored_orders",
            "unavailable_orders", "latency_observed_orders", "mean_order_to_assessment_seconds",
            "median_order_to_assessment_seconds", "p90_order_to_assessment_seconds", "score_coverage",
            "availability_interpretation", "latency_interpretation",
        ),
        "commerce_review_delay_by_month.csv": (
            "placed_month", "input_kind", "valid_review_delay_orders", "reviews_within_horizon",
            "mean_review_delay_days", "median_review_delay_days", "p90_review_delay_days", "interpretation",
        ),
        "commerce_kpi_by_input_kind.csv": (
            "period", "input_kind", "metric", "numerator", "denominator", "rate", "interpretation",
        ),
    }
    r_csv_rows = {
        filename: _read_batch_csv(r_output_bytes.get(filename), fields)
        for filename, fields in r_csv_fields.items()
    }
    r_csv_schemas_valid = all(rows is not None for rows in r_csv_rows.values())
    r_report_available = current_cohort_protocol and r_outputs_match and r_csv_schemas_valid
    if not r_report_available:
        r_output_bytes = {}

    monthly_kpis = []
    for row in (r_csv_rows["commerce_kpi_by_month.csv"] or []) if r_report_available else []:
        monthly_kpis.append({
            **row,
            "numerator": _optional_number(row["numerator"], integer=True),
            "denominator": _optional_number(row["denominator"], integer=True),
            "rate": _optional_number(row["rate"]),
        })

    feature_coverage = []
    for row in (r_csv_rows["commerce_feature_coverage_by_month.csv"] or []) if r_report_available else []:
        feature_coverage.append({
            **row,
            **{
                field: _optional_number(row[field], integer=True)
                for field in (
                    "placed_orders", "complete_core_snapshots", "missing_or_invalid_zip_prefix",
                    "unsupported_customer_state", "unsupported_currency", "invalid_delivery_estimate",
                    "outside_reference_range_orders",
                )
            },
            "complete_snapshot_rate": _optional_number(row["complete_snapshot_rate"]),
        })

    feature_drift = []
    for row in (r_csv_rows["commerce_feature_drift_by_month.csv"] or []) if r_report_available else []:
        feature_drift.append({
            **row,
            **{
                field: _optional_number(row[field], integer=True)
                for field in ("n_cohort", "n_reference", "bin_count")
            },
            **{
                field: _optional_number(row[field])
                for field in ("psi", "smd", "smoothing_alpha")
            },
        })

    score_operations = []
    for row in (r_csv_rows["commerce_score_operations_by_month.csv"] or []) if r_report_available else []:
        score_operations.append({
            **row,
            **{
                field: _optional_number(row[field], integer=True)
                for field in (
                    "placed_orders", "assessed_orders", "scored_orders", "unavailable_orders",
                    "latency_observed_orders",
                )
            },
            **{
                field: _optional_number(row[field])
                for field in (
                    "mean_order_to_assessment_seconds", "median_order_to_assessment_seconds",
                    "p90_order_to_assessment_seconds", "score_coverage",
                )
            },
        })

    review_delays = []
    for row in (r_csv_rows["commerce_review_delay_by_month.csv"] or []) if r_report_available else []:
        review_delays.append({
            **row,
            "valid_review_delay_orders": _optional_number(row["valid_review_delay_orders"], integer=True),
            "reviews_within_horizon": _optional_number(row["reviews_within_horizon"], integer=True),
            "mean_review_delay_days": _optional_number(row["mean_review_delay_days"]),
            "median_review_delay_days": _optional_number(row["median_review_delay_days"]),
            "p90_review_delay_days": _optional_number(row["p90_review_delay_days"]),
        })

    risk_summary = {
        key: risk.get(key)
        for key in (
            "commerce_placed_orders", "assessed_orders", "unassessed_orders",
            "experimental_scored_orders", "unavailable_orders", "score_coverage", "evidence_counts",
            "scope_input_kind", "by_input_kind",
        )
    }
    maturity_summary = {
        key: maturity.get(key)
        for key in (
            "as_of", "horizon_days", "commerce_placed_orders", "matured_orders",
            "eligible_review_labels", "matured_without_eligible_review", "not_yet_matured_orders",
            "scope_input_kind", "by_input_kind", "excluded_technical_fixture_labels",
        )
    }
    reference = manifest.get("reference_baseline")
    approval = drift.get("approval_record") if isinstance(drift, dict) else None
    approved_kinds = drift.get("approved_input_kinds", []) if isinstance(drift, dict) else []
    source_lineage_fields = (
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    )
    source_lineage = reference.get("source_lineage") if isinstance(reference, dict) else None
    source_calendar = reference.get("source_calendar_compatibility") if isinstance(reference, dict) else None
    reference_sha256 = reference.get("sha256") if isinstance(reference, dict) else None
    source_calendar_is_valid = (
        isinstance(source_calendar, dict)
        and source_calendar.get("status") == "VERIFIED"
        and source_calendar.get("source_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
        and source_calendar.get("purchase_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
        and source_calendar.get("timestamp_policy") == COMMERCE_REFERENCE_CALENDAR_POLICY
        and isinstance(source_calendar.get("evidence_ref"), str)
        and bool(source_calendar["evidence_ref"].strip())
        and isinstance(source_calendar.get("evidence_artifact"), str)
        and bool(source_calendar["evidence_artifact"].strip())
        and Path(source_calendar["evidence_artifact"]).name == source_calendar["evidence_artifact"]
        and "/" not in source_calendar["evidence_artifact"]
        and "\\" not in source_calendar["evidence_artifact"]
        and isinstance(source_calendar.get("evidence_sha256"), str)
        and re.fullmatch(r"[0-9a-fA-F]{64}", source_calendar["evidence_sha256"]) is not None
    )
    reference_is_valid = (
        isinstance(reference, dict)
        and reference.get("reference_id") == "G0_H60_TRAIN_S_A_DISTRIBUTION_V3"
        and reference.get("status") == "DRAFT_REFERENCE"
        and isinstance(reference_sha256, str)
        and re.fullmatch(r"[0-9a-fA-F]{64}", reference_sha256) is not None
        and source_calendar_is_valid
    )
    reference_source_lineage = None
    source_lineage_is_valid = False
    if (
        isinstance(source_lineage, dict)
        and all(isinstance(source_lineage.get(key), str) and source_lineage[key].strip() for key in source_lineage_fields)
        and source_lineage.get("source_scope") == "RAW_DATASET"
        and source_lineage.get("source_stage_status") in {"RAW_READY", "REPAIRED"}
        and source_lineage.get("source_approval_status") == "APPROVED"
        and re.fullmatch(r"[0-9a-fA-F]{64}", source_lineage["source_manifest_sha256"]) is not None
    ):
        reference_source_lineage = {key: source_lineage[key] for key in source_lineage_fields}
        source_lineage_is_valid = True
    approved_kinds_are_valid = (
        isinstance(approved_kinds, list)
        and all(isinstance(kind, str) for kind in approved_kinds)
        and approved_kinds in ([], ["COMMERCE_DEMO"])
    )
    approval_is_valid = False
    if approval is None:
        approval_is_valid = approved_kinds == []
    elif isinstance(approval, dict):
        approval_is_valid = (
            approved_kinds == ["COMMERCE_DEMO"]
            and isinstance(approval.get("approval_id"), str)
            and bool(approval["approval_id"].strip())
            and isinstance(approval.get("reviewed_at"), str)
            and bool(approval["reviewed_at"].strip())
            and isinstance(approval.get("sha256"), str)
            and re.fullmatch(r"[0-9a-fA-F]{64}", approval["sha256"]) is not None
            and approval.get("reference_sha256") == reference_sha256
            and approval.get("protocol_version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION
            and approval.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE
        )
    provenance_status = "LEGACY_LINEAGE_UNAVAILABLE"
    if drift.get("version") == "E19_COMMERCE_DRIFT_V2":
        provenance_status = "LEGACY_TIMEZONE_UNSPECIFIED"
    elif drift.get("version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION:
        provenance_status = (
            "APPROVED"
            if current_cohort_protocol and reference_is_valid and source_lineage_is_valid
            and approved_kinds_are_valid and approval_is_valid
            else "INVALID"
        )
    elif drift.get("version") != "E19_COMMERCE_DRIFT_V1":
        provenance_status = "INVALID"
    if provenance_status != "APPROVED":
        reference_source_lineage = None
        feature_drift = []
        for row in feature_coverage:
            row["outside_reference_range_orders"] = None
            row["reference_baseline"] = None
            row["drift_status"] = "REFERENCE_PROVENANCE_UNAVAILABLE"
    else:
        approved_kind_set = set(approved_kinds)
        for row in feature_coverage:
            if row.get("input_kind") not in approved_kind_set:
                row["outside_reference_range_orders"] = None
                row["reference_baseline"] = None
                row["drift_status"] = (
                    "EXCLUDED_SIMULATED"
                    if row.get("input_kind") == "SIMULATED_INPUT"
                    else "PROVENANCE_NOT_APPROVED"
                )
        for row in feature_drift:
            if row.get("input_kind") not in approved_kind_set:
                row["metric_status"] = (
                    "EXCLUDED_SIMULATED"
                    if row.get("input_kind") == "SIMULATED_INPUT"
                    else "PROVENANCE_NOT_APPROVED"
                )
                row["eligibility_reason"] = row["metric_status"]
                row["psi"] = None
                row["smd"] = None
    safe_approved_kinds = approved_kinds if provenance_status == "APPROVED" and approved_kinds else []
    safe_approval = approval if provenance_status == "APPROVED" and isinstance(approval, dict) else None
    drift_protocol = {
        "version": drift.get("version"),
        "status": drift.get("status"),
        "cohort_month_timezone": drift.get("cohort_month_timezone"),
        "minimum_complete_cohort_n": drift.get("minimum_complete_cohort_n"),
        "reference_provenance_status": provenance_status,
        "approved_input_kinds": safe_approved_kinds,
        "approval_record": {
            key: safe_approval[key]
            for key in (
                "approval_id", "reviewed_at", "sha256", "reference_sha256",
                "protocol_version", "cohort_month_timezone",
            )
            if isinstance(safe_approval, dict) and isinstance(safe_approval.get(key), str)
        } if isinstance(safe_approval, dict) else None,
        "reference_id": reference.get("reference_id") if isinstance(reference, dict) else None,
        "reference_status": reference.get("status") if isinstance(reference, dict) else None,
        "reference_sha256": reference_sha256,
        "reference_source_lineage": reference_source_lineage,
        "reference_source_calendar_compatibility": (
            {
                key: source_calendar[key]
                for key in (
                    "status", "source_timezone", "purchase_month_timezone", "timestamp_policy",
                    "evidence_ref", "evidence_artifact", "evidence_sha256",
                )
            }
            if source_calendar_is_valid else None
        ),
    }
    return {
        "available": True,
        "message": "Đã nạp kết quả aggregate-only từ Commerce batch.",
        "run_id": run_dir.name,
        "generated_at": manifest.get("generated_at"),
        "cohort_month_timezone": cohort_month_timezone,
        "source_integrity": source_integrity,
        "online_quality_status": "NOT_EVALUABLE_YET",
        "risk_coverage": risk_summary,
        "label_maturity": maturity_summary,
        "drift_protocol": drift_protocol,
        "monthly_kpis": monthly_kpis,
        "feature_coverage_by_month": feature_coverage,
        "feature_drift_by_month": feature_drift,
        "score_operations_by_month": score_operations,
        "review_delay_by_month": review_delays,
        "r_report_available": r_report_available,
    }


def resolve_or_load_bundle(
    models_dir: Path,
    app_bundle: ServingBundle | None = None,
) -> ServingBundle | None:
    """Use lifespan-loaded bundle, or lazily load if `models_dir` was populated later."""
    if app_bundle is not None:
        return app_bundle
    return load_serving_bundle(models_dir)


def predict_what_if(
    models_dir: Path,
    payload: PredictRequest,
    bundle: ServingBundle | None = None,
) -> dict[str, Any]:
    """Run live risk scoring + grouped SHAP, or return ready status if model is untrained."""
    active_bundle = resolve_or_load_bundle(models_dir, bundle)
    if active_bundle is None:
        return {
            "model_loaded": False,
            "risk_score": None,
            "alert": None,
            "threshold": None,
            "message": (
                "Chưa có mô hình phục vụ trong `04_ml/models/` (đã chuẩn bị sẵn sàng; "
                "chạy `04_ml/train_spark.py` / `04_ml/train_serving.py` để huấn luyện)."
            ),
            "shap_contributions": [],
        }
    return predict_record_with_shap(active_bundle, payload)


async def explain_single_order(
    db: AsyncDatabase,
    order_id: str,
    models_dir: Path,
    bundle: ServingBundle | None = None,
    max_time_ms: int = 10_000,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Explain one order using precomputed `shap_values` or live Scenario A serving model."""
    context = source_context or await resolve_approved_source_context(db, "auto")
    lineage_filter = source_lineage_filter(context, "feature")
    active_bundle = bundle
    if active_bundle is None:
        import anyio

        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, models_dir)
    bundle_filter = (
        serving_bundle_shap_filter(active_bundle, context)
        if active_bundle is not None
        else None
    )
    if active_bundle is None or bundle_filter is None:
        return {
            "module": "explain_order",
            "available": False,
            "message": (
                f"Chưa có model bundle gắn với source/feature/repair generation đang duyệt "
                f"để giải thích đơn `{order_id}`."
            ),
            "items": [],
        }

    names = set(await db.list_collection_names())
    if "shap_values" in names:
        doc = await db["shap_values"].find_one(
            {"$and": [{"order_id": order_id}, lineage_filter, bundle_filter]},
            SHAP_ORDER_PROJECTION,
            max_time_ms=max_time_ms,
        )
        if doc:
            serialized_doc = serialize_bson(doc)
            if (
                "shap_contributions" not in serialized_doc
                and isinstance(serialized_doc.get("contributions"), list)
            ):
                serialized_doc["shap_contributions"] = serialized_doc["contributions"]
            return {
                "module": "explain_order",
                "available": True,
                "message": f"Đã nạp giải thích SHAP tính sẵn cho đơn `{order_id}`.",
                "items": [{"source": "shap_values", **serialized_doc}],
            }

    feat_coll = context["feature_output_collection"]
    feat_doc = await db[feat_coll].find_one(
        {
            "$and": [
                {"$or": [{"_id": order_id}, {"order_id": order_id}]},
                lineage_filter,
            ]
        },
        {"_id": 0},
        max_time_ms=max_time_ms,
    )
    if feat_doc is None:
        return {
            "module": "explain_order",
            "available": False,
            "message": f"Không tìm thấy đặc trưng của đơn `{order_id}` trong `{feat_coll}`.",
            "items": [],
        }

    import anyio

    res = await anyio.to_thread.run_sync(predict_record_with_shap, active_bundle, feat_doc)
    return {
        "module": "explain_order",
        "available": True,
        "message": res["message"],
        "items": [{"order_id": order_id, "source": "live_serving_model", **res}],
    }


async def _fetch_json_artifact_doc(
    db: AsyncDatabase,
    *,
    collection_name: str,
    json_path: Path,
    module_label: str,
    loaded_mongo_msg: str,
    loaded_json_msg: str,
    missing_message: str,
    max_time_ms: int = 10_000,
    source_lineage: dict[str, str] | None = None,
    feature_run_id: str | None = None,
    repair_run_id: str | None = None,
) -> dict[str, Any]:
    """Load an allowlisted research artifact from MongoDB or local JSON."""
    projection = RESEARCH_MONGO_PROJECTIONS.get(collection_name)
    if projection is None:
        return {
            "module": module_label,
            "available": False,
            "message": "Collection chưa có Research field allowlist.",
            "items": [],
        }
    lineage_filter: dict[str, Any] = {}
    if source_lineage is not None:
        if (
            not source_lineage
            or not isinstance(feature_run_id, str)
            or not feature_run_id
            or not isinstance(repair_run_id, str)
            or not repair_run_id
        ):
            return {
                "module": module_label,
                "available": False,
                "message": "Thiếu lineage nguồn, feature hoặc repair đã duyệt cho artifact.",
                "items": [],
            }
        lineage_filter = {
            **{f"source_lineage.{key}": value for key, value in source_lineage.items()},
            "feature_run_id": feature_run_id,
            "repair_run_id": repair_run_id,
        }

    if db is not None:
        names = set(await db.list_collection_names())
        if collection_name in names:
            docs = []
            async for doc in db[collection_name].find(
                lineage_filter, projection, max_time_ms=max_time_ms
            ).limit(50):
                safe_doc = sanitize_research_document(collection_name, serialize_bson(doc))
                if safe_doc is not None:
                    docs.append(safe_doc)
            if docs:
                return {
                    "module": module_label,
                    "available": True,
                    "message": loaded_mongo_msg,
                    "items": docs,
                }

    payload = _safe_load_json(json_path)
    if source_lineage is not None and not isinstance(payload, dict):
        payload = None
    if isinstance(payload, dict):
        if source_lineage is not None and (
            not _matches_source_lineage(payload, source_lineage)
            or payload.get("feature_run_id") != feature_run_id
            or payload.get("repair_run_id") != repair_run_id
        ):
            payload = None
    if isinstance(payload, dict):
        safe_payload = sanitize_research_document(collection_name, payload)
        if safe_payload is None:
            payload = None
        else:
            return {
                "module": module_label,
                "available": True,
                "message": loaded_json_msg,
                "items": [safe_payload],
            }
    if isinstance(payload, list) and payload:
        safe_items = [
            safe
            for row in payload
            if (safe := sanitize_research_document(collection_name, row)) is not None
        ]
        if safe_items:
            return {
                "module": module_label,
                "available": True,
                "message": loaded_json_msg,
                "items": safe_items,
            }
    return {
        "module": module_label,
        "available": False,
        "message": missing_message,
        "items": [],
    }


async def fetch_week7_experiments(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
    source_lineage: dict[str, str] | None = None,
    feature_run_id: str | None = None,
    repair_run_id: str | None = None,
) -> dict[str, Any]:
    """Load Week 7 E3/E4/E6/E7 experiment results from `week7_experiments` or JSON."""
    return await _fetch_json_artifact_doc(
        db,
        collection_name="week7_experiments",
        json_path=ml_output_dir / "week7_ml_experiments.json",
        module_label="week7_experiments",
        loaded_mongo_msg="Đã nạp thực nghiệm Tuần 7 (E3, E4, E6, E7) từ `week7_experiments`.",
        loaded_json_msg="Đã nạp thực nghiệm Tuần 7 (E3, E4, E6, E7) từ `week7_ml_experiments.json`.",
        missing_message="Chưa có dữ liệu thực nghiệm Tuần 7 (chạy `04_ml/run_week7_experiments.py --write-mongo`).",
        max_time_ms=max_time_ms,
        source_lineage=source_lineage,
        feature_run_id=feature_run_id,
        repair_run_id=repair_run_id,
    )


def _load_lineage_pinned_v6_artifact(
    research_dir: Path,
    artifact_dir_name: str,
    experiment_name: str,
    source_lineage: dict[str, str],
    required_outputs: tuple[str, ...],
) -> tuple[Path, dict[str, Any]] | None:
    """Load an immutable V6 artifact only when its manifest, lineage and output hashes match."""
    folder = research_dir / artifact_dir_name
    manifest = _safe_load_json(folder / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or manifest.get("experiment") != experiment_name
        or manifest.get("source_lineage") != source_lineage
    ):
        return None
    output_hashes = manifest.get("outputs_sha256")
    if not isinstance(output_hashes, dict):
        return None
    for filename in required_outputs:
        # Required output names are fixed by code; reject any manifest path traversal.
        if Path(filename).name != filename or not _sha256_matches(folder / filename, output_hashes.get(filename)):
            return None
    return folder, manifest


def fetch_v6_e3_retrospective(research_dir: Path, source_lineage: dict[str, str]) -> dict[str, Any]:
    """Expose only aggregate, hash-verified E3 retrospective results for the approved lineage."""
    module = "e3_retrospective"
    folder_name = "e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
    required = ("e3_summary.json", "e3_retrospective_group_metrics.csv", "e3_retrospective_cluster_ci.csv")
    pinned = _load_lineage_pinned_v6_artifact(
        research_dir, folder_name, "E3_V6_RETROSPECTIVE", source_lineage, required,
    )
    if pinned is None:
        return {
            "module": module,
            "available": False,
            "message": "Chưa có E3 retrospective artifact khớp nguồn Olist đã duyệt hoặc hash không hợp lệ.",
            "items": [],
        }
    folder, manifest = pinned
    summary = _safe_load_json(folder / "e3_summary.json")
    if (
        not isinstance(summary, dict)
        or summary.get("status") != "RETROSPECTIVE_OBSERVATION_PROXY"
        or summary.get("source_lineage") != source_lineage
        or summary.get("test_independence_status") != "partially_exposed"
    ):
        return {"module": module, "available": False,
                "message": "E3 artifact không thỏa trạng thái retrospective đã đăng ký.", "items": []}

    raw_groups = _read_csv_rows(folder / "e3_retrospective_group_metrics.csv")
    raw_intervals = _read_csv_rows(folder / "e3_retrospective_cluster_ci.csv")
    if not raw_groups or not raw_intervals:
        return {"module": module, "available": False,
                "message": "E3 artifact thiếu bảng metric hoặc khoảng tin cậy.", "items": []}

    group_fields = (
        "variant", "kind", "group", "reference_variant", "n_orders", "n_positive", "prevalence",
        "average_precision", "recall_at_5pct", "precision_at_5pct", "delta_ap_vs_reference",
        "test_independence_status",
    )
    groups = [
        {key: _csv_value(row.get(key)) for key in group_fields if key in row}
        for row in raw_groups
    ]
    interval_fields = (
        "contrast", "left_variant", "right_variant", "metric", "delta", "ci95_lower", "ci95_upper",
        "n_clusters", "n_orders", "bootstrap_draws_used",
    )
    intervals = [
        {key: _csv_value(row.get(key)) for key in interval_fields if key in row}
        for row in raw_intervals
        if row.get("metric") == "ap"
    ]
    cohort = summary.get("test_cohort") if isinstance(summary.get("test_cohort"), dict) else {}
    audit = summary.get("e1_a_core_score_reproduction") if isinstance(summary.get("e1_a_core_score_reproduction"), dict) else {}
    item = {
        "experiment": "E3_V6_RETROSPECTIVE",
        "status": "RETROSPECTIVE_OBSERVATION_PROXY",
        "evidence_scope": "RETROSPECTIVE_ONLY",
        "H_primary_days": summary.get("H_primary_days"),
        "formal_protocol_lock_status": summary.get("formal_protocol_lock_status"),
        "test_independence_status": summary.get("test_independence_status"),
        "cohort": {
            key: cohort.get(key)
            for key in ("n_orders", "n_positive", "n_negative", "prevalence", "scenario")
            if key in cohort
        },
        "candidate_selection": summary.get("candidate_selection"),
        "a_core_score_reproduction": {
            key: audit.get(key) for key in ("rows", "max_abs_raw_score_difference") if key in audit
        },
        "groups": groups,
        "ap_cluster_intervals": intervals,
        "bootstrap": {
            key: summary.get("bootstrap", {}).get(key)
            for key in ("samples_requested", "seed", "n_clusters")
            if isinstance(summary.get("bootstrap"), dict) and key in summary["bootstrap"]
        },
        "artifact_manifest_sha256": hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
        "artifact_generated_at_utc": manifest.get("generated_at_utc"),
        "warning": "Test đã partially_exposed; đây không phải validation độc lập. A_extended có thuộc tính catalog/địa lý dạng snapshot.",
    }
    return {
        "module": module,
        "available": True,
        "message": "Đã nạp E3 retrospective; lineage và các bảng tổng hợp đã khớp hash. Chỉ diễn giải như kết quả hồi cứu.",
        "items": [item],
    }


def fetch_v6_e11_seed_stability(research_dir: Path, source_lineage: dict[str, str]) -> dict[str, Any]:
    """Expose aggregate E11 seed-stability results from train/val_tune only."""
    module = "e11_seed_stability"
    folder_name = "e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
    required = ("e11_summary.json", "e11_group_importance_stability.csv")
    pinned = _load_lineage_pinned_v6_artifact(
        research_dir, folder_name, "E11_SHAP_SEED_STABILITY", source_lineage, required,
    )
    if pinned is None:
        return {
            "module": module,
            "available": False,
            "message": "Chưa có E11 seed-stability artifact khớp nguồn Olist đã duyệt hoặc hash không hợp lệ.",
            "items": [],
        }
    folder, manifest = pinned
    summary = _safe_load_json(folder / "e11_summary.json")
    if (
        not isinstance(summary, dict)
        or summary.get("status") != "DEVELOPMENT_ONLY"
        or summary.get("source_lineage") != source_lineage
        or summary.get("test_labels_read") is not False
        or summary.get("test_metrics_computed") is not False
    ):
        return {"module": module, "available": False,
                "message": "E11 artifact không thỏa điều kiện development-only.", "items": []}

    raw_groups = _read_csv_rows(folder / "e11_group_importance_stability.csv")
    if not raw_groups:
        return {"module": module, "available": False,
                "message": "E11 artifact thiếu bảng grouped SHAP stability.", "items": []}
    group_fields = ("group", "mean_group_shap", "sd_group_shap", "min_group_shap", "max_group_shap",
                    "mean_rank", "min_rank", "max_rank")
    groups = [{key: _csv_value(row.get(key)) for key in group_fields if key in row} for row in raw_groups]
    item = {
        "experiment": "E11_SHAP_SEED_STABILITY",
        "status": "DEVELOPMENT_ONLY",
        "evidence_scope": "TRAIN_VAL_TUNE_ONLY",
        "H_primary_days": summary.get("H_primary_days"),
        "protocol_lock_status": summary.get("protocol_lock_status"),
        "test_independence_status": summary.get("test_independence_status"),
        "test_labels_read": False,
        "test_metrics_computed": False,
        "seeds": summary.get("seeds"),
        "val_tune_ap": summary.get("val_tune_ap"),
        "rank_stability": summary.get("rank_stability"),
        "shap": summary.get("shap"),
        "groups": groups,
        "artifact_manifest_sha256": hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
        "artifact_generated_at_utc": manifest.get("generated_at_utc"),
        "warning": "Seed stability on this development design only; it does not establish population stability or causal importance.",
    }
    return {
        "module": module,
        "available": True,
        "message": "Đã nạp E11 grouped SHAP seed stability từ train/val_tune; không dùng test labels hoặc metrics.",
        "items": [item],
    }


async def fetch_pipeline_benchmarks(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
    source_lineage: dict[str, str] | None = None,
    feature_run_id: str | None = None,
    repair_run_id: str | None = None,
) -> dict[str, Any]:
    """Load E10 pipeline scaling benchmarks (P1 Spark vs P2 Mongo vs P3 pandas)."""
    return await _fetch_json_artifact_doc(
        db,
        collection_name="pipeline_benchmarks",
        json_path=ml_output_dir / "e10_pipeline_benchmarks.json",
        module_label="pipeline_benchmarks",
        loaded_mongo_msg="Đã nạp kết quả E10 (P1 Spark vs P2 MongoDB vs P3 pandas) từ `pipeline_benchmarks`.",
        loaded_json_msg="Đã nạp kết quả E10 (P1 Spark vs P2 MongoDB vs P3 pandas) từ `e10_pipeline_benchmarks.json`.",
        missing_message="Chưa có dữ liệu E10 pipeline benchmark (chạy `benchmarks/e10_pipeline_scale.py --write-mongo`).",
        max_time_ms=max_time_ms,
        source_lineage=source_lineage,
        feature_run_id=feature_run_id,
        repair_run_id=repair_run_id,
    )


async def fetch_api_cache_benchmarks(
    db: AsyncDatabase,
    ml_output_dir: Path,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    """Load E13 API cache benchmarks (C0 off vs C1 LRU memory vs C2 Redis)."""
    return await _fetch_json_artifact_doc(
        db,
        collection_name="api_benchmarks",
        json_path=ml_output_dir / "api_benchmarks.json",
        module_label="api_cache_benchmarks",
        loaded_mongo_msg="Đã nạp kết quả E13 (C0/C1/C2 API Cache) từ `api_benchmarks`.",
        loaded_json_msg="Đã nạp kết quả E13 (C0/C1/C2 API Cache) từ `api_benchmarks.json`.",
        missing_message="Chưa có dữ liệu E13 API benchmark (chạy `benchmarks/e13_api_cache_bench.py --write-mongo`).",
        max_time_ms=max_time_ms,
    )
