"""Run synthetic V6 T39 research/Commerce isolation regressions and record evidence."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t39-research-commerce-isolation-v2"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_check(
    name: str,
    path: Path,
    fragments: tuple[str, ...],
    forbidden_fragments: tuple[str, ...] = (),
) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    present_forbidden = [fragment for fragment in forbidden_fragments if fragment in source]
    return {
        "check": name,
        "status": "PASS" if not missing and not present_forbidden else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
        "forbidden_fragments_present": present_forbidden,
    }


def run(command: list[str]) -> tuple[str, str]:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError(f"Could not read pytest summary.\n{output}")
    return output, summary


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
        "checkout_api": [interpreter, "-m", "pytest", "-q", "api/tests/test_commerce_risk.py", "api/tests/test_feature_contract.py"],
        "research_ml": [interpreter, "-m", "pytest", "-q", "04_ml/tests/test_t39_research_isolation.py", "04_ml/tests/test_v6_development.py", "04_ml/tests/test_ml_prep.py"],
        "spark_source": [interpreter, "-m", "pytest", "-q", "02_spark/tests/test_repair.py", "-k", "resolve_variant_and_orders_collection"],
    }
    test_results: dict[str, dict] = {}
    for group, command in test_groups.items():
        output, summary = run(command)
        test_results[group] = {"output": output, "summary": summary}

    checks = [
        source_check("spark_research_source_allowlist", ROOT / "02_spark/features.py", (
            'if database != "olist":',
            "database=MONGO_DATABASE",
            'resolved_orders not in {"orders", "clean_orders"}',
            "Research feature extraction only accepts Olist orders or clean_orders.",
        )),
        source_check("split_builder_rejects_non_olist_source_and_provenance", ROOT / "04_ml/make_splits.py", (
            'OLIST_SOURCE_LABELS = frozenset({"orders", "clean_orders"})',
            'if source_label not in OLIST_SOURCE_LABELS:',
            'missing = values.isna() | values.astype("string").str.strip().eq("")',
            'systems - {"olist"}',
            'collections - OLIST_SOURCE_LABELS',
            'collections != {expected_collection}',
            '_validate_olist_source(primary_df, "Primary", expected_collection=source_label)',
            '_validate_olist_source(companion_df, "Companion", expected_collection=companion_source)',
        )),
        source_check("split_cli_preserves_and_validates_parquet_provenance", ROOT / "04_ml/make_splits.py", (
            'def read_split_source(',
            'expected_collection: str,',
            'columns = ["order_id", "review_score", "source_collection"]',
            'expected_collection=source_name,',
            'expected_collection=companion_source,',
        )),
        source_check("development_preflight_pins_source_file_hashes", ROOT / "04_ml/v6_development_protocol.py", (
            'for file, recorded_hash in draft["data_sha256"].items():',
            'if sha_file(source / file) != recorded_hash:',
            'Source hash mismatch:',
        )),
        source_check("research_api_uses_olist_namespace", ROOT / "docker-compose.yml", (
            "MONGO_DATABASE: olist",
            "/data/db",
            "/olist?authSource=olist",
        )),
        source_check("commerce_services_use_separate_database_namespaces", ROOT / "compose.commerce.yml", (
            "commerce_orders?replicaSet=commerce",
            "commerce_payments?replicaSet=commerce",
            "commerce_catalog?replicaSet=commerce",
        )),
        source_check("commerce_analytics_api_uses_external_olist_mongo", ROOT / "compose.commerce.yml", (
            "MONGO_URI: ${ANALYTICS_MONGO_URI:?Run scripts/configure_olist_mongo.py}",
            "ANALYTICS_MONGO_URI",
        )),
        source_check("commerce_bootstrap_removes_legacy_olist_reader", ROOT / "infra/commerce/users.js", (
            'legacyOlistDb.dropUser("analytics_service");',
        ), (
            '"analytics_service", "olist", process.env.ANALYTICS_DB_PASSWORD, "read"',
        )),
        source_check("commerce_principals_are_scoped_to_commerce_roles", ROOT / "infra/commerce/users.js", (
            '"order_service", "commerce_orders"',
            'resource: {db: "commerce_orders", collection: "risk_assessments"}',
        )),
        source_check("research_analytics_user_uses_custom_allowlist_role", ROOT / "infra/mongo/10-analytics-user.js", (
            'const analyticsReaderRole = "olist_analytics_reader";',
            '{resource: {db: databaseName, collection: ""}, actions: ["listCollections"]}',
            'actions: ["find", "listIndexes"]',
            'analyticsDb.updateUser(username, {roles: [{role: analyticsReaderRole, db: databaseName}]});',
        )),
        source_check("checkout_schema_and_feature_contract_reject_post_purchase_inputs", ROOT / "api/app/ml/commerce_risk.py", (
            'model_config = ConfigDict(extra="forbid")',
            'validate_feature_contract(features, "A")',
        )),
        source_check("e18_compatibility_reader_fails_on_post_purchase_fields", ROOT / "04_ml/run_v6_e18_lite.py", (
            "POST_ORDER_FIELDS = {", 'if forbidden_fields:',
            'name.startswith(POST_ORDER_PREFIXES)',
            "ALLOWED_SNAPSHOT_FIELDS = frozenset(REQUIRED_SNAPSHOT)",
            'unsupported_fields |= set(payload) - ALLOWED_SNAPSHOT_FIELDS - POST_ORDER_FIELDS',
            'OrderPlaced snapshots contain post-purchase fields:',
            'OrderPlaced snapshots contain unsupported fields:',
        )),
        source_check("regressions_cover_mixed_sources_source_tampering_and_outcome_leakage", ROOT / "04_ml/tests/test_t39_research_isolation.py", (
            "test_research_split_builder_rejects_commerce_rows_when_source_metadata_is_present",
            '"order_id": ["O-1", "C-1"]',
            '"missing source_system"',
            '"answer_timestamp", "Y_main"',
            '"label_sens", "label_available_at"',
            '"eligible_a", "snapshot_ts", "payments", "payment_sequential"',
            "test_split_source_reader_preserves_and_checks_parquet_provenance",
            "test_split_builder_rejects_primary_collection_mismatch_or_mixing",
            "test_split_builder_rejects_wrong_companion_collection",
            '"label_future", "review_future"',
            '"payment_outcome", "payments_outcome", "low_score_future"',
            "test_e18_compatibility_reader_rejects_post_purchase_outcomes",
            "test_e18_compatibility_reader_rejects_unrecognized_payload_fields",
            '"unrecognized_payload_key"',
        )),
        source_check("source_hash_tampering_has_direct_regression", ROOT / "04_ml/tests/test_v6_development.py", (
            "test_prepare_development_rejects_source_file_changed_after_g0_hash",
            "Source hash mismatch: olist_orders_dataset.csv",
        )),
        source_check("spark_database_override_has_direct_regression", ROOT / "02_spark/tests/test_repair.py", (
            'resolve_variant_and_orders_collection("orders", database="commerce_orders")',
            'match="olist database"',
        )),
        source_check("api_regressions_reject_checkout_labels_and_tainted_bundle", ROOT / "api/tests/test_commerce_risk.py", (
            "test_checkout_rejects_post_purchase_labels_and_outcomes",
            '"review_score": 1', '"payment_status": "SUCCEEDED"',
            '"delivered_at": "2025-11-22T00:00:00Z"',
            "test_bundle_with_post_purchase_feature_is_unservable",
            '"status": "UNAVAILABLE", "reason_code": "BUNDLE_MISMATCH"',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T39 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    for group, result in test_results.items():
        (OUTPUT / f"{group}_test_output.txt").write_text(result["output"], encoding="utf-8")
    audit_lines = [f"{item['check']}: {item['status']}" for item in checks]
    audit_lines.extend(f"{group}_regression: PASS ({result['summary']})" for group, result in test_results.items())
    audit_lines.extend([
        "fixture: synthetic mixed-source Parquets and collection mismatch/mixing; altered source hash; 18 post-order aliases/prefixes and 6 unsupported payload fields",
        f"fixture_sha256: {sha256(ROOT / '04_ml/tests/test_t39_research_isolation.py')}",
        f"gateway_health_probe: {probe['status']}",
        "runtime_database_cohort_reconciliation: NOT_RUN",
        "persistence: tests use temporary directories and in-memory fixtures; no Commerce/Mongo rows written",
    ])
    (OUTPUT / "audit_output.txt").write_text("\n".join(audit_lines) + "\n", encoding="utf-8")

    audit = {
        "audit_id": "v6-t39-research-commerce-isolation-audit-v2",
        "spec_test_id": "T39",
        "priority": "P0-C",
        "run_id": "v6-t39-synthetic-isolation-r2",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {"interpreter": interpreter.removeprefix(str(ROOT) + "/"), "persistence": "temporary/in-memory only"},
        "fixture": {"mixed_source_rows": 2, "commerce_companion_rows": 1, "post_purchase_fields_parameterized": 18,
                     "unsupported_payload_fields_parameterized": 6},
        "fixture_sha256": sha256(ROOT / "04_ml/tests/test_t39_research_isolation.py"),
        "status": "PARTIAL_V6",
        "regressions": {
            group: {"status": "PASS_SYNTHETIC", "summary": result["summary"],
                    "test_output_sha256": sha256(OUTPUT / f"{group}_test_output.txt")}
            for group, result in test_results.items()
        },
        "implementation_review": {"status": "PASS", "checks_passed": len(checks), "checks_failed": 0, "checks": checks},
        "covered_acceptance_conditions": {
            "spark_collection_limited_to_olist_orders": "PASS_SYNTHETIC",
            "split_builder_rejects_commerce_label_and_explicit_mixed_provenance": "PASS_SYNTHETIC",
            "split_cli_preserves_and_validates_exact_primary_and_companion_source_collection": "PASS_SYNTHETIC",
            "companion_split_source_validated": "PASS_SYNTHETIC",
            "g0_source_hash_tampering_rejected": "PASS_SYNTHETIC",
            "checkout_and_e18_reject_post_purchase_outcomes": "PASS_SYNTHETIC",
            "post_purchase_bundle_rejected": "PASS_SYNTHETIC",
            "database_principal_separation_source_review": "PASS",
            "live_database_and_cohort_reconciliation": "NOT_VERIFIED",
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {"status": "NOT_RUN", "gateway_health_probe": probe,
                          "reason": "Synthetic regressions do not reconcile live Commerce collections against Olist research cohort inputs."},
        "error_count": 0,
        "limitations": [
            "The production split CLI requires the Spark source_collection column and checks that primary and companion Parquets contain only their expected collection; direct build_splits callers may omit optional provenance columns, so pinned G0 source hashes and approved pipeline inputs remain important.",
            "The checkout and E18 tests establish field-contract rejection, not prediction quality or production deployment behavior.",
            "No MongoDB or Commerce gateway data was mutated or reconciled in this audit.",
        ],
    }
    write_json(OUTPUT / "t39_audit.json", audit)

    summaries = "; ".join(f"{group}: {result['summary']}" for group, result in test_results.items())
    report = f"""# T39 · Research–Commerce data isolation audit

**Result:** `PARTIAL_V6` — source guards and synthetic leakage regressions pass; live database/cohort reconciliation remains unverified.

Regression groups passed: {summaries}. The split CLI now reads `source_collection` from both primary and companion Parquets and checks each against its expected raw/clean collection; a synthetic Commerce Parquet, a mismatched collection, or a mixed raw/clean file is rejected before split membership is assigned. Direct split-builder tests also reject missing, mixed, or Commerce provenance. Spark research feature extraction accepts only the Olist database and `orders`/`clean_orders` collections. G0 development preflight rejects a source CSV whose bytes differ from the pinned manifest hash.

Checkout API tests reject review labels, payment outcomes and actual delivery/status fields with HTTP 422 and no score/SHAP response. A model bundle that introduces `review_score` is unavailable. The E18 compatibility reader rejects post-purchase keys, prefix-matched label/review/payment aliases, and every payload key outside the allowed `OrderPlaced` v1 snapshot schema. Compose and Mongo principal source checks confirm that Commerce Analytics uses the external `ANALYTICS_MONGO_URI`, the Commerce bootstrap removes the unused legacy `analytics_service@olist` account, and the standalone Olist user uses its custom allowlist-only role.

The local Commerce gateway health probe returned `{probe['status']}`. No live MongoDB cohort/source reconciliation was run; no persistent rows were modified. T39 remains `PARTIAL_V6` with runtime `NOT_VERIFIED`.

See [machine-readable audit](t39_audit.json), [audit output](audit_output.txt), grouped pytest logs, and [T39 regressions](../../../04_ml/tests/test_t39_research_isolation.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t39_audit.json", "audit_output.txt", "checkout_api_test_output.txt", "research_ml_test_output.txt",
                "spark_source_test_output.txt", "report.md"]
    code_files = [ROOT / "02_spark/features.py", ROOT / "04_ml/make_splits.py", ROOT / "04_ml/run_v6_e18_lite.py",
                  ROOT / "02_spark/tests/test_repair.py", ROOT / "04_ml/v6_development_protocol.py", ROOT / "04_ml/tests/test_t39_research_isolation.py",
                  ROOT / "04_ml/tests/test_v6_development.py", ROOT / "api/tests/test_commerce_risk.py",
                  ROOT / "scripts/run_v6_t39_research_commerce_isolation_audit.py", SPEC,
                  ROOT / "docker-compose.yml", ROOT / "compose.commerce.yml", ROOT / "infra/commerce/users.js",
                  ROOT / "infra/mongo/10-analytics-user.js"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"], "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T39 {audit['status']}: {summaries}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
