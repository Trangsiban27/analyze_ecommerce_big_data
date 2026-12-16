"""Measure A_core vs snapshot-assumption A_extended on the V6 temporal cohorts."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, roc_auc_score

from audit_v6 import DELIVERY, ORDERS, PURCHASE, REVIEWS, development_data, parse_columns
from preflight_v6 import DEVELOPMENT_SPLITS, write_json
from run_v6_development import fit_preprocess
from v6_core_data import CORE_FEATURES, CUSTOMERS, ITEMS, PRODUCTS, SELLERS, audit_core_data, require_unique
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import hash_ids, sha_file
from v6_retrospective_metrics import confidence_intervals

from features.calibration import apply_platt_array, fit_platt_calibration
from features.transform import FeatureTransformer


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e14-retrospective-h60-v1"
ETA = "est_days"
EXT_NUMERIC = ("product_weight_g", "product_volume_cm3", "product_photos_qty", "max_distance_km", "same_state_flag")
EXT_CATEGORICAL = ("most_expensive_item_category", "seller_state", "seller_zip_prefix")
EXTENDED_FEATURES = (*EXT_NUMERIC, *EXT_CATEGORICAL)
VARIANTS = {
    "a_core": ("core", False),
    "a_core_plus_eta": ("core", True),
    "a_extended": ("extended", False),
    "a_extended_plus_eta": ("extended", True),
}
BRAZIL_BOUNDS = {"latitude": (-33.75, 5.27), "longitude": (-73.99, -32.39)}
EARTH_RADIUS_KM = 6371.0088
CATEGORY_OVERRIDES = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": "kitchen_portables_and_food_preparers",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_zip(values: pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    return text.where(text.str.fullmatch(r"[0-9]{1,5}")).str.zfill(5)


def normalize_text(value, *, uppercase: bool = False) -> str | None:
    if pd.isna(value):
        return None
    text = " ".join(str(value).strip().split())
    if not text:
        return None
    return text.upper() if uppercase else text


def haversine_km(lat1, lng1, lat2, lng2) -> np.ndarray:
    lat1 = np.radians(np.asarray(lat1, dtype=float))
    lat2 = np.radians(np.asarray(lat2, dtype=float))
    delta_lat = lat2 - lat1
    delta_lng = np.radians(np.asarray(lng2, dtype=float) - np.asarray(lng1, dtype=float))
    hav = np.sin(delta_lat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(delta_lng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(hav, 0, 1)))


def zip_coordinate_sensitivity(source: Path) -> tuple[dict, pd.DataFrame, dict[str, tuple[float, float]]]:
    geo = pd.read_csv(source / "olist_geolocation_dataset.csv", dtype="string")
    geo["zip_prefix"] = normalize_zip(geo["geolocation_zip_code_prefix"])
    geo["latitude"] = pd.to_numeric(geo["geolocation_lat"], errors="coerce")
    geo["longitude"] = pd.to_numeric(geo["geolocation_lng"], errors="coerce")
    valid = (geo["zip_prefix"].notna() & geo["latitude"].between(*BRAZIL_BOUNDS["latitude"])
             & geo["longitude"].between(*BRAZIL_BOUNDS["longitude"]))
    bounded = geo.loc[valid].copy()
    exact_keys = ["zip_prefix", "latitude", "longitude", "geolocation_city", "geolocation_state"]
    dedup = bounded.drop_duplicates(exact_keys, keep="first")

    def median_points(frame: pd.DataFrame, suffix: str) -> pd.DataFrame:
        return frame.groupby("zip_prefix", as_index=False).agg(
            **{f"latitude_{suffix}": ("latitude", "median"), f"longitude_{suffix}": ("longitude", "median"),
               f"n_{suffix}": ("latitude", "size")},
        )

    raw = median_points(bounded, "raw")
    clean = median_points(dedup, "dedup")
    comparison = raw.merge(clean, on="zip_prefix", how="outer", validate="one_to_one")
    both = comparison["latitude_raw"].notna() & comparison["latitude_dedup"].notna()
    comparison["median_shift_km"] = np.nan
    comparison.loc[both, "median_shift_km"] = haversine_km(
        comparison.loc[both, "latitude_raw"], comparison.loc[both, "longitude_raw"],
        comparison.loc[both, "latitude_dedup"], comparison.loc[both, "longitude_dedup"],
    )
    shifts = comparison["median_shift_km"].dropna()
    summary = {
        "source_rows": len(geo), "rows_with_missing_or_invalid_zip_or_coordinates": int((~valid).sum()),
        "valid_in_bounds_rows": len(bounded), "exact_duplicate_rows_removed_for_sensitivity": len(bounded) - len(dedup),
        "raw_median_zip_count": len(raw), "dedup_median_zip_count": len(clean),
        "zip_count_with_both_estimators": int(both.sum()), "zip_count_with_shift_over_0_1km": int(shifts.gt(0.1).sum()),
        "median_centroid_shift_km": float(shifts.median()) if len(shifts) else None,
        "p95_centroid_shift_km": float(shifts.quantile(0.95)) if len(shifts) else None,
        "primary_feature_estimator": "coordinate-wise median of all in-bounds raw ZIP rows; repeated source rows retained",
    }
    raw_map = dict(zip(raw["zip_prefix"], zip(raw["latitude_raw"], raw["longitude_raw"]), strict=True))
    return summary, comparison, raw_map


def build_extended_features(source: Path, order_ids: set[str], core: pd.DataFrame) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    orders = pd.read_csv(source / ORDERS,
                         usecols=["order_id", "customer_id", PURCHASE, "order_estimated_delivery_date"],
                         dtype={"order_id": "string", "customer_id": "string"})
    orders = orders.loc[orders["order_id"].isin(order_ids)].copy()
    parse_columns(orders, [PURCHASE, "order_estimated_delivery_date"])
    require_unique(orders, ["order_id"], ORDERS)

    customers = pd.read_csv(source / CUSTOMERS,
                            usecols=["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_state"],
                            dtype="string")
    require_unique(customers, ["customer_id"], CUSTOMERS)
    customers["customer_zip_prefix"] = normalize_zip(customers["customer_zip_code_prefix"])
    customers["customer_state"] = customers["customer_state"].map(lambda value: normalize_text(value, uppercase=True))
    order_meta = orders.merge(customers[["customer_id", "customer_unique_id", "customer_zip_prefix", "customer_state"]],
                              on="customer_id", how="left", validate="many_to_one")
    eta = (order_meta["order_estimated_delivery_date"] - order_meta[PURCHASE]).dt.total_seconds() / 86400
    order_meta[ETA] = eta.where(eta.gt(0))

    items = pd.read_csv(source / ITEMS,
                        usecols=["order_id", "order_item_id", "product_id", "seller_id", "price"],
                        dtype={"order_id": "string", "product_id": "string", "seller_id": "string"})
    items = items.loc[items["order_id"].isin(order_ids)].copy()
    require_unique(items, ["order_id", "order_item_id"], ITEMS)
    items["price"] = pd.to_numeric(items["price"], errors="coerce")
    items["order_item_id"] = pd.to_numeric(items["order_item_id"], errors="coerce")

    products = pd.read_csv(source / PRODUCTS, dtype="string")
    require_unique(products, ["product_id"], PRODUCTS)
    translations = pd.read_csv(source / "product_category_name_translation.csv", dtype="string")
    category_map = dict(zip(translations["product_category_name"], translations["product_category_name_english"]))
    product_columns = ["product_id", "product_category_name", "product_weight_g", "product_length_cm",
                       "product_height_cm", "product_width_cm", "product_photos_qty"]
    products = products[product_columns].copy()
    products["product_weight_g"] = pd.to_numeric(products["product_weight_g"], errors="coerce")
    products["product_photos_qty"] = pd.to_numeric(products["product_photos_qty"], errors="coerce")
    dims = ["product_length_cm", "product_height_cm", "product_width_cm"]
    for name in dims:
        products[name] = pd.to_numeric(products[name], errors="coerce")
    dimensions_valid = products[dims].notna().all(axis=1) & products[dims].gt(0).all(axis=1)
    products["product_volume_cm3"] = (products[dims[0]] * products[dims[1]] * products[dims[2]]).where(dimensions_valid)
    products["most_expensive_item_category"] = products["product_category_name"].map(category_map)
    for raw, english in CATEGORY_OVERRIDES.items():
        products.loc[products["product_category_name"].eq(raw), "most_expensive_item_category"] = english
    products["most_expensive_item_category"] = products["most_expensive_item_category"].map(normalize_text)

    sellers = pd.read_csv(source / SELLERS,
                          usecols=["seller_id", "seller_zip_code_prefix", "seller_state"], dtype="string")
    require_unique(sellers, ["seller_id"], SELLERS)
    sellers["seller_zip_prefix"] = normalize_zip(sellers["seller_zip_code_prefix"])
    sellers["seller_state"] = sellers["seller_state"].map(lambda value: normalize_text(value, uppercase=True))

    geo_summary, geo_sensitivity, zip_points = zip_coordinate_sensitivity(source)
    geo = pd.DataFrame([{"zip_prefix": key, "latitude": point[0], "longitude": point[1]}
                        for key, point in zip_points.items()])
    order_for_join = order_meta[["order_id", "customer_unique_id", "customer_zip_prefix", "customer_state"]]
    joined = (items.merge(order_for_join, on="order_id", how="left", validate="many_to_one")
              .merge(products[["product_id", "most_expensive_item_category", "product_weight_g",
                               "product_volume_cm3", "product_photos_qty"]],
                     on="product_id", how="left", validate="many_to_one")
              .merge(sellers[["seller_id", "seller_zip_prefix", "seller_state"]],
                     on="seller_id", how="left", validate="many_to_one"))
    customer_geo = geo.rename(columns={"zip_prefix": "customer_zip_prefix", "latitude": "buyer_latitude",
                                       "longitude": "buyer_longitude"})
    seller_geo = geo.rename(columns={"zip_prefix": "seller_zip_prefix", "latitude": "seller_latitude",
                                     "longitude": "seller_longitude"})
    joined = joined.merge(customer_geo, on="customer_zip_prefix", how="left", validate="many_to_one")
    joined = joined.merge(seller_geo, on="seller_zip_prefix", how="left", validate="many_to_one")
    coords_valid = (joined["buyer_latitude"].notna() & joined["buyer_longitude"].notna()
                    & joined["seller_latitude"].notna() & joined["seller_longitude"].notna())
    joined["distance_km"] = np.nan
    joined.loc[coords_valid, "distance_km"] = haversine_km(
        joined.loc[coords_valid, "buyer_latitude"], joined.loc[coords_valid, "buyer_longitude"],
        joined.loc[coords_valid, "seller_latitude"], joined.loc[coords_valid, "seller_longitude"],
    )
    state_valid = joined["customer_state"].notna() & joined["seller_state"].notna()
    joined["same_state_item"] = np.nan
    joined.loc[state_valid, "same_state_item"] = joined.loc[state_valid, "customer_state"].eq(
        joined.loc[state_valid, "seller_state"],
    ).astype("int8")
    joined["_price_sort"] = joined["price"].fillna(-np.inf)
    top = (joined.sort_values(["order_id", "_price_sort", "order_item_id"],
                              ascending=[True, False, True], kind="mergesort")
           .drop_duplicates("order_id", keep="first"))
    top = top[["order_id", *EXT_CATEGORICAL[:1], "product_weight_g", "product_volume_cm3", "product_photos_qty",
               "seller_state", "seller_zip_prefix"]]
    item_agg = joined.groupby("order_id").agg(
        max_distance_km=("distance_km", "max"),
        same_state_flag=("same_state_item", lambda values: values.min() if values.notna().all() else np.nan),
    ).reset_index()
    ext = order_meta[["order_id", "customer_unique_id", ETA]].merge(item_agg, on="order_id", how="left", validate="one_to_one")
    ext = ext.merge(top, on="order_id", how="left", validate="one_to_one")
    ext = core[["order_id", *CORE_FEATURES]].merge(ext, on="order_id", how="left", validate="one_to_one")
    if ext["order_id"].duplicated().any() or len(ext) != len(order_ids):
        raise ValueError("Extended feature JOIN changed one-row-per-order cardinality.")
    audit = {
        "n_orders": len(ext), "n_item_rows": len(items),
        "n_items_without_product_match": int((~items["product_id"].isin(products["product_id"])).sum()),
        "n_items_without_seller_match": int((~items["seller_id"].isin(sellers["seller_id"])).sum()),
        "n_orders_without_items": int((~ext["order_id"].isin(set(items["order_id"]))).sum()),
        "feature_missing_counts": {name: int(ext[name].isna().sum()) for name in [ETA, *EXTENDED_FEATURES]},
        "catalog_location_policy": "static_snapshot_assumption; no catalog/seller/geolocation event-time history",
        "geo_aggregation": geo_summary,
    }
    return ext.sort_values("order_id", ignore_index=True), audit, geo_sensitivity


def category_key(value, name: str) -> str:
    value = normalize_text(value, uppercase=name.endswith("state"))
    return "__MISSING__" if value is None else value


def fit_extended_encoder(train: pd.DataFrame) -> dict:
    numeric_medians = {}
    for name in EXT_NUMERIC:
        values = pd.to_numeric(train[name], errors="coerce")
        median = values.median()
        numeric_medians[name] = float(median) if pd.notna(median) else 0.0
    cat_vocabularies = {}
    minimum_by_feature = {"most_expensive_item_category": 25, "seller_state": 1, "seller_zip_prefix": 25}
    for name in EXT_CATEGORICAL:
        values = train[name].map(lambda value: category_key(value, name))
        counts = values.loc[values.ne("__MISSING__")].value_counts()
        minimum = minimum_by_feature[name]
        known = sorted(counts.loc[counts.ge(minimum)].index.astype(str).tolist())
        cat_vocabularies[name] = [*known, "__OTHER__", "__MISSING__"]
    return {"numeric_medians": numeric_medians, "categorical_vocabularies": cat_vocabularies,
            "categorical_min_frequency": minimum_by_feature, "fit_on": "temporal train only"}


def build_variant_matrices(frames: dict[str, pd.DataFrame], core_transformer: FeatureTransformer,
                           eta_median: float, ext_encoder: dict) -> tuple[dict[str, dict[str, np.ndarray]], dict[str, list[str]]]:
    core = {split: core_transformer.transform_batch(frame[list(CORE_FEATURES)].to_dict("records"))
            for split, frame in frames.items()}
    core_names = list(core_transformer.feature_names)
    matrices, names_by_variant = {}, {}
    for variant, (tier, include_eta) in VARIANTS.items():
        all_matrices = {}
        feature_names = list(core_names)
        if include_eta:
            feature_names.extend([ETA, f"{ETA}__missing"])
        if tier == "extended":
            feature_names.extend([*EXT_NUMERIC, *(f"{name}__missing" for name in EXT_NUMERIC)])
            feature_names.extend(
                f"{column}__{token}"
                for column, vocab in ext_encoder["categorical_vocabularies"].items()
                for token in vocab
            )
        for split, frame in frames.items():
            parts = [core[split]]
            if include_eta:
                eta_values = pd.to_numeric(frame[ETA], errors="coerce")
                eta_missing = eta_values.isna().to_numpy(dtype=float).reshape(-1, 1)
                eta_imputed = eta_values.fillna(eta_median).to_numpy(dtype=float).reshape(-1, 1)
                parts.extend([eta_imputed, eta_missing])
            if tier == "extended":
                numeric_parts = []
                for name in EXT_NUMERIC:
                    values = pd.to_numeric(frame[name], errors="coerce")
                    numeric_parts.append(values.fillna(ext_encoder["numeric_medians"][name]).to_numpy(dtype=float).reshape(-1, 1))
                numeric_missing = [pd.to_numeric(frame[name], errors="coerce").isna().to_numpy(dtype=float).reshape(-1, 1)
                                   for name in EXT_NUMERIC]
                parts.extend(numeric_parts)
                parts.extend(numeric_missing)
                for name in EXT_CATEGORICAL:
                    vocab = ext_encoder["categorical_vocabularies"][name]
                    known = set(vocab) - {"__OTHER__", "__MISSING__"}
                    values = frame[name].map(lambda value: category_key(value, name))
                    resolved = values.map(lambda value: value if value == "__MISSING__" or value in known else "__OTHER__")
                    parts.append(np.column_stack([(resolved == token).to_numpy(dtype=float) for token in vocab]))
            all_matrices[split] = np.column_stack(parts).astype(np.float64)
        if any(matrix.shape[1] != len(feature_names) for matrix in all_matrices.values()):
            raise ValueError(f"Feature vector/schema mismatch for {variant}.")
        matrices[variant], names_by_variant[variant] = all_matrices, feature_names
    return matrices, names_by_variant


def train_variant(variant: str, matrices: dict[str, np.ndarray], frames: dict[str, pd.DataFrame], candidates: list[dict]) -> tuple[dict, list[dict]]:
    y = {split: frame["label_main"].to_numpy(dtype=int) for split, frame in frames.items()}
    feature_names = matrices.pop("feature_names")
    dtrain = xgb.DMatrix(matrices["train"], label=y["train"], feature_names=feature_names, nthread=2)
    dtune = xgb.DMatrix(matrices["val_tune"], label=y["val_tune"], feature_names=feature_names, nthread=2)
    trial_rows, boosters = [], []
    for index, candidate in enumerate(candidates):
        params = dict(candidate["parameters"])
        rounds = int(params.pop("tree_rounds"))
        weight_mode = params.pop("weight_mode")
        booster = xgb.train(params, dtrain, num_boost_round=rounds, verbose_eval=False)
        tune_score = booster.predict(dtune)
        ap = float(average_precision_score(y["val_tune"], tune_score))
        row = {"variant": variant, "candidate_id": index, "tree_rounds": rounds,
               "weight_mode": weight_mode, "parameters": candidate["parameters"], "val_tune_ap": ap}
        trial_rows.append(row)
        boosters.append((ap, index, booster, params, rounds, weight_mode))
    _, selected_index, booster, params, rounds, weight_mode = max(boosters, key=lambda row: row[0])
    raw = {}
    for split, matrix in matrices.items():
        raw[split] = booster.predict(xgb.DMatrix(matrix, label=y[split], feature_names=feature_names, nthread=2))
    calibration = fit_platt_calibration(y["val_calibrate"], raw["val_calibrate"])
    calibrated = {split: apply_platt_array(score, calibration) for split, score in raw.items()}
    selected_trial = trial_rows[selected_index]
    return {"raw": raw, "calibrated": calibrated, "calibration": calibration,
            "selected_parameters": {**params, "tree_rounds": rounds, "weight_mode": weight_mode},
            "selected_val_tune_ap": selected_trial["val_tune_ap"], "selected_candidate_id": selected_index}, trial_rows


def metric_row(variant: str, split: str, frame: pd.DataFrame, raw: np.ndarray, calibrated: np.ndarray) -> dict:
    y = frame["label_main"].to_numpy(dtype=int)
    ids = frame["order_id"].astype(str).to_numpy()
    ranked = np.lexsort((ids, -calibrated))
    k = math.ceil(0.05 * len(y))
    found = int(y[ranked[:k]].sum())
    return {
        "variant": variant, "split": split, "n_orders": len(y), "n_positive": int(y.sum()),
        "n_negative": int(len(y) - y.sum()), "prevalence": float(y.mean()),
        "ap_raw": float(average_precision_score(y, raw)),
        "ap_calibrated": float(average_precision_score(y, calibrated)),
        "roc_auc": float(roc_auc_score(y, calibrated)),
        "recall_at_5pct": found / int(y.sum()), "precision_at_5pct": found / k,
        "top_k": k, "brier_raw": float(np.mean((raw - y) ** 2)),
        "brier_calibrated": float(np.mean((calibrated - y) ** 2)),
    }


def report_text(summary: dict, metrics: pd.DataFrame, intervals: pd.DataFrame,
                coverage: pd.DataFrame, missingness: pd.DataFrame, geo_summary: dict) -> str:
    test = metrics.loc[metrics["split"].eq("test")].set_index("variant")
    comparisons = [
        ("A_extended − A_core", "a_extended_minus_a_core"),
        ("A_core + ETA − A_core", "a_core_plus_eta_minus_a_core"),
        ("A_extended + ETA − A_extended", "a_extended_plus_eta_minus_a_extended"),
        ("A_extended + ETA − A_core + ETA", "a_extended_plus_eta_minus_a_core_plus_eta"),
    ]
    rows = [
        "# E14 V6 · A_core so với A_extended",
        "",
        f"Đánh giá hồi cứu theo H={summary['H_primary_days']} ngày, mốc `{summary['observation_end']}` và cùng test temporal E1. Test `partially_exposed`; giao thức chính thức `draft`. Mọi biến catalog/vị trí trong A_extended là giả định ổn định từ snapshot, không có version history. Chỉ XGBoost được fit; cùng bốn ứng viên, số vòng và seed của tuning budget G1 được dùng cho cả bốn biến thể, chọn AP trên `val_tune`, hiệu chỉnh Platt trên `val_calibrate`.",
        "",
        "## Cohort chung",
        "",
        "| Split | Đơn trong cohort | Đủ H | `S_A` | Dương | Âm |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in coverage.itertuples():
        rows.append(f"| {row.split} | {row.n_all:,} | {row.n_matured:,} | {row.n_labeled_S_A:,} | {row.n_positive:,} | {row.n_negative:,} |")
    rows += [
        "",
        "## Kết quả test",
        "",
        "| Tier | Số chiều | AP | Recall@5% | Precision@5% | Brier sau calibration |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    dimensions = summary["feature_dimensions"]
    labels = {"a_core": "A_core", "a_extended": "A_extended", "a_core_plus_eta": "A_core + ETA", "a_extended_plus_eta": "A_extended + ETA"}
    for variant in VARIANTS:
        row = test.loc[variant]
        rows.append(f"| {labels[variant]} | {dimensions[variant]} | {row.ap_raw:.4f} | {row.recall_at_5pct:.4f} | {row.precision_at_5pct:.4f} | {row.brier_calibrated:.4f} |")
    rows += [
        "",
        "`A_core` khớp score XGBoost E1 theo từng `order_id`; E14 chỉ thay đổi nhóm đặc trưng đã đăng ký. AP dùng score thô (Platt đơn điệu nên ranking giữ nguyên); Brier dùng xác suất đã fit calibration trên `val_calibrate`.",
        "",
        "## Chênh lệch ghép cặp và CI 95%",
        "",
        "Bootstrap theo connected components khách/review, ghép đúng từng đơn test. Các khoảng này mô tả bất định trên test đã từng được dùng trong artifact cũ, không khôi phục tính độc lập.",
        "",
        "| So sánh | Metric | Δ | CI 95% | Cụm |",
        "|---|---|---:|---:|---:|",
    ]
    for title, contrast in comparisons:
        group = intervals.loc[intervals["model_or_contrast"].eq(contrast)]
        for row in group.itertuples():
            rows.append(f"| {title} | {row.metric} | {row.estimate:.4f} | [{row.ci95_lower:.4f}, {row.ci95_upper:.4f}] | {row.n_clusters:,} |")
    rows += [
        "",
        "## Giả định, thiếu dữ liệu và ETA",
        "",
        f"A_extended thêm category và kích thước sản phẩm của item giá cao nhất, seller state/ZIP, `max_distance_km` và `same_state_flag`. Feature list và số chiều nằm trong [feature changes](feature_changes.csv), nguồn/availability trong [feature availability](feature_availability.csv), missing theo split trong [feature missingness](feature_missingness.csv). Không đưa payment, actual delivery, review hoặc ID thuần vào vector.",
        f"Geolocation chính dùng coordinate-wise median trên ZIP từ {geo_summary['valid_in_bounds_rows']:,} dòng tọa độ trong bounds; giữ dòng lặp. Độ nhạy median có/không exact-dedup dịch chuyển median {geo_summary['median_centroid_shift_km']:.4f} km và P95 {geo_summary['p95_centroid_shift_km']:.4f} km trên ZIP ghép được. Chi tiết ở [geolocation sensitivity](geolocation_sensitivity.csv).",
        "ETA được dùng như sensitivity. Từ điển Olist mô tả `order_estimated_delivery_date` là ngày ước tính đã thông báo cho khách tại lúc mua ([từ điển dữ liệu Olist](https://github.com/aduverger/olist/blob/master/data/README.md)); CSV vẫn là snapshot không version hóa, nên E14 không dùng ETA để thay A_core chính. ETA thiếu được median-impute theo train và có cờ missing.",
        "",
        "## Giới hạn",
        "",
        "A_extended là tái dựng giả định catalog/location ổn định; kết quả tăng điểm (nếu có) không chứng minh feature đó đã có tại checkout. Model selection dùng `val_tune`; calibration dùng `val_calibrate`; test chỉ dùng để báo metric/CI. `A_core` parity là check nội bộ trên E1, không phải serving parity. [Manifest](e14_manifest.json) · [Integrity checks](integrity_checks.csv) · [Metric theo split](split_metrics.csv) · [Prediction từng đơn](test_predictions.parquet)",
    ]
    return "\n".join(rows) + "\n"


def run(g0: Path, g1: Path, e1: Path, source: Path, output: Path, bootstrap_replicates: int = 1000) -> None:
    if output.exists():
        raise FileExistsError(f"E14 output already exists: {output}")
    e1_lock = e1 / "evaluation_protocol.json"
    protocol = load_json(e1_lock)
    protocol_sha = sha_file(e1_lock)
    e1_run = load_json(e1 / "results/retrospective_run.json")
    g1_run = load_json(g1 / "development_run.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    if e1_run["evaluation_protocol_sha256"] != protocol_sha or protocol["H_primary_days"] != 60:
        raise ValueError("E14 expects the hash-verified V6 H=60 E1 run.")
    source_lineage = validate_source_lineage(g0_manifest.get("source_lineage"), "G0")
    bundle_metadata = load_json(g1 / "xgb_bundle" / "metadata.json")
    for value, role in (
        (protocol.get("source_lineage"), "E1 protocol"),
        (e1_run.get("source_lineage"), "E1 run record"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (bundle_metadata.get("source_lineage"), "G1 bundle metadata"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if sha_file(g0 / "protocol_manifest.json") != protocol["g0_protocol_sha256"] or \
            g1_protocol["ref_g0_protocol_sha256"] != protocol["g0_protocol_sha256"]:
        raise ValueError("G0/G1/E1 protocol lineage mismatch.")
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
            raise ValueError(f"G1 bundle hash mismatch: {name}.")

    development, _, development_protocol = prepare_development(g0, source)
    if validate_source_lineage(development_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise ValueError("E14 development source lineage differs from E1.")
    if development_protocol["H_primary_days"] != protocol["H_primary_days"]:
        raise ValueError("G0 and E1 horizons differ.")
    e1_membership = pd.read_parquet(e1 / "results/test_membership.parquet")
    test_membership = e1_membership.loc[
        e1_membership["scenario"].eq("primary") & e1_membership["disposition"].eq("S_A"),
        ["order_id", "label_main", "label_sens"],
    ].copy()
    if test_membership["order_id"].duplicated().any() or test_membership["label_main"].isna().any():
        raise ValueError("E1 primary test S_A membership is not a unique, labeled cohort.")
    feature_ids = set(development["order_id"].astype(str)) | set(test_membership["order_id"].astype(str))
    all_orders = pd.read_csv(source / ORDERS, usecols=["order_id"], dtype={"order_id": "string"})
    require_unique(all_orders, ["order_id"], ORDERS)
    core, core_audit = audit_core_data(source, pd.Series(sorted(feature_ids), dtype="string"), all_orders["order_id"])
    extended, extended_audit, geo_sensitivity = build_extended_features(source, feature_ids, core)

    dev_core = development[["order_id", "split", "label_main"]].merge(
        core[["order_id", *CORE_FEATURES]], on="order_id", validate="one_to_one",
    )
    original_core = development.set_index("order_id").loc[dev_core["order_id"], list(CORE_FEATURES)].reset_index(drop=True)
    rebuilt_core = dev_core[list(CORE_FEATURES)].reset_index(drop=True)
    if not original_core.equals(rebuilt_core):
        raise ValueError("Rebuilt A_core differs from the sealed G0 development matrix.")
    dev_frame = dev_core.merge(extended.drop(columns=list(CORE_FEATURES)), on="order_id", validate="one_to_one")

    boundaries = list(map(pd.Timestamp, protocol["boundaries_b0_to_b4"]))
    observation_end = pd.Timestamp(protocol["scenarios"]["primary"])
    test_all, test_label_stats = development_data(source, observation_end, boundaries[3])
    test_all = test_all.loc[test_all[PURCHASE].lt(boundaries[4])].copy()
    test_meta = test_membership.merge(
        test_all[["order_id", "review_id_selected"]], on="order_id", validate="one_to_one",
    )
    test_meta = test_meta.merge(extended[["order_id", "customer_unique_id"]], on="order_id", validate="one_to_one")
    test_frame = test_meta.merge(extended.drop(columns=["customer_unique_id"]), on="order_id", how="left", validate="one_to_one")
    if len(test_frame) != len(test_membership) or test_frame["customer_unique_id"].isna().any():
        raise ValueError("E14 test metadata or extended feature JOIN failed.")
    dev_frame = dev_frame.sort_values(["split", "order_id"], ignore_index=True)
    test_frame = test_frame.sort_values("order_id", ignore_index=True)
    frames = {split: dev_frame.loc[dev_frame["split"].eq(split)].reset_index(drop=True)
              for split in (*DEVELOPMENT_SPLITS,)}
    frames["test"] = test_frame
    labels = {split: frame["label_main"].to_numpy(dtype=int) for split, frame in frames.items()}
    if set(frames["test"]["order_id"]) != set(test_membership["order_id"]):
        raise ValueError("E14 variant input sets differ from E1 test cohort.")

    predictors = list(protocol["feature_columns"])
    preprocess = fit_preprocess(frames["train"], predictors)
    core_transformer = FeatureTransformer(preprocess)
    eta_median = float(pd.to_numeric(frames["train"][ETA], errors="coerce").median())
    if not math.isfinite(eta_median):
        raise ValueError("ETA sensitivity has no finite train median.")
    ext_encoder = fit_extended_encoder(frames["train"])
    matrices, names_by_variant = build_variant_matrices(frames, core_transformer, eta_median, ext_encoder)
    trials = load_json(g1 / "development_trials.json")["candidates"]
    xgb_candidates = [row for row in trials if row["model"] == "xgboost"]
    if not xgb_candidates:
        raise ValueError("G1 has no frozen XGBoost candidate budget.")
    if len(xgb_candidates) != 4:
        raise ValueError(f"Expected four XGBoost candidates from the G1 tuning budget, got {len(xgb_candidates)}.")

    results, tuning_rows = {}, []
    for variant in VARIANTS:
        variant_matrices = {**matrices[variant], "feature_names": names_by_variant[variant]}
        result, rows = train_variant(variant, variant_matrices, frames, xgb_candidates)
        results[variant] = result
        tuning_rows.extend(rows)

    # A_core is the existing E1 configuration; require score parity before interpreting E14 deltas.
    e1_predictions = pd.read_parquet(e1 / "results/test_predictions.parquet")
    e1_xgb = e1_predictions.loc[e1_predictions["scenario"].eq("primary") & e1_predictions["model"].eq("xgboost")]
    e1_xgb = e1_xgb.set_index("order_id").reindex(frames["test"]["order_id"])
    if e1_xgb[["raw_score", "calibrated_score"]].isna().any().any():
        raise ValueError("E1 XGBoost scores do not cover the E14 test cohort.")
    np.testing.assert_allclose(results["a_core"]["raw"]["test"], e1_xgb["raw_score"].to_numpy(), rtol=1e-8, atol=1e-9)
    np.testing.assert_allclose(results["a_core"]["calibrated"]["test"], e1_xgb["calibrated_score"].to_numpy(), rtol=1e-8, atol=1e-9)

    metrics_rows, prediction_rows = [], []
    for variant, result in results.items():
        for split, frame in frames.items():
            metrics_rows.append(metric_row(variant, split, frame, result["raw"][split], result["calibrated"][split]))
            prediction_rows.append(pd.DataFrame({
                "variant": variant, "order_id": frame["order_id"].astype(str).to_numpy(),
                "y_main": frame["label_main"].to_numpy(dtype=int), "raw_score": result["raw"][split],
                "calibrated_score": result["calibrated"][split], "split": split,
            }))
    metrics = pd.DataFrame(metrics_rows)
    predictions = pd.concat(prediction_rows, ignore_index=True)

    test_wide = frames["test"][["order_id", "label_main", "customer_unique_id", "review_id_selected"]].copy()
    for variant in VARIANTS:
        test_wide[f"{variant}_calibrated"] = results[variant]["calibrated"]["test"]
    comparisons = [
        ("a_core", "a_extended", "a_extended_minus_a_core"),
        ("a_core", "a_core_plus_eta", "a_core_plus_eta_minus_a_core"),
        ("a_extended", "a_extended_plus_eta", "a_extended_plus_eta_minus_a_extended"),
        ("a_core_plus_eta", "a_extended_plus_eta", "a_extended_plus_eta_minus_a_core_plus_eta"),
    ]
    interval_rows = []
    for left, right, contrast_name in comparisons:
        ci = confidence_intervals(test_wide, [left, right], 0.05, bootstrap_replicates, 42)
        contrast = ci.loc[ci["model_or_contrast"].eq(f"{right}_minus_{left}")].copy()
        contrast["model_or_contrast"] = contrast_name
        interval_rows.append(contrast)
    intervals = pd.concat(interval_rows, ignore_index=True)

    coverage_rows = []
    membership_g0 = pd.read_parquet(g0 / "development_membership.parquet", filters=[("horizon_days", "=", protocol["H_primary_days"])])
    for split in DEVELOPMENT_SPLITS:
        cohort = membership_g0.loc[membership_g0["split"].eq(split)]
        labeled = cohort.loc[cohort["disposition"].eq("S_A")]
        coverage_rows.append({"split": split, "n_all": len(cohort), "n_matured": int(cohort["matured"].sum()),
                              "n_labeled_S_A": len(labeled), "n_positive": int(labeled["label_main"].eq(1).sum()),
                              "n_negative": int(labeled["label_main"].eq(0).sum())})
    coverage_rows.append({"split": "test", "n_all": int(e1_membership.loc[
        e1_membership["scenario"].eq("primary") & e1_membership["split"].eq("test")].shape[0]),
        "n_matured": int(e1_membership.loc[e1_membership["scenario"].eq("primary") &
                                           e1_membership["split"].eq("test"), "matured"].sum()),
        "n_labeled_S_A": len(test_frame), "n_positive": int(test_frame["label_main"].eq(1).sum()),
        "n_negative": int(test_frame["label_main"].eq(0).sum())})
    coverage = pd.DataFrame(coverage_rows)

    feature_missing_rows = []
    variant_raw_features = {
        "a_core": list(CORE_FEATURES), "a_core_plus_eta": [*CORE_FEATURES, ETA],
        "a_extended": [*CORE_FEATURES, *EXTENDED_FEATURES],
        "a_extended_plus_eta": [*CORE_FEATURES, *EXTENDED_FEATURES, ETA],
    }
    for variant, columns in variant_raw_features.items():
        for split, frame in frames.items():
            for column in columns:
                missing = int(frame[column].isna().sum())
                feature_missing_rows.append({"variant": variant, "split": split, "feature": column,
                                             "n_rows": len(frame), "n_missing": missing,
                                             "missing_rate": missing / len(frame) if len(frame) else None})
    missingness = pd.DataFrame(feature_missing_rows)
    dimensions = {variant: int(matrices[variant]["test"].shape[1]) for variant in VARIANTS}
    feature_changes = pd.DataFrame([
        {"comparison": "a_core_to_a_extended", "added_raw_features": "|".join(EXTENDED_FEATURES), "removed_raw_features": "",
         "test_order_id_set_equal": True, "n_added_vector_dimensions": dimensions["a_extended"] - dimensions["a_core"]},
        {"comparison": "a_core_to_a_core_plus_eta", "added_raw_features": f"{ETA}|{ETA}__missing", "removed_raw_features": "",
         "test_order_id_set_equal": True, "n_added_vector_dimensions": dimensions["a_core_plus_eta"] - dimensions["a_core"]},
        {"comparison": "a_extended_to_a_extended_plus_eta", "added_raw_features": f"{ETA}|{ETA}__missing", "removed_raw_features": "",
         "test_order_id_set_equal": True, "n_added_vector_dimensions": dimensions["a_extended_plus_eta"] - dimensions["a_extended"]},
    ])
    feature_availability = pd.DataFrame([
        {"feature": name, "tier": "transaction_snapshot_assumption", "source": source_name,
         "time_evidence": evidence, "model_role": "A_core"}
        for name, source_name, evidence in [
            ("purchase_month", ORDERS, "Purchase timestamp in order record"),
            ("purchase_weekday", ORDERS, "Purchase timestamp in order record"),
            ("customer_state", CUSTOMERS, "Customer record snapshot; no mutation history"),
            ("customer_zip_prefix", CUSTOMERS, "Customer record snapshot; no mutation history"),
            ("item_count", ITEMS, "Order item snapshot; no mutation history"),
            ("seller_count", ITEMS, "Order item snapshot; no mutation history"),
            ("total_price", ITEMS, "Order item snapshot; no mutation history"),
            ("total_freight", ITEMS, "Order item snapshot; no mutation history"),
        ]
    ] + [
        {"feature": name, "tier": "static_snapshot_assumption", "source": source_name,
         "time_evidence": "No catalog/location version history; value could have changed after order",
         "model_role": "A_extended"}
        for name, source_name in [
            ("most_expensive_item_category", PRODUCTS), ("product_weight_g", PRODUCTS),
            ("product_volume_cm3", PRODUCTS), ("product_photos_qty", PRODUCTS),
            ("seller_state", SELLERS), ("seller_zip_prefix", SELLERS),
            ("max_distance_km", "geolocation ZIP median lookup"), ("same_state_flag", "customers + sellers"),
        ]
    ] + [{"feature": ETA, "tier": "sensitivity_only", "source": ORDERS,
          "time_evidence": "Dictionary says informed at purchase; source CSV has no event/version history",
          "model_role": "ETA ablation only"}])

    statuses = []
    for row in ["review_score", "review_id", "order_status", DELIVERY, "payment_value", "payment_type",
                "customer_unique_id", "order_id"]:
        statuses.append({"feature": row, "status": "FORBIDDEN_FROM_MODEL_VECTOR"})
    all_feature_names = [name for names in names_by_variant.values() for name in names]
    forbidden_tokens = ("review_score", "review_id", "order_status", "delivery_days", "payment_value",
                        "payment_type", "customer_unique_id", "order_id")
    forbidden_check = not any(token in name for token in forbidden_tokens for name in all_feature_names)
    test_predictions = predictions.loc[predictions["split"].eq("test")]
    expected_labels = test_membership.set_index("order_id")["label_main"]
    same_ids_check = all(
        set(group["order_id"]) == set(test_membership["order_id"])
        for _, group in test_predictions.groupby("variant", sort=False)
    )
    same_labels_check = all(
        group.set_index("order_id")["y_main"].reindex(expected_labels.index).equals(expected_labels.astype(int))
        for _, group in test_predictions.groupby("variant", sort=False)
    )
    checks = [
        ("same_unique_test_order_ids_across_variants", same_ids_check and len(test_predictions) == len(test_membership) * len(VARIANTS)),
        ("same_test_labels_as_e1_across_variants", same_labels_check),
        ("a_core_raw_scores_match_e1_xgboost", bool(np.allclose(results["a_core"]["raw"]["test"], e1_xgb["raw_score"].to_numpy(), rtol=1e-8, atol=1e-9))),
        ("a_core_calibrated_scores_match_e1_xgboost", bool(np.allclose(results["a_core"]["calibrated"]["test"], e1_xgb["calibrated_score"].to_numpy(), rtol=1e-8, atol=1e-9))),
        ("only_registered_features_in_model_vectors", forbidden_check),
        ("core_rebuilt_features_match_g0", original_core.equals(rebuilt_core)),
        ("one_feature_row_per_selected_order", len(extended) == len(feature_ids) and extended["order_id"].is_unique),
        ("joined_money_totals_conserved", core_audit["development_source_totals_minor"] == core_audit["development_joined_totals_minor"]),
    ]
    if not all(passed for _, passed in checks):
        raise ValueError("At least one E14 integrity check failed.")

    test_metrics = metrics.loc[metrics["split"].eq("test")].set_index("variant")
    summary = {
        "run_id": "v6-e14-a-core-vs-extended-h60-r1", "status": "MEASURED_RETROSPECTIVE",
        "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
        "test_independence_status": protocol["test_independence_status"],
        "scope": protocol["scope"], "H_primary_days": int(protocol["H_primary_days"]),
        "source_lineage": source_lineage,
        "observation_end": protocol["scenarios"]["primary"], "label_policy": protocol["label_policy"],
        "evaluation_protocol_sha256": protocol_sha, "g0_protocol_sha256": protocol["g0_protocol_sha256"],
        "feature_dimensions": dimensions, "variant_test_metrics": test_metrics.to_dict(orient="index"),
        "selected_candidates": {name: {"candidate_id": result["selected_candidate_id"],
                                          "parameters": result["selected_parameters"],
                                          "val_tune_ap": result["selected_val_tune_ap"]}
                                for name, result in results.items()},
        "tuning_budget": {"candidate_count_per_variant": len(xgb_candidates), "candidate_source": "G1 XGBoost temporal development candidates",
                          "selection_metric": "AP on val_tune", "calibration": "Platt fit on val_calibrate",
                          "test_used_for_selection": False},
        "eta_policy": {"included_in_main_A_core": False, "sensitivity_variants": ["a_core_plus_eta", "a_extended_plus_eta"],
                       "train_median_days": eta_median, "missing_flag_included": True,
                       "official_dictionary_reference": "https://github.com/aduverger/olist/blob/master/data/README.md"},
        "extended_policy": "Static catalog/location snapshot assumption; no event-time history.",
        "geolocation": extended_audit["geo_aggregation"], "feature_audit": extended_audit,
        "test_labels_join_audit": test_label_stats, "bootstrap": {"replicates": bootstrap_replicates, "seed": 42,
                                                                      "cluster_key": "connected customer_unique_id or review_id_selected components"},
        "integrity_checks": dict(checks),
        "input_hashes": {"e1_protocol": protocol_sha, "e1_run": sha_file(e1 / "results/retrospective_run.json"),
                         "e1_predictions": sha_file(e1 / "results/test_predictions.parquet"),
                         "e1_membership": sha_file(e1 / "results/test_membership.parquet"),
                         "g0_protocol": sha_file(g0 / "protocol_manifest.json"),
                         "g1_run": sha_file(g1 / "development_run.json"),
                         "g1_trials": sha_file(g1 / "development_trials.json")},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e14-", dir=output.parent) as temporary:
        stage = Path(temporary)
        metrics.to_csv(stage / "split_metrics.csv", index=False)
        pd.DataFrame(tuning_rows).to_csv(stage / "variant_tuning.csv", index=False)
        predictions.loc[predictions["split"].eq("test")].to_parquet(stage / "test_predictions.parquet", index=False)
        intervals.to_csv(stage / "paired_cluster_bootstrap.csv", index=False)
        coverage.to_csv(stage / "cohort_coverage.csv", index=False)
        missingness.to_csv(stage / "feature_missingness.csv", index=False)
        feature_changes.to_csv(stage / "feature_changes.csv", index=False)
        feature_availability.to_csv(stage / "feature_availability.csv", index=False)
        geo_sensitivity.to_csv(stage / "geolocation_sensitivity.csv", index=False)
        pd.DataFrame(checks, columns=["check", "passed"]).to_csv(stage / "integrity_checks.csv", index=False)
        write_json(stage / "e14_summary.json", summary)
        (stage / "report.md").write_text(report_text(summary, metrics, intervals, coverage, missingness,
                                                       extended_audit["geo_aggregation"]), encoding="utf-8")
        code_files = [
            Path(__file__), ROOT / "04_ml/run_v6_development.py", ROOT / "04_ml/v6_development_protocol.py",
            ROOT / "04_ml/audit_v6.py", ROOT / "04_ml/preflight_v6.py", ROOT / "04_ml/v6_core_data.py",
            ROOT / "04_ml/v6_exposure.py", ROOT / "04_ml/v6_retrospective_metrics.py",
            ROOT / "04_ml/run_v6_retrospective.py", ROOT / "features/transform.py", ROOT / "features/calibration.py",
        ]
        manifest = {
            **summary, "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                                        "numpy": np.__version__, "xgboost": xgb.__version__},
            "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
            "source_sha256": protocol["source_sha256"],
            "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in code_files},
            "artifact_sha256": {path.name: sha_file(path) for path in sorted(stage.iterdir()) if path.is_file()},
        }
        write_json(stage / "e14_manifest.json", manifest)
        stage.rename(output)
    print(metrics.loc[metrics["split"].eq("test"),
                      ["variant", "n_orders", "n_positive", "ap_raw", "recall_at_5pct", "brier_calibrated"]].to_string(index=False))
    print(f"E14 retrospective A_core/A_extended → {output}")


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
