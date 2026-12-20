# E12 MapReduce — repeated current-lineage benchmark

- **Status:** `PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK`
- **Lineage:** source `f35607e5ab324790989cc982bf8697b0`, repair `08901c8f5be346f9825c966a4f36670d`, feature `d1e9ab9c4d4d463ab810c05988f0f04f`.
- **Measurements:** 360 timing rows; 120 job × engine × scale × worker cells; 3 repeats/cell; one Spark warm-up per worker session/repeat.
**Hardware:** Darwin arm64; 12 logical CPUs; 24.00 GiB physical/runtime-visible RAM (sysctl hw.memsize (host physical memory)); one host.

## Method

Each repeat runs J1–J4, scale factors ('×1, ×2, ×5',) and local worker counts 1, 2, 4. Spark input and RDD reduce partitions are fixed at 256 across all cells. Every repeat checks cross-engine parity at ×1 with absolute float tolerance `1e-8`; MongoDB writes are disabled. [`runs.csv`](runs.csv) stores raw timing rows; [`cell_medians.csv`](cell_medians.csv) reports medians and min/max for each cell.

## Parity and limits

- All 3 repeats passed J1–J4 cross-engine parity at ×1; maximum integer difference `0`, maximum absolute float difference `2.154e-09`. ×2/×5 are timing-only synthetic load replicas.
- Medians are computed within the same job/engine/scale/worker cell. MR-Py is the single-process baseline and is recorded at worker=1 only; MR-MP and both Spark engines use the configured worker counts.
- Memory fields are engine-specific Python/JVM proxies, not interchangeable physical RAM usage. The host RAM and CPU above describe only this run. PySpark emitted its optional `psutil` warning; no claim is made that the engine proxies capture all native/off-heap memory.
- ×2/×5 duplicate inputs with unique synthetic keys; they are not independent Olist observations. All workers share one host. This is not cluster scale-out, fault-tolerance or production-SLA evidence.

The timing run used runner SHA-256 `11a431681d6581b096ad9e2ca28b1ebb6081f6d8131a666a200ff756a1d7032e`; its raw runs were saved before the original acceptance cell-count check stopped. The check is corrected in the current runner and this finalizer verifies/rebuilds the acceptance files from the preserved repeat JSON. Finalizer SHA-256 is recorded in `manifest.json`.
