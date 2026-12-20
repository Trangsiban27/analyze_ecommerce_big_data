# E12 retrospective MapReduce benchmark — repaired Olist snapshot

## Result

The J1–J4 benchmark completed across dataset scales `1, 2, 5` and worker counts `1, 2, 4`. The run produced 120 benchmark rows and passed parity checks: maximum integer difference `0`; maximum floating-point difference `1.7462298274040222e-10` (below the `1e-9` tolerance).

The result and benchmark documents were published to the Olist MongoDB analytics collections through the dedicated `mapreduce_publisher_service` principal. A separate read-only reconciliation confirmed 5 documents in `mapreduce_results` and 121 in `mapreduce_benchmarks` (120 measurements plus the H8 summary). All documents matched the expected source, approval, repair, and feature lineage.

## Lineage

| Field | Value |
| --- | --- |
| Source run | `f35607e5ab324790989cc982bf8697b0` |
| Manifest SHA-256 | `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110` |
| Source scope / stage / approval | `RAW_DATASET` / `REPAIRED` / `APPROVED` |
| Feature run | `c004184c89e1455bb2b2148967a26b80` |
| Repair run | `e7fb235783874f9baaf44c5084c18d6e` |
| Scales | `1, 2, 5` |
| Worker counts | `1, 2, 4` |

## Aggregate measurements

Mean wall time and peak memory are calculated over the recorded runs for each engine. Speedup is relative to single-process MR-Py; it is a mean across comparable runs.

| Engine | Runs | Mean time (ms) | Mean speedup | Maximum speedup | Mean peak memory (MB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spark DataFrame | 36 | 936.967 | 1.1344× | 3.0718× | 792.343 |
| MR multiprocessing | 36 | 1897.451 | 0.6415× | 2.0995× | 226.101 |
| MR single-process Python | 12 | 1065.000 | 1.0000× | 1.0000× | 27.692 |
| Spark RDD | 36 | 2414.471 | 0.5684× | 1.9513× | 630.438 |

The measurements show that engine performance varies by job and scale. The maximum speedups are observed on selected workloads and do not imply that parallel execution is faster for every job or input size.

## Artifacts and integrity

- [`mapreduce_benchmarks.json`](./mapreduce_benchmarks.json) — SHA-256 `8f25db2c5399ac79f0548f74d05f0b44afd678de8dbc4645da97a3cd2a08156d`
- [`mapreduce_results.json`](./mapreduce_results.json) — SHA-256 `b3c9854c2370ff6959a0c4f7f665fbe4e4fc8d6778fba1a6af089d86f42894dc`

## Scope and limitations

This is a retrospective benchmark and parity result for the repaired Olist snapshot. It measures execution time, peak memory, and output equivalence for J1–J4. It is not evidence of predictive model quality, production service-level performance, or online fraud-risk quality; E19 remains `NOT_EVALUABLE_YET` until its minimum observation window is available.
