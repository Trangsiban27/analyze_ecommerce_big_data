"""V6 development-only source audit. This command neither locks the protocol nor scores a test set."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ORDERS = "olist_orders_dataset.csv"
REVIEWS = "olist_order_reviews_dataset.csv"
PURCHASE = "order_purchase_timestamp"
DELIVERY = "order_delivered_customer_date"
INVITE = "review_creation_date"
ANSWER = "review_answer_timestamp"


def parse_columns(frame: pd.DataFrame, names: list[str]) -> None:
    for name in names:
        frame[name] = pd.to_datetime(frame[name], format="%Y-%m-%d %H:%M:%S", errors="coerce")


def development_data(source: Path, cutoff: pd.Timestamp, start: pd.Timestamp | None = None) -> tuple[pd.DataFrame, dict[str, int]]:
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", PURCHASE, DELIVERY])
    if orders["order_id"].isna().any() or not orders["order_id"].is_unique:
        raise ValueError("Source orders must have a unique non-null order_id.")
    parse_columns(orders, [PURCHASE, DELIVERY])
    dev = orders.loc[orders[PURCHASE].lt(cutoff)].copy()
    if start is not None:
        dev = dev.loc[dev[PURCHASE].ge(start)].copy()
    invalid_delivery = dev[DELIVERY].notna() & dev[DELIVERY].le(dev[PURCHASE])
    future_delivery = dev[DELIVERY].gt(cutoff)
    dev.loc[invalid_delivery | future_delivery, DELIVERY] = pd.NaT

    reviews = pd.read_csv(source / REVIEWS, usecols=["order_id", "review_id", "review_score", INVITE, ANSWER])
    reviews = reviews.reset_index(names="source_row").merge(dev[["order_id", PURCHASE]], on="order_id", validate="many_to_one")
    parse_columns(reviews, [INVITE, ANSWER])
    observed = reviews.loc[reviews[ANSWER].le(cutoff)].copy()
    scores = pd.to_numeric(observed["review_score"], errors="coerce")
    before_purchase = observed[ANSWER].le(observed[PURCHASE])
    before_invite = observed[ANSWER].lt(observed[INVITE])
    bad_time = before_purchase | before_invite
    valid = observed.loc[scores.isin([1, 2, 3, 4, 5]) & ~bad_time].copy()
    valid["review_score"] = scores.loc[valid.index].astype("int8")

    sorted_reviews = valid.sort_values([ANSWER, "review_id", "source_row"], na_position="last")
    first = sorted_reviews.drop_duplicates("order_id")
    last = sorted_reviews.drop_duplicates("order_id", keep="last")
    labels = first[["order_id", "review_id", "source_row", "review_score", INVITE, ANSWER]].rename(
        columns={"review_id": "review_id_selected", ANSWER: "label_available_at"},
    )
    labels["label_main"] = labels["review_score"].le(2).astype("Int8")
    labels["label_sens"] = labels["label_main"].mask(labels["review_score"].eq(3))
    changed = first.set_index("order_id")["review_score"].le(2) != last.set_index("order_id")["review_score"].reindex(
        first["order_id"],
    ).le(2)

    stats = {
        "orders_in_source": len(orders),
        "orders_unparseable_purchase": int(orders[PURCHASE].isna().sum()),
        "development_orders": len(dev),
        "development_invalid_delivery_order": int(invalid_delivery.sum()),
        "development_review_rows_without_parseable_answer": int(reviews[ANSWER].isna().sum()),
        "observed_review_rows_without_parseable_invite": int(observed[INVITE].isna().sum()),
        "observed_review_rows_with_invalid_sequence": int(bad_time.sum()),
        "observed_review_rows_with_invalid_score": int((~scores.isin([1, 2, 3, 4, 5])).sum()),
        "development_observed_valid_reviews": len(valid),
        "development_order_multiple_observed_reviews": int(valid["order_id"].value_counts().gt(1).sum()),
        "observed_review_ids_shared_by_orders": int(valid.groupby("review_id")["order_id"].nunique().gt(1).sum()),
        "development_orders_with_valid_response": len(labels),
        "development_first_vs_last_label_changes": int(changed.sum()),
    }
    return dev.merge(labels, on="order_id", how="left", validate="one_to_one"), stats


def profile_horizons(dev: pd.DataFrame, cutoff: pd.Timestamp, horizons: list[int]) -> pd.DataFrame:
    results = []
    for days in horizons:
        horizon_end = dev[PURCHASE] + pd.Timedelta(days=days)
        mature = horizon_end.le(cutoff)
        delivered = dev[DELIVERY].le(horizon_end)
        answered = dev["label_available_at"].le(horizon_end)
        eligible = mature & delivered & answered
        results.append({
            "horizon_days": days,
            "n_development": len(dev),
            "n_matured": int(mature.sum()),
            "n_delivered_within_h": int((mature & delivered).sum()),
            "n_delivered_after_h_observed": int((mature & dev[DELIVERY].gt(horizon_end)).sum()),
            "n_late_review_observed": int((mature & delivered & dev["label_available_at"].gt(horizon_end)).sum()),
            "n_labeled": int(eligible.sum()),
            "n_positive": int(dev.loc[eligible, "label_main"].sum()),
            "n_negative": int(dev.loc[eligible, "label_main"].eq(0).sum()),
        })
    return pd.DataFrame(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--development-end", required=True, type=pd.Timestamp,
                        help="Exclusive development cutoff, e.g. 2018-05-01. No metric or label beyond it is used.")
    parser.add_argument("--horizons", type=int, nargs="+", default=[30, 60, 90])
    parser.add_argument("--mongo-uri", default=os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"))
    parser.add_argument("--mongo-db", default=os.getenv("MONGO_DATABASE", "olist"))
    parser.add_argument("--source-run-id", default=None,
                        help="Optionally require this exact approved active Olist source run.")
    parser.add_argument("--output-dir", type=Path, required=True, help="A fresh folder for the draft audit.")
    args = parser.parse_args()
    if pd.isna(args.development_end) or args.development_end.tz is not None or min(args.horizons) < 1:
        parser.error("Supply a source-local cutoff without a timezone and positive horizons.")
    from preflight_v6 import resolve_approved_source_lineage, source_file_manifest

    source_lineage, approved_files = resolve_approved_source_lineage(
        args.mongo_uri, args.mongo_db, expected_run_id=args.source_run_id,
    )
    actual_files = source_file_manifest(args.data_dir)
    if actual_files != approved_files:
        raise ValueError("Local label-audit CSV bytes or record counts do not match the approved source manifest.")
    dev, counts = development_data(args.data_dir, args.development_end)
    targets = [args.data_dir / file for file in (ORDERS, REVIEWS)]
    sources = {}
    for target in targets:
        with target.open("rb") as handle:
            sources[target.name] = hashlib.file_digest(handle, "sha256").hexdigest()

    if source_file_manifest(args.data_dir) != actual_files:
        raise RuntimeError("Source CSV files changed while the label audit was running; no artifacts were published.")
    final_lineage, final_files = resolve_approved_source_lineage(
        args.mongo_uri, args.mongo_db, expected_run_id=source_lineage["source_run_id"],
    )
    if final_lineage != source_lineage or final_files != approved_files:
        raise RuntimeError("Approved Olist source changed while the label audit was running; no artifacts were published.")

    args.output_dir.mkdir(parents=True, exist_ok=False)
    dev["source_run_id"] = source_lineage["source_run_id"]
    dev["data_version"] = source_lineage["source_data_version"]
    dev["source_manifest_sha256"] = source_lineage["source_manifest_sha256"]
    dev.to_parquet(args.output_dir / "development_labels.parquet", index=False)
    profile_horizons(dev, args.development_end, sorted(set(args.horizons))).to_csv(
        args.output_dir / "development_horizons.csv", index=False,
    )
    report = {"protocol_lock_status": "draft", "development_end_exclusive": args.development_end.isoformat(),
              "timestamp_assumption": "source-local naive; timezone not locked",
              "H_primary_days": None, "source_sha256": sources, "source_lineage": source_lineage, **counts}
    (args.output_dir / "source_coverage_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(f"Draft development audit: {len(dev):,} orders → {args.output_dir}")


if __name__ == "__main__":
    main()
