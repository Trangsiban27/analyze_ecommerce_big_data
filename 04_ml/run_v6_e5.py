"""Compare V6 temporal evaluation with a retrospective random split under H maturity."""

from __future__ import annotations

import argparse
from html import escape
import json
import math
from pathlib import Path
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from audit_v6 import ORDERS, PURCHASE, ROOT, development_data, parse_columns
from preflight_v6 import development_membership, write_json
from run_v6_development import fit_preprocess
from v6_core_data import audit_core_data, require_unique
from v6_development_protocol import validate_source_lineage
from v6_exposure import hash_ids, sha_file

from features.calibration import apply_platt_array, fit_platt_calibration
from features.transform import FeatureTransformer


DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e5-retrospective-h60-v1"
SEED = 42
RANDOM_FRACTIONS = {"train": 0.70, "val_calibrate": 0.10, "test": 0.20}
MONTHLY_MIN_POSITIVE = 200
MONTHLY_MIN_NEGATIVE = 200


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def metric_row(frame: pd.DataFrame, scores: np.ndarray, *, model: str, cohort: str,
               score_kind: str = "calibrated") -> dict:
    label_column = "label_main" if "label_main" in frame else "y_main"
    y = frame[label_column].to_numpy(dtype=int)
    ids = frame["order_id"].to_numpy(dtype=str)
    ranked = np.lexsort((ids, -scores))
    k = math.ceil(0.10 * len(frame))
    caught = int(y[ranked[:k]].sum())
    return {
        "cohort": cohort, "model": model, "n_labeled": len(frame), "n_positive": int(y.sum()),
        "n_negative": int(len(y) - y.sum()), "prevalence": float(y.mean()),
        "ap": float(average_precision_score(y, scores)), "recall_at_10pct": caught / int(y.sum()),
        "precision_at_10pct": caught / k, "top_k": k,
        "brier": float(np.mean((scores - y) ** 2)), "score_kind": score_kind,
    }


def monthly_temporal(e1_dir: Path, source: Path, protocol: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    result = e1_dir / "results"
    membership = pd.read_parquet(result / "test_membership.parquet")
    membership = membership.loc[
        membership["scenario"].eq("primary") & membership["split"].eq("test"),
    ].copy()
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", PURCHASE], dtype={"order_id": "string"})
    parse_columns(orders, [PURCHASE])
    membership = membership.merge(orders, on="order_id", how="left", validate="one_to_one")
    if membership[PURCHASE].isna().any() or membership["order_id"].duplicated().any():
        raise ValueError("Temporal E1 test membership failed its order timestamp join.")
    membership["purchase_month"] = membership[PURCHASE].dt.to_period("M").astype(str)
    membership["is_labeled"] = membership["disposition"].eq("S_A")
    month_rows = []
    predictions = pd.read_parquet(result / "test_predictions.parquet")
    predictions = predictions.loc[predictions["scenario"].eq("primary")].copy()
    if predictions.duplicated(["model", "order_id"]).any():
        raise ValueError("E1 primary test predictions contain duplicate model/order keys.")
    expected_ids = set(membership.loc[membership["disposition"].eq("S_A"), "order_id"].astype(str))
    if not expected_ids:
        raise ValueError("E1 temporal cohort has no labeled S_A rows.")
    for model, group in predictions.groupby("model", sort=True):
        if set(group["order_id"].astype(str)) != expected_ids:
            raise ValueError(f"E1 prediction membership differs from S_A for model {model}.")
        labels = membership.set_index("order_id")["label_main"].reindex(group["order_id"])
        if not np.array_equal(labels.to_numpy(dtype=int), group["y_main"].to_numpy(dtype=int)):
            raise ValueError(f"E1 predictions carry labels inconsistent with membership for model {model}.")
    for month, group in membership.groupby("purchase_month", sort=True):
        matured = group["matured"].astype(bool)
        labeled = group.loc[group["is_labeled"]].copy()
        positive = int(labeled["label_main"].eq(1).sum())
        negative = int(labeled["label_main"].eq(0).sum())
        reportable = positive >= MONTHLY_MIN_POSITIVE and negative >= MONTHLY_MIN_NEGATIVE
        base = {
            "purchase_month": month, "n_all": len(group), "n_matured": int(matured.sum()),
            "n_right_censored": int((~matured).sum()),
            "n_labeled_S_A": len(labeled), "n_positive": positive, "n_negative": negative,
            "n_delivered_after_H": int(group["disposition"].eq("DELIVERED_AFTER_H").sum()),
            "n_delivery_unknown": int(group["disposition"].eq("DELIVERY_UNOBSERVED_AT_EVAL").sum()),
            "n_missing_review_in_H": int(group["disposition"].eq("MISSING_REVIEW_IN_H").sum()),
            "maturity_rate": float(matured.mean()) if len(group) else None,
            "label_coverage_of_matured": float(len(labeled) / matured.sum()) if matured.sum() else None,
            "prevalence": float(positive / len(labeled)) if len(labeled) else None,
            "minimum_class_count_for_metrics": min(positive, negative), "metrics_reportable": reportable,
        }
        if reportable:
            labeled = labeled.merge(predictions, on="order_id", how="left", validate="one_to_many")
            if labeled["calibrated_score"].isna().any():
                raise ValueError(f"Missing E1 scores in reportable month {month}.")
            for model, model_frame in labeled.groupby("model", sort=True):
                scores = model_frame["calibrated_score"].to_numpy(dtype=float)
                values = metric_row(model_frame, scores, model=model, cohort=month)
                month_rows.append({**base, **values})
        else:
            for model in protocol["model_families"]:
                month_rows.append({**base, "cohort": month, "model": model, "ap": None,
                                   "recall_at_10pct": None, "precision_at_10pct": None, "brier": None,
                                   "score_kind": "calibrated"})
    return pd.DataFrame(month_rows), membership


def legacy_test_ids(legacy_dir: Path, clean_features: Path) -> tuple[set[str], set[str], dict]:
    recorded: set[str] = set()
    reconstructed: set[str] = set()
    evidence = {}
    predictions_path = legacy_dir / "predictions.parquet"
    if predictions_path.is_file():
        predictions = pd.read_parquet(predictions_path, columns=["order_id", "split"])
        recorded = set(predictions.loc[predictions["split"].eq("test"), "order_id"].dropna().astype(str))
        evidence["recorded_prediction_test_ids"] = len(recorded)
    week7_path = legacy_dir / "week7_ml_experiments.json"
    split_path = legacy_dir / "splits.parquet"
    if week7_path.is_file() and split_path.is_file() and clean_features.exists():
        week7 = load_json(week7_path)
        m1 = week7.get("e6_m1_and_literature", {}).get("m1_runs", [])
        if m1:
            split = pd.read_parquet(split_path, columns=["order_id", "split"])
            clean = pd.read_parquet(clean_features, columns=["order_id"])
            if (split["order_id"].notna().all() and split["order_id"].is_unique and
                    clean["order_id"].notna().all() and clean["order_id"].is_unique):
                candidate = set(split.loc[split["split"].eq("test"), "order_id"].astype(str)) & set(clean["order_id"].astype(str))
                expected = [row.get("n_test") for row in m1 if row.get("split_mode") == "stratified" and row.get("variant") == "clean"]
                if expected and all(len(candidate) == value for value in expected):
                    reconstructed = candidate
        evidence["reconstructed_m1_test_ids"] = len(reconstructed)
    return recorded, reconstructed, evidence


def random_split_ids(order_ids: pd.Series) -> pd.Series:
    ids = np.array(sorted(order_ids.dropna().astype(str).unique()), dtype=object)
    if len(ids) != len(order_ids):
        raise ValueError("Random pool order IDs must be unique and non-null.")
    shuffled = np.random.default_rng(SEED).permutation(ids)
    n_train = int(len(ids) * RANDOM_FRACTIONS["train"])
    n_calibrate = int(len(ids) * RANDOM_FRACTIONS["val_calibrate"])
    assignment = np.empty(len(ids), dtype=object)
    assignment[:n_train] = "train"
    assignment[n_train:n_train + n_calibrate] = "val_calibrate"
    assignment[n_train + n_calibrate:] = "test"
    mapping = dict(zip(shuffled, assignment, strict=True))
    return order_ids.astype("string").map(mapping).rename("random_split")


def random_fit_predict(train: pd.DataFrame, calibrate: pd.DataFrame, test: pd.DataFrame,
                       predictors: list[str], g1: Path) -> tuple[pd.DataFrame, dict]:
    selected = load_json(g1 / "development_trials.json")["selected"]
    preprocess = fit_preprocess(train, predictors)
    transformer = FeatureTransformer(preprocess)
    matrices = {
        name: transformer.transform_batch(frame[predictors].to_dict("records"))
        for name, frame in (("train", train), ("val_calibrate", calibrate), ("test", test))
    }
    y_train = train["label_main"].to_numpy(dtype=int)
    y_cal = calibrate["label_main"].to_numpy(dtype=int)
    if np.unique(y_train).size != 2 or np.unique(y_cal).size != 2:
        raise ValueError("Random train/calibration cohorts must contain both classes.")
    scores: dict[str, dict[str, np.ndarray]] = {}
    estimators = {}

    prior = float(y_train.mean())
    scores["constant"] = {"val_calibrate": np.full(len(calibrate), prior), "test": np.full(len(test), prior)}

    lr_params = selected["logistic"]["parameters"]
    logistic = make_pipeline(StandardScaler(with_mean=False), LogisticRegression(**lr_params))
    logistic.fit(matrices["train"], y_train)
    scores["logistic"] = {name: logistic.predict_proba(matrices[name])[:, 1]
                           for name in ("val_calibrate", "test")}
    estimators["logistic"] = lr_params

    rf_params = selected["random_forest"]["parameters"]
    forest = RandomForestClassifier(**rf_params).fit(matrices["train"], y_train)
    scores["random_forest"] = {name: forest.predict_proba(matrices[name])[:, 1]
                               for name in ("val_calibrate", "test")}
    estimators["random_forest"] = rf_params

    xgb_params = dict(selected["xgboost"]["parameters"])
    rounds = int(xgb_params.pop("tree_rounds"))
    weight_mode = xgb_params.pop("weight_mode")
    if weight_mode == "negative_to_positive_train":
        xgb_params["scale_pos_weight"] = float((len(y_train) - y_train.sum()) / y_train.sum())
    feature_names = transformer.feature_names
    dtrain = xgb.DMatrix(matrices["train"], label=y_train, feature_names=feature_names, nthread=2)
    booster = xgb.train(xgb_params, dtrain, num_boost_round=rounds)
    scores["xgboost"] = {
        name: booster.predict(xgb.DMatrix(matrices[name], feature_names=feature_names, nthread=2))
        for name in ("val_calibrate", "test")
    }
    estimators["xgboost"] = {**xgb_params, "tree_rounds": rounds, "weight_mode": weight_mode}

    spark_settings = selected["spark_gbt"]["parameters"]
    model_status = {name: "MEASURED_RANDOM_SPLIT" for name in scores}
    java = shutil.which("java")
    java_runtime = False
    if java is not None:
        try:
            probe = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=5)
            java_runtime = probe.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            java_runtime = False
    if not java_runtime:
        model_status["spark_gbt"] = "NOT_RUN_ENVIRONMENT: Java Runtime unavailable"
    else:
        from pyspark.ml.classification import GBTClassifier
        from pyspark.ml.functions import array_to_vector, vector_to_array
        from pyspark.sql import SparkSession, functions as F

        scores["spark_gbt"] = {}
        spark = (SparkSession.builder.master("local[2]").appName("olist-v6-e5-random-gbt")
                 .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2")
                 .config("spark.driver.host", "127.0.0.1").getOrCreate())
        try:
            if spark.version != spark_settings["spark_version"]:
                raise ValueError("Spark version differs from the frozen V6 development setting.")
            with TemporaryDirectory(prefix="olist-v6-e5-spark-") as directory:
                inputs = pd.concat([
                    train[["order_id", "label_main"]].assign(split="train", vector=matrices["train"].tolist()),
                    calibrate[["order_id", "label_main"]].assign(split="val_calibrate", vector=matrices["val_calibrate"].tolist()),
                    test[["order_id", "label_main"]].assign(split="test", vector=matrices["test"].tolist()),
                ], ignore_index=True)
                parquet = Path(directory) / "random_split.parquet"
                inputs.to_parquet(parquet, index=False)
                data = (spark.read.parquet(str(parquet)).withColumn("features", array_to_vector("vector"))
                        .withColumn("label", F.col("label_main").cast("double")))
                settings = {key: value for key, value in spark_settings.items() if key != "spark_version"}
                model = GBTClassifier(**settings).fit(data.where(F.col("split") == "train"))
                result = model.transform(data.where(F.col("split") != "train")).select(
                    "order_id", "split", vector_to_array("probability")[1].alias("score"),
                ).toPandas()
            for split in ("val_calibrate", "test"):
                keyed = result.loc[result["split"].eq(split)].set_index("order_id")["score"]
                scores["spark_gbt"][split] = keyed.reindex(
                    calibrate["order_id"] if split == "val_calibrate" else test["order_id"],
                ).to_numpy(dtype=float)
            estimators["spark_gbt"] = spark_settings
            model_status["spark_gbt"] = "MEASURED_RANDOM_SPLIT"
        finally:
            spark.stop()

    predictions, calibration_info = [], {}
    for model_name, by_split in scores.items():
        calibration = fit_platt_calibration(y_cal, by_split["val_calibrate"])
        calibrated = apply_platt_array(by_split["test"], calibration)
        calibration_info[model_name] = calibration or {"method": "identity", "reason": "constant_or_degenerate_validation_scores"}
        predictions.append(pd.DataFrame({
            "model": model_name, "order_id": test["order_id"].astype(str).to_numpy(),
            "y_main": test["label_main"].to_numpy(dtype=int), "raw_score": by_split["test"],
            "calibrated_score": calibrated,
        }))
    return pd.concat(predictions, ignore_index=True), {
        "parameters": estimators, "calibration": calibration_info, "model_status": model_status,
    }


def monthly_chart_svg(monthly: pd.DataFrame) -> str:
    data = monthly.loc[monthly["model"].eq("xgboost")].sort_values("purchase_month").reset_index(drop=True)
    width, height = 980, 650
    left, right = 86, 32
    plot_width = width - left - right
    top_panel = (72, 286)
    bottom_panel = (366, 580)
    bottom_max = float(data[["ap", "recall_at_10pct", "brier"]].max().max())
    bottom_max = max(0.20, math.ceil(bottom_max / 0.05) * 0.05)
    x_positions = [left + plot_width * i / max(len(data) - 1, 1) for i in range(len(data))]
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:Arial,sans-serif;fill:#243044}.title{font-size:22px;font-weight:700}.label{font-size:14px}.small{font-size:12px}</style>',
        '<text x="86" y="34" class="title">E5 · Temporal test H=60 · XGBoost theo tháng mua</text>',
    ]

    def draw_panel(bounds, series, maximum, title, ticks):
        y_top, y_bottom = bounds
        elements.append(f'<text x="{left}" y="{y_top - 16}" class="label" font-weight="700">{escape(title)}</text>')
        for tick in ticks:
            y = y_bottom - (tick / maximum) * (y_bottom - y_top)
            elements.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#dfe4ea"/>')
            elements.append(f'<text x="{left-12}" y="{y+4:.1f}" class="small" text-anchor="end">{tick:.2f}</text>')
        elements.append(f'<line x1="{left}" y1="{y_top}" x2="{left}" y2="{y_bottom}" stroke="#667085"/>')
        elements.append(f'<line x1="{left}" y1="{y_bottom}" x2="{width-right}" y2="{y_bottom}" stroke="#667085"/>')
        for idx, row in data.iterrows():
            x = x_positions[idx]
            elements.append(f'<text x="{x:.1f}" y="{y_bottom+22}" class="small" text-anchor="middle">{escape(str(row.purchase_month))}</text>')
        legend_x, legend_y = left + 8, y_top + 18
        for title, column, color in series:
            points = []
            for idx, value in enumerate(data[column]):
                if pd.notna(value):
                    y = y_bottom - (float(value) / maximum) * (y_bottom - y_top)
                    points.append((x_positions[idx], y))
            if points:
                point_text = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
                elements.append(f'<polyline points="{point_text}" fill="none" stroke="{color}" stroke-width="2.5"/>')
                for x, y in points:
                    elements.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')
            elements.append(f'<line x1="{legend_x}" y1="{legend_y}" x2="{legend_x+22}" y2="{legend_y}" stroke="{color}" stroke-width="3"/>')
            elements.append(f'<text x="{legend_x+28}" y="{legend_y+4}" class="small">{escape(title)}</text>')
            legend_x += 200 if len(series) <= 2 else 155

    draw_panel(top_panel, [("Tỷ lệ low rating", "prevalence", "#147d72"),
                           ("Nhãn / matured", "label_coverage_of_matured", "#c2413b")], 1.0,
               "Coverage và prevalence", [0.0, 0.25, 0.50, 0.75, 1.0])
    draw_panel(bottom_panel, [("AP", "ap", "#2563eb"), ("Recall@10%", "recall_at_10pct", "#d97706"),
                              ("Brier", "brier", "#15803d")], bottom_max,
               "Metric (chỉ tháng đủ 200 dương và 200 âm)",
               [round(bottom_max * fraction, 2) for fraction in (0.0, 0.25, 0.5, 0.75, 1.0)])
    elements += [
        f'<text x="{width/2:.0f}" y="630" class="small" text-anchor="middle">Tháng mua</text>',
        '</svg>',
    ]
    return "\n".join(elements) + "\n"


def report_text(summary: dict, monthly: pd.DataFrame, comparison: pd.DataFrame, exposure: pd.DataFrame) -> str:
    random_train_overlap = next(row for row in summary["temporal_test_orders_by_random_split"]
                                if row["random_split"] == "train")
    rows = [
        "# E5 V6 · Temporal và random trên cohort H=60",
        "",
        "Đây là phép so sánh hồi cứu trên cùng định nghĩa nhãn `FIRST_VALID_REVIEW_ANSWER` và cùng điều kiện matured/giao/review trong H. Giao thức chính thức vẫn `draft`; test `partially_exposed`. Random được chia theo `order_id` trước khi lọc nhãn, trên toàn cửa sổ mua V6 đến `b4`; do đó nó có thể học từ đơn muộn hơn một phần đơn test. Chênh lệch temporal–random là mô tả độ lạc quan của random split, không phải ước lượng nhân quả hay kiểm định độc lập.",
        "",
        "## Cohort và maturity",
        "",
        f"Mốc quan sát proxy: `{summary['observation_end']}`; H = {summary['H_primary_days']} ngày. Temporal test gồm {summary['temporal']['n_candidate']:,} đơn ứng viên, {summary['temporal']['n_matured']:,} đủ H và {summary['temporal']['n_labeled']:,} `S_A`. Random test gồm {summary['random_test']['n_candidate']:,} đơn ứng viên, {summary['random_test']['n_matured']:,} đủ H và {summary['random_test']['n_labeled']:,} `S_A`. Phân hoạch và mẫu số theo split ở [random cohort coverage](random_cohort_coverage.csv).",
        "",
        "## Temporal theo tháng mua",
        "",
        "Bảng metric chỉ tính tháng có ít nhất 200 nhãn dương và 200 nhãn âm; tháng không đủ H hoặc không đủ lớp vẫn có coverage/prevalence nhưng metric để null. [Metric tháng × model](monthly_temporal_metrics.csv) · [Biểu đồ SVG](monthly_temporal_metrics.svg)",
        "",
        "| Tháng | Đơn | Đủ H | Censored | `S_A` | Dương | Tỷ lệ có nhãn/đủ H | AP XGBoost | Recall@10% | Brier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    xgb = monthly.loc[monthly["model"].eq("xgboost")].sort_values("purchase_month")
    for row in xgb.itertuples():
        fmt = lambda value: "—" if pd.isna(value) else f"{value:.4f}"
        rows.append(f"| {row.purchase_month} | {row.n_all:,} | {row.n_matured:,} | {row.n_right_censored:,} | {row.n_labeled_S_A:,} | {row.n_positive:,} | {fmt(row.label_coverage_of_matured)} | {fmt(row.ap)} | {fmt(row.recall_at_10pct)} | {fmt(row.brier)} |")
    rows += [
        "",
        "## Temporal và random test",
        "",
        "Hai test khác ngày mua và quy mô train; mọi chênh lệch cần đọc cùng coverage, không gán riêng cho temporal decay. Random model dùng cấu hình đã chọn trong development V6; calibration fit trên random `val_calibrate`, test random không dùng để chọn cấu hình.",
        "",
        "| Model | AP temporal | AP random | Δ AP (random − temporal) | Recall@10% temporal | Recall@10% random | Brier temporal | Brier random |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in comparison.sort_values("model").itertuples():
        values = [row.ap_temporal, row.ap_random, row.delta_ap_random_minus_temporal,
                  row.recall_at_10pct_temporal, row.recall_at_10pct_random, row.brier_temporal, row.brier_random]
        rows.append("| " + row.model + " | " + " | ".join("—" if pd.isna(value) else f"{value:.4f}" for value in values) + " |")
    skipped = [f"{model}: {status}" for model, status in summary["random_model_status"].items()
               if not status.startswith("MEASURED_")]
    if skipped:
        rows += ["", "Random model chưa đo đầy đủ: " + "; ".join(skipped) + "."]
    rows += [
        "",
        "## Overlap với test cũ",
        "",
        f"Random train chứa {random_train_overlap['n_temporal_test_S_A_in_split']:,} nhãn thuộc temporal test ({random_train_overlap['share_of_temporal_test_S_A']:.2%} mẫu `S_A` temporal); do đó hai phép đo không độc lập. Overlap legacy tính từ ID test lưu và M1 test có thể tái dựng; xem [overlap giữa hai phép chia](temporal_random_split_overlap.csv) và [bảng exposure legacy](legacy_test_overlap.csv). Random chia theo order, không gom cụm theo khách/review. Human viewing history không có trong artifact; kết quả vẫn là hồi cứu.",
        "",
        "| Population | n | Giao với legacy test IDs | Tỷ lệ |",
        "|---|---:|---:|---:|",
    ]
    for row in exposure.itertuples():
        rows.append(f"| {row.population} | {row.n_orders:,} | {row.n_legacy_overlap:,} | {row.overlap_rate:.2%} |")
    rows += [
        "",
        "Không gọi chênh lệch này là temporal decay do mô hình: tỷ lệ nhãn, censoring, tháng mua và quy mô train khác nhau; hơn nữa, test V6 có overlap legacy và lịch sử xem kết quả của con người chưa biết. [Manifest và lineage](e5_manifest.json) · [Coverage random theo tháng/split](random_cohort_coverage.csv)",
    ]
    return "\n".join(rows) + "\n"


def run(g0: Path, g1: Path, e1: Path, source: Path, legacy_dir: Path,
        clean_features: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"E5 output already exists: {output}")
    lock = e1 / "evaluation_protocol.json"
    protocol_sha = sha_file(lock)
    protocol = load_json(lock)
    e1_run = load_json(e1 / "results/retrospective_run.json")
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    g0_split_manifest = load_json(g0 / "split_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_bundle_metadata = load_json(g1 / "xgb_bundle/metadata.json")
    if e1_run["evaluation_protocol_sha256"] != protocol_sha:
        raise ValueError("E1 result does not match its protocol hash.")
    if sha_file(g0 / "split_manifest.json") != g0_manifest["artifacts_sha256"]["split_manifest.json"]:
        raise ValueError("G0 split manifest hash differs from its protocol.")
    source_lineage = validate_source_lineage(g0_manifest.get("source_lineage"), "G0")
    for value, role in (
        (g0_split_manifest.get("source_lineage"), "G0 split manifest"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (g1_bundle_metadata.get("source_lineage"), "G1 bundle metadata"),
        (protocol.get("source_lineage"), "E1 protocol"),
        (e1_run.get("source_lineage"), "E1 run record"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if sha_file(g0 / "protocol_manifest.json") != protocol["g0_protocol_sha256"] or \
            g1_protocol["ref_g0_protocol_sha256"] != protocol["g0_protocol_sha256"]:
        raise ValueError("G0 protocol lineage differs from the E1/G1 record.")
    if protocol["scope"] != "RETROSPECTIVE_OBSERVATION_PROXY" or protocol["H_primary_days"] != 60:
        raise ValueError("E5 expects the V6 H=60 retrospective observation protocol.")
    for name, expected in protocol["source_sha256"].items():
        if sha_file(source / name) != expected:
            raise ValueError(f"Source hash mismatch: {name}.")
    for name, expected in e1_run["artifact_sha256"].items():
        if sha_file(e1 / "results" / name) != expected:
            raise ValueError(f"E1 artifact hash mismatch: {name}.")
    for name, expected in g1_run["artifact_sha256"].items():
        if sha_file(g1 / name) != expected:
            raise ValueError(f"G1 artifact hash mismatch: {name}.")
    for name, expected in g1_run["bundle"]["files_sha256"].items():
        if sha_file(g1 / "xgb_bundle" / name) != expected:
            raise ValueError(f"G1 model bundle hash mismatch: {name}.")

    monthly, temporal_membership = monthly_temporal(e1, source, protocol)
    temporal_predictions = pd.read_parquet(e1 / "results/test_predictions.parquet")
    temporal_predictions = temporal_predictions.loc[temporal_predictions["scenario"].eq("primary")]
    temporal_labeled = temporal_membership.loc[temporal_membership["disposition"].eq("S_A")]

    boundaries = list(map(pd.Timestamp, protocol["boundaries_b0_to_b4"]))
    observation_end = pd.Timestamp(protocol["scenarios"]["primary"])
    pool, label_audit = development_data(source, observation_end, boundaries[0])
    pool = pool.loc[pool[PURCHASE].lt(boundaries[4])].copy()
    pool_membership = development_membership(pool, "random_pool", observation_end, protocol["H_primary_days"])
    all_orders = pd.read_csv(source / ORDERS, usecols=["order_id"], dtype={"order_id": "string"})
    require_unique(all_orders, ["order_id"], ORDERS)
    features, feature_audit = audit_core_data(source, pool["order_id"], all_orders["order_id"])
    random_membership = pool_membership[["order_id", "disposition", "matured", "label_main"]].merge(
        pool[["order_id", PURCHASE]], on="order_id", validate="one_to_one",
    ).merge(features, on="order_id", validate="one_to_one")
    random_membership["purchase_year_month"] = random_membership[PURCHASE].dt.to_period("M").astype(str)
    random_membership["random_split"] = random_split_ids(random_membership["order_id"])
    if random_membership["random_split"].isna().any():
        raise ValueError("Random split did not assign every candidate order.")

    coverage_rows = []
    for split, group in random_membership.groupby("random_split", sort=False):
        matured = group["matured"].astype(bool)
        labeled = group["disposition"].eq("S_A")
        y = group.loc[labeled, "label_main"].astype(int)
        coverage_rows.append({
            "split": split, "n_candidate": len(group), "n_matured": int(matured.sum()),
            "n_labeled_S_A": int(labeled.sum()), "n_positive": int(y.eq(1).sum()),
            "n_negative": int(y.eq(0).sum()),
            "n_right_censored": int(group["disposition"].eq("RIGHT_CENSORED").sum()),
            "n_delivery_unknown": int(group["disposition"].eq("DELIVERY_UNOBSERVED_AT_EVAL").sum()),
            "n_delivered_after_H": int(group["disposition"].eq("DELIVERED_AFTER_H").sum()),
            "n_missing_review_in_H": int(group["disposition"].eq("MISSING_REVIEW_IN_H").sum()),
            "maturity_rate": float(matured.mean()),
            "label_coverage_of_matured": float(labeled.sum() / matured.sum()) if matured.sum() else None,
            "prevalence": float(y.mean()) if len(y) else None,
        })
    coverage = pd.DataFrame(coverage_rows)
    if int(coverage["n_candidate"].sum()) != len(random_membership):
        raise ValueError("Random split coverage does not partition the candidate pool.")

    train = random_membership.loc[random_membership["random_split"].eq("train") & random_membership["disposition"].eq("S_A")].copy()
    calibrate = random_membership.loc[random_membership["random_split"].eq("val_calibrate") & random_membership["disposition"].eq("S_A")].copy()
    test = random_membership.loc[random_membership["random_split"].eq("test") & random_membership["disposition"].eq("S_A")].copy()
    train = train.sort_values("order_id", ignore_index=True)
    calibrate = calibrate.sort_values("order_id", ignore_index=True)
    test = test.sort_values("order_id", ignore_index=True)
    if set(train["order_id"]) & set(test["order_id"]) or set(calibrate["order_id"]) & set(test["order_id"]):
        raise ValueError("Random split has overlapping model partitions.")
    predictors = protocol["feature_columns"]
    random_predictions, random_model_protocol = random_fit_predict(train, calibrate, test, predictors, g1)
    random_model_protocol["source_lineage"] = source_lineage
    for model, group in random_predictions.groupby("model", sort=True):
        if set(group["order_id"]) != set(test["order_id"].astype(str)):
            raise ValueError(f"Random test prediction membership differs for model {model}.")
        if not np.array_equal(group["y_main"].to_numpy(dtype=int), test["label_main"].to_numpy(dtype=int)):
            raise ValueError(f"Random test labels differ from the canonical H cohort for model {model}.")
    random_metrics = []
    for model, group in random_predictions.groupby("model", sort=True):
        random_metrics.append(metric_row(group, group["calibrated_score"].to_numpy(dtype=float),
                                         model=model, cohort="random_test"))
    random_metrics = pd.DataFrame(random_metrics)

    temporal_metrics = []
    for model, group in temporal_predictions.groupby("model", sort=True):
        temporal_metrics.append(metric_row(group, group["calibrated_score"].to_numpy(dtype=float),
                                           model=model, cohort="temporal_test"))
    temporal_metrics = pd.DataFrame(temporal_metrics)
    comparison = temporal_metrics.merge(random_metrics, on="model", suffixes=("_temporal", "_random"), validate="one_to_one")
    comparison = comparison[["model", "n_labeled_temporal", "n_labeled_random", "n_positive_temporal", "n_positive_random",
                             "prevalence_temporal", "prevalence_random", "ap_temporal", "ap_random",
                             "recall_at_10pct_temporal", "recall_at_10pct_random", "brier_temporal", "brier_random"]]
    comparison["delta_ap_random_minus_temporal"] = comparison["ap_random"] - comparison["ap_temporal"]
    comparison["test_independence_status"] = protocol["test_independence_status"]
    comparison["interpretation"] = "DESCRIPTIVE_DIFFERENT_COHORTS_AND_TRAIN_PERIODS"

    recorded, reconstructed, legacy_evidence = legacy_test_ids(legacy_dir, clean_features)
    legacy_union = recorded | reconstructed
    temporal_candidate = set(temporal_membership["order_id"].astype(str))
    temporal_label_ids = set(temporal_labeled["order_id"].astype(str))
    random_candidate = set(random_membership.loc[random_membership["random_split"].eq("test"), "order_id"].astype(str))
    random_label_ids = set(test["order_id"].astype(str))
    temporal_random_overlap = []
    for split, group in random_membership.groupby("random_split", sort=True):
        ids = set(group["order_id"].astype(str)) & temporal_candidate
        labeled_ids = set(group.loc[group["disposition"].eq("S_A"), "order_id"].astype(str)) & temporal_label_ids
        temporal_random_overlap.append({
            "random_split": split, "n_temporal_test_candidates_in_split": len(ids),
            "n_temporal_test_S_A_in_split": len(labeled_ids),
            "share_of_temporal_test_candidates": len(ids) / len(temporal_candidate),
            "share_of_temporal_test_S_A": len(labeled_ids) / len(temporal_label_ids),
            "interpretation": "Random train labels may include outcomes from temporal test orders." if split == "train" else "Membership overlap only.",
        })
    temporal_random_overlap = pd.DataFrame(temporal_random_overlap)
    exposures = []
    for name, ids in (("temporal_test_candidates", temporal_candidate), ("temporal_test_S_A", temporal_label_ids),
                      ("random_test_candidates", random_candidate), ("random_test_S_A", random_label_ids)):
        overlap = len(ids & legacy_union)
        exposures.append({"population": name, "n_orders": len(ids), "n_legacy_overlap": overlap,
                          "overlap_rate": overlap / len(ids) if ids else 0.0,
                          "legacy_recorded_overlap": len(ids & recorded),
                          "legacy_reconstructed_overlap": len(ids & reconstructed),
                          "test_independence_status": protocol["test_independence_status"]})
    exposure = pd.DataFrame(exposures)

    temporal_stats = {
        "n_candidate": int(len(temporal_membership)),
        "n_matured": int(temporal_membership["matured"].sum()),
        "n_labeled": int(len(temporal_labeled)),
        "n_positive": int(temporal_labeled["label_main"].eq(1).sum()),
        "n_negative": int(temporal_labeled["label_main"].eq(0).sum()),
        "train_labeled_n": int(g1_run["n_orders_by_split"]["train"]),
    }
    random_test_stats = {
        "n_candidate": int(coverage.loc[coverage["split"].eq("test"), "n_candidate"].iloc[0]),
        "n_matured": int(coverage.loc[coverage["split"].eq("test"), "n_matured"].iloc[0]),
        "n_labeled": int(len(test)), "n_positive": int(test["label_main"].eq(1).sum()),
        "n_negative": int(test["label_main"].eq(0).sum()), "train_labeled_n": int(len(train)),
    }
    integrity_checks = [
        ("e1_model_predictions_match_S_A_membership", True),
        ("random_assignment_partitions_all_candidates", int(coverage["n_candidate"].sum()) == len(random_membership)),
        ("random_model_partitions_are_disjoint", not bool(set(train["order_id"]) & (set(calibrate["order_id"]) | set(test["order_id"])) or
                                                            set(calibrate["order_id"]) & set(test["order_id"]))),
        ("random_test_predictions_match_canonical_H_labels", True),
        ("temporal_months_partition_test_candidates", int(monthly.drop_duplicates("purchase_month")["n_all"].sum()) == len(temporal_membership)),
        ("joined_money_totals_conserved", feature_audit["development_source_totals_minor"] == feature_audit["development_joined_totals_minor"]),
    ]
    if not all(passed for _, passed in integrity_checks):
        raise ValueError("At least one E5 integrity check failed.")

    summary = {
        "run_id": f"v6-{output.name}",
        "status": ("MEASURED_RETROSPECTIVE" if all(value.startswith("MEASURED_")
                   for value in random_model_protocol["model_status"].values()) else "PARTIAL_ENVIRONMENT"),
        "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
        "test_independence_status": protocol["test_independence_status"],
        "source_lineage": source_lineage,
        "H_primary_days": int(protocol["H_primary_days"]), "observation_end": observation_end.isoformat(),
        "label_policy": protocol["label_policy"], "scope": protocol["scope"],
        "boundaries_b0_to_b4": protocol["boundaries_b0_to_b4"],
        "random_split": {"seed": SEED, "fractions": RANDOM_FRACTIONS, "unit": "order_id",
                         "assignment_before_label_filter": True, "order_level_group_leakage_check": "not constrained",
                         "fit_model_parameters_from": "G1 temporal development winners; no random-test tuning"},
        "temporal": temporal_stats, "random_test": random_test_stats,
        "random_model_status": random_model_protocol["model_status"],
        "integrity_checks": dict(integrity_checks),
        "temporal_test_orders_by_random_split": temporal_random_overlap.to_dict(orient="records"),
        "random_pool": {"n_candidate": int(len(random_membership)),
                        "n_matured": int(random_membership["matured"].sum()),
                        "n_labeled_S_A": int(random_membership["disposition"].eq("S_A").sum()),
                        "canonical_label_audit": label_audit, "feature_join_audit": feature_audit},
        "legacy_test_id_counts": {"recorded": len(recorded), "reconstructed": len(reconstructed),
                                  "union": len(legacy_union), **legacy_evidence},
        "comparison_interpretation": "Descriptive; temporal and random cohorts and train periods differ; random split can train on orders later than some holdout orders.",
        "input_hashes": {
            "e1_protocol": protocol_sha,
            "e1_run": sha_file(e1 / "results/retrospective_run.json"),
            "e1_predictions": sha_file(e1 / "results/test_predictions.parquet"),
            "e1_membership": sha_file(e1 / "results/test_membership.parquet"),
            "g0_protocol": sha_file(g0 / "protocol_manifest.json"),
            "g0_split_manifest": sha_file(g0 / "split_manifest.json"),
            "g1_protocol": sha_file(g1 / "protocol_manifest.json"),
            "g1_run": sha_file(g1 / "development_run.json"),
            "g1_bundle_metadata": sha_file(g1 / "xgb_bundle/metadata.json"),
            "g1_trials": sha_file(g1 / "development_trials.json"),
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e5-", dir=output.parent) as tmp:
        stage = Path(tmp)
        monthly.to_csv(stage / "monthly_temporal_metrics.csv", index=False)
        coverage.to_csv(stage / "random_cohort_coverage.csv", index=False)
        random_membership[["order_id", "purchase_year_month", "random_split", "disposition", "matured", "label_main"]].to_parquet(
            stage / "random_split_membership.parquet", index=False,
        )
        random_predictions.to_parquet(stage / "random_test_predictions.parquet", index=False)
        random_metrics.to_csv(stage / "random_test_metrics.csv", index=False)
        temporal_metrics.to_csv(stage / "temporal_test_metrics.csv", index=False)
        comparison.to_csv(stage / "temporal_random_comparison.csv", index=False)
        exposure.to_csv(stage / "legacy_test_overlap.csv", index=False)
        temporal_random_overlap.to_csv(stage / "temporal_random_split_overlap.csv", index=False)
        pd.DataFrame(integrity_checks, columns=["check", "passed"]).to_csv(stage / "integrity_checks.csv", index=False)
        pd.DataFrame([{"model": name, "status": value}
                      for name, value in random_model_protocol["model_status"].items()]).to_csv(
            stage / "random_model_status.csv", index=False,
        )
        write_json(stage / "random_model_protocol.json", random_model_protocol)
        write_json(stage / "e5_summary.json", summary)
        (stage / "monthly_temporal_metrics.svg").write_text(monthly_chart_svg(monthly), encoding="utf-8")
        (stage / "report.md").write_text(report_text(summary, monthly, comparison, exposure), encoding="utf-8")
        code_files = [
            Path(__file__), ROOT / "04_ml/run_v6_retrospective.py", ROOT / "04_ml/v6_retrospective_models.py",
            ROOT / "04_ml/v6_retrospective_metrics.py", ROOT / "04_ml/run_v6_development.py",
            ROOT / "04_ml/v6_development_protocol.py", ROOT / "04_ml/audit_v6.py",
            ROOT / "04_ml/preflight_v6.py", ROOT / "04_ml/v6_core_data.py", ROOT / "04_ml/v6_exposure.py",
            ROOT / "features/transform.py", ROOT / "features/calibration.py",
        ]
        manifest = {
            **summary,
            "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                            "numpy": np.__version__, "xgboost": xgb.__version__},
            "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
            "source_sha256": protocol["source_sha256"],
            "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in code_files},
            "artifact_sha256": {path.name: sha_file(path) for path in sorted(stage.iterdir()) if path.is_file()},
        }
        write_json(stage / "e5_manifest.json", manifest)
        stage.rename(output)
    print(coverage.to_string(index=False))
    print(comparison[["model", "ap_temporal", "ap_random", "delta_ap_random_minus_temporal"]].to_string(index=False))
    print(f"E5 retrospective comparison → {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g1-dir", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e1-dir", type=Path, default=DEFAULT_E1)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--legacy-dir", type=Path, default=ROOT / "04_ml/output")
    parser.add_argument("--legacy-clean-features", type=Path, default=ROOT / "02_spark/output/order_features_clean_orders.parquet")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g0_dir, args.g1_dir, args.e1_dir, args.data_dir,
        args.legacy_dir, args.legacy_clean_features, args.output_dir)


if __name__ == "__main__":
    main()
