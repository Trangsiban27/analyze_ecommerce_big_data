"""Re-run and audit V6 R EDA on the frozen G0 development membership only."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "artifacts/v6/research/g0-development-probe"
OUTPUT = ROOT / "artifacts/v6/research/g0-t23-development-eda-v1"
LABEL_POLICY = "FIRST_VALID_REVIEW_ANSWER"
DEV_SPLITS = {"train", "val_tune", "val_calibrate"}

sys.path.insert(0, str(ROOT / "04_ml"))
from preflight_v6 import run_r_eda  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_blob_sha(path: str) -> str:
    content = subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT)
    return hashlib.sha256(content).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")

    source_protocol = json.loads((SOURCE / "protocol_manifest.json").read_text(encoding="utf-8"))
    source_split = json.loads((SOURCE / "split_manifest.json").read_text(encoding="utf-8"))
    source_artifacts = source_protocol["artifacts_sha256"]
    source_hash_check = {
        name: {"expected": expected, "actual": sha256(SOURCE / name), "match": sha256(SOURCE / name) == expected}
        for name, expected in source_artifacts.items()
    }
    if not all(row["match"] for row in source_hash_check.values()):
        raise RuntimeError("A recorded G0 source artifact no longer matches its manifest.")

    historical_code_check = {
        name: {"expected": expected, "actual": git_blob_sha(name), "match": git_blob_sha(name) == expected}
        for name, expected in source_protocol["audit_code_sha256"].items()
    }
    if not all(row["match"] for row in historical_code_check.values()):
        raise RuntimeError("A historical G0 audit-code hash does not match the committed source.")

    membership = pd.read_parquet(SOURCE / "development_membership.parquet")
    features = pd.read_parquet(SOURCE / "development_a_core.parquet")
    actual_splits = set(membership["split"].dropna().unique())
    if actual_splits != DEV_SPLITS or membership["split"].isna().any():
        raise RuntimeError(f"Expected development splits only; found {sorted(actual_splits)}")
    if set(features["order_id"]) != set(membership["order_id"]):
        raise RuntimeError("Feature table order IDs do not exactly cover the development membership.")
    if source_protocol["test_metrics_computed"] is not False or source_split["test_label_computed"] is not False:
        raise RuntimeError("The source G0 protocol claims test labels or metrics were computed.")

    split_version = f"sha256:{sha256(SOURCE / 'split_manifest.json')}"
    observation_end = pd.Timestamp(source_split["observation_end_for_probe"])
    created_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    OUTPUT.mkdir(parents=True)
    summary_path = OUTPUT / "r_development_eda.csv"
    feature_path = OUTPUT / "r_development_eda_features.csv"
    group_path = OUTPUT / "r_development_eda_groups.csv"
    r_script = run_r_eda(
        features,
        membership,
        summary_path,
        split_version=split_version,
        observation_end=observation_end,
        created_at_utc=created_at_utc,
    )

    summary = pd.read_csv(summary_path)
    feature_profile = pd.read_csv(feature_path)
    group_profile = pd.read_csv(group_path)
    old_summary = pd.read_csv(SOURCE / "r_development_eda.csv")
    comparison_columns = old_summary.columns.tolist()
    if summary[comparison_columns].shape != old_summary[comparison_columns].shape:
        raise RuntimeError("The enriched R summary changed the historical table dimensions.")
    pd.testing.assert_frame_equal(
        summary[comparison_columns], old_summary[comparison_columns], check_dtype=False, check_exact=False, rtol=1e-12
    )

    metadata_columns = ["dataset_slice", "split_version", "label_policy_version", "observation_end", "created_at_utc"]
    expected_metadata = {
        "dataset_slice": "development_only",
        "split_version": split_version,
        "label_policy_version": LABEL_POLICY,
        "observation_end": observation_end.isoformat(),
        "created_at_utc": created_at_utc,
    }
    for table in (summary, feature_profile, group_profile):
        if not set(metadata_columns).issubset(table.columns):
            raise RuntimeError("An R output is missing required provenance fields.")
        for column, expected in expected_metadata.items():
            if set(table[column].dropna().astype(str)) != {expected}:
                raise RuntimeError(f"Unexpected provenance value for {column}.")
        if set(table["split"].dropna().unique()) != DEV_SPLITS or table["split"].isna().any():
            raise RuntimeError("An R output contains a non-development split.")
    if set(summary["horizon_days"].astype(int)) != set(source_split["horizon_candidates_days"]):
        raise RuntimeError("R summary horizons differ from the recorded G0 candidate horizons.")
    if not (summary["n_all_orders"] == summary["n_orders"]).all():
        raise RuntimeError("n_all_orders does not agree with n_orders.")
    if not (summary["n_eligible"] == summary["n_matured"]).all():
        raise RuntimeError("The documented label-eligibility denominator is inconsistent.")
    if not (summary["n_with_label"] == summary["n_labeled"]).all():
        raise RuntimeError("n_with_label does not agree with the S_A labels.")
    if "test" in " ".join(summary.columns).lower() or summary["split"].str.contains("test", case=False).any():
        raise RuntimeError("Test split data appears in the development EDA output.")

    audit = {
        "audit_id": "v6-t23-development-eda-audit-v1",
        "status": "PARTIAL_V6",
        "source_g0_protocol_lock_status": source_protocol["protocol_lock_status"],
        "source_test_independence_status": source_protocol["test_independence_status"],
        "source_test_metrics_computed": source_protocol["test_metrics_computed"],
        "development_splits": sorted(actual_splits),
        "horizon_days": sorted(summary["horizon_days"].astype(int).unique().tolist()),
        "membership_rows": int(len(membership)),
        "unique_development_orders": int(membership["order_id"].nunique()),
        "summary_rows": int(len(summary)),
        "numeric_feature_profile_rows": int(len(feature_profile)),
        "group_profile_rows": int(len(group_profile)),
        "numeric_features": sorted(feature_profile["feature"].unique().tolist()),
        "feature_scopes": sorted(feature_profile["feature_scope"].unique().tolist()),
        "group_dimensions": sorted(group_profile["feature"].unique().tolist()),
        "provenance": expected_metadata,
        "historical_summary_matches_current_r_summary": True,
        "source_artifact_hashes_verified": source_hash_check,
        "historical_committed_code_hashes_verified": historical_code_check,
        "test_split_present_in_r_outputs": False,
        "limitations": [
            "The G0 protocol remains draft and historical test exposure is partially exposed; this audit does not establish independence.",
            "The R development tables cover A_core numeric features and selected development group dimensions; they do not satisfy the full post-lock all-data descriptive report in §4.2.",
            "No decision log proves which cleaning or feature choices were influenced by EDA, and product-category/ZIP subgroup analysis is not included here.",
        ],
    }
    write_json(OUTPUT / "t23_audit.json", audit)
    report = f"""# T23 · R development EDA audit

**Status:** `PARTIAL_V6`.

Re-ran the base R EDA using the G0 `development_membership.parquet` and `development_a_core.parquet` only. The input includes exactly train, `val_tune`, and `val_calibrate` across H={', '.join(map(str, audit['horizon_days']))}; the outputs contain no test split. The enriched summary matches the original G0 R summary on all historical metrics. Provenance is attached to each output: dataset slice, H, split-manifest SHA-256, label-policy version, observation end, and UTC creation time.

The R run produced {len(summary)} label/coverage rows, {len(feature_profile)} numeric feature-profile rows, and {len(group_profile)} grouped rows. Numeric summaries include missingness and P5/P25/median/P75/P95 for A_core fields and separately mark `est_days` as sensitivity-only. Group summaries include order, maturity-eligible, labeled, and positive-review denominators for state, purchase month, weekday, item count, and seller count.

This is not a full §4.2 final descriptive report: the protocol is still draft, the historical test status is `partially_exposed`, no decision log establishes how earlier EDA affected choices, and product-category/ZIP subgroup analysis is absent. Whole-dataset/test description remains a post-lock task and must remain descriptive only.

See the [machine-readable audit](t23_audit.json), [label and coverage table](r_development_eda.csv), [numeric feature profile](r_development_eda_features.csv), and [group profile with denominators](r_development_eda_groups.csv).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    evidence_names = ["report.md", "t23_audit.json", "r_development_eda.csv",
                      "r_development_eda_features.csv", "r_development_eda_groups.csv"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "audit_code_sha256": sha256(Path(__file__)),
        "r_script_sha256": sha256(r_script),
        "source_g0_manifest_sha256": sha256(SOURCE / "protocol_manifest.json"),
        "source_split_manifest_sha256": sha256(SOURCE / "split_manifest.json"),
        "r_version": subprocess.check_output(["Rscript", "--version"], text=True, stderr=subprocess.STDOUT).strip(),
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence_names},
    })
    print(f"T23 {audit['status']}: {len(summary)} summary, {len(feature_profile)} feature and {len(group_profile)} group rows → {OUTPUT}")


if __name__ == "__main__":
    main()
