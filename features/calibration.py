"""Platt scaling (1D logistic regression on log-odds) probability calibration helpers."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np


def _clip_prob(prob: float, eps: float = 1e-6) -> float:
    return min(max(float(prob), eps), 1.0 - eps)


def apply_platt_scalar(
    prob: float,
    calibration: Mapping[str, Any] | None,
) -> float:
    """Apply saved Platt scaling parameters to one probability in `[0, 1]`."""
    p = min(max(float(prob), 0.0), 1.0)
    if not calibration or calibration.get("method") != "platt":
        return p
    coef = calibration.get("coef")
    intercept = calibration.get("intercept")
    if coef is None or intercept is None:
        return p
    coef_f = float(coef)
    intercept_f = float(intercept)
    if not (math.isfinite(coef_f) and math.isfinite(intercept_f)) or coef_f <= 0.0:
        return p
    eps = float(calibration.get("eps", 1e-6))
    p_c = _clip_prob(p, eps=eps)
    logit_p = math.log(p_c / (1.0 - p_c))
    z = coef_f * logit_p + intercept_f
    z = min(max(z, -60.0), 60.0)
    if z >= 0.0:
        out = 1.0 / (1.0 + math.exp(-z))
    else:
        ez = math.exp(z)
        out = ez / (1.0 + ez)
    return min(max(out, 0.0), 1.0)


def apply_platt_array(
    probs: Sequence[float] | np.ndarray,
    calibration: Mapping[str, Any] | None,
) -> np.ndarray:
    """Apply saved Platt scaling parameters vectorized to probabilities in `[0, 1]`."""
    arr = np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)
    if arr.size == 0 or not calibration or calibration.get("method") != "platt":
        return arr
    coef = calibration.get("coef")
    intercept = calibration.get("intercept")
    if coef is None or intercept is None:
        return arr
    coef_f = float(coef)
    intercept_f = float(intercept)
    if not (math.isfinite(coef_f) and math.isfinite(intercept_f)) or coef_f <= 0.0:
        return arr
    eps = float(calibration.get("eps", 1e-6))
    clipped = np.clip(arr, eps, 1.0 - eps)
    logits = np.log(clipped / (1.0 - clipped))
    z = np.clip(coef_f * logits + intercept_f, -60.0, 60.0)
    out = np.where(z >= 0.0, 1.0 / (1.0 + np.exp(-z)), np.exp(z) / (1.0 + np.exp(z)))
    return np.clip(out.astype(np.float64), 0.0, 1.0)


def fit_platt_calibration(
    y_val: Sequence[int] | np.ndarray,
    p_val: Sequence[float] | np.ndarray,
    *,
    raw_threshold: float = 0.5,
    eps: float = 1e-6,
) -> dict[str, Any] | None:
    """Fit 1D Platt scaling strictly on validation logits (zero test leakage)."""
    yt = np.asarray(y_val, dtype=np.int64)
    yp = np.clip(np.asarray(p_val, dtype=np.float64), eps, 1.0 - eps)
    if yt.size == 0 or np.unique(yt).size < 2:
        return None
    from sklearn.linear_model import LogisticRegression

    val_logits = np.log(yp / (1.0 - yp)).reshape(-1, 1)
    lr = LogisticRegression(C=1e6, max_iter=500, solver="lbfgs")
    lr.fit(val_logits, yt)
    coef = float(lr.coef_[0][0])
    intercept = float(lr.intercept_[0])
    if not (math.isfinite(coef) and math.isfinite(intercept)) or coef <= 0.0:
        return None
    params: dict[str, Any] = {
        "method": "platt",
        "fitted_on": "val",
        "coef": coef,
        "intercept": intercept,
        "eps": float(eps),
        "raw_threshold": round(float(raw_threshold), 6),
    }
    params["calibrated_threshold"] = round(apply_platt_scalar(float(raw_threshold), params), 6)
    return params
