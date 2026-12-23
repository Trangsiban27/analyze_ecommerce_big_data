# V6 Chapter 2 · Read-only MongoDB → Spark audit

**Status:** `BLOCKED_OR_FAILED`

## Scope and safety

Read-only audit of the approved Olist registry/manifest and the five raw Mongo collections using PyMongo and the MongoDB Spark Connector. The runner issues no MongoDB insert, update, delete, DDL, or publish operation. Spark event logging is disabled.

## Source lineage

- Source run: `unavailable`
- Data version: `unavailable`
- Manifest SHA-256: `unavailable`
- Scope/stage/approval: `unavailable` / `unavailable` / `unavailable`
- Repair run: `not present`

## Blocker

`Py4JJavaError: An error occurred while calling o46.cache.
: com.mongodb.spark.sql.connector.exceptions.MongoSparkException: Partitioning failed. Partitioner calling collStats command failed
	at com.mongodb.spark.sql.connector.read.MongoInputPartitionHelper.generateMongoBatchPartitions(MongoInputPartitionHelper.java:79)
	at com.mongodb.spark.sql.connector.read.MongoBatch.planInputPartitions(MongoBatch.java:52)
	at org.apache.spark.sql.execution.datasources.v2.BatchScanExec.inputPartitions$lzycompute(BatchScanExec.scala:59)
	at org.apache.spark.sql.execution.datasources.v2.BatchScanExec.inputPartitions(BatchScanExec.scala:59)
	at org.apache.spark.sql.execution.datasources.v2.DataSourceV2ScanExecBase.supportsColumnar(DataSourceV2ScanExecBase.scala:179)
	at org.apache.spark.sql.execution.datasources.v2.DataSourceV2ScanExecBase.supportsColumnar$(DataSourceV2ScanExecBase.scala:175)
	at org.apache.spark.sql.execution.datasources.v2.BatchScanExec.supportsColumnar(BatchScanExec.scala:36)
	at org.apache.spark.sql.execution.datasources.v2.DataSourceV2Strategy.apply(DataSourceV2Strategy.scala:162)
	at org.apache.spark.sql.catalyst.planning.QueryPlanner.$anonfun$plan$1(QueryPlanner.scala:63)
	at scala.collect`

## Interpretation

This audit validates raw Mongo→Spark read fidelity, registered provenance/counts, child-array shape, child keys, and order-level amount conservation. It does not mutate or repair source data and does not claim that payment totals must equal item price plus freight.
