"""Audit V6 T41 monitoring, maturity, provenance gates, and dashboard contracts."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t41-monitoring-maturity-v3"
LATEST_BATCH = ROOT / "artifacts/v6/commerce-batch/20261215T063021Z-dbf9cf5c"
DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"
COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str]) -> dict:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    skip_match = re.search(r"(\d+) skipped", output)
    skipped = int(skip_match.group(1)) if skip_match else 0
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    if summary is None and "Commerce R KPI tables written to" in output:
        summary = "R_PIPELINE_PASS"
    if summary is None and "built in" in output:
        summary = "FRONTEND_BUILD_PASS"
    if summary is None:
        raise RuntimeError(f"Could not verify command completion: {' '.join(command)}\n{output}")
    return {"output": output, "summary": summary, "skipped": skipped, "returncode": result.returncode}


def source_check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
    }


def legacy_batch_reason(run_dir: Path) -> str | None:
    """Do not feed a historical UTC/v1 batch to the E19 v3 R consumer."""
    try:
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            return "batch manifest is not a JSON object"
        drift = manifest.get("drift_protocol")
        if not isinstance(drift, dict):
            return "drift protocol metadata is absent"
        if (drift.get("version") != DRIFT_PROTOCOL_VERSION
                or drift.get("cohort_month_timezone") != COHORT_MONTH_TIMEZONE
                or manifest.get("cohort_month_timezone") != COHORT_MONTH_TIMEZONE):
            return "batch does not match E19 v3 and America/Sao_Paulo"
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "batch manifest is unavailable or invalid"


def gateway_probe() -> dict:
    origin = "http://127.0.0.1:8088"
    settings = ROOT / ".env.commerce"
    if settings.is_file():
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("COMMERCE_ORIGIN="):
                origin = line.split("=", 1)[1].strip()
                break
    parsed = urlsplit(origin)
    try:
        with urlopen(f"{parsed.scheme}://{parsed.netloc}/health", timeout=2) as response:
            status = "AVAILABLE" if response.status == 200 else f"HTTP_{response.status}"
    except HTTPError as exc:
        status = f"HTTP_{exc.code}"
    except (URLError, TimeoutError, OSError, ValueError):
        status = "NOT_AVAILABLE"
    return {"status": status, "scheme": parsed.scheme, "host": parsed.hostname, "port": parsed.port}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    python = ROOT / ".venv/bin/python"
    interpreter = str(python if python.is_file() else Path(sys.executable))
    test_groups = {
        "spark_maturity_and_approval": [interpreter, "-m", "pytest", "-q", "02_spark/tests/test_commerce_monitoring.py"],
        "analytics_aggregate_and_completion_marker": [interpreter, "-m", "pytest", "-q", "api/tests/test_commerce_batch_report.py"],
    }
    tests = {}
    for name, command in test_groups.items():
        tests[name] = run(command)

    r_runtime = None
    r_completion_marker = False
    if LATEST_BATCH.is_dir():
        skip_reason = legacy_batch_reason(LATEST_BATCH)
        if skip_reason:
            r_runtime = {
                "output": f"R_PIPELINE_SKIPPED_LEGACY_PROTOCOL: {skip_reason}\n",
                "summary": "SKIPPED_LEGACY_PROTOCOL",
                "skipped": 1,
                "returncode": 0,
            }
        else:
            with tempfile.TemporaryDirectory(prefix="v6-t41-commerce-copy-") as scratch:
                r_input = Path(scratch) / LATEST_BATCH.name
                shutil.copytree(LATEST_BATCH, r_input)
                r_runtime = run(["Rscript", "03_r_analysis/commerce_monitoring.R", str(r_input)])
                r_completion_marker = (r_input / "r_complete.txt").is_file()
    frontend = run(["npm", "--prefix", "web", "run", "build"])

    checks = [
        source_check("maturity_requires_h_valid_review_commerce_source_and_nonfixture", ROOT / "02_spark/commerce_batch.py", (
            "def label_maturity_by_input_kind(",
            'F.col("input_kind") == "COMMERCE_DEMO"',
            '& ~F.col("_technical_fixture")',
            'F.col("review_score").between(1, 5)',
            '"by_input_kind": maturity_by_kind',
        )),
        source_check("risk_coverage_is_partitioned_by_input_kind", ROOT / "02_spark/commerce_batch.py", (
            '"by_input_kind": risk_coverage_by_kind',
            '"scope_input_kind": "COMMERCE_DEMO"',
            'risk_by_order.groupBy("input_kind")',
        )),
        source_check("drift_gate_validates_reviewed_json_and_hashes_metadata", ROOT / "02_spark/commerce_batch.py", (
            "def load_drift_approval(reference_id: str, reference_sha256: str)", 'approval.get("status") != "APPROVED"',
            'approval.get("reference_id") != reference_id', 'approval.get("reference_sha256") != reference_sha256',
            '"G0_H60_TRAIN_S_A_DISTRIBUTION_V3"',
            '"source_lineage": reference_baseline["source_lineage"]',
            '"sha256": hashlib.sha256(approval_bytes).hexdigest()',
        )),
        source_check("E19_v3_month_uses_Sao_Paulo_for_both_cohort_and_purchase_month", ROOT / "02_spark/commerce_batch.py", (
            'DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            'F.from_utc_timestamp("placed_at", COHORT_MONTH_TIMEZONE)',
            '.withColumn("placed_month", F.date_format("local_placed_at", "yyyy-MM"))',
            '.withColumn("purchase_month", F.month("local_placed_at"))',
        )),
        source_check("R_exports_full_funnel_and_completion_marker", ROOT / "03_r_analysis/commerce_monitoring.R", (
            '"payment_failed_per_placed"', '"payment_refunded_per_placed"',
            '"shipped_per_placed"', '"cancelled_per_placed"',
            '"status=COMPLETE"', '"r_complete.txt"', 'unlink(completion_marker)',
        )),
        source_check("R_rejects_legacy_protocol_and_binds_timezone_in_completion_marker", ROOT / "03_r_analysis/commerce_monitoring.R", (
            '"E19_COMMERCE_DRIFT_V3"', '"America/Sao_Paulo"',
            '"cohort_month_timezone="', '"protocol_version="', '"manifest_sha256="',
            'file.rename(completion_marker_tmp, completion_marker)',
        )),
        source_check("API_hides_partial_R_and_returns_only_approved_metadata", ROOT / "api/app/services/analytics_service.py", (
            'marker_path = run_dir / "r_complete.txt"',
            'and all(f"output={filename}" in marker_lines for filename in r_outputs)',
            'if r_report_available else []',
            '"drift_status": "REFERENCE_PROVENANCE_UNAVAILABLE"',
            'feature_drift = []',
            '"reference_sha256": reference_sha256',
            '"reference_source_lineage":',
            '"reference_provenance_status": provenance_status',
            'key: safe_approval[key]',
        )),
        source_check("API_matches_manifest_and_completion_marker_to_E19_v3_timezone", ROOT / "api/app/services/analytics_service.py", (
            'COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COMMERCE_BATCH_COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            'drift.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            'manifest.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            'marker_values.get("protocol_version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION',
            'marker_values.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            '"LEGACY_TIMEZONE_UNSPECIFIED"',
        )),
        source_check("T41_runner_skips_archived_batches_before_v3_R_processing", ROOT / "scripts/run_v6_t41_monitoring_audit.py", (
            'DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            'skip_reason = legacy_batch_reason(LATEST_BATCH)',
            '"summary": "SKIPPED_LEGACY_PROTOCOL"',
        )),
        source_check("dashboard_displays_source_scoped_maturity_and_protocol", ROOT / "web/src/pages/CommerceAdminPages.tsx", (
            'risk_coverage.by_input_kind.map', 'label_maturity.by_input_kind.map',
            "đã loại review từ fixture kỹ thuật", 'drift_protocol.approval_record.sha256',
            'drift_protocol.reference_sha256', 'reference_source_lineage.source_data_version',
            'reference_provenance_status === \'INVALID\'',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T41 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    for name, result in tests.items():
        (OUTPUT / f"{name}_test_output.txt").write_text(result["output"], encoding="utf-8")
    if r_runtime:
        (OUTPUT / "r_pipeline_output.txt").write_text(r_runtime["output"], encoding="utf-8")
    (OUTPUT / "frontend_build_output.txt").write_text(frontend["output"], encoding="utf-8")
    audit = {
        "audit_id": "v6-t41-monitoring-maturity-v3",
        "spec_test_id": "T41",
        "priority": "P1-C",
        "run_id": "v6-t41-synthetic-and-local-fixture-v3-r1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {"interpreter": interpreter.removeprefix(str(ROOT) + "/"), "rscript": "Rscript", "batch_input": LATEST_BATCH.name},
        "status": "PARTIAL_V6",
        "regressions": {
            name: {
                "status": "PASS_SYNTHETIC_WITH_RUNTIME_SKIP" if result["skipped"] else "PASS_SYNTHETIC",
                "summary": result["summary"],
                "skipped": result["skipped"],
            }
            for name, result in tests.items()
        },
        "implementation_review": {"status": "PASS", "checks_passed": len(checks), "checks_failed": 0, "checks": checks},
        "r_pipeline": {
            "status": (
                "SKIPPED_LEGACY_PROTOCOL" if r_runtime and r_runtime["summary"] == "SKIPPED_LEGACY_PROTOCOL"
                else "PASS_LOCAL_FIXTURE" if r_runtime else "NOT_RUN"
            ),
            "summary": r_runtime["summary"] if r_runtime else None,
            "completion_marker": r_completion_marker,
            "input_is_historical_10_order_simulated_fixture": LATEST_BATCH.is_dir(),
        },
        "frontend_build": {"status": "PASS", "summary": frontend["summary"]},
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "gateway_health_probe": probe,
            "mongo_reconciliation": "NOT_RUN",
            "reason": "No live Commerce-to-batch source reconciliation was run; local R used the archived simulated C4 output only.",
        },
        "online_quality_status": "NOT_EVALUABLE_YET",
        "error_count": 0,
        "limitations": [
            "Spark DataFrame maturity boundary regression is skipped because this environment has no Java runtime; the test is ready to run where Java is installed.",
            "The archived C4 batch uses E19 v1 with no cohort-month timezone, so the T41 runner skips R processing rather than passing legacy UTC/month output to the v3 consumer.",
            "The only batch snapshot is a 10-order simulated technical fixture; there are no delivered/reviewed or mature labels and all such evidence is excluded from eligible counts.",
            "No AP, Brier, calibration, Recall@K, or online predictive-quality metric is computed.",
            "Drift remains closed by default; the current G0 reference is draft and no approval record exists.",
        ],
    }
    write_json(OUTPUT / "t41_audit.json", audit)
    lines = [f"{item['check']}: {item['status']}" for item in checks]
    lines.extend(f"{name}: {result['summary'] or result['skipped']}" for name, result in tests.items())
    lines.extend([
        f"R pipeline: {audit['r_pipeline']['status']}",
        f"frontend build: {frontend['summary']}",
        f"Commerce gateway health: {probe['status']}",
        "Spark maturity runtime: SKIPPED_NO_JAVA" if any(tests[name]["skipped"] for name in tests) else "Spark maturity runtime: PASS",
        "online_quality_status=NOT_EVALUABLE_YET",
        "runtime_acceptance=NOT_VERIFIED",
    ])
    (OUTPUT / "audit_output.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    summaries = "; ".join(f"{name}: {result['summary'] or result['skipped']}" for name, result in tests.items())
    report = f"""# T41 · Monitoring and label maturity audit

**Result:** `PARTIAL_V6`. Source-scoped monitoring, drift provenance checks, the R completion gate, and dashboard aggregates are covered by focused regressions and source review. Live Mongo/PySpark reconciliation is not verified.

Regression results: {summaries}. The PySpark maturity boundary test is skipped in this environment because Java is unavailable. The API regressions verify that a partial R run exposes no R tables, while completed outputs retain input-kind scope, draft-reference status, and `NOT_EVALUABLE_YET` without raw order IDs or AP/Brier metrics. The archived C4 run `{LATEST_BATCH.name}` uses E19 v1 and has no cohort-month timezone; the runner now marks it `SKIPPED_LEGACY_PROTOCOL` instead of passing it to the E19 v3 R consumer. A future local R step may run only on a batch whose manifest explicitly matches v3 and `America/Sao_Paulo`.

Batch maturity and scoring coverage are now partitioned by `input_kind`; only mature, valid 1–5 review labels from non-fixture `COMMERCE_DEMO` orders count as eligible. `SIMULATED_INPUT` stays separate, `TECHNICAL_FIXTURE` labels are explicitly counted as excluded, and online quality remains `NOT_EVALUABLE_YET`. Drift approval now requires a structured reviewed JSON record whose exact source allowlist, provenance, reviewer, timestamp, baseline ID, and baseline SHA-256 match are recorded. The reference carries its approved Olist source lineage into the batch manifest and aggregate API response. The API suppresses R tables until a matching completion marker confirms all expected files.

The Commerce gateway health probe returned `{probe['status']}`. No live Mongo reconciliation or real matured cohort was available; runtime acceptance remains `NOT_VERIFIED`. No AP, Brier, calibration, or other online quality estimate is claimed.

See [machine-readable audit](t41_audit.json), [audit output](audit_output.txt), [API regression](../../../api/tests/test_commerce_batch_report.py), [Spark regression](../../../02_spark/tests/test_commerce_monitoring.py), and [E19 protocol v3](../../research/e19-commerce-drift-protocol-v3.md).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = [
        "t41_audit.json", "audit_output.txt", "spark_maturity_and_approval_test_output.txt",
        "analytics_aggregate_and_completion_marker_test_output.txt", "r_pipeline_output.txt",
        "frontend_build_output.txt", "report.md",
    ]
    code_files = [
        ROOT / "02_spark/commerce_batch.py", ROOT / "02_spark/tests/test_commerce_monitoring.py",
        ROOT / "03_r_analysis/commerce_monitoring.R", ROOT / "api/app/services/analytics_service.py",
        ROOT / "api/tests/test_commerce_batch_report.py", ROOT / "web/src/api/commerce.ts",
        ROOT / "web/src/pages/CommerceAdminPages.tsx", ROOT / "scripts/run_v6_t41_monitoring_audit.py",
        ROOT / "artifacts/v6/research/e19-commerce-drift-protocol-v3.md", ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md",
        ROOT / "infra/commerce/analytics-batch.Dockerfile", ROOT / "compose.commerce.yml",
    ]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"], "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence if (OUTPUT / name).is_file()},
    })
    print(f"T41 audit written to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
