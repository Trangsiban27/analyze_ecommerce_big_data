"""Create deterministic 70/15/15 stratified splits and temporal holdout markers."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SPARK_OUTPUT_DIR = PROJECT_DIR / "02_spark" / "output"
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "output" / "splits.parquet"
DEFAULT_TEMPORAL_CUTOFF = "2018-08-01"
DEFAULT_SEED = 42
OLIST_SOURCE_LABELS = frozenset({"orders", "clean_orders"})


def _validate_olist_source(
    frame: pd.DataFrame,
    role: str,
    expected_collection: str | None = None,
) -> None:
    """Reject explicit Commerce provenance before assigning Olist split membership."""
    for column in ("source_system", "source_collection"):
        if column not in frame.columns:
            continue
        values = frame[column]
        missing = values.isna() | values.astype("string").str.strip().eq("")
        if missing.any():
            raise ValueError(f"{role} DataFrame has missing {column} provenance values.")

    if "source_system" in frame.columns:
        systems = set(frame["source_system"].astype(str).str.strip().str.lower())
        if systems - {"olist"}:
            raise ValueError(f"{role} DataFrame contains non-Olist source_system values: {sorted(systems)}")
    if "source_collection" in frame.columns:
        collections = set(frame["source_collection"].astype(str).str.strip())
        if collections - OLIST_SOURCE_LABELS:
            raise ValueError(f"{role} DataFrame contains non-Olist source_collection values: {sorted(collections)}")
        if expected_collection is not None and collections != {expected_collection}:
            raise ValueError(
                f"{role} DataFrame source_collection must be exactly {expected_collection!r}; "
                f"found {sorted(collections)}."
            )


def resolve_source_parquets(
    spark_output_dir: Path,
    source: str | None = None,
) -> tuple[str, Path, Path | None]:
    """Resolve primary source Parquet and optional companion Parquet for intersection."""
    clean_path = spark_output_dir / "order_features_clean_orders.parquet"
    raw_path = spark_output_dir / "order_features_orders.parquet"

    if source is None:
        if clean_path.exists():
            chosen = "clean_orders"
        elif raw_path.exists():
            chosen = "orders"
        else:
            raise FileNotFoundError(
                f"Neither {clean_path} nor {raw_path} exists in {spark_output_dir}."
            )
    else:
        chosen = source

    if chosen == "clean_orders":
        primary = clean_path
        companion = raw_path if raw_path.exists() else None
    elif chosen == "orders":
        primary = raw_path
        companion = clean_path if clean_path.exists() else None
    else:
        raise ValueError(f"Unsupported source {chosen!r}; expected 'clean_orders' or 'orders'.")

    if not primary.exists():
        raise FileNotFoundError(f"Primary feature Parquet not found: {primary}")
    return chosen, primary, companion


def read_split_source(
    path: Path,
    *,
    include_purchase_timestamp: bool,
    role: str,
    expected_collection: str,
) -> pd.DataFrame:
    """Read split inputs with their Spark provenance column intact, then validate it."""
    columns = ["order_id", "review_score", "source_collection"]
    if include_purchase_timestamp:
        columns.append("purchase_timestamp")
    frame = pd.read_parquet(path, columns=columns)
    _validate_olist_source(frame, role, expected_collection=expected_collection)
    return frame


def build_splits(
    primary_df: pd.DataFrame,
    companion_df: pd.DataFrame | None = None,
    source_label: str = "orders",
    seed: int = DEFAULT_SEED,
    temporal_cutoff: str = DEFAULT_TEMPORAL_CUTOFF,
) -> pd.DataFrame:
    """Build deterministic 70/15/15 review_score-stratified and temporal splits."""
    if source_label not in OLIST_SOURCE_LABELS:
        raise ValueError(f"Unsupported research source {source_label!r}; expected an Olist orders collection.")
    _validate_olist_source(primary_df, "Primary", expected_collection=source_label)
    required = {"order_id", "review_score", "purchase_timestamp"}
    missing = required - set(primary_df.columns)
    if missing:
        raise ValueError(f"Primary DataFrame missing required columns: {sorted(missing)}")

    work = primary_df.copy()
    work["order_id"] = work["order_id"].astype(str)
    work = work[work["order_id"].notna() & (work["order_id"] != "")].copy()
    work["review_score"] = pd.to_numeric(work["review_score"], errors="coerce")
    work = work[work["review_score"].notna()].copy()
    work["review_score"] = work["review_score"].astype(int)
    work = work[work["review_score"].isin([1, 2, 3, 4, 5])].copy()
    work = work.sort_values("order_id").drop_duplicates("order_id", keep="first")

    used_intersection = False
    if companion_df is not None:
        companion_source = "orders" if source_label == "clean_orders" else "clean_orders"
        _validate_olist_source(companion_df, "Companion", expected_collection=companion_source)
        comp = companion_df[["order_id", "review_score"]].copy()
        comp["order_id"] = comp["order_id"].astype(str)
        comp["review_score"] = pd.to_numeric(comp["review_score"], errors="coerce")
        comp = comp[comp["review_score"].isin([1, 2, 3, 4, 5])]
        valid_ids = set(comp["order_id"].tolist())
        work = work[work["order_id"].isin(valid_ids)].copy()
        used_intersection = True

    work = work.sort_values("order_id").reset_index(drop=True)
    if work.empty:
        raise ValueError("No eligible rows with non-null review_score remain after filtering.")

    indices = np.arange(len(work))
    strata = work["review_score"].to_numpy(dtype=int)

    train_idx, temp_idx = train_test_split(
        indices,
        test_size=0.30,
        random_state=seed,
        stratify=strata,
    )
    temp_strata = strata[temp_idx]
    val_idx, test_idx = train_test_split(
        temp_idx,
        test_size=0.50,
        random_state=seed,
        stratify=temp_strata,
    )

    split_labels = np.empty(len(work), dtype=object)
    split_labels[train_idx] = "train"
    split_labels[val_idx] = "val"
    split_labels[test_idx] = "test"

    ts = pd.to_datetime(work["purchase_timestamp"], utc=True)
    cutoff_ts = pd.Timestamp(temporal_cutoff)
    if cutoff_ts.tzinfo is None:
        cutoff_ts = cutoff_ts.tz_localize("UTC")
    else:
        cutoff_ts = cutoff_ts.tz_convert("UTC")
    temporal_labels = np.where(ts < cutoff_ts, "train", "test")

    scores = work["review_score"].to_numpy(dtype=int)
    low_m0 = pd.array(
        [1 if s in (1, 2) else (0 if s in (4, 5) else pd.NA) for s in scores],
        dtype="Int64",
    )
    low_m1 = np.where(np.isin(scores, [1, 2]), 1, 0).astype(np.int64)

    resolved_source = (
        f"intersection({source_label})" if used_intersection else source_label
    )

    out = pd.DataFrame(
        {
            "_id": work["order_id"].astype(str),
            "order_id": work["order_id"].astype(str),
            "split": pd.Series(split_labels, dtype="string"),
            "temporal_split": pd.Series(temporal_labels, dtype="string"),
            "review_score": work["review_score"].astype(np.int64),
            "low_score_m0": low_m0,
            "low_score_m1": low_m1,
            "purchase_timestamp": ts.dt.tz_localize(None),
            "source_collection": resolved_source,
            "seed": np.int64(seed),
        }
    )
    return out


def compute_split_summary(splits_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize split counts, stratum proportions, and temporal split counts."""
    total = int(len(splits_df))
    split_counts = {
        str(k): int(v) for k, v in splits_df["split"].value_counts().sort_index().items()
    }
    temporal_counts = {
        str(k): int(v)
        for k, v in splits_df["temporal_split"].value_counts().sort_index().items()
    }
    strat_table = pd.crosstab(splits_df["review_score"], splits_df["split"])
    strat_by_score: dict[str, dict[str, Any]] = {}
    for score, row in strat_table.iterrows():
        row_total = int(row.sum())
        strat_by_score[str(int(score))] = {
            "total": row_total,
            "counts": {str(k): int(row[k]) for k in row.index},
            "proportions": {
                str(k): round(float(row[k]) / row_total, 6) if row_total > 0 else 0.0
                for k in row.index
            },
        }
    return {
        "total_rows": total,
        "split_counts": split_counts,
        "split_proportions": {
            k: round(v / total, 6) if total > 0 else 0.0
            for k, v in split_counts.items()
        },
        "temporal_counts": temporal_counts,
        "low_score_m1_prevalence": float(splits_df["low_score_m1"].mean()),
        "stratification_by_review_score": strat_by_score,
    }


def write_splits_to_mongo(
    splits_df: pd.DataFrame,
    mongo_uri: str,
    database: str,
    collection: str = "splits",
) -> int:
    """Replace `database.collection` with split assignments and create lookup indexes."""
    from pymongo import MongoClient

    records = splits_df.copy()
    records["purchase_timestamp"] = pd.to_datetime(
        records["purchase_timestamp"], utc=True
    ).dt.to_pydatetime()
    payload: list[dict[str, Any]] = []
    for row in records.to_dict(orient="records"):
        if pd.isna(row.get("low_score_m0")):
            row["low_score_m0"] = None
        else:
            row["low_score_m0"] = int(row["low_score_m0"])
        row["low_score_m1"] = int(row["low_score_m1"])
        row["review_score"] = int(row["review_score"])
        row["seed"] = int(row["seed"])
        payload.append(row)

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        client.admin.command("ping")
        coll = client[database][collection]
        coll.drop()
        if payload:
            coll.insert_many(payload, ordered=False)
        coll.create_index("order_id", unique=True)
        coll.create_index("split")
        coll.create_index("temporal_split")
    return len(payload)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate deterministic 70/15/15 stratified and temporal splits."
    )
    parser.add_argument(
        "--source",
        choices=["clean_orders", "orders"],
        default=None,
        help="Primary feature table source (default: clean_orders if present, else orders).",
    )
    parser.add_argument(
        "--spark-output-dir",
        type=Path,
        default=DEFAULT_SPARK_OUTPUT_DIR,
        help=f"Directory with order_features_*.parquet (default: {DEFAULT_SPARK_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output Parquet path (default: {DEFAULT_OUTPUT_PATH}).",
    )
    parser.add_argument(
        "--no-intersect",
        action="store_true",
        help="Do not intersect with companion raw/clean Parquet when both exist.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed for stratified splitting (default: {DEFAULT_SEED}).",
    )
    parser.add_argument(
        "--temporal-cutoff",
        default=DEFAULT_TEMPORAL_CUTOFF,
        help=f"Temporal holdout cutoff date YYYY-MM-DD (default: {DEFAULT_TEMPORAL_CUTOFF}).",
    )
    parser.add_argument(
        "--write-mongo",
        action="store_true",
        help="Also write split assignments to MongoDB olist.splits.",
    )
    parser.add_argument(
        "--mongo-uri",
        default=os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        help="MongoDB URI when --write-mongo is set.",
    )
    parser.add_argument(
        "--mongo-db",
        default=os.getenv("MONGO_DATABASE", "olist"),
        help="MongoDB database name (default: olist).",
    )
    parser.add_argument(
        "--mongo-collection",
        default="splits",
        help="Target MongoDB collection (default: splits).",
    )
    args = parser.parse_args()

    source_name, primary_path, companion_path = resolve_source_parquets(
        args.spark_output_dir, source=args.source
    )
    primary_df = read_split_source(
        primary_path, include_purchase_timestamp=True, role="Primary", expected_collection=source_name,
    )
    companion_df = None
    if not args.no_intersect and companion_path is not None:
        companion_source = "orders" if source_name == "clean_orders" else "clean_orders"
        companion_df = read_split_source(
            companion_path, include_purchase_timestamp=False, role="Companion",
            expected_collection=companion_source,
        )

    splits_df = build_splits(
        primary_df=primary_df,
        companion_df=companion_df,
        source_label=source_name,
        seed=args.seed,
        temporal_cutoff=args.temporal_cutoff,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    splits_df.to_parquet(args.output, index=False)

    summary = compute_split_summary(splits_df)
    summary["primary_parquet"] = str(primary_path)
    summary["companion_parquet"] = str(companion_path) if companion_df is not None else None
    summary["output_parquet"] = str(args.output)

    summary_path = args.output.with_name("splits_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(f"Splits written: {args.output} ({summary['total_rows']:,} rows)")
    print(f"Split counts: {summary['split_counts']}")
    print(f"Temporal counts: {summary['temporal_counts']}")

    if args.write_mongo:
        inserted = write_splits_to_mongo(
            splits_df,
            mongo_uri=args.mongo_uri,
            database=args.mongo_db,
            collection=args.mongo_collection,
        )
        print(f"MongoDB: wrote {inserted:,} documents to {args.mongo_db}.{args.mongo_collection}")


if __name__ == "__main__":
    main()
