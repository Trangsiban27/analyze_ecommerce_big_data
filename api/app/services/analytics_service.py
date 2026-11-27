"""Readers and live inference services for R analysis, ML experiments, SHAP, MapReduce, and /predict."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import resolve_feature_collection, serialize_bson
from app.ml.predictor import ServingBundle, load_serving_bundle, predict_record_with_shap
from app.schemas.models import PredictRequest
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint


async def fetch_collection_items(
    db: AsyncDatabase,
    collection_name: str,
    module_label: str,
    missing_message: str,
    limit: int = 500,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    names = set(await db.list_collection_names())
    if collection_name not in names:
        return {
            "module": module_label,
            "available": False,
            "message": missing_message,
            "items": [],
        }
    docs = [
        serialize_bson(doc)
        async for doc in db[collection_name]
        .find({}, {"_id": 0}, max_time_ms=max_time_ms)
        .limit(limit)
    ]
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
) -> dict[str, Any]:
    """Load experiment results from MongoDB, local JSON export, or `04_ml/models/best.pt`."""
    res = await fetch_collection_items(
        db,
        "experiment_results",
        "experiments",
        "Chưa có kết quả thực nghiệm trong `experiment_results` (sẵn sàng chạy `04_ml/train_spark.py`).",
        max_time_ms=max_time_ms,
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
        if not isinstance(payload.get("experiments"), list):
            return None
        items = sorted(
            payload["experiments"],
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
                {
                    "kind": "pairwise_comparisons",
                    "comparisons": payload.get("pairwise_comparisons", []),
                },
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


def list_r_outputs(r_tables_dir: Path) -> dict[str, Any]:
    if not r_tables_dir.is_dir():
        return {
            "module": "r_analysis",
            "available": False,
            "message": "Chưa có kết quả thống kê R trong `03_r_analysis/tables/` (kế hoạch Tuần 5–6).",
            "items": [],
        }
    files = sorted(
        p for p in r_tables_dir.iterdir() if p.suffix.lower() in {".json", ".csv"}
    )
    overview = _safe_load_json(r_tables_dir / "descriptive_overview.json")
    model_comp = _safe_load_json(r_tables_dir / "explanatory_model_comparison.json")
    spearman = _safe_load_json(r_tables_dir / "hypothesis_spearman_correlations.json")
    chisquare = _safe_load_json(r_tables_dir / "hypothesis_chisquare.json")
    logit_b = _safe_load_json(r_tables_dir / "explanatory_logit_m1_scenario_b_or.json")
    top_or = []
    if isinstance(logit_b, list):
        top_or = [
            row
            for row in logit_b
            if row.get("term") != "(Intercept)"
            and not str(row.get("term", "")).startswith("category_grouped")
        ][:12]

    items: list[dict[str, Any]] = [
        {"kind": "file", "name": f.name, "size_bytes": f.stat().st_size} for f in files
    ]
    if overview or model_comp or spearman or chisquare or top_or:
        items.insert(
            0,
            {
                "kind": "summary",
                "descriptive_overview": overview,
                "model_comparison": model_comp or [],
                "spearman": spearman or [],
                "chisquare": chisquare or [],
                "top_odds_ratios_b": top_or,
            },
        )
    return {
        "module": "r_analysis",
        "available": len(files) > 0,
        "message": (
            f"Đã tổng hợp {len(files)} bảng kết quả thống kê R trong `03_r_analysis/tables/`."
            if files
            else "Chưa có file CSV/JSON trong `03_r_analysis/tables/`."
        ),
        "items": items,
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
) -> dict[str, Any]:
    """Explain one order using precomputed `shap_values` or live Scenario A serving model."""
    names = set(await db.list_collection_names())
    if "shap_values" in names:
        doc = await db["shap_values"].find_one({"order_id": order_id}, {"_id": 0}, max_time_ms=max_time_ms)
        if doc:
            return {
                "module": "explain_order",
                "available": True,
                "message": f"Đã nạp giải thích SHAP tính sẵn cho đơn `{order_id}`.",
                "items": [{"source": "shap_values", **serialize_bson(doc)}],
            }

    active_bundle = bundle
    if active_bundle is None:
        import anyio

        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, models_dir)
    if active_bundle is None:
        return {
            "module": "explain_order",
            "available": False,
            "message": (
                f"Chưa có dữ liệu `shap_values` và mô hình phục vụ cho đơn `{order_id}` "
                "(chạy `04_ml/train_serving.py` hoặc `shap_batch.py`)."
            ),
            "items": [],
        }

    feat_coll = (
        "order_features_clean_orders"
        if "order_features_clean_orders" in names
        else ("order_features_orders" if "order_features_orders" in names else (await resolve_feature_collection(db, "auto"))[0])
    )
    feat_doc = await db[feat_coll].find_one(
        {"$or": [{"_id": order_id}, {"order_id": order_id}]},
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
