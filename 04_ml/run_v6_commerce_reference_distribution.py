"""Build a privacy-minimized, hash-verified G0 reference distribution for Commerce drift work."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))
from v6_development_protocol import validate_source_lineage

DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/commerce-reference/g0-h60-train-sa-distribution-v3.json"
NUMERIC_FEATURES = (
    "purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price", "total_freight",
)
CATEGORICAL_FEATURES = ("customer_state",)
CORE_FEATURES = ("purchase_month", "purchase_weekday", "customer_state", "customer_zip_prefix",
                 "item_count", "seller_count", "total_price", "total_freight")
REFERENCE_BINS = 10
STATE_MIN_REFERENCE_SHARE = 0.02
REFERENCE_CALENDAR_TIMEZONE = "America/Sao_Paulo"
REFERENCE_CALENDAR_POLICY = "PRESERVE_SOURCE_CALENDAR"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_file(g0_dir: Path, manifest: dict, filename: str) -> Path:
    path = g0_dir / filename
    if sha256(path) != manifest["artifacts_sha256"][filename]:
        raise ValueError(f"G0 artifact hash mismatch: {filename}")
    return path


def validate_source_calendar_compatibility(
    value: object, role: str, g0_dir: Path, manifest: dict,
) -> dict[str, str]:
    """Require an auditable attestation that G0 month features share the E19 calendar."""
    if not isinstance(value, dict):
        raise ValueError(f"{role} source calendar compatibility is missing.")
    required = {
        "status": "VERIFIED",
        "source_timezone": REFERENCE_CALENDAR_TIMEZONE,
        "purchase_month_timezone": REFERENCE_CALENDAR_TIMEZONE,
        "timestamp_policy": REFERENCE_CALENDAR_POLICY,
    }
    for field, expected in required.items():
        if value.get(field) != expected:
            raise ValueError(f"{role} source calendar compatibility has invalid {field}.")
    evidence_ref = value.get("evidence_ref")
    evidence_artifact = value.get("evidence_artifact")
    evidence_sha256 = value.get("evidence_sha256")
    if not isinstance(evidence_ref, str) or not evidence_ref.strip():
        raise ValueError(f"{role} source calendar compatibility is missing its evidence reference.")
    if (
        not isinstance(evidence_artifact, str)
        or not evidence_artifact.strip()
        or Path(evidence_artifact).name != evidence_artifact
        or "/" in evidence_artifact
        or "\\" in evidence_artifact
    ):
        raise ValueError(f"{role} source calendar compatibility has an invalid evidence artifact path.")
    if not isinstance(evidence_sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", evidence_sha256) is None:
        raise ValueError(f"{role} source calendar compatibility has an invalid evidence hash.")
    evidence_path = verified_file(g0_dir, manifest, evidence_artifact)
    if sha256(evidence_path) != evidence_sha256.lower():
        raise ValueError(f"{role} source calendar evidence hash does not match its G0 artifact.")
    return {
        **required,
        "evidence_ref": evidence_ref.strip(),
        "evidence_artifact": evidence_artifact,
        "evidence_sha256": evidence_sha256.lower(),
    }


def numeric_distribution(values: pd.Series) -> dict:
    numeric = pd.to_numeric(values, errors="coerce").dropna().to_numpy(dtype=np.float64)
    if numeric.size == 0:
        raise ValueError("Reference feature has no numeric observations.")

    requested = np.quantile(numeric, np.arange(1, REFERENCE_BINS) / REFERENCE_BINS, method="linear")
    ordered = np.sort(numeric)
    cut_points: list[float] = []
    for quantile in requested:
        split_index = int(np.searchsorted(ordered, quantile, side="right")) - 1
        if split_index < 0 or split_index >= len(ordered) - 1:
            continue
        lower, upper = ordered[split_index], ordered[split_index + 1]
        if lower < upper:
            midpoint = float(lower + (upper - lower) / 2.0)
            if not cut_points or midpoint > cut_points[-1]:
                cut_points.append(midpoint)

    bin_indexes = np.searchsorted(np.asarray(cut_points), numeric, side="left")
    counts = np.bincount(bin_indexes, minlength=len(cut_points) + 1)
    if np.any(counts <= 0) or int(counts.sum()) != int(numeric.size):
        raise ValueError("Reference binning produced an empty or unreconciled bin.")
    bins = []
    for index, count in enumerate(counts):
        bins.append({
            "lower_exclusive": None if index == 0 else cut_points[index - 1],
            "upper_inclusive": None if index == len(cut_points) else cut_points[index],
            "count": int(count),
            "proportion": float(count / numeric.size),
        })
    return {
        "n": int(numeric.size),
        "min": float(numeric.min()),
        "max": float(numeric.max()),
        "mean": float(np.mean(numeric)),
        "sample_stddev": float(np.std(numeric, ddof=1)),
        "cut_points": cut_points,
        "bins": bins,
    }


def build(g0_dir: Path) -> dict:
    protocol_path = g0_dir / "protocol_manifest.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "G0 protocol")
    source_calendar = validate_source_calendar_compatibility(
        protocol.get("source_calendar_compatibility"), "G0 protocol", g0_dir, protocol,
    )
    split_path = verified_file(g0_dir, protocol, "split_manifest.json")
    split_manifest = json.loads(split_path.read_text(encoding="utf-8"))
    if validate_source_lineage(split_manifest.get("source_lineage"), "G0 split manifest") != source_lineage:
        raise ValueError("G0 split manifest source lineage differs from its protocol.")
    feature_path = verified_file(g0_dir, protocol, "development_a_core.parquet")
    membership_path = verified_file(g0_dir, protocol, "development_membership.parquet")
    contract_path = verified_file(g0_dir, protocol, "feature_contract.json")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if tuple(contract.get("predictors", ())) != CORE_FEATURES:
        raise ValueError("G0 A_core feature contract differs from the expected Commerce comparison contract.")
    contract_calendar = validate_source_calendar_compatibility(
        contract.get("source_calendar_compatibility"), "G0 feature contract", g0_dir, protocol,
    )
    if contract_calendar != source_calendar:
        raise ValueError("G0 protocol and feature contract source calendar attestations differ.")

    features = pd.read_parquet(feature_path, columns=["order_id", *CORE_FEATURES])
    membership = pd.read_parquet(
        membership_path,
        columns=["order_id", "split", "horizon_days", "disposition"],
    )
    selected = membership.loc[
        membership["split"].eq("train")
        & membership["horizon_days"].eq(60)
        & membership["disposition"].eq("S_A"),
        ["order_id"],
    ]
    if selected["order_id"].duplicated().any():
        raise ValueError("G0 H60 train S_A membership has duplicate order IDs.")
    reference = selected.merge(features, on="order_id", how="left", validate="one_to_one")
    if reference[list(CORE_FEATURES)].isna().any().any():
        raise ValueError("G0 H60 train S_A reference has missing A_core predictors.")

    numeric = {name: numeric_distribution(reference[name]) for name in NUMERIC_FEATURES}
    categorical = {}
    for name in CATEGORICAL_FEATURES:
        counts = reference[name].astype(str).value_counts().sort_index()
        grouped_counts: dict[str, int] = {}
        category_to_psi_group = {}
        for value, count in counts.items():
            group = value if count / counts.sum() >= STATE_MIN_REFERENCE_SHARE else "OTHER_REFERENCE"
            category_to_psi_group[str(value)] = group
            grouped_counts[group] = grouped_counts.get(group, 0) + int(count)
        categorical[name] = {
            "n": int(counts.sum()),
            "levels": [
                {"value": str(value), "count": int(count), "proportion": float(count / counts.sum())}
                for value, count in counts.items()
            ],
            "psi_grouping": {
                "minimum_reference_share": STATE_MIN_REFERENCE_SHARE,
                "rare_level_group": "OTHER_REFERENCE",
                "category_to_group": category_to_psi_group,
                "groups": [
                    {"value": str(value), "count": int(count), "proportion": float(count / counts.sum())}
                    for value, count in sorted(grouped_counts.items())
                ],
            },
        }
    source_hashes = {
        "protocol_manifest": sha256(protocol_path),
        "split_manifest": sha256(split_path),
        "feature_contract": sha256(contract_path),
        "development_a_core": sha256(feature_path),
        "development_membership": sha256(membership_path),
    }
    return {
        "reference_id": "G0_H60_TRAIN_S_A_DISTRIBUTION_V3",
        "status": "DRAFT_REFERENCE",
        "source": "G0 development A_core H60 train S_A; membership and feature artifacts hash-verified",
        "n_reference": int(len(reference)),
        "source_lineage": source_lineage,
        "source_calendar_compatibility": source_calendar,
        "feature_contract_status": contract["status"],
        "feature_contract": list(CORE_FEATURES),
        "distribution_method": {
            "requested_numeric_bins": REFERENCE_BINS,
            "quantile_method": "numpy.quantile method=linear; cut points placed only between distinct adjacent observed values",
            "interval_convention": "lower_exclusive, upper_inclusive; null outer bound means unbounded",
            "labels_or_predictions_read": False,
        },
        "numeric_distributions": numeric,
        "numeric_min_max": {
            name: {"min": distribution["min"], "max": distribution["max"]}
            for name, distribution in numeric.items()
        },
        "categorical_distributions": categorical,
        "excluded_features": {
            "customer_zip_prefix": "Raw ZIP-prefix reference values are excluded to avoid persisting a high-cardinality geographic identifier.",
            "est_days": "Sensitivity-only in the G0 feature contract; excluded from A_core reference distributions.",
        },
        "source_artifact_sha256": source_hashes,
        "limitations": [
            "The G0 feature contract is draft; this reference is not a release gate.",
            "This reference artifact does not compute PSI or SMD; the E19 descriptive drift protocol defines eligibility and bin smoothing, but is not a model release gate.",
            "Distribution comparisons do not establish predictive validity or imply a model failure.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite an existing reference artifact: {args.output}")
    baseline = build(args.g0_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "reference_id": baseline["reference_id"],
        "n_reference": baseline["n_reference"],
        "numeric_features": list(baseline["numeric_distributions"]),
        "categorical_levels": {key: len(value["levels"]) for key, value in baseline["categorical_distributions"].items()},
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
