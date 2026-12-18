"""Build a hash-pinned, current-lineage R analysis bundle for V6 Chapter 4."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "artifacts/v6/research"
SOURCE_RUN = "f35607e5ab324790989cc982bf8697b0"
G0 = RESEARCH / f"g0-development-h60-approved-{SOURCE_RUN}-v3"
E1 = RESEARCH / f"e1-retrospective-h60-approved-{SOURCE_RUN}-v5"
E8 = RESEARCH / f"e8-retrospective-h60-approved-{SOURCE_RUN}-v6"
R_SELECTION = ROOT / "03_r_analysis/v6_selection_audit.R"
R_CHAPTER4 = ROOT / "03_r_analysis/v6_chapter4_analysis.R"
DEFAULT_OUT = RESEARCH / "ch4-r-analysis-current-lineage-v2"

for import_path in (ROOT, ROOT / "04_ml"):
    if str(import_path) not in sys.path:
        sys.path.insert(0, str(import_path))

from run_v6_e14 import EXTENDED_FEATURES, build_extended_features
from v6_retrospective_metrics import cluster_codes


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_and_materialize(out: Path) -> tuple[dict, dict[str, str]]:
    for path in (G0, E1, E8):
        require(path.is_dir(), f"Missing source artifact directory: {path}")
    g0_manifest = read_json(G0 / "protocol_manifest.json")
    e1_protocol = read_json(E1 / "evaluation_protocol.json")
    e1_run = read_json(E1 / "results/retrospective_run.json")
    e8_manifest = read_json(E8 / "e8_manifest.json")

    lineage = e8_manifest["source_lineage"]
    require(lineage["source_run_id"] == SOURCE_RUN, "Unexpected source run ID.")
    require(lineage["source_stage_status"] == "REPAIRED" and
            lineage["source_approval_status"] == "APPROVED", "Source is not repaired and approved.")
    require(g0_manifest["source_lineage"] == lineage and
            e1_protocol["source_lineage"] == lineage, "G0/E1/E8 source lineage differs.")
    protocol_sha = e8_manifest["evaluation_protocol_sha256"]
    require(sha256(E1 / "evaluation_protocol.json") == protocol_sha and
            e1_run["evaluation_protocol_sha256"] == protocol_sha,
            "E1 and E8 do not share the evaluation-protocol hash.")
    require(e1_protocol["run_id"] == e8_manifest["evaluation_run_id"],
            "E1/E8 run IDs differ.")
    require(e8_manifest["H_primary_days"] == 60, "Expected H=60.")
    require(e8_manifest["formal_protocol_lock_status"] == "draft" and
            e8_manifest["test_independence_status"] == "partially_exposed",
            "Unexpected protocol or test independence status.")

    for name in ("development_labels.parquet", "development_membership.parquet", "development_a_core.parquet"):
        require(sha256(G0 / name) == g0_manifest["artifacts_sha256"][name],
                f"G0 artifact hash mismatch: {name}")
    for name in ("test_predictions.parquet", "test_membership.parquet"):
        require(sha256(E1 / "results" / name) == e1_run["artifact_sha256"][name],
                f"E1 result hash mismatch: {name}")
        require(sha256(E1 / "results" / name) == e8_manifest["input_artifact_sha256"][name],
                f"E8 input hash mismatch: {name}")
    require(sha256(E1 / "results/retrospective_run.json") == e8_manifest["retrospective_run_sha256"],
            "E1 retrospective-run hash differs from E8.")
    for name, expected in e8_manifest["source_sha256"].items():
        require(sha256(ROOT / "dataset" / name) == expected, f"E8 source CSV hash mismatch: {name}")
    for relative, expected in e8_manifest["code_sha256"].items():
        require(sha256(ROOT / relative) == expected, f"E8 source-code hash mismatch: {relative}")

    # Verify the frozen E8 payload before using its order-level rows.
    for name, expected in e8_manifest["artifact_sha256"].items():
        require(sha256(E8 / name) == expected, f"E8 artifact hash mismatch: {name}")

    dev_labels = pd.read_parquet(G0 / "development_labels.parquet")
    dev_membership = pd.read_parquet(G0 / "development_membership.parquet")
    dev_features = pd.read_parquet(G0 / "development_a_core.parquet")
    dev_membership = dev_membership.loc[dev_membership["horizon_days"].eq(60)].copy()
    require(dev_membership["order_id"].is_unique, "Duplicate development membership order IDs at H=60.")
    development = dev_membership.merge(dev_labels, on="order_id", suffixes=("", "_label"),
                                       validate="one_to_one").merge(
        dev_features, on="order_id", validate="one_to_one")
    require(len(development) == len(dev_labels) == len(dev_features),
            "Development label/membership/feature row counts differ.")
    require(development["split"].isin(["train", "val_tune", "val_calibrate"]).all(),
            "Unexpected development split value.")
    # Reviews are outcomes only for the registered S_A label population.
    development["review_score"] = development["review_score"].where(development["label_main"].notna())
    development["dataset_slice"] = development["split"]
    development["is_test"] = False
    development["delivery_days"] = (
        (development["order_delivered_customer_date"] - development["order_purchase_timestamp"])
        .dt.total_seconds() / 86400
    )
    development["delay_days"] = development["delivery_days"] - development["est_days"]

    selection_all = pd.read_parquet(E8 / "selection_cohort.parquet")
    selection = selection_all.loc[selection_all["scenario"].eq("primary")].copy()
    require(selection["order_id"].is_unique, "Duplicate E8 primary order IDs.")
    require(selection["split"].eq("test").all(), "Unexpected split in E8 primary cohort.")
    for frame in (selection_all, selection):
        frame["dataset_slice"] = "test_retrospective"
        frame["is_test"] = True
        frame["review_score"] = frame["review_score"].where(frame["selection_group"].eq("S_A"))
        frame["delay_days"] = frame["delivery_days"] - frame["est_days"]

    core_columns = ["order_id", "purchase_month", "purchase_weekday", "customer_state",
                    "customer_zip_prefix", "item_count", "seller_count", "total_price", "total_freight"]
    core_for_extended = pd.concat([
        development[core_columns], selection[core_columns]
    ], ignore_index=True)
    require(core_for_extended["order_id"].is_unique, "Duplicate order IDs in development/test core cohort.")
    extended, extended_audit, geo_sensitivity = build_extended_features(
        ROOT / "dataset", set(core_for_extended["order_id"]), core_for_extended,
    )
    require(extended["order_id"].is_unique and
            set(extended["order_id"]) == set(core_for_extended["order_id"]),
            "A_extended feature reconstruction changed cohort membership.")
    extended_audit_record = {
        **extended_audit,
        "source_lineage": lineage,
        "evaluation_protocol_sha256": protocol_sha,
        "source_csv_sha256": e8_manifest["source_sha256"],
        "feature_builder_sha256": sha256(ROOT / "04_ml/run_v6_e14.py"),
        "feature_policy": "A_extended_static_snapshot_assumption",
    }
    extended_columns = ["order_id", *EXTENDED_FEATURES, "customer_unique_id"]
    extended_core = extended[extended_columns]
    development = development.merge(extended_core, on="order_id", validate="one_to_one")
    selection = selection.merge(extended_core, on="order_id", validate="one_to_one")
    development["cluster_id"] = cluster_codes(
        development[["customer_unique_id", "review_id_selected"]].reset_index(drop=True)
    ).astype(str)
    # E8 cluster IDs are hash-pinned and shared by all test sensitivity scenarios.
    require(selection["cluster_id"].notna().all(), "Missing approved E8 cluster IDs in primary test cohort.")
    audit_path_name = "extended_feature_reconstruction.json"
    geo_path_name = "geolocation_sensitivity.csv"

    predictions = pd.read_parquet(E1 / "results/test_predictions.parquet")
    predictions = predictions.loc[
        predictions["scenario"].eq("primary") &
        predictions["model"].isin(["logistic", "random_forest", "spark_gbt", "xgboost"])
    ].copy()
    eligible = selection.loc[selection["selection_group"].eq("S_A"),
                             ["order_id", "label_main", "cluster_id", "split"]]
    e1_membership = pd.read_parquet(E1 / "results/test_membership.parquet")
    e1_primary = e1_membership.loc[e1_membership["scenario"].eq("primary") &
                                   e1_membership["label_main"].notna()]
    require(e1_primary["order_id"].is_unique, "Duplicate order IDs in E1 primary S_A membership.")
    require(set(e1_primary["order_id"]) == set(eligible["order_id"]),
            "E1 primary S_A membership does not match E8 primary S_A cohort.")
    label_check = e1_primary.set_index("order_id")["label_main"].astype("int64").sort_index().equals(
        eligible.set_index("order_id")["label_main"].astype("int64").sort_index())
    require(label_check, "E1 membership labels differ from E8 S_A labels.")
    predictions = predictions.merge(eligible, on="order_id", validate="many_to_one")
    require(predictions["y_main"].eq(predictions["label_main"]).all(),
            "E1 labels differ from E8 S_A labels.")
    require(not predictions.duplicated(["model", "order_id"]).any(),
            "Duplicate E1 model/order prediction.")
    counts = predictions.groupby("model")["order_id"].nunique()
    require(counts.nunique() == 1 and counts.iloc[0] == int(eligible["order_id"].nunique()),
            "Model predictions do not cover the same E8 S_A orders.")
    require(predictions["run_id"].nunique() == 1, "Multiple E1 run IDs in the comparison cohort.")
    predictions = predictions.rename(columns={"model": "model_name", "y_main": "y_true",
                                              "raw_score": "risk_score"})
    predictions["target"] = "Y_main"
    predictions["scenario"] = "primary"
    predictions["variant"] = "A_core"
    predictions["split"] = "test"

    out.mkdir(parents=True)
    dev_path = out / "development_cohort.csv.gz"
    test_path = out / "test_selection_cohort.csv.gz"
    test_primary_path = out / "test_selection_primary.csv.gz"
    pred_path = out / "test_predictions.csv.gz"
    development.to_csv(dev_path, index=False, compression="gzip", na_rep="")
    selection_all.to_csv(test_path, index=False, compression="gzip", na_rep="")
    selection.to_csv(test_primary_path, index=False, compression="gzip", na_rep="")
    predictions.to_csv(pred_path, index=False, compression="gzip", na_rep="")
    (out / audit_path_name).write_text(json.dumps(extended_audit_record, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    geo_sensitivity.to_csv(out / geo_path_name, index=False, na_rep="")

    inputs = {
        "G0_protocol_manifest_sha256": sha256(G0 / "protocol_manifest.json"),
        "G0_development_labels_sha256": sha256(G0 / "development_labels.parquet"),
        "G0_development_membership_sha256": sha256(G0 / "development_membership.parquet"),
        "G0_development_a_core_sha256": sha256(G0 / "development_a_core.parquet"),
        "E1_evaluation_protocol_sha256": sha256(E1 / "evaluation_protocol.json"),
        "E1_retrospective_run_sha256": sha256(E1 / "results/retrospective_run.json"),
        "E1_test_predictions_sha256": sha256(E1 / "results/test_predictions.parquet"),
        "E1_test_membership_sha256": sha256(E1 / "results/test_membership.parquet"),
        "E8_manifest_sha256": sha256(E8 / "e8_manifest.json"),
        "E8_selection_cohort_sha256": sha256(E8 / "selection_cohort.parquet"),
        "E14_feature_builder_source_sha256": sha256(ROOT / "04_ml/run_v6_e14.py"),
        "raw_source_sha256": e8_manifest["source_sha256"],
    }
    context = {
        "source_lineage": lineage,
        "evaluation_run_id": e8_manifest["evaluation_run_id"],
        "evaluation_protocol_sha256": protocol_sha,
        "H_primary_days": 60,
        "label_policy_version": e8_manifest["label_policy_version"],
        "observation_end": e8_manifest["scenarios"]["primary"],
        "formal_protocol_lock_status": e8_manifest["formal_protocol_lock_status"],
        "test_independence_status": e8_manifest["test_independence_status"],
        "g0_development_split_rows": {k: int(v) for k, v in development["split"].value_counts().to_dict().items()},
        "primary_test_orders": int(selection["order_id"].nunique()),
        "primary_test_labeled": int(eligible["order_id"].nunique()),
        "extended_feature_audit": extended_audit_record,
        "extended_feature_source_hashes": {
            name: sha256(ROOT / "dataset" / name) for name in e8_manifest["source_sha256"]
        },
        "extended_feature_builder_sha256": sha256(ROOT / "04_ml/run_v6_e14.py"),
        "paired_models": sorted(predictions["model_name"].unique().tolist()),
        "input_hashes": inputs,
        "materialized_hashes": {p.name: sha256(p) for p in (dev_path, test_path, test_primary_path, pred_path)},
    }
    return context, inputs


def write_report(out: Path, context: dict) -> None:
    def read_table(name: str) -> pd.DataFrame:
        return pd.read_csv(out / name)

    def markdown_table(frame: pd.DataFrame, floatfmt: str = ".4f") -> str:
        frame = frame.copy()
        for column in frame.columns:
            if pd.api.types.is_float_dtype(frame[column]):
                frame[column] = frame[column].map(lambda value: "" if pd.isna(value) else format(value, floatfmt))
            else:
                frame[column] = frame[column].map(lambda value: "" if pd.isna(value) else str(value))
        headers = [str(column) for column in frame.columns]
        lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
        lines.extend("| " + " | ".join(row) + " |" for row in frame.itertuples(index=False, name=None))
        return "\n".join(lines)

    flow = read_table("sample_flow.csv")
    metrics = read_table("model_metrics.csv")
    comparisons = read_table("delong_comparisons.csv")
    profile = read_table("e8_r/selection_profile.csv")
    ordinal = read_table("ordinal_diagnostic.csv")
    ordinal_p = float(ordinal.iloc[0]["p_value"])
    ordinal_p_text = "< 2.2e-16 (machine precision)" if ordinal_p == 0 else f"{ordinal_p:.4g}"
    ordinal_interpretation = ("proportional-odds bị bác bỏ trên development cohort" if ordinal_p < .05
                              else "không bác bỏ proportional-odds; đây không phải chứng minh giả định đúng")
    primary = profile.loc[profile["scenario"].eq("primary")].iloc[0]
    metrics_view = metrics[["model_name", "n", "prevalence", "roc_auc", "average_precision",
                           "recall_at_5pct", "brier", "f1_at_locked_threshold"]].rename(columns={
        "model_name": "Model", "n": "N", "prevalence": "Prevalence", "roc_auc": "ROC-AUC",
        "average_precision": "AP low", "recall_at_5pct": "Recall@5%", "brier": "Brier",
        "f1_at_locked_threshold": "F1@locked threshold"})
    metric_table = markdown_table(metrics_view)
    flow_view = flow[["split", "n_all", "n_matured", "n_labeled", "n_low"]].rename(columns={
        "split": "Split", "n_all": "Số đơn", "n_matured": "Đủ H", "n_labeled": "Nhãn S_A",
        "n_low": "Low rating"})
    flow_table = markdown_table(flow_view, floatfmt=".0f")
    delong_view = comparisons[["model_a", "model_b", "n_common", "auc_a", "auc_b", "auc_diff",
                               "ci_low_95", "ci_high_95", "p_value_holm"]].rename(columns={
        "model_a": "Model A", "model_b": "Model B", "n_common": "N paired", "auc_a": "AUC A",
        "auc_b": "AUC B", "auc_diff": "Δ AUC (B−A)", "ci_low_95": "CI 95% low",
        "ci_high_95": "CI 95% high", "p_value_holm": "p Holm"})
    delong_table = markdown_table(delong_view)
    report = f"""# Chương 4 — Kết quả phân tích R theo current lineage

**Trạng thái:** `MEASURED_RETROSPECTIVE`; Olist snapshot `{context['source_lineage']['source_run_id']}` đã `APPROVED`, stage `{context['source_lineage']['source_stage_status']}`. Đây là kết quả hồi cứu có thể tái lập; **không phải** xác nhận hiệu năng triển khai hoặc đánh giá test độc lập.

## Giao thức và mẫu

- H = {context['H_primary_days']} ngày; nhãn `{context['label_policy_version']}`; cutoff `{context['observation_end']}`.
- E1/E8 cùng evaluation run `{context['evaluation_run_id']}` và protocol SHA-256 `{context['evaluation_protocol_sha256']}`.
- Formal protocol lock: `{context['formal_protocol_lock_status']}`; test independence: `{context['test_independence_status']}`.
- E1 test predictions ghép đúng order ID với E8 S_A; số mẫu test retrospective: {context['primary_test_orders']:,} tổng đơn, {context['primary_test_labeled']:,} có nhãn. Bốn model dùng cùng order IDs: {', '.join(context['paired_models'])}.
- EDA phát triển dùng split train/validation; test chỉ được mô tả/đánh giá hồi cứu sau khi đã khóa các artifact hiện có. Do lịch sử test đã `partially_exposed`, không diễn giải các con số này như ước lượng không chệch ngoài mẫu.

## §4.1–4.2. Mô tả cohort, nhãn và đặc trưng

{flow_table}

Số test selection theo E8 primary: `n_all={int(primary['n_all']):,}`, `n_matured={int(primary['n_matured']):,}`, `n_S_A={int(primary['n_S_A']):,}`, `n_S_B={int(primary['n_S_B']):,}`. Bảng E8 mô tả đầy đủ các trạng thái delivery/review, tỷ lệ theo state/tháng/seller-count và SMD/missingness giữa các nhóm: [selection profile](e8_r/selection_profile.csv), [prevalence + CI](e8_r/selection_prevalence.csv), [SMD](e8_r/selection_smd.csv), [features/missingness](e8_r/selection_features.csv).

Các bảng mô tả đã xuất: [review distribution](review_distribution.csv), [numeric summary](numeric_summary.csv) cho A_core, A_extended và biến hậu nghiệm delivery/delay, [categorical feature distribution](categorical_feature_distribution.csv), [A_core feature drift SMD](feature_drift_smd.csv), [A_extended sensitivity drift](extended_feature_drift.csv), [low-rating rate by state](low_rate_by_state.csv), [cohort month](low_rate_by_month.csv), [seller count](low_rate_by_seller_count.csv), [delay bands](low_rate_by_delay_band.csv), [distance bands](low_rate_by_distance_band.csv), [category](low_rate_by_category.csv). Tỷ lệ nhóm có CI cluster-sandwich khi đủ cluster, nếu không đủ sẽ ghi rõ CI Wilson theo đơn. Cohort month dùng timestamp nguồn naive theo tháng São Paulo đã chốt trong giao thức; T41 vẫn chưa xác minh timezone nguồn độc lập. Khoảng cách và thuộc tính catalog được tái dựng từ CSV snapshot bằng builder đã hash-pin; đây là sensitivity `A_extended_static_snapshot_assumption`, không chứng minh các giá trị ấy có sẵn tại thời điểm checkout. Delivery/delay chỉ là biến hậu nghiệm, không thuộc predictor A. E8 SMD là mô tả selection, không chứng minh missing-at-random hay đã hiệu chỉnh selection bias.

![Tỷ lệ low rating theo độ trễ và khoảng cách](low_rate_delay_distance.png)

![Tỷ lệ low rating theo danh mục với CI và mẫu số](low_rate_by_category.png)

![Selection groups and frozen XGBoost score distributions](e8_r/selection_distributions.png)

## §4.3. Kiểm định và kích thước hiệu ứng

R chạy Spearman theo từng split; cluster-bootstrap CI cho Spearman và median-shift của Mann–Whitney được tính trên test retrospective chính. Các split phát triển giữ p-value/effect exploratory theo đơn và không dùng CI cluster. Kruskal–Wallis theo state/category báo ε² và Dunn-Holm; chi-square/Fisher/Cramér’s V theo delay, đa-seller, distance band và category. Với nhóm nhị phân, risk difference có hướng `late − on_time` hoặc `multi-seller − single-seller`, kèm cluster-bootstrap CI trên test. Các p-value kiểm định nhóm là order-level, không cluster-adjusted; CI bootstrap chỉ hiệu chỉnh uncertainty ở các đại lượng được ghi rõ. Xem [Spearman](hypothesis_spearman.csv), [Mann–Whitney](hypothesis_mann_whitney.csv), [Kruskal–Wallis](hypothesis_kruskal_wallis.csv), [Dunn-Holm](hypothesis_dunn_holm.csv), [chi-square/effect](hypothesis_chisquare.csv). Mọi liên hệ là mô tả, không diễn giải nhân quả.

## §4.4. Mô hình giải thích

R_A/R_B logistic được chạy trên mẫu S_A/S_B đã đăng ký, trong đó so sánh R_A với R_B giữ cùng S_B. Hệ số, OR, CI và cluster-robust SE nằm trong [E8 GLM](e8_r/glm_associations.csv); các tương quan Spearman hậu nghiệm ở [E8 associations](e8_r/spearman_associations.csv). Không đưa `delivery_days`/`is_late` vào vector dự báo A. Mô hình ordinal `MASS::polr` là phân tích phụ: [hệ số](ordinal_polr.csv), [diagnostic proportional-odds](ordinal_diagnostic.csv). Diagnostic dùng Wald test kiểu Brant trên bốn cumulative logits, sandwich covariance theo customer/review cluster; trạng thái `{ordinal.iloc[0]['status']}`, p-value `{ordinal_p_text}` — {ordinal_interpretation}. Đây là mô hình phụ trợ, không dùng làm predictor hay tuyên bố nhân quả.

## §4.5. R đánh giá mô hình

{metric_table}

Các score ghép cặp được so bằng DeLong trong R, Holm-corrected: [DeLong](delong_comparisons.csv). DeLong là phép thử cặp chuẩn với giả định iid; p-value không cluster-adjusted. Paired cluster bootstrap CI và chênh lệch giữa các model cho AP, Recall@5%, Brier và F1: [metric CIs](model_metric_cluster_ci.csv), [paired deltas](paired_metric_differences.csv). Threshold giữ nguyên từ E1, không chọn trên test. Đây là mô tả test retrospective đã exposed một phần, không dùng để tune/release.

{delong_table}

![Paired-model average precision](model_ap_retrospective.png)

## §4.6. Tái lập và provenance

Manifest chứa SHA-256 của input Parquet, nguồn materialized, R/Python code và mọi artifact; [sessionInfo](sessionInfo.txt). Chạy lại từ root repo bằng:

```bash
./.venv/bin/python 04_ml/run_v6_chapter4_r.py
```

## §4.7. Commerce sau triển khai

Pipeline R Commerce đã chạy trên fixture mô phỏng 10 đơn và chỉ có đầu ra mô tả: [R report](../../commerce-batch/20261215T063021Z-dbf9cf5c/r_report_status.txt). Trạng thái là `DESCRIPTIVE_ONLY`, `inference=NOT_PERFORMED`, `model_metrics=NOT_COMPUTED`; đây không phải dữ liệu live từ Mongo. Đánh giá chất lượng online tiếp tục `NOT_EVALUABLE_YET` vì chưa có cohort H=60 và review trưởng thành; xem [maturity audit](../../commerce/g0-t41-monitoring-maturity-v1/report.md). Không gắn nhãn chất lượng dự báo online từ Olist retrospective hoặc fixture mô phỏng.

## Kết luận trạng thái Chương 4

**Đã hoàn tất phạm vi triển khai kỹ thuật §4.1–4.7:** mô tả cohort, kiểm định, mô hình giải thích, đối soát model bằng R, provenance tái lập và báo cáo Commerce mô tả. Kết luận khoa học vẫn bị giới hạn bởi protocol `draft`, test `partially_exposed`, feature distance/category chỉ là giả định snapshot tĩnh, T41 `BLOCKED_REFERENCE`, và Commerce online-quality `NOT_EVALUABLE_YET`. Các trạng thái này được giữ rõ, không thay bằng kết quả legacy hoặc fixture mô phỏng.
"""
    (out / "report.md").write_text(report, encoding="utf-8")


def run(out: Path) -> None:
    if out.exists():
        raise FileExistsError(f"Output already exists: {out}")
    context, inputs = validate_and_materialize(out)
    r = out / "test_predictions.csv.gz"
    (out / "e8_r").mkdir()
    subprocess.run([
        "Rscript", "--vanilla", str(R_SELECTION), str(out / "test_selection_cohort.csv.gz"),
        str(out / "e8_r"), "v6-current-lineage-H60", context["label_policy_version"], "42",
    ], cwd=ROOT, check=True)
    subprocess.run([
        "Rscript", "--vanilla", str(R_CHAPTER4), str(out / "development_cohort.csv.gz"),
        str(out / "test_selection_primary.csv.gz"), str(r), str(out),
    ], cwd=ROOT, check=True)
    ordinal_status = pd.read_csv(out / "ordinal_diagnostic.csv")
    require(len(ordinal_status) == 1 and ordinal_status.iloc[0]["status"] == "TESTED",
            "Ordinal proportional-odds diagnostic did not produce a tested result.")
    (out / "sessionInfo.txt").write_text(subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "cat(paste(capture.output(sessionInfo()), collapse='\\n'))"], cwd=ROOT, text=True
    ), encoding="utf-8")
    for session_file in out.rglob("sessionInfo.txt"):
        lines = session_file.read_text(encoding="utf-8").splitlines()
        session_file.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf-8")
    write_report(out, context)
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chapter": 4,
        "status": "MEASURED_RETROSPECTIVE",
        "source_lineage": context["source_lineage"],
        "evaluation_run_id": context["evaluation_run_id"],
        "evaluation_protocol_sha256": context["evaluation_protocol_sha256"],
        "H_primary_days": context["H_primary_days"],
        "label_policy_version": context["label_policy_version"],
        "observation_end": context["observation_end"],
        "formal_protocol_lock_status": context["formal_protocol_lock_status"],
        "test_independence_status": context["test_independence_status"],
        "cohort_counts": {k: v for k, v in context.items() if k in (
            "g0_development_split_rows", "primary_test_orders", "primary_test_labeled", "paired_models")},
        "input_sha256": inputs,
        "source_code_sha256": {str(p.relative_to(ROOT)): sha256(p)
                               for p in (Path(__file__), R_SELECTION, R_CHAPTER4,
                                         ROOT / "03_r_analysis/model_comparison.R",
                                         ROOT / "04_ml/run_v6_e14.py", ROOT / "04_ml/v6_retrospective_metrics.py")},
        "artifact_sha256": {str(p.relative_to(out)): sha256(p)
                            for p in sorted(out.rglob("*")) if p.is_file() and p.name != "manifest.json"},
        "limitations": [
            "Historical test cohort is partially exposed and protocol lock remains draft.",
            "Category and distance use A_extended static snapshot assumptions, not proven checkout-time availability.",
            "Commerce online-quality is NOT_EVALUABLE_YET until H=60 cohorts mature.",
        ],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8")
    print(f"Chapter 4 R bundle → {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    run(args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir)
