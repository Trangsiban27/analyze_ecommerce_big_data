"""Re-audit the V6 SHAP batch/API ledger and the displayed value space.

This runner consumes the existing G2 technical fixture only. It does not score
new orders, fit a model, or use test labels to produce evaluation metrics.
"""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))
from v6_development_protocol import validate_source_lineage

DEFAULT_G2 = ROOT / "artifacts/v6/research/g2-serving-parity-fixture-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t12-shap-audit-v1"
GROUP_TOLERANCE = 1e-6
ADDITIVITY_TOLERANCE = 1e-5


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def bundle_digest(bundle_path: Path) -> str:
    names = ("metadata.json", "model.json", "preprocess.json", "threshold.json")
    hashes = {name: sha_file(bundle_path / name) for name in names}
    canonical = json.dumps(hashes, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(canonical).hexdigest()


def run(g2: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")

    g2_manifest_path = g2 / "g2_parity_manifest.json"
    g2_manifest = json.loads(g2_manifest_path.read_text(encoding="utf-8"))
    g2_summary_path = g2 / "g2_parity_summary.json"
    g2_report_path = g2 / "report.md"
    g2_scores_path = g2 / "parity_scores.csv"
    for path, key in (
        (g2_summary_path, "parity_summary_sha256"),
        (g2_report_path, "report_sha256"),
        (g2_scores_path, "parity_scores_sha256"),
    ):
        if sha_file(path) != g2_manifest[key]:
            raise ValueError(f"Upstream G2 artifact hash mismatch: {path.name}")

    summary = json.loads(g2_summary_path.read_text(encoding="utf-8"))
    bundle_path = g2 / "technical_fixture_bundle"
    actual_bundle_hash = bundle_digest(bundle_path)
    if actual_bundle_hash != g2_manifest["technical_fixture_bundle_sha256"]:
        raise ValueError("G2 technical fixture bundle hash mismatch.")
    metadata = json.loads((bundle_path / "metadata.json").read_text(encoding="utf-8"))
    source_lineage = validate_source_lineage(g2_manifest.get("source_lineage"), "G2 manifest")
    if validate_source_lineage(summary.get("source_lineage"), "G2 summary") != source_lineage:
        raise ValueError("G2 summary source lineage differs from its manifest.")
    if validate_source_lineage(metadata.get("source_lineage"), "G2 bundle metadata") != source_lineage:
        raise ValueError("G2 technical bundle source lineage differs from its manifest.")
    expected_model_id = metadata["model_id"]

    required = {
        "order_id", "api_raw_margin", "shap_model_id", "shap_bundle_hash", "shap_space",
        "shap_base_value", "batch_shap_base_value", "shap_base_abs_diff_batch",
        "shap_group_max_abs_diff_batch", "shap_additivity_abs_error", "shap_contributions_json",
    }
    rows: list[dict[str, str]] = []
    with g2_scores_path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("G2 score ledger is missing required SHAP columns.")
        rows.extend(reader)
    if not rows or len(rows) != int(summary["n_api_scored"]):
        raise ValueError("G2 SHAP ledger row count does not match its summary.")
    order_ids = [row["order_id"] for row in rows]
    if len(order_ids) != len(set(order_ids)):
        raise ValueError("G2 SHAP ledger has duplicate order IDs.")

    additivity_errors: list[float] = []
    group_diffs: list[float] = []
    base_diffs: list[float] = []
    model_mismatches = 0
    bundle_mismatches = 0
    space_mismatches = 0
    for row in rows:
        contributions = json.loads(row["shap_contributions_json"])
        if not isinstance(contributions, list) or not contributions:
            raise ValueError("A G2 scored row has no SHAP contributions.")
        model_mismatches += row["shap_model_id"] != expected_model_id
        bundle_mismatches += row["shap_bundle_hash"] != actual_bundle_hash
        space_mismatches += row["shap_space"] != "log_odds"
        base = float(row["shap_base_value"])
        margin = float(row["api_raw_margin"])
        phi_sum = sum(float(item["shap_value"]) for item in contributions)
        additivity_errors.append(abs(base + phi_sum - margin))
        group_diffs.append(float(row["shap_group_max_abs_diff_batch"]))
        base_diffs.append(abs(base - float(row["batch_shap_base_value"])))

    max_additivity = max(additivity_errors)
    max_group_diff = max(group_diffs)
    max_base_diff = max(base_diffs)
    if (model_mismatches or bundle_mismatches or space_mismatches
            or max_additivity > ADDITIVITY_TOLERANCE
            or max_group_diff > GROUP_TOLERANCE
            or max_base_diff > GROUP_TOLERANCE):
        raise ValueError("T12 SHAP lineage, space, or numeric tolerance check failed.")

    api_code = (ROOT / "api/app/ml/commerce_risk.py").read_text(encoding="utf-8")
    admin_ui = (ROOT / "web/src/pages/CommerceAdminPages.tsx").read_text(encoding="utf-8")
    explanation_ui = (ROOT / "web/src/components/ShapExplanationPanel.tsx").read_text(encoding="utf-8")
    order_detail_ui = (ROOT / "web/src/pages/OrderDetailPage.tsx").read_text(encoding="utf-8")
    api_additivity_guard = "abs(shap_base + float(shap_values.sum()) - raw_margin) > 1e-5" in api_code
    admin_space_label = "Giải thích trong không gian log-odds" in admin_ui
    order_detail_space_label = "Không gian SHAP: ${shapSpaceLabel}" in explanation_ui and "shapSpace={" in order_detail_ui
    if not (api_additivity_guard and admin_space_label and order_detail_space_label):
        raise ValueError("API additivity guard or UI SHAP-space label is missing.")

    g2_http = summary.get("api_http_smoke", {})
    single_payload_lineage = bool(
        g2_http.get("model_id_matches") and g2_http.get("bundle_hash_matches")
        and g2_http.get("shap_present") and g2_http.get("order_worker_contract_pass")
    )
    if not single_payload_lineage:
        raise ValueError("G2 API/Order worker single-payload SHAP lineage check is not PASS.")

    output.mkdir(parents=True, exist_ok=False)
    result = {
        "run_id": "v6-t12-shap-audit-r1",
        "status": "PASS_TECHNICAL_FIXTURE",
        "source_lineage": source_lineage,
        "n_rows": len(rows),
        "unique_order_ids": True,
        "model_id": expected_model_id,
        "bundle_hash": actual_bundle_hash,
        "n_model_id_mismatch": int(model_mismatches),
        "n_bundle_hash_mismatch": int(bundle_mismatches),
        "n_shap_space_mismatch": int(space_mismatches),
        "shap_space": "log_odds",
        "group_tolerance": GROUP_TOLERANCE,
        "additivity_tolerance": ADDITIVITY_TOLERANCE,
        "max_grouped_contribution_abs_diff": max_group_diff,
        "max_base_value_abs_diff": max_base_diff,
        "max_additivity_abs_error": max_additivity,
        "api_additivity_guard": api_additivity_guard,
        "single_payload_model_bundle_shap_lineage": single_payload_lineage,
        "admin_ui_labels_log_odds": admin_space_label,
        "order_detail_ui_labels_space_or_unknown": order_detail_space_label,
        "evidence_scope": "G2 technical fixture from G1 DEVELOPMENT_ONLY bundle; audit only, no model fit or metric recomputation",
        "release_gate_status": "PENDING_EVALUATED_BUNDLE_AND_OTHER_G5_CHECKS",
        "test_independence_status": g2_manifest.get("exposure_status", "unknown"),
        "formal_protocol_lock_status": "draft",
        "generated_at_utc": datetime.now(UTC).isoformat(),
    }
    write_json(output / "summary.json", result)

    report = f"""# T12 · SHAP bundle, additivity, and value-space audit

**Kết quả:** PASS trên technical fixture G1 `DEVELOPMENT_ONLY`, với {len(rows):,} dòng SHAP trong ledger G2. Đây là audit lại artifact đã có, không fit model, không tạo score mới và không tính metric test.

| Kiểm tra | Kết quả |
|---|---:|
| SHAP `model_id` lệch bundle | {model_mismatches} |
| SHAP `bundle_hash` lệch bundle | {bundle_mismatches} |
| Không gian khác `log_odds` | {space_mismatches} |
| Sai khác SHAP nhóm tối đa so native batch | {max_group_diff:.12g} (ngưỡng {GROUP_TOLERANCE:g}) |
| Sai khác base value tối đa so native batch | {max_base_diff:.12g} |
| Sai số `base + ΣSHAP = raw margin` tối đa, tính lại từ ledger | {max_additivity:.12g} (ngưỡng {ADDITIVITY_TOLERANCE:g}) |

- API chặn trả SHAP nếu additivity sai quá `1e-5`; response ghép score và SHAP trong cùng payload, mang chung model và bundle. HTTP/Order worker fixture G2 xác nhận payload này được parse.
- Admin risk UI ghi rõ SHAP thuộc log-odds. Order detail UI chuyển tiếp `shap_space` và hiển thị `log_odds`, `probability` hoặc trạng thái chưa khai báo.
- Bundle gốc là `DEVELOPMENT_ONLY`; cohort test `partially_exposed`, protocol `draft`. Vì vậy T12 chưa đạt release gate `EVALUATED_V6` và không phải xác nhận độc lập.

Nguồn ledger và lần chạy batch/API: [G2 report](../g2-serving-parity-fixture-v1/report.md). T12 audit manifest khóa hash nguồn, bundle, API và UI.
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    code_files = (
        "04_ml/run_v6_t12_shap_audit.py",
        "04_ml/run_v6_g2_serving_parity.py",
        "04_ml/v6_development_protocol.py",
        "api/app/ml/commerce_risk.py",
        "api/app/ml/explainers.py",
        "api/app/ml/predictor.py",
        "api/app/services/orders_service.py",
        "web/src/components/ShapExplanationPanel.tsx",
        "web/src/pages/OrderDetailPage.tsx",
        "web/src/pages/CommerceAdminPages.tsx",
    )
    input_hashes = {
        "g2_manifest": sha_file(g2_manifest_path),
        "g2_summary": sha_file(g2_summary_path),
        "g2_report": sha_file(g2_report_path),
        "g2_scores": sha_file(g2_scores_path),
        "technical_fixture_bundle": actual_bundle_hash,
    }
    write_json(output / "manifest.json", {
        "run_id": result["run_id"],
        "status": result["status"],
        "source_lineage": source_lineage,
        "input_sha256": input_hashes,
        "code_sha256": {name: sha_file(ROOT / name) for name in code_files},
        "summary_sha256": sha_file(output / "summary.json"),
        "report_sha256": sha_file(output / "report.md"),
        "grouped_tolerance": GROUP_TOLERANCE,
        "additivity_tolerance": ADDITIVITY_TOLERANCE,
        "research_only": True,
        "no_model_fit_or_test_metric_recomputation": True,
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g2", type=Path, default=DEFAULT_G2)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g2, args.output)


if __name__ == "__main__":
    main()
