"""Re-audit V6 risk-ranking comparator, cursor, filter, and HTTP fixture evidence."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "artifacts/v6/research"
FIXTURE_REPORT = RESEARCH / "g2-w2-fixture-http-v1/report.md"
LIVE_REPORT = RESEARCH / "g2-w2-http-check-v1/report.md"
SERVICE_PATH = ROOT / "api/app/services/orders_service.py"
TEST_PATH = ROOT / "api/tests/test_risk_cursor.py"
FIXTURE_BASE_COMMIT = "99381e7"
DEFAULT_OUTPUT = RESEARCH / "g0-t22-risk-ranking-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def function_source(source: str, function_names: tuple[str, ...]) -> dict[str, str]:
    tree = ast.parse(source)
    found: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in function_names:
            found[node.name] = ast.get_source_segment(source, node) or ""
    return found


def validate_fixture_code_stability(current_source: str) -> dict:
    historical = subprocess.run(
        ["git", "show", f"{FIXTURE_BASE_COMMIT}:api/app/services/orders_service.py"],
        cwd=ROOT, check=True, capture_output=True, text=True, timeout=20,
    ).stdout
    ranking_functions = ("risk_sort_context", "build_keyset_condition", "list_orders", "stream_orders_csv")
    previous_functions = function_source(historical, ranking_functions)
    current_functions = function_source(current_source, ranking_functions)
    check(set(previous_functions) == set(ranking_functions), "Historical ranking functions are incomplete")
    check(set(current_functions) == set(ranking_functions), "Current ranking functions are incomplete")
    changed = [name for name in ranking_functions if previous_functions[name] != current_functions[name]]
    check(not changed, f"Risk-ranking implementation changed since HTTP fixture: {changed}")
    return {
        "fixture_base_commit": FIXTURE_BASE_COMMIT,
        "ranking_functions_unchanged_since_fixture": list(ranking_functions),
        "order_detail_lineage_changes_do_not_modify_ranking_functions": True,
    }


def run_focused_tests() -> dict:
    command = [sys.executable, "-m", "pytest", "-q", "api/tests/test_risk_cursor.py"]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=120)
    output = (completed.stdout + completed.stderr).strip()
    check(completed.returncode == 0, f"T22 cursor regression failed:\n{output}")
    match = re.search(r"(\d+) passed", output)
    check(match is not None and int(match.group(1)) == 2, f"Unexpected cursor test result:\n{output}")
    return {"command": " ".join(command), "result": output.splitlines()[-1], "passed": int(match.group(1))}


def run(output: Path) -> dict:
    fixture_report = FIXTURE_REPORT.read_text(encoding="utf-8")
    live_report = LIVE_REPORT.read_text(encoding="utf-8")
    current_source = SERVICE_PATH.read_text(encoding="utf-8")

    required_fixture_evidence = [
        "[F001,F002]`, `[F003,F004]`, `[F005,F006]`, `[F007]",
        "F002` trước `F003` theo `order_id ASC",
        "`F006` trả điểm và alert null",
        "F006` và `F007` ở cuối",
        "`F008` bị loại",
        "`7 / 5`",
        "ID trùng hoặc thiếu trong quần thể đã lọc",
        "HTTP `400`",
        "2 passed",
    ]
    check(all(evidence in fixture_report for evidence in required_fixture_evidence),
          "T22 fixture report does not document every expected ranking/cursor case")
    check("browser" in fixture_report.lower() and "chưa kiểm tra giao diện" in fixture_report,
          "T22 browser limitation is not disclosed")
    check("T22 PASS" in live_report and "LEGACY_RUN" in live_report and "HTTP một phần" in live_report,
          "Live W2 report boundary is not disclosed")

    risk_cursor_source = function_source(current_source, ("build_keyset_condition",))["build_keyset_condition"]
    list_source = function_source(current_source, ("list_orders",))["list_orders"]
    check('"__risk_sort_score": -1, "order_id": 1' in list_source,
          "Current list aggregation does not rank risk descending with order_id ascending tie-break")
    check('"__risk_sort_score": None' in risk_cursor_source and '"order_id": {"$gt": last_id}' in risk_cursor_source,
          "Current null cursor does not advance by order_id")
    check('"filter_hash": hashlib.sha256' in current_source and "cursor_risk_version != risk_version" in risk_cursor_source,
          "Risk cursor is not bound to filters and selected model lineage")
    check('"$cond": [score_matches_version, "$risk_score", None]' in list_source,
          "Scores with stale or incomplete lineage are not sorted as null")
    check('"$in": [1, 2, 4, 5]' in current_source,
          "M0 selectable population does not exclude 3-star reviews")

    code_stability = validate_fixture_code_stability(current_source)
    tests = run_focused_tests()

    result = {
        "audit_id": "v6-t22-risk-ranking-audit-v1",
        "status": "PASS_TECHNICAL_FIXTURE",
        "created_at_local_date": "2026-12-16",
        "timezone": "Asia/Ho_Chi_Minh",
        "fixture": {
            "orders": 8,
            "pages": [["T22-F001", "T22-F002"], ["T22-F003", "T22-F004"],
                      ["T22-F005", "T22-F006"], ["T22-F007"]],
            "effective_scores": [0.99, 0.9, 0.9, 0.8, 0.7, None, None],
            "tie_break": "order_id ASC",
            "stale_lineage_score": "null, after valid scored orders",
            "null_last": True,
            "M0_excludes_three_star": True,
            "total_matching": 7,
            "risk_scored_matching": 5,
            "duplicates_or_missing_ids": 0,
            "changed_filter_cursor_http_status": 400,
            "model_id": "t22-fixture-m0",
            "evidence": "TECHNICAL_FIXTURE",
        },
        "code_stability": code_stability,
        "focused_regression": tests,
        "live_http_evidence": {
            "pages": 2,
            "rows_per_page": 5,
            "filter_preserved": True,
            "duplicate_ids": 0,
            "scored_population": 37_080,
            "model_evidence": "LEGACY_RUN",
            "scope": "Supplemental live HTTP check; it lacks tie/null fixture data and does not replace the isolated technical fixture.",
        },
        "browser_acceptance": "pending",
        "release_boundary": {
            "risk_model_fixture": "TECHNICAL_FIXTURE",
            "production_model_evidence": "LEGACY_RUN",
            "bundle_evaluated_v6": False,
            "protocol_status": "draft",
            "test_independence_status": "partially_exposed",
        },
        "checks": {
            "fixture_covers_tie_null_stale_lineage_filter_and_m0_population": True,
            "current_ranking_functions_match_fixture_revision": True,
            "risk_cursor_regression_passed": tests["passed"] == 2,
            "live_http_scope_and_browser_limit_recorded": True,
        },
        "evidence_hashes": {
            "fixture_http_report": sha256(FIXTURE_REPORT),
            "live_http_report": sha256(LIVE_REPORT),
            "orders_service": sha256(SERVICE_PATH),
            "risk_cursor_tests": sha256(TEST_PATH),
        },
        "environment": {"python": platform.python_version()},
    }
    check(all(result["checks"].values()), "At least one T22 check failed")

    report = [
        "# T22 · Risk ranking and cursor audit",
        "",
        "**Result:** `PASS_TECHNICAL_FIXTURE` for the API; browser and evaluated-release acceptance remain open.",
        "",
        "The isolated HTTP fixture traversed four pages: `[F001,F002]`, `[F003,F004]`, `[F005,F006]`, `[F007]`. It verified descending risk score, `order_id ASC` for the 0.90 tie across the page boundary, null-last, and demotion of F006's stale-lineage score to null. The M0 population excluded the 3-star F008; filtering returned `total_matching=7` and `risk_scored_matching=5`. Cursor reuse after changing the filter returned HTTP 400, with no duplicate or missing IDs.",
        "",
        "The ranking and cursor functions in the current service match their source at fixture base commit `99381e7`; later order-detail lineage edits did not change these functions. Re-running `api/tests/test_risk_cursor.py` produced `2 passed`.",
        "",
        "A separate live HTTP check traversed two pages of five filtered rows and preserved lineage, but its production rows are labeled `LEGACY_RUN` and contain no tie/null cases. The isolated fixture is the acceptance evidence for those cases. Browser W2 acceptance is still pending, and this fixture does not certify an `EVALUATED_V6` bundle or independent test performance.",
        "",
        "See the [machine-readable audit](t22_audit.json), [isolated HTTP fixture](../g2-w2-fixture-http-v1/report.md), and [live HTTP check](../g2-w2-http-check-v1/report.md).",
    ]
    output.mkdir(parents=True, exist_ok=True)
    (output / "t22_audit.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    manifest = {
        "audit_id": result["audit_id"],
        "audit_code_sha256": sha256(Path(__file__)),
        "artifact_sha256": {name: sha256(output / name) for name in ["report.md", "t22_audit.json"]},
        "evidence_hashes": result["evidence_hashes"],
        "fixture_base_commit": FIXTURE_BASE_COMMIT,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({"audit_id": result["audit_id"], "status": result["status"],
                      "tests_passed": result["focused_regression"]["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
