"""Unit and FastAPI integration tests for Colab notebook, upload bundle, and `best.pt`."""

from __future__ import annotations

import ast
import io
import json
import pickle
import sys
import zipfile
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
import xgboost as xgb
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestClassifier

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))
if str(PROJECT_DIR / "api") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "api"))

from app.config import Settings  # noqa: E402
from app.deps import get_db_dep  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ml.predictor import load_serving_bundle, predict_record_with_shap  # noqa: E402
from colab_bundle import CODE_FILES_FOR_COLAB, import_best_pt, pack_colab_upload_zip  # noqa: E402
from common import (  # noqa: E402
    compute_calibration_bins,
    compute_pr_curve_points,
    evaluate_and_package_run,
    fit_variant_preprocess_artifacts,
    resolve_feature_names,
    transform_dataframe,
)
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint, save_pt_checkpoint  # noqa: E402
from features.transform import FeatureTransformer  # noqa: E402
from train_serving import verify_shap_additivity  # noqa: E402


def _make_synthetic_olist_df(n: int = 120, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    categories = ["cama_mesa_banho", "beleza_saude", "esporte_lazer", "informatica_acessorios"]
    states = ["SP", "RJ", "MG", "BA"]
    pay_methods = ["credit_card", "boleto", "voucher"]

    est_days = rng.uniform(5.0, 28.0, size=n)
    delay_days = rng.uniform(-5.0, 12.0, size=n)
    delivery_days = np.maximum(1.0, est_days + delay_days)
    is_late = (delay_days > 0.0).astype(float)
    max_dist = rng.uniform(20.0, 1800.0, size=n)
    total_price = rng.uniform(30.0, 600.0, size=n)
    total_freight = rng.uniform(8.0, 85.0, size=n)
    item_count = rng.integers(1, 5, size=n)
    seller_count = rng.integers(1, 3, size=n)
    cust_state = rng.choice(states, size=n)
    sell_state = rng.choice(states, size=n)

    logit = -1.6 + 0.06 * (est_days - 12.0) + 0.0012 * max_dist + 0.35 * (seller_count - 1)
    prob = 1.0 / (1.0 + np.exp(-logit))
    y_low = (rng.random(n) < prob).astype(int)
    # Guarantee both classes exist in slices
    y_low[0] = 0
    y_low[1] = 1
    y_low[-2] = 0
    y_low[-1] = 1

    return pd.DataFrame(
        {
            "order_id": [f"ord_{i:05d}" for i in range(n)],
            "item_count": item_count.astype(float),
            "seller_count": seller_count.astype(float),
            "total_price": total_price,
            "total_freight": total_freight,
            "max_distance_km": max_dist,
            "freight_ratio": total_freight / np.maximum(total_price, 1.0),
            "est_days": est_days,
            "delivery_days": delivery_days,
            "delay_days": delay_days,
            "is_late": is_late,
            "same_state_flag": (cust_state == sell_state).astype(float),
            "purchase_dow": rng.integers(0, 7, size=n).astype(float),
            "purchase_month": rng.integers(1, 13, size=n).astype(float),
            "customer_state": cust_state,
            "seller_state": sell_state,
            "most_expensive_item_category": rng.choice(categories, size=n),
            "main_payment_method": rng.choice(pay_methods, size=n),
            "max_installments": rng.integers(1, 10, size=n).astype(float),
            "freight_anomaly": np.zeros(n, dtype=float),
            "low_score_flag": y_low,
            "late_delivery_flag": is_late.astype(int),
        }
    )


def _build_xgb_checkpoint(df: pd.DataFrame) -> dict[str, Any]:
    train_df = df.iloc[:80].copy()
    val_df = df.iloc[80:100].copy()
    test_df = df.iloc[100:].copy()

    prep = fit_variant_preprocess_artifacts(train_df, variant="clean")
    feat_names = resolve_feature_names(prep, scenario="A")
    X_tr = transform_dataframe(train_df, prep, scenario="A")[feat_names].to_numpy(dtype=np.float32)
    X_va = transform_dataframe(val_df, prep, scenario="A")[feat_names].to_numpy(dtype=np.float32)
    X_te = transform_dataframe(test_df, prep, scenario="A")[feat_names].to_numpy(dtype=np.float32)
    y_tr = train_df["low_score_flag"].to_numpy(dtype=np.int64)
    y_va = val_df["low_score_flag"].to_numpy(dtype=np.int64)
    y_te = test_df["low_score_flag"].to_numpy(dtype=np.int64)

    clf = xgb.XGBClassifier(
        n_estimators=20,
        max_depth=3,
        learning_rate=0.1,
        tree_method="hist",
        eval_metric="aucpr",
        early_stopping_rounds=5,
        random_state=42,
    )
    clf.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], verbose=False)
    booster = clf.get_booster()
    best_iter = getattr(clf, "best_iteration", None)
    if best_iter is not None:
        booster.set_attr(best_iteration=str(int(best_iter)))
    booster.feature_names = list(feat_names)
    model_bytes = booster.save_raw(raw_format="json")

    y_prob_va = clf.predict_proba(X_va)[:, 1]
    y_prob_te = clf.predict_proba(X_te)[:, 1]
    rec, threshold = evaluate_and_package_run(
        run_id="xgb_clean_m0_scena_stratified_s42",
        model_name="xgb",
        model_family="xgboost",
        scenario="A",
        target="M0",
        variant="clean",
        split_mode="stratified",
        seed=42,
        y_val=y_va,
        y_prob_val=y_prob_va,
        y_test=y_te,
        y_prob_test=y_prob_te,
        train_seconds=0.12,
        hyperparameters={"best_iteration": int(best_iter) if best_iter is not None else None},
        feature_count=len(feat_names),
        n_train=len(y_tr),
        pos_weight=1.0,
    )
    shap_check = verify_shap_additivity(booster, "xgboost", X_te, y_prob_te, atol=1e-4)

    return {
        "format_version": CHECKPOINT_FORMAT_VERSION,
        "model_id": "xgb_scenario_a_m0_clean",
        "model_family": "xgboost",
        "model_file": "model.json",
        "model_bytes": bytes(model_bytes),
        "preprocess": prep,
        "threshold": {
            "threshold": float(threshold),
            "metric": "f1_low",
            "val_score": float(rec["val_metrics"]["f1_low"]),
            "brier_test": float(rec["test_metrics"]["brier"]),
            "calibration_note": "Test calibration note",
            "data_version": "1",
        },
        "metadata": {
            "model_id": "xgb_scenario_a_m0_clean",
            "model_family": "xgboost",
            "scenario": "A",
            "target": "M0",
            "variant": "clean",
            "data_version": "1",
            "hyperparameters": {"best_iteration": int(best_iter) if best_iter is not None else None},
            "feature_count": len(feat_names),
            "val_metrics": rec["val_metrics"],
            "test_metrics": rec["test_metrics"],
            "pr_curve": compute_pr_curve_points(y_te, y_prob_te),
            "calibration_bins": compute_calibration_bins(y_te, y_prob_te),
            "shap_check": shap_check,
        },
        "active": {"active_model": "xgb_scenario_a_m0_clean", "data_version": "1"},
        "experiment_results": {
            "generated_at": "2026-11-27T00:00:00+00:00",
            "run_count": 1,
            "experiments": [rec],
            "pairwise_comparisons": [],
        },
    }


def test_colab_notebook_structure_and_syntax() -> None:
    nb_path = PROJECT_DIR / "04_ml" / "colab_train.ipynb"
    assert nb_path.is_file()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    cells = nb["cells"]
    assert len(cells) >= 7
    assert cells[0]["cell_type"] == "markdown"

    code_cells = [c for c in cells if c["cell_type"] == "code"]
    assert len(code_cells) == 6
    all_code = []
    for idx, cell in enumerate(code_cells):
        src = "".join(cell["source"])
        ast.parse(src)
        all_code.append(src)

    combined = "\n".join(all_code)
    for token in (
        "best.pt",
        "colab_results.zip",
        "verify_shap_additivity",
        "FeatureTransformer",
        "save_pt_checkpoint",
        "weights_only=True",
    ):
        assert token in combined, f"Missing expected token `{token}` in notebook"


def test_checkpoint_roundtrip_xgb_rf_and_unpickler_security(tmp_path: Path) -> None:
    df = _make_synthetic_olist_df()
    xgb_payload = _build_xgb_checkpoint(df)
    xgb_pt = tmp_path / "best.pt"
    save_pt_checkpoint(xgb_payload, xgb_pt)

    with zipfile.ZipFile(xgb_pt, "r") as zf:
        names = set(zf.namelist())
    assert any(n.endswith("/data.pkl") for n in names)
    assert any(n.endswith("/version") for n in names)

    loaded_xgb = load_pt_checkpoint(xgb_pt)
    assert loaded_xgb["format_version"] == CHECKPOINT_FORMAT_VERSION
    assert loaded_xgb["model_id"] == "xgb_scenario_a_m0_clean"
    assert isinstance(loaded_xgb["model_bytes"], (bytes, bytearray))

    # RandomForest joblib roundtrip in `best.pt`
    prep = xgb_payload["preprocess"]
    feat_names = resolve_feature_names(prep, scenario="A")
    X_tr = transform_dataframe(df.iloc[:80], prep, scenario="A")[feat_names].to_numpy(dtype=np.float32)
    y_tr = df.iloc[:80]["low_score_flag"].to_numpy(dtype=np.int64)
    rf = RandomForestClassifier(n_estimators=8, max_depth=3, random_state=42).fit(X_tr, y_tr)
    buf = io.BytesIO()
    joblib.dump(rf, buf)
    rf_pt = tmp_path / "rf_best.pt"
    save_pt_checkpoint(
        {
            **xgb_payload,
            "model_id": "rf_scenario_a_m0_clean",
            "model_family": "random_forest",
            "model_file": "model.joblib",
            "model_bytes": buf.getvalue(),
            "metadata": {
                **xgb_payload["metadata"],
                "model_id": "rf_scenario_a_m0_clean",
                "model_family": "random_forest",
            },
        },
        rf_pt,
    )
    rf_bundle = load_serving_bundle(rf_pt)
    assert rf_bundle is not None
    assert rf_bundle.model_family == "random_forest"

    # Protocol-2 compatibility (default `torch.save` on Colab uses protocol=2 with `_codecs.encode`)
    proto2_pt = tmp_path / "proto2.pt"
    with zipfile.ZipFile(proto2_pt, "w") as zf:
        zf.writestr("best/data.pkl", pickle.dumps({"ok": True, "blob": b"abc123"}, protocol=2))
        zf.writestr("best/version", "3\n")
        zf.writestr("best/byteorder", "little")
    assert load_pt_checkpoint(proto2_pt) == {"ok": True, "blob": b"abc123"}

    # Security: crafted unsafe global in pickle must be rejected
    class _EvilPayload:
        def __reduce__(self):
            import os

            return (os.system, ("echo blocked",))

    bad_pt = tmp_path / "evil.pt"
    with zipfile.ZipFile(bad_pt, "w") as zf:
        zf.writestr("archive/data.pkl", pickle.dumps(_EvilPayload()))
        zf.writestr("archive/version", "3\n")
        zf.writestr("archive/byteorder", "little")
    with pytest.raises(pickle.UnpicklingError):
        load_pt_checkpoint(bad_pt)


def test_serving_bundle_and_fastapi_serve_directly_from_best_pt(tmp_path: Path) -> None:
    df = _make_synthetic_olist_df()
    payload = _build_xgb_checkpoint(df)

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    best_pt = models_dir / "best.pt"
    save_pt_checkpoint(payload, best_pt)

    empty_output = tmp_path / "output"
    empty_output.mkdir(parents=True)

    # Direct directory containing only `best.pt`
    bundle = load_serving_bundle(models_dir)
    assert bundle is not None
    assert bundle.model_id == "xgb_scenario_a_m0_clean"
    sample = {
        "item_count": 2,
        "seller_count": 1,
        "total_price": 120.0,
        "total_freight": 24.0,
        "max_distance_km": 420.0,
        "est_days": 14.0,
        "same_state_flag": 0,
        "customer_state": "RJ",
        "seller_state": "SP",
        "category": "cama_mesa_banho",
        "main_payment_method": "credit_card",
        "max_installments": 3,
    }
    pred = predict_record_with_shap(bundle, sample)
    assert pred["model_loaded"] is True
    assert 0.0 <= pred["risk_score"] <= 1.0
    assert len(pred["shap_contributions"]) > 0

    class _FakeEmptyDb:
        async def list_collection_names(self) -> list[str]:
            return []

    settings = Settings(
        models_dir=models_dir,
        ml_output_dir=empty_output,
        mongo_uri="mongodb://127.0.0.1:27999",
        redis_url="",
    )
    app = create_app(settings)
    app.dependency_overrides[get_db_dep] = lambda: _FakeEmptyDb()
    with TestClient(app) as client:
        r_pred = client.post("/predict", json=sample)
        assert r_pred.status_code == 200
        body = r_pred.json()
        assert body["model_loaded"] is True
        assert body["model_id"] == "xgb_scenario_a_m0_clean"

        r_exp = client.get("/experiments")
        assert r_exp.status_code == 200
        exp_data = r_exp.json()
        assert exp_data["available"] is True
        run_ids = [item.get("run_id") for item in exp_data["items"] if "run_id" in item]
        assert "xgb_clean_m0_scena_stratified_s42" in run_ids


def test_pack_colab_upload_zip_and_import_best_pt(tmp_path: Path) -> None:
    fake_proj = tmp_path / "proj"
    for rel in CODE_FILES_FOR_COLAB:
        target = fake_proj / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((PROJECT_DIR / rel).read_text(encoding="utf-8"), encoding="utf-8")

    df = _make_synthetic_olist_df()
    spark_out = fake_proj / "02_spark" / "output"
    clean_dir = spark_out / "order_features_clean_orders.parquet"
    raw_dir = spark_out / "order_features_orders.parquet"
    clean_dir.mkdir(parents=True)
    raw_dir.mkdir(parents=True)
    df.to_parquet(clean_dir / "part-000.parquet", index=False)
    df.to_parquet(raw_dir / "part-000.parquet", index=False)
    # Junk files that must be skipped
    (clean_dir / ".DS_Store").write_bytes(b"junk")
    (clean_dir / ".part-000.parquet.crc").write_bytes(b"crc")

    ml_out = fake_proj / "04_ml" / "output"
    ml_out.mkdir(parents=True)
    splits_df = pd.DataFrame(
        {
            "order_id": df["order_id"],
            "split_stratified": ["train"] * 80 + ["val"] * 20 + ["test"] * 20,
            "split_temporal": ["train"] * 80 + ["val"] * 20 + ["test"] * 20,
        }
    )
    splits_df.to_parquet(ml_out / "splits.parquet", index=False)
    (ml_out / "splits_summary.json").write_text('{"n_orders": 120}\n', encoding="utf-8")

    full_zip = tmp_path / "full.zip"
    info_full = pack_colab_upload_zip(project_dir=fake_proj, output_zip=full_zip, include_raw_features=True)
    assert info_full["size_bytes"] > 0
    with zipfile.ZipFile(full_zip, "r") as zf:
        members = set(zf.namelist())
    assert "02_spark/__init__.py" in members
    assert "02_spark/output/order_features_clean_orders.parquet/part-000.parquet" in members
    assert "02_spark/output/order_features_orders.parquet/part-000.parquet" in members
    assert not any(".DS_Store" in m or m.endswith(".crc") for m in members)

    clean_only_zip = tmp_path / "clean_only.zip"
    pack_colab_upload_zip(project_dir=fake_proj, output_zip=clean_only_zip, include_raw_features=False)
    with zipfile.ZipFile(clean_only_zip, "r") as zf:
        clean_members = set(zf.namelist())
    assert not any("order_features_orders.parquet" in m for m in clean_members)

    # Simulate Colab import roundtrip back into fresh local folders
    xgb_payload = _build_xgb_checkpoint(df)
    best_pt = tmp_path / "best.pt"
    save_pt_checkpoint(xgb_payload, best_pt)

    results_zip = tmp_path / "colab_results.zip"
    with zipfile.ZipFile(results_zip, "w") as zf:
        zf.write(best_pt, arcname="best.pt")
        zf.writestr("predictions.parquet", b"")
    # Write a real predictions parquet into results_zip
    pred_buf = io.BytesIO()
    pd.DataFrame({"order_id": ["ord_00100"], "run_id": ["xgb_clean_m0_scena_stratified_s42"]}).to_parquet(
        pred_buf, index=False
    )
    with zipfile.ZipFile(results_zip, "w") as zf:
        zf.write(best_pt, arcname="best.pt")
        zf.writestr("experiment_results.json", json.dumps(xgb_payload["experiment_results"]))
        zf.writestr("predictions.parquet", pred_buf.getvalue())

    dest_models = tmp_path / "local_models"
    dest_output = tmp_path / "local_output"
    imp_info = import_best_pt(
        best_pt,
        results_zip_path=results_zip,
        models_dir=dest_models,
        output_dir=dest_output,
        write_mongo=False,
    )
    assert imp_info["imported"] is True
    assert imp_info["experiments_imported"] == 1
    assert (dest_models / "active.json").is_file()
    assert (dest_models / "best.pt").is_file()
    assert (dest_models / "xgb_scenario_a_m0_clean" / "model.json").is_file()
    assert (dest_output / "experiment_results.json").is_file()
    assert (dest_output / "predictions.parquet").is_file()

    # Check FeatureTransformer agrees cleanly with `load_serving_bundle`
    ft = FeatureTransformer(xgb_payload["preprocess"], scenario="A")
    assert len(ft.feature_names) == xgb_payload["metadata"]["feature_count"]
    loaded_bundle = load_serving_bundle(dest_models)
    assert loaded_bundle is not None
    assert loaded_bundle.model_id == "xgb_scenario_a_m0_clean"
