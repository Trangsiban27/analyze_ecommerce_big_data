"""Audit historical test membership using identifiers, without importing legacy scores."""

import hashlib
import json
from pathlib import Path

import pandas as pd


def sha_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def hash_ids(identifiers: set[str]) -> str:
    return hashlib.sha256("".join(f"{order_id}\n" for order_id in sorted(identifiers)).encode()).hexdigest()


def audit_exposure(proposed: set[str], legacy: Path, clean_features: Path) -> tuple[pd.DataFrame, dict]:
    predictions = legacy / "predictions.parquet"
    splits = legacy / "splits.parquet"
    week7 = legacy / "week7_ml_experiments.json"
    hashes = {file.name: sha_file(file) for file in (predictions, splits, week7) if file.is_file()}
    rows = []
    recorded: set[str] = set()
    reconstructed: set[str] = set()
    m0_reference = None

    def add(run, target, source, evidence, members=None, note="", expected=None):
        overlap = len(proposed & members) if members is not None else None
        rows.append({
            "legacy_run_id": run, "target": target, "source_artifact": source, "id_evidence": evidence,
            "legacy_test_count_reported": expected, "legacy_test_ids": len(members) if members is not None else None,
            "legacy_test_order_hash": hash_ids(members) if members is not None else None,
            "n_candidate_test_overlap": overlap,
            "pct_candidate_test_overlap": round(100 * overlap / len(proposed), 6) if proposed and overlap is not None else None,
            "overlap_denominator": "candidate_orders_before_H_and_labels", "n_candidate_test_orders": len(proposed),
            "metrics_viewed": "Human viewing history unavailable" if run != "UNION" else "",
            "decision_influenced": "unknown", "evidence_note": note,
        })

    if predictions.is_file():
        data = pd.read_parquet(predictions, columns=["order_id", "run_id", "target", "split"], filters=[("split", "=", "test")])
        if data[["order_id", "run_id", "target"]].isna().any().any():
            raise ValueError("Legacy prediction membership contains null identifiers.")
        for (run, target), group in data.groupby(["run_id", "target"], sort=True):
            members = set(group["order_id"])
            recorded |= members
            add(run, target, predictions.name, "RECORDED", members, "Read test membership columns only.")
            if run == "xgb_clean_m0_scena_stratified_s42":
                m0_reference = members
    else:
        add("legacy_predictions", "unknown", predictions.name, "MISSING", note="Prediction artifact unavailable.")

    if week7.is_file():
        manifest = json.loads(week7.read_text(encoding="utf-8"))
        sections = ("e3_ablation", "e4_leakage_demo", "e7_threshold_calibration")
        for section in sections:
            if section not in manifest:
                continue
            expected = manifest[section].get("n_test")
            consistent = m0_reference is not None and (expected is None or len(m0_reference) == expected)
            members = m0_reference if consistent else None
            if members is not None:
                reconstructed |= members
            add(f"week7_{section}", "M0", week7.name + "; " + predictions.name,
                "RECONSTRUCTED" if consistent else "UNVERIFIED", members,
                "Week 7 code reuses the clean stratified M0 test split; individual IDs were not archived.", expected)

        m1_runs = manifest.get("e6_m1_and_literature", {}).get("m1_runs", [])
        m1_members = None
        if m1_runs and splits.is_file() and clean_features.exists():
            membership = pd.read_parquet(splits, columns=["order_id", "split"])
            # The legacy stratifier admitted only valid 1–5 reviews, all eligible for legacy M1.
            clean = pd.read_parquet(clean_features, columns=["order_id"])
            if (membership["order_id"].notna().all() and membership["order_id"].is_unique and
                    clean["order_id"].notna().all() and clean["order_id"].is_unique):
                m1_members = set(membership.loc[membership["split"].eq("test"), "order_id"]) & set(clean["order_id"])
                hashes["legacy_clean_feature_id_projection"] = hash_ids(set(clean["order_id"]))
        for run in m1_runs:
            expected = run.get("n_test")
            consistent = (m1_members is not None and len(m1_members) == expected and
                          run.get("split_mode") == "stratified" and run.get("variant") == "clean")
            members = m1_members if consistent else None
            if members is not None:
                reconstructed |= members
            add(run["run_id"], "M1", f"{week7.name}; {splits.name}; {clean_features.name}",
                "RECONSTRUCTED" if consistent else "UNVERIFIED", members,
                "Rebuild from legacy split and clean feature IDs; accept only when the archived run count matches.", expected)
    else:
        add("week7", "unknown", week7.name, "MISSING", note="Experiment artifact unavailable.")

    union = recorded | reconstructed
    add("UNION", "legacy", "See run rows", "RECORDED_AND_RECONSTRUCTED", union if union else None,
        "Deduplicated across available archives. Unavailable histories may include additional exposures.")
    audit = pd.DataFrame(rows)
    for name in ("legacy_test_count_reported", "legacy_test_ids", "n_candidate_test_overlap"):
        audit[name] = audit[name].astype("Int64")
    summary = {
        "test_independence_status": "partially_exposed" if proposed & recorded else "unknown",
        "n_candidate_test_orders": len(proposed), "candidate_test_order_hash": hash_ids(proposed),
        "recorded_overlap": len(proposed & recorded), "recorded_or_reconstructed_overlap": len(proposed & union),
        "recorded_legacy_runs": int(audit["id_evidence"].eq("RECORDED").sum()),
        "reconstructed_legacy_entries": int(audit["id_evidence"].eq("RECONSTRUCTED").sum()),
        "missing_or_unverified_entries": int(audit["id_evidence"].isin(["MISSING", "UNVERIFIED"]).sum()),
        "legacy_artifact_hashes": hashes,
        "candidate_labels_read_for_audit": False,
        "legacy_human_viewing_history_known": False,
    }
    return audit, summary
