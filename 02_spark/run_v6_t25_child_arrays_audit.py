"""Run the T25 Spark child-array fixture and write its audit artifact."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

SPARK_DIR = Path(__file__).resolve().parent
ROOT = SPARK_DIR.parent
TEST_DIR = SPARK_DIR / "tests"
for path in (SPARK_DIR, TEST_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from mapreduce_rdd import create_local_spark_session  # noqa: E402
from v6_t25_fixture import run_child_array_fixture  # noqa: E402

OUTPUT = ROOT / "artifacts/v6/research/g0-t25-child-arrays-v1"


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
    test_command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "02_spark/tests/test_v6_t25_child_arrays.py",
        "02_spark/tests/test_repair.py::test_clean_features_r1_13_fallback_and_new_columns",
    ]
    test_run = subprocess.run(test_command, cwd=ROOT, text=True, capture_output=True, check=True)
    test_output = (test_run.stdout + test_run.stderr).strip() + "\n"
    test_summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if test_summary is None:
        raise RuntimeError("Could not find the focused pytest pass summary.")
    spark = create_local_spark_session("audit-v6-t25-child-arrays", master="local[2]", shuffle_partitions=2)
    try:
        result = run_child_array_fixture(spark)
    finally:
        spark.stop()
    if result["valid_item_rows"] != 2 or result["valid_payment_rows"] != 2:
        raise AssertionError("Null or empty child-array placeholders were counted as records.")
    if not result["duplicate_item_id_rejected"]:
        raise AssertionError("Duplicate (order_id, order_item_id) was not rejected.")

    OUTPUT.mkdir(parents=True)
    (OUTPUT / "case_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    report = f"""# T25 · Empty/null item and payment arrays

**Result:** `PASS_TECHNICAL_FIXTURE` for Spark child-array expansion and item-key validation.

The local Spark fixture kept all {result['input_order_count']} input orders while producing exactly {result['valid_item_rows']} valid item rows (IDs {', '.join(map(str, result['valid_item_ids']))}) and {result['valid_payment_rows']} valid payment rows (sequences {', '.join(map(str, result['valid_payment_sequences']))}). Null arrays, empty arrays, null array entries, and child structs with null IDs produced no placeholder records. A repeated `(order_id, order_item_id)` was rejected with a descriptive error.

Both the V6 order-feature builder and seller read-model aggregation now use the shared valid-item expansion. Payment features use the valid-payment expansion. Item counts are distinct by `order_item_id` after duplicate-key validation.

The focused array regression and full order-feature-builder integration regression both passed: {test_summary}.

This is a local synthetic Spark fixture; it does not measure malformed child arrays in the full Olist Mongo snapshot or certify the complete MongoDB/Spark ETL run.

See [machine-readable case results](case_results.json), [captured test output](test_output.txt), and [focused regression](../../../../02_spark/tests/test_v6_t25_child_arrays.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    evidence = ["case_results.json", "test_output.txt", "report.md"]
    code_files = [
        "02_spark/child_arrays.py",
        "02_spark/features.py",
        "02_spark/precompute_views.py",
        "02_spark/tests/v6_t25_fixture.py",
        "02_spark/tests/test_v6_t25_child_arrays.py",
        "02_spark/tests/test_repair.py",
        "02_spark/run_v6_t25_child_arrays_audit.py",
    ]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": "v6-t25-child-arrays-audit-v1",
        "status": "PASS_TECHNICAL_FIXTURE",
        "spark_version": spark.version,
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {name: sha256(ROOT / name) for name in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T25 PASS_TECHNICAL_FIXTURE: Spark regressions passed; {result['valid_item_rows']} items, {result['valid_payment_rows']} payments, duplicate rejected → {OUTPUT}")


if __name__ == "__main__":
    main()
