"""Audit V6 horizon feasibility and the fail-closed protocol lock gate."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ML_DIR = ROOT / "04_ml"
SOURCE = ROOT / "artifacts/v6/research/g0-development-probe"
DATA = ROOT / "dataset"
OUTPUT = ROOT / "artifacts/v6/research/g0-t26-horizon-gate-v1"
sys.path.insert(0, str(ML_DIR))
from v6_development_protocol import (  # noqa: E402
    choose_horizon, lock_readiness_issues, prepare_development, validate_source_lineage,
)
from v6_exposure import sha_file  # noqa: E402


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    source_protocol = json.loads((SOURCE / "protocol_manifest.json").read_text(encoding="utf-8"))
    source_lineage = validate_source_lineage(source_protocol.get("source_lineage"), "G0 protocol")
    tests = [
        sys.executable, "-m", "pytest", "-q",
        "04_ml/tests/test_v6_development.py::test_choose_horizon_uses_all_development_splits_and_ignores_test",
        "04_ml/tests/test_v6_development.py::test_protocol_lock_gate_rejects_tbd_and_validation_without_two_classes",
    ]
    test_run = subprocess.run(tests, cwd=ROOT, text=True, capture_output=True, check=True)
    test_output = (test_run.stdout + test_run.stderr).strip() + "\n"
    test_summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if test_summary is None:
        raise RuntimeError("Could not find the T26 focused pytest pass summary.")

    for name, expected in source_protocol["artifacts_sha256"].items():
        if sha_file(SOURCE / name) != expected:
            raise RuntimeError(f"G0 artifact hash mismatch: {name}")
    if source_protocol["test_metrics_computed"] is not False:
        raise RuntimeError("T26 preflight source already contains test metrics.")
    feasibility = pd.read_csv(SOURCE / "temporal_feasibility.csv")
    horizon, evidence = choose_horizon(feasibility)
    frame, _, candidate_protocol = prepare_development(SOURCE, DATA)
    if validate_source_lineage(candidate_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise RuntimeError("Prepared development lineage differs from the G0 source.")
    if candidate_protocol["H_primary_days"] != horizon:
        raise RuntimeError("The development protocol and direct horizon selector disagree.")

    membership = pd.read_parquet(SOURCE / "development_membership.parquet", filters=[("horizon_days", "=", horizon)])
    split_counts = []
    for split in ("train", "val_tune", "val_calibrate"):
        part = membership.loc[membership["split"].eq(split)]
        observed = {
            "split": split,
            "n_orders": int(len(part)),
            "n_matured": int(part["matured"].sum()),
            "n_labeled": int(part["label_main"].notna().sum()),
            "n_positive": int(part["label_main"].eq(1).sum()),
            "n_negative": int(part["label_main"].eq(0).sum()),
        }
        recorded = feasibility.loc[feasibility["horizon_days"].eq(horizon) & feasibility["split"].eq(split)].iloc[0]
        if any(observed[key] != int(recorded[key]) for key in observed if key != "split"):
            raise RuntimeError(f"Membership and preflight counts disagree for {split}.")
        split_counts.append(observed)
    test_candidate = feasibility.loc[feasibility["split"].eq("test_candidate")]
    if not test_candidate[["n_labeled", "n_positive", "n_negative"]].isna().all().all():
        raise RuntimeError("Test label counts are not blank in G0 feasibility.")
    blockers = lock_readiness_issues(candidate_protocol, feasibility)
    if not blockers or candidate_protocol["protocol_lock_status"] != "draft":
        raise RuntimeError("The current unresolved protocol did not fail closed.")

    OUTPUT.mkdir(parents=True)
    feasibility.to_csv(OUTPUT / "horizon_feasibility.csv", index=False)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    write_json(OUTPUT / "lock_blockers.json", {"ready_to_lock": False, "blockers": blockers})
    audit = {
        "audit_id": "v6-t26-horizon-gate-audit-v1",
        "status": "PASS_WITH_OPEN_PROTOCOL",
        "source_lineage": source_lineage,
        "selected_development_horizon_days": horizon,
        "selection_rule": {
            "shortest_feasible_horizon": True,
            "minimum_labeled_share_of_matured": 0.90,
            "minimum_positive_per_development_split": 500,
            "requires_both_classes_per_development_split": True,
        },
        "horizon_evidence": evidence,
        "selected_horizon_split_counts": split_counts,
        "development_rows_used_for_prepared_protocol": int(len(frame)),
        "test_label_counts_blank": True,
        "test_metrics_computed": False,
        "test_independence_status": source_protocol["test_independence_status"],
        "formal_protocol_lock_status": candidate_protocol["protocol_lock_status"],
        "lock_readiness": {"ready": False, "blockers": blockers},
        "failing_validation_gate_tested": True,
        "focused_test_summary": test_summary,
    }
    write_json(OUTPUT / "t26_audit.json", audit)
    report_lines = [
        "# T26 · Horizon feasibility and lock gate",
        "",
        "**Result:** `PASS_WITH_OPEN_PROTOCOL` for development feasibility counting and fail-closed lock validation.",
        "",
        f"The selector chose H={horizon} as the shortest candidate meeting the 90% label-coverage rule, at least 500 positives in every development split, and both classes. H=30 fails coverage; H=60 and H=90 pass, so H=60 is selected without using `test_candidate` labels.",
        "",
        "At H=60 the membership table and preflight table agree for every development split:",
        "",
        "| Split | Orders | Matured | Labeled | Positive | Negative |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    report_lines.extend(
        f"| {row['split']} | {row['n_orders']:,} | {row['n_matured']:,} | {row['n_labeled']:,} | {row['n_positive']:,} | {row['n_negative']:,} |"
        for row in split_counts
    )
    report_lines += [
        "",
        f"The lock gate remains closed for the current candidate and recorded these unresolved blockers: {', '.join(blockers)}. The protocol remains `{candidate_protocol['protocol_lock_status']}`; `test_metrics_computed=false`, test label counts are blank, and the historical exposure status remains `{source_protocol['test_independence_status']}`.",
        "",
        f"Focused regressions: {test_summary}. The gate also rejects a synthetic `val_calibrate` split with one class and rejects `TBD`/missing required fields.",
        "",
        "See [audit JSON](t26_audit.json), [lock blockers](lock_blockers.json), [all horizon counts](horizon_feasibility.csv), and [test output](test_output.txt).",
    ]
    (OUTPUT / "report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    files = ["horizon_feasibility.csv", "lock_blockers.json", "t26_audit.json", "report.md", "test_output.txt"]
    code_files = ["04_ml/v6_development_protocol.py", "04_ml/tests/test_v6_development.py", "04_ml/run_v6_t26_horizon_gate_audit.py"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_lineage": source_lineage,
        "source_g0_protocol_sha256": sha_file(SOURCE / "protocol_manifest.json"),
        "source_feasibility_sha256": sha_file(SOURCE / "temporal_feasibility.csv"),
        "code_sha256": {name: sha_file(ROOT / name) for name in code_files},
        "artifact_sha256": {name: sha_file(OUTPUT / name) for name in files},
    })
    print(f"T26 {audit['status']}: H={horizon}; lock blocked by {len(blockers)} unresolved protocol fields → {OUTPUT}")


if __name__ == "__main__":
    main()
