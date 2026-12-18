# Chapter 7 — single-order SHAP illustration

**Status:** `PASS_DEVELOPMENT_ILLUSTRATION`  
**Generated:** 2026-12-18T23:18:52+07:00  
**Example:** development `val_tune`, H=60, A_core, order reference `919c9191…`.

The order was selected by the minimum SHA-256 of `order_id` over H=60 `val_tune` `S_A` rows with logged predictions, before inspecting its feature values, score or outcome. No test rows were read. The 35 feature-level TreeSHAP contributions were grouped to the eight A_core concepts for display. Their sum plus base value reconstructs raw-margin log-odds with absolute error `8.94e-08`; the resulting model probability matches the stored validation score within `0`.

This is one development example, not a representative summary, test explanation, causal effect, customer-facing risk reason, or evidence of production quality. Full contributions and input/code/model hashes are recorded in the adjacent CSV and JSON manifest.
