"""T25 regression: empty/null child arrays never become synthetic item/payment records."""

from pathlib import Path
import sys

import pytest
from pyspark.sql import SparkSession

SPARK_DIR = Path(__file__).resolve().parents[1]
TEST_DIR = Path(__file__).resolve().parent
for path in (SPARK_DIR, TEST_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from mapreduce_rdd import create_local_spark_session  # noqa: E402
from v6_t25_fixture import run_child_array_fixture  # noqa: E402


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    session = create_local_spark_session("test-v6-t25-child-arrays", master="local[2]", shuffle_partitions=2)
    yield session
    session.stop()


def test_t25_child_arrays_ignore_placeholders_count_valid_rows_and_reject_duplicate_item_ids(spark: SparkSession) -> None:
    result = run_child_array_fixture(spark)

    assert result["input_order_count"] == 4
    assert result["valid_item_rows"] == 2
    assert result["valid_item_ids"] == [1, 2]
    assert result["item_rows_by_order"] == {"mixed": 2}
    assert result["valid_payment_rows"] == 2
    assert result["valid_payment_sequences"] == [1, 2]
    assert result["payment_rows_by_order"] == {"mixed": 2}
    assert result["duplicate_item_id_rejected"] is True
    assert "order_item_id" in result["duplicate_error"]
