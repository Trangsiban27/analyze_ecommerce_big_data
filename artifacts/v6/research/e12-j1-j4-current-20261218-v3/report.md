# E12 MapReduce — current lineage, multi-scale completion

**Status:** `PASS_CURRENT_LINEAGE_MULTI_SCALE_TIMING`

**Coverage:** 9/9 scale × worker cells; 120 accepted measurement rows.

**Lineage:** source `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`.

## Parity

At ×1, J1–J4 parity across MR-Py, MR-MP, MR-RDD and Spark DataFrame passed. Integer difference is 0; maximum float difference is `2.07e-09`, below absolute tolerance `1e-08`. Parity was not retested at ×2/×5; those scales are timing-only.

## Accepted timing coverage

Each accepted job/engine/scale/worker cell has one timing sample. Table values are mean elapsed times across J1–J4 (ms); MR-Py is the single reference per job/scale.

| Scale | Workers | MR-Py reference | MR-MP | MR-RDD | Spark DF |
|---:|---:|---:|---:|---:|---:|
| ×1 | 1 | 495.7 | 1560.6 | 3824.8 | 1233.2 |
| ×1 | 2 | 495.7 | 917.3 | 2279.7 | 1242.5 |
| ×1 | 4 | 495.7 | 837.9 | 1287.4 | 1115.5 |
| ×2 | 1 | 853.3 | 1588.1 | 5277.9 | 1814.7 |
| ×2 | 2 | 853.3 | 1503.3 | 3250.8 | 1701.7 |
| ×2 | 4 | 853.3 | 1355.1 | 2415.3 | 1307.9 |
| ×5 | 1 | 1722.9 | 2415.3 | 33046.5 | 6686.8 |
| ×5 | 2 | 1722.9 | 3498.4 | 18257.3 | 3837.3 |
| ×5 | 4 | 1722.9 | 7536.3 | 9421.9 | 2624.0 |

For ×1/×2, all workers use 16 common input/reduce partitions. At ×5, workers 1/2/4 were rerun with 256 common input and RDD reduce partitions; the earlier 64/128 partition attempts for worker4 terminated the JVM and were excluded. Spark Python worker memory remained at the default 512m. Worker scaling efficiencies and speedups were recomputed against one MR-Py reference and worker1 timings from the merged measurements.

## Scope and limits

- ×5/worker4 completed all J1–J4 jobs at 256 partitions; no partial rows were accepted.
- Parity is established at ×1 only; ×2 and ×5 are timing-only.
- This is a single-host local Spark run. Replicated rows are synthetic benchmark load, not independent observations or cluster scale-out evidence.
- Each cell has one timing sample; no statistical significance or production performance claim is made. Memory values are engine-specific proxies.
- MongoDB writes were disabled; runs read the current approved Olist snapshot only.

See [measurements](runs.csv), [cell summary](scale_summary.csv), [parity output](mapreduce_results.json), [acceptance](acceptance.json), and per-cell JSONs under `raw_runs/`.
