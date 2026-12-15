"""SHAP TreeExplainer grouping and formatting helpers for single-order explanations."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

FEATURE_LABELS_VI: dict[str, str] = {
    "item_count": "Số mặt hàng",
    "seller_count": "Số người bán",
    "total_price": "Tổng tiền hàng (BRL)",
    "total_freight": "Tổng phí vận chuyển (BRL)",
    "freight_ratio": "Tỷ lệ phí ship / giá hàng",
    "max_distance_km": "Khoảng cách vận chuyển (km)",
    "est_days": "Số ngày giao dự kiến",
    "same_state_flag": "Giao cùng bang",
    "max_installments": "Số kỳ trả góp tối đa",
    "customer_state": "Bang người mua",
    "customer_zip_prefix": "Mã bưu chính người mua (đã gom nhóm)",
    "most_expensive_item_category": "Danh mục sản phẩm chính",
    "main_payment_method": "Phương thức thanh toán chính",
    "delivery_days": "Số ngày giao thực tế",
    "delay_days": "Số ngày trễ hạn",
    "is_late": "Cờ giao trễ",
}


def extract_binary_shap_vector(explainer: Any, X_row: np.ndarray) -> tuple[float, np.ndarray]:
    """Extract scalar base_value and 1D SHAP vector for the positive class (`y=1`)."""
    raw_shap = explainer.shap_values(X_row)
    if isinstance(raw_shap, list):
        vec = np.asarray(raw_shap[1], dtype=np.float64).reshape(-1)
        ev = explainer.expected_value
        base = float(ev[1]) if isinstance(ev, (list, tuple, np.ndarray)) and len(ev) > 1 else float(np.asarray(ev).reshape(-1)[0])
        return base, vec

    arr = np.asarray(raw_shap, dtype=np.float64)
    if arr.ndim == 3 and arr.shape[-1] == 2:
        vec = arr[0, :, 1].reshape(-1)
        ev = np.asarray(explainer.expected_value, dtype=np.float64).reshape(-1)
        base = float(ev[1]) if ev.size > 1 else float(ev[0])
        return base, vec

    vec = arr.reshape(-1)
    ev = np.asarray(explainer.expected_value, dtype=np.float64).reshape(-1)
    base = float(ev[0])
    return base, vec


def _resolve_display_value(
    logical_feature: str,
    raw_record: Mapping[str, Any],
    transformed_dict: Mapping[str, float],
) -> Any:
    if logical_feature == "most_expensive_item_category":
        val = raw_record.get("most_expensive_item_category") or raw_record.get("category")
        return val if val not in (None, "") else "other"
    if logical_feature in {"customer_state", "main_payment_method"}:
        val = raw_record.get(logical_feature)
        return val if val not in (None, "") else "other"
    if logical_feature in transformed_dict:
        return round(float(transformed_dict[logical_feature]), 4)
    return raw_record.get(logical_feature)


def group_shap_contributions(
    feature_names: Sequence[str],
    shap_vector: Sequence[float] | np.ndarray,
    categorical_features: Sequence[str],
    raw_record: Mapping[str, Any],
    transformed_dict: Mapping[str, float],
) -> list[dict[str, Any]]:
    """Sum one-hot SHAP values back to original logical features and sort by `|shap|`."""
    vec = np.asarray(shap_vector, dtype=np.float64).reshape(-1)
    if vec.size != len(feature_names):
        raise ValueError(
            f"SHAP length mismatch: got {vec.size}, expected {len(feature_names)}."
        )

    cat_prefixes = tuple(categorical_features)
    grouped: dict[str, float] = {}
    for idx, feat_name in enumerate(feature_names):
        matched_cat = next((c for c in cat_prefixes if feat_name.startswith(f"{c}__")), None)
        logical = matched_cat if matched_cat is not None else feat_name
        grouped[logical] = grouped.get(logical, 0.0) + float(vec[idx])

    items: list[dict[str, Any]] = []
    for logical, phi in grouped.items():
        items.append(
            {
                "feature": logical,
                "label": FEATURE_LABELS_VI.get(logical, logical),
                "display_value": _resolve_display_value(logical, raw_record, transformed_dict),
                "shap_value": round(float(phi), 6),
                "abs_shap": round(abs(float(phi)), 6),
                "direction": "increase_risk" if phi >= 0.0 else "decrease_risk",
            }
        )

    items.sort(key=lambda row: row["abs_shap"], reverse=True)
    return items
