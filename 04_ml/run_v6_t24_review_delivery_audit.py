"""Write the V6 T24 synthetic review/delivery timing audit artifact."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/g0-t24-review-delivery-v1"
sys.path.insert(0, str(ROOT / "04_ml"))
from v6_t24_review_delivery import EXPECTED, HORIZON_DAYS, evaluate_cases  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    evaluated = evaluate_cases()
    for row in evaluated.itertuples(index=False):
        expected = EXPECTED[row.order_id]
        if row.disposition != expected["disposition"] or bool(row.eligible_b) is not expected["eligible_b"]:
            raise AssertionError(f"Classification mismatch for {row.order_id}")
        if bool(row.late_review_observed) is not expected["late_review_observed"]:
            raise AssertionError(f"Late-review observation mismatch for {row.order_id}")
        expected_label = expected["label_main"]
        if expected_label is None and pd.notna(row.label_main):
            raise AssertionError(f"Censored case {row.order_id} received a label")
        if expected_label is not None and row.label_main != expected_label:
            raise AssertionError(f"S_A label mismatch for {row.order_id}")

    OUTPUT.mkdir(parents=True)
    columns = ["order_id", "matured", "disposition", "eligible_b", "late_review_observed", "label_main", "label_sens"]
    results = evaluated[columns].copy()
    results.to_csv(OUTPUT / "case_results.csv", index=False)
    results_json = []
    for row in results.to_dict(orient="records"):
        for field in ("label_main", "label_sens"):
            value = row[field]
            row[field] = None if pd.isna(value) else int(value)
        row["matured"] = bool(row["matured"])
        row["eligible_b"] = bool(row["eligible_b"])
        row["late_review_observed"] = bool(row["late_review_observed"])
        results_json.append(row)
    audit = {
        "audit_id": "v6-t24-review-delivery-audit-v1",
        "status": "PASS_SYNTHETIC",
        "horizon_days": HORIZON_DAYS,
        "evaluation_delay_days": 15,
        "case_count": len(results_json),
        "cases": results_json,
        "checks": {
            "review_before_delivery_inside_h_is_s_a_only": True,
            "review_equal_to_delivery_inside_h_is_s_a_not_s_b": True,
            "review_after_delivery_inside_h_is_s_a_and_s_b": True,
            "delivery_and_review_at_h_boundary_are_inclusive": True,
            "review_after_h_observed_is_missing_review_with_late_flag_and_null_labels": True,
            "review_after_h_not_observed_by_t_eval_has_no_late_observed_flag": True,
            "delivery_after_h_keeps_label_null": True,
            "labels_non_null_only_for_s_a": bool(evaluated["label_main"].notna().eq(evaluated["disposition"].eq("S_A")).all()),
        },
        "scope": "synthetic regression only; source timezone and historical test independence are not established",
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    write_json(OUTPUT / "t24_audit.json", audit)
    report = """# T24 · Review and delivery timing audit

**Result:** `PASS_SYNTHETIC` for the S_A/S_B and late-review classification boundaries.

The focused H=10-day fixture checks review before delivery, equal timestamps, review after delivery within H, both events exactly at H, review after H observed by the evaluation cutoff, review after H not yet observable, and delivery after H. Only the strictly post-delivery review inside H is eligible for S_B. Every mature order delivered and reviewed within H is S_A, including review-before-delivery and equal-time cases. A review after H stays outside S_A with null labels; it receives `late_review_observed=true` only when that answer is visible by `t_eval`. Delivery after H also keeps both labels null.

The test uses synthetic local timestamps and verifies mechanics only. It does not establish timezone correctness, the real Olist source event order, a locked protocol, or test independence.

See [case results](case_results.csv), [machine-readable audit](t24_audit.json), and [focused regression](../../../../04_ml/tests/test_v6_t24_review_delivery.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    evidence = ["case_results.csv", "t24_audit.json", "report.md"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "audit_code_sha256": sha256(Path(__file__)),
        "logic_code_sha256": sha256(ROOT / "04_ml/v6_t24_review_delivery.py"),
        "regression_source_sha256": sha256(ROOT / "04_ml/tests/test_v6_t24_review_delivery.py"),
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T24 {audit['status']}: classified {len(results_json)} synthetic timing cases → {OUTPUT}")


if __name__ == "__main__":
    main()
