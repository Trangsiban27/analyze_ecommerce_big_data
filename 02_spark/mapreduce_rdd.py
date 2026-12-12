"""PySpark RDD (MR-RDD) and Spark DataFrame (DF) MapReduce implementations for Olist J1-J4."""

from __future__ import annotations

import math
import operator
import os
import pickle
import sys
from pathlib import Path
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

SPARK_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SPARK_DIR.parent

for _p in (str(Path.cwd()), str(PROJECT_DIR), str(SPARK_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mapreduce.python_mr import (  # noqa: E402
    BRAZIL_LAT_MAX,
    BRAZIL_LAT_MIN,
    BRAZIL_LNG_MAX,
    BRAZIL_LNG_MIN,
    PT_DIACRITIC_DST,
    PT_DIACRITIC_SRC,
    PT_STOPWORDS,
    RATING_GROUP_HIGH,
    RATING_GROUP_LOW,
    RATING_GROUP_MID,
    j1_combine_acc,
    j1_extract_dedup_key,
    j1_finalize,
    j1_map_to_zip_acc,
    j2_combine_acc,
    j2_finalize,
    j2_map_row,
    j3_finalize,
    j3_flatmap_row,
    j4_combine_acc,
    j4_finalize,
    j4_map_row,
)

PT_STOPWORDS_SORTED: tuple[str, ...] = tuple(sorted(PT_STOPWORDS))
_PYSPARK_COMPAT_APPLIED = False


def _ensure_worker_pyfiles(spark: SparkSession) -> None:
    """Distribute `mapreduce_rdd.py` to workers even on pre-existing SparkContexts."""
    sc = spark.sparkContext
    if not getattr(sc, "_olist_added_mapreduce_rdd_py", False):
        sc.addPyFile(str(Path(__file__).resolve()))
        setattr(sc, "_olist_added_mapreduce_rdd_py", True)


def ensure_pyspark_python314_compat() -> None:
    """Configure worker PYTHONPATH/executable and patch PySpark 3.5 cloudpickle on Python 3.14+."""
    global _PYSPARK_COMPAT_APPLIED
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    existing_pypath = os.environ.get("PYTHONPATH", "")
    parts = [p for p in existing_pypath.split(os.pathsep) if p]
    for needed in (str(PROJECT_DIR), str(SPARK_DIR)):
        if needed not in parts:
            parts.insert(0, needed)
    os.environ["PYTHONPATH"] = os.pathsep.join(parts)

    if _PYSPARK_COMPAT_APPLIED or sys.version_info < (3, 14):
        _PYSPARK_COMPAT_APPLIED = True
        return

    import pyspark.cloudpickle.cloudpickle as cp
    import pyspark.cloudpickle.cloudpickle_fast as cpf

    def _compat_getattribute(obj: Any, name: Any) -> tuple[Any, Any]:
        if not isinstance(name, str):
            res = pickle._getattribute(obj, name)
            return (res, None)
        parent = None
        for subpath in name.split("."):
            if subpath == "<locals>":
                raise AttributeError(f"Can't get local attribute {name!r} on {obj!r}")
            parent = obj
            obj = getattr(obj, subpath)
        return obj, parent

    if getattr(cp, "_getattribute", None) is pickle._getattribute:
        cp._getattribute = _compat_getattribute
    if getattr(cpf, "_getattribute", None) is pickle._getattribute:
        cpf._getattribute = _compat_getattribute
    _PYSPARK_COMPAT_APPLIED = True


def create_local_spark_session(
    app_name: str = "olist-mapreduce",
    master: str = "local[*]",
    shuffle_partitions: int | None = None,
    include_mongo: bool = False,
) -> SparkSession:
    """Create or reuse a UTC SparkSession configured for MapReduce & optional MongoDB reads."""
    from spark_session import (
        MONGO_CONNECTOR,
        SPARK_SQL_SHUFFLE_PARTITIONS,
        SPARK_SQL_TIMEZONE,
        URI,
        apply_event_log_config,
        configure_java_runtime,
    )

    ensure_pyspark_python314_compat()
    configure_java_runtime()

    builder = (
        SparkSession.builder.master(master)
        .appName(app_name)
        .config("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
        .config("spark.ui.enabled", "false")
        .config("spark.driver.memory", "4g")
    )
    builder = apply_event_log_config(builder, app_name=app_name)
    if shuffle_partitions is not None:
        builder = builder.config("spark.sql.shuffle.partitions", str(shuffle_partitions))
    else:
        builder = builder.config("spark.sql.shuffle.partitions", SPARK_SQL_SHUFFLE_PARTITIONS)

    if include_mongo:
        builder = (
            builder.config("spark.jars.packages", MONGO_CONNECTOR)
            .config("spark.mongodb.read.connection.uri", URI)
            .config("spark.mongodb.write.connection.uri", URI)
        )

    spark = builder.getOrCreate()
    spark.conf.set("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
    if shuffle_partitions is not None:
        spark.conf.set("spark.sql.shuffle.partitions", str(shuffle_partitions))
    _ensure_worker_pyfiles(spark)
    return spark


# ---------------------------------------------------------------------------
# Top-level picklable RDD mappers / reducers
# ---------------------------------------------------------------------------


def _rdd_j1_dedup_flatmap(
    row: Any,
) -> list[tuple[tuple[str, float, float, str | None, str | None], int]]:
    key = j1_extract_dedup_key(row)
    return [(key, 1)] if key is not None else []


def _rdd_keep_first(a: int, _b: int) -> int:
    return a


def _rdd_j1_to_zip_acc(
    kv: tuple[tuple[str, float, float, str | None, str | None], int],
) -> tuple[str, tuple[int, float, float, float, float, float, float]]:
    return j1_map_to_zip_acc(kv[0])


def _rdd_j2_flatmap(
    row: Any,
) -> list[tuple[tuple[str, str], tuple[int, int, float, int, int, int, int]]]:
    kv = j2_map_row(row)
    return [kv] if kv is not None else []


def _rdd_j3_flatmap_nested(row: Any) -> list[tuple[tuple[str, str], int]]:
    scores, titles, msgs = row[0], row[1], row[2]
    if not scores:
        return []
    out: list[tuple[tuple[str, str], int]] = []
    for score, title, msg in zip(scores, titles, msgs):
        out.extend(j3_flatmap_row((score, title, msg)))
    return out


def _rdd_j3_flatmap_flat(row: Any) -> list[tuple[tuple[str, str], int]]:
    return j3_flatmap_row((row[0], row[1], row[2]))


def _rdd_j4_flatmap(
    row: Any,
) -> list[tuple[tuple[str, str], tuple[int, int, int]]]:
    kv = j4_map_row(row)
    return [kv] if kv is not None else []


# ---------------------------------------------------------------------------
# MR-RDD implementations (Spark RDD map / flatMap + reduceByKey)
# ---------------------------------------------------------------------------


def run_j1_mr_rdd(
    geo_df: DataFrame,
    num_partitions: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Run J1 via PySpark RDD flatMap + two-stage reduceByKey."""
    ensure_pyspark_python314_compat()
    _ensure_worker_pyfiles(geo_df.sparkSession)
    base_rdd = geo_df.select("zip_code_prefix", "lat", "lng", "city", "state").rdd
    parts = num_partitions if num_partitions and num_partitions > 0 else base_rdd.getNumPartitions()
    collected = (
        base_rdd.flatMap(_rdd_j1_dedup_flatmap)
        .reduceByKey(_rdd_keep_first, numPartitions=parts)
        .map(_rdd_j1_to_zip_acc)
        .reduceByKey(j1_combine_acc, numPartitions=parts)
        .collect()
    )
    return j1_finalize(dict(collected))


def run_j2_mr_rdd(
    features_df: DataFrame,
    num_partitions: int | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J2 via PySpark RDD flatMap + reduceByKey."""
    ensure_pyspark_python314_compat()
    _ensure_worker_pyfiles(features_df.sparkSession)
    base_rdd = features_df.select(
        "seller_state", "customer_state", "delivery_days", "is_late", "low_score_m1"
    ).rdd
    parts = num_partitions if num_partitions and num_partitions > 0 else base_rdd.getNumPartitions()
    collected = (
        base_rdd.flatMap(_rdd_j2_flatmap)
        .reduceByKey(j2_combine_acc, numPartitions=parts)
        .collect()
    )
    return j2_finalize(dict(collected))


def run_j3_mr_rdd(
    orders_df: DataFrame,
    num_partitions: int | None = None,
) -> dict[tuple[str, str], dict[str, int]]:
    """Run J3 via PySpark RDD flatMap + reduceByKey."""
    ensure_pyspark_python314_compat()
    _ensure_worker_pyfiles(orders_df.sparkSession)
    if "reviews" in orders_df.columns:
        base_rdd = orders_df.select(
            F.col("reviews.review_score").alias("_scores"),
            F.col("reviews.comment_title").alias("_titles"),
            F.col("reviews.comment_message").alias("_msgs"),
        ).rdd
        mapper = _rdd_j3_flatmap_nested
    else:
        base_rdd = orders_df.select("review_score", "comment_title", "comment_message").rdd
        mapper = _rdd_j3_flatmap_flat

    parts = num_partitions if num_partitions and num_partitions > 0 else base_rdd.getNumPartitions()
    collected = base_rdd.flatMap(mapper).reduceByKey(operator.add, numPartitions=parts).collect()
    return j3_finalize(dict(collected))


def run_j4_mr_rdd(
    features_df: DataFrame,
    num_partitions: int | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J4 via PySpark RDD flatMap + reduceByKey."""
    ensure_pyspark_python314_compat()
    _ensure_worker_pyfiles(features_df.sparkSession)
    base_rdd = features_df.select(
        "most_expensive_item_category", "order_year_month", "low_score_m1"
    ).rdd
    parts = num_partitions if num_partitions and num_partitions > 0 else base_rdd.getNumPartitions()
    collected = (
        base_rdd.flatMap(_rdd_j4_flatmap)
        .reduceByKey(j4_combine_acc, numPartitions=parts)
        .collect()
    )
    return j4_finalize(dict(collected))


# ---------------------------------------------------------------------------
# DF implementations (Spark DataFrame / SQL groupBy().agg())
# ---------------------------------------------------------------------------


def _trimmed_nonempty_col(col: Column) -> Column:
    trimmed = F.trim(col.cast("string"))
    return F.when(trimmed.isNull() | (trimmed == ""), F.lit(None).cast("string")).otherwise(trimmed)


def run_j1_df(geo_df: DataFrame) -> dict[str, dict[str, Any]]:
    """Run J1 via Spark DataFrame deduplication and groupBy().agg()."""
    trimmed_zip = _trimmed_nonempty_col(F.col("zip_code_prefix"))
    zip5 = F.when(trimmed_zip.isNull(), F.lit(None).cast("string")).otherwise(
        F.lpad(trimmed_zip, 5, "0")
    )
    lat_col = F.col("lat").cast("double")
    lng_col = F.col("lng").cast("double")
    state_col = _trimmed_nonempty_col(F.col("state"))

    dedup = (
        geo_df.select(
            zip5.alias("zip_code_prefix"),
            lat_col.alias("lat"),
            lng_col.alias("lng"),
            F.col("city").cast("string").alias("city"),
            state_col.alias("state"),
        )
        .filter(
            F.col("zip_code_prefix").isNotNull()
            & F.col("lat").isNotNull()
            & F.col("lng").isNotNull()
            & ~F.isnan(F.col("lat"))
            & ~F.isnan(F.col("lng"))
            & F.col("lat").between(BRAZIL_LAT_MIN, BRAZIL_LAT_MAX)
            & F.col("lng").between(BRAZIL_LNG_MIN, BRAZIL_LNG_MAX)
        )
        .dropDuplicates(["zip_code_prefix", "lat", "lng", "city", "state"])
    )

    agg_rows = (
        dedup.groupBy("zip_code_prefix")
        .agg(
            F.count(F.lit(1)).cast("long").alias("row_count"),
            F.sum("lat").cast("double").alias("sum_lat"),
            F.sum("lng").cast("double").alias("sum_lng"),
            F.avg("lat").cast("double").alias("mean_lat"),
            F.avg("lng").cast("double").alias("mean_lng"),
            F.min("lat").cast("double").alias("min_lat"),
            F.max("lat").cast("double").alias("max_lat"),
            F.min("lng").cast("double").alias("min_lng"),
            F.max("lng").cast("double").alias("max_lng"),
        )
        .collect()
    )
    return {
        row["zip_code_prefix"]: {
            "row_count": int(row["row_count"]),
            "sum_lat": float(row["sum_lat"]),
            "sum_lng": float(row["sum_lng"]),
            "mean_lat": float(row["mean_lat"]),
            "mean_lng": float(row["mean_lng"]),
            "min_lat": float(row["min_lat"]),
            "max_lat": float(row["max_lat"]),
            "min_lng": float(row["min_lng"]),
            "max_lng": float(row["max_lng"]),
        }
        for row in agg_rows
    }


def run_j2_df(features_df: DataFrame) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J2 via Spark DataFrame groupBy().agg()."""
    deliv_col = F.col("delivery_days").cast("double")
    deliv_valid = deliv_col.isNotNull() & ~F.isnan(deliv_col)
    is_late_col = F.col("is_late").cast("int")
    low_m1_col = F.col("low_score_m1").cast("int")

    base = features_df.select(
        _trimmed_nonempty_col(F.col("seller_state")).alias("seller_state"),
        _trimmed_nonempty_col(F.col("customer_state")).alias("customer_state"),
        deliv_col.alias("delivery_days"),
        is_late_col.alias("is_late"),
        low_m1_col.alias("low_score_m1"),
    ).filter(F.col("seller_state").isNotNull() & F.col("customer_state").isNotNull())

    agg_rows = (
        base.groupBy("seller_state", "customer_state")
        .agg(
            F.count(F.lit(1)).cast("long").alias("order_count"),
            F.sum(F.when(deliv_valid, 1).otherwise(0)).cast("long").alias("_deliv_count"),
            F.sum(F.when(deliv_valid, deliv_col).otherwise(F.lit(0.0)))
            .cast("double")
            .alias("sum_delivery_days"),
            F.sum(F.when(is_late_col.isin(0, 1), 1).otherwise(0)).cast("long").alias("_late_elig"),
            F.sum(F.when(is_late_col == 1, 1).otherwise(0)).cast("long").alias("late_count"),
            F.sum(F.when(low_m1_col.isin(0, 1), 1).otherwise(0)).cast("long").alias("reviewed_count"),
            F.sum(F.when(low_m1_col == 1, 1).otherwise(0)).cast("long").alias("low_score_m1_count"),
        )
        .select(
            "seller_state",
            "customer_state",
            "order_count",
            "reviewed_count",
            "sum_delivery_days",
            "late_count",
            "low_score_m1_count",
            F.when(
                F.col("_deliv_count") > 0,
                F.col("sum_delivery_days") / F.col("_deliv_count"),
            )
            .otherwise(F.lit(None).cast("double"))
            .alias("avg_delivery_days"),
            F.when(
                F.col("_late_elig") > 0,
                F.lit(100.0) * F.col("late_count") / F.col("_late_elig"),
            )
            .otherwise(F.lit(None).cast("double"))
            .alias("late_rate_pct"),
            F.when(
                F.col("reviewed_count") > 0,
                F.lit(100.0) * F.col("low_score_m1_count") / F.col("reviewed_count"),
            )
            .otherwise(F.lit(None).cast("double"))
            .alias("low_rate_pct"),
        )
        .collect()
    )

    return {
        (row["seller_state"], row["customer_state"]): {
            "order_count": int(row["order_count"]),
            "reviewed_count": int(row["reviewed_count"]),
            "sum_delivery_days": float(row["sum_delivery_days"]),
            "late_count": int(row["late_count"]),
            "low_score_m1_count": int(row["low_score_m1_count"]),
            "avg_delivery_days": (
                float(row["avg_delivery_days"]) if row["avg_delivery_days"] is not None else None
            ),
            "late_rate_pct": (
                float(row["late_rate_pct"]) if row["late_rate_pct"] is not None else None
            ),
            "low_rate_pct": (
                float(row["low_rate_pct"]) if row["low_rate_pct"] is not None else None
            ),
        }
        for row in agg_rows
    }


def run_j3_df(orders_df: DataFrame) -> dict[tuple[str, str], dict[str, int]]:
    """Run J3 via Spark DataFrame SQL tokenization and groupBy().count() (zero Python UDFs)."""
    if "reviews" in orders_df.columns:
        rev_df = orders_df.select(F.explode("reviews").alias("rev")).select(
            F.col("rev.review_score").cast("int").alias("review_score"),
            F.col("rev.comment_title").cast("string").alias("comment_title"),
            F.col("rev.comment_message").cast("string").alias("comment_message"),
        )
    else:
        rev_df = orders_df.select(
            F.col("review_score").cast("int").alias("review_score"),
            F.col("comment_title").cast("string").alias("comment_title"),
            F.col("comment_message").cast("string").alias("comment_message"),
        )

    rev_df = rev_df.filter(F.col("review_score").isNotNull()).withColumn(
        "rating_group",
        F.when(F.col("review_score") <= 2, F.lit(RATING_GROUP_LOW))
        .when(F.col("review_score") == 3, F.lit(RATING_GROUP_MID))
        .otherwise(F.lit(RATING_GROUP_HIGH)),
    )

    raw_text = F.concat_ws(
        " ",
        F.coalesce(F.col("comment_title"), F.lit("")),
        F.coalesce(F.col("comment_message"), F.lit("")),
    )
    no_combining = F.regexp_replace(F.lower(raw_text), r"\p{M}+", "")
    ascii_norm = F.translate(no_combining, PT_DIACRITIC_SRC, PT_DIACRITIC_DST)
    letters_only = F.trim(F.regexp_replace(ascii_norm, r"[^a-z]+", " "))

    words_df = (
        rev_df.select("rating_group", F.explode(F.split(letters_only, r"\s+")).alias("word"))
        .filter((F.length(F.col("word")) >= 3) & (~F.col("word").isin(*PT_STOPWORDS_SORTED)))
        .groupBy("rating_group", "word")
        .agg(F.count(F.lit(1)).cast("long").alias("count"))
    )

    return {
        (row["rating_group"], row["word"]): {"count": int(row["count"])}
        for row in words_df.collect()
    }


def run_j4_df(features_df: DataFrame) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J4 via Spark DataFrame groupBy().agg()."""
    low_m1_col = F.col("low_score_m1").cast("int")
    base = features_df.select(
        _trimmed_nonempty_col(F.col("most_expensive_item_category")).alias(
            "most_expensive_item_category"
        ),
        _trimmed_nonempty_col(F.col("order_year_month")).alias("order_year_month"),
        low_m1_col.alias("low_score_m1"),
    ).filter(
        F.col("most_expensive_item_category").isNotNull() & F.col("order_year_month").isNotNull()
    )

    agg_rows = (
        base.groupBy("most_expensive_item_category", "order_year_month")
        .agg(
            F.count(F.lit(1)).cast("long").alias("order_count"),
            F.sum(F.when(low_m1_col.isin(0, 1), 1).otherwise(0)).cast("long").alias("reviewed_count"),
            F.sum(F.when(low_m1_col == 1, 1).otherwise(0)).cast("long").alias("low_score_m1_count"),
        )
        .withColumn(
            "low_rate_pct",
            F.when(
                F.col("reviewed_count") > 0,
                F.lit(100.0) * F.col("low_score_m1_count") / F.col("reviewed_count"),
            ).otherwise(F.lit(None).cast("double")),
        )
        .collect()
    )

    return {
        (row["most_expensive_item_category"], row["order_year_month"]): {
            "order_count": int(row["order_count"]),
            "reviewed_count": int(row["reviewed_count"]),
            "low_score_m1_count": int(row["low_score_m1_count"]),
            "low_rate_pct": (
                float(row["low_rate_pct"]) if row["low_rate_pct"] is not None else None
            ),
        }
        for row in agg_rows
    }


_RDD_RUNNERS = {
    "J1": run_j1_mr_rdd,
    "J2": run_j2_mr_rdd,
    "J3": run_j3_mr_rdd,
    "J4": run_j4_mr_rdd,
}

_DF_RUNNERS = {
    "J1": run_j1_df,
    "J2": run_j2_df,
    "J3": run_j3_df,
    "J4": run_j4_df,
}


def run_mr_rdd(
    job: str,
    df: DataFrame,
    num_partitions: int | None = None,
) -> dict[Any, dict[str, Any]]:
    """Dispatch an MR-RDD job by name ('J1'..'J4')."""
    key = job.upper()
    if key not in _RDD_RUNNERS:
        raise ValueError(f"Unsupported MapReduce job: {job!r}. Expected J1..J4.")
    return _RDD_RUNNERS[key](df, num_partitions=num_partitions)


def run_df(job: str, df: DataFrame) -> dict[Any, dict[str, Any]]:
    """Dispatch a Spark DataFrame job by name ('J1'..'J4')."""
    key = job.upper()
    if key not in _DF_RUNNERS:
        raise ValueError(f"Unsupported MapReduce job: {job!r}. Expected J1..J4.")
    return _DF_RUNNERS[key](df)


# ---------------------------------------------------------------------------
# Cross-engine numerical parity verification
# ---------------------------------------------------------------------------


def verify_cross_engine_parity(
    results_by_engine: dict[str, dict[Any, dict[str, Any]]],
    float_tol: float = 1e-9,
    job_name: str = "",
) -> dict[str, Any]:
    """Assert exact integer parity (0 diff) and float parity (< float_tol) across all engines."""
    if len(results_by_engine) < 2:
        raise ValueError("verify_cross_engine_parity requires at least 2 engines.")

    engine_names = list(results_by_engine.keys())
    ref_name = engine_names[0]
    ref = results_by_engine[ref_name]
    ref_keys = set(ref.keys())

    overall_max_int = 0
    overall_max_float = 0.0
    per_engine: dict[str, dict[str, Any]] = {
        ref_name: {"key_count": len(ref), "max_int_diff": 0, "max_float_diff": 0.0}
    }

    for eng in engine_names[1:]:
        cand = results_by_engine[eng]
        cand_keys = set(cand.keys())
        if ref_keys != cand_keys:
            missing = sorted(ref_keys - cand_keys)[:5]
            extra = sorted(cand_keys - ref_keys)[:5]
            raise AssertionError(
                f"[{job_name}] Key mismatch between {ref_name} ({len(ref_keys)}) and "
                f"{eng} ({len(cand_keys)}): missing={missing}, extra={extra}"
            )

        eng_max_int = 0
        eng_max_float = 0.0
        for key, ref_metrics in ref.items():
            cand_metrics = cand[key]
            if set(ref_metrics.keys()) != set(cand_metrics.keys()):
                raise AssertionError(
                    f"[{job_name}] Field mismatch on key={key!r} for {eng}: "
                    f"{set(ref_metrics.keys())} vs {set(cand_metrics.keys())}"
                )
            for field, ref_val in ref_metrics.items():
                cand_val = cand_metrics[field]
                if isinstance(ref_val, int) and not isinstance(ref_val, bool):
                    if not (isinstance(cand_val, int) and not isinstance(cand_val, bool)):
                        raise AssertionError(
                            f"[{job_name}] Expected int on {eng} key={key!r} field={field}: "
                            f"{ref_val!r} vs {cand_val!r}"
                        )
                    diff_i = abs(ref_val - cand_val)
                    if diff_i != 0:
                        raise AssertionError(
                            f"[{job_name}] Integer mismatch on {eng} key={key!r} field={field}: "
                            f"{ref_val} vs {cand_val}"
                        )
                    if diff_i > eng_max_int:
                        eng_max_int = diff_i
                elif ref_val is None or cand_val is None:
                    if ref_val is not None or cand_val is not None:
                        raise AssertionError(
                            f"[{job_name}] Null mismatch on {eng} key={key!r} field={field}: "
                            f"{ref_val!r} vs {cand_val!r}"
                        )
                else:
                    ref_f = float(ref_val)
                    cand_f = float(cand_val)
                    if not (math.isfinite(ref_f) and math.isfinite(cand_f)):
                        raise AssertionError(
                            f"[{job_name}] Non-finite float on {eng} key={key!r} field={field}: "
                            f"{ref_f} vs {cand_f}"
                        )
                    diff_f = abs(ref_f - cand_f)
                    if diff_f >= float_tol:
                        raise AssertionError(
                            f"[{job_name}] Float parity exceeded tolerance ({float_tol}) on "
                            f"{eng} key={key!r} field={field}: {ref_f} vs {cand_f} (diff={diff_f})"
                        )
                    if diff_f > eng_max_float:
                        eng_max_float = diff_f

        overall_max_int = max(overall_max_int, eng_max_int)
        overall_max_float = max(overall_max_float, eng_max_float)
        per_engine[eng] = {
            "key_count": len(cand),
            "max_int_diff": eng_max_int,
            "max_float_diff": eng_max_float,
        }

    return {
        "job": job_name,
        "engines": engine_names,
        "key_count": len(ref),
        "passed": True,
        "float_tol": float_tol,
        "max_int_diff": overall_max_int,
        "max_float_diff": overall_max_float,
        "per_engine": per_engine,
    }


def read_olist_sources(spark: SparkSession) -> dict[str, DataFrame]:
    """Read raw geolocation, clean_orders, and order_features_clean_orders from MongoDB."""
    from spark_session import read as read_mongo_collection

    return {
        "geolocation_raw": read_mongo_collection(spark, "geolocation_raw"),
        "clean_orders": read_mongo_collection(spark, "clean_orders"),
        "order_features_clean_orders": read_mongo_collection(
            spark, "order_features_clean_orders"
        ),
    }
