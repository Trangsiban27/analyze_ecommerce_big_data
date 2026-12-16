"""Audit Spark/Python/API parity against the already recorded G2 technical fixture."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit_v6 import ORDERS
from features.calibration import apply_platt_array
from features.spark_transform import transform_a_core_spark
from features.transform import FeatureTransformer
from v6_core_data import audit_core_data, require_unique
from v6_development_protocol import validate_source_lineage
from v6_exposure import sha_file

DEFAULT_SOURCE = ROOT / "dataset"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
DEFAULT_G2 = ROOT / "artifacts/v6/research/g2-serving-parity-fixture-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t11-spark-api-parity-v1"
TOLERANCE = 1e-9


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_hashes(root: Path, hashes: dict[str, str]) -> None:
    for name, expected in hashes.items():
        path = root / name
        if not path.is_file() or sha_file(path) != expected:
            raise ValueError(f"Artifact hash mismatch: {path}.")


def max_abs(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        raise ValueError(f"Parity arrays have different shapes: {left.shape} and {right.shape}.")
    return float(np.max(np.abs(left - right))) if left.size else 0.0


def run(source: Path, g1: Path, e1: Path, g2: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh T11 output directory: {output}")

    protocol = read_json(e1 / "evaluation_protocol.json")
    e1_run = read_json(e1 / "results/retrospective_run.json")
    g1_run = read_json(g1 / "development_run.json")
    g1_protocol = read_json(g1 / "protocol_manifest.json")
    g1_metadata = read_json(g1 / "xgb_bundle/metadata.json")
    g2_manifest = read_json(g2 / "g2_parity_manifest.json")
    if (g1_run["scope"] != "DEVELOPMENT_ONLY" or g1_run["test_metrics_computed"] is not False
            or e1_run["evaluation_status"] != "MEASURED_RETROSPECTIVE"
            or g2_manifest["status"] != "MEASURED_TECHNICAL_FIXTURE"):
        raise ValueError("Expected the sealed E1 retrospective and G2 technical fixture inputs.")
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "E1 protocol")
    for value, role in (
        (e1_run.get("source_lineage"), "E1 run record"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (g1_metadata.get("source_lineage"), "G1 bundle metadata"),
        (g2_manifest.get("source_lineage"), "G2 manifest"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from E1.")
    if (sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"] or
            protocol["g1_artifacts_sha256"] != g1_run["artifact_sha256"]):
        raise ValueError("Supplied G1 artifacts differ from the G1 run sealed by E1.")
    verify_hashes(g1, protocol["g1_artifacts_sha256"])
    verify_hashes(g1, g1_run["artifact_sha256"])
    verify_hashes(g1 / "xgb_bundle", g1_run["bundle"]["files_sha256"])
    verify_hashes(e1 / "results", e1_run["artifact_sha256"])
    verify_hashes(source, protocol["source_sha256"])
    verify_hashes(g2, {
        "g2_parity_summary.json": g2_manifest["parity_summary_sha256"],
        "report.md": g2_manifest["report_sha256"],
        "parity_scores.csv": g2_manifest["parity_scores_sha256"],
    })
    for name, expected in g2_manifest["input_sha256"].items():
        if name in {"source_manifest_sha256", "source_csv_digest_map_sha256"}:
            actual = sha256(json.dumps(protocol["source_sha256"], sort_keys=True,
                                       separators=(",", ":")).encode()).hexdigest()
            if expected != actual:
                raise ValueError("G2 CSV digest-map hash differs from the sealed E1 source hashes.")
            continue
        path = {
            "g1_development_run": g1 / "development_run.json",
            "g1_protocol": g1 / "protocol_manifest.json",
            "g1_bundle_metadata": g1 / "xgb_bundle/metadata.json",
            "e1_evaluation_protocol": e1 / "evaluation_protocol.json",
            "e1_retrospective_run": e1 / "results/retrospective_run.json",
            "e1_test_predictions": e1 / "results/test_predictions.parquet",
            "e1_test_membership": e1 / "results/test_membership.parquet",
        }[name]
        if sha_file(path) != expected:
            raise ValueError(f"G2 input lineage changed: {name}.")

    ledger = pd.read_csv(g2 / "parity_scores.csv", dtype={"order_id": "string"})
    if ledger["order_id"].isna().any() or ledger["order_id"].duplicated().any():
        raise ValueError("G2 parity ledger must contain unique non-null order IDs.")
    all_order_ids = pd.read_csv(source / ORDERS, usecols=["order_id"], dtype={"order_id": "string"})["order_id"]
    require_unique(pd.DataFrame({"order_id": all_order_ids}), ["order_id"], ORDERS)
    core, _ = audit_core_data(source, ledger["order_id"], all_order_ids)
    rows = ledger.merge(core, on="order_id", how="left", validate="one_to_one", suffixes=("", "_source"))
    if len(rows) != len(ledger) or rows["customer_state"].isna().any() or rows["customer_zip_prefix"].isna().any():
        raise ValueError("Feature reconstruction changed the recorded parity cohort.")

    bundle = g2 / "technical_fixture_bundle"
    preprocess = read_json(bundle / "preprocess.json")
    transformer = FeatureTransformer(preprocess, scenario="A")
    predictors = [*preprocess["scenario_a_numeric_features"], *preprocess["categorical_features"]]
    records = rows[predictors].to_dict(orient="records")
    python_matrix = transformer.transform_batch(records)

    api_root = ROOT / "api"
    if str(api_root) not in sys.path:
        sys.path.insert(0, str(api_root))
    from app.ml.commerce_risk import ARTIFACTS, artifact_digest, load_risk_bundle
    from app.ml.predictor import score_transformed_row

    bundle_hash = artifact_digest({name: (bundle / name).read_bytes() for name in ARTIFACTS})
    api_bundle, release = load_risk_bundle(bundle, bundle_hash)
    if release.evidence != "TECHNICAL_FIXTURE":
        raise ValueError("The API parity audit must load the G2 technical fixture bundle.")
    api_matrix = api_bundle.transformer.transform_batch(records)

    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.master("local[2]").appName("olist-v6-t11-spark-api-parity")
             .config("spark.ui.enabled", "false").config("spark.driver.host", "127.0.0.1").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        spark_version = spark.version
        spark_matrix = transform_a_core_spark(rows[predictors], preprocess, spark)
    finally:
        spark.stop()

    feature_names = transformer.feature_names
    if len(feature_names) != len(set(feature_names)) or len(feature_names) != python_matrix.shape[1]:
        raise ValueError("The saved feature schema has duplicate or missing columns.")
    if not np.array_equal(python_matrix, spark_matrix) or not np.array_equal(api_matrix, spark_matrix):
        raise ValueError("Spark, Python and API transformed feature vectors differ.")

    booster = xgb.Booster(model_file=bundle / "model.json")
    def score(matrix):
        dmatrix = xgb.DMatrix(matrix, feature_names=feature_names, nthread=1)
        raw = booster.predict(dmatrix)
        margin = booster.predict(dmatrix, output_margin=True)
        return raw, margin, apply_platt_array(raw, read_json(bundle / "threshold.json")["calibration"])

    python_raw, python_margin, python_calibrated = score(python_matrix)
    spark_raw, spark_margin, spark_calibrated = score(spark_matrix)
    api_rows = [score_transformed_row(api_bundle, row.reshape(1, -1)) for row in api_matrix]
    api_calibrated = np.asarray([values[0] for values in api_rows], dtype=float)
    api_raw = np.asarray([values[1] for values in api_rows], dtype=float)
    api_margin = np.asarray([values[2] for values in api_rows], dtype=float)
    threshold = float(api_bundle.threshold)
    historical = {
        "python_vs_g2_batch_raw": max_abs(python_raw, ledger["batch_raw_score"].to_numpy(float)),
        "python_vs_g2_api_raw": max_abs(python_raw, ledger["api_raw_score"].to_numpy(float)),
        "python_vs_g2_calibrated": max_abs(python_calibrated, ledger["api_calibrated_score"].to_numpy(float)),
    }
    checks = {
        "python_vs_spark_raw": max_abs(python_raw, spark_raw),
        "python_vs_api_raw": max_abs(python_raw, api_raw),
        "spark_vs_api_raw": max_abs(spark_raw, api_raw),
        "python_vs_spark_margin": max_abs(python_margin, spark_margin),
        "python_vs_api_margin": max_abs(python_margin, api_margin),
        "spark_vs_api_margin": max_abs(spark_margin, api_margin),
        "python_vs_spark_calibrated": max_abs(python_calibrated, spark_calibrated),
        "python_vs_api_calibrated": max_abs(python_calibrated, api_calibrated),
        "spark_vs_api_calibrated": max_abs(spark_calibrated, api_calibrated),
        "threshold_abs_diff": float(np.max(np.abs(ledger["api_threshold"].to_numpy(float) - threshold))),
    }
    if max(checks.values()) > TOLERANCE:
        raise ValueError(f"Spark/API parity exceeded tolerance {TOLERANCE}: {checks}.")
    spark_decision = spark_calibrated >= threshold
    api_decision = api_calibrated >= threshold
    python_decision = python_calibrated >= threshold
    if not np.array_equal(spark_decision, api_decision) or not np.array_equal(python_decision, api_decision):
        raise ValueError("Spark/Python/API threshold decisions differ.")

    output.mkdir(parents=True, exist_ok=False)
    result = pd.DataFrame({
        "order_id": rows["order_id"],
        "python_raw_score": python_raw,
        "spark_raw_score": spark_raw,
        "api_raw_score": api_raw,
        "e1_raw_score": ledger["e1_raw_score"],
        "python_raw_margin": python_margin,
        "spark_raw_margin": spark_margin,
        "api_raw_margin": api_margin,
        "python_calibrated_score": python_calibrated,
        "spark_calibrated_score": spark_calibrated,
        "api_calibrated_score": api_calibrated,
        "e1_calibrated_score": ledger["e1_calibrated_score"],
        "threshold": threshold,
        "spark_decision": spark_decision,
        "api_decision": api_decision,
        "python_decision": python_decision,
    })
    result.to_csv(output / "spark_parity_scores.csv", index=False)
    summary = {
        "source_lineage": source_lineage,
        "status": "PASS_TECHNICAL_FIXTURE",
        "source": "G2 technical fixture derived from G1 DEVELOPMENT_ONLY booster and E1 retrospective test",
        "n_rows": len(rows), "n_features": len(feature_names), "feature_names_exact": True,
        "feature_vectors_exact": bool(np.array_equal(python_matrix, spark_matrix)),
        "api_feature_vectors_exact": bool(np.array_equal(api_matrix, spark_matrix)),
        "n_vector_mismatch": int(np.any(python_matrix != spark_matrix, axis=1).sum()),
        "n_threshold_decision_mismatch_spark_api": int(np.not_equal(spark_decision, api_decision).sum()),
        "n_threshold_decision_mismatch_python_api": int(np.not_equal(python_decision, api_decision).sum()),
        "threshold": threshold, "score_tolerance": TOLERANCE,
        "max_abs_diff": checks, "historical_g2_cross_runtime_max_abs_diff": historical,
        "test_independence_status": protocol["test_independence_status"],
        "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "runtime": {"python": platform.python_version(), "spark": spark_version, "xgboost": xgb.__version__},
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = f"""# T11 · Spark/Python/API parity audit

**Kết quả:** PASS trên technical fixture, {len(rows):,} dòng hợp lệ và {len(feature_names)} feature. Không huấn luyện hoặc tính lại metric test; inference dùng booster, preprocessing và calibration đã đóng gói. Ledger G2/E1 chỉ dùng đối chiếu lineage và sai lệch cross-runtime.

| Đối chiếu | Sai số tuyệt đối lớn nhất |
|---|---:|
""" + "\n".join(f"| `{name}` | {value:.3g} |" for name, value in checks.items()) + f"""

- Cohort E1 có 13.558 đơn `S_A`; 12.541 đơn qua contract/range API được đối chiếu. 1.017 đơn OOD không thuộc parity vector/score.
- Vector Spark/Python/API: khớp chính xác {len(rows):,}/{len(rows):,}; schema và thứ tự feature khớp bundle.
- Threshold: `{threshold:.12g}`; quyết định Spark/API và Python/API: 0 mismatch.
- Ngưỡng score: `{TOLERANCE}`. Runtime: Python {platform.python_version()}, PySpark {spark_version}, XGBoost {xgb.__version__}.
- Artifact G2 lịch sử chạy trên runtime khác; sai lệch xác suất tối đa được ghi riêng trong `summary.json`, không dùng làm cổng parity cùng runtime.
- Scope vẫn `TECHNICAL_FIXTURE`; bundle G1 là `DEVELOPMENT_ONLY`, test `partially_exposed`, protocol `draft`. Đây chưa phải gate release trên bundle `EVALUATED_V6`.
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    input_hashes = {
        "g1_development_run": sha_file(g1 / "development_run.json"),
        "g1_preprocess": sha_file(bundle / "preprocess.json"),
        "g1_model": sha_file(bundle / "model.json"),
        "g1_threshold": sha_file(bundle / "threshold.json"),
        "e1_protocol": sha_file(e1 / "evaluation_protocol.json"),
        "e1_run": sha_file(e1 / "results/retrospective_run.json"),
        "g2_manifest": sha_file(g2 / "g2_parity_manifest.json"),
        "g2_parity_scores": sha_file(g2 / "parity_scores.csv"),
        "g2_summary": sha_file(g2 / "g2_parity_summary.json"),
        "source_hashes": protocol["source_sha256"],
    }
    manifest = {
        "run_id": "v6-t11-spark-api-parity-r1", "status": summary["status"],
        "source_lineage": source_lineage,
        "input_sha256": input_hashes,
        "code_sha256": {
            "04_ml/run_v6_t11_spark_parity.py": sha_file(Path(__file__)),
            "features/spark_transform.py": sha_file(ROOT / "features/spark_transform.py"),
            "features/transform.py": sha_file(ROOT / "features/transform.py"),
            "features/calibration.py": sha_file(ROOT / "features/calibration.py"),
            "04_ml/v6_core_data.py": sha_file(ROOT / "04_ml/v6_core_data.py"),
            "04_ml/v6_development_protocol.py": sha_file(ROOT / "04_ml/v6_development_protocol.py"),
        },
        "summary_sha256": sha_file(output / "summary.json"),
        "report_sha256": sha_file(output / "report.md"),
        "scores_sha256": sha_file(output / "spark_parity_scores.csv"),
        "summary": summary,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--g1-dir", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e1-dir", type=Path, default=DEFAULT_E1)
    parser.add_argument("--g2-dir", type=Path, default=DEFAULT_G2)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.source_dir, args.g1_dir, args.e1_dir, args.g2_dir, args.output_dir)
    print(args.output_dir / "report.md")


if __name__ == "__main__":
    main()
