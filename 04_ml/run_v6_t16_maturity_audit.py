"""Run and freeze the V6 maturity-boundary regression for T16."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t16-horizon-maturity-v1"
TEST = ROOT / "04_ml/tests/test_v6_temporal_split.py"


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
        raise RuntimeError(f"T16 regression failed (exit={proc.returncode}):\n{combined}")
    pytest_summary = next(
        (line.strip() for line in reversed(combined.splitlines()) if " passed" in line),
        "PASS",
    )
    output.mkdir(parents=True, exist_ok=False)
    summary = {
        "run_id": "v6-t16-horizon-maturity-r1",
        "status": "PASS_SYNTHETIC_REGRESSION",
        "test_file": str(TEST.relative_to(ROOT)),
        "test_cases": [
            "same order is RIGHT_CENSORED when t_eval < purchase_time + H",
            "same order becomes S_A at exact t_eval = purchase_time + H when delivery and label are within H",
            "each temporal split uses its own evaluation cutoff and test labels remain blind",
        ],
        "horizon_days": 10,
        "max_boundary_error_seconds": 0,
        "pytest_summary": pytest_summary,
        "pytest_output": combined,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "formal_protocol_lock_status": "draft",
        "test_independence_status": "partially_exposed",
        "scope": "synthetic temporal boundary regression only",
    }
    write_json(output / "summary.json", summary)
    report = f"""# T16 · Maturity theo mốc đánh giá

**Kết quả:** PASS trên synthetic regression. Cùng một đơn được kiểm tra tại hai `t_eval`: ngày trước biên `purchase_time + H` bị `RIGHT_CENSORED`, đúng biên trở thành mature và vào `S_A` khi delivery/review đều trong H.

- `H = 10` ngày trong fixture; sai số biên thời gian: **0 giây**.
- Tại `t_eval = purchase_time + H - 1 ngày`: `matured=false`, nhãn null.
- Tại `t_eval = purchase_time + H`: `matured=true`, `disposition=S_A`, nhãn chính được giữ.
- Regression temporal-split đầy đủ: **{pytest_summary}**.

Đây là kiểm tra logic synthetic, không khóa H/protocol chính thức, không xác minh timezone dữ liệu nguồn và không khẳng định test độc lập. T08 vẫn là bằng chứng cohort retrospective; protocol `draft`, test `partially_exposed`.

[T08 cohort report](../g0-t08-temporal-split-v1/report.md) · [Regression source](../../../../04_ml/tests/test_v6_temporal_split.py)
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    code = (
        "04_ml/run_v6_t16_maturity_audit.py",
        "04_ml/tests/test_v6_temporal_split.py",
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
