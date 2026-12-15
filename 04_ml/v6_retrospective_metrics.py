"""Retrospective ranking, calibration and clustered paired uncertainty."""

import math

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, confusion_matrix, log_loss

from evaluate import compute_metrics


def cluster_codes(cohort: pd.DataFrame) -> np.ndarray:
    """Link orders sharing either a customer or canonical review, including transitive links."""
    roots = np.arange(len(cohort))

    def root(position):
        while roots[position] != position:
            roots[position] = roots[roots[position]]
            position = roots[position]
        return position

    for column in ("customer_unique_id", "review_id_selected"):
        first = {}
        for position, key in enumerate(cohort[column]):
            if pd.isna(key) or key == "":
                continue
            roots[root(position)] = root(first.setdefault(key, position))
    return np.unique([root(position) for position in range(len(cohort))], return_inverse=True)[1]


def weighted_top_recall(labels, weights, ranking, fraction):
    ranked_weights = weights[ranking]
    budget = math.ceil(fraction * int(weights.sum()))
    available = np.maximum(budget - (np.cumsum(ranked_weights) - ranked_weights), 0)
    selected = np.minimum(ranked_weights, available)
    return float((selected @ labels[ranking]) / (weights @ labels))


def confidence_intervals(frame, models, fraction, samples, seed):
    labels = frame["label_main"].to_numpy(dtype=int)
    codes = cluster_codes(frame)
    groups = int(codes.max()) + 1
    ids = frame["order_id"].to_numpy(dtype=str)
    scores = [frame[f"{model}_calibrated"].to_numpy() for model in models]
    orders = [np.lexsort((ids, -score)) for score in scores]

    def metric_pair(weights):
        return np.array([[average_precision_score(labels, score, sample_weight=weights),
                          weighted_top_recall(labels, weights, order, fraction)]
                         for score, order in zip(scores, orders)])

    def with_contrast(values):
        return np.vstack([values, values[1] - values[0]])

    center = with_contrast(metric_pair(np.ones(len(frame), dtype=int)))
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(samples):
        counts = np.bincount(rng.integers(0, groups, size=groups), minlength=groups)
        weights = counts[codes]
        if 0 < weights @ labels < weights.sum():
            draws.append(with_contrast(metric_pair(weights)))
    if not draws:
        raise ValueError("Cluster bootstrap did not produce any two-class replicates.")
    low, high = np.quantile(draws, [0.025, 0.975], axis=0)
    rows = []
    for i, model in enumerate([*models, f"{models[1]}_minus_{models[0]}"]):
        for j, metric in enumerate(("ap_calibrated", "recall_at_5pct")):
            rows.append({"model_or_contrast": model, "metric": metric, "estimate": center[i, j],
                         "ci95_lower": low[i, j], "ci95_upper": high[i, j],
                         "n_clusters": groups, "n_orders": len(frame), "bootstrap_draws_used": len(draws)})
    return pd.DataFrame(rows)


def evaluate_metrics(frame, models, thresholds, fractions, scenario):
    y = frame["label_main"].to_numpy(dtype=int)
    ids = frame["order_id"].to_numpy(dtype=str)
    metrics, top, reliability = [], [], []
    for model in models:
        raw = frame[f"{model}_raw"].to_numpy()
        calibrated = frame[f"{model}_calibrated"].to_numpy()
        threshold = thresholds[model]["threshold"]
        predicted = calibrated >= threshold
        tn, fp, fn, tp = confusion_matrix(y, predicted, labels=[0, 1]).ravel()
        fitted = compute_metrics(y, calibrated, threshold)
        metrics.append({
            "scenario": scenario, "model": model, "n_labeled": len(y), "n_positive": int(y.sum()),
            "prevalence": fitted["prevalence"], "ap_raw": float(average_precision_score(y, raw)),
            "ap_calibrated": fitted["ap_low"], "roc_auc": fitted["roc_auc"],
            "brier_raw": float(np.mean((raw - y)**2)), "brier_calibrated": fitted["brier"],
            "log_loss_raw": float(log_loss(y, raw)), "log_loss_calibrated": float(log_loss(y, calibrated)),
            "threshold": threshold, "precision_low": fitted["precision_low"], "recall_low": fitted["recall_low"],
            "f1_low": fitted["f1_low"], "macro_f1": fitted["macro_f1"], "balanced_accuracy": fitted["balanced_accuracy"],
            "true_positive": int(tp), "false_positive": int(fp), "false_negative": int(fn), "true_negative": int(tn),
        })
        rank = np.lexsort((ids, -calibrated))
        for fraction in fractions:
            k = math.ceil(fraction * len(y))
            found = int(y[rank[:k]].sum())
            top.append({"scenario": scenario, "model": model, "top_fraction": fraction, "k": k,
                        "n_labeled": len(y), "n_positive_in_top_k": found,
                        "precision_at_k": found / k, "recall_at_k": found / int(y.sum())})
        for kind, scores in (("raw", raw), ("calibrated", calibrated)):
            labels = np.minimum((scores * 10).astype(int), 9)
            for bin_number in range(10):
                mask = labels == bin_number
                reliability.append({"scenario": scenario, "model": model, "score_kind": kind,
                                    "bin_lower": bin_number / 10, "bin_upper": (bin_number + 1) / 10,
                                    "n_orders": int(mask.sum()),
                                    "mean_score": float(scores[mask].mean()) if mask.any() else None,
                                    "observed_positive_rate": float(y[mask].mean()) if mask.any() else None})
    return tuple(pd.DataFrame(rows) for rows in (metrics, top, reliability))
