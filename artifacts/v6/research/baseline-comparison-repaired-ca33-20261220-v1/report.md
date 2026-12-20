# E1 pairwise AP · paired cluster bootstrap

**Evaluation:** `v6-e1-retrospective-h60-r1`<br>
**Source run:** `ca33f828ff3540c19b26aa22150a56ef`<br>
**Protocol:** `a5ad0f45aad2e4dd02d75fbfad650dac8eda8aa04c59c0837488e196368d0361`<br>
**Scope:** H=60, primary `S_A`, temporal test; protocol `draft`, test `partially_exposed`.

The same 13,558 order IDs and labels (positive=1,377; 13,418 connected customer/review clusters) were used for all four stored models. No model was fit or tuned.

| Baseline | XGB AP | Baseline AP | Δ AP | Paired cluster-bootstrap 95% CI |
|---|---:|---:|---:|---:|
| logistic | 0.180374 | 0.172481 | +0.007893 | [-0.002858; +0.018314] |
| random_forest | 0.180374 | 0.182625 | -0.002251 | [-0.008565; +0.004362] |
| spark_gbt | 0.180374 | 0.171478 | +0.008896 | [+0.000920; +0.016883] |

Each interval uses 1,000 draws with seed 42.

The interval is descriptive and includes uncertainty conditional on the stored models and this cohort. It does not undo partial test exposure or establish independent validation.
