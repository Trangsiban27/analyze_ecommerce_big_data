"""Framework-independent Olist source-manifest identity contract shared by API and Spark jobs."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

SHA256_RE = re.compile(r"[0-9a-f]{64}")
IDENTITY_FIELDS = (
    "manifest_version", "dataset", "run_id", "scope", "data_version",
    "source_files", "source_to_collection", "output_collections", "implementation_sha256",
)
RAW_SOURCE_COLLECTIONS = {
    "orders", "products", "sellers", "geo_zip", "geolocation_raw",
}
CLEAN_SOURCE_COLLECTIONS = {
    "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city", "repair_log",
}


def source_manifest_digest(manifest: dict[str, Any], counts: dict[str, int]) -> str:
    """Hash the canonical source identity plus registered raw collection counts."""
    payload = {key: manifest[key] for key in IDENTITY_FIELDS}
    payload["output_collection_counts"] = counts
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_source_manifest_pair(
    pointer: dict[str, Any], manifest: dict[str, Any], expected_digest: str
) -> str | None:
    """Validate source identity, digest, approval state, counts, and repair metadata."""
    run_id = pointer.get("run_id")
    version = pointer.get("data_version")
    digest = pointer.get("source_manifest_sha256")
    stage = pointer.get("stage_status")
    output_collections = manifest.get("output_collections")
    counts = manifest.get("output_collection_counts")
    source_files = manifest.get("source_files")
    implementation = manifest.get("implementation_sha256")
    source_map = manifest.get("source_to_collection")

    if (
        not isinstance(run_id, str) or not run_id
        or manifest.get("_id") != run_id or manifest.get("run_id") != run_id
        or manifest.get("dataset") != "olist"
        or manifest.get("manifest_version") != "olist-raw-ingest-v1"
        or manifest.get("scope") != "RAW_DATASET" or pointer.get("scope") != "RAW_DATASET"
        or manifest.get("build_status") != "READY"
        or not isinstance(version, str) or not version or manifest.get("data_version") != version
        or not isinstance(digest, str) or not SHA256_RE.fullmatch(digest)
        or digest != expected_digest or manifest.get("source_manifest_sha256") != digest
        or stage not in {"RAW_READY", "REPAIRED"}
        or not isinstance(output_collections, list)
        or any(not isinstance(name, str) for name in output_collections)
        or len(output_collections) != len(set(output_collections))
        or set(output_collections) != RAW_SOURCE_COLLECTIONS
        or not isinstance(counts, dict)
        or set(counts) != RAW_SOURCE_COLLECTIONS
        or any(type(counts[name]) is not int or counts[name] < 0 for name in RAW_SOURCE_COLLECTIONS)
        or pointer.get("output_collection_counts") != counts
        or not isinstance(source_files, dict) or not source_files
        or any(
            not isinstance(name, str)
            or not isinstance(item, dict)
            or not isinstance(item.get("sha256"), str)
            or not SHA256_RE.fullmatch(item["sha256"])
            or type(item.get("records")) is not int
            or item["records"] < 0
            for name, item in source_files.items()
        )
        or not isinstance(implementation, dict) or not implementation
        or any(not isinstance(value, str) or not SHA256_RE.fullmatch(value) for value in implementation.values())
        or not isinstance(source_map, dict) or not source_map
        or any(
            not isinstance(key, str)
            or not isinstance(value, list)
            or any(not isinstance(item, str) for item in value)
            for key, value in source_map.items()
        )
    ):
        return "Manifest ứng viên, registry hoặc SHA-256 không khớp."

    review_state = (
        pointer.get("status"), pointer.get("approval_status"), manifest.get("approval_status"),
    )
    allowed_review_states = {
        ("BUILDING", "PENDING_REVIEW", "PENDING_REVIEW"),
        ("READY", "APPROVED", "APPROVED"),
        ("REVOKED", "REVOKED", "REVOKED"),
        ("APPROVAL_IN_PROGRESS", "PENDING_REVIEW", "PENDING_REVIEW"),
        ("APPROVAL_IN_PROGRESS", "PENDING_REVIEW", "APPROVED"),
        ("REVOCATION_IN_PROGRESS", "APPROVED", "APPROVED"),
        ("REVOCATION_IN_PROGRESS", "APPROVED", "REVOKED"),
    }
    if review_state not in allowed_review_states:
        return "Trạng thái phê duyệt giữa registry và manifest không khớp."

    try:
        actual_digest = source_manifest_digest(manifest, counts)
    except (KeyError, TypeError, ValueError):
        return "Không thể tính lại SHA-256 của manifest ứng viên."
    if actual_digest != digest:
        return "Nội dung manifest không khớp SHA-256 đã đăng ký."

    if stage == "REPAIRED":
        repair_counts = pointer.get("repair_output_collection_counts")
        repair_digest = pointer.get("repair_code_sha256")
        if (
            not isinstance(pointer.get("repair_run_id"), str) or not pointer["repair_run_id"]
            or not isinstance(repair_digest, str)
            or not SHA256_RE.fullmatch(repair_digest)
            or not isinstance(repair_counts, dict)
            or set(repair_counts) != CLEAN_SOURCE_COLLECTIONS
            or any(type(repair_counts[name]) is not int or repair_counts[name] < 0 for name in CLEAN_SOURCE_COLLECTIONS)
        ):
            return "Thông tin repair của nguồn chưa đầy đủ hoặc không hợp lệ."
    return None
