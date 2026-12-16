# SHAP active bundle gate v1

## Kết quả

- `/xai/global` and `/xai/validation` now require the active serving bundle to match the approved source, both feature runs, selected feature, repair run, split artifact hash, model identity, bundle hash, and feature version. The cache key includes source generation and bundle/version identity.
- Mongo reads use the same full predicate, with dotted predicates for nested source lineage so matching does not depend on embedded key order. JSON fallback is accepted only when its root metadata matches every expected field.
- E11 loads the actually active A/M0/clean bundle without metadata overrides. It only attaches serving lineage to output when the bundle has complete lineage and the currently registered source/features/repair/splits match. H6 ignores stale/missing-lineage SHAP summaries; when needed it recomputes from the matching active bundle.
- E11 revalidates the active bundle and registered source artifacts before JSON publication and again at the Mongo write boundary. Mongo publication rejects in-memory feature/split overrides and incomplete bundle lineage. Unverified local outputs are marked `UNVERIFIED` and remain hidden by the API gate.
- The V6 research outline now records the expanded read and producer contract.

## Kiểm tra

- Python AST parsing of all three changed Python files: passed.
- `git diff --check`: passed.
- No E11 run, Mongo write, API runtime, UI acceptance, test, or build was performed.

## Giới hạn

- Validation does not hold an atomic source lease through the subsequent local/Mongo write. The API's full lineage and bundle filter hides stale output if the source changes after validation, but the producer cannot guarantee atomic publication with source activation.
- Runtime artifact regeneration is still required before XAI endpoints can show newly gated E11 results.
- This lineage gate is not a research protocol namespace, release approval, or acceptance result.
