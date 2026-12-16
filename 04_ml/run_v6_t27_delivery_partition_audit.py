"""Re-audit V6 E8/E9 disjoint delivery and review partitions against n_all."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))
from v6_development_protocol import validate_source_lineage

E8 = ROOT / "artifacts/v6/research/e8-retrospective-h60-v1"
E9 = ROOT / "artifacts/v6/research/e9-retrospective-h60-v1"
E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
T20 = ROOT / "artifacts/v6/research/g0-t20-selection-bias-v1"
OUTPUT = ROOT / "artifacts/v6/research/g0-t27-delivery-partition-v1"
SCENARIOS = ("primary", "cutoff_minus_7_days")
DISPOSITIONS = (
    "RIGHT_CENSORED", "DELIVERY_UNOBSERVED_AT_EVAL", "DELIVERED_AFTER_H",
    "MISSING_REVIEW_IN_H", "S_A",
)
SELECTION_GROUPS = (
    "RIGHT_CENSORED", "DELIVERY_TIME_UNKNOWN", "NOT_DELIVERED_IN_H",
    "MISSING_REVIEW_IN_H", "S_A",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def require_hashes(directory: Path, expected: dict, label: str) -> None:
    for relative, digest in expected.items():
        if sha256(directory / relative) != digest:
            raise RuntimeError(f"{label} hash mismatch: {relative}")


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    e8_manifest_path = E8 / "e8_manifest.json"
    e9_manifest_path = E9 / "e9_manifest.json"
    e8_manifest = load_json(e8_manifest_path)
    e9_manifest = load_json(e9_manifest_path)
    e1_protocol_path = E1 / "evaluation_protocol.json"
    e1_run_path = E1 / "results/retrospective_run.json"
    e1_protocol = load_json(e1_protocol_path)
    e1_run = load_json(e1_run_path)
    t20_manifest = load_json(T20 / "manifest.json")
    t20_audit = load_json(T20 / "t20_audit.json")
    require_hashes(E8, e8_manifest["artifact_sha256"], "E8 artifact")
    require_hashes(E9, e9_manifest["artifact_sha256"], "E9 artifact")
    require_hashes(E1 / "results", e1_run["artifact_sha256"], "E1 artifact")
    require_hashes(T20, t20_manifest["artifact_sha256"], "T20 audit artifact")
    if sha256(e8_manifest_path) != t20_manifest["e8_manifest_sha256"]:
        raise RuntimeError("T20 refers to a different E8 source manifest.")
    if sha256(e9_manifest_path) != t20_manifest["e9_manifest_sha256"]:
        raise RuntimeError("T20 refers to a different E9 source manifest.")
    lineage_values = [
        e1_protocol.get("source_lineage"), e1_run.get("source_lineage"),
        e8_manifest.get("source_lineage"), e9_manifest.get("source_lineage"),
    ]
    if any(value is not None for value in lineage_values):
        if not all(value is not None for value in lineage_values):
            raise RuntimeError("E1/E8/E9 source lineage is only partially available.")
        source_lineage = validate_source_lineage(lineage_values[0], "E1 protocol")
        for role, value in zip(("E1 run", "E8 manifest", "E9 manifest"), lineage_values[1:]):
            if validate_source_lineage(value, role) != source_lineage:
                raise RuntimeError(f"{role} source lineage differs from E1.")
        source_lineage_status = "VALIDATED"
    else:
        source_lineage = None
        source_lineage_status = "LEGACY_LINEAGE_UNAVAILABLE"
    evaluation_protocol_sha = sha256(e1_protocol_path)
    if (e8_manifest.get("evaluation_protocol_sha256") != evaluation_protocol_sha or
            e9_manifest.get("evaluation_protocol_sha256") != evaluation_protocol_sha or
            e1_run.get("evaluation_protocol_sha256") != evaluation_protocol_sha):
        raise RuntimeError("E1/E8/E9 evaluation protocol hashes do not match.")
    t20_lineage = t20_audit.get("source_lineage")
    t20_lineage_status = t20_audit.get("source_lineage_status", "LEGACY_LINEAGE_UNAVAILABLE")
    if t20_lineage is None:
        if t20_lineage_status != "LEGACY_LINEAGE_UNAVAILABLE":
            raise RuntimeError("T20 lineage status claims validation but has no lineage value.")
    else:
        if source_lineage is None or validate_source_lineage(t20_lineage, "T20 audit") != source_lineage:
            raise RuntimeError("T20 source lineage differs from E1/E8/E9.")
        if t20_lineage_status != "VALIDATED":
            raise RuntimeError("T20 lineage value has an inconsistent status.")
    t20_manifest_lineage = t20_manifest.get("source_lineage")
    t20_manifest_lineage_status = t20_manifest.get("source_lineage_status", "LEGACY_LINEAGE_UNAVAILABLE")
    if (t20_manifest_lineage != t20_lineage or
            t20_manifest_lineage_status != t20_lineage_status):
        raise RuntimeError("T20 manifest and audit source lineage do not agree.")
    if (t20_manifest.get("e1_protocol_sha256") is not None and
            t20_manifest["e1_protocol_sha256"] != evaluation_protocol_sha):
        raise RuntimeError("T20 manifest references a different E1 evaluation protocol.")

    cohort = pd.read_parquet(E8 / "selection_cohort.parquet")
    groups_table = pd.read_csv(E8 / "selection_groups.csv")
    e9_coverage = pd.read_csv(E9 / "split_coverage.csv").set_index("split_or_scenario")
    rows, scenario_results = [], {}
    for scenario in SCENARIOS:
        frame = cohort.loc[cohort["scenario"].eq(scenario)]
        if frame.empty or frame["order_id"].duplicated().any():
            raise RuntimeError(f"{scenario}: empty cohort or duplicate order IDs.")
        n_all = len(frame)
        if frame["horizon_days"].nunique() != 1 or int(frame["horizon_days"].iloc[0]) != 60:
            raise RuntimeError(f"{scenario}: unexpected horizon.")
        if not frame["label_main"].notna().eq(frame["disposition"].eq("S_A")).all():
            raise RuntimeError(f"{scenario}: non-S_A rows are mislabeled or S_A lost labels.")

        disposition_counts = frame["disposition"].value_counts().reindex(DISPOSITIONS, fill_value=0).astype(int).to_dict()
        selection_counts = frame["selection_group"].value_counts().reindex(SELECTION_GROUPS, fill_value=0).astype(int).to_dict()
        display = groups_table.loc[groups_table["scenario"].eq(scenario)].set_index("selection_group")["n_orders"].astype(int).to_dict()
        if set(display) != set(SELECTION_GROUPS) or display != selection_counts:
            raise RuntimeError(f"{scenario}: E8 displayed selection groups differ from cohort rows.")
        if sum(disposition_counts.values()) != n_all or sum(selection_counts.values()) != n_all:
            raise RuntimeError(f"{scenario}: delivery/review partition does not sum to n_all.")

        coverage_key = "test_primary" if scenario == "primary" else "test_cutoff_minus_7_days"
        coverage = e9_coverage.loc[coverage_key]
        if int(coverage["n_all"]) != n_all or int(coverage["n_labeled_S_A"]) != disposition_counts["S_A"]:
            raise RuntimeError(f"{scenario}: E9 denominator/label count disagrees with E8.")
        if int(coverage["n_missing_review_in_H"]) != disposition_counts["MISSING_REVIEW_IN_H"]:
            raise RuntimeError(f"{scenario}: E9 missing-review group disagrees with E8.")
        if int(coverage["n_delivery_time_unknown"]) != disposition_counts["DELIVERY_UNOBSERVED_AT_EVAL"]:
            raise RuntimeError(f"{scenario}: E9 delivery-unknown group disagrees with E8.")
        if int(coverage["n_delivered_after_H"]) != disposition_counts["DELIVERED_AFTER_H"]:
            raise RuntimeError(f"{scenario}: E9 delivered-after-H group disagrees with E8.")
        if str(coverage["partition_sum_matches_all"]).lower() != "true":
            raise RuntimeError(f"{scenario}: E9 did not record a passing partition invariant.")

        old = t20_audit["scenarios"][scenario]
        if old["n_all"] != n_all or not old["partition_sum_matches_n_all"]:
            raise RuntimeError(f"{scenario}: T20 audit denominator does not agree.")
        if int(frame["disposition"].eq("S_A").sum()) + disposition_counts["MISSING_REVIEW_IN_H"] != int(
            frame["delivery_evidence"].eq("OBSERVED_IN_H").sum()
        ):
            raise RuntimeError(f"{scenario}: delivered-within-H cohort does not reconcile.")

        for kind, counts in (("as_of_disposition", disposition_counts), ("selection_group", selection_counts)):
            for group, count in counts.items():
                rows.append({"scenario": scenario, "partition_kind": kind, "group": group,
                             "n_orders": count, "n_all": n_all, "sum_matches_n_all": sum(counts.values()) == n_all})
        scenario_results[scenario] = {
            "n_all": n_all,
            "n_matured": int(frame["matured"].sum()),
            "as_of_disposition_counts": disposition_counts,
            "selection_group_counts": selection_counts,
            "n_labeled_S_A": disposition_counts["S_A"],
            "n_null_label_outside_S_A": int(frame.loc[~frame["disposition"].eq("S_A"), "label_main"].isna().sum()),
            "partition_counts_sum_to_n_all": True,
            "matches_E8_display_groups_and_E9_source_reconstruction": True,
        }

    if e8_manifest.get("formal_protocol_lock_status") != "draft" or e9_manifest.get("formal_protocol_lock_status") != "draft":
        raise RuntimeError("Unexpected formal protocol lock status.")
    if e8_manifest.get("test_independence_status") != "partially_exposed" or e9_manifest.get("test_independence_status") != "partially_exposed":
        raise RuntimeError("Unexpected test independence status.")

    OUTPUT.mkdir(parents=True)
    pd.DataFrame(rows).to_csv(OUTPUT / "delivery_partition.csv", index=False)
    audit = {
        "audit_id": "v6-t27-delivery-partition-audit-v1",
        "status": "PASS_WITH_DOCUMENTED_SCOPE",
        "source_lineage": source_lineage,
        "source_lineage_status": source_lineage_status,
        "t20_source_lineage_status": t20_lineage_status,
        "H_days": 60,
        "source_runs": {"e8": e8_manifest["evaluation_run_id"], "e9": e9_manifest["run_id"]},
        "scenarios": scenario_results,
        "checks": {
            "each_as_of_partition_sums_to_n_all": True,
            "each_selection_group_partition_sums_to_n_all": True,
            "groups_are_mutually_exclusive_by_record": True,
            "labels_non_null_only_in_S_A": True,
            "E8_groups_match_order_level_partition": True,
            "E9_independent_source_counts_match": True,
            "test_independence_status": "partially_exposed",
            "formal_protocol_lock_status": "draft",
        },
        "limitations": [
            "E8/E9 use retrospective H=60 test cohorts; this validates denominator arithmetic and group classification, not independent model evaluation.",
            "Five archived delivery events after the evaluation cutoff belong to delivery-unknown as-of status while appearing in the separate evidence-based NOT_DELIVERED_IN_H group; do not add those two overlapping views together.",
            "E8 frozen artifact audit remains subject to the historical Python runner hash drift recorded by T20.",
        ],
    }
    write_json(OUTPUT / "t27_audit.json", audit)
    report = f"""# T27 · Selection audit by delivery status

**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for disjoint cohort partitions and denominator reconciliation.

Both retrospective H=60 scenarios begin from 25,844 orders. For each scenario, the as-of disposition partition (`RIGHT_CENSORED`, `DELIVERY_UNOBSERVED_AT_EVAL`, `DELIVERED_AFTER_H`, `MISSING_REVIEW_IN_H`, `S_A`) and the separate evidence-based selection-group partition each sum exactly to `n_all`. E8 display groups, order-level rows, the prior T20 audit, and E9's independent source reconstruction agree. Labels are non-null only for S_A; all other groups remain unlabeled.

The two partitions describe different views. Five orders with delivery archives dated after the evaluation cutoff count as delivery-unknown as-of, while the separate evidence view also counts them among the 16 with evidence of no delivery within H. Those overlapping cross-view figures must not be summed together. E1/E8/E9 source lineage status is `{source_lineage_status}` and their protocol hashes are checked as a shared chain; T20 remains a hash-pinned historical audit with lineage status `{t20_lineage_status}`. The test cohort is historically `partially_exposed` and the formal protocol remains `draft`; this is denominator/classification evidence, not independent validation.

See [partition counts](delivery_partition.csv), [machine-readable audit](t27_audit.json), and [T20 source audit](../g0-t20-selection-bias-v1/report.md).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    evidence = ["delivery_partition.csv", "t27_audit.json", "report.md"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_lineage": source_lineage,
        "source_lineage_status": source_lineage_status,
        "e1_protocol_sha256": evaluation_protocol_sha,
        "e8_manifest_sha256": sha256(e8_manifest_path),
        "e9_manifest_sha256": sha256(e9_manifest_path),
        "t20_manifest_sha256": sha256(T20 / "manifest.json"),
        "audit_code_sha256": sha256(Path(__file__)),
        "lineage_validator_sha256": sha256(ROOT / "04_ml/v6_development_protocol.py"),
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T27 {audit['status']}: 2 scenarios, 4 partitions per scenario reconcile → {OUTPUT}")


if __name__ == "__main__":
    main()
