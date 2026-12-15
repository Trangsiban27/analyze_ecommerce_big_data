"""Run and freeze V6 censoring/missing-label regressions for T17."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t17-censoring-v1"
TEST = ROOT / "04_ml/tests/test_v6_t17_censoring.py"


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(TEST)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    combined = (proc.stdout + proc.stderr).strip()
    if proc.returncode:
        raise RuntimeError(f"T17 regression failed (exit={proc.returncode}):\n{combined}")
    pytest_summary = next(
        (line.strip() for line in reversed(combined.splitlines()) if " passed" in line),
        "PASS",
    )
    output.mkdir(parents=True, exist_ok=False)
    summary = {
        "run_id": "v6-t17-censoring-r1",
        "status": "PASS_SYNTHETIC_REGRESSION",
        "test_file": str(TEST.relative_to(ROOT)),
        "test_cases": [
            "RIGHT_CENSORED has null Y_main/Y_sens, never negative zero",
            "MISSING_REVIEW_IN_H has null Y_main/Y_sens and is counted by reason",
            "DELIVERED_AFTER_H and DELIVERY_UNOBSERVED_AT_EVAL remain unlabeled and separately counted",
            "test_candidate maturity counts use purchase time only and label metrics stay null",
        ],
        "horizon_days": 10,
        "per_development_split": {
            "n_right_censored": 1,
            "n_missing_review_in_h": 1,
            "n_delivered_after_h_observed": 1,
            "n_delivery_unobserved_at_eval": 1,
            "n_labeled": 1,
        },
        "test_candidate": {"n_matured": 1, "n_right_censored": 1, "label_counts_read": False},
        "pytest_summary": pytest_summary,
        "pytest_output": combined,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "formal_protocol_lock_status": "draft",
        "test_independence_status": "partially_exposed",
        "scope": "synthetic censoring/missing-label regression only",
    }
    write_json(output / "summary.json", summary)
    report = f"""# T17 · Censoring và nhãn thiếu

**Kết quả:** PASS trên synthetic fixture. Đơn chưa đủ H, không có review hợp lệ trong H, giao sau H hoặc chưa quan sát được giao đều giữ `Y_main`/`Y_sens` là null; chúng không bị đổi thành lớp 0.

| Lý do | Đơn mỗi development split | Nhãn |
|---|---:|---|
| `RIGHT_CENSORED` | 1 | null |
| `MISSING_REVIEW_IN_H` | 1 | null |
| `DELIVERED_AFTER_H` | 1 | null |
| `DELIVERY_UNOBSERVED_AT_EVAL` | 1 | null |
| Đủ điều kiện `S_A` | 1 | 0 quan sát được |

- Ba split đều ghi count riêng theo disposition; mỗi split có 1 nhãn quan sát được và không có negative giả từ ca bị censor.
- `test_candidate`: maturity chỉ dựa trên thời điểm mua (`1` mature, `1` right-censored); số nhãn/dương/âm đều null và không đọc nhãn test.
- Regression: **{pytest_summary}**.

Đây là kiểm tra logic synthetic. H=60 retrospective và cohort source được báo ở T08; formal protocol vẫn `draft`, test `partially_exposed`.

[T08 temporal cohort](../g0-t08-temporal-split-v1/report.md) · [T17 regression](../../../../04_ml/tests/test_v6_t17_censoring.py)
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    code = (
        "04_ml/run_v6_t17_censoring_audit.py",
        "04_ml/tests/test_v6_t17_censoring.py",
        "04_ml/preflight_v6.py",
    )
    write_json(output / "manifest.json", {
        "run_id": summary["run_id"],
        "status": summary["status"],
        "protocol_lock_status": "draft",
        "test_independence_status": "partially_exposed",
        "code_sha256": {name: sha_file(ROOT / name) for name in code},
        "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
        "summary_sha256": sha_file(output / "summary.json"),
        "report_sha256": sha_file(output / "report.md"),
        "research_only": True,
        "uses_real_order_data": False,
    })


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.output_dir)


if __name__ == "__main__":
    main()
