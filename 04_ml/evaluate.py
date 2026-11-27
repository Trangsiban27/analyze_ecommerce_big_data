"""Canonical evaluation metrics, threshold tuning, bootstrap CI, and McNemar's test."""

from __future__ import annotations

import math
from typing import Any, Callable, Sequence

import numpy as np
from scipy import stats
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


def _validate_binary_inputs(
    y_true: Sequence[int | float] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray | None]:
    yt = np.asarray(y_true, dtype=np.int64)
    if yt.ndim != 1 or yt.size == 0:
        raise ValueError("y_true must be a non-empty 1D array.")
    unique_vals = set(np.unique(yt).tolist())
    if not unique_vals.issubset({0, 1}):
        raise ValueError(
            f"y_true must contain only binary {{0, 1}}, got {sorted(unique_vals)}."
        )

    if y_prob is None:
        return yt, None
    yp = np.asarray(y_prob, dtype=np.float64)
    if yp.shape != yt.shape:
        raise ValueError(f"Shape mismatch: y_true {yt.shape} vs y_prob {yp.shape}.")
    if np.isnan(yp).any() or np.isinf(yp).any():
        raise ValueError("y_prob must not contain NaN or Inf values.")
    return yt, yp


def compute_metrics(
    y_true: Sequence[int | float] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    threshold: float = 0.5,
) -> dict[str, float | int]:
    """Compute the canonical binary classification metric suite using scikit-learn."""
    yt, yp = _validate_binary_inputs(y_true, y_prob)
    assert yp is not None
    y_pred = (yp >= float(threshold)).astype(np.int64)

    has_both_classes = len(np.unique(yt)) == 2
    ap_low = float(average_precision_score(yt, yp)) if has_both_classes else float(np.mean(yt))
    roc_auc = float(roc_auc_score(yt, yp)) if has_both_classes else float("nan")

    return {
        "ap_low": ap_low,
        "f1_low": float(f1_score(yt, y_pred, pos_label=1, zero_division=0)),
        "precision_low": float(precision_score(yt, y_pred, pos_label=1, zero_division=0)),
        "recall_low": float(recall_score(yt, y_pred, pos_label=1, zero_division=0)),
        "roc_auc": roc_auc,
        "balanced_accuracy": float(balanced_accuracy_score(yt, y_pred)),
        "macro_f1": float(f1_score(yt, y_pred, average="macro", zero_division=0)),
        "brier": float(brier_score_loss(yt, yp)),
        "prevalence": float(np.mean(yt)),
        "n_test": int(yt.size),
    }


def select_best_threshold(
    y_val: Sequence[int | float] | np.ndarray,
    y_prob_val: Sequence[float] | np.ndarray,
    metric: str = "f1_low",
    thresholds: Sequence[float] | np.ndarray | None = None,
) -> dict[str, Any]:
    """Select the decision threshold maximizing `metric` on the validation set."""
    yt, yp = _validate_binary_inputs(y_val, y_prob_val)
    assert yp is not None
    supported = {"f1_low", "macro_f1", "balanced_accuracy"}
    if metric not in supported:
        raise ValueError(
            f"Unsupported threshold metric {metric!r}; choose from {sorted(supported)}."
        )

    grid = (
        np.asarray(thresholds, dtype=np.float64)
        if thresholds is not None
        else np.round(np.linspace(0.05, 0.95, 181), 6)
    )
    if grid.size == 0:
        raise ValueError("thresholds grid must be non-empty.")

    best_threshold = float(grid[0])
    best_score = -float("inf")
    best_metrics: dict[str, float | int] = {}

    for t in grid:
        cand = compute_metrics(yt, yp, threshold=float(t))
        score = float(cand[metric])
        # Break exact ties toward threshold closer to 0.5 for stability.
        if score > best_score or (
            math.isclose(score, best_score, rel_tol=0.0, abs_tol=1e-12)
            and abs(float(t) - 0.5) < abs(best_threshold - 0.5)
        ):
            best_score = score
            best_threshold = float(t)
            best_metrics = cand

    return {
        "threshold": best_threshold,
        "metric": metric,
        "score": float(best_score),
        "metrics": best_metrics,
    }


def _evaluate_named_metric(
    yt: np.ndarray,
    yp: np.ndarray,
    metric: str,
    threshold: float,
) -> float:
    if metric == "ap_low":
        return float(average_precision_score(yt, yp))
    if metric == "roc_auc":
        return float(roc_auc_score(yt, yp))
    if metric == "brier":
        return float(brier_score_loss(yt, yp))
    if metric == "f1_low":
        return float(f1_score(yt, (yp >= threshold).astype(np.int64), pos_label=1, zero_division=0))
    if metric == "macro_f1":
        return float(f1_score(yt, (yp >= threshold).astype(np.int64), average="macro", zero_division=0))
    if metric == "balanced_accuracy":
        return float(balanced_accuracy_score(yt, (yp >= threshold).astype(np.int64)))
    raise ValueError(f"Unsupported bootstrap metric {metric!r}.")


def bootstrap_diff_ci(
    y_true: Sequence[int | float] | np.ndarray,
    y_prob_a: Sequence[float] | np.ndarray,
    y_prob_b: Sequence[float] | np.ndarray,
    metric: str = "ap_low",
    n_bootstrap: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
    threshold_a: float = 0.5,
    threshold_b: float = 0.5,
    metric_fn: Callable[[np.ndarray, np.ndarray], float] | None = None,
) -> dict[str, Any]:
    """Paired bootstrap confidence interval for `metric(model_b) - metric(model_a)`."""
    if n_bootstrap < 1:
        raise ValueError(f"n_bootstrap must be >= 1, got {n_bootstrap}.")
    if not (0.0 < confidence < 1.0):
        raise ValueError(f"confidence must be in (0, 1), got {confidence}.")

    yt, yp_a = _validate_binary_inputs(y_true, y_prob_a)
    _, yp_b = _validate_binary_inputs(y_true, y_prob_b)
    assert yp_a is not None and yp_b is not None

    if metric_fn is not None:
        obs_a = float(metric_fn(yt, yp_a))
        obs_b = float(metric_fn(yt, yp_b))
    else:
        obs_a = _evaluate_named_metric(yt, yp_a, metric, threshold_a)
        obs_b = _evaluate_named_metric(yt, yp_b, metric, threshold_b)
    obs_diff = obs_b - obs_a

    rng = np.random.default_rng(seed)
    n = yt.size
    diffs = np.empty(n_bootstrap, dtype=np.float64)

    for b in range(n_bootstrap):
        for _ in range(20):
            idx = rng.integers(0, n, size=n)
            yb = yt[idx]
            if len(np.unique(yb)) == 2:
                break
        else:
            idx = np.arange(n)
            yb = yt

        if metric_fn is not None:
            val_a = float(metric_fn(yb, yp_a[idx]))
            val_b = float(metric_fn(yb, yp_b[idx]))
        else:
            val_a = _evaluate_named_metric(yb, yp_a[idx], metric, threshold_a)
            val_b = _evaluate_named_metric(yb, yp_b[idx], metric, threshold_b)
        diffs[b] = val_b - val_a

    alpha = 1.0 - confidence
    ci_lower = float(np.percentile(diffs, 100.0 * alpha / 2.0))
    ci_upper = float(np.percentile(diffs, 100.0 * (1.0 - alpha / 2.0)))
    p_le = float(np.mean(diffs <= 0.0))
    p_ge = float(np.mean(diffs >= 0.0))
    p_value = float(min(1.0, 2.0 * min(p_le, p_ge)))

    return {
        "metric": metric if metric_fn is None else "custom",
        "metric_a": obs_a,
        "metric_b": obs_b,
        "diff": float(obs_diff),
        "ci_lower": ci_lower,
        "ci_upper": ci_upper,
        "std_error": float(np.std(diffs, ddof=1)) if n_bootstrap > 1 else 0.0,
        "p_value": p_value,
        "n_bootstrap": int(n_bootstrap),
        "confidence": float(confidence),
        "n_test": int(n),
    }


def mcnemar_test(
    y_true: Sequence[int | float] | np.ndarray,
    y_pred_a: Sequence[int | float] | np.ndarray,
    y_pred_b: Sequence[int | float] | np.ndarray,
    exact: bool | None = None,
    correction: bool = True,
) -> dict[str, Any]:
    """Run paired McNemar's test comparing binary predictions of two models."""
    yt, _ = _validate_binary_inputs(y_true, None)
    pa, _ = _validate_binary_inputs(y_pred_a, None)
    pb, _ = _validate_binary_inputs(y_pred_b, None)
    if pa.shape != yt.shape or pb.shape != yt.shape:
        raise ValueError("y_true, y_pred_a, and y_pred_b must have identical shapes.")

    correct_a = pa == yt
    correct_b = pb == yt
    n11 = int(np.sum(correct_a & correct_b))
    n10 = int(np.sum(correct_a & ~correct_b))
    n01 = int(np.sum(~correct_a & correct_b))
    n00 = int(np.sum(~correct_a & ~correct_b))
    discordant = n10 + n01

    if discordant == 0:
        return {
            "statistic": 0.0,
            "p_value": 1.0,
            "method": "exact_binomial" if exact else ("chi2_yates" if correction else "chi2"),
            "n11": n11,
            "n10": n10,
            "n01": n01,
            "n00": n00,
            "discordant": 0,
        }

    use_exact = (discordant < 25) if exact is None else bool(exact)
    if use_exact:
        res = stats.binomtest(min(n10, n01), n=discordant, p=0.5, alternative="two-sided")
        return {
            "statistic": float(min(n10, n01)),
            "p_value": float(res.pvalue),
            "method": "exact_binomial",
            "n11": n11,
            "n10": n10,
            "n01": n01,
            "n00": n00,
            "discordant": discordant,
        }

    diff = abs(n10 - n01)
    if correction:
        num = max(0.0, float(diff - 1)) ** 2
        method = "chi2_yates"
    else:
        num = float(diff) ** 2
        method = "chi2"
    stat = num / float(discordant)
    p_val = float(stats.chi2.sf(stat, df=1))
    return {
        "statistic": float(stat),
        "p_value": p_val,
        "method": method,
        "n11": n11,
        "n10": n10,
        "n01": n01,
        "n00": n00,
        "discordant": discordant,
    }
