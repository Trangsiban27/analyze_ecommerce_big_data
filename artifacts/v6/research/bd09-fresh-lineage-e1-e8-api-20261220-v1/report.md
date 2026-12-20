# Fresh-lineage E1/E8 and Research API replay

**Run date:** 2026-12-20 (UTC)
**Result:** E1/E8 replay and authenticated Research API availability PASS for the recorded lineage.
**Overall BD-09:** PARTIAL. This run does not establish a complete MongoDB → Spark → R/ML → dashboard data path.

## Scope

This phase created a new G0 development protocol, trained G1 models, replayed E1 retrospective evaluation, ran the E8 selection audit, and queried the protected `/research/v6` API. It also added a container-backed Spark GBT replay path so the retrospective run uses the pinned Spark 3.5.3 environment instead of a host Java installation.

The source is the fixed checked-in Olist CSV snapshot. E1, E8, G0, and G1 all carry this approved registry lineage:

| Field | Value |
|---|---|
| Source run | `ca33f828ff3540c19b26aa22150a56ef` |
| Data version | `1` |
| Manifest SHA-256 | `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5` |
| Scope | `RAW_DATASET` |
| Source stage | `RAW_READY` |
| Approval | `APPROVED` |

## Results

- G0 produced the development split and feature protocol artifacts; G1 produced the development model artifacts using train/validation data.
- E1 completed with `MEASURED_RETROSPECTIVE`, protocol SHA-256 `7464c068e5348033c3814a71f32ad8803bc3a72ce8c335279ceaba5d62641f7f`, and five reported model rows. Its primary scenario has 25,844 candidates, 13,868 matured orders, 13,558 labeled orders, and 1,377 positive labels.
- E8 completed under the same protocol and source lineage. It generated selection profile, group, prevalence, SMD, review, association, and session-info outputs; the E8 manifest records no missing R artifacts.
- Authenticated `GET /research/v6` returned HTTP 200 with `available=true` and one dashboard item. The item returned `input_hashes_verified=true`, the same source lineage and protocol hash, and the E1/E8 status fields shown above. The request used the isolated staging API and the existing local demo principal `admin.ops@olist.demo` with `ADMIN` and `RESEARCHER` roles; no credential is stored in this artifact.
- The Spark GBT worker ran inside the pinned project Spark image with Docker networking disabled and read-only source-code mount. The E1 runner recorded `development_scores_reproduced=true`.
- A later isolated Spark repair retry was also attempted from the pinned image against the staging DB. It reached the geography-match collect, then the Java gateway exited. A post-run read-only Mongo check confirmed `READY / RAW_READY / APPROVED`, no repair run or writer lock, zero documents in all five clean collections, and zero `repair_log` rows.

## Limits and open work

- The new Mongo source is still `RAW_READY`. Four repair attempts in total (two native-host attempts and two container attempts) failed before publishing clean output. The latest container run failed at `annotate_geography_match(...).collect()` with the Spark Java gateway gone; the root cause was not established. A post-run read-only check confirmed no repair lock or published clean output. This report does not mark repair, features, read models, or their end-to-end integration as passed for this generation.
- Research artifacts were regenerated from the checked-in CSV snapshot while carrying the approved source registry identity. The API confirms lineage-compatible artifact selection, but this is not evidence that E1/E8 consumed Mongo-derived Spark outputs.
- The evaluation remains retrospective on a static historical snapshot: formal protocol status is `draft` and test independence status is `partially_exposed`. No prospective 60-day evaluation, independent test claim, causal claim, or scale-out claim is made.
- The prior raw-ingest-to-KPI acceptance remains valid for its own isolated run; it is separate evidence and is not joined to this E1/E8 run as if it were one end-to-end execution.

## Reproduction and evidence

E1 command (Spark GBT container selected through the environment variable):

```sh
V6_SPARK_GBT_DOCKER_IMAGE=olist-ch2-spark-runner:local \
  .venv/bin/python 04_ml/run_v6_retrospective.py measure \
    --g0-dir artifacts/v6/research/g0-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1 \
    --g1-dir artifacts/v6/research/g1-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1 \
    --data-dir dataset \
    --output-dir artifacts/v6/research/e1-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2 \
    --protocol-sha256 7464c068e5348033c3814a71f32ad8803bc3a72ce8c335279ceaba5d62641f7f
```

E8 was run against that E1 output and the same G1 directory with this command:

```sh
.venv/bin/python 04_ml/run_v6_e8.py \
  --source dataset \
  --retrospective-dir artifacts/v6/research/e1-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2 \
  --g1-dir artifacts/v6/research/g1-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1 \
  --output-dir artifacts/v6/research/e8-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2 \
  --protocol-sha256 7464c068e5348033c3814a71f32ad8803bc3a72ce8c335279ceaba5d62641f7f
```

Key files:

- [G0 protocol and lineage](../g0-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1/protocol_manifest.json)
- [G1 development run](../g1-development-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v1/development_run.json)
- [E1 evaluation protocol](../e1-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/evaluation_protocol.json)
- [E1 results manifest](../e1-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/results/retrospective_run.json)
- [E8 manifest](../e8-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/e8_manifest.json)
- [E8 R session information](../e8-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/sessionInfo.txt)
- [Machine-readable acceptance](acceptance.json)

The protected API acceptance was performed against the isolated staging API on loopback, not the public application host.
