# E12 MapReduce — current lineage, multi-scale status

**Status:** `PARTIAL_CURRENT_LINEAGE_MULTI_SCALE`
**Coverage:** 8/9 scale × worker cells completed; 108 accepted measurement rows.
**Lineage:** source `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`.

## Parity

At ×1, J1–J4 parity across MR-Py, MR-MP, MR-RDD and Spark DataFrame passed. Integer difference is 0; maximum float difference is `2.07e-9`, below absolute tolerance `1e-8`. This does not claim parity at ×2 or ×5; those cells are timing-only.

## Accepted timing coverage

Each accepted job/engine/scale/worker cell has one timing sample. Mean elapsed time across the four jobs (ms):

| Scale | Workers | MR-Py reference | MR-MP | MR-RDD | Spark DF |
|---:|---:|---:|---:|---:|---:|
| ×1 | 1 | 495.7 | 1560.6 | 3824.8 | 1233.2 |
| ×1 | 2 | 495.7 | 917.3 | 2279.7 | 1242.5 |
| ×1 | 4 | 495.7 | 837.9 | 1287.4 | 1115.5 |
| ×2 | 1 | 853.3 | 1588.1 | 5277.9 | 1814.7 |
| ×2 | 2 | 853.3 | 1503.3 | 3250.8 | 1701.7 |
| ×2 | 4 | 853.3 | 1355.1 | 2415.3 | 1307.9 |
| ×5 | 1 | 1581.4 | 2349.8 | 15291.4 | 3499.8 |
| ×5 | 2 | 1581.4 | 3118.4 | 9661.9 | 2935.0 |

For ×1/×2, all workers use 16 common input/reduce partitions. At ×5, worker1 and worker2 use 64 common partitions, making those two worker configurations comparable. The MR-Py worker1 result is retained once per job/scale; merged speedups for all engines/workers are recomputed against that same-scale reference. Scaling efficiency is recomputed against worker1 timings from the merged measurements.

## Open cell and limits

- ×5/worker4 did not complete: the Spark JVM stopped during J1 MR-RDD `collect()`. Attempts with 64 and 128 partitions failed; the 128-partition retry also used a 128 MiB Python-worker spill threshold. No incomplete rows were accepted. The cell is `NOT_EVALUATED` in this local environment.
- Parity is established at ×1 only; ×2 and ×5 are timing-only runs.
- These are single-host exploratory measurements, not cluster scale-out evidence. Replicated rows are synthetic benchmark load, not independent observations.
- Each cell has one timing sample; memory metrics are engine-specific proxies. No statistical significance or production claim is made.
- Mongo writes were disabled; runs read the approved Olist snapshot only.

See [measurements](runs.csv), [cell summary](scale_summary.csv), [parity output](mapreduce_results.json), [acceptance](acceptance.json), and preserved per-cell JSONs in `raw_runs/`.
