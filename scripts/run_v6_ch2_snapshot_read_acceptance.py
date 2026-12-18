#!/usr/bin/env python3
"""Read-only acceptance for the published V6 labels/splits API contract."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from pymongo import AsyncMongoClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from app.services.analytics_service import fetch_v6_research_collection  # noqa: E402


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, value = stripped.split("=", 1)
            values[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return values


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def run_acceptance() -> dict:
    env = read_env(ROOT / ".env")
    uri = env.get("MONGO_URI")
    if not uri:
        raise RuntimeError("MONGO_URI reader principal is missing from .env")
    client = AsyncMongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
    try:
        await client.admin.command("ping")
        db = client["olist"]
        pointer = await db["source_manifest_registry"].find_one({"_id": "olist"})
        if not isinstance(pointer, dict):
            raise AssertionError("approved Olist registry pointer is missing")
        if not (
            pointer.get("status") == "READY"
            and pointer.get("scope") == "RAW_DATASET"
            and pointer.get("stage_status") == "REPAIRED"
            and pointer.get("approval_status") == "APPROVED"
            and not pointer.get("writer_lock_owner")
        ):
            raise AssertionError("Olist registry is not unlocked READY/APPROVED/REPAIRED")
        lineage = {
            "source_run_id": pointer["run_id"],
            "source_data_version": pointer["data_version"],
            "source_manifest_sha256": pointer["source_manifest_sha256"],
            "source_scope": pointer["scope"],
            "source_stage_status": pointer["stage_status"],
            "source_approval_status": pointer["approval_status"],
        }
        repair_run_id = pointer["repair_run_id"]

        first = await fetch_v6_research_collection(
            db,
            collection_name="v6_labels",
            source_lineage=lineage,
            repair_run_id=repair_run_id,
            page_size=5,
        )
        assert first["available"] and first["snapshot_id"]
        first_ids = [row["order_id"] for row in first["items"]]
        assert len(first_ids) == 5 and first_ids == sorted(first_ids)
        assert len(set(first_ids)) == 5
        assert not any(
            {"review_comment_message", "customer_id", "customer_unique_id"} & set(row)
            for row in first["items"]
        ), "API allowlist unexpectedly exposed review text or customer identifiers"

        second = await fetch_v6_research_collection(
            db,
            collection_name="v6_labels",
            source_lineage=lineage,
            repair_run_id=repair_run_id,
            snapshot_id=first["snapshot_id"],
            page_size=5,
            after_order_id=first_ids[-1],
        )
        second_ids = [row["order_id"] for row in second["items"]]
        assert second["available"] and len(second_ids) == 5
        assert second_ids == sorted(second_ids) and set(first_ids).isdisjoint(second_ids)
        assert second_ids[0] > first_ids[-1]

        test_split = await fetch_v6_research_collection(
            db,
            collection_name="v6_split_membership",
            source_lineage=lineage,
            repair_run_id=repair_run_id,
            snapshot_id=first["snapshot_id"],
            page_size=5,
            split="test",
            scenario="primary",
        )
        assert test_split["available"] and len(test_split["items"]) == 5
        assert {row["split"] for row in test_split["items"]} == {"test"}
        assert {row["scenario"] for row in test_split["items"]} == {"primary"}

        quality = await fetch_v6_research_collection(
            db,
            collection_name="v6_quality_reports",
            source_lineage=lineage,
            repair_run_id=repair_run_id,
            snapshot_id=first["snapshot_id"],
        )
        assert quality["available"] and len(quality["items"]) == 1
        marker = quality["items"][0]
        assert marker["status"] == "COMPLETE"
        assert marker["snapshot_id"] == first["snapshot_id"]
        assert marker["summary"]["n_labeled"] == 13558
        assert marker["summary"]["n_positive"] == 1377

        incomplete = await fetch_v6_research_collection(
            db,
            collection_name="v6_labels",
            source_lineage=lineage,
            repair_run_id=repair_run_id,
            snapshot_id="nonexistent-incomplete-snapshot",
            page_size=5,
        )
        assert not incomplete["available"] and incomplete["items"] == []

        return {
            "status": "PASS",
            "read_only": True,
            "source_lineage": lineage,
            "repair_run_id": repair_run_id,
            "snapshot_id": first["snapshot_id"],
            "checks": {
                "approved_registry_guard": "PASS",
                "complete_marker_required": "PASS",
                "label_keyset_pagination": "PASS",
                "split_filtering": "PASS",
                "quality_summary_matches_published_counts": "PASS",
                "review_text_and_customer_ids_redacted": "PASS",
                "unknown_snapshot_fail_closed": "PASS",
            },
            "sample_counts": {
                "label_page_size": len(first_ids),
                "second_label_page_size": len(second_ids),
                "primary_test_page_size": len(test_split["items"]),
                "n_labeled": marker["summary"]["n_labeled"],
                "n_positive": marker["summary"]["n_positive"],
            },
            "timestamp_policy": {
                "cohort_timezone": "America/Sao_Paulo",
                "source_timezone_attestation": "BLOCKED_REFERENCE",
            },
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    finally:
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "artifacts/v6/research/g0-v6-snapshot-read-acceptance-20261218-v1",
    )
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error(f"Refusing to overwrite acceptance evidence: {args.output_dir}")
    report = asyncio.run(run_acceptance())
    args.output_dir.mkdir(parents=True)
    report_path = args.output_dir / "acceptance.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "artifact_id": "v6-ch2-snapshot-read-acceptance-v1",
        "status": report["status"],
        "read_only": True,
        "snapshot_id": report["snapshot_id"],
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha_file(Path(__file__)),
        "artifact_sha256": {"acceptance.json": sha_file(report_path)},
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": report["status"], "snapshot_id": report["snapshot_id"], "checks": report["checks"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
