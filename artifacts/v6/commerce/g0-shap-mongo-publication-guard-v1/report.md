# SHAP Mongo publication guard v1

## Kết quả

- Mongo SHAP publication only accepts scenario A / target M0 from a file-backed, lineage-bound serving bundle. In-memory feature/split overrides are rejected for this write path.
- The producer compares bundle source lineage, raw/clean feature IDs, selected feature ID, repair ID, data version, and split hash with `_resolve_training_source_metadata` before Spark computation and again immediately before it replaces Mongo SHAP outputs.
- The checks are read-only until the final existing Mongo writer is invoked. No Mongo collection or SHAP artifact was changed during this phase.

## Giới hạn

- There is no reader/writer lease spanning the final lineage check and the collection replacement. If source activation changes in that interval, API lineage filters still hide the mismatched records, but the writer itself is not atomic with source activation.
- No SHAP batch, Mongo publication, test, or runtime check was run. The previous per-row lineage phase only passed static AST and diff checks; actual bundle/API hash parity remains to be verified with a generated bundle.

## Kiểm tra

- Python AST parsing of changed Python files: performed before commit.
- `git diff --check`: performed before commit.
