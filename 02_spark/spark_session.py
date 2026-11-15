"""Create a UTC Spark session and read MongoDB collections."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession


SPARK_SQL_TIMEZONE = "UTC"
SPARK_SQL_SHUFFLE_PARTITIONS = "8"
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "olist")
URI = os.getenv("MONGO_URI", f"mongodb://127.0.0.1:27017/{MONGO_DATABASE}")
MONGO_CONNECTOR = "org.mongodb.spark:mongo-spark-connector_2.12:10.4.0"


def configure_java_runtime() -> None:
    """Find Homebrew OpenJDK 17 when the shell has not configured JAVA_HOME."""
    configured_home = os.getenv("JAVA_HOME")
    if configured_home and (Path(configured_home) / "bin" / "java").is_file():
        java_bin = str(Path(configured_home) / "bin")
        os.environ["PATH"] = java_bin + os.pathsep + os.getenv("PATH", "")
        return

    candidates: list[str] = []
    try:
        result = subprocess.run(
            ["brew", "--prefix", "openjdk@17"],
            check=True,
            capture_output=True,
            text=True,
        )
        candidates.append(result.stdout.strip())
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass

    candidates.extend(("/opt/homebrew/opt/openjdk@17", "/usr/local/opt/openjdk@17"))
    for candidate in candidates:
        java_home = Path(candidate)
        if (java_home / "bin" / "java").is_file():
            os.environ["JAVA_HOME"] = str(java_home)
            os.environ["PATH"] = (
                str(java_home / "bin") + os.pathsep + os.getenv("PATH", "")
            )
            return

    raise RuntimeError(
        "Java Runtime chưa được cấu hình. Cài OpenJDK 17 bằng "
        "`brew install openjdk@17`, hoặc đặt biến JAVA_HOME."
    )


def create_spark_session(app_name: str = "olist") -> SparkSession:
    """Create/reuse Spark with the MongoDB connector and UTC SQL timezone."""
    configure_java_runtime()
    spark = (
        SparkSession.builder.master("local[*]")
        .appName(app_name)
        .config("spark.jars.packages", MONGO_CONNECTOR)
        .config("spark.mongodb.read.connection.uri", URI)
        .config("spark.mongodb.write.connection.uri", URI)
        .config("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
        .config("spark.sql.shuffle.partitions", SPARK_SQL_SHUFFLE_PARTITIONS)
        .config("spark.driver.memory", "4g")
        .getOrCreate()
    )
    # Apply the project Spark settings even when this process reuses a session.
    spark.conf.set("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
    spark.conf.set("spark.sql.shuffle.partitions", SPARK_SQL_SHUFFLE_PARTITIONS)
    return spark


def get_spark(app: str = "olist") -> SparkSession:
    """Backward-compatible alias for create_spark_session."""
    return create_spark_session(app)


def read(spark: SparkSession, coll: str = "orders") -> DataFrame:
    """Read a collection from the olist database as a Spark DataFrame."""
    return (
        spark.read.format("mongodb")
        .option("database", MONGO_DATABASE)
        .option("collection", coll)
        .option("sampleSize", 20_000)
        .load()
    )


def main() -> None:
    spark = create_spark_session("olist-orders-schema")
    try:
        orders = read(spark, "orders")
        orders.printSchema()
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
