"""Build catalog price counts from visible SKU listings using Spark MapReduce."""

import json
import os
from pathlib import Path
from uuid import uuid4

from pymongo import MongoClient
from pyspark.sql import SparkSession
from pyspark.sql.types import LongType, StringType, StructField, StructType

from catalog_price_bands import PRICE_BANDS, facet_manifest_id, facet_scope_id, price_band_for

LISTING_SCHEMA = StructType([
    StructField("category_id", StringType()),
    StructField("seller_id", StringType()),
    StructField("price_minor", LongType()),
])
READ_PIPELINE = [
    {"$match": {"visible": True}},
    {"$project": {"category_id": 1, "seller_id": 1, "price_minor": 1}},
]


def contributions(row):
    band = price_band_for(row.price_minor)
    counts = tuple(int(code == band) for code in PRICE_BANDS)
    yield (row.category_id, ""), counts
    yield (row.category_id, row.seller_id), counts


def merge_counts(left, right):
    return tuple(a + b for a, b in zip(left, right, strict=True))


def revision(db):
    return int(db.catalog_meta.find_one({"_id": "revision"})["value"])


def build_facets(spark, uri, db, source_revision, partitions):
    listings = (
        spark.read.format("mongodb")
        .schema(LISTING_SCHEMA)
        .option("connection.uri", uri)
        .option("database", db.name)
        .option("collection", "catalog_listings")
        .option("aggregation.pipeline", json.dumps(READ_PIPELINE))
        .option("partitioner", "com.mongodb.spark.sql.connector.read.partitioner.PaginateIntoPartitionsPartitioner")
        .option("partitioner.options.max.number.of.partitions", partitions)
        .load()
        .rdd
    )
    print(f"MongoDB input partitions={listings.getNumPartitions()} reduce partitions={partitions}")
    counts = listings.flatMap(contributions).reduceByKey(merge_counts, partitions)

    batch = uuid4().hex
    pending = []
    scopes = skus = 0
    for (category_id, seller_id), band_counts in counts.toLocalIterator():
        pending.append({
            "_id": facet_scope_id(batch, category_id, seller_id),
            "counts": dict(zip(PRICE_BANDS, band_counts, strict=True)),
        })
        scopes += 1
        if not seller_id:
            skus += sum(band_counts)
        if len(pending) == 500:
            db.catalog_price_facets.insert_many(pending)
            pending.clear()
    if pending:
        db.catalog_price_facets.insert_many(pending)

    # Writers update catalog_listings and the catalog revision in one transaction.
    if revision(db) != source_revision:
        db.catalog_price_facets.delete_many({"_id.batch": batch})
        raise RuntimeError("Catalog changed while computing price counts. Run the job again.")
    result = db.catalog_meta.update_one(
        {"_id": facet_manifest_id(source_revision)},
        {"$setOnInsert": {"batch": batch}},
        upsert=True,
    )
    if result.upserted_id is None:
        db.catalog_price_facets.delete_many({"_id.batch": batch})
    print(f"Catalog revision={source_revision} scopes={scopes} visible SKUs={skus}")


def main():
    uri = os.environ["MONGO_URI"]
    partitions = int(os.getenv("CATALOG_SPARK_PARTITIONS", "4"))
    with MongoClient(uri, serverSelectionTimeoutMS=5_000) as client:
        db = client.get_default_database()
        source_revision = revision(db)
        if db.catalog_meta.find_one({"_id": facet_manifest_id(source_revision)}):
            print(f"Catalog price counts already published for revision={source_revision}")
            return
        jars = ",".join(str(jar) for jar in sorted(Path("/opt/mongo-jars").glob("*.jar")))
        spark = (
            SparkSession.builder.appName("olist-catalog-price-facets")
            .master(os.getenv("CATALOG_SPARK_MASTER", "local[4]"))
            .config("spark.jars", jars)
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        spark.sparkContext.setLogLevel("WARN")
        spark.sparkContext.addPyFile(str(Path(__file__).with_name("catalog_price_bands.py")))
        try:
            build_facets(spark, uri, db, source_revision, partitions)
        finally:
            spark.stop()


if __name__ == "__main__":
    main()
