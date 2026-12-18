"""Controlled V6 E4 leakage demonstration using development splits only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

from audit_v6 import ROOT, REVIEWS
from preflight_v6 import write_json
from v6_development_protocol import prepare_development, verified_artifact
from v6_exposure import sha_file

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.contract import validate_feature_contract
from features.transform import FeatureTransformer
from run_v6_development import fit_preprocess


AVAILABILITY_ROWS = [
    {
        "field": "order_purchase_timestamp",
        "source": "olist_orders_dataset.csv",
        "as_of_status": "PLACEMENT_EVENT",
        "decision": "Calendar month/weekday may be derived at placement; source timezone attestation remains blocked under T41.",
    },
    {
        "field": "order_approved_at",
        "source": "olist_orders_dataset.csv",
        "as_of_status": "NOT_GUARANTEED_AT_PLACEMENT",
        "decision": "Approval may occur after purchase; exclude from A_core.",
    },
    {
        "field": "payment_value, payment_type, payment_installments, payment_sequential",
        "source": "olist_order_payments_dataset.csv",
        "as_of_status": "UNKNOWN_AT_PLACEMENT",
        "decision": "Payment rows contain no transaction/event timestamp, so availability at the exact placement instant cannot be established; exclude from A_core.",
    },
    {
        "field": "order_delivered_customer_date, review_answer_timestamp",
        "source": "orders/reviews source tables",
        "as_of_status": "POST_EVENT",
        "decision": "Future delivery/review outcomes; forbidden for Scenario A.",
    },
    {
        "field": "review_score, review_comment_message",
        "source": "olist_order_reviews_dataset.csv",
        "as_of_status": "POST_EVENT",
        "decision": "The review score defines Y_main and comment text is written after purchase; controlled E4 demonstration only.",
    },
    {
        "field": "order_estimated_delivery_date",
        "source": "olist_orders_dataset.csv",
        "as_of_status": "UNVERIFIED_SNAPSHOT",
        "decision": "No version history proves the estimate available at placement; sensitivity-only, excluded from A_core.",
    },
]


def _load_canonical_review_signals(g0: Path, data_dir: Path) -> pd.DataFrame:
    protocol = json.loads((g0 / "protocol_manifest.json").read_text(encoding="utf-8"))
    labels_path = verified_artifact(g0, protocol, "development_labels.parquet")
    labels = pd.read_parquet(
        labels_path,
        columns=["order_id", "review_id_selected", "source_row", "review_score", "label_main"],
    ).dropna(subset=["review_id_selected", "source_row", "review_score", "label_main"])
    raw_reviews = pd.read_csv(
        data_dir / REVIEWS,
        usecols=["review_id", "review_comment_message"],
        dtype={"review_id": "string"},
    ).reset_index(names="source_row")
    signals = labels.merge(raw_reviews, on="source_row", how="left", validate="one_to_one")
    if len(signals) != len(labels) or signals["review_id"].ne(signals["review_id_selected"]).any():
        raise ValueError("Canonical development review rows do not match their source_row and review_id.")
    if not signals["review_score"].le(2).astype("int8").equals(signals["label_main"].astype("int8")):
        raise ValueError("Canonical review score does not reproduce the development target.")
    signals["review_comment_length"] = (
        signals["review_comment_message"].fillna("").astype(str).str.len().astype("float64")
    )
    return signals[["order_id", "review_score", "review_comment_length"]]


def _assert_contract_rejects(leak_columns: list[str]) -> dict[str, bool]:
    outcome: dict[str, bool] = {}
    for column in leak_columns:
        try:
            validate_feature_contract(["item_count", column], "A")
        except ValueError:
            outcome[column] = True
        else:
            outcome[column] = False
    if not all(outcome.values()):
        raise ValueError(f"Scenario A contract accepted leakage columns: {outcome}")
    return outcome


def run(g0: Path, data_dir: Path, out: Path) -> dict[str, Any]:
    if out.exists():
        raise FileExistsError(f"Use a fresh output directory: {out}")
    frame, _, development_protocol = prepare_development(g0, data_dir)
    if development_protocol["test_metrics_computed"]:
        raise ValueError("E4 refuses a preflight that already records test metrics.")
    if not set(frame["split"].unique()).issubset({"train", "val_tune", "val_calibrate"}):
        raise ValueError("Unexpected non-development split found in the G0 frame.")

    # The E4 learner uses train only and reports its held-out development estimate on val_tune.
    train = frame.loc[frame["split"].eq("train")].reset_index(drop=True)
    validation = frame.loc[frame["split"].eq("val_tune")].reset_index(drop=True)
    if train.empty or validation.empty:
        raise ValueError("E4 requires non-empty train and val_tune development splits.")
    signals = _load_canonical_review_signals(g0, data_dir)
    train = train.merge(signals, on="order_id", how="left", validate="one_to_one")
    validation = validation.merge(signals, on="order_id", how="left", validate="one_to_one")
    if train[["review_score", "review_comment_length"]].isna().any().any():
        raise ValueError("Train is missing its canonical review leakage demonstration fields.")
    if validation[["review_score", "review_comment_length"]].isna().any().any():
        raise ValueError("val_tune is missing its canonical review leakage demonstration fields.")

    predictors = list(development_protocol["predictors"])
    preprocessing = fit_preprocess(train, predictors)
    transformer = FeatureTransformer(preprocessing)
    train_matrix = transformer.transform_batch(train[predictors].to_dict("records"))
    validation_matrix = transformer.transform_batch(validation[predictors].to_dict("records"))
    y_train = train["label_main"].to_numpy(dtype="int8")
    y_validation = validation["label_main"].to_numpy(dtype="int8")
    if set(np.unique(y_train)) != {0, 1} or set(np.unique(y_validation)) != {0, 1}:
        raise ValueError("E4 train and val_tune must both contain both target classes.")

    leak_columns = ["review_comment_length", "review_score"]
    contract_rejections = _assert_contract_rejects(leak_columns)
    variants: list[tuple[str, str | None]] = [
        ("A_core_baseline", None),
        ("A_core_plus_post_event_comment_length", "review_comment_length"),
        ("A_core_plus_direct_target_positive_control", "review_score"),
    ]
    rows: list[dict[str, Any]] = []
    for variant_id, leak_column in variants:
        x_train = train_matrix
        x_validation = validation_matrix
        if leak_column is not None:
            leak_train = train[leak_column].to_numpy(dtype="float64").reshape(-1, 1)
            leak_validation = validation[leak_column].to_numpy(dtype="float64").reshape(-1, 1)
            x_train = np.column_stack([x_train, leak_train])
            x_validation = np.column_stack([x_validation, leak_validation])
        model = make_pipeline(
            StandardScaler(with_mean=False),
            LogisticRegression(max_iter=700, random_state=42),
        )
        model.fit(x_train, y_train)
        score = np.clip(model.predict_proba(x_validation)[:, 1], 0.0, 1.0)
        rows.append({
            "variant_id": variant_id,
            "extra_feature": leak_column,
            "scope": "DEVELOPMENT_ONLY",
            "fit_split": "train",
            "reported_split": "val_tune",
            "n_train": int(len(train)),
            "n_validation": int(len(validation)),
            "n_validation_positive": int(y_validation.sum()),
            "validation_prevalence": float(y_validation.mean()),
            "ap_low": float(average_precision_score(y_validation, score)),
            "roc_auc": float(roc_auc_score(y_validation, score)),
            "brier": float(brier_score_loss(y_validation, score)),
            "feature_contract_rejected_extra": (
                contract_rejections[leak_column] if leak_column is not None else None
            ),
        })
    baseline_ap = rows[0]["ap_low"]
    for row in rows:
        row["delta_ap_vs_a_core"] = float(row["ap_low"] - baseline_ap)

    # The positive control must be the canonical review score that defines Y_main.
    if not np.array_equal(train["review_score"].le(2).astype("int8"), y_train):
        raise ValueError("Direct-target leakage control is not aligned to canonical train labels.")
    if not np.array_equal(validation["review_score"].le(2).astype("int8"), y_validation):
        raise ValueError("Direct-target leakage control is not aligned to canonical val_tune labels.")

    source_protocol = json.loads((g0 / "protocol_manifest.json").read_text(encoding="utf-8"))
    orders_header = pd.read_csv(data_dir / "olist_orders_dataset.csv", nrows=0).columns.tolist()
    payments_header = pd.read_csv(data_dir / "olist_order_payments_dataset.csv", nrows=0).columns.tolist()
    availability = pd.DataFrame(AVAILABILITY_ROWS)
    out.mkdir(parents=True, exist_ok=False)
    metrics_path = out / "e4_development_metrics.csv"
    availability_path = out / "feature_availability.csv"
    pd.DataFrame(rows).to_csv(metrics_path, index=False)
    availability.to_csv(availability_path, index=False)
    manifest = {
        "run_id": out.name,
        "status": "PASS_DEVELOPMENT_ONLY_LEAKAGE_DEMONSTRATION",
        "scope": "DEVELOPMENT_ONLY",
        "protocol_lock_status": source_protocol["protocol_lock_status"],
        "test_independence_status": source_protocol["test_independence_status"],
        "test_metrics_computed": False,
        "fit_splits": ["train"],
        "reported_split": "val_tune",
        "test_split_loaded_for_fit_or_metrics": False,
        "validation_and_fit_n": {"train": int(len(train)), "val_tune": int(len(validation))},
        "label_policy_version": development_protocol["label_policy_version"],
        "feature_contract_rejections": contract_rejections,
        "direct_target_positive_control_is_exact": True,
        "payment_timestamp_present": any("timestamp" in column.lower() for column in payments_header),
        "payment_source_columns": payments_header,
        "order_timestamp_columns": [column for column in orders_header if "timestamp" in column.lower() or column.endswith("_at")],
        "payment_availability_at_placement": "UNKNOWN; payment CSV contains no event timestamp",
        "source_lineage": development_protocol.get("source_lineage"),
        "g0_protocol_sha256": sha_file(g0 / "protocol_manifest.json"),
        "source_sha256": source_protocol["data_sha256"],
        "code_sha256": {
            "runner": sha_file(Path(__file__)),
            "feature_contract": sha_file(ROOT / "features/contract.py"),
            "feature_transform": sha_file(ROOT / "features/transform.py"),
            "development_protocol": sha_file(ROOT / "04_ml/v6_development_protocol.py"),
        },
        "outputs_sha256": {
            metrics_path.name: sha_file(metrics_path),
            availability_path.name: sha_file(availability_path),
        },
    }
    write_json(out / "e4_manifest.json", manifest)
    lines = [
        "# E4 — controlled leakage demonstration (development only)",
        "",
        f"**Status:** `{manifest['status']}`",
        "",
        f"**Protocol:** `{manifest['protocol_lock_status']}`; test exposure `{manifest['test_independence_status']}`.",
        "",
        "This run fits on G0 `train` and reports only on G0 `val_tune`. It never fits, selects, calibrates, or reports on `test`; these metrics are a controlled development illustration, not `MEASURED_V6` or a model-quality claim.",
        "",
        f"Train n={len(train):,}; val_tune n={len(validation):,}; val_tune positives={int(y_validation.sum()):,} ({y_validation.mean():.2%}).",
        "",
        "| Variant | Extra field | AP | ROC-AUC | Brier | ΔAP vs A_core | Contract rejects leak? |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| `{row['variant_id']}` | `{row['extra_feature'] or 'none'}` | {row['ap_low']:.6f} | {row['roc_auc']:.6f} | {row['brier']:.6f} | {row['delta_ap_vs_a_core']:+.6f} | {row['feature_contract_rejected_extra']} |"
        )
    lines.extend([
        "",
        "`review_comment_length` is taken from the canonical first-valid review and is post-purchase. `review_score` is an intentional positive control that exactly defines Y_main; the feature contract rejects both from Scenario A. Neither field was added to the production A_core contract.",
        "",
        f"Payment source columns: `{', '.join(payments_header)}`. No payment event timestamp is present, so payment-field availability at the placement instant cannot be established. Timestamp/payment decisions are recorded in [feature availability](feature_availability.csv); metric rows are in [CSV](e4_development_metrics.csv), and hashes/lineage are in [manifest](e4_manifest.json).",
        "",
        "The source timezone has not received an authoritative attestation (T41 remains `BLOCKED_REFERENCE`). This E4 audit does not change it or infer that payment fields are available at order placement.",
    ])
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(out / "acceptance.json", {
        "run_id": out.name,
        "evidence_type": "CONTROLLED_DEVELOPMENT_ONLY",
        "status": manifest["status"],
        "scope": "DEVELOPMENT_ONLY",
        "protocol_lock_status": manifest["protocol_lock_status"],
        "test_independence_status": manifest["test_independence_status"],
        "test_metrics_computed": False,
        "fit_splits": ["train"],
        "reported_split": "val_tune",
        "n_train": int(len(train)),
        "n_val_tune": int(len(validation)),
        "n_val_tune_positive": int(y_validation.sum()),
        "metric_rows": rows,
        "feature_contract_rejections": contract_rejections,
        "payment_timestamp_present": manifest["payment_timestamp_present"],
        "payment_availability_at_placement": manifest["payment_availability_at_placement"],
        "source_lineage": manifest["source_lineage"],
        "manifest": "e4_manifest.json",
        "report": "report.md",
    })
    manifest["outputs_sha256"]["report.md"] = sha_file(out / "report.md")
    manifest["outputs_sha256"]["acceptance.json"] = sha_file(out / "acceptance.json")
    write_json(out / "e4_manifest.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-dir", required=True, type=Path)
    parser.add_argument("--data-dir", default=ROOT / "dataset", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    manifest = run(args.preflight_dir, args.data_dir, args.output_dir)
    print(f"{manifest['status']}: {args.output_dir}")


if __name__ == "__main__":
    main()
