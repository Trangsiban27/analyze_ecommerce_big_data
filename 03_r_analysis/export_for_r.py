"""Export Spark order-level feature Parquet to CSV for R when `arrow` is unavailable."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[1]
SPARK_OUTPUT_DIR = PROJECT_DIR / "02_spark" / "output"
DEFAULT_OUTPUT_CSV = Path(__file__).resolve().parent / "data" / "order_features_r.csv"


def resolve_default_parquet(spark_output_dir: Path = SPARK_OUTPUT_DIR) -> Path:
    """Prefer clean order features Parquet when available, else raw orders Parquet."""
    clean_path = spark_output_dir / "order_features_clean_orders.parquet"
    raw_path = spark_output_dir / "order_features_orders.parquet"
    if clean_path.exists():
        return clean_path
    if raw_path.exists():
        return raw_path
    raise FileNotFoundError(
        f"No order_features Parquet found in {spark_output_dir} "
        "(expected order_features_clean_orders.parquet or order_features_orders.parquet)."
    )


def export_parquet_to_csv(input_path: Path, output_path: Path) -> tuple[int, int]:
    """Read Parquet and write an R-friendly UTF-8 CSV with ISO-8601 timestamps."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input Parquet path does not exist: {input_path}")

    df = pd.read_parquet(input_path)
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = pd.to_datetime(df[col], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, na_rep="")
    return int(df.shape[0]), int(df.shape[1])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export order_features Parquet to CSV for R analysis scripts."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Source feature Parquet path (default: clean_orders if present, else orders).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_CSV,
        help=f"Destination CSV path (default: {DEFAULT_OUTPUT_CSV}).",
    )
    args = parser.parse_args()

    input_path = args.input if args.input is not None else resolve_default_parquet()
    rows, cols = export_parquet_to_csv(input_path, args.output)
    print(f"Exported {rows:,} rows x {cols} cols: {input_path} -> {args.output}")


if __name__ == "__main__":
    main()
