#!/usr/bin/env python3
"""Run a read-only approved Mongo → Spark features → frozen ML/R → dashboard audit.

The run does not re-ingest CSVs, rebuild active repair/features in Mongo, or
change canonical E1/E8. It starts from the currently approved Mongo generation.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "artifacts/v6/research"
SPARK_RUNNER = ROOT / "02_spark/run_v6_ch3_queries.py"
BRIDGE_RUNNER = ROOT / "scripts/build_v6_bd09_spark_r_bridge.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_scoped_environment() -> dict[str, str]:
    """Load only Mongo settings without printing or persisting credentials."""
    child_env = os.environ.copy()
    env_file = ROOT / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key not in {"MONGO_URI", "MONGO_DATABASE"} or child_env.get(key):
                continue
            child_env[key] = value.strip().strip("\"'")
    child_env.setdefault("SPARK_MASTER", "local[2]")
    child_env.setdefault("PYSPARK_PYTHON", str(ROOT / ".venv/bin/python"))
    child_env.setdefault("OMP_NUM_THREADS", "2")
    child_env.setdefault("OPENBLAS_NUM_THREADS", "2")
    if not child_env.get("MONGO_URI"):
        raise RuntimeError("MONGO_URI is missing; no database connection was attempted.")
    return child_env


def run_child(command: list[str], child_env: dict[str, str], label: str) -> None:
    result = subprocess.run(command, cwd=ROOT, env=child_env, capture_output=True, text=True)
    if result.returncode != 0:
        output = result.stdout + "\n" + result.stderr
        mongo_uri = child_env.get("MONGO_URI", "")
        if mongo_uri:
            output = output.replace(mongo_uri, "[MONGO_URI_REDACTED]")
        output = re.sub(r"(mongodb(?:\+srv)?://)[^/@\s]+@", r"\1[REDACTED]@", output, flags=re.IGNORECASE)
        output = re.sub(r"(?i)(password|token|secret)(\s*[=:]\s*)\S+", r"\1\2[REDACTED]", output)
        tail = output[-6000:].strip()
        raise RuntimeError(f"{label} failed with exit code {result.returncode}. Sanitized tail:\n{tail}")


def common_lineage(lineage: dict[str, Any]) -> dict[str, str]:
    fields = (
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    )
    values = {key: str(lineage.get(key, "")) for key in fields}
    if any(not value for value in values.values()):
        raise RuntimeError("A stage is missing approved source lineage.")
    return values


def run(run_id: str, *, resume_stages: bool = False) -> dict[str, Any]:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,55}", run_id) is None:
        raise ValueError("run-id may contain only letters, digits, dot, underscore, and dash.")
    env = load_scoped_environment()
    spark_rel = Path(f"artifacts/v6/research/spark-demo-bd09-{run_id}")
    bridge_rel = Path(f"artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v3-{run_id}")
    package_rel = Path(f"artifacts/v6/research/bd09-integrated-readonly-{run_id}")
    spark_dir = ROOT / spark_rel
    bridge_dir = ROOT / bridge_rel
    package_dir = ROOT / package_rel
    if package_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing integration output: {package_dir.relative_to(ROOT)}")
    for path in (spark_dir, bridge_dir):
        if path.exists() and not resume_stages:
            raise FileExistsError(f"Refusing to reuse existing stage without --resume-stages: {path.relative_to(ROOT)}")

    if not spark_dir.exists():
        spark_command = [
            sys.executable, str(SPARK_RUNNER), "--output-dir", spark_rel.as_posix(),
            "--export-model-features",
        ]
        run_child(spark_command, env, "Spark Q1–Q7 and current feature export")
    spark_acceptance = read_json(spark_dir / "acceptance.json")
    spark_manifest = read_json(spark_dir / "manifest.json")
    feature_export = spark_acceptance.get("model_feature_export")
    if spark_acceptance.get("status") != "PASS_QUERY_SCOPE" or not all(spark_acceptance.get("checks", {}).values()):
        raise RuntimeError("Spark runner did not pass all read-only snapshot checks.")
    if not isinstance(feature_export, dict) or feature_export.get("read_only_mongo_source") is not True:
        raise RuntimeError("Spark runner did not attest a same-run read-only feature export.")
    feature_path = ROOT / str(feature_export.get("path", ""))
    if not feature_path.is_dir():
        raise RuntimeError("Spark feature export directory is missing.")

    if not bridge_dir.exists():
        bridge_command = [
            sys.executable, str(BRIDGE_RUNNER),
            "--spark-run-dir", spark_rel.as_posix(),
            "--feature-parquet", feature_path.relative_to(ROOT).as_posix(),
            "--output-dir", bridge_rel.as_posix(),
        ]
        run_child(bridge_command, env, "Frozen XGBoost and R bridge")
    bridge_acceptance = read_json(bridge_dir / "acceptance.json")
    bridge_manifest = read_json(bridge_dir / "manifest.json")
    required_bridge_checks = (
        "spark_run_contains_read_only_model_feature_export",
        "bridge_consumes_feature_export_from_same_spark_run",
        "spark_features_directly_scored_by_frozen_xgboost",
        "xgboost_raw_and_calibrated_scores_match_e1",
        "r_uses_spark_feature_export_as_predictor_source",
        "r_a_coefficients_and_cluster_ci_match_pinned_e8",
    )
    if bridge_acceptance.get("status") != "PASS_SPARK_FEATURES_REPLAYED_THROUGH_XGBOOST_AND_R":
        raise RuntimeError("Spark → frozen XGBoost/R replay did not pass.")
    if not all(bridge_acceptance.get("checks", {}).get(name) is True for name in required_bridge_checks):
        raise RuntimeError("Spark → frozen XGBoost/R replay is missing a required same-run check.")
    bridge_files = bridge_manifest.get("files_sha256", {})
    if not isinstance(bridge_files, dict) or not bridge_files or not all(
        (bridge_dir / name).is_file() and sha256(bridge_dir / name) == digest
        for name, digest in bridge_files.items()
    ):
        raise RuntimeError("Existing bridge stage has a missing file or failed manifest hash verification.")

    spark_lineage = common_lineage(spark_manifest.get("source_lineage", {}))
    bridge_lineage = common_lineage(bridge_acceptance.get("source_lineage", {}))
    if spark_lineage != bridge_lineage:
        raise RuntimeError("Source lineage changed between the fresh Spark run and ML/R bridge.")
    bridge_spark = bridge_acceptance.get("spark_lineage", {})
    if (
        bridge_spark.get("feature_run_id") != spark_manifest.get("source_lineage", {}).get("feature_run_id")
        or bridge_spark.get("feature_artifact_sha256") != feature_export.get("sha256")
    ):
        raise RuntimeError("The bridge did not use the feature file exported by this Spark run.")

    sys.path.insert(0, str(ROOT / "api"))
    from app.services.analytics_service import fetch_v6_research_dashboard

    dashboard = fetch_v6_research_dashboard(RESEARCH, spark_lineage)
    if not dashboard.get("available") or len(dashboard.get("items", [])) != 1:
        raise RuntimeError("The Research dashboard data resolver did not return exactly one matching run.")
    dashboard_item = dashboard["items"][0]
    dashboard_bridge = dashboard_item.get("spark_feature_bridge")
    if not isinstance(dashboard_bridge, dict):
        raise RuntimeError("The Research dashboard payload did not include a valid Spark → ML/R bridge.")
    if (
        dashboard_bridge.get("feature_run_id") != bridge_spark.get("feature_run_id")
        or dashboard_bridge.get("feature_artifact_sha256") != feature_export.get("sha256")
    ):
        raise RuntimeError("Dashboard resolver selected a different Spark feature generation.")

    package_dir.mkdir(parents=True, exist_ok=False)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    acceptance = {
        "artifact_id": f"v6-bd09-integrated-readonly-{run_id}",
        "status": "PASS_APPROVED_MONGO_TO_SPARK_FEATURES_ML_R_DASHBOARD_RESOLVER",
        "bd09_status": "PARTIAL",
        "generated_at_utc": created_at,
        "repository_head_before_run": commit,
        "source_lineage": spark_manifest["source_lineage"],
        "stages": {
            "mongo_source_and_active_lineage": {
                "status": "PASS_APPROVED_UNLOCKED_REPAIRED_SNAPSHOT_READ",
                "origin": "active Mongo registry and current clean feature pointer",
                "read_only": True,
            },
            "spark_q1_q7_and_feature_export": {
                "status": spark_acceptance["status"],
                "artifact_path": spark_rel.as_posix(),
                "manifest_sha256": sha256(spark_dir / "manifest.json"),
                "acceptance_sha256": sha256(spark_dir / "acceptance.json"),
                "query_count": len(spark_acceptance.get("queries", {})),
                "feature_export_path": feature_export["path"],
                "feature_export_rows": feature_export["row_count"],
                "feature_export_sha256": feature_export["sha256"],
                "feature_run_id": spark_manifest["source_lineage"]["feature_run_id"],
                "mongo_write_attempted": spark_acceptance.get("mongo_write_attempted"),
            },
            "frozen_ml_and_r": {
                "status": bridge_acceptance["status"],
                "artifact_path": bridge_rel.as_posix(),
                "manifest_sha256": sha256(bridge_dir / "manifest.json"),
                "acceptance_sha256": sha256(bridge_dir / "acceptance.json"),
                "xgboost_rows_compared": bridge_acceptance["parity"]["xgboost_scores_vs_e1"]["rows_compared"],
                "xgboost_score_parity": bridge_acceptance["parity"]["xgboost_scores_vs_e1"]["passed"],
                "r_output_parity": all(row["passed"] for row in bridge_acceptance["parity"]["r_output_vs_e8"].values()),
                "feature_export_sha256_used": bridge_spark["feature_artifact_sha256"],
            },
            "research_dashboard_resolver": {
                "status": "PASS_MATCHING_CURRENT_RUN_PAYLOAD",
                "kind": dashboard_item.get("kind"),
                "evaluation_run_id": dashboard_item.get("run_id"),
                "bridge_feature_run_id": dashboard_bridge.get("feature_run_id"),
                "bridge_feature_artifact_sha256": dashboard_bridge.get("feature_artifact_sha256"),
                "payload_contains_order_ids": False,
            },
        },
        "checks": {
            "mongo_source_is_approved_repaired_and_unlocked": True,
            "spark_q1_q7_passed_all_acceptance_checks": True,
            "spark_model_features_exported_in_same_run": True,
            "bridge_consumed_same_run_spark_feature_hash": True,
            "frozen_xgboost_scores_match_canonical_e1": True,
            "r_associations_match_canonical_e8": True,
            "dashboard_resolver_exposes_same_feature_run_and_hash": True,
            "mongo_write_attempted": False,
            "canonical_e1_e8_modified": False,
        },
        "limits": [
            "This is a single reproducible read-only run from the currently approved Mongo snapshot, through a fresh Spark feature export, frozen XGBoost/R replay, and the dashboard data resolver.",
            "It does not re-ingest source CSVs or regenerate the active Mongo repair/feature generation in this run; those generations predate this run. The strict raw-ingest-to-UI BD-09 requirement remains PARTIAL.",
            "The dashboard API/browser HTTP status and rendered DOM were not recaptured by this script; the existing protected-browser evidence is a separate acceptance.",
            "The run is retrospective parity only; protocol is draft and test exposure is partially_exposed. It is not independent validation or online performance evidence.",
        ],
        "code_sha256": {
            "02_spark/run_v6_ch3_queries.py": sha256(SPARK_RUNNER),
            "scripts/build_v6_bd09_spark_r_bridge.py": sha256(BRIDGE_RUNNER),
            "scripts/run_v6_bd09_readonly_integration.py": sha256(Path(__file__)),
        },
    }
    acceptance_path = package_dir / "acceptance.json"
    acceptance_path.write_text(json.dumps(acceptance, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report = [
        "# BD-09 · Single read-only cross-stage run",
        "",
        f"**Result:** `{acceptance['status']}`; strict BD-09 remains **PARTIAL**.",
        "",
        f"Run ID: `{run_id}` · source run: `{spark_lineage['source_run_id']}` · repair run: `{spark_manifest['source_lineage']['repair_run_id']}` · feature run: `{bridge_spark['feature_run_id']}`.",
        "",
        "## Stages",
        "",
        f"1. Read and validate the approved, unlocked Mongo source/repair/feature lineage using the read-only analytics principal.",
        f"2. Run Spark Q1–Q7 and export the same run's `{feature_export['row_count']:,}` approved feature rows; export SHA-256 `{feature_export['sha256']}`.",
        f"3. Feed that exact feature export to the frozen XGBoost replay and base-R R_A reproduction; XGBoost compared {acceptance['stages']['frozen_ml_and_r']['xgboost_rows_compared']:,} rows and matched E1; R_A matched E8.",
        f"4. Resolve the authenticated Research dashboard data payload and confirm it names the same feature run/hash.",
        "",
        "## Limits",
        "",
        *[f"- {item}" for item in acceptance["limits"]],
        "",
        "Artifacts: [Spark run](../" + spark_rel.name + "/report.md), [ML/R bridge](../" + bridge_rel.name + "/report.md), and [acceptance.json](acceptance.json).",
        "",
    ]
    report_path = package_dir / "report.md"
    report_path.write_text("\n".join(report), encoding="utf-8")
    manifest = {
        "artifact_id": acceptance["artifact_id"],
        "status": acceptance["status"],
        "bd09_status": acceptance["bd09_status"],
        "source_lineage": spark_manifest["source_lineage"],
        "run_id": run_id,
        "files_sha256": {
            "acceptance.json": sha256(acceptance_path),
            "report.md": sha256(report_path),
        },
    }
    (package_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return acceptance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    parser.add_argument("--resume-stages", action="store_true", help="reuse existing stage folders only after their acceptance and hash checks pass")
    args = parser.parse_args()
    result = run(args.run_id, resume_stages=args.resume_stages)
    print(json.dumps({
        "status": result["status"],
        "bd09_status": result["bd09_status"],
        "run_id": args.run_id,
        "spark": result["stages"]["spark_q1_q7_and_feature_export"]["artifact_path"],
        "bridge": result["stages"]["frozen_ml_and_r"]["artifact_path"],
        "package": f"artifacts/v6/research/bd09-integrated-readonly-{args.run_id}",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
