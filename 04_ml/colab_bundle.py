"""Package local Parquet datasets & training code for Google Colab and import `best.pt` back."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint  # noqa: E402

DEFAULT_COLAB_ZIP = PROJECT_DIR / "04_ml" / "colab" / "olist_colab_upload.zip"
DEFAULT_MODELS_DIR = PROJECT_DIR / "04_ml" / "models"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "04_ml" / "output"

CODE_FILES_FOR_COLAB: tuple[str, ...] = (
    "02_spark/transformers.py",
    "04_ml/__init__.py",
    "04_ml/common.py",
    "04_ml/evaluate.py",
    "04_ml/make_splits.py",
    "04_ml/train_serving.py",
    "features/__init__.py",
    "features/checkpoint.py",
    "features/transform.py",
)

DATA_PATHS_FOR_COLAB: tuple[str, ...] = (
    "02_spark/output/order_features_clean_orders.parquet",
    "02_spark/output/order_features_orders.parquet",
    "04_ml/output/splits.parquet",
    "04_ml/output/splits_summary.json",
)


def _iter_files_under(rel_path: Path, base_dir: Path) -> list[Path]:
    full = base_dir / rel_path
    if full.is_file():
        return [full]
    if full.is_dir():
        return sorted(
            p
            for p in full.rglob("*")
            if p.is_file() and not p.name.startswith(".") and p.suffix != ".crc"
        )
    return []


def pack_colab_upload_zip(
    project_dir: Path = PROJECT_DIR,
    output_zip: Path = DEFAULT_COLAB_ZIP,
    include_raw_features: bool = True,
) -> dict[str, Any]:
    """Create one compressed archive containing Olist Parquet features, splits, and training modules."""
    required = [
        project_dir / "02_spark/output/order_features_clean_orders.parquet",
        project_dir / "04_ml/output/splits.parquet",
    ]
    missing_req = [str(p) for p in required if not p.exists()]
    if missing_req:
        raise FileNotFoundError(
            f"Missing required precomputed ML data for Colab bundle: {missing_req}"
        )

    files_to_pack: list[tuple[Path, str]] = []
    for rel_str in CODE_FILES_FOR_COLAB:
        src = project_dir / rel_str
        if not src.is_file():
            raise FileNotFoundError(f"Missing required Python module: {src}")
        files_to_pack.append((src, rel_str))

    for rel_str in DATA_PATHS_FOR_COLAB:
        if not include_raw_features and "order_features_orders.parquet" in rel_str:
            continue
        for file_path in _iter_files_under(Path(rel_str), project_dir):
            arcname = str(file_path.relative_to(project_dir))
            files_to_pack.append((file_path, arcname))

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        # Ensure `02_spark/__init__.py` exists inside archive for clean `import 02_spark.transformers`
        zf.writestr("02_spark/__init__.py", '"""Spark ML preprocessing package."""\n')
        for src, arcname in files_to_pack:
            zf.write(src, arcname=arcname)

    size_bytes = output_zip.stat().st_size
    return {
        "output_zip": str(output_zip),
        "file_count": len(files_to_pack) + 1,
        "size_mb": round(size_bytes / (1024.0 * 1024.0), 2),
        "size_bytes": int(size_bytes),
    }


def import_best_pt(
    best_pt_path: Path,
    *,
    results_zip_path: Path | None = None,
    models_dir: Path = DEFAULT_MODELS_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    write_mongo: bool = False,
) -> dict[str, Any]:
    """Import Colab `best.pt` (and optional `colab_results.zip`) into `04_ml/models/` & `04_ml/output/`."""
    payload = load_pt_checkpoint(best_pt_path)
    fmt = payload.get("format_version")
    if fmt != CHECKPOINT_FORMAT_VERSION:
        raise ValueError(
            f"Unexpected checkpoint format_version {fmt!r}; expected {CHECKPOINT_FORMAT_VERSION!r}."
        )

    model_id = str(payload["model_id"])
    model_file = str(payload["model_file"])
    model_bytes = payload["model_bytes"]
    if not isinstance(model_bytes, (bytes, bytearray)):
        raise ValueError("Checkpoint `model_bytes` must be raw bytes.")

    bundle_dir = models_dir / model_id
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / model_file).write_bytes(bytes(model_bytes))

    for key, filename in (
        ("preprocess", "preprocess.json"),
        ("threshold", "threshold.json"),
        ("metadata", "metadata.json"),
    ):
        obj = payload.get(key)
        if not isinstance(obj, dict):
            raise ValueError(f"Checkpoint missing `{key}` dictionary.")
        (bundle_dir / filename).write_text(
            json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    active_payload = payload.get("active") or {
        "active_model": model_id,
        "data_version": str(payload.get("threshold", {}).get("data_version", "1")),
    }
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "active.json").write_text(
        json.dumps(active_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    dest_pt = models_dir / "best.pt"
    if best_pt_path.resolve() != dest_pt.resolve():
        shutil.copy2(best_pt_path, dest_pt)

    extracted_experiments = 0
    exp_bundle = payload.get("experiment_results")
    output_dir.mkdir(parents=True, exist_ok=True)
    if isinstance(exp_bundle, dict) and isinstance(exp_bundle.get("experiments"), list):
        exp_json = output_dir / "experiment_results.json"
        exp_json.write_text(
            json.dumps(exp_bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        exps = exp_bundle["experiments"]
        extracted_experiments = len(exps)
        if exps:
            flat_rows = [
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    for k, v in rec.items()
                }
                for rec in exps
            ]
            pd.DataFrame(flat_rows).to_parquet(output_dir / "experiment_results.parquet", index=False)

    if results_zip_path is not None:
        if not results_zip_path.is_file():
            raise FileNotFoundError(f"Results zip not found: {results_zip_path}")
        with zipfile.ZipFile(results_zip_path, mode="r") as zf:
            for member in zf.namelist():
                base = Path(member).name
                if base in {"experiment_results.json", "experiment_results.parquet", "predictions.parquet"}:
                    (output_dir / base).write_bytes(zf.read(member))

    if write_mongo and (output_dir / "experiment_results.json").is_file():
        from pymongo import MongoClient
        import os

        exp_data = json.loads((output_dir / "experiment_results.json").read_text(encoding="utf-8"))
        exps = exp_data.get("experiments", [])
        uri = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
        db_name = os.getenv("MONGO_DATABASE", "olist")
        from train_spark import _resolve_training_source_metadata

        source_metadata = _resolve_training_source_metadata(
            uri,
            db_name,
            PROJECT_DIR / "02_spark" / "output",
            PROJECT_DIR / "04_ml" / "output" / "splits.parquet",
        )
        metadata_fields = (
            "source_lineage", "feature_run_ids", "feature_run_id", "repair_run_id",
            "splits_artifact_sha256",
        )
        if not isinstance(exp_data, dict) or any(
            exp_data.get(field) != source_metadata.get(field) for field in metadata_fields
        ):
            raise ValueError("Refusing Mongo import of experiment results from another source generation.")
        feature_run_ids = source_metadata["feature_run_ids"]
        if not isinstance(exps, list) or any(
            not isinstance(row, dict)
            or row.get("source_lineage") != source_metadata["source_lineage"]
            or row.get("feature_run_id") != feature_run_ids.get(str(row.get("variant", "")).lower())
            or row.get("repair_run_id") != source_metadata["repair_run_id"]
            for row in exps
        ):
            raise ValueError("Refusing Mongo import of unbound or mixed experiment rows.")
        pred_pq = output_dir / "predictions.parquet"
        pred_df = pd.read_parquet(pred_pq) if pred_pq.is_file() else None
        if pred_df is not None and not pred_df.empty:
            required_prediction_fields = {
                "variant", "source_run_id", "data_version", "source_manifest_sha256",
                "feature_run_id", "repair_run_id",
            }
            expected_prediction_features = pred_df.get("variant", pd.Series(dtype="string")).astype(
                str
            ).str.lower().map(feature_run_ids)
            if (
                not required_prediction_fields.issubset(pred_df.columns)
                or expected_prediction_features.isna().any()
                or not pred_df["source_run_id"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_run_id"])
                ).all()
                or not pred_df["data_version"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_data_version"])
                ).all()
                or not pred_df["source_manifest_sha256"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_manifest_sha256"])
                ).all()
                or not pred_df["feature_run_id"].astype(str).eq(expected_prediction_features.astype(str)).all()
                or not pred_df["repair_run_id"].astype(str).eq(
                    str(source_metadata["repair_run_id"])
                ).all()
            ):
                raise ValueError("Refusing Mongo import of predictions without matching source lineage.")
        with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
            db = client[db_name]
            if exps:
                db["experiment_results"].drop()
                db["experiment_results"].insert_many([{**doc} for doc in exps])
            if pred_df is not None and not pred_df.empty:
                db["predictions"].drop()
                recs = pred_df.to_dict(orient="records")
                for idx in range(0, len(recs), 10_000):
                    db["predictions"].insert_many(recs[idx : idx + 10_000])
                db["predictions"].create_index([("order_id", 1), ("run_id", 1)])
                db["predictions"].create_index([("order_id", 1), ("scenario", 1), ("variant", 1)])

    return {
        "imported": True,
        "model_id": model_id,
        "model_family": payload.get("model_family"),
        "bundle_dir": str(bundle_dir),
        "best_pt_copy": str(dest_pt),
        "experiments_imported": extracted_experiments,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pack Olist ML data/code for Google Colab and import `best.pt` back locally."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack", help="Zip data & code into `04_ml/colab/olist_colab_upload.zip`.")
    p_pack.add_argument("--output", type=Path, default=DEFAULT_COLAB_ZIP)
    p_pack.add_argument("--clean-only", action="store_true", help="Exclude raw `order_features_orders.parquet` to reduce zip size.")

    p_imp = sub.add_parser("import", help="Import `best.pt` (and optional `colab_results.zip`) into `04_ml/models/`.")
    p_imp.add_argument("--best", type=Path, required=True, help="Path to downloaded `best.pt`.")
    p_imp.add_argument("--results-zip", type=Path, default=None, help="Optional path to `colab_results.zip`.")
    p_imp.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    p_imp.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_imp.add_argument("--write-mongo", action="store_true")

    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    if args.command == "pack":
        info = pack_colab_upload_zip(
            output_zip=args.output,
            include_raw_features=not args.clean_only,
        )
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return
    if args.command == "import":
        info = import_best_pt(
            best_pt_path=args.best,
            results_zip_path=args.results_zip,
            models_dir=args.models_dir,
            output_dir=args.output_dir,
            write_mongo=args.write_mongo,
        )
        print(json.dumps(info, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
