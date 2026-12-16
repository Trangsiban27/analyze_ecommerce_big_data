"""Audit the frozen E14 A_core/A_extended cohort and feature-tier contract."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))

from features.contract import validate_feature_contract  # noqa: E402
from v6_development_protocol import validate_source_lineage  # noqa: E402

E14 = ROOT / "artifacts/v6/research/e14-retrospective-h60-v1"
E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1/results"
G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t19-feature-tier-v2"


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


def run(output: Path) -> dict:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite a frozen audit directory: {output}")

    e14_manifest_path = E14 / "e14_manifest.json"
    manifest = load_json(e14_manifest_path)
    summary_path = E14 / "e14_summary.json"
    summary = load_json(summary_path)
    checks: dict[str, bool] = {}

    source_lineage = validate_source_lineage(manifest.get("source_lineage"), "E14 manifest")
    check(validate_source_lineage(summary.get("source_lineage"), "E14 summary") == source_lineage,
          "E14 summary source lineage differs from its manifest")
    g0_manifest = load_json(G0 / "protocol_manifest.json")
    g0_split = load_json(G0 / "split_manifest.json")
    e1_protocol = load_json(E1.parent / "evaluation_protocol.json")
    e1_run = load_json(E1 / "retrospective_run.json")
    g1_protocol = load_json(G1 / "protocol_manifest.json")
    g1_run = load_json(G1 / "development_run.json")
    g1_metadata = load_json(G1 / "xgb_bundle/metadata.json")
    for role, value in (
        ("G0 protocol", g0_manifest.get("source_lineage")),
        ("G0 split manifest", g0_split.get("source_lineage")),
        ("E1 protocol", e1_protocol.get("source_lineage")),
        ("E1 run", e1_run.get("source_lineage")),
        ("G1 protocol", g1_protocol.get("source_lineage")),
        ("G1 run", g1_run.get("source_lineage")),
        ("G1 bundle metadata", g1_metadata.get("source_lineage")),
    ):
        check(validate_source_lineage(value, role) == source_lineage,
              f"{role} source lineage differs from E14")
    check(sha256(G0 / "split_manifest.json") == g0_manifest["artifacts_sha256"]["split_manifest.json"],
          "G0 split manifest hash differs from its protocol")
    check(sha256(G0 / "protocol_manifest.json") == e1_protocol["g0_protocol_sha256"],
          "E1 protocol references a different G0 protocol")
    e1_protocol_sha256 = sha256(E1.parent / "evaluation_protocol.json")
    check(e1_run["evaluation_protocol_sha256"] == e1_protocol_sha256,
          "E1 run record does not match its evaluation protocol")
    check(manifest["evaluation_protocol_sha256"] == e1_protocol_sha256,
          "E14 manifest does not match the E1 evaluation protocol")
    check(manifest["g0_protocol_sha256"] == e1_protocol["g0_protocol_sha256"],
          "E14 manifest references a different G0 protocol")
    check(sha256(G1 / "development_run.json") == e1_protocol["g1_run_sha256"],
          "E1 protocol references a different G1 run")
    check(g1_run["artifact_sha256"] == e1_protocol["g1_artifacts_sha256"],
          "E1 protocol has a different G1 artifact map")
    g1_bundle_files = g1_run["bundle"]["files_sha256"]
    check(e1_protocol["xgb_bundle_files_sha256"] == g1_bundle_files,
          "E1 protocol has a different G1 bundle file map")
    g1_bundle_digest = hashlib.sha256(
        json.dumps(g1_bundle_files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    check(e1_protocol["xgb_bundle_sha256"] == g1_run["bundle"]["bundle_sha256"] == g1_bundle_digest,
          "E1 protocol and G1 run have a different bundle digest")
    check(g1_protocol["ref_g0_protocol_sha256"] == e1_protocol["g0_protocol_sha256"],
          "G1 protocol references a different G0 protocol")
    check(g1_metadata["protocol_manifest_sha256"] == sha256(G1 / "protocol_manifest.json"),
          "G1 bundle metadata references a different protocol")
    for relative, expected in g1_run["artifact_sha256"].items():
        check(sha256(G1 / relative) == expected, f"G1 artifact hash mismatch: {relative}")
    for relative, expected in g1_bundle_files.items():
        check(sha256(G1 / "xgb_bundle" / relative) == expected, f"G1 bundle hash mismatch: {relative}")
    for relative, expected in e1_run["artifact_sha256"].items():
        check(sha256(E1 / relative) == expected, f"E1 artifact hash mismatch: {relative}")
    check(manifest["source_sha256"] == e1_protocol["source_sha256"] == g0_manifest["data_sha256"],
          "E14, E1 and G0 source CSV hash maps differ")
    checks["source_lineage_matches_g0_e1_g1"] = True

    artifact_hashes = manifest["artifact_sha256"]
    for relative, expected in artifact_hashes.items():
        check(sha256(E14 / relative) == expected, f"E14 artifact hash mismatch: {relative}")
    checks["e14_artifact_hashes_match_manifest"] = True

    code_hashes = manifest["code_sha256"]
    code_hash_mismatches = [relative for relative, expected in code_hashes.items()
                            if sha256(ROOT / relative) != expected]
    allowed_pipeline_drift = {
        "04_ml/run_v6_development.py", "04_ml/run_v6_retrospective.py",
        "04_ml/run_v6_e14.py", "04_ml/v6_development_protocol.py",
    }
    check(set(code_hash_mismatches).issubset(allowed_pipeline_drift),
          f"Unexpected E14 feature-path code hash mismatches: {code_hash_mismatches}")
    for relative in ["04_ml/v6_core_data.py", "features/transform.py", "features/calibration.py"]:
        check(sha256(ROOT / relative) == code_hashes[relative], f"E14 feature-path code hash mismatch: {relative}")
    checks["e14_feature_path_code_hashes_match_manifest"] = True

    for name, expected in manifest["source_sha256"].items():
        check(sha256(ROOT / "dataset" / name) == expected, f"E14 source hash mismatch: {name}")
    checks["source_csv_hashes_match_manifest"] = True

    e1_files = {
        "e1_protocol": E1.parent / "evaluation_protocol.json",
        "e1_run": E1 / "retrospective_run.json",
        "e1_predictions": E1 / "test_predictions.parquet",
        "e1_membership": E1 / "test_membership.parquet",
        "g0_protocol": G0 / "protocol_manifest.json",
        "g1_run": G1 / "development_run.json",
        "g1_trials": G1 / "development_trials.json",
    }
    for name, path in e1_files.items():
        check(sha256(path) == manifest["input_hashes"][name], f"E14 input hash mismatch: {name}")
    checks["e14_input_hashes_match_manifest"] = True

    g1_preprocess = load_json(G1 / "xgb_bundle/preprocess.json")
    core_vector_names = g1_preprocess["scenario_a_features"]
    validate_feature_contract(core_vector_names, "A")
    check(len(core_vector_names) == manifest["feature_dimensions"]["a_core"], "A_core vector dimension mismatch")

    availability = pd.read_csv(E14 / "feature_availability.csv")
    core_declared = availability.loc[availability["model_role"].eq("A_core"), "feature"].astype(str).tolist()
    extended_declared = availability.loc[availability["model_role"].eq("A_extended"), "feature"].astype(str).tolist()
    eta_declared = availability.loc[availability["model_role"].eq("ETA ablation only"), "feature"].astype(str).tolist()
    check(len(core_declared) == 8 and len(extended_declared) == 8 and eta_declared == ["est_days"],
          "Feature availability matrix does not match the registered tier contract")
    check(availability.loc[availability["model_role"].eq("A_extended"), "tier"].eq("static_snapshot_assumption").all(),
          "A_extended must retain its static snapshot assumption")
    validate_feature_contract([*core_vector_names, *extended_declared, *eta_declared], "A")
    checks["a_core_exact_vector_and_declared_extensions_pass_scenario_a_contract"] = True

    changes = pd.read_csv(E14 / "feature_changes.csv", dtype=str).fillna("")
    expected_changes = {
        "a_core_to_a_extended": (set(extended_declared), 208),
        "a_core_to_a_core_plus_eta": ({"est_days", "est_days__missing"}, 2),
        "a_extended_to_a_extended_plus_eta": ({"est_days", "est_days__missing"}, 2),
    }
    check(set(changes["comparison"]) == set(expected_changes), "Unexpected E14 feature comparison set")
    for comparison, (added, dimensions) in expected_changes.items():
        row = changes.loc[changes["comparison"].eq(comparison)].iloc[0]
        check(set(filter(None, row["added_raw_features"].split("|"))) == added,
              f"Unexpected added features in {comparison}")
        check(not row["removed_raw_features"], f"Unexpected removed features in {comparison}")
        check(bool(row["test_order_id_set_equal"]), f"Test IDs differ in {comparison}")
        check(int(row["n_added_vector_dimensions"]) == dimensions,
              f"Unexpected vector dimension delta in {comparison}")
    checks["feature_tier_and_eta_ablation_deltas_match_registration"] = True

    predictions = pd.read_parquet(E14 / "test_predictions.parquet")
    check(set(predictions["variant"].unique()) == set(manifest["variant_test_metrics"]),
          "Unexpected prediction variants")
    check(predictions["split"].eq("test").all(), "Expected the frozen E14 test prediction file")
    check(not predictions.duplicated(["variant", "order_id"]).any(), "Duplicate order within variant")
    by_variant = {name: frame.set_index("order_id").sort_index()
                  for name, frame in predictions.groupby("variant", sort=False)}
    reference_ids = by_variant["a_core"].index
    reference_labels = by_variant["a_core"]["y_main"].astype(int)
    for name, frame in by_variant.items():
        check(frame.index.equals(reference_ids), f"Test cohort differs for {name}")
        check(frame["y_main"].astype(int).equals(reference_labels), f"Test labels differ for {name}")
        check(len(frame) == 13_558, f"Unexpected test count for {name}")

    e1_predictions = pd.read_parquet(E1 / "test_predictions.parquet")
    e1_xgb = e1_predictions.loc[
        e1_predictions["model"].eq("xgboost") & e1_predictions["scenario"].eq("primary")
    ].set_index("order_id").sort_index()
    core = by_variant["a_core"]
    check(core.index.isin(e1_xgb.index).all(), "A_core test IDs are missing from E1 XGBoost")
    e1_matched = e1_xgb.reindex(core.index)
    check(core["y_main"].astype(int).equals(e1_matched["y_main"].astype(int)), "A_core test labels differ from E1")
    check((core["raw_score"].sub(e1_matched["raw_score"]).abs() <= 1e-9).all(), "A_core raw scores differ from E1")
    check((core["calibrated_score"].sub(e1_matched["calibrated_score"]).abs() <= 1e-9).all(),
          "A_core calibrated scores differ from E1")
    checks["four_variants_share_test_ids_labels_and_a_core_matches_e1"] = True

    coverage = pd.read_csv(E14 / "cohort_coverage.csv").set_index("split")
    test = coverage.loc["test"]
    check(int(test["n_all"]) == 25_844 and int(test["n_matured"]) == 13_868,
          "E14 test cohort maturity counts differ from the frozen report")
    check(int(test["n_labeled_S_A"]) == len(reference_ids), "E14 test prediction count differs from coverage")
    check(int(test["n_positive"]) == int(reference_labels.sum()), "E14 positive count differs from predictions")
    check(int(test["n_negative"]) == int((reference_labels == 0).sum()), "E14 negative count differs from predictions")
    checks["test_prediction_denominators_match_cohort_coverage"] = True

    check(manifest["formal_protocol_lock_status"] == "draft", "Unexpected protocol lock status")
    check(manifest["test_independence_status"] == "partially_exposed", "Unexpected test independence status")
    check(manifest["tuning_budget"]["test_used_for_selection"] is False, "Test set was used for model selection")
    checks["retrospective_test_boundary_is_preserved"] = True

    result = {
        "audit_id": "v6-t19-feature-tier-contract-v1",
        "status": "PASS_WITH_DOCUMENTED_SCOPE",
        "source_lineage": source_lineage,
        "created_at_local_date": "2026-12-15",
        "timezone": "Asia/Ho_Chi_Minh",
        "source_run_id": manifest["run_id"],
        "test_independence_status": manifest["test_independence_status"],
        "formal_protocol_lock_status": manifest["formal_protocol_lock_status"],
        "code_hash_mismatches_outside_e14_feature_path": code_hash_mismatches,
        "test_counts": {key: int(test[key]) for key in ["n_all", "n_matured", "n_labeled_S_A", "n_positive", "n_negative"]},
        "variant_dimensions": manifest["feature_dimensions"],
        "variant_metrics": manifest["variant_test_metrics"],
        "feature_tier_contract": {
            "a_core_exact_vector_names_source": "G1 xgb_bundle/preprocess.json",
            "a_core_feature_count": len(core_vector_names),
            "a_extended_declared_raw_features": extended_declared,
            "a_extended_assumption": "static_snapshot_assumption; no catalog/location event-time history",
            "eta_role": "sensitivity-only ablation; excluded from main A_core",
            "limitation": "E14 did not persist the expanded A_extended one-hot feature-name vector; tier extensions are checked against the saved availability allowlist, feature-construction code hash, dimensions, and per-order parity artifacts.",
        },
        "ablation_scope": "E14 ETA sensitivity (A_core/A_extended with and without est_days); broader E3 grouped ablation remains P1.",
        "checks": checks,
        "evidence_hashes": {
            "e14_manifest": sha256(e14_manifest_path),
            "g0_protocol": sha256(G0 / "protocol_manifest.json"),
            "g1_protocol": sha256(G1 / "protocol_manifest.json"),
            "g1_run": sha256(G1 / "development_run.json"),
            "g1_bundle_metadata": sha256(G1 / "xgb_bundle/metadata.json"),
            "e14_summary": sha256(summary_path),
            "e14_test_predictions": sha256(E14 / "test_predictions.parquet"),
            "e1_test_predictions": sha256(E1 / "test_predictions.parquet"),
            "g1_a_core_preprocess": sha256(G1 / "xgb_bundle/preprocess.json"),
            "shared_feature_contract": sha256(ROOT / "features/contract.py"),
        },
        "environment": {"python": platform.python_version(), "pandas": pd.__version__},
    }
    check(all(checks.values()), "At least one T19 check did not pass")
    output.mkdir(parents=True, exist_ok=True)
    (output / "t19_audit.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = [
        "# T19 · A_core/A_extended feature-tier audit",
        "",
        "**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for the frozen E14 retrospective run.",
        "",
        f"Run `{manifest['run_id']}` used {len(reference_ids):,} test orders ({int(test['n_positive']):,} positive, {int(test['n_negative']):,} negative) for each of four variants. A_core IDs, labels, raw scores, and calibrated scores match E1 XGBoost. E14 selected candidates on `val_tune`, calibrated on `val_calibrate`, and records `test_used_for_selection=false`.",
        "",
        f"The exact 35-column A_core vector was checked against the shared Scenario A contract. The eight declared A_extended raw additions pass the same contract and are labeled `static_snapshot_assumption`; E14's ETA sensitivity adds `est_days` plus its missing flag, with the same test IDs and a two-column dimension delta. All E14 artifact, source-data, upstream input hashes, and G0/G1/E1 source lineage matched. Feature-path code hashes match. Pipeline code hash differences since E14, if any, are listed in the machine-readable audit: {', '.join(code_hash_mismatches) or 'none'}.",
        "",
        "The frozen E14 run did not persist its expanded A_extended one-hot feature-name list. Its extension contract is therefore verified using the saved availability allowlist, hash-matched feature-construction code, registered dimension changes, and per-order cohort/label parity, rather than a direct replay of every expanded column name. This audit does not claim event-time availability for catalog/location data. The reported ablation is ETA sensitivity; broader E3 grouped ablation remains P1.",
        "",
        "Test exposure remains `partially_exposed` and the formal protocol remains `draft`. This is retrospective engineering evidence, not independent validation or model-release approval.",
        "",
        "See [machine-readable audit](t19_audit.json) and the source [E14 report](../e14-retrospective-h60-v1/report.md).",
    ]
    (output / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    output_manifest = {
        "audit_id": result["audit_id"],
        "audit_code_sha256": sha256(Path(__file__)),
        "source_lineage": source_lineage,
        "artifacts_sha256": {name: sha256(output / name) for name in ["report.md", "t19_audit.json"]},
        "e14_manifest_sha256": sha256(e14_manifest_path),
        "lineage_validator_sha256": sha256(ROOT / "04_ml/v6_development_protocol.py"),
    }
    (output / "manifest.json").write_text(json.dumps(output_manifest, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({"audit_id": result["audit_id"], "status": result["status"],
                      "checks": len(result["checks"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
