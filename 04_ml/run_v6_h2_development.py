"""Exploratory, development-only matched A/B feasibility run for V6 H2."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.contract import validate_feature_contract
from features.transform import FeatureTransformer
from run_v6_development import fit_preprocess

G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
DEFAULT_OUT = ROOT / "artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3"
CH4 = ROOT / "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
DEV_SPLITS = ("train", "val_tune", "val_calibrate")
METRIC_SPLIT = "val_tune"
BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 20261218
CLUSTER_BOOTSTRAP_SEED = 20261219
CORE_WITHOUT_ESTIMATE = (
    "purchase_month", "purchase_weekday", "customer_state", "customer_zip_prefix",
    "item_count", "seller_count", "total_price", "total_freight",
)


def file_sha(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def top_k_metrics(y: np.ndarray, scores: np.ndarray, order_ids: np.ndarray) -> tuple[float, float]:
    k = max(1, int(np.ceil(len(scores) * 0.05)))
    selected = np.lexsort((order_ids, -scores))[:k]
    caught = int(y[selected].sum())
    return caught / k, caught / int(y.sum())


def fit_scores(x_train: np.ndarray, y_train: np.ndarray, x_eval: np.ndarray,
               feature_names: list[str], frozen_params: dict) -> np.ndarray:
    positives = int(y_train.sum())
    if positives <= 0 or positives >= len(y_train):
        raise ValueError("S_B train must contain both outcome classes.")
    parameters = {key: value for key, value in frozen_params.items()
                  if key not in {"weight_mode", "tree_rounds", "scale_pos_weight"}}
    parameters["scale_pos_weight"] = float((len(y_train) - positives) / positives)
    booster = xgb.train(
        parameters,
        xgb.DMatrix(x_train, label=y_train, feature_names=feature_names),
        num_boost_round=int(frozen_params["tree_rounds"]),
    )
    return booster.predict(xgb.DMatrix(x_eval, feature_names=feature_names))


def paired_bootstrap_delta(y: np.ndarray, score_a: np.ndarray, score_b: np.ndarray) -> dict:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    n = len(y)
    deltas = []
    for _ in range(BOOTSTRAP_REPLICATES):
        indices = rng.integers(0, n, size=n)
        sample_y = y[indices]
        if sample_y.sum() == 0:
            continue
        deltas.append(
            average_precision_score(sample_y, score_b[indices])
            - average_precision_score(sample_y, score_a[indices])
        )
    if len(deltas) < BOOTSTRAP_REPLICATES * 0.99:
        raise ValueError("Too many bootstrap replicates contained no positive labels.")
    low, high = np.quantile(deltas, [0.025, 0.975])
    return {
        "delta_ap_b_minus_a": float(average_precision_score(y, score_b) - average_precision_score(y, score_a)),
        "ci_95_percentile": [float(low), float(high)],
        "replicates_requested": BOOTSTRAP_REPLICATES,
        "replicates_used": len(deltas),
        "unit": "paired order resampling; development-only; not cluster-adjusted",
        "seed": BOOTSTRAP_SEED,
    }


def paired_cluster_bootstrap_delta(y: np.ndarray, score_a: np.ndarray, score_b: np.ndarray,
                                   cluster_ids: np.ndarray) -> dict:
    codes, uniques = pd.factorize(cluster_ids, sort=True)
    n_clusters = len(uniques)
    if n_clusters == 0 or (codes < 0).any():
        raise ValueError("S_B validation rows need complete cluster IDs.")
    rng = np.random.default_rng(CLUSTER_BOOTSTRAP_SEED)
    deltas = []
    for _ in range(BOOTSTRAP_REPLICATES):
        sampled = rng.integers(0, n_clusters, size=n_clusters)
        cluster_weights = np.bincount(sampled, minlength=n_clusters)
        weights = cluster_weights[codes]
        weighted_positive = int(weights @ y)
        weighted_n = int(weights.sum())
        if weighted_positive == 0 or weighted_positive == weighted_n:
            continue
        ap_a = average_precision_score(y, score_a, sample_weight=weights)
        ap_b = average_precision_score(y, score_b, sample_weight=weights)
        deltas.append(float(ap_b - ap_a))
    if len(deltas) < BOOTSTRAP_REPLICATES * 0.99:
        raise ValueError("Too many cluster-bootstrap replicates lacked both outcome classes.")
    low, high = np.quantile(deltas, [0.025, 0.975])
    return {
        "delta_ap_b_minus_a": float(average_precision_score(y, score_b) - average_precision_score(y, score_a)),
        "ci_95_percentile": [float(low), float(high)],
        "replicates_requested": BOOTSTRAP_REPLICATES,
        "replicates_used": len(deltas),
        "n_clusters": n_clusters,
        "max_orders_per_cluster": int(pd.Series(codes).value_counts().max()),
        "unit": "paired transitive customer/review cluster resampling; development-only",
        "seed": CLUSTER_BOOTSTRAP_SEED,
    }


def run(output: Path = DEFAULT_OUT) -> Path:
    if output.exists():
        raise FileExistsError(f"Output already exists; choose a new version: {output}")

    g0_manifest_path = G0 / "protocol_manifest.json"
    g0_manifest = json.loads(g0_manifest_path.read_text(encoding="utf-8"))
    g0_files = {
        "development_a_core.parquet": G0 / "development_a_core.parquet",
        "development_labels.parquet": G0 / "development_labels.parquet",
        "development_membership.parquet": G0 / "development_membership.parquet",
        "feature_contract.json": G0 / "feature_contract.json",
    }
    for name, path in g0_files.items():
        expected = g0_manifest.get("artifacts_sha256", {}).get(name)
        if not expected or expected != file_sha(path):
            raise ValueError(f"G0 artifact hash mismatch: {name}")

    source_lineage = g0_manifest.get("source_lineage")
    if not isinstance(source_lineage, dict) or source_lineage.get("source_approval_status") != "APPROVED":
        raise ValueError("G0 source lineage is not approved.")
    g1_run_path = G1 / "development_run.json"
    g1_run = json.loads(g1_run_path.read_text(encoding="utf-8"))
    if g1_run.get("source_lineage") != source_lineage or g1_run.get("test_metrics_computed") is not False:
        raise ValueError("G1 must match the current G0 lineage and remain development-only.")
    trials_path = G1 / "development_trials.json"
    trials = json.loads(trials_path.read_text(encoding="utf-8"))
    selected_xgb = trials.get("selected", {}).get("xgboost", {}).get("parameters")
    if not isinstance(selected_xgb, dict) or not selected_xgb.get("tree_rounds"):
        raise ValueError("Could not resolve the frozen G1 XGBoost development configuration.")

    contract = json.loads((G0 / "feature_contract.json").read_text(encoding="utf-8"))
    if tuple(contract.get("predictors", [])) != CORE_WITHOUT_ESTIMATE:
        raise ValueError("A_core predictor contract changed; review this runner before using it.")
    validate_feature_contract(CORE_WITHOUT_ESTIMATE, "A")
    validate_feature_contract((*CORE_WITHOUT_ESTIMATE, "delivery_days"), "B")

    membership = pd.read_parquet(g0_files["development_membership.parquet"])
    membership = membership.loc[
        membership["horizon_days"].eq(60) & membership["split"].isin(DEV_SPLITS)
    ].copy()
    if set(membership["split"].unique()) - set(DEV_SPLITS):
        raise ValueError("A non-development split reached this run.")
    if membership["order_id"].duplicated().any():
        raise ValueError("H60 development membership must be unique by order_id.")

    features = pd.read_parquet(g0_files["development_a_core.parquet"])
    labels = pd.read_parquet(g0_files["development_labels.parquet"])
    a_features = features[["order_id", *CORE_WITHOUT_ESTIMATE]].copy()
    timing = labels[[
        "order_id", "order_purchase_timestamp", "order_delivered_customer_date", "label_available_at",
    ]].copy()
    frame = membership[["order_id", "split", "eligible_b", "label_main"]].merge(
        a_features, on="order_id", how="left", validate="one_to_one",
    ).merge(timing, on="order_id", how="left", validate="one_to_one")
    if frame[list(CORE_WITHOUT_ESTIMATE)].isna().all(axis=1).any():
        raise ValueError("Missing matched A_core features for a development order.")

    for column in ("order_purchase_timestamp", "order_delivered_customer_date", "label_available_at"):
        frame[column] = pd.to_datetime(frame[column], errors="coerce")
    frame["delivery_days"] = (
        frame["order_delivered_customer_date"] - frame["order_purchase_timestamp"]
    ).dt.total_seconds() / 86400
    strict_b_timing = (
        frame["order_purchase_timestamp"].lt(frame["order_delivered_customer_date"])
        & frame["order_delivered_customer_date"].lt(frame["label_available_at"])
        & frame["label_available_at"].le(frame["order_purchase_timestamp"] + pd.Timedelta(days=60))
    )
    eligible_b = frame["eligible_b"].fillna(False).astype(bool)
    if not strict_b_timing.loc[eligible_b].all():
        raise ValueError("G0 eligible_b rows do not satisfy strict H60 A < B < first-review timing.")

    sb = frame.loc[
        eligible_b & frame["label_main"].notna() & strict_b_timing & frame["delivery_days"].gt(0)
    ].copy()
    counts = {}
    for split in DEV_SPLITS:
        subset = sb.loc[sb["split"].eq(split)]
        counts[split] = {"n": len(subset), "positive": int(subset["label_main"].sum())}
    if counts["train"]["n"] == 0 or counts[METRIC_SPLIT]["n"] == 0:
        raise ValueError("Matched H60 S_B needs non-empty train and val_tune splits.")
    if any(values["positive"] == 0 for values in counts.values() if values["n"]):
        raise ValueError("Every reported S_B development split must include a positive label.")

    train = sb.loc[sb["split"].eq("train")].reset_index(drop=True)
    validation = sb.loc[sb["split"].eq(METRIC_SPLIT)].reset_index(drop=True)
    preprocess = fit_preprocess(train, list(CORE_WITHOUT_ESTIMATE))
    transformer = FeatureTransformer(preprocess)
    x_a_train = transformer.transform_batch(train.to_dict("records"))
    x_a_val = transformer.transform_batch(validation.to_dict("records"))
    b_median = float(train["delivery_days"].median())
    if not np.isfinite(b_median):
        raise ValueError("S_B train has no finite delivery_days median.")
    x_b_train = np.column_stack([x_a_train, train["delivery_days"].fillna(b_median).to_numpy(dtype=float)])
    x_b_val = np.column_stack([x_a_val, validation["delivery_days"].fillna(b_median).to_numpy(dtype=float)])
    names_a = list(transformer.feature_names)
    names_b = [*names_a, "delivery_days"]
    y_train = train["label_main"].astype(int).to_numpy()
    y_val = validation["label_main"].astype(int).to_numpy()
    id_val = validation["order_id"].astype(str).to_numpy()

    score_a = fit_scores(x_a_train, y_train, x_a_val, names_a, selected_xgb)
    score_b = fit_scores(x_b_train, y_train, x_b_val, names_b, selected_xgb)
    ap_a = float(average_precision_score(y_val, score_a))
    ap_b = float(average_precision_score(y_val, score_b))
    p_a, r_a = top_k_metrics(y_val, score_a, id_val)
    p_b, r_b = top_k_metrics(y_val, score_b, id_val)
    delta_order = paired_bootstrap_delta(y_val, score_a, score_b)

    ch4_manifest_path = CH4 / "manifest.json"
    ch4_manifest = json.loads(ch4_manifest_path.read_text(encoding="utf-8"))
    if ch4_manifest.get("source_lineage") != source_lineage:
        raise ValueError("Chapter 4 cluster metadata has a different approved source lineage.")
    expected_g0_hashes = {
        "G0_protocol_manifest_sha256": file_sha(g0_manifest_path),
        "G0_development_labels_sha256": file_sha(g0_files["development_labels.parquet"]),
        "G0_development_membership_sha256": file_sha(g0_files["development_membership.parquet"]),
        "G0_development_a_core_sha256": file_sha(g0_files["development_a_core.parquet"]),
    }
    for key, expected in expected_g0_hashes.items():
        if ch4_manifest.get("input_sha256", {}).get(key) != expected:
            raise ValueError(f"Chapter 4 development cohort does not bind current G0 input: {key}.")
    dev_cohort_path = CH4 / "development_cohort.csv.gz"
    expected_cohort_hash = ch4_manifest.get("artifact_sha256", {}).get(dev_cohort_path.name)
    if not expected_cohort_hash or expected_cohort_hash != file_sha(dev_cohort_path):
        raise ValueError("Chapter 4 development cohort artifact hash mismatch.")
    dev_cohort = pd.read_csv(dev_cohort_path)
    if dev_cohort["is_test"].fillna(True).astype(bool).any():
        raise ValueError("Test rows are forbidden in customer/review cluster metadata.")
    if set(dev_cohort["split"].dropna().unique()) - set(DEV_SPLITS):
        raise ValueError("Customer/review cluster metadata contains a non-development split.")
    clusters = dev_cohort.loc[
        dev_cohort["horizon_days"].eq(60)
        & dev_cohort["split"].eq(METRIC_SPLIT)
        & dev_cohort["eligible_b"].fillna(False).astype(bool)
        & dev_cohort["label_main"].notna(),
        ["order_id", "cluster_id"],
    ].copy()
    if clusters["order_id"].duplicated().any() or clusters["cluster_id"].isna().any():
        raise ValueError("Chapter 4 cluster IDs must be complete and unique by order.")
    if set(clusters["order_id"].astype(str)) != set(id_val):
        raise ValueError("Chapter 4 matched S_B cluster rows differ from H2 val_tune IDs.")
    cluster_by_order = clusters.set_index("order_id")["cluster_id"]
    aligned_clusters = validation["order_id"].map(cluster_by_order)
    if aligned_clusters.isna().any():
        raise ValueError("Some H2 validation orders do not have a customer/review cluster.")
    delta_cluster = paired_cluster_bootstrap_delta(
        y_val, score_a, score_b, aligned_clusters.astype(str).to_numpy(),
    )
    delta = {
        "order_bootstrap": delta_order,
        "customer_review_cluster_bootstrap": delta_cluster,
        "cluster_definition": "transitive connected component over customer_unique_id and review_id_selected, pinned by Chapter 4 current-lineage development artifact",
    }

    output.mkdir(parents=True, exist_ok=False)
    metrics = pd.DataFrame([
        {"scenario": "A_core_on_S_B", "split": METRIC_SPLIT, "n_orders": len(y_val),
         "n_positive": int(y_val.sum()), "prevalence": float(y_val.mean()), "ap_low": ap_a,
         "precision_at_5pct": p_a, "recall_at_5pct": r_a},
        {"scenario": "B_core_on_S_B", "split": METRIC_SPLIT, "n_orders": len(y_val),
         "n_positive": int(y_val.sum()), "prevalence": float(y_val.mean()), "ap_low": ap_b,
         "precision_at_5pct": p_b, "recall_at_5pct": r_b},
    ])
    metrics_path = output / "development_metrics.csv"
    metrics.to_csv(metrics_path, index=False, float_format="%.10f")
    delta_path = output / "paired_delta.json"
    write_json(delta_path, delta)

    metric_text = "\n".join(
        f"| {row.scenario} | {row.n_orders:,} | {row.n_positive:,} | {row.ap_low:.4f} | "
        f"{row.precision_at_5pct:.4f} | {row.recall_at_5pct:.4f} |"
        for row in metrics.itertuples(index=False)
    )
    order_low, order_high = delta_order["ci_95_percentile"]
    cluster_low, cluster_high = delta_cluster["ci_95_percentile"]
    report = f"""# H2 matched S_B development-only feasibility run

**Result:** `DEVELOPMENT_ONLY_DESCRIPTIVE`; H2 remains `NOT_ADJUDICATED`.

**Source:** approved run `{source_lineage['source_run_id']}`, version `{source_lineage['source_data_version']}`.
**Protocol:** `draft`; test exposure is `{g0_manifest.get('test_independence_status')}`; **test metrics were not computed**.

## Matched development cohort

Only the G0 H=60 `train`, `val_tune`, and `val_calibrate` rows were read. The runner enforced the strict timing rule `purchase < delivery < first review ≤ purchase + 60 days`. Both models used the same matched `S_B` training orders and the same `val_tune` order IDs. The B model adds only `delivery_days`; the unverified estimated-delivery date and its derived `delay_days` / `is_late` are excluded.

| Development split | S_B orders | Positive labels |
|---|---:|---:|
| train | {counts['train']['n']:,} | {counts['train']['positive']:,} |
| val_tune | {counts['val_tune']['n']:,} | {counts['val_tune']['positive']:,} |
| val_calibrate | {counts['val_calibrate']['n']:,} | {counts['val_calibrate']['positive']:,} |

## Paired `val_tune` metrics

| Model | Orders | Positive | AP_low | Precision@5% | Recall@5% |
|---|---:|---:|---:|---:|---:|
{metric_text}

Paired order bootstrap `ΔAP (B − A)` = **{delta_order['delta_ap_b_minus_a']:+.4f}**, percentile 95% CI **[{order_low:+.4f}, {order_high:+.4f}]** ({delta_order['replicates_used']:,} replicates). Paired customer/review cluster bootstrap gives CI **[{cluster_low:+.4f}, {cluster_high:+.4f}]** over {delta_cluster['n_clusters']:,} clusters ({delta_cluster['replicates_used']:,} replicates; largest cluster {delta_cluster['max_orders_per_cluster']} orders). Both intervals are development-only, not test-set confidence intervals.

## Interpretation limits

The frozen XGBoost depth/round count came from G1 development selection, whose `val_tune` includes these same orders. This run is therefore feasibility/descriptive and not an independent evaluation; it does not adjudicate H2. The cluster bootstrap groups orders through shared customer or canonical review, using only hash-pinned development metadata from Chapter 4. The existing test is `partially_exposed` and was never read by this runner. A future fresh independent cohort or an explicitly approved protocol is required for confirmatory inference.

Inputs and outputs are hash-pinned in [manifest](manifest.json); aggregate metrics are in [CSV](development_metrics.csv) and the order- and cluster-paired deltas are in [JSON](paired_delta.json).
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")

    protocol = {
        "run_id": output.name,
        "generated_at_ict": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds"),
        "evidence_scope": "DEVELOPMENT_ONLY_DESCRIPTIVE",
        "h_primary_days": 60,
        "feature_pair": ["A_core_without_unverified_estimate", "A_core_without_unverified_estimate_plus_delivery_days"],
        "matched_population": "S_B",
        "fit_split": "train",
        "metric_split": METRIC_SPLIT,
        "development_counts_by_split": counts,
        "test_metrics_computed": False,
        "h2_adjudicated": False,
        "source_lineage": source_lineage,
        "protocol_lock_status": g0_manifest.get("protocol_lock_status"),
        "test_independence_status": g0_manifest.get("test_independence_status"),
        "g1_frozen_xgboost_parameters": selected_xgb,
        "weight_policy": "recompute negative/positive ratio on matched S_B train and apply equally to A and B",
        "bootstrap_method": delta,
        "metrics": {
            row["scenario"]: {key: row[key] for key in ("n_orders", "n_positive", "prevalence", "ap_low", "precision_at_5pct", "recall_at_5pct")}
            for row in metrics.to_dict(orient="records")
        },
        "input_sha256": {
            **{f"g0/{name}": file_sha(path) for name, path in g0_files.items()},
            "g0/protocol_manifest.json": file_sha(g0_manifest_path),
            "g1/development_run.json": file_sha(g1_run_path),
            "g1/development_trials.json": file_sha(trials_path),
            "ch4/manifest.json": file_sha(ch4_manifest_path),
            "ch4/development_cohort.csv.gz": file_sha(dev_cohort_path),
        },
        "code_sha256": file_sha(Path(__file__).resolve()),
        "limitations": [
            "val_tune rows overlap prior G1 development selection and are not independent",
            "the historical test was not read and remains partially exposed",
            "val_tune overlap with G1 selection remains even with cluster resampling",
            "this run does not adjudicate H2 or establish independent validation",
        ],
    }
    protocol["output_sha256"] = {
        path.name: file_sha(path) for path in (metrics_path, delta_path, report_path)
    }
    acceptance = {
        "status": "PASS_DEVELOPMENT_ONLY_FEASIBILITY",
        "evidence_scope": protocol["evidence_scope"],
        "checks": {
            "approved_source_lineage": True,
            "g0_artifact_hashes_match": True,
            "g1_lineage_matches_g0": True,
            "only_development_splits_used": True,
            "strict_h60_delivery_before_first_review": True,
            "matched_s_b_order_ids_for_a_and_b": True,
            "unverified_eta_excluded": True,
            "cluster_metadata_hash_matches_current_g0_lineage": True,
            "cluster_ids_cover_exact_matched_val_tune_s_b": True,
            "cluster_bootstrap_uses_development_only_rows": True,
            "test_metrics_computed": False,
            "h2_adjudicated": False,
        },
        "limitations": protocol["limitations"],
        "manifest": "manifest.json",
    }
    acceptance_path = output / "acceptance.json"
    write_json(acceptance_path, acceptance)
    protocol["output_sha256"][acceptance_path.name] = file_sha(acceptance_path)
    write_json(output / "manifest.json", protocol)
    return output


if __name__ == "__main__":
    print(run())
