"""Audit the frozen E8/E9 V6 selection-bias cohort and label coverage."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))
from v6_development_protocol import validate_source_lineage

E8 = ROOT / "artifacts/v6/research/e8-retrospective-h60-v1"
E9 = ROOT / "artifacts/v6/research/e9-retrospective-h60-v1"
E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1/results"
E1_PROTOCOL = E1.parent / "evaluation_protocol.json"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t20-selection-bias-v2"

EXPECTED = {
    "primary": {
        "n_all": 25_844, "n_matured": 13_868, "n_right_censored": 11_976,
        "n_delivered_in_h": 13_643, "n_S_A": 13_558, "n_missing_review_in_h": 85,
        "n_delivered_after_h_observed": 11, "n_archived_delivery_after_cutoff": 5,
        "n_not_delivered_in_h_evidence": 16, "n_delivery_unknown_at_eval": 214,
        "n_missing_or_invalid_delivery_time": 209, "n_S_B": 13_246,
        "n_review_in_h_any_delivery": 13_767, "n_review_after_h_any_delivery": 21,
        "n_low_review_after_h": 2,
    },
    "cutoff_minus_7_days": {
        "n_all": 25_844, "n_matured": 12_499, "n_right_censored": 13_345,
        "n_delivered_in_h": 12_297, "n_S_A": 12_219, "n_missing_review_in_h": 78,
        "n_delivered_after_h_observed": 9, "n_archived_delivery_after_cutoff": 6,
        "n_not_delivered_in_h_evidence": 15, "n_delivery_unknown_at_eval": 193,
        "n_missing_or_invalid_delivery_time": 187, "n_S_B": 11_918,
        "n_review_in_h_any_delivery": 12_407, "n_review_after_h_any_delivery": 18,
        "n_low_review_after_h": 2,
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def require_hashes(directory: Path, expected: dict, label: str) -> None:
    for relative, expected_hash in expected.items():
        check(sha256(directory / relative) == expected_hash, f"{label} hash mismatch: {relative}")


def audit_scenario(name: str, frame: pd.DataFrame, profile: pd.Series, groups: pd.DataFrame,
                   e9_coverage: pd.Series) -> dict:
    expected = EXPECTED[name]
    check(len(frame) == expected["n_all"], f"{name}: row count differs from expected sample denominator")
    check(frame["order_id"].is_unique, f"{name}: duplicate order IDs")
    check(frame["horizon_days"].eq(60).all(), f"{name}: unexpected horizon")
    check(frame["scenario"].eq(name).all(), f"{name}: scenario key mismatch")

    dispositions = frame["disposition"].value_counts()
    selection_groups = frame["selection_group"].value_counts()
    check(int(dispositions.sum()) == expected["n_all"], f"{name}: disposition partition does not sum to n_all")
    check(int(selection_groups.sum()) == expected["n_all"], f"{name}: selection partition does not sum to n_all")
    check(frame["label_main"].notna().eq(frame["disposition"].eq("S_A")).all(),
          f"{name}: a missing-label group received a label or S_A lost its label")

    n_right_censored = int(frame["disposition"].eq("RIGHT_CENSORED").sum())
    n_delivered_in_h = int(frame["delivery_evidence"].eq("OBSERVED_IN_H").sum())
    n_s_a = int(frame["disposition"].eq("S_A").sum())
    n_missing_review = int(frame["disposition"].eq("MISSING_REVIEW_IN_H").sum())
    n_after_h_observed = int(frame["delivery_evidence"].eq("OBSERVED_AFTER_H").sum())
    n_archived_after_cutoff = int(frame["delivery_evidence"].eq("ARCHIVED_AFTER_CUTOFF").sum())
    n_not_delivered_in_h = int(frame["selection_group"].eq("NOT_DELIVERED_IN_H").sum())
    n_unknown_eval = int(frame["disposition"].eq("DELIVERY_UNOBSERVED_AT_EVAL").sum())
    n_missing_invalid_time = int(frame["delivery_evidence"].eq("MISSING_OR_INVALID").sum())
    n_unknown_selection_group = int(frame["selection_group"].eq("DELIVERY_TIME_UNKNOWN").sum())
    n_s_b = int(frame["eligible_b"].fillna(False).sum())
    n_review_in_h_any = int(frame["review_in_h"].fillna(False).sum())
    n_review_after_h_any = int(frame["review_after_h"].fillna(False).sum())
    n_low_review_after_h = int((frame["review_after_h"].fillna(False) & frame["review_score"].isin([1, 2])).sum())

    observed = {
        "n_all": len(frame),
        "n_matured": int(frame["matured"].sum()),
        "n_right_censored": n_right_censored,
        "n_delivered_in_h": n_delivered_in_h,
        "n_S_A": n_s_a,
        "n_missing_review_in_h": n_missing_review,
        "n_delivered_after_h_observed": n_after_h_observed,
        "n_archived_delivery_after_cutoff": n_archived_after_cutoff,
        "n_not_delivered_in_h_evidence": n_not_delivered_in_h,
        "n_delivery_unknown_at_eval": n_unknown_eval,
        "n_missing_or_invalid_delivery_time": n_missing_invalid_time,
        "n_S_B": n_s_b,
        "n_review_in_h_any_delivery": n_review_in_h_any,
        "n_review_after_h_any_delivery": n_review_after_h_any,
        "n_low_review_after_h": n_low_review_after_h,
    }
    check(observed == expected, f"{name}: recomputed selection counts differ: {observed}")
    check(n_s_a + n_missing_review == n_delivered_in_h,
          f"{name}: delivered-in-H orders do not split into response/no-response groups")
    check(n_after_h_observed + n_archived_after_cutoff == n_not_delivered_in_h,
          f"{name}: confirmed not-delivered-in-H evidence does not reconcile")
    check(n_unknown_selection_group == n_missing_invalid_time,
          f"{name}: selection-group unknown count differs from missing/invalid timestamp evidence")

    check(int(profile["n_all"]) == expected["n_all"], f"{name}: E8 profile n_all mismatch")
    check(int(profile["n_matured"]) == expected["n_matured"], f"{name}: E8 profile maturity mismatch")
    check(int(profile["n_S_A"]) == n_s_a and int(profile["n_S_B"]) == n_s_b,
          f"{name}: E8 profile label/eligibility counts mismatch")
    check(int(e9_coverage["n_all"]) == expected["n_all"], f"{name}: E9 n_all mismatch")
    check(int(e9_coverage["n_matured"]) == expected["n_matured"], f"{name}: E9 maturity count mismatch")
    check(int(e9_coverage["n_labeled_S_A"]) == n_s_a, f"{name}: E9 S_A count mismatch")
    check(int(e9_coverage["n_missing_review_in_H"]) == n_missing_review,
          f"{name}: E9 missing-review count mismatch")
    check(int(e9_coverage["n_delivery_time_unknown"]) == n_unknown_eval,
          f"{name}: E9 delivery-unknown count mismatch")
    check(int(e9_coverage["n_delivered_after_H"]) == n_after_h_observed,
          f"{name}: E9 observed-after-H count mismatch")
    check(bool(e9_coverage["partition_sum_matches_all"]) and bool(e9_coverage["labeled_only_in_S_A"]),
          f"{name}: E9 partition or null-label invariant failed")
    check(int(groups["n_orders"].sum()) == expected["n_all"], f"{name}: E8 display groups do not sum to n_all")
    expected_group_counts = {
        "S_A": n_s_a,
        "RIGHT_CENSORED": n_right_censored,
        "DELIVERY_TIME_UNKNOWN": n_missing_invalid_time,
        "NOT_DELIVERED_IN_H": n_not_delivered_in_h,
        "MISSING_REVIEW_IN_H": n_missing_review,
    }
    actual_group_counts = frame["selection_group"].value_counts().to_dict()
    check(actual_group_counts == expected_group_counts,
          f"{name}: order-level selection partition differs: {actual_group_counts}")
    display_group_counts = groups.set_index("selection_group")["n_orders"].astype(int).to_dict()
    check(display_group_counts == expected_group_counts,
          f"{name}: E8 selection table differs from the order-level partition")

    return {
        **observed,
        "coverage_of_matured": n_s_a / expected["n_matured"],
        "coverage_of_all": n_s_a / expected["n_all"],
        "n_null_label_outside_S_A": int(frame.loc[~frame["disposition"].eq("S_A"), "label_main"].isna().sum()),
        "partition_sum_matches_n_all": True,
        "delivered_in_h_splits_into_labeled_and_missing_review": True,
        "confirmed_not_delivered_in_h_is_observed_after_h_plus_archived_after_cutoff": True,
    }


def run(output: Path) -> dict:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite a frozen audit directory: {output}")

    e8_manifest_path = E8 / "e8_manifest.json"
    e8_manifest = load_json(e8_manifest_path)
    e9_manifest_path = E9 / "e9_manifest.json"
    e9_manifest = load_json(e9_manifest_path)
    e1_protocol = load_json(E1_PROTOCOL)
    e1_run = load_json(E1 / "retrospective_run.json")
    e1_protocol_sha256 = sha256(E1_PROTOCOL)
    require_hashes(E1, e1_run["artifact_sha256"], "E1 artifact")
    check(e8_manifest["evaluation_protocol_sha256"] == e9_manifest["evaluation_protocol_sha256"] == e1_protocol_sha256,
          "E8/E9 do not reference the current hash-verified E1 protocol")
    check(e1_run["evaluation_protocol_sha256"] == e1_protocol_sha256,
          "E1 run record does not match its evaluation protocol")

    lineage_values = [
        e1_protocol.get("source_lineage"), e1_run.get("source_lineage"),
        e8_manifest.get("source_lineage"), e9_manifest.get("source_lineage"),
    ]
    if any(value is not None for value in lineage_values):
        check(all(value is not None for value in lineage_values),
              "E1/E8/E9 source lineage is only partially available")
        source_lineage = validate_source_lineage(lineage_values[0], "E1 protocol")
        for role, value in zip(("E1 run", "E8 manifest", "E9 manifest"), lineage_values[1:]):
            check(validate_source_lineage(value, role) == source_lineage,
                  f"{role} source lineage differs from E1")
        source_lineage_status = "VALIDATED"
    else:
        source_lineage = None
        source_lineage_status = "LEGACY_LINEAGE_UNAVAILABLE"

    require_hashes(E8, e8_manifest["artifact_sha256"], "E8 artifact")
    require_hashes(ROOT / "dataset", e8_manifest["source_sha256"], "E8 source CSV")
    require_hashes(E9, e9_manifest["artifact_sha256"], "E9 artifact")
    require_hashes(ROOT / "dataset", e9_manifest["source_sha256"], "E9 source CSV")
    e9_code_mismatches = [relative for relative, expected in e9_manifest["pipeline_code_sha256"].items()
                          if sha256(ROOT / relative) != expected]
    allowed_e9_pipeline_drift = {
        "04_ml/run_v6_e9.py", "04_ml/run_v6_retrospective.py", "04_ml/v6_development_protocol.py",
    }
    check(set(e9_code_mismatches).issubset(allowed_e9_pipeline_drift),
          f"Unexpected E9 pipeline code hash mismatch: {e9_code_mismatches}")

    e8_code_mismatches = [relative for relative, expected in e8_manifest["code_sha256"].items()
                          if sha256(ROOT / relative) != expected]
    allowed_e8_drift = {"04_ml/run_v6_e8.py", "04_ml/run_v6_retrospective.py", "04_ml/v6_development_protocol.py"}
    check(set(e8_code_mismatches).issubset(allowed_e8_drift),
          f"Unexpected E8 code hash mismatch: {e8_code_mismatches}")
    check(sha256(ROOT / "03_r_analysis/v6_selection_audit.R") == e8_manifest["code_sha256"]["03_r_analysis/v6_selection_audit.R"],
          "E8 R selection-audit code hash mismatch")

    e1_expected = e9_manifest["input_artifacts_sha256"]["e1"]
    require_hashes(E1, e1_expected, "E9 E1 input")
    check(sha256(e8_manifest_path) == e9_manifest["input_artifacts_sha256"]["e8_manifest_sha256"],
          "E9 E8 manifest input hash mismatch")
    check(e8_manifest["evaluation_protocol_sha256"] == e9_manifest["evaluation_protocol_sha256"],
          "E8/E9 evaluation protocol hash mismatch")

    e9_checks = pd.read_csv(E9 / "integrity_checks.csv")
    check(e9_checks["passed"].astype(str).str.lower().eq("true").all(), "E9 has a failed integrity check")
    checks = {row.check: bool(row.passed) for row in e9_checks.itertuples(index=False)}
    check(checks.get("each_split_partition_sums_to_candidate") is True, "E9 partition acceptance missing")
    check(checks.get("labels_non_null_only_in_S_A") is True, "E9 null-label acceptance missing")

    cohort = pd.read_parquet(E8 / "selection_cohort.parquet")
    profile = pd.read_csv(E8 / "selection_profile.csv").set_index("scenario")
    groups = pd.read_csv(E8 / "selection_groups.csv")
    e9_coverage = pd.read_csv(E9 / "split_coverage.csv").set_index("split_or_scenario")
    scenario_pairs = {
        "primary": ("primary", "test_primary"),
        "cutoff_minus_7_days": ("cutoff_minus_7_days", "test_cutoff_minus_7_days"),
    }
    results = {}
    for name, (profile_name, coverage_name) in scenario_pairs.items():
        scenario = cohort.loc[cohort["scenario"].eq(name)].copy()
        scenario_groups = groups.loc[groups["scenario"].eq(name)]
        results[name] = audit_scenario(name, scenario, profile.loc[profile_name], scenario_groups,
                                       e9_coverage.loc[coverage_name])

    check(e8_manifest["formal_protocol_lock_status"] == "draft", "Unexpected E8 protocol lock status")
    check(e8_manifest["test_independence_status"] == "partially_exposed", "Unexpected E8 test independence status")
    check(e9_manifest["formal_protocol_lock_status"] == "draft", "Unexpected E9 protocol lock status")
    check(e9_manifest["test_independence_status"] == "partially_exposed", "Unexpected E9 test independence status")

    result = {
        "audit_id": "v6-t20-selection-bias-coverage-v1",
        "status": "PASS_WITH_DOCUMENTED_SCOPE",
        "created_at_local_date": "2026-12-15",
        "timezone": "Asia/Ho_Chi_Minh",
        "source_lineage": source_lineage,
        "source_lineage_status": source_lineage_status,
        "source_runs": {"e8": e8_manifest["evaluation_run_id"], "e9": e9_manifest["run_id"]},
        "H_days": 60,
        "scenarios": results,
        "code_hash_limitations": {
            "e8_python_runner": e8_code_mismatches,
            "e9_pipeline": e9_code_mismatches,
            "e8_r_selection_audit_hash_matches": True,
            "interpretation": "E8/E9 frozen outputs and input hashes were verified; any allowed runner hash drift is listed explicitly. Legacy artifacts without source_lineage remain labeled unavailable and are not retroactively assigned an approved source.",
        },
        "test_independence_status": "partially_exposed",
        "formal_protocol_lock_status": "draft",
        "checks": {
            "e8_e9_artifact_source_and_upstream_hashes_match": True,
            "e1_protocol_hash_matches_e8_e9": True,
            "source_lineage_consistency_checked": True,
            "e9_partition_and_label_null_invariants_pass": True,
            "e8_groups_reconcile_from_all_25844_test_orders": True,
            "matured_delivery_review_groups_reconcile": True,
            "all_missing_label_groups_keep_label_null": True,
            "e8_and_e9_cutoff_counts_reconcile": True,
        },
        "environment": {"python": platform.python_version(), "pandas": pd.__version__},
    }

    primary = results["primary"]
    earlier = results["cutoff_minus_7_days"]
    lines = [
        "# T20 · Selection-bias denominator and coverage audit",
        "",
        "**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for the frozen E8/E9 retrospective artifacts.",
        "",
        "Each test scenario begins from all 25,844 candidate orders. At the primary cutoff, the mutually exclusive as-of dispositions are 11,976 right-censored, 214 with delivery time unknown at evaluation, 11 observed delivered after H, 85 delivered within H without a review in H, and 13,558 labeled `S_A`; together they sum to 25,844. The separate selection-group view counts 209 genuinely missing/invalid delivery timestamps and 16 with evidence of no delivery within H (11 observed after H plus 5 archive dates recorded after the cutoff), alongside the same 85 missing-review, 13,558 S_A, and 11,976 censored orders. The five archive cases are unknown as of the cutoff, so the evidence-based count of 16 overlaps the as-of unknown disposition by five. The delivered-in-H group reconciles as 13,558 labeled plus 85 missing review. All rows outside `S_A` keep `label_main = null`.",
        "",
        "| Scenario | n_all | Matured | S_A labels | Delivered in H, no review | Not delivered in H with evidence | Delivery time unknown at evaluation | Null labels outside S_A | Coverage / matured | Coverage / all |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| Primary | {primary['n_all']:,} | {primary['n_matured']:,} | {primary['n_S_A']:,} | {primary['n_missing_review_in_h']:,} | {primary['n_not_delivered_in_h_evidence']:,} | {primary['n_delivery_unknown_at_eval']:,} | {primary['n_null_label_outside_S_A']:,} | {primary['coverage_of_matured']:.2%} | {primary['coverage_of_all']:.2%} |",
        f"| Cutoff −7 days | {earlier['n_all']:,} | {earlier['n_matured']:,} | {earlier['n_S_A']:,} | {earlier['n_missing_review_in_h']:,} | {earlier['n_not_delivered_in_h_evidence']:,} | {earlier['n_delivery_unknown_at_eval']:,} | {earlier['n_null_label_outside_S_A']:,} | {earlier['coverage_of_matured']:.2%} | {earlier['coverage_of_all']:.2%} |",
        "",
        "The 16 primary not-delivered-in-H cases consist of 11 delivery events observed after H by the evaluation cutoff and 5 archived delivery dates after that cutoff. Those five are still `DELIVERY_UNOBSERVED_AT_EVAL` at the cutoff; the later archive evidence is reported separately and does not change the as-of disposition. Another 209 orders have missing/invalid delivery timestamps; together with the five archived-after-cutoff cases, the at-evaluation unknown group is 214. The early cutoff has 9 + 6 = 15 such late-delivery evidence cases, with 187 missing/invalid timestamps and 193 unknown at evaluation.",
        "",
        f"E8/E9 artifact, source-data and upstream input hashes matched. E8 runner hash differences: `{e8_code_mismatches}`; E9 pipeline differences: `{e9_code_mismatches}`. Dataset source lineage status: `{source_lineage_status}`. `LEGACY_LINEAGE_UNAVAILABLE` means the historical artifacts predate the contract; this audit does not fill it in. Test status remains `partially_exposed`; protocol remains `draft`, so the figures describe selection and coverage and do not correct selection bias or establish independent validation.",
        "",
        "See [machine-readable audit](t20_audit.json), [E8 selection report](../e8-retrospective-h60-v1/report.md), and [E9 source audit](../e9-retrospective-h60-v1/report.md).",
    ]
    output.mkdir(parents=True, exist_ok=False)
    (output / "t20_audit.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    output_manifest = {
        "audit_id": result["audit_id"],
        "audit_code_sha256": sha256(Path(__file__)),
        "source_lineage": source_lineage,
        "source_lineage_status": source_lineage_status,
        "e1_protocol_sha256": e1_protocol_sha256,
        "artifact_sha256": {name: sha256(output / name) for name in ["report.md", "t20_audit.json"]},
        "e8_manifest_sha256": sha256(e8_manifest_path),
        "e9_manifest_sha256": sha256(e9_manifest_path),
    }
    (output / "manifest.json").write_text(json.dumps(output_manifest, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({"audit_id": result["audit_id"], "status": result["status"],
                      "scenario_count": len(result["scenarios"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
