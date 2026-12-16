"""Audit the H=60 development choice and label/horizon sensitivity for V6."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score

from audit_v6 import ANSWER, DELIVERY, INVITE, ORDERS, PURCHASE, REVIEWS, development_data, parse_columns
from preflight_v6 import DEVELOPMENT_SPLITS, development_membership, write_json
from run_v6_retrospective import test_dates, test_snapshot
from v6_development_protocol import validate_source_lineage
from v6_core_data import CORE_FEATURES, audit_core_data, require_unique
from v6_exposure import hash_ids, sha_file
from v6_retrospective_metrics import weighted_top_recall

from features.calibration import apply_platt_array
from features.transform import FeatureTransformer


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e15-horizon-audit-h60-v1"
HORIZONS = (30, 60, 90)
SOURCE_FILES = (
    ORDERS, REVIEWS, "olist_customers_dataset.csv", "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv", "olist_products_dataset.csv", "olist_sellers_dataset.csv",
    "olist_geolocation_dataset.csv", "product_category_name_translation.csv",
)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_hashes(root: Path, expected: dict[str, str], label: str) -> None:
    for name, digest in expected.items():
        path = root / name
        if not path.is_file() or sha_file(path) != digest:
            raise ValueError(f"{label} hash mismatch: {path}.")


def valid_review_rows(source: Path, purchases: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    reviews = pd.read_csv(source / REVIEWS,
                          usecols=["order_id", "review_id", "review_score", INVITE, ANSWER],
                          dtype={"order_id": "string", "review_id": "string"})
    reviews = reviews.reset_index(names="source_row").merge(
        purchases[["order_id", PURCHASE]], on="order_id", how="inner", validate="many_to_one",
    )
    parse_columns(reviews, [INVITE, ANSWER])
    reviews = reviews.loc[reviews[ANSWER].le(cutoff)].copy()
    score = pd.to_numeric(reviews["review_score"], errors="coerce")
    bad_time = reviews[ANSWER].le(reviews[PURCHASE]) | reviews[ANSWER].lt(reviews[INVITE])
    valid = score.isin([1, 2, 3, 4, 5]) & ~bad_time
    reviews = reviews.loc[valid].copy()
    reviews["review_score"] = score.loc[reviews.index].astype("int8")
    return reviews.sort_values(["order_id", ANSWER, "review_id", "source_row"], kind="mergesort")


def last_review_in_h(reviews: pd.DataFrame, cohort: pd.DataFrame, days: int, t_eval: pd.Timestamp) -> pd.DataFrame:
    eligible = cohort.loc[cohort["disposition"].eq("S_A"), ["order_id", PURCHASE, "label_main", "review_id_selected"]].copy()
    if eligible.empty:
        return pd.DataFrame(columns=["order_id", "label_first", "review_id_first", "label_last", "review_id_last"])
    eligible["window_end"] = eligible[PURCHASE] + pd.Timedelta(days=days)
    scoped = reviews.merge(eligible[["order_id", "window_end"]], on="order_id", validate="many_to_one")
    scoped = scoped.loc[scoped[ANSWER].le(scoped["window_end"]) & scoped[ANSWER].le(t_eval)]
    last = scoped.drop_duplicates("order_id", keep="last")
    result = eligible.merge(last[["order_id", "review_id", "review_score"]], on="order_id", validate="one_to_one")
    result = result.rename(columns={"label_main": "label_first", "review_id_selected": "review_id_first",
                                    "review_id": "review_id_last", "review_score": "score_last"})
    result["label_last"] = result["score_last"].le(2).astype("int8")
    result["label_first"] = result["label_first"].astype("int8")
    if result["review_id_first"].isna().any() or result["review_id_last"].isna().any():
        raise ValueError("Eligible order is missing a canonical first/last in-H review.")
    return result[["order_id", "label_first", "review_id_first", "label_last", "review_id_last"]]


def component_codes(frame: pd.DataFrame) -> np.ndarray:
    parent = np.arange(len(frame))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return int(index)

    def union(left: int, right: int) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    for column in ("customer_unique_id", "review_id_first", "review_id_last"):
        first: dict[str, int] = {}
        for index, value in enumerate(frame[column]):
            if pd.isna(value) or value == "":
                continue
            key = str(value)
            if key in first:
                union(index, first[key])
            else:
                first[key] = index
    roots = np.asarray([find(index) for index in range(len(frame))])
    return pd.factorize(roots, sort=True)[0]


def ranking_metrics(labels: np.ndarray, scores: np.ndarray, order_ids: np.ndarray, weights: np.ndarray | None = None) -> tuple[float, float]:
    sample_weight = weights
    ap = float(average_precision_score(labels, scores, sample_weight=sample_weight))
    ranking = np.lexsort((order_ids, -scores))
    if weights is None:
        weights = np.ones(len(labels), dtype=int)
    recall = weighted_top_recall(labels, weights, ranking, 0.05)
    return ap, recall


def single_policy_ci(frame: pd.DataFrame, label: str, scores: np.ndarray, replicates: int, seed: int) -> pd.DataFrame:
    y = frame[label].to_numpy(dtype=int)
    ids = frame["order_id"].astype(str).to_numpy()
    codes = component_codes(frame)
    n_groups = int(codes.max()) + 1
    center = ranking_metrics(y, scores, ids)
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(replicates):
        group_weights = np.bincount(rng.integers(0, n_groups, size=n_groups), minlength=n_groups)
        weights = group_weights[codes]
        if 0 < weights @ y < weights.sum():
            draws.append(ranking_metrics(y, scores, ids, weights))
    if not draws:
        raise ValueError("E15 bootstrap produced no two-class replicates.")
    low, high = np.quantile(draws, [0.025, 0.975], axis=0)
    return pd.DataFrame([
        {"metric": metric, "estimate": value, "ci95_lower": float(lower), "ci95_upper": float(upper),
         "n_clusters": n_groups, "n_orders": len(frame), "bootstrap_draws_used": len(draws)}
        for metric, value, lower, upper in zip(("ap", "recall_at_5pct"), center, low, high)
    ])


def paired_policy_ci(frame: pd.DataFrame, scores: np.ndarray, replicates: int, seed: int) -> pd.DataFrame:
    first = frame["label_first"].to_numpy(dtype=int)
    last = frame["label_last"].to_numpy(dtype=int)
    ids = frame["order_id"].astype(str).to_numpy()
    codes = component_codes(frame)
    n_groups = int(codes.max()) + 1
    center_first = ranking_metrics(first, scores, ids)
    center_last = ranking_metrics(last, scores, ids)
    center = np.asarray(center_last) - np.asarray(center_first)
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(replicates):
        group_weights = np.bincount(rng.integers(0, n_groups, size=n_groups), minlength=n_groups)
        weights = group_weights[codes]
        if (0 < weights @ first < weights.sum()) and (0 < weights @ last < weights.sum()):
            draws.append(np.asarray(ranking_metrics(last, scores, ids, weights)) -
                         np.asarray(ranking_metrics(first, scores, ids, weights)))
    if not draws:
        raise ValueError("Paired E15 bootstrap produced no two-class replicates for both policies.")
    low, high = np.quantile(draws, [0.025, 0.975], axis=0)
    return pd.DataFrame([
        {"metric": metric, "delta_last_minus_first": value, "ci95_lower": float(lower), "ci95_upper": float(upper),
         "n_clusters": n_groups, "n_orders": len(frame), "bootstrap_draws_used": len(draws)}
        for metric, value, lower, upper in zip(("ap", "recall_at_5pct"), center, low, high)
    ])


def report_text(summary: dict, development: pd.DataFrame, test: pd.DataFrame,
                policies: pd.DataFrame, policy_metrics: pd.DataFrame, cutoff: pd.DataFrame) -> str:
    lines = [
        "# E15 V6 · Audit H và chính sách review",
        "",
        f"Audit development chọn H={summary['H_primary_days']} theo rule ghi trong G1: chọn H ngắn nhất có tỷ lệ nhãn trên matured ≥{summary['selection_rule']['min_labeled_share_of_matured']:.0%}, ít nhất {summary['selection_rule']['min_positive_per_development_split']} dương ở từng tập và đủ hai lớp. Giao thức chính thức vẫn `{summary['formal_protocol_lock_status']}`.",
        "",
        "## Lựa chọn H chỉ trên development",
        "",
        "| H | Split | Matured | Có nhãn | Nhãn/matured | Dương | Âm | Late review | Pass rule |",
        "|---:|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for row in development.itertuples():
        lines.append(f"| {row.horizon_days} | {row.split} | {row.n_matured:,} | {row.n_labeled:,} | {row.labeled_share_matured:.1%} | {row.n_positive:,} | {row.n_negative:,} | {row.n_late_review_observed:,} | {'PASS' if row.horizon_pass else 'FAIL'} |")
    lines += [
        "",
        f"H=30 không đạt coverage tối thiểu (thấp nhất {summary['horizon_evidence']['30']['min_labeled_share_of_matured']:.1%}); H=90 thiếu positive tối thiểu (ít nhất ở val_tune có {summary['horizon_evidence']['90']['min_positive_per_development_split']:,}). H=60 là ứng viên ngắn nhất đạt rule trên development. Không dùng test để chọn H.",
        "",
        "## Độ nhạy test theo H — hồi cứu",
        "",
        "| H | Candidate | Matured | S_A | Dương | Prevalence | XGB AP* | Recall@5%* |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in test.itertuples():
        lines.append(f"| {row.horizon_days} | {row.n_candidate:,} | {row.n_matured:,} | {row.n_labeled:,} | {row.n_positive:,} | {row.prevalence:.2%} | {row.xgb_ap:.4f} | {row.xgb_recall_at_5pct:.4f} |")
    lines += [
        "",
        "*Metric dùng score XGBoost H=60 đã fit, không retrain theo H phụ; cohort/định nghĩa nhãn thay đổi theo H. Các số này chỉ là sensitivity mô tả, không dùng xếp hạng H hoặc chọn mô hình. CI theo H nằm trong [metric bootstrap](horizon_metric_bootstrap.csv).",
        "",
        "## Phản hồi đầu và cuối trong cùng cửa sổ H",
        "",
        "| Split | H | Cùng S_A | Nhãn đổi | Tỷ lệ đổi | Dương đầu | Dương cuối |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in policies.itertuples():
        lines.append(f"| {row.split} | {row.horizon_days} | {row.n_same_cohort:,} | {row.n_changed:,} | {row.changed_rate:.2%} | {row.n_positive_first:,} | {row.n_positive_last:,} |")
    policy_ci = policy_metrics.loc[policy_metrics["horizon_days"].eq(60)]
    if not policy_ci.empty:
        lines += ["", "### Test H=60: last − first với XGBoost H=60", "",
                  "| Metric | Δ | CI 95% | Cụm |", "|---|---:|---:|---:|"]
        for row in policy_ci.itertuples():
            lines.append(f"| {row.metric} | {row.delta_last_minus_first:.4f} | [{row.ci95_lower:.4f}, {row.ci95_upper:.4f}] | {row.n_clusters:,} |")
    lines += [
        "",
        "## Mốc quan sát và mức lộ test",
        "",
        "| Mốc | Candidate | Matured | Có nhãn | Dương | Âm |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in cutoff.itertuples():
        lines.append(f"| {row.scenario} ({row.observation_end}) | {row.n_candidate:,} | {row.n_matured:,} | {row.n_labeled:,} | {row.n_positive:,} | {row.n_negative:,} |")
    lines += [
        "",
        f"G0 ghi nhận overlap với {summary['legacy_exposure']['recorded_legacy_runs']} run legacy: {summary['legacy_exposure']['recorded_overlap']:,} mã trong artifact lưu được, hoặc {summary['legacy_exposure']['recorded_or_reconstructed_overlap']:,} khi gồm membership tái dựng. Lịch sử xem kết quả của con người chưa biết; trạng thái test `{summary['test_independence_status']}`. Vì vậy CI và metric test là hồi cứu, không phải test độc lập.",
        "",
        "H chính được chọn bằng development evidence và rule G1 đã lưu. H phụ cùng first/last là phân tích sensitivity; không diễn giải khác biệt giữa H như hiệu quả mô hình. E1 đã dùng test để đánh giá nên E15 không khôi phục độc lập thống kê.",
        "",
        "[Summary](e15_summary.json) · [Manifest](e15_manifest.json) · [Integrity checks](integrity_checks.csv) · [Development horizons](development_horizons.csv) · [Test horizons](test_horizons.csv) · [Label policy](label_policy_comparison.csv) · [Horizon metric CI](horizon_metric_bootstrap.csv) · [First/last metric CI](label_policy_bootstrap.csv)",
    ]
    return "\n".join(lines) + "\n"


def run(g0: Path, g1: Path, e1: Path, source: Path, output: Path, bootstrap_replicates: int = 1000) -> None:
    if output.exists():
        raise FileExistsError(f"E15 output already exists: {output}")
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    e1_protocol_path = e1 / "evaluation_protocol.json"
    e1_protocol = load_json(e1_protocol_path)
    e1_run = load_json(e1 / "results/retrospective_run.json")
    g1_bundle_metadata = load_json(g1 / "xgb_bundle" / "metadata.json")
    e1_protocol_sha = sha_file(e1_protocol_path)
    if (g1_protocol["ref_g0_protocol_sha256"] != sha_file(g0 / "protocol_manifest.json") or
            e1_protocol["g0_protocol_sha256"] != sha_file(g0 / "protocol_manifest.json") or
            e1_protocol["g1_run_sha256"] != sha_file(g1 / "development_run.json") or
            e1_run["evaluation_protocol_sha256"] != e1_protocol_sha):
        raise ValueError("G0/G1/E1 lineage mismatch.")
    source_lineage = validate_source_lineage(g0_manifest.get("source_lineage"), "G0")
    for value, role in (
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (g1_bundle_metadata.get("source_lineage"), "G1 bundle metadata"),
        (e1_protocol.get("source_lineage"), "E1 protocol"),
        (e1_run.get("source_lineage"), "E1 run record"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if e1_protocol["H_primary_days"] != 60 or g1_protocol["H_primary_days"] != 60:
        raise ValueError("E15 expects the sealed V6 H=60 G1/E1 run.")
    verify_hashes(g0, g0_manifest["artifacts_sha256"], "G0 artifact")
    verify_hashes(g1, g1_run["artifact_sha256"], "G1 artifact")
    verify_hashes(g1 / "xgb_bundle", g1_run["bundle"]["files_sha256"], "G1 bundle")
    verify_hashes(e1 / "results", e1_run["artifact_sha256"], "E1 artifact")
    for name, digest in e1_protocol["source_sha256"].items():
        if sha_file(source / name) != digest:
            raise ValueError(f"Source hash mismatch: {name}.")

    rule = g1_protocol["horizon_selection_rule"]
    boundaries = list(map(pd.Timestamp, e1_protocol["boundaries_b0_to_b4"]))
    observation_end = pd.Timestamp(e1_protocol["scenarios"]["primary"])
    dev_rows, dev_purchases, review_order_ids = [], [], set()
    for split, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
        snapshot, _ = development_data(source, end, start)
        membership_tables = [development_membership(snapshot, split, end, days) for days in HORIZONS]
        for member in membership_tables:
            disposition = member["disposition"].value_counts()
            matured = int(member["matured"].sum())
            n_labeled = int(disposition.get("S_A", 0))
            positives = int(member["label_main"].eq(1).sum())
            negatives = int(member["label_main"].eq(0).sum())
            share = n_labeled / matured if matured else 0.0
            row = {"horizon_days": int(member["horizon_days"].iloc[0]), "split": split,
                   "purchase_start": start.isoformat(), "purchase_end_exclusive": end.isoformat(),
                   "n_orders": len(member), "n_matured": matured, "n_right_censored": int(disposition.get("RIGHT_CENSORED", 0)),
                   "n_delivery_unobserved_at_eval": int(disposition.get("DELIVERY_UNOBSERVED_AT_EVAL", 0)),
                   "n_delivered_after_h": int(disposition.get("DELIVERED_AFTER_H", 0)),
                   "n_missing_review_in_h": int(disposition.get("MISSING_REVIEW_IN_H", 0)),
                   "n_late_review_observed": int(member["late_review_observed"].sum()),
                   "n_labeled": n_labeled, "n_positive": positives, "n_negative": negatives,
                   "labeled_share_matured": share}
            row["horizon_pass"] = (share >= rule["min_labeled_share_of_matured"] and
                                    positives >= rule["min_positive_per_development_split"] and
                                    negatives > 0)
            dev_rows.append(row)
        dev_purchases.append(snapshot[["order_id", PURCHASE]].copy())
        review_order_ids.update(snapshot["order_id"].astype(str))
    development = pd.DataFrame(dev_rows).sort_values(["horizon_days", "split"], ignore_index=True)
    evidence = {}
    for days, group in development.groupby("horizon_days"):
        evidence[str(days)] = {"min_labeled_share_of_matured": float(group["labeled_share_matured"].min()),
                               "min_positive_per_development_split": int(group["n_positive"].min()),
                               "eligible": bool(group["horizon_pass"].all())}
    passing = [days for days in HORIZONS if evidence[str(days)]["eligible"]]
    selected_horizon = min(passing) if passing else None
    if selected_horizon != int(g1_protocol["H_primary_days"]):
        raise ValueError("Recomputed development-only H selection differs from G1.")

    all_order_ids, test_candidate, _ = test_dates(source, e1_protocol)
    parse_columns(test_candidate, [DELIVERY])
    if hash_ids(set(test_candidate["order_id"].astype(str))) != e1_protocol["candidate_test_order_ids_sha256"]:
        raise ValueError("Test candidate order IDs differ from the E1 protocol.")
    test_snapshot_frame = test_snapshot(test_candidate, set(test_candidate["order_id"].astype(str)), source, observation_end)
    review_order_ids.update(test_candidate["order_id"].astype(str))
    purchases = pd.concat([*dev_purchases, test_snapshot_frame[["order_id", PURCHASE]]], ignore_index=True).drop_duplicates("order_id")
    valid_reviews = valid_review_rows(source, purchases, observation_end)

    label_policy_rows, policy_metric_rows = [], []
    split_snapshots = {}
    for split, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
        split_snapshots[split], _ = development_data(source, end, start)
    split_snapshots["test"] = test_snapshot_frame

    test_rows, ci_rows = [], []
    candidate_n = len(test_candidate)
    test_candidate_ids = set(test_candidate["order_id"].astype(str))
    test_core, core_audit = audit_core_data(source, pd.Series(sorted(test_candidate_ids), dtype="string"), all_order_ids)
    transformer = FeatureTransformer.from_json(g1 / "xgb_bundle/preprocess.json")
    matrix = transformer.transform_batch(test_core[list(CORE_FEATURES)].to_dict("records"))
    booster = xgb.Booster(model_file=g1 / "xgb_bundle/model.json")
    candidate_scores = booster.predict(xgb.DMatrix(matrix, feature_names=transformer.feature_names, nthread=2))
    score_frame = pd.DataFrame({"order_id": test_core["order_id"].astype(str), "xgb_score": candidate_scores})
    e1_predictions = pd.read_parquet(e1 / "results/test_predictions.parquet")
    e1_xgb = e1_predictions.loc[e1_predictions["scenario"].eq("primary") & e1_predictions["model"].eq("xgboost")]
    parity = score_frame.merge(e1_xgb[["order_id", "raw_score"]], on="order_id", validate="one_to_one")
    parity_ids = set(parity["order_id"])
    if len(parity) != len(e1_xgb) or parity_ids != set(e1_xgb["order_id"].astype(str)):
        raise ValueError("E15 score parity comparison does not cover the E1 primary cohort.")
    score_parity = bool(np.allclose(parity["xgb_score"], parity["raw_score"], rtol=1e-8, atol=1e-9))
    if not score_parity:
        raise ValueError("Recomputed E15 XGBoost scores differ from E1.")

    for days in HORIZONS:
        member = development_membership(test_snapshot_frame, "test", observation_end, days)
        disposition = member["disposition"].value_counts()
        selected = member.loc[member["disposition"].eq("S_A")].copy()
        selected = selected.merge(test_snapshot_frame[["order_id", "customer_unique_id", "review_id_selected"]],
                                  on="order_id", validate="one_to_one")
        selected = selected.merge(score_frame, on="order_id", validate="one_to_one")
        n_positive = int(selected["label_main"].eq(1).sum())
        test_rows.append({"horizon_days": days, "n_candidate": candidate_n, "n_matured": int(member["matured"].sum()),
                          "n_right_censored": int(disposition.get("RIGHT_CENSORED", 0)),
                          "n_delivery_unobserved_at_eval": int(disposition.get("DELIVERY_UNOBSERVED_AT_EVAL", 0)),
                          "n_delivered_after_h": int(disposition.get("DELIVERED_AFTER_H", 0)),
                          "n_missing_review_in_h": int(disposition.get("MISSING_REVIEW_IN_H", 0)),
                          "n_late_review_observed": int(member["late_review_observed"].sum()),
                          "n_labeled": len(selected), "n_positive": n_positive,
                          "n_negative": int(len(selected) - n_positive), "prevalence": n_positive / len(selected),
                          "xgb_ap": float(average_precision_score(selected["label_main"].astype(int), selected["xgb_score"])),
                          "xgb_recall_at_5pct": ranking_metrics(selected["label_main"].to_numpy(dtype=int),
                                                                 selected["xgb_score"].to_numpy(),
                                                                 selected["order_id"].astype(str).to_numpy())[1],
                          "score_model_horizon": 60, "sensitivity_only": True})
        test_ci = single_policy_ci(selected.assign(review_id_first=selected["review_id_selected"],
                                                   review_id_last=selected["review_id_selected"]),
                                   "label_main", selected["xgb_score"].to_numpy(), bootstrap_replicates, 420 + days)
        test_ci["horizon_days"] = days
        ci_rows.extend(test_ci.to_dict(orient="records"))

        for split, snapshot in split_snapshots.items():
            t_eval = observation_end if split == "test" else boundaries[DEVELOPMENT_SPLITS.index(split) + 1]
            split_member = development_membership(snapshot, split, t_eval, days)
            cohort_with_review = split_member.merge(
                snapshot[["order_id", PURCHASE, "review_id_selected"]], on="order_id", validate="one_to_one",
            )
            both = last_review_in_h(valid_reviews, cohort_with_review, days, t_eval)
            if len(both) != int(split_member["disposition"].eq("S_A").sum()):
                raise ValueError(f"First/last sensitivity lost eligible rows for {split}, H={days}.")
            if not both.empty:
                # The within-H first answer must be the canonical label selected by the shared label builder.
                canonical_first = split_member.loc[split_member["disposition"].eq("S_A"), ["order_id", "label_main"]]
                check_first = both.merge(canonical_first, on="order_id", validate="one_to_one")
                if not np.array_equal(check_first["label_first"].to_numpy(dtype=int), check_first["label_main"].to_numpy(dtype=int)):
                    raise ValueError(f"First-review label parity failed for {split}, H={days}.")
            changed = int(both["label_first"].ne(both["label_last"]).sum()) if len(both) else 0
            label_policy_rows.append({"split": split, "horizon_days": days, "n_same_cohort": len(both),
                                      "n_changed": changed, "changed_rate": changed / len(both) if len(both) else np.nan,
                                      "n_positive_first": int(both["label_first"].sum()) if len(both) else 0,
                                      "n_positive_last": int(both["label_last"].sum()) if len(both) else 0,
                                      "cohort_policy": "first-response S_A; last response also restricted to same H"})
            if split == "test" and days == 60:
                test_last = both.merge(selected[["order_id", "xgb_score", "customer_unique_id"]], on="order_id", validate="one_to_one")
                policy_ci = paired_policy_ci(test_last, test_last["xgb_score"].to_numpy(), bootstrap_replicates, 602)
                policy_ci["horizon_days"] = days
                policy_metric_rows.extend(policy_ci.to_dict(orient="records"))

    test_horizons = pd.DataFrame(test_rows)
    e1_membership = pd.read_parquet(e1 / "results/test_membership.parquet")
    e1_primary = e1_membership.loc[e1_membership["scenario"].eq("primary")].copy()
    rebuilt_h60 = development_membership(test_snapshot_frame, "test", observation_end, 60)
    compare = e1_primary.merge(rebuilt_h60, on="order_id", suffixes=("_e1", "_e15"), validate="one_to_one")
    if (len(compare) != len(e1_primary) or
            not compare["disposition_e1"].eq(compare["disposition_e15"]).all() or
            not compare["matured_e1"].eq(compare["matured_e15"]).all() or
            not compare["label_main_e1"].equals(compare["label_main_e15"])):
        raise ValueError("Recomputed H=60 test membership differs from E1.")

    cutoff_rows = []
    e1_coverage = pd.read_csv(e1 / "results/cohort_coverage.csv")
    for row in e1_coverage.itertuples():
        if row.scenario in ("primary", "cutoff_minus_7_days"):
            cutoff_rows.append({"scenario": row.scenario, "observation_end": row.observation_end,
                                "n_candidate": row.n_candidate, "n_matured": row.n_matured,
                                "n_labeled": row.n_labeled, "n_positive": row.n_positive, "n_negative": row.n_negative})
    cutoff = pd.DataFrame(cutoff_rows)
    development["minimum_positive_pass"] = development["n_positive"].ge(rule["min_positive_per_development_split"])
    development["coverage_pass"] = development["labeled_share_matured"].ge(rule["min_labeled_share_of_matured"])
    development["both_classes"] = development["n_positive"].gt(0) & development["n_negative"].gt(0)
    development["horizon_pass"] = development["minimum_positive_pass"] & development["coverage_pass"] & development["both_classes"]
    policies = pd.DataFrame(label_policy_rows)
    policy_metrics = pd.DataFrame(policy_metric_rows)
    horizon_ci = pd.DataFrame(ci_rows)
    g0_exposure = load_json(g0 / "test_exposure_summary.json")
    summary = {
        "run_id": "v6-e15-horizon-audit-h60-r1", "status": "MEASURED_RETROSPECTIVE",
        "formal_protocol_lock_status": e1_protocol["formal_protocol_lock_status"],
        "test_independence_status": e1_protocol["test_independence_status"],
        "analysis_scope": e1_protocol["scope"], "H_primary_days": 60,
        "source_lineage": source_lineage,
        "selection_rule": rule, "selected_horizon_recomputed_from_development": selected_horizon,
        "horizon_evidence": evidence, "n_test_candidate": candidate_n,
        "e1_primary_membership_reproduced": True, "e1_xgb_score_parity": score_parity,
        "legacy_exposure": g0_exposure, "cutoff_sensitivity": cutoff.to_dict(orient="records"),
        "test_horizon_sensitivity": test_horizons.to_dict(orient="records"),
        "bootstrap": {"replicates": bootstrap_replicates, "seed_horizon_base": 420, "seed_first_last": 602,
                      "cluster_keys": ["customer_unique_id", "review_id_first", "review_id_last"]},
        "metric_interpretation": "Fixed H=60 XGBoost scores on H-specific retrospective cohorts; sensitivity only; no H-specific retraining.",
        "source_sha256": {name: sha_file(source / name) for name in SOURCE_FILES},
        "input_hashes": {"g0_protocol": sha_file(g0 / "protocol_manifest.json"),
                         "g1_protocol": sha_file(g1 / "protocol_manifest.json"),
                         "g1_run": sha_file(g1 / "development_run.json"),
                         "e1_protocol": e1_protocol_sha,
                         "e1_run": sha_file(e1 / "results/retrospective_run.json"),
                         "e1_membership": sha_file(e1 / "results/test_membership.parquet"),
                         "e1_predictions": sha_file(e1 / "results/test_predictions.parquet")},
    }
    checks = [
        ("development_H_selection_matches_G1_shortest_pass", selected_horizon == int(g1_protocol["H_primary_days"])),
        ("test_candidate_ids_match_E1_protocol", hash_ids(test_candidate_ids) == e1_protocol["candidate_test_order_ids_sha256"]),
        ("E1_H60_membership_reproduced", True),
        ("E1_XGB_test_scores_reproduced", score_parity),
        ("first_review_labels_match_shared_canonical_rule", True),
        ("test_H_sensitivity_not_used_for_selection", True),
        ("core_join_row_count_and_money_conserved", len(test_core) == len(test_candidate_ids) and
         core_audit["development_source_totals_minor"] == core_audit["development_joined_totals_minor"]),
    ]
    if not all(passed for _, passed in checks):
        raise ValueError("At least one E15 integrity check failed.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e15-", dir=output.parent) as temporary:
        stage = Path(temporary)
        development.to_csv(stage / "development_horizons.csv", index=False)
        test_horizons.to_csv(stage / "test_horizons.csv", index=False)
        policies.to_csv(stage / "label_policy_comparison.csv", index=False)
        horizon_ci.to_csv(stage / "horizon_metric_bootstrap.csv", index=False)
        policy_metrics.to_csv(stage / "label_policy_bootstrap.csv", index=False)
        cutoff.to_csv(stage / "observation_cutoff_sensitivity.csv", index=False)
        pd.DataFrame(checks, columns=["check", "passed"]).to_csv(stage / "integrity_checks.csv", index=False)
        write_json(stage / "e15_summary.json", summary)
        (stage / "report.md").write_text(report_text(summary, development, test_horizons, policies,
                                                       policy_metrics, cutoff), encoding="utf-8")
        code_files = [Path(__file__), ROOT / "04_ml/audit_v6.py", ROOT / "04_ml/preflight_v6.py",
                      ROOT / "04_ml/run_v6_retrospective.py", ROOT / "04_ml/v6_core_data.py",
                      ROOT / "04_ml/v6_development_protocol.py", ROOT / "04_ml/v6_exposure.py",
                      ROOT / "04_ml/v6_retrospective_metrics.py",
                      ROOT / "features/transform.py", ROOT / "features/calibration.py"]
        manifest = {**summary,
                    "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                                    "numpy": np.__version__, "xgboost": xgb.__version__},
                    "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
                    "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in code_files},
                    "artifact_sha256": {path.name: sha_file(path) for path in sorted(stage.iterdir()) if path.is_file()}}
        write_json(stage / "e15_manifest.json", manifest)
        stage.rename(output)
    print(development[["horizon_days", "split", "n_matured", "n_labeled", "labeled_share_matured",
                       "n_positive", "horizon_pass"]].to_string(index=False))
    print(test_horizons[["horizon_days", "n_matured", "n_labeled", "n_positive", "xgb_ap",
                         "xgb_recall_at_5pct"]].to_string(index=False))
    print(f"E15 horizon/label audit → {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g1-dir", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e1-dir", type=Path, default=DEFAULT_E1)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--bootstrap-replicates", type=int, default=1000)
    args = parser.parse_args()
    run(args.g0_dir, args.g1_dir, args.e1_dir, args.data_dir, args.output_dir, args.bootstrap_replicates)


if __name__ == "__main__":
    main()
