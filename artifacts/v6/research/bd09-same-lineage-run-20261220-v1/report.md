# BD-09 same-lineage technical run

**Run date:** 2026-12-20
**Result:** PASS for a same-source-lineage technical run across MongoDB, PySpark repair/features/read models, retrospective ML/R artifacts, and authenticated Research/statistics APIs.
**Research scope:** Retrospective only; protocol `draft`, test independence `partially_exposed`.

## Source and lineage

The run used an isolated staging MongoDB instance on host port 27018 and the fixed Olist CSV snapshot. The raw source manifest, G0, G1, E1, E8, Spark repair, feature output, read models, and both API response paths resolve to this same approved source generation:

| Field | Value |
|---|---|
| Source run ID | `ca33f828ff3540c19b26aa22150a56ef` |
| Data version | `1` |
| Source manifest SHA-256 | `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5` |
| Scope / stage / approval | `RAW_DATASET / REPAIRED / APPROVED` |
| Repair run ID | `599820c54450430f9cf79860f95a361d` |
| Feature run ID | `53e11c2b7b8b4d2fb4a3f3ea8807a43d` |
| Precompute run ID | `85a99376df1645a18b33aab6616b0c60` |
| Code commit used for the recorded replay | `ce63c7f` |

The E8 manifest's nine source-file hashes match the Mongo source manifest's nine hashes exactly. Thus, although the research branch reads the checked-in CSV snapshot, it reads the exact snapshot registered by this Mongo source run.

## Runtime evidence

| Stage | Result | Key evidence |
|---|---|---|
| Raw source review | PASS | Admin API audit has a raw approval and a repaired-source approval. The repaired approval records the source digest and repair run ID. |
| Spark R1 repair | PASS | `clean_orders` 99,441; `clean_products` 32,951; `clean_sellers` 3,095; `clean_geo_zip` 19,011; `clean_geo_city` 6,343; 16 repair log rows. Repair code SHA-256: `a3ec2bc6da404b6b40fd16aba315ec948a4876e8316193621feda3ca9ea92b52`. |
| Clean order features | PASS | 96,478 rows in `order_features_clean_orders`; feature run `53e11c2b7b8b4d2fb4a3f3ea8807a43d`. Parquet SHA-256: `bc7f058606aa93b8765cae4c0671d52aceddf41f63e2dad29ec325d8a88e9afa`. |
| Spark read models | PASS | `orders_view` 96,478; `route_matrix` 410; `agg_sellers` 2,970; `geo_grid` 1,264. The precompute record binds these to the same repair and feature run. |
| G0/G1 | PASS | New development-only artifacts record `REPAIRED / APPROVED` source lineage. G1 selection used train/validation data; test metrics were not used for development selection. |
| E1/E8 | PASS | E1 is `MEASURED_RETROSPECTIVE`; five model rows, primary cohort 25,844 candidates / 13,868 matured / 13,558 labeled / 1,377 positive. E8 was generated against the same E1 protocol and same source lineage. |
| Protected Research API | PASS | Authenticated `GET /research/v6` returned HTTP 200, `available=true`, one item, and `input_hashes_verified=true`. The item lineage is `REPAIRED / APPROVED` and protocol SHA-256 is `a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361`. |
| Statistics API | PASS | Authenticated `/stats/overview` and `/stats/timeseries` both returned HTTP 200. Overview returned 99,441 orders, 96,478 delivered orders and revenue R$ 16,008,872.12 from `orders_view`. Its `source_generation` includes this source, feature and precompute run. |

## Lineage shape and model feature policy

```mermaid
flowchart LR
  CSV[Fixed 9-file Olist snapshot] --> Mongo[Approved Mongo source ca33…]
  Mongo --> Repair[PySpark R1 repair]
  Repair --> Features[96,478 clean order features]
  Features --> ReadModels[4 Mongo read models]
  ReadModels --> StatsAPI[Authenticated stats APIs]
  CSV --> G0[G0 development split]
  G0 --> G1[G1 development models]
  G1 --> E1[E1 retrospective metrics]
  CSV --> E8[E8 R selection audit]
  E1 --> ResearchAPI[Protected Research API]
  E8 --> ResearchAPI
  Mongo --> ResearchAPI
```

The ML/R branch intentionally uses the fixed raw source snapshot for checkout-time `A_core` predictors. The Spark clean feature collection contains later order, delivery and review attributes and is not substituted into this model, which would introduce post-purchase information. The run is therefore lineage-aligned with two branches from the approved source root, rather than claiming that post-purchase Spark features trained the checkout-time model.

## Reproduction entry points

The full phase used these project entry points against the isolated source generation:

```sh
.venv/bin/python 02_spark/repair.py --mongo-uri "$STAGE_WRITER_URI"
.venv/bin/python 02_spark/features.py --orders-collection clean_orders --mongo-uri "$STAGE_WRITER_URI" --output-dir artifacts/v6/research/bd09-fresh-lineage-spark-bridge-20261220-v1/features
.venv/bin/python 02_spark/precompute_views.py --mongo-uri "$STAGE_WRITER_URI" --database olist --orders-collection clean_orders --features-collection order_features_clean_orders --write-mongo
.venv/bin/python 04_ml/preflight_v6.py --data-dir dataset --mongo-uri "$STAGE_WRITER_URI" --mongo-db olist --source-run-id ca33f828ff3540c19b26aa22150a56ef --boundaries 2016-09-01T00:00:00 2017-09-01T00:00:00 2018-01-01T00:00:00 2018-05-01T00:00:00 2018-09-01T00:00:00 --observation-end 2018-09-02T23:59:59 --horizons 30 60 90 --output-dir artifacts/v6/research/g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1
env V6_SPARK_GBT_DOCKER_IMAGE=olist-ch2-spark-runner:local .venv/bin/python 04_ml/run_v6_development.py --preflight-dir artifacts/v6/research/g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --data-dir dataset --output-dir artifacts/v6/research/g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1
env V6_SPARK_GBT_DOCKER_IMAGE=olist-ch2-spark-runner:local .venv/bin/python 04_ml/run_v6_retrospective.py freeze --g0-dir artifacts/v6/research/g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --g1-dir artifacts/v6/research/g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --data-dir dataset --output-dir artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1
env V6_SPARK_GBT_DOCKER_IMAGE=olist-ch2-spark-runner:local .venv/bin/python 04_ml/run_v6_retrospective.py measure --g0-dir artifacts/v6/research/g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --g1-dir artifacts/v6/research/g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --data-dir dataset --output-dir artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --protocol-sha256 a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361
.venv/bin/python 04_ml/run_v6_e8.py --source dataset --retrospective-dir artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --g1-dir artifacts/v6/research/g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --output-dir artifacts/v6/research/e8-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1 --protocol-sha256 a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361
```

The Admin approvals and authenticated API reads were exercised through the isolated local FastAPI service. Credentials are excluded. The source approval flow is documented in the Admin API and audit data.

## Limits

- This is same-lineage technical acceptance, not independent validation. The fixed dataset has no fresh order stream; H=60 remains a historical retrospective proxy.
- Protocol status remains `draft`, and the test set remains `partially_exposed`.
- Stats API acceptance is recorded; this phase did not capture a browser screenshot of the dashboard against the isolated staging database.
- No multi-node scale-out, production performance, causal or online-quality claim is made.

See [machine-readable acceptance](acceptance.json), [G0](../g0-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/protocol_manifest.json), [G1](../g1-development-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/development_run.json), [E1](../e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/retrospective_run.json), [E8](../e8-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/e8_manifest.json), and [feature export](../bd09-fresh-lineage-spark-bridge-20261220-v1/features/order_features_clean_orders.parquet).
