from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "02_spark"))

from commerce_batch import label_maturity_by_input_kind, load_drift_approval

pytest.importorskip("pyspark")
from pyspark.sql import SparkSession
from pyspark.sql.types import IntegerType, StringType, StructField, StructType, TimestampType


@pytest.fixture(scope="module")
def spark():
    java = subprocess.run(["java", "-version"], capture_output=True, check=False)
    if java.returncode != 0:
        pytest.skip("Spark maturity regression needs a Java runtime")
    session = (
        SparkSession.builder.master("local[1]")
        .appName("v6-t41-monitoring-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_maturity_is_source_separated_h_gated_and_fixture_excluded(spark):
    as_of = datetime(2026, 12, 16, 0, 0, 0)
    cutoff = datetime(2026, 10, 17, 0, 0, 0)
    orders_schema = StructType([
        StructField("order_id", StringType(), False),
        StructField("input_kind", StringType(), False),
        StructField("placed_at", TimestampType(), True),
        StructField("delivered_at", TimestampType(), True),
        StructField("review_answer_ts", TimestampType(), True),
        StructField("review_score", IntegerType(), True),
    ])
    orders = spark.createDataFrame([
        ("demo-boundary", "COMMERCE_DEMO", cutoff, datetime(2026, 12, 15), as_of, 1),
        ("demo-not-mature", "COMMERCE_DEMO", datetime(2026, 10, 17, 0, 0, 1), datetime(2026, 12, 1), datetime(2026, 12, 2), 5),
        ("demo-no-review", "COMMERCE_DEMO", datetime(2026, 10, 1), datetime(2026, 10, 2), None, None),
        ("demo-fixture", "COMMERCE_DEMO", datetime(2026, 10, 1), datetime(2026, 10, 2), datetime(2026, 10, 3), 4),
        ("demo-invalid-score", "COMMERCE_DEMO", datetime(2026, 10, 1), datetime(2026, 10, 2), datetime(2026, 10, 3), 6),
        ("simulated-valid", "SIMULATED_INPUT", datetime(2026, 10, 1), datetime(2026, 10, 2), datetime(2026, 10, 3), 5),
    ], orders_schema)
    risk_schema = StructType([
        StructField("order_id", StringType(), False),
        StructField("evidence", StringType(), True),
    ])
    risks = spark.createDataFrame([("demo-fixture", "TECHNICAL_FIXTURE")], risk_schema)

    summary = {row["input_kind"]: row for row in label_maturity_by_input_kind(orders, risks, 60, as_of)}

    assert summary["COMMERCE_DEMO"] == {
        "input_kind": "COMMERCE_DEMO",
        "commerce_placed_orders": 5,
        "matured_orders": 4,
        "eligible_review_labels": 1,
        "matured_without_eligible_review": 3,
        "not_yet_matured_orders": 1,
        "excluded_technical_fixture_labels": 1,
    }
    assert summary["SIMULATED_INPUT"]["commerce_placed_orders"] == 1
    assert summary["SIMULATED_INPUT"]["eligible_review_labels"] == 0


def test_drift_approval_is_closed_by_default_and_requires_reviewed_record(monkeypatch, tmp_path):
    reference_id = "G0_H60_TRAIN_S_A_DISTRIBUTION_V3"
    reference_sha256 = "c" * 64
    monkeypatch.delenv("COMMERCE_DRIFT_APPROVED_INPUT_KINDS", raising=False)
    monkeypatch.delenv("COMMERCE_DRIFT_APPROVAL_REFERENCE", raising=False)
    assert load_drift_approval(reference_id, reference_sha256)["input_kinds"] == []

    monkeypatch.setenv("COMMERCE_DRIFT_APPROVED_INPUT_KINDS", "SIMULATED_INPUT")
    with pytest.raises(ValueError, match="SIMULATED_INPUT cannot be approved"):
        load_drift_approval(reference_id, reference_sha256)

    monkeypatch.setenv("COMMERCE_DRIFT_APPROVED_INPUT_KINDS", "COMMERCE_DEMO")
    monkeypatch.setenv("COMMERCE_DRIFT_APPROVAL_REFERENCE", "approved")
    with pytest.raises(ValueError, match="missing or invalid JSON"):
        load_drift_approval(reference_id, reference_sha256)

    approval_path = tmp_path / "approval.json"
    approval = {
        "approval_id": "drift-cohort-review-001",
        "status": "APPROVED",
        "reviewer": "reviewer@example.invalid",
        "reviewed_at": "2026-12-16T08:00:00+07:00",
        "source_provenance": "Reviewed non-fixture Commerce source cohort",
        "protocol_version": "E19_COMMERCE_DRIFT_V3",
        "cohort_month_timezone": "America/Sao_Paulo",
        "reference_id": reference_id,
        "reference_sha256": reference_sha256,
        "input_kinds": ["COMMERCE_DEMO"],
    }
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    monkeypatch.setenv("COMMERCE_DRIFT_APPROVAL_REFERENCE", str(approval_path))
    validated = load_drift_approval(reference_id, reference_sha256)
    assert validated["input_kinds"] == ["COMMERCE_DEMO"]
    assert validated["record_id"] == "drift-cohort-review-001"
    assert validated["sha256"] == hashlib.sha256(approval_path.read_bytes()).hexdigest()
    assert validated["reference_sha256"] == reference_sha256
    assert validated["protocol_version"] == "E19_COMMERCE_DRIFT_V3"
    assert validated["cohort_month_timezone"] == "America/Sao_Paulo"
