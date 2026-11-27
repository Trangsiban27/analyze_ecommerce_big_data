"""Unit, cross-engine 4-way parity (<1e-9), and benchmark smoke tests for Olist MapReduce."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

SPARK_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = SPARK_DIR.parent
for _p in (str(PROJECT_DIR), str(SPARK_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mapreduce import (  # noqa: E402
    PT_STOPWORDS,
    RATING_GROUP_HIGH,
    RATING_GROUP_LOW,
    RATING_GROUP_MID,
    SENTIMENT_KEEP_WORDS,
    in_brazil_bounds,
    normalize_zip_5,
    rating_group_for_score,
    run_mr_mp,
    run_mr_py,
    tokenize_pt_review,
)
from mapreduce.benchmark import parse_args, run_benchmark_suite  # noqa: E402
from mapreduce_rdd import (  # noqa: E402
    create_local_spark_session,
    run_df,
    run_mr_rdd,
    verify_cross_engine_parity,
)

GEO_SCHEMA = StructType(
    [
        StructField("zip_code_prefix", StringType(), True),
        StructField("lat", DoubleType(), True),
        StructField("lng", DoubleType(), True),
        StructField("city", StringType(), True),
        StructField("state", StringType(), True),
    ]
)

FEATURES_SCHEMA = StructType(
    [
        StructField("seller_state", StringType(), True),
        StructField("customer_state", StringType(), True),
        StructField("delivery_days", DoubleType(), True),
        StructField("is_late", IntegerType(), True),
        StructField("low_score_m1", IntegerType(), True),
        StructField("most_expensive_item_category", StringType(), True),
        StructField("order_year_month", StringType(), True),
    ]
)

ORDERS_REVIEWS_SCHEMA = StructType(
    [
        StructField(
            "reviews",
            ArrayType(
                StructType(
                    [
                        StructField("review_score", IntegerType(), True),
                        StructField("comment_title", StringType(), True),
                        StructField("comment_message", StringType(), True),
                    ]
                )
            ),
            True,
        )
    ]
)


def _df_from_rows(
    spark: SparkSession,
    tmp_path: Path,
    name: str,
    rows: list[dict],
    schema: StructType,
) -> DataFrame:
    json_path = tmp_path / f"{name}.jsonl"
    json_path.write_text(
        "\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )
    return spark.read.schema(schema).json(str(json_path))


def _synthetic_datasets() -> dict[str, list[dict]]:
    geo_rows = [
        # Exact duplicate pair on short zip "1037" -> "01037"
        {"zip_code_prefix": "1037", "lat": -23.5456, "lng": -46.6392, "city": "sao paulo", "state": "SP"},
        {"zip_code_prefix": "01037", "lat": -23.5456, "lng": -46.6392, "city": "sao paulo", "state": "SP"},
        # Second distinct coordinate for 01037
        {"zip_code_prefix": "1037", "lat": -23.5500, "lng": -46.6400, "city": "sao paulo", "state": "SP"},
        # Boundary coordinates inside Brazil
        {"zip_code_prefix": "99999", "lat": -33.75, "lng": -73.99, "city": "sul", "state": "RS"},
        {"zip_code_prefix": "99999", "lat": 5.27, "lng": -32.39, "city": "norte", "state": "RR"},
        # Out of bounds -> dropped
        {"zip_code_prefix": "01037", "lat": 10.0, "lng": -46.64, "city": "outside", "state": "SP"},
        {"zip_code_prefix": "01037", "lat": -23.5, "lng": -80.0, "city": "outside", "state": "SP"},
        # Null / empty zip or null lat -> dropped
        {"zip_code_prefix": None, "lat": -23.5, "lng": -46.6, "city": "sao paulo", "state": "SP"},
        {"zip_code_prefix": "   ", "lat": -23.5, "lng": -46.6, "city": "sao paulo", "state": "SP"},
        {"zip_code_prefix": "20010", "lat": None, "lng": -43.2, "city": "rio", "state": "RJ"},
    ]

    feature_rows = [
        {
            "seller_state": "SP",
            "customer_state": "RJ",
            "delivery_days": 5.5,
            "is_late": 0,
            "low_score_m1": 0,
            "most_expensive_item_category": "bed_bath_table",
            "order_year_month": "2018-01",
        },
        {
            "seller_state": "SP",
            "customer_state": "RJ",
            "delivery_days": 14.5,
            "is_late": 1,
            "low_score_m1": 1,
            "most_expensive_item_category": "bed_bath_table",
            "order_year_month": "2018-01",
        },
        {
            "seller_state": "SP",
            "customer_state": "RJ",
            "delivery_days": 10.0,
            "is_late": 0,
            "low_score_m1": None,  # Unreviewed order: counts in order_count, excluded from reviewed_count
            "most_expensive_item_category": "health_beauty",
            "order_year_month": "2018-02",
        },
        {
            "seller_state": "MG",
            "customer_state": "SP",
            "delivery_days": 3.25,
            "is_late": 0,
            "low_score_m1": 0,
            "most_expensive_item_category": "bed_bath_table",
            "order_year_month": "2018-02",
        },
        {
            "seller_state": "MG",
            "customer_state": "SP",
            "delivery_days": 7.75,
            "is_late": 1,
            "low_score_m1": 1,
            "most_expensive_item_category": "watches_gifts",
            "order_year_month": "2018-02",
        },
    ]

    order_rows = [
        {
            "reviews": [
                {
                    "review_score": 1,
                    "comment_title": "Produto não veio!",
                    "comment_message": "Atraso absurdo, nunca recebi e veio com defeito errado.",
                }
            ]
        },
        {
            "reviews": [
                {
                    "review_score": 2,
                    "comment_title": None,
                    "comment_message": "Entrega com atraso e produto errado, não recomendo.",
                }
            ]
        },
        {
            "reviews": [
                {
                    "review_score": 3,
                    "comment_title": "Razoável",
                    "comment_message": "Entrega demorou um pouco, mas o produto é ok.",
                }
            ]
        },
        {
            "reviews": [
                {
                    "review_score": 5,
                    "comment_title": "Ótimo,super recomendo!",
                    "comment_message": "Entrega rápida antes do prazo, produto muito bom! 👍",
                }
            ]
        },
        {
            "reviews": [
                {
                    "review_score": 4,
                    "comment_title": "Bom",
                    "comment_message": "Chegou ra\u0301pido e salvo em 2ª feira, com tudo certo.",
                }
            ]
        },
        {"reviews": []},
        {"reviews": None},
    ]

    return {
        "geolocation_raw": geo_rows,
        "order_features_clean_orders": feature_rows,
        "clean_orders": order_rows,
    }


def test_normalization_and_tokenization_helpers() -> None:
    assert normalize_zip_5("1037") == "01037"
    assert normalize_zip_5(1037) == "01037"
    assert normalize_zip_5(" 01037 ") == "01037"
    assert normalize_zip_5("") is None
    assert normalize_zip_5(None) is None
    assert normalize_zip_5(float("nan")) is None

    assert in_brazil_bounds(-33.75, -73.99)
    assert in_brazil_bounds(5.27, -32.39)
    assert not in_brazil_bounds(5.28, -46.0)
    assert not in_brazil_bounds(-23.5, -80.0)
    assert not in_brazil_bounds(None, -46.0)
    assert not in_brazil_bounds(float("nan"), -46.0)

    assert rating_group_for_score(1) == RATING_GROUP_LOW
    assert rating_group_for_score(2) == RATING_GROUP_LOW
    assert rating_group_for_score(3) == RATING_GROUP_MID
    assert rating_group_for_score(4) == RATING_GROUP_HIGH
    assert rating_group_for_score(5) == RATING_GROUP_HIGH
    assert rating_group_for_score(None) is None

    # Sentiment/complaint terms must never be dropped as stopwords.
    for word in (
        "nao",
        "atraso",
        "nunca",
        "errado",
        "defeito",
        "veio",
        "entrega",
        "produto",
        "otimo",
        "bom",
        "recomendo",
    ):
        assert word in SENTIMENT_KEEP_WORDS
        assert word not in PT_STOPWORDS

    tokens = tokenize_pt_review(
        "Não veio! Ótimo,super recomendo produto bom com atraso e defeito; nunca errado. 12/08 👍"
    )
    assert tokens == [
        "nao",
        "veio",
        "otimo",
        "super",
        "recomendo",
        "produto",
        "bom",
        "atraso",
        "defeito",
        "nunca",
        "errado",
    ]


def test_verify_cross_engine_parity_catches_discrepancies() -> None:
    ref = {("SP", "RJ"): {"order_count": 10, "avg_delivery_days": 5.5, "low_rate_pct": None}}
    ok = {("SP", "RJ"): {"order_count": 10, "avg_delivery_days": 5.5 + 1e-12, "low_rate_pct": None}}
    report = verify_cross_engine_parity({"MR-Py": ref, "DF": ok}, job_name="J2")
    assert report["passed"] is True
    assert report["max_int_diff"] == 0
    assert report["max_float_diff"] < 1e-9

    with pytest.raises(AssertionError, match="Key mismatch"):
        verify_cross_engine_parity({"MR-Py": ref, "DF": {}}, job_name="J2")

    with pytest.raises(AssertionError, match="Integer mismatch"):
        bad_int = {("SP", "RJ"): {"order_count": 11, "avg_delivery_days": 5.5, "low_rate_pct": None}}
        verify_cross_engine_parity({"MR-Py": ref, "DF": bad_int}, job_name="J2")

    with pytest.raises(AssertionError, match="Float parity exceeded"):
        bad_float = {
            ("SP", "RJ"): {"order_count": 10, "avg_delivery_days": 5.5 + 1e-6, "low_rate_pct": None}
        }
        verify_cross_engine_parity({"MR-Py": ref, "DF": bad_float}, job_name="J2")

    with pytest.raises(AssertionError, match="Null mismatch"):
        bad_null = {("SP", "RJ"): {"order_count": 10, "avg_delivery_days": 5.5, "low_rate_pct": 0.0}}
        verify_cross_engine_parity({"MR-Py": ref, "DF": bad_null}, job_name="J2")


@pytest.fixture(scope="class")
def spark() -> SparkSession:
    session = create_local_spark_session(
        app_name="olist-mapreduce-parity-tests",
        master="local[2]",
        shuffle_partitions=2,
        include_mongo=False,
    )
    yield session
    session.stop()


class TestCrossEngineParity:

    def test_j1_four_engine_parity(self, spark: SparkSession, tmp_path: Path) -> None:
        rows = _synthetic_datasets()["geolocation_raw"]
        df = _df_from_rows(spark, tmp_path, "j1_geo", rows, GEO_SCHEMA)

        results = {
            "MR-Py": run_mr_py("J1", rows),
            "MR-MP": run_mr_mp("J1", rows, workers=2),
            "MR-RDD": run_mr_rdd("J1", df),
            "DF": run_df("J1", df),
        }
        report = verify_cross_engine_parity(results, float_tol=1e-9, job_name="J1")
        assert report["passed"] is True
        assert report["max_int_diff"] == 0
        assert report["max_float_diff"] < 1e-9

        ref = results["MR-Py"]
        assert set(ref.keys()) == {"01037", "99999"}
        assert ref["01037"]["row_count"] == 2
        assert ref["01037"]["mean_lat"] == pytest.approx((-23.5456 - 23.5500) / 2.0, abs=1e-12)
        assert ref["99999"]["row_count"] == 2
        assert ref["99999"]["min_lat"] == pytest.approx(-33.75, abs=1e-12)
        assert ref["99999"]["max_lat"] == pytest.approx(5.27, abs=1e-12)

    def test_j2_four_engine_parity(self, spark: SparkSession, tmp_path: Path) -> None:
        rows = _synthetic_datasets()["order_features_clean_orders"]
        df = _df_from_rows(spark, tmp_path, "j2_feat", rows, FEATURES_SCHEMA)

        results = {
            "MR-Py": run_mr_py("J2", rows),
            "MR-MP": run_mr_mp("J2", rows, workers=2),
            "MR-RDD": run_mr_rdd("J2", df),
            "DF": run_df("J2", df),
        }
        report = verify_cross_engine_parity(results, float_tol=1e-9, job_name="J2")
        assert report["passed"] is True
        assert report["max_int_diff"] == 0
        assert report["max_float_diff"] < 1e-9

        sp_rj = results["MR-Py"][("SP", "RJ")]
        assert sp_rj["order_count"] == 3
        assert sp_rj["reviewed_count"] == 2
        assert sp_rj["sum_delivery_days"] == pytest.approx(30.0, abs=1e-12)
        assert sp_rj["avg_delivery_days"] == pytest.approx(10.0, abs=1e-12)
        assert sp_rj["late_count"] == 1
        assert sp_rj["late_rate_pct"] == pytest.approx(100.0 / 3.0, abs=1e-12)
        assert sp_rj["low_score_m1_count"] == 1
        assert sp_rj["low_rate_pct"] == pytest.approx(50.0, abs=1e-12)

    def test_j3_four_engine_parity(self, spark: SparkSession, tmp_path: Path) -> None:
        rows = _synthetic_datasets()["clean_orders"]
        df = _df_from_rows(spark, tmp_path, "j3_orders", rows, ORDERS_REVIEWS_SCHEMA)

        results = {
            "MR-Py": run_mr_py("J3", rows),
            "MR-MP": run_mr_mp("J3", rows, workers=2),
            "MR-RDD": run_mr_rdd("J3", df),
            "DF": run_df("J3", df),
        }
        report = verify_cross_engine_parity(results, float_tol=1e-9, job_name="J3")
        assert report["passed"] is True
        assert report["max_int_diff"] == 0

        ref = results["MR-Py"]
        assert ref[(RATING_GROUP_LOW, "nao")]["count"] == 2
        assert ref[(RATING_GROUP_LOW, "atraso")]["count"] == 2
        assert ref[(RATING_GROUP_LOW, "errado")]["count"] == 2
        assert ref[(RATING_GROUP_LOW, "defeito")]["count"] == 1
        assert ref[(RATING_GROUP_HIGH, "otimo")]["count"] == 1
        assert ref[(RATING_GROUP_HIGH, "recomendo")]["count"] == 1
        assert ref[(RATING_GROUP_HIGH, "rapido")]["count"] == 1
        assert ref[(RATING_GROUP_HIGH, "salvo")]["count"] == 1
        assert ref[(RATING_GROUP_MID, "razoavel")]["count"] == 1

    def test_j4_four_engine_parity(self, spark: SparkSession, tmp_path: Path) -> None:
        rows = _synthetic_datasets()["order_features_clean_orders"]
        df = _df_from_rows(spark, tmp_path, "j4_feat", rows, FEATURES_SCHEMA)

        results = {
            "MR-Py": run_mr_py("J4", rows),
            "MR-MP": run_mr_mp("J4", rows, workers=2),
            "MR-RDD": run_mr_rdd("J4", df),
            "DF": run_df("J4", df),
        }
        report = verify_cross_engine_parity(results, float_tol=1e-9, job_name="J4")
        assert report["passed"] is True
        assert report["max_int_diff"] == 0
        assert report["max_float_diff"] < 1e-9

        ref = results["MR-Py"]
        assert ref[("bed_bath_table", "2018-01")]["order_count"] == 2
        assert ref[("bed_bath_table", "2018-01")]["low_rate_pct"] == pytest.approx(50.0, abs=1e-12)
        # Unreviewed group yields low_rate_pct=None identically across all 4 engines.
        assert ref[("health_beauty", "2018-02")]["order_count"] == 1
        assert ref[("health_beauty", "2018-02")]["reviewed_count"] == 0
        assert ref[("health_beauty", "2018-02")]["low_rate_pct"] is None


def test_benchmark_smoke(tmp_path: Path) -> None:
    parsed = parse_args(["--scales", "1,2", "--workers", "1,2", "--jobs", "J1,J2"])
    assert parsed.scales == "1,2"
    assert parsed.workers == "1,2"

    datasets = _synthetic_datasets()
    results_payload, benchmarks_payload = run_benchmark_suite(
        base_datasets=datasets,
        jobs=("J1", "J2", "J3", "J4"),
        scales=[1, 2],
        workers=[1, 2],
        output_dir=tmp_path,
        use_mongo_for_parity=False,
        write_mongo=False,
    )

    assert results_payload["parity"]["all_passed"] is True
    assert results_payload["parity"]["max_int_diff"] == 0
    assert results_payload["parity"]["max_float_diff"] < 1e-9

    res_file = tmp_path / "mapreduce_results.json"
    bench_file = tmp_path / "mapreduce_benchmarks.json"
    assert res_file.is_file()
    assert bench_file.is_file()

    loaded_res = json.loads(res_file.read_text(encoding="utf-8"))
    loaded_bench = json.loads(bench_file.read_text(encoding="utf-8"))
    assert len(loaded_res["results"]) == 5  # J1, J2, J3, J4, PARITY
    # Per (job=4, scale=2): MR-Py(1) + MR-MP(2) + MR-RDD(2) + DF(2) = 7 runs => 56 runs total
    assert len(loaded_bench["benchmarks"]) == 56
    assert loaded_bench["summary"]["hypothesis"] == "H8"
    assert set(loaded_bench["summary"]["engine_summary"].keys()) == {
        "MR-Py",
        "MR-MP",
        "MR-RDD",
        "DF",
    }
