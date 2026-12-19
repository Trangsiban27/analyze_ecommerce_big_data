"""Build redacted examples of active V6 R1 repairs from the approved Olist generation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
E9 = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research" / f"repair-examples-run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_env() -> dict[str, str]:
    result: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip("\"'")
    return result


def load_e9_repair_counts() -> dict[str, int]:
    with (E9 / "repair_log.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    return {
        row["implementation_rule"]: int(row["n_affected"])
        for row in rows
        if row["implementation_rule"] in {"R1.1", "R1.4", "R1.9"}
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite repair examples: {output}")

    env = load_env()
    uri = env.get("MONGO_URI")
    if not uri:
        raise RuntimeError("MONGO_URI is not configured for the scoped Olist analytics reader.")
    if env.get("MONGO_DATABASE", "olist") != "olist":
        raise RuntimeError("Repair examples are pinned to the Olist research database.")

    e9 = json.loads((E9 / "e9_manifest.json").read_text(encoding="utf-8"))
    expected = e9["active_repair_generation"]
    client = MongoClient(uri, serverSelectionTimeoutMS=5_000, connectTimeoutMS=5_000)
    try:
        client.admin.command("ping")
        users = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"].get("authenticatedUsers", [])
        if not any(user.get("user") == "analytics_service" and user.get("db") == "olist" for user in users):
            raise PermissionError("Repair example build requires analytics_service on olist.")
        database = client["olist"]
        registry = database["source_manifest_registry"].find_one({"_id": "olist"}, {
            "status": 1, "scope": 1, "stage_status": 1, "approval_status": 1,
            "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
            "repair_run_id": 1, "repair_output_collection_counts": 1,
            "writer_lock_owner": 1,
        })
        if not registry or not (
            registry.get("status") == "READY"
            and registry.get("scope") == "RAW_DATASET"
            and registry.get("stage_status") == "REPAIRED"
            and registry.get("approval_status") == "APPROVED"
            and not registry.get("writer_lock_owner")
        ):
            raise RuntimeError("Olist registry is not unlocked READY/APPROVED/REPAIRED.")
        for key in ("run_id", "data_version", "source_manifest_sha256", "repair_run_id"):
            expected_key = {
                "run_id": "source_run_id",
                "data_version": "source_data_version",
            }.get(key, key)
            if str(registry.get(key)) != str(expected.get(expected_key)):
                raise RuntimeError(f"Active Olist registry differs from E9 lineage at {key}.")

        counts = {
            "R1.1": int(database["clean_orders"].count_documents({"flags.delivered_customer_missing": True})),
            "R1.4": int(database["clean_orders"].count_documents({"flags.carrier_before_approved": True})),
        }
        repair_logs = {}
        for rule in ("R1.1", "R1.4", "R1.9"):
            record = database["repair_log"].find_one({"_id": rule}, {"affected": 1, "action": 1})
            if not isinstance(record, dict):
                raise RuntimeError(f"Active repair log entry {rule} is missing.")
            repair_logs[rule] = {"affected": int(record["affected"]), "action": record["action"]}
        counts["R1.9"] = repair_logs["R1.9"]["affected"]

        e9_counts = load_e9_repair_counts()
        if counts != e9_counts:
            raise RuntimeError(f"Active repair counts differ from the E9 source audit: active={counts}, E9={e9_counts}")
        expected_collections = registry.get("repair_output_collection_counts", {})
        denominators = {
            "R1.1": int(expected_collections["clean_orders"]),
            "R1.4": int(expected_collections["clean_orders"]),
            "R1.9": int(expected_collections["clean_products"]),
        }
        lineage = {
            "source_run_id": registry["run_id"],
            "data_version": registry["data_version"],
            "source_manifest_sha256": registry["source_manifest_sha256"],
            "repair_run_id": registry["repair_run_id"],
            "approval_status": registry["approval_status"],
            "stage_status": registry["stage_status"],
        }
        registry_after = database["source_manifest_registry"].find_one({"_id": "olist"}, {
            "status": 1, "scope": 1, "stage_status": 1, "approval_status": 1,
            "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
            "repair_run_id": 1, "writer_lock_owner": 1,
        })
        if not registry_after or any(registry_after.get(key) != registry.get(key) for key in (
            "status", "scope", "stage_status", "approval_status", "run_id", "data_version",
            "source_manifest_sha256", "repair_run_id", "writer_lock_owner",
        )) or registry_after.get("writer_lock_owner"):
            raise RuntimeError("Olist registry changed or became locked during repair example reads.")
    finally:
        client.close()

    examples = [
        {
            "rule": "R1.1",
            "source": "orders",
            "raw_pattern_redacted": "order_status=delivered; delivered_customer timestamp=NULL",
            "repair_policy": "Retain the order and source evidence; mark missing delivery timestamp.",
            "clean_pattern_redacted": "timestamps.delivered_customer=NULL; flags.delivered_customer_missing=true",
            "affected_records": counts["R1.1"],
            "denominator": denominators["R1.1"],
            "count_basis": "Active clean_orders flag count; equals E9 source audit hit count.",
        },
        {
            "rule": "R1.4",
            "source": "orders",
            "raw_pattern_redacted": "delivered_carrier timestamp < approved timestamp",
            "repair_policy": "Preserve original timestamps; null the invalid downstream carrier timestamp and flag.",
            "clean_pattern_redacted": "timestamps.delivered_carrier=NULL; timestamps_original retained; flags.carrier_before_approved=true",
            "affected_records": counts["R1.4"],
            "denominator": denominators["R1.4"],
            "count_basis": "Active clean_orders flag count; equals E9 source audit hit count.",
        },
        {
            "rule": "R1.9",
            "source": "products",
            "raw_pattern_redacted": "category.name_pt is NULL or blank",
            "repair_policy": "Fill only missing category; do not infer from reviews or unrelated fields.",
            "clean_pattern_redacted": "category={name_pt:unknown,name_en:unknown}",
            "affected_records": counts["R1.9"],
            "denominator": denominators["R1.9"],
            "count_basis": "Active repair_log affected count; equals E9 source audit hit count.",
        },
    ]
    output.mkdir(parents=True)
    csv_path = output / "quality_repair_examples.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(examples[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(examples)

    report = f"""# Redacted raw → repair → clean examples

**Status:** `PASS_ACTIVE_GENERATION_COUNT_RECONCILIATION`<br>
**Lineage:** source `{lineage['source_run_id']}`, data version `{lineage['data_version']}`, repair `{lineage['repair_run_id']}` (`{lineage['stage_status']}/{lineage['approval_status']}`).<br>
**Access:** read-only `analytics_service`; no MongoDB writes. The CSV contains field patterns and aggregate counts only; no order IDs, product IDs, customer IDs, ZIP codes or coordinates.

| Rule | Raw pattern | Repair / clean result | Affected / denominator |
|---|---|---|---:|
| R1.1 | Delivered order missing delivered timestamp | Keep the order; preserve raw evidence; flag missing delivery time | {counts['R1.1']:,} / {denominators['R1.1']:,} |
| R1.4 | Carrier handoff timestamp precedes approval | Preserve original timestamps; null invalid downstream carrier time; flag sequence error | {counts['R1.4']:,} / {denominators['R1.4']:,} |
| R1.9 | Product category absent or blank | Set only missing category fields to `unknown` | {counts['R1.9']:,} / {denominators['R1.9']:,} |

Counts were checked against the live active clean generation/repair log and matched the independent E9 source audit exactly. See [`quality_repair_examples.csv`](quality_repair_examples.csv) for the redacted field-level mapping.

## Data flow

```mermaid
flowchart LR
  A[Approved Olist raw collections] --> B[PySpark Tier R1 validation and repair]
  B --> C[clean_orders]
  B --> D[clean_products]
  B --> E[clean_geo_zip and clean_geo_city]
  B --> F[repair_log for active generation]
  C --> G[Q1–Q7 and retrospective feature pipeline]
  D --> G
  E --> G
```

The checks are descriptive data-quality actions, not evidence that repair improves predictive performance. The E9 CSV source audit itself does not mutate rows; this package separately checks the currently approved repaired generation. Source-timezone attestation remains blocked, and the retrospective protocol/test-independence labels are unchanged.
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": "v6-redacted-repair-examples-v1",
        "status": "PASS_ACTIVE_GENERATION_COUNT_RECONCILIATION",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "read_only": True,
        "mongo_write_attempted": False,
        "lineage": lineage,
        "counts": counts,
        "denominators": denominators,
        "e9_active_generation_status": expected["status"],
        "repair_examples_sha256": sha256(csv_path),
        "report_sha256": sha256(report_path),
        "runner_sha256": sha256(Path(__file__)),
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "counts": counts, "output": str(output.relative_to(ROOT))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
