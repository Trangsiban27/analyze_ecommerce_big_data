"""Re-run the V6 legacy test-exposure audit without reading test labels/scores."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))

from audit_v6 import ORDERS, PURCHASE  # noqa: E402
from v6_development_protocol import validate_source_lineage  # noqa: E402
from v6_exposure import audit_exposure, hash_ids, sha_file  # noqa: E402

DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_SOURCE = ROOT / "dataset"
DEFAULT_LEGACY = ROOT / "04_ml/output"
DEFAULT_CLEAN_FEATURES = ROOT / "02_spark/output/order_features_clean_orders.parquet"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t18-test-exposure-v1"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(g0: Path, source: Path, legacy: Path, clean_features: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")

    protocol = load_json(g0 / "protocol_manifest.json")
    for name, digest in protocol["artifacts_sha256"].items():
        if sha_file(g0 / name) != digest:
            raise ValueError(f"G0 exposure input hash mismatch: {name}")
    for name, digest in protocol["audit_code_sha256"].items():
        if sha_file(ROOT / name) != digest:
            raise ValueError(f"Pinned G0 audit code changed: {name}")
    for name, digest in protocol["data_sha256"].items():
        if sha_file(source / name) != digest:
            raise ValueError(f"Source data hash mismatch: {name}")

    split_manifest = load_json(g0 / "split_manifest.json")
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "G0 protocol")
    if validate_source_lineage(split_manifest.get("source_lineage"), "G0 split manifest") != source_lineage:
        raise ValueError("G0 split manifest source lineage differs from its protocol.")
    boundaries = pd.to_datetime(split_manifest["boundaries_b0_to_b4_for_probe"])
    # Candidate denominator intentionally uses IDs and purchase dates only,
    # before H maturity or label availability filtering.
    orders = pd.read_csv(
        source / ORDERS,
        usecols=["order_id", PURCHASE],
        dtype={"order_id": "string"},
    )
    orders[PURCHASE] = pd.to_datetime(
        orders[PURCHASE], format="%Y-%m-%d %H:%M:%S", errors="coerce",
    )
    candidate_ids = set(
        orders.loc[
            orders[PURCHASE].ge(boundaries[3]) & orders[PURCHASE].lt(boundaries[4]),
            "order_id",
        ].dropna().astype(str)
    )
    expected_candidate_hash = split_manifest["order_ids_sha256_by_split_before_H"]["test_candidate"]
    if hash_ids(candidate_ids) != expected_candidate_hash:
        raise ValueError("T18 candidate order IDs differ from the frozen G0 split manifest.")

    recomputed_table, recomputed_summary = audit_exposure(candidate_ids, legacy, clean_features)
    saved_summary = load_json(g0 / "test_exposure_summary.json")
    if recomputed_summary != saved_summary:
        raise ValueError("Recomputed exposure summary differs from frozen G0 evidence.")
    if (recomputed_summary["candidate_labels_read_for_audit"]
            or recomputed_summary["legacy_human_viewing_history_known"]):
        raise ValueError("T18 audit must preserve label blindness and the unknown decision-history status.")
    if recomputed_summary["test_independence_status"] != "partially_exposed":
        raise ValueError("Candidate test exposure classification changed unexpectedly.")

    output.mkdir(parents=True, exist_ok=False)
    audit_path = output / "test_exposure_audit.csv"
    recomputed_table.to_csv(audit_path, index=False)
    if sha_file(audit_path) != sha_file(g0 / "test_exposure_audit.csv"):
        raise ValueError("Recomputed per-run exposure table differs from frozen G0 audit.")

    evidence_counts = recomputed_table["id_evidence"].value_counts().to_dict()
    union_row = recomputed_table.loc[recomputed_table["legacy_run_id"].eq("UNION")].iloc[0]
    recorded_pct = 100 * recomputed_summary["recorded_overlap"] / len(candidate_ids)
    reconstructed_pct = 100 * recomputed_summary["recorded_or_reconstructed_overlap"] / len(candidate_ids)
    source_hashes = {
        "orders_csv": sha_file(source / ORDERS),
        "legacy_predictions": sha_file(legacy / "predictions.parquet"),
        "legacy_splits": sha_file(legacy / "splits.parquet"),
        "legacy_week7_manifest": sha_file(legacy / "week7_ml_experiments.json"),
        "candidate_order_ids": hash_ids(candidate_ids),
        "clean_feature_id_projection": recomputed_summary["legacy_artifact_hashes"]["legacy_clean_feature_id_projection"],
    }
    result = {
        "run_id": "v6-t18-test-exposure-r1",
        "status": "PASS_AUDIT_PARTIALLY_EXPOSED",
        "source_lineage": source_lineage,
        "test_independence_status": recomputed_summary["test_independence_status"],
        "protocol_lock_status": protocol["protocol_lock_status"],
        "candidate_denominator": "orders in proposed test purchase window before H/label filtering",
        "n_candidate_test_orders": len(candidate_ids),
        "candidate_test_order_hash": hash_ids(candidate_ids),
        "n_audit_rows": len(recomputed_table),
        "evidence_counts": {key: int(value) for key, value in evidence_counts.items()},
        "recorded_overlap": recomputed_summary["recorded_overlap"],
        "recorded_overlap_pct": recorded_pct,
        "recorded_plus_reconstructed_overlap": recomputed_summary["recorded_or_reconstructed_overlap"],
        "recorded_plus_reconstructed_overlap_pct": reconstructed_pct,
        "legacy_union_ids": int(union_row["legacy_test_ids"]),
        "missing_or_unverified_entries": recomputed_summary["missing_or_unverified_entries"],
        "human_metric_view_history": "unknown/unavailable",
        "decision_influence_history": "unknown",
        "candidate_labels_read": False,
        "test_scores_used_for_this_audit": False,
        "legacy_source_files_currently_hash_matched": True,
        "source_sha256": source_hashes,
        "generated_at_utc": datetime.now(UTC).isoformat(),
    }
    write_json(output / "summary.json", result)
    report = f"""# T18 · Audit việc sử dụng test legacy

**Kết quả:** PASS cho audit và phân loại mức độc lập. Bằng chứng hiện có kết luận `partially_exposed`; không đủ căn cứ gọi test là `untouched`.

- Mẫu số: **{len(candidate_ids):,}** mã đơn trong cửa sổ test mua hàng đề xuất, trước maturity H và lọc nhãn. Hash khớp split manifest G0.
- Audit theo run: **{evidence_counts.get('RECORDED', 0)}** hàng membership có ID ghi nhận, **{evidence_counts.get('RECONSTRUCTED', 0)}** hàng tái dựng từ split/manifest; bảng có {len(recomputed_table)} hàng gồm cả union.
- Overlap unique với nguồn recorded: **{recomputed_summary['recorded_overlap']:,}/{len(candidate_ids):,} ({recorded_pct:.2f}%)**.
- Overlap unique sau khi thêm membership reconstructed: **{recomputed_summary['recorded_or_reconstructed_overlap']:,}/{len(candidate_ids):,} ({reconstructed_pct:.2f}%)**; tăng {recomputed_summary['recorded_or_reconstructed_overlap'] - recomputed_summary['recorded_overlap']:,} mã. Overlap riêng từng run và hash membership được lưu trong `test_exposure_audit.csv`.
- Mọi nguồn legacy đang dùng cục bộ khớp hash đã lưu trong G0. Không có hàng `MISSING`/`UNVERIFIED` trong 43 run/entry đã truy vết; điều đó không chứng minh lịch sử đầy đủ.
- Audit đọc ID/split từ projection prediction legacy, split, timestamp mua và `n_test` cùng cấu hình stratified trong Week 7 manifest; không lấy raw scores hoặc nhãn để tính overlap. **Audit không thể xác nhận con người đã xem metric nào hay quyết định nào bị ảnh hưởng**; lịch sử đó vẫn unavailable/unknown.
- Protocol giữ `draft`, independence giữ `partially_exposed`; nếu tiếp tục báo kết quả dùng ngôn ngữ retrospective. Không tuyên bố validation độc lập.

[Frozen G0 protocol](../g0-development-probe/protocol_manifest.json) · [T08 report](../g0-t08-temporal-split-v1/report.md)
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    code = (
        "04_ml/run_v6_t18_exposure_audit.py",
        "04_ml/v6_exposure.py",
        "04_ml/preflight_v6.py",
        "04_ml/audit_v6.py",
        "04_ml/v6_core_data.py",
        "04_ml/v6_development_protocol.py",
    )
    write_json(output / "manifest.json", {
        "run_id": result["run_id"],
        "status": result["status"],
        "source_lineage": source_lineage,
        "test_independence_status": result["test_independence_status"],
        "protocol_lock_status": result["protocol_lock_status"],
        "input_sha256": {
            "g0_protocol_manifest": sha_file(g0 / "protocol_manifest.json"),
            "g0_split_manifest": sha_file(g0 / "split_manifest.json"),
            "g0_test_exposure_audit": sha_file(g0 / "test_exposure_audit.csv"),
            "g0_test_exposure_summary": sha_file(g0 / "test_exposure_summary.json"),
            **source_hashes,
        },
        "code_sha256": {name: sha_file(ROOT / name) for name in code},
        "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
        "audit_sha256": sha_file(audit_path),
        "summary_sha256": sha_file(output / "summary.json"),
        "report_sha256": sha_file(output / "report.md"),
        "candidate_labels_read": False,
        "research_only": True,
    })


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--legacy-dir", type=Path, default=DEFAULT_LEGACY)
    parser.add_argument("--legacy-clean-features", type=Path, default=DEFAULT_CLEAN_FEATURES)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g0_dir, args.data_dir, args.legacy_dir, args.legacy_clean_features, args.output_dir)


if __name__ == "__main__":
    main()
