"""Describe compatibility of Commerce OrderPlaced fixtures with G1 A_core train."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from features.transform import FeatureTransformer

DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_G2 = ROOT / "artifacts/v6/research/g2-serving-parity-fixture-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e18-lite-commerce-fixture-v1"
DEFAULT_INPUT = DEFAULT_OUTPUT / "commerce_orderplaced.json"
CORE = (
    "purchase_month", "purchase_weekday", "customer_state", "customer_zip_prefix",
    "item_count", "seller_count", "total_price", "total_freight",
)
NUMERIC = (
    "purchase_month", "purchase_weekday", "item_count", "seller_count",
    "total_price", "total_freight", "est_days",
)
BRAZIL_STATES = set("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split())
REQUIRED_SNAPSHOT = (
    "snapshot_version", "placed_at", "source_system", "input_kind", "currency",
    "items_total_minor", "shipping_minor", "item_count", "seller_count",
    "customer_state", "customer_zip_prefix", "estimated_delivery_at",
)
ALLOWED_SNAPSHOT_FIELDS = frozenset(REQUIRED_SNAPSHOT)
POST_ORDER_FIELDS = {
    "payment_status", "payment_succeeded", "payment_total_minor", "payment_id", "payment_method",
    "payment_type", "payment_installments", "payment_value", "payment_total", "refund_status",
    "main_payment_method", "max_installments", "review_score", "review_answer_ts", "review_answer_timestamp",
    "answer_timestamp", "review_text", "review_id", "review_comment_title", "review_comment_message",
    "review_creation_date", "label_main", "label_sens", "label_available_at", "Y_main", "Y_sens",
    "eligible_a", "eligible_b", "snapshot_ts", "payment", "payments", "payment_sequential",
    "low_score_m0", "low_score_m1", "delivered_at", "actual_delivery_at", "actual_delivery_timestamp",
    "delivered_carrier_timestamp", "delivered_customer_timestamp", "order_delivered_customer_date",
    "delivery_days", "delay_days", "is_late", "order_status",
}
POST_ORDER_PREFIXES = ("review_", "low_score_", "label_", "payment_", "payments_")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_g0_file(g0: Path, manifest: dict, name: str) -> Path:
    path = g0 / name
    expected = manifest["artifacts_sha256"][name]
    if sha256(path) != expected:
        raise ValueError(f"G0 artifact hash mismatch: {name}")
    return path


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp must be timezone-aware: {value}")
    return parsed


def commerce_features(events: list[dict]) -> tuple[pd.DataFrame, dict]:
    if not events:
        raise ValueError("No OrderPlaced snapshots were supplied.")
    rows = []
    missing_by_field = {name: 0 for name in REQUIRED_SNAPSHOT}
    forbidden_fields = set()
    unsupported_fields = set()
    for event in events:
        payload = event.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("Each event must include a payload object.")
        unsupported_fields |= set(payload) - ALLOWED_SNAPSHOT_FIELDS - POST_ORDER_FIELDS
        forbidden_fields |= {
            name for name in payload
            if name in POST_ORDER_FIELDS or name.startswith(POST_ORDER_PREFIXES)
        }
        for name in REQUIRED_SNAPSHOT:
            if name not in payload or payload[name] is None:
                missing_by_field[name] += 1
        if any(payload.get(name) is None for name in REQUIRED_SNAPSHOT):
            continue
        if payload["snapshot_version"] != "A_CORE_CHECKOUT_V1":
            raise ValueError("Unexpected Commerce snapshot version.")
        placed = parse_datetime(payload["placed_at"])
        estimated = parse_datetime(payload["estimated_delivery_at"])
        local_purchase = placed.astimezone(ZoneInfo("America/Sao_Paulo"))
        items_minor = int(payload["items_total_minor"])
        freight_minor = int(payload["shipping_minor"])
        rows.append({
            "order_id": str(event["order_id"]),
            "event_id": str(event["event_id"]),
            "source_system": payload["source_system"],
            "input_kind": payload["input_kind"],
            "currency": payload["currency"],
            "purchase_month": local_purchase.month,
            "purchase_weekday": local_purchase.weekday(),
            "customer_state": str(payload["customer_state"]),
            "customer_zip_prefix": str(payload["customer_zip_prefix"]).zfill(5),
            "item_count": int(payload["item_count"]),
            "seller_count": int(payload["seller_count"]),
            "total_price": items_minor / 100,
            "total_freight": freight_minor / 100,
            "freight_ratio": freight_minor / items_minor if items_minor else 0.0,
            "est_days": (estimated - placed).total_seconds() / 86400,
            "placed_at": placed.isoformat(),
        })
    if forbidden_fields:
        raise ValueError(f"OrderPlaced snapshots contain post-purchase fields: {sorted(forbidden_fields)}")
    if unsupported_fields:
        raise ValueError(f"OrderPlaced snapshots contain unsupported fields: {sorted(unsupported_fields)}")
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError("No complete snapshot rows remain.")
    if frame["order_id"].duplicated().any() or frame["event_id"].duplicated().any():
        raise ValueError("OrderPlaced sample contains duplicate order/event IDs.")
    audit = {
        "n_events": len(events),
        "n_complete_snapshots": len(frame),
        "required_field_missing_counts": missing_by_field,
        "post_order_fields_present": sorted(forbidden_fields),
        "all_simulated_input": bool(frame["input_kind"].eq("SIMULATED_INPUT").all()),
        "all_commerce_demo_source": bool(frame["source_system"].eq("commerce_demo").all()),
    }
    return frame, audit


def quantiles(values: pd.Series) -> dict:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.empty:
        return {name: None for name in ("min", "p01", "p25", "p50", "p75", "p99", "max")}
    points = clean.quantile([0.01, 0.25, 0.5, 0.75, 0.99])
    return {
        "min": float(clean.min()), "p01": float(points.loc[0.01]),
        "p25": float(points.loc[0.25]), "p50": float(points.loc[0.5]),
        "p75": float(points.loc[0.75]), "p99": float(points.loc[0.99]),
        "max": float(clean.max()),
    }


def comparison_table(commerce: pd.DataFrame, reference: pd.DataFrame, bundle_ranges: dict,
                     bundle_vocabularies: dict) -> pd.DataFrame:
    rows = []
    for name in NUMERIC:
        ref = pd.to_numeric(reference[name], errors="coerce").dropna()
        observed = pd.to_numeric(commerce[name], errors="coerce")
        missing = int(observed.isna().sum())
        train_lo, train_hi = float(ref.min()), float(ref.max())
        is_primary = name != "est_days"
        outside_train = int((observed.lt(train_lo) | observed.gt(train_hi)).sum()) if is_primary else None
        bundle_range = bundle_ranges.get(name)
        outside_bundle = None
        if is_primary and bundle_range is not None:
            lo, hi = map(float, bundle_range)
            outside_bundle = int((observed.lt(lo) | observed.gt(hi)).sum())
        rows.append({
            "feature": name, "kind": "numeric" if is_primary else "sensitivity", "n_commerce": len(commerce), "missing": missing,
            "n_reference_train_S_A": len(ref), "reference_min": train_lo,
            "reference_p01": quantiles(ref)["p01"], "reference_p25": quantiles(ref)["p25"],
            "reference_p50": quantiles(ref)["p50"], "reference_p75": quantiles(ref)["p75"],
            "reference_p99": quantiles(ref)["p99"], "reference_max": train_hi,
            "commerce_min": float(observed.min()), "commerce_p25": float(observed.quantile(0.25)),
            "commerce_p50": float(observed.quantile(0.5)), "commerce_p75": float(observed.quantile(0.75)),
            "commerce_max": float(observed.max()), "outside_reference_min_max": outside_train,
            "outside_fixture_guard": outside_bundle, "unseen_count": None, "unseen_values": None,
        })
    for name in ("customer_state", "customer_zip_prefix"):
        ref = reference[name].dropna().astype(str)
        observed = commerce[name].astype(str)
        vocabulary = set(ref)
        unseen_values = sorted(set(observed) - vocabulary)
        fixture_vocabulary = set(bundle_vocabularies.get(name, []))
        has_other_fallback = "other" in fixture_vocabulary
        rows.append({
            "feature": name, "kind": "categorical", "n_commerce": len(commerce),
            "missing": int(commerce[name].isna().sum()), "n_reference_train_S_A": len(ref),
            "reference_min": None, "reference_p01": None, "reference_p25": None,
            "reference_p50": None, "reference_p75": None, "reference_p99": None,
            "reference_max": None, "commerce_min": None, "commerce_p25": None,
            "commerce_p50": None, "commerce_p75": None, "commerce_max": None,
            "outside_reference_min_max": None, "outside_fixture_guard": None,
            "unseen_count": int((~observed.isin(vocabulary)).sum()),
            "unseen_values": json.dumps(unseen_values, ensure_ascii=False),
            "fixture_other_fallback": has_other_fallback,
            "mapped_unseen_to_other_count": int((~observed.isin(vocabulary)).sum()) if has_other_fallback else 0,
            "reference_cardinality": len(vocabulary),
            "commerce_cardinality": int(observed.nunique()),
        })
    return pd.DataFrame(rows)


def git_state() -> dict:
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
        return {"git_head": commit, "working_tree_dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"git_head": None, "working_tree_dirty": None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g2-dir", type=Path, default=DEFAULT_G2)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    g0_manifest = json.loads((args.g0_dir / "protocol_manifest.json").read_text(encoding="utf-8"))
    feature_path = verified_g0_file(args.g0_dir, g0_manifest, "development_a_core.parquet")
    membership_path = verified_g0_file(args.g0_dir, g0_manifest, "development_membership.parquet")
    contract_path = verified_g0_file(args.g0_dir, g0_manifest, "feature_contract.json")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if contract.get("status") != "draft" or tuple(contract.get("predictors", ())) != CORE:
        raise ValueError("G0 feature contract differs from the expected draft A_core contract.")

    features = pd.read_parquet(feature_path, columns=["order_id", *CORE, "est_days"])
    membership = pd.read_parquet(membership_path, columns=["order_id", "split", "horizon_days", "disposition"])
    reference_membership = membership.loc[
        membership["split"].eq("train") & membership["horizon_days"].eq(60)
        & membership["disposition"].eq("S_A"), ["order_id"]
    ]
    if reference_membership["order_id"].duplicated().any():
        raise ValueError("G0 H60 train S_A membership is not unique by order_id.")
    reference = reference_membership.merge(features, on="order_id", how="left", validate="one_to_one")
    if reference[list(CORE)].isna().any().any():
        raise ValueError("G0 H60 train S_A reference contains missing core features.")

    events = json.loads(args.input.read_text(encoding="utf-8"))
    commerce, snapshot_audit = commerce_features(events)
    if not snapshot_audit["all_simulated_input"] or not snapshot_audit["all_commerce_demo_source"]:
        raise ValueError("E18 fixture must be Commerce SIMULATED_INPUT only.")
    if snapshot_audit["n_complete_snapshots"] != snapshot_audit["n_events"]:
        raise ValueError("E18 fixture contains incomplete snapshots; audit them before comparison.")
    invalid_states = sorted(set(commerce["customer_state"]) - BRAZIL_STATES)
    invalid_zips = sorted(set(commerce["customer_zip_prefix"][
        ~commerce["customer_zip_prefix"].str.fullmatch(r"[0-9]{5}")
        | commerce["customer_zip_prefix"].eq("00000")
    ]))
    if invalid_states or invalid_zips:
        raise ValueError("Commerce sample contains invalid Brazil state/ZIP values.")

    bundle_manifest = json.loads((args.g2_dir / "g2_parity_manifest.json").read_text(encoding="utf-8"))
    metadata_path = args.g2_dir / "technical_fixture_bundle/metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    preprocess_path = args.g2_dir / "technical_fixture_bundle/preprocess.json"
    preprocess = json.loads(preprocess_path.read_text(encoding="utf-8"))
    bundle_ranges = metadata["commerce_ranges"]
    bundle_vocabularies = preprocess["categorical_vocabularies"]
    comparison = comparison_table(commerce, reference, bundle_ranges, bundle_vocabularies)
    transformer = FeatureTransformer(preprocess)
    vector_dicts = [transformer.transform_to_dict(row) for row in commerce.to_dict("records")]
    vectors = np.asarray([list(row.values()) for row in vector_dicts], dtype=np.float64)
    if not np.isfinite(vectors).all():
        raise ValueError("Serving feature transformation produced non-finite values.")
    zip_other_key = "customer_zip_prefix__other"
    mapped_zip_other = sum(row.get(zip_other_key) == 1.0 for row in vector_dicts)
    args.output.mkdir(parents=True, exist_ok=True)
    commerce.to_csv(args.output / "commerce_features.csv", index=False)
    comparison.to_csv(args.output / "feature_comparison.csv", index=False, na_rep="")

    currency_counts = commerce["currency"].value_counts(dropna=False).to_dict()
    state_counts = commerce["customer_state"].value_counts(dropna=False).to_dict()
    zip_counts = commerce["customer_zip_prefix"].value_counts(dropna=False).to_dict()
    summary = {
        "run_id": "v6-e18-lite-commerce-fixture-2026-12-14-r1",
        "status": "MEASURED_DESCRIPTIVE_FIXTURE",
        "e18_acceptance": "PARTIAL_V6",
        "environment": "olist-v6-demo local sandbox; orders created through customer checkout",
        "sample": snapshot_audit,
        "reference": {
            "source": "G0 development A_core, H60 train S_A feature rows",
            "n": int(len(reference)), "labels_or_predictions_used": False,
            "feature_contract_status": contract["status"],
        },
        "currency_counts": {str(k): int(v) for k, v in currency_counts.items()},
        "state_counts": {str(k): int(v) for k, v in state_counts.items()},
        "zip_prefix_counts": {str(k): int(v) for k, v in zip_counts.items()},
        "invalid_state_count": len(invalid_states),
        "invalid_zip_count": len(invalid_zips),
        "numeric_outside_reference_min_max": {
            row["feature"]: int(row["outside_reference_min_max"])
            for row in comparison.to_dict("records") if row["kind"] == "numeric"
        },
        "numeric_outside_fixture_guard": {
            row["feature"]: row["outside_fixture_guard"]
            for row in comparison.to_dict("records") if row["kind"] == "numeric"
        },
        "categorical_unseen_in_reference_train": {
            row["feature"]: {
                "count": int(row["unseen_count"]), "values": json.loads(row["unseen_values"]),
                "fixture_other_fallback": bool(row["fixture_other_fallback"]),
                "mapped_to_other_count": int(row["mapped_unseen_to_other_count"]),
            }
            for row in comparison.to_dict("records") if row["kind"] == "categorical"
        },
        "sensitivity_outside_reference_min_max": {
            row["feature"]: int((commerce[row["feature"]].lt(reference[row["feature"]].min())
                                 | commerce[row["feature"]].gt(reference[row["feature"]].max())).sum())
            for row in comparison.to_dict("records") if row["kind"] == "sensitivity"
        },
        "serving_transform": {
            "all_vectors_finite": True,
            "vector_width": int(vectors.shape[1]),
            "feature_count_in_bundle": len(preprocess["scenario_a_features"]),
            "zip_prefix_rows_mapped_to_other": int(mapped_zip_other),
        },
        "fixture": {
            "model_id": metadata["model_id"], "evidence": metadata["evidence"],
            "bundle_sha256": bundle_manifest["technical_fixture_bundle_sha256"],
            "threshold": json.loads((args.g2_dir / "technical_fixture_bundle/threshold.json").read_text())["threshold"],
        },
        "item_count_semantics": "Count checkout item/SKU rows, matching Olist order_item_id rows; unit quantity does not inflate this feature.",
        "psi_or_smd_computed": False,
        "interpretation": "Descriptive compatibility check only. Ten homogeneous simulated orders do not establish real Commerce domain compatibility or online predictive quality.",
    }
    summary_path = args.output / "e18_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    numeric_rows = [row for row in comparison.to_dict("records") if row["kind"] == "numeric"]
    sensitivity_rows = [row for row in comparison.to_dict("records") if row["kind"] == "sensitivity"]
    categorical_rows = [row for row in comparison.to_dict("records") if row["kind"] == "categorical"]
    fmt = lambda value: "—" if value is None or pd.isna(value) else f"{float(value):.4g}"
    report = [
        "# E18-lite — Olist → Commerce feature compatibility",
        "",
        "**Status: `PARTIAL_V6` — descriptive technical fixture only.**",
        "",
        f"Run `{summary['run_id']}` compares {len(commerce)} real `OrderPlaced` snapshots from the local demo checkout with {len(reference):,} H60 train `S_A` feature rows from the G0 development artifact. It uses no labels or predictions.",
        "",
        "## Contract and coverage",
        "",
        f"- Required snapshot fields present: {len(commerce)}/{len(commerce)} rows; post-order fields in the scoring payload: {len(snapshot_audit['post_order_fields_present'])}.",
        f"- Input/source: all rows are `SIMULATED_INPUT` from `commerce_demo`; currency counts: `{summary['currency_counts']}`.",
        f"- Geography: valid Brazil state/ZIP rows {len(commerce)}/{len(commerce)}; state counts `{summary['state_counts']}`, ZIP-prefix counts `{summary['zip_prefix_counts']}`.",
        f"- Item and seller counts: item_count {int(commerce['item_count'].min())}–{int(commerce['item_count'].max())}; seller_count {int(commerce['seller_count'].min())}–{int(commerce['seller_count'].max())}.",
        "- `item_count` now counts checkout SKU rows, matching Olist's `order_item_id` row count; quantity is not counted as extra rows.",
        "",
        "## Distribution and OOD summary",
        "",
        "Numeric reference quantiles are computed on G0 H60 train `S_A`; Commerce quantiles are descriptive for this fixture. Range checks against the technical fixture's configured guards are not a release decision.",
        "",
        "| A_core feature | G0 train min–max | Commerce min–max | Outside G0 range | Outside fixture guard |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in numeric_rows:
        ref_range = f"{fmt(row['reference_min'])}–{fmt(row['reference_max'])}"
        commerce_range = f"{fmt(row['commerce_min'])}–{fmt(row['commerce_max'])}"
        guard = "—" if row["outside_fixture_guard"] is None else f"{int(row['outside_fixture_guard'])}/{len(commerce)}"
        report.append(f"| `{row['feature']}` | {ref_range} | {commerce_range} | {int(row['outside_reference_min_max'])}/{len(commerce)} | {guard} |")
    report.extend(["", "`est_days` sensitivity only (not scored in the primary A_core vector): reference range "
                   f"{fmt(reference['est_days'].min())}–{fmt(reference['est_days'].max())}, Commerce range "
                   f"{fmt(commerce['est_days'].min())}–{fmt(commerce['est_days'].max())}; "
                   f"{summary['sensitivity_outside_reference_min_max']['est_days']}/{len(commerce)} outside the reference range.", "",
                   "| Category | G0 train cardinality | Commerce cardinality | Unseen rows | Fixture `other` mapping | Unseen values |", "|---|---:|---:|---:|---|---|"])
    for row in categorical_rows:
        fallback = f"{int(row['mapped_unseen_to_other_count'])}/{len(commerce)} mapped" if row["fixture_other_fallback"] else "not available"
        report.append(f"| `{row['feature']}` | {int(row['reference_cardinality'])} | {int(row['commerce_cardinality'])} | {int(row['unseen_count'])}/{len(commerce)} | {fallback} | `{row['unseen_values']}` |")
    report.extend([
        "",
        f"Serving transform: all vectors finite ({vectors.shape[0]} × {vectors.shape[1]}); ZIP prefixes mapped to the fixture's `other` bucket: {mapped_zip_other}/{len(commerce)}.",
        "",
        "## Limits and next evidence",
        "",
        "This is a 10-order, one-state/one-ZIP compatible sandbox sample. It does not represent Vietnamese or other live Commerce traffic, and it does not estimate PSI/SMD because the fixture is too small and homogeneous. BRL values were not converted. Purchase month/weekday use `America/Sao_Paulo`; the source timestamp timezone for Olist remains unverified. `est_days` is descriptive sensitivity only; the checked G0 contract and serving bundle do not use it in the primary scored vector.",
        "",
        "The serving bundle is a `TECHNICAL_FIXTURE` copied from a `DEVELOPMENT_ONLY` run, with G1 evaluation exposure still `partially_exposed` and protocol status `draft`. Therefore this run does not establish E18 completion, E17 release acceptance, or predictive validity. Next: assess real supported-domain inputs without synthetic geography, add multi-line quantity cases, then collect a larger approved sample before drift statistics.",
        "",
        "Artifacts: [snapshot-derived features](commerce_features.csv), [feature comparison](feature_comparison.csv), [summary](e18_summary.json), [input OrderPlaced sample](commerce_orderplaced.json).",
        "",
    ])
    report_path = args.output / "report.md"
    report_path.write_text("\n".join(report), encoding="utf-8")

    input_paths = {
        "commerce_orderplaced.json": args.input,
        "g0_protocol_manifest.json": args.g0_dir / "protocol_manifest.json",
        "g0_feature_contract.json": contract_path,
        "g0_development_a_core.parquet": feature_path,
        "g0_development_membership.parquet": membership_path,
        "g2_manifest.json": args.g2_dir / "g2_parity_manifest.json",
        "technical_fixture_metadata.json": metadata_path,
        "technical_fixture_preprocess.json": preprocess_path,
        "order_workflow.py": ROOT / "services/order/workflow.py",
        "runner.py": Path(__file__),
    }
    generated = [args.output / "commerce_features.csv", args.output / "feature_comparison.csv", summary_path, report_path]
    manifest = {
        **summary,
        **git_state(),
        "created_at_utc": datetime.now(UTC).isoformat(),
        "input_sha256": {name: sha256(path) for name, path in input_paths.items()},
        "output_sha256": {path.name: sha256(path) for path in generated},
    }
    (args.output / "e18_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "run_id": summary["run_id"], "status": summary["status"],
        "commerce_n": len(commerce), "reference_n": len(reference),
        "outside_reference": summary["numeric_outside_reference_min_max"],
        "unseen": summary["categorical_unseen_in_reference_train"],
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
