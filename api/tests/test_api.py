"""Unit and integration-style tests for the read-only FastAPI app."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.cache import CacheService
from app.config import Settings
from app.main import create_app
from app.services.orders_service import (
    build_keyset_condition,
    build_orders_filter,
    decode_cursor,
    encode_cursor,
)
from app.services.quality_service import read_profile_report


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = list(docs)

    def sort(self, spec: Any) -> "FakeCursor":
        if isinstance(spec, list):
            for field, direction in reversed(spec):
                reverse = direction == -1
                self._docs.sort(
                    key=lambda d: (
                        d.get(field) is None,
                        d.get(field) if d.get(field) is not None else "",
                    ),
                    reverse=reverse,
                )
        return self

    def limit(self, n: int) -> "FakeCursor":
        self._docs = self._docs[:n]
        return self

    def skip(self, n: int) -> "FakeCursor":
        self._docs = self._docs[n:]
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return list(self._docs)
        return list(self._docs[:length])

    def __aiter__(self):
        self._iter = iter(self._docs)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


class FakeCollection:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self.docs = docs

    async def estimated_document_count(self) -> int:
        return len(self.docs)

    async def count_documents(self, query: dict[str, Any], **_kwargs: Any) -> int:
        return len(self._filter(query))

    def _matches(self, doc: dict[str, Any], query: dict[str, Any]) -> bool:
        if not query:
            return True
        if "$and" in query:
            return all(self._matches(doc, sub) for sub in query["$and"])
        if "$or" in query:
            return any(self._matches(doc, sub) for sub in query["$or"])
        for key, cond in query.items():
            val = doc.get(key)
            if isinstance(cond, dict):
                if "$in" in cond and val not in cond["$in"]:
                    return False
                if "$gte" in cond and (val is None or val < cond["$gte"]):
                    return False
                if "$lte" in cond and (val is None or val > cond["$lte"]):
                    return False
                if "$gt" in cond and (val is None or val <= cond["$gt"]):
                    return False
                if "$lt" in cond and (val is None or val >= cond["$lt"]):
                    return False
                if "$ne" in cond and val == cond["$ne"]:
                    return False
            else:
                if val != cond:
                    return False
        return True

    def _filter(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        return [d for d in self.docs if self._matches(d, query)]

    def find(
        self,
        query: dict[str, Any] | None = None,
        projection: dict[str, int] | None = None,
        **_kwargs: Any,
    ) -> FakeCursor:
        matched = self._filter(query or {})
        if projection:
            include_id = projection.get("_id", 1) != 0
            keys = [k for k, v in projection.items() if v == 1 and k != "_id"]
            excluded = {k for k, v in projection.items() if v == 0}
            projected = []
            for d in matched:
                if keys:
                    row = {k: d.get(k) for k in keys if k in d}
                else:
                    row = {k: v for k, v in d.items() if k not in excluded}
                if include_id and "_id" in d:
                    row["_id"] = d["_id"]
                projected.append(row)
            return FakeCursor(projected)
        return FakeCursor(matched)

    async def find_one(
        self,
        query: dict[str, Any] | None = None,
        projection: dict[str, int] | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any] | None:
        docs = await self.find(query, projection).to_list(length=1)
        return docs[0] if docs else None

    async def distinct(self, field: str) -> list[Any]:
        return sorted({d.get(field) for d in self.docs if d.get(field) is not None})

    async def list_indexes(self):
        return FakeCursor([{"name": "_id_", "key": {"_id": 1}, "unique": True}])


class FakeDB:
    def __init__(self, collections: dict[str, list[dict[str, Any]]]) -> None:
        self._colls = {name: FakeCollection(docs) for name, docs in collections.items()}

    def __getitem__(self, name: str) -> FakeCollection:
        return self._colls[name]

    async def list_collection_names(self, filter: dict[str, Any] | None = None) -> list[str]:
        names = list(self._colls.keys())
        allowed = (filter or {}).get("name", {}).get("$in")
        return [name for name in names if allowed is None or name in allowed]


class FakeDBManager:
    def __init__(self, db: FakeDB) -> None:
        self.db = db

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def ping(self) -> bool:
        return True

    async def security_status(self) -> dict[str, bool]:
        return {"authenticated": False, "read_only_principal": False}


def test_cursor_encode_decode_roundtrip() -> None:
    dt = datetime(2018, 5, 1, 12, 30, tzinfo=timezone.utc)
    token = encode_cursor(dt, "order_001")
    val, oid = decode_cursor(token, "date")
    assert val == dt
    assert oid == "order_001"
    cond = build_keyset_condition("purchase_timestamp", "desc", token)
    assert cond is not None and "$or" in cond


def test_orders_filter_escapes_regex_and_validates_scores() -> None:
    flt = build_orders_filter(q="abc.*", delivery_status="late", review_scores=[1, 2, 99])
    assert "$and" in flt
    assert {"is_late": 1} in flt["$and"]
    assert {"review_score": {"$in": [1, 2]}} in flt["$and"]


def test_cache_key_changes_with_data_version() -> None:
    c1 = CacheService("redis://127.0.0.1:6379/0", data_version="1")
    c2 = CacheService("redis://127.0.0.1:6379/0", data_version="2")
    assert c1.build_key("orders", {"state": "SP"}) != c2.build_key("orders", {"state": "SP"})


def test_read_profile_report_reads_workspace_csv() -> None:
    report_path = Path(__file__).resolve().parents[2] / "profile_report.csv"
    res = read_profile_report(report_path)
    assert res["available"] is True
    assert len(res["checks"]) > 10


def test_read_routes_and_cursor_pagination(tmp_path: Path) -> None:
    sample_features = [
        {
            "_id": f"ord_{i:02d}",
            "order_id": f"ord_{i:02d}",
            "source_collection": "orders",
            "order_status": "delivered",
            "customer_state": "SP" if i % 2 == 0 else "RJ",
            "purchase_timestamp": datetime(2018, 1, 10 + i, tzinfo=timezone.utc),
            "item_count": 1,
            "seller_count": 1,
            "total_price": 100.0 + i,
            "total_freight": 15.0,
            "max_distance_km": 200.0 + i,
            "most_expensive_item_category": "bed_bath_table",
            "same_state_flag": 1,
            "est_days": 10.0,
            "delivery_days": 8.0,
            "delay_days": -2 if i % 3 else 2,
            "is_late": 0 if i % 3 else 1,
            "review_score": 5 if i % 3 else 1,
            "low_score_m0": 0 if i % 3 else 1,
            "low_score_m1": 0 if i % 3 else 1,
            "main_payment_method": "credit_card",
            "max_installments": 2,
        }
        for i in range(5)
    ]
    sample_orders = [
        {
            "_id": "ord_00",
            "order_id": "ord_00",
            "order_status": "delivered",
            "customer": {"state": "SP", "city": "sao paulo", "zip_code_prefix": "01001"},
            "items": [{"order_item_id": 1, "product_id": "p1", "seller_id": "s1", "price": 100.0, "freight_value": 15.0}],
            "payments": [{"payment_sequential": 1, "payment_type": "credit_card", "payment_installments": 2, "payment_value": 115.0}],
            "reviews": [{"review_id": "r1", "review_score": 5, "comment_message": "Excelente"}],
            "timestamps": {"purchase": datetime(2018, 1, 10, tzinfo=timezone.utc)},
        }
    ]
    fake_db = FakeDB(
        {
            "orders": sample_orders,
            "products": [{"_id": "p1", "category": {"name_en": "bed_bath_table", "name_pt": "cama_mesa_banho"}}],
            "sellers": [{"_id": "s1", "state": "SP", "city": "sao paulo"}],
            "order_features_orders": sample_features,
            "agg_sellers": [
                {"seller_id": f"seller_{i}", "seller_state": "SP" if i % 2 == 0 else "RJ",
                 "order_count": 20, "item_count": 20, "gross_revenue": 1000.0}
                for i in range(5)
            ],
        }
    )

    empty_models = tmp_path / "empty_models"
    empty_output = tmp_path / "empty_output"
    empty_models.mkdir(parents=True)
    empty_output.mkdir(parents=True)
    settings = Settings(
        profile_report_path=Path(__file__).resolve().parents[2] / "profile_report.csv",
        models_dir=empty_models,
        ml_output_dir=empty_output,
        redis_url="",
    )
    app = create_app(settings)
    client = TestClient(app)

    # Override lifespan state directly for deterministic unit tests without Redis/Mongo daemon
    app.state.db_manager = FakeDBManager(fake_db)
    app.state.cache = CacheService("", data_version="1")

    # Analytics reads have no PUT/PATCH/DELETE routes; source review uses separate POST routes.
    methods = {m for route in app.routes for m in getattr(route, "methods", set())}
    assert not methods.intersection({"PUT", "PATCH", "DELETE"})

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["read_only"] is False
    assert "source_approval_configured" not in health.json()
    assert health.json()["mongo_authenticated"] is False
    assert health.json()["mongo_read_only_principal"] is False

    page1 = client.get("/orders?limit=2&sort_by=order_id&sort_dir=asc")
    assert page1.status_code == 200
    body1 = page1.json()
    assert [row["order_id"] for row in body1["items"]] == ["ord_00", "ord_01"]
    assert body1["has_more"] is True

    page2 = client.get(f"/orders?limit=2&sort_by=order_id&sort_dir=asc&cursor={body1['next_cursor']}")
    assert page2.status_code == 200
    assert [row["order_id"] for row in page2.json()["items"]] == ["ord_02", "ord_03"]

    numbered_orders = client.get("/orders?page=2&limit=2&sort_by=order_id&sort_dir=asc")
    assert numbered_orders.status_code == 200
    assert [row["order_id"] for row in numbered_orders.json()["items"]] == ["ord_02", "ord_03"]
    assert numbered_orders.json()["total_matching"] == 5
    assert numbered_orders.json()["total_is_estimate"] is False
    assert client.get("/orders?page=4&limit=2").json()["items"] == []
    assert client.get("/orders?page=1", params={"cursor": body1["next_cursor"]}).status_code == 400

    numbered_sellers = client.get("/sellers?page=2&limit=2&state=SP&sort_dir=asc")
    assert numbered_sellers.status_code == 200
    assert [row["seller_id"] for row in numbered_sellers.json()["items"]] == ["seller_4"]
    assert numbered_sellers.json()["total_sellers"] == 3
    assert numbered_sellers.json()["has_more"] is False

    csv_resp = client.get("/orders/export?sort_by=order_id&sort_dir=asc")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "ord_00" in csv_resp.text

    detail = client.get("/orders/ord_00")
    assert detail.status_code == 200
    assert detail.json()["items"][0]["category_en"] == "bed_bath_table"

    mongo_info = client.get("/system/mongo-overview")
    assert mongo_info.status_code == 200
    assert mongo_info.json()["sample_order"]["order_id"] == "ord_00"

    quality = client.get("/quality/profile")
    assert quality.status_code == 200
    assert quality.json()["available"] is True

    # Empty models_dir / missing experiment_results return clean readiness responses
    pred_empty = client.post(
        "/predict",
        json={
            "item_count": 1,
            "seller_count": 1,
            "total_price": 120.0,
            "total_freight": 18.0,
            "max_distance_km": 435.0,
            "est_days": 12.0,
            "customer_state": "RJ",
            "seller_state": "SP",
            "category": "bed_bath_table",
            "main_payment_method": "credit_card",
            "max_installments": 2,
        },
    )
    assert pred_empty.status_code == 200
    assert pred_empty.json()["model_loaded"] is False


def test_predict_explain_and_experiments_with_synthetic_bundle(tmp_path: Path) -> None:
    if str(Path(__file__).resolve().parents[2] / "04_ml") not in sys.path:
        sys.path.append(str(Path(__file__).resolve().parents[2] / "04_ml"))

    import numpy as np
    import pandas as pd
    from make_splits import build_splits
    from train_serving import train_and_export_serving_bundle

    rng = np.random.default_rng(123)
    n = 120
    scores = rng.choice([1, 2, 4, 5], size=n, p=[0.15, 0.05, 0.25, 0.55])
    feat_df = pd.DataFrame(
        {
            "order_id": [f"api_ord_{i:03d}" for i in range(n)],
            "customer_state": rng.choice(["SP", "RJ", "MG"], size=n).astype(object),
            "seller_state": rng.choice(["SP", "RJ"], size=n).astype(object),
            "most_expensive_item_category": rng.choice(["bed_bath_table", "health_beauty"], size=n).astype(object),
            "main_payment_method": rng.choice(["credit_card", "boleto"], size=n).astype(object),
            "item_count": rng.integers(1, 4, size=n).astype(float),
            "seller_count": rng.choice([1, 2], size=n).astype(float),
            "total_price": np.round(rng.uniform(40, 300, size=n), 2),
            "total_freight": np.round(rng.uniform(10, 45, size=n), 2),
            "max_distance_km": np.round(rng.uniform(20, 1500, size=n), 2),
            "est_days": np.round(rng.uniform(5, 30, size=n), 2),
            "same_state_flag": rng.integers(0, 2, size=n).astype(float),
            "max_installments": rng.integers(1, 8, size=n).astype(float),
            "delivery_days": np.round(rng.uniform(4, 25, size=n), 2),
            "delay_days": rng.integers(-10, 10, size=n).astype(float),
            "is_late": rng.integers(0, 2, size=n).astype(float),
            "review_score": scores.astype(float),
            "low_score_m0": np.where(scores <= 2, 1.0, 0.0),
            "low_score_m1": np.where(scores <= 2, 1.0, 0.0),
            "purchase_timestamp": pd.date_range("2018-01-01", periods=n, freq="D"),
        }
    )
    splits_df = build_splits(feat_df, source_label="clean_orders", seed=123)
    models_dir = tmp_path / "models"
    train_and_export_serving_bundle(
        model_type="xgb",
        xgb_estimators=12,
        xgb_early_stopping=4,
        models_dir=models_dir,
        feature_df_override=feat_df,
        splits_df_override=splits_df,
    )

    ml_out_dir = tmp_path / "ml_output"
    ml_out_dir.mkdir()
    import json

    (ml_out_dir / "experiment_results.json").write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "run_id": "xgb_clean_M0_A",
                        "model_name": "xgb",
                        "scenario": "A",
                        "target": "M0",
                        "variant": "clean",
                        "ap_low": 0.42,
                        "f1_low": 0.45,
                        "precision_low": 0.40,
                        "recall_low": 0.51,
                        "roc_auc": 0.72,
                        "brier": 0.14,
                        "threshold": 0.35,
                        "n_test": 18,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    sample_order_feat = {
        "_id": "api_ord_000",
        "order_id": "api_ord_000",
        "order_status": "delivered",
        "customer_state": "RJ",
        "seller_state": "SP",
        "most_expensive_item_category": "bed_bath_table",
        "main_payment_method": "credit_card",
        "item_count": 2,
        "seller_count": 2,
        "total_price": 200.0,
        "total_freight": 30.0,
        "max_distance_km": 500.0,
        "est_days": 14.0,
        "same_state_flag": 0,
        "max_installments": 3,
    }
    fake_db = FakeDB(
        {
            "clean_orders": [
                {
                    "_id": "api_ord_000",
                    "order_id": "api_ord_000",
                    "order_status": "delivered",
                    "customer": {"state": "RJ", "city": "rio de janeiro"},
                    "items": [],
                    "payments": [],
                    "reviews": [],
                    "timestamps": {"purchase": datetime(2018, 2, 1, tzinfo=timezone.utc)},
                }
            ],
            "order_features_clean_orders": [sample_order_feat],
        }
    )

    settings = Settings(
        profile_report_path=Path(__file__).resolve().parents[2] / "profile_report.csv",
        models_dir=models_dir,
        ml_output_dir=ml_out_dir,
        redis_url="",
    )
    app = create_app(settings)
    client = TestClient(app)
    app.state.db_manager = FakeDBManager(fake_db)
    app.state.cache = CacheService("", data_version="1")

    pred = client.post(
        "/predict",
        json={
            "item_count": 2,
            "seller_count": 2,
            "total_price": 200.0,
            "total_freight": 30.0,
            "max_distance_km": 500.0,
            "est_days": 14.0,
            "customer_state": "RJ",
            "seller_state": "SP",
            "category": "bed_bath_table",
            "main_payment_method": "credit_card",
            "max_installments": 3,
        },
    )
    assert pred.status_code == 200
    pred_body = pred.json()
    assert pred_body["model_loaded"] is True
    assert 0.0 <= pred_body["risk_score"] <= 1.0
    assert pred_body["raw_risk_score"] is not None and 0.0 <= pred_body["raw_risk_score"] <= 1.0
    assert isinstance(pred_body["feature_version"], str) and pred_body["feature_version"]
    assert "Platt Scaling" in (pred_body["calibration_note"] or "")
    assert len(pred_body["shap_contributions"]) > 0

    exp_resp = client.get("/experiments")
    assert exp_resp.status_code == 200
    assert exp_resp.json()["available"] is True
    assert exp_resp.json()["items"][1]["run_id"] == "xgb_clean_M0_A"

    explain_resp = client.get("/explain/api_ord_000")
    assert explain_resp.status_code == 200
    assert explain_resp.json()["available"] is True
    assert explain_resp.json()["items"][0]["source"] == "live_serving_model"
    cstate_contrib = [
        c for c in explain_resp.json()["items"][0]["shap_contributions"] if c["feature"] == "customer_state"
    ]
    assert cstate_contrib and cstate_contrib[0]["display_value"] == "RJ"

    detail_resp = client.get("/orders/api_ord_000")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["prediction"]["source"] == "live_serving_model"
    assert len(detail_resp.json()["shap_explanation"]["contributions"]) > 0
    detail_prediction = detail_resp.json()["prediction"]
    detail_explanation = detail_resp.json()["shap_explanation"]
    for lineage_field in ("model_id", "bundle_hash", "feature_version", "data_version"):
        assert detail_prediction[lineage_field] == detail_explanation[lineage_field]

    # When `predictions` contains multiple scenarios, detail selects active Scenario A and
    # reuses stored score/SHAP only when their complete lineage matches.
    fake_db._colls["predictions"] = FakeCollection(
        [
            {
                "order_id": "api_ord_000",
                "run_id": "b0_clean_M0_B_stratified_s42",
                "model_name": "b0",
                "scenario": "B",
                "target": "M0",
                "variant": "clean",
                "risk_score": 0.14,
                "y_pred": 0,
                "threshold": 0.5,
            },
            {
                "order_id": "api_ord_000",
                "run_id": "xgb_clean_M0_A_stratified_s42",
                "model_name": "xgb",
                "scenario": "A",
                "target": "M0",
                "variant": "clean",
                "model_id": pred_body["model_id"],
                "bundle_hash": pred_body["bundle_hash"],
                "feature_version": pred_body["feature_version"],
                "data_version": pred_body["data_version"],
                "risk_score": 0.72,
                "y_pred": 1,
                "threshold": 0.35,
            },
        ]
    )
    fake_db._colls["shap_values"] = FakeCollection(
        [
            {
                "order_id": "api_ord_000",
                "model_id": pred_body["model_id"],
                "bundle_hash": pred_body["bundle_hash"],
                "feature_version": pred_body["feature_version"],
                "data_version": pred_body["data_version"],
                "contributions": [],
            }
        ]
    )
    app.state.cache = CacheService("", data_version="2")
    detail_pred = client.get("/orders/api_ord_000")
    assert detail_pred.status_code == 200
    pred_obj = detail_pred.json()["prediction"]
    assert pred_obj["scenario"] == "A"
    assert pred_obj["alert"] is True
    assert pred_obj["model_id"] == pred_body["model_id"]
    detail_shap = detail_pred.json()["shap_explanation"]
    for lineage_field in ("model_id", "bundle_hash", "feature_version", "data_version"):
        assert pred_obj[lineage_field] == detail_shap[lineage_field]


def test_week6_xai_validation_and_mapreduce_endpoints(tmp_path: Path) -> None:
    import json

    ml_out = tmp_path / "ml_output"
    ml_out.mkdir(parents=True)
    r_tables = tmp_path / "r_tables"
    r_tables.mkdir(parents=True)

    (ml_out / "shap_summary.json").write_text(
        json.dumps(
            {
                "model_id": "xgb_scenario_a_m0_clean",
                "model_family": "xgboost",
                "shap_space": "log_odds",
                "n_test": 100,
                "threshold": 0.5,
                "base_value": 0.01,
                "additivity": {"verified": True, "max_raw_error": 1e-6},
                "global_importance": [
                    {"rank": 1, "feature": "item_count", "label": "Số mặt hàng", "mean_abs_shap": 0.2}
                ],
                "dependence": {"points_per_feature": 10, "feature_keys": ["est_days"], "features": {}},
                "outcome_groups": {"TP": {"count": 10, "share": 0.1, "top_features": []}},
                "timing_benchmark": {"spark_elapsed_seconds": 1.0, "sequential_elapsed_seconds": 2.5, "speedup": 2.5},
            }
        ),
        encoding="utf-8",
    )
    (ml_out / "xai_validation.json").write_text(
        json.dumps(
            {
                "doc_type": "validation_e11",
                "e11_summary": {"h6_passed": True, "h7_xgb_passed": True},
            }
        ),
        encoding="utf-8",
    )
    (ml_out / "mapreduce_results.json").write_text(
        json.dumps(
            {
                "results": [
                    {"job": "J1", "title": "Geo ZIP", "stats": {"unique_zip_prefixes": 10}},
                    {"job": "PARITY", "all_passed": True, "max_float_diff": 0.0, "max_int_diff": 0},
                ]
            }
        ),
        encoding="utf-8",
    )
    (ml_out / "mapreduce_benchmarks.json").write_text(
        json.dumps(
            {
                "summary": {"kind": "summary", "parity_all_passed": True, "engine_summary": {}},
                "benchmarks": [{"kind": "benchmark_run", "job": "J1", "engine": "DF", "elapsed_ms": 12.0}],
            }
        ),
        encoding="utf-8",
    )
    (r_tables / "r_model_comparison_delong.json").write_text(
        json.dumps([{"comparison_id": "scenA_rf_vs_xgb", "auc_a": 0.64, "auc_b": 0.64, "p_value": 0.9}]),
        encoding="utf-8",
    )

    fake_db = FakeDB(
        {
            "shap_values": [
                {
                    "order_id": "precomputed_ord_1",
                    "model_id": "xgb_scenario_a_m0_clean",
                    "base_value": 0.01,
                    "contributions": [
                        {
                            "feature": "item_count",
                            "label": "Số mặt hàng",
                            "display_value": 2,
                            "shap_value": 0.4,
                            "abs_shap": 0.4,
                            "direction": "increase_risk",
                        }
                    ],
                }
            ]
        }
    )

    app = create_app(Settings(ml_output_dir=ml_out, r_tables_dir=r_tables, models_dir=tmp_path / "m", redis_url=""))
    client = TestClient(app)
    app.state.db_manager = FakeDBManager(fake_db)
    app.state.cache = CacheService("", data_version="1")

    xai_resp = client.get("/xai/global")
    assert xai_resp.status_code == 200
    assert xai_resp.json()["available"] is True
    doc_types = {it.get("doc_type") for it in xai_resp.json()["items"]}
    assert {"global_importance", "dependence", "outcome_groups", "timing_benchmark", "validation_e11"} <= doc_types

    val_resp = client.get("/xai/validation")
    assert val_resp.status_code == 200
    assert val_resp.json()["available"] is True
    assert val_resp.json()["items"][0]["e11_summary"]["h6_passed"] is True

    mr_resp = client.get("/mapreduce/results")
    assert mr_resp.status_code == 200
    assert mr_resp.json()["available"] is True
    mr_kinds = {it.get("kind") for it in mr_resp.json()["items"]}
    assert {"summary", "mapreduce_jobs", "benchmark_run"} <= mr_kinds

    r_resp = client.get("/stats/r")
    assert r_resp.status_code == 200
    assert r_resp.json()["available"] is True
    assert r_resp.json()["items"][0]["delong_comparison"][0]["comparison_id"] == "scenA_rf_vs_xgb"

    expl_resp = client.get("/explain/precomputed_ord_1")
    assert expl_resp.status_code == 200
    expl_item = expl_resp.json()["items"][0]
    assert expl_item["source"] == "shap_values"
    assert len(expl_item["shap_contributions"]) == 1


def test_week7_cache_modes_geo_grid_and_analytics_endpoints(tmp_path: Path) -> None:
    import asyncio
    import json

    async def _exercise_modes() -> None:
        calls = 0

        async def _loader() -> dict[str, int]:
            nonlocal calls
            calls += 1
            return {"count": calls}

        off_cache = CacheService("", data_version="1", mode="off")
        v1, hit1 = await off_cache.get_or_set("ns", {"k": 1}, 60, _loader)
        v2, hit2 = await off_cache.get_or_set("ns", {"k": 1}, 60, _loader)
        assert (v1, hit1) == ({"count": 1}, False)
        assert (v2, hit2) == ({"count": 2}, False)
        assert off_cache.snapshot_stats()["mode"] == "off"

        mem_cache = CacheService("", data_version="1", mode="memory", memory_maxsize=2)
        m1, mhit1 = await mem_cache.get_or_set("ns", {"k": 1}, 60, _loader)
        m2, mhit2 = await mem_cache.get_or_set("ns", {"k": 1}, 60, _loader)
        assert mhit1 is False and mhit2 is True
        assert m1 == m2 == {"count": 3}
        # LRU eviction when maxsize=2
        await mem_cache.get_or_set("ns", {"k": 2}, 60, _loader)
        await mem_cache.get_or_set("ns", {"k": 3}, 60, _loader)
        _, mhit_evicted = await mem_cache.get_or_set("ns", {"k": 1}, 60, _loader)
        assert mhit_evicted is False

    asyncio.run(_exercise_modes())

    ml_out = tmp_path / "ml_output"
    ml_out.mkdir(parents=True)
    (ml_out / "week7_ml_experiments.json").write_text(
        json.dumps({"e3_ablation": {"most_critical_group": "sellers"}}),
        encoding="utf-8",
    )
    (ml_out / "e10_pipeline_benchmarks.json").write_text(
        json.dumps({"experiment": "E10", "summary": {"h5_passed": True}}),
        encoding="utf-8",
    )
    (ml_out / "api_benchmarks.json").write_text(
        json.dumps({"experiment": "E13", "summary": {"h9_passed": True}}),
        encoding="utf-8",
    )

    fake_db = FakeDB(
        {
            "geo_grid": [
                {
                    "lat_bin": -24.0,
                    "lng_bin": -47.0,
                    "lat_center": -23.75,
                    "lng_center": -46.75,
                    "dominant_state": "SP",
                    "order_count": 1200,
                    "total_price": 150000.0,
                    "total_revenue": 170000.0,
                    "avg_review_score": 4.2,
                    "low_rating_rate_pct": 11.5,
                    "late_rate_pct": 5.2,
                    "avg_delivery_days": 7.4,
                },
                {
                    "lat_bin": -23.0,
                    "lng_bin": -43.5,
                    "lat_center": -22.75,
                    "lng_center": -43.25,
                    "dominant_state": "RJ",
                    "order_count": 450,
                    "total_price": 62000.0,
                    "total_revenue": 71000.0,
                    "avg_review_score": 3.85,
                    "low_rating_rate_pct": 19.2,
                    "late_rate_pct": 12.1,
                    "avg_delivery_days": 14.2,
                },
            ]
        }
    )

    app = create_app(
        Settings(ml_output_dir=ml_out, models_dir=tmp_path / "m", redis_url="", cache_mode="memory")
    )
    client = TestClient(app)
    app.state.db_manager = FakeDBManager(fake_db)
    app.state.cache = CacheService("", data_version="1", mode="memory")

    grid_resp = client.get("/geo/grid?min_orders=500")
    assert grid_resp.status_code == 200
    grid_body = grid_resp.json()
    assert grid_body["source"] == "geo_grid"
    assert grid_body["total_cells"] == 1
    assert grid_body["cells"][0]["dominant_state"] == "SP"

    # Second hit should serve from in-process memory LRU cache
    grid_cached = client.get("/geo/grid?min_orders=500")
    assert grid_cached.status_code == 200
    assert grid_cached.json()["cached"] is True

    w7_resp = client.get("/experiments/week7")
    assert w7_resp.status_code == 200
    assert w7_resp.json()["available"] is True
    assert w7_resp.json()["items"][0]["e3_ablation"]["most_critical_group"] == "sellers"

    e10_resp = client.get("/benchmarks/pipeline")
    assert e10_resp.status_code == 200
    assert e10_resp.json()["available"] is True
    assert e10_resp.json()["items"][0]["summary"]["h5_passed"] is True

    e13_resp = client.get("/benchmarks/api-cache")
    assert e13_resp.status_code == 200
    assert e13_resp.json()["available"] is True
    assert e13_resp.json()["items"][0]["summary"]["h9_passed"] is True


def test_spark_history_endpoints_parse_event_logs(tmp_path: Path) -> None:
    import json

    spark_dir = tmp_path / "spark-events"
    spark_dir.mkdir(parents=True)

    app = create_app(
        Settings(
            models_dir=tmp_path / "m",
            redis_url="",
            spark_events_dir=spark_dir,
            spark_history_url="",
            spark_history_public_url="http://127.0.0.1:18080",
        )
    )
    client = TestClient(app)

    empty_resp = client.get("/spark/history")
    assert empty_resp.status_code == 200
    empty_body = empty_resp.json()
    assert empty_body["available"] is False
    assert empty_body["applications"] == []
    assert empty_body["history_server"]["reachable"] is False

    # Write one completed Spark event log + one in-progress event log
    completed_lines = [
        {"Event": "SparkListenerLogStart", "Spark Version": "3.5.9"},
        {
            "Event": "SparkListenerApplicationStart",
            "App Name": "olist-report-queries-clean_orders",
            "App ID": "local-1734012000",
            "Timestamp": 1_734_012_000_000,
            "User": "trangsiban",
        },
        {
            "Event": "SparkListenerEnvironmentUpdate",
            "Spark Properties": {
                "spark.master": "local[*]",
                "spark.driver.memory": "4g",
                "spark.sql.shuffle.partitions": "8",
                "spark.eventLog.enabled": "true",
            },
        },
        {
            "Event": "SparkListenerJobStart",
            "Job ID": 0,
            "Submission Time": 1_734_012_001_000,
            "Stage IDs": [0, 1],
            "Stage Infos": [
                {"Stage ID": 0, "Stage Attempt ID": 0, "Stage Name": "scan clean_orders", "Number of Tasks": 8},
                {"Stage ID": 1, "Stage Attempt ID": 0, "Stage Name": "agg monthly revenue", "Number of Tasks": 8},
            ],
        },
        {
            "Event": "SparkListenerStageSubmitted",
            "Stage Info": {
                "Stage ID": 0,
                "Stage Attempt ID": 0,
                "Stage Name": "scan clean_orders",
                "Number of Tasks": 8,
                "Submission Time": 1_734_012_001_000,
            },
        },
        {
            "Event": "SparkListenerTaskEnd",
            "Stage ID": 0,
            "Stage Attempt ID": 0,
            "Task End Reason": {"Reason": "Success"},
            "Task Metrics": {
                "Executor Run Time": 650,
                "Input Metrics": {"Bytes Read": 1024 * 1024, "Records Read": 96470},
                "Shuffle Write Metrics": {"Shuffle Bytes Written": 256 * 1024, "Shuffle Records Written": 1000},
            },
        },
        {
            "Event": "SparkListenerStageCompleted",
            "Stage Info": {
                "Stage ID": 0,
                "Stage Attempt ID": 0,
                "Stage Name": "scan clean_orders",
                "Number of Tasks": 8,
                "Submission Time": 1_734_012_001_000,
                "Completion Time": 1_734_012_002_250,
            },
        },
        {
            "Event": "SparkListenerJobEnd",
            "Job ID": 0,
            "Completion Time": 1_734_012_002_500,
            "Job Result": {"Result": "JobSucceeded"},
        },
        {
            "Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
            "executionId": 0,
            "description": "Q1 monthly revenue",
            "details": "SELECT order_year_month, SUM(total_price) FROM order_features",
            "time": 1_734_012_001_000,
            "physicalPlanDescription": "== Physical Plan ==\nAdaptiveSparkPlan isFinalPlan=true",
            "sparkPlanInfo": {
                "nodeName": "HashAggregate",
                "children": [
                    {
                        "nodeName": "Exchange",
                        "children": [{"nodeName": "Scan MongoDB", "children": []}],
                    }
                ],
            },
        },
        {
            "Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd",
            "executionId": 0,
            "time": 1_734_012_002_400,
        },
        {
            "Event": "SparkListenerApplicationEnd",
            "Timestamp": 1_734_012_003_500,
        },
    ]
    (spark_dir / "local-1734012000").write_text(
        "\n".join(json.dumps(ev) for ev in completed_lines),
        encoding="utf-8",
    )

    inprog_lines = [
        {"Event": "SparkListenerLogStart", "Spark Version": "3.5.9"},
        {
            "Event": "SparkListenerApplicationStart",
            "App Name": "olist-shap-batch",
            "App ID": "local-1734012999",
            "Timestamp": 1_734_012_999_000,
            "User": "trangsiban",
        },
    ]
    (spark_dir / "local-1734012999.inprogress").write_text(
        "\n".join(json.dumps(ev) for ev in inprog_lines),
        encoding="utf-8",
    )

    list_resp = client.get("/spark/history")
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["available"] is True
    assert body["summary"]["app_count"] == 2
    assert body["summary"]["completed_count"] == 1
    assert body["summary"]["in_progress_count"] == 1
    assert body["applications"][0]["app_id"] == "local-1734012999"
    assert body["applications"][0]["status"] == "In Progress"
    assert body["applications"][1]["app_id"] == "local-1734012000"
    assert body["applications"][1]["duration_ms"] == 3500
    assert body["applications"][1]["input_bytes"] == 1024 * 1024

    detail_resp = client.get("/spark/history/local-1734012000")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()["application"]
    assert detail["spark_version"] == "3.5.9"
    assert detail["stages"][0]["status"] == "Succeeded"
    assert detail["stages"][0]["shuffle_write_bytes"] == 256 * 1024
    assert detail["stages"][1]["status"] == "Skipped"
    assert detail["sql_executions"][0]["operators"] == ["Scan MongoDB", "Exchange", "HashAggregate"]
    assert detail["spark_properties"]["spark.master"] == "local[*]"
    assert detail["history_ui_url"] == "http://127.0.0.1:18080/history/local-1734012000/jobs/"

    missing_resp = client.get("/spark/history/does-not-exist")
    assert missing_resp.status_code == 404


def test_dual_role_auth_endpoints_and_error_envelopes(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            models_dir=tmp_path / "m",
            redis_url="",
            cache_mode="memory",
            auth_token_secret="unit-test-secret-that-is-at-least-32-characters",
            auth_demo_password="OlistDemo#2026",
            auth_demo_enabled=True,
            app_environment="test",
        )
    )
    client = TestClient(app)

    # 1. Invalid password -> 401 UNAUTHORIZED with correlation_id
    bad_pw = client.post(
        "/auth/login",
        json={"email": "ana.paula@olist.demo", "password": "WrongPassword1", "portal": "shop"},
        headers={"X-Correlation-Id": "req-unit-401"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.headers["X-Correlation-Id"] == "req-unit-401"
    assert bad_pw.json()["error"]["code"] == "UNAUTHORIZED"
    assert bad_pw.json()["correlation_id"] == "req-unit-401"

    # 2. USER role attempting Admin portal -> 403 FORBIDDEN
    escalate = client.post(
        "/auth/login",
        json={"email": "ana.paula@olist.demo", "password": "OlistDemo#2026", "portal": "admin"},
        headers={"X-Correlation-Id": "req-unit-403"},
    )
    assert escalate.status_code == 403
    assert escalate.json()["error"]["code"] == "FORBIDDEN"
    assert escalate.json()["correlation_id"] == "req-unit-403"

    # 3. USER role logging into /shop/ -> 200 Bearer token + /shop redirect
    user_login = client.post(
        "/auth/login",
        json={"email": "ana.paula@olist.demo", "password": "OlistDemo#2026", "portal": "shop", "remember": True},
    )
    assert user_login.status_code == 200
    user_data = user_login.json()
    assert user_data["user"]["role"] == "USER"
    assert user_data["redirect_to"] == "/shop"
    assert user_data["expires_in"] == 7 * 24 * 3600

    # Verify /auth/me & /auth/checkout-check pass for ACTIVE user
    me_user = client.get("/auth/me", headers={"Authorization": f"Bearer {user_data['access_token']}"})
    assert me_user.status_code == 200
    assert me_user.json()["user"]["email"] == "ana.paula@olist.demo"
    chk_ok = client.post("/auth/checkout-check", headers={"Authorization": f"Bearer {user_data['access_token']}"})
    assert chk_ok.status_code == 200
    assert chk_ok.json()["allowed"] is True

    # 4. BLOCKED customer logs in cleanly to inspect old orders, checkout blocked with 423 CUSTOMER_BLOCKED
    blocked_login = client.post(
        "/auth/oidc",
        json={"portal": "shop", "hint_email": "carlos.silva@olist.demo"},
    )
    assert blocked_login.status_code == 200
    blocked_tok = blocked_login.json()["access_token"]
    chk_blocked = client.post(
        "/auth/checkout-check",
        headers={"Authorization": f"Bearer {blocked_tok}", "X-Correlation-Id": "req-unit-423"},
    )
    assert chk_blocked.status_code == 423
    assert chk_blocked.json()["error"]["code"] == "CUSTOMER_BLOCKED"
    assert chk_blocked.json()["correlation_id"] == "req-unit-423"

    # 5. ADMIN OIDC login succeeds & points to Admin console root /
    admin_oidc = client.post("/auth/oidc", json={"portal": "admin", "remember": False})
    assert admin_oidc.status_code == 200
    admin_data = admin_oidc.json()
    assert admin_data["user"]["role"] == "ADMIN"
    assert admin_data["redirect_to"] == "/"

    # Tampered token rejected with 401
    tampered = client.get("/auth/me", headers={"Authorization": f"Bearer {admin_data['access_token']}tampered"})
    assert tampered.status_code == 401
    assert tampered.json()["error"]["code"] == "UNAUTHORIZED"

    # Logout endpoint works cleanly
    logout_resp = client.post("/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json()["ok"] is True


def test_legacy_demo_auth_fails_closed_without_opt_in_or_strong_secrets(tmp_path: Path) -> None:
    disabled = create_app(Settings(
        models_dir=tmp_path / "disabled", cache_mode="memory", redis_url="",
        auth_demo_enabled=False, auth_token_secret="", auth_demo_password="",
    ))
    client = TestClient(disabled)
    payload = {"email": "admin.ops@olist.demo", "password": "OlistDemo#2026", "portal": "admin"}
    assert client.post("/auth/login", json=payload).status_code == 404
    assert client.post("/auth/oidc", json={"portal": "admin"}).status_code == 404
    assert client.get("/auth/me", headers={"Authorization": "Bearer forged.token"}).status_code == 404
    assert client.post("/auth/checkout-check", headers={"Authorization": "Bearer forged.token"}).status_code == 404

    weak = create_app(Settings(
        models_dir=tmp_path / "weak", cache_mode="memory", redis_url="",
        auth_demo_enabled=True, app_environment="development",
        auth_token_secret="weak", auth_demo_password="OlistDemo#2026",
    ))
    response = TestClient(weak).post("/auth/oidc", json={"portal": "admin"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"

    production = create_app(Settings(
        models_dir=tmp_path / "production", cache_mode="memory", redis_url="",
        auth_demo_enabled=True, app_environment="production",
        auth_token_secret="unit-test-secret-that-is-at-least-32-characters",
        auth_demo_password="OlistDemo#2026",
    ))
    blocked = TestClient(production).post("/auth/oidc", json={"portal": "admin"})
    assert blocked.status_code == 404
