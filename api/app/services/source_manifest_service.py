"""RBAC-facing review workflow for Olist source-manifest activation."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError


RAW_SOURCE_COLLECTIONS = {
    "orders", "products", "sellers", "geo_zip", "geolocation_raw",
}
CLEAN_SOURCE_COLLECTIONS = {
    "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city", "repair_log",
}
SHA256_RE = re.compile(r"[0-9a-f]{64}")
IDENTITY_FIELDS = (
    "manifest_version", "dataset", "run_id", "scope", "data_version",
    "source_files", "source_to_collection", "output_collections", "implementation_sha256",
)


def _manifest_digest(manifest: dict[str, Any], counts: dict[str, int]) -> str:
    payload = {key: manifest[key] for key in IDENTITY_FIELDS}
    payload["output_collection_counts"] = counts
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_source_manifest_pair(
    pointer: dict[str, Any], manifest: dict[str, Any], expected_digest: str
) -> str | None:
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
        or any(not isinstance(key, str) or not isinstance(value, list) or any(not isinstance(v, str) for v in value)
               for key, value in source_map.items())
    ):
        return "Manifest ứng viên, registry hoặc SHA-256 không khớp."

    review_state = (
        pointer.get("status"),
        pointer.get("approval_status"),
        manifest.get("approval_status"),
    )
    allowed_review_states = {
        ("BUILDING", "PENDING_REVIEW", "PENDING_REVIEW"),
        ("READY", "APPROVED", "APPROVED"),
        ("REVOKED", "REVOKED", "REVOKED"),
        # These paired intermediate states make interrupted reviews resumable.
        ("APPROVAL_IN_PROGRESS", "PENDING_REVIEW", "PENDING_REVIEW"),
        ("APPROVAL_IN_PROGRESS", "PENDING_REVIEW", "APPROVED"),
        ("REVOCATION_IN_PROGRESS", "APPROVED", "APPROVED"),
        ("REVOCATION_IN_PROGRESS", "APPROVED", "REVOKED"),
    }
    if review_state not in allowed_review_states:
        return "Trạng thái phê duyệt giữa registry và manifest không khớp."

    try:
        actual_digest = _manifest_digest(manifest, counts)
    except (KeyError, TypeError, ValueError):
        return "Không thể tính lại SHA-256 của manifest ứng viên."
    if actual_digest != digest:
        return "Nội dung manifest không khớp SHA-256 đã đăng ký."

    if stage == "REPAIRED":
        repair_counts = pointer.get("repair_output_collection_counts")
        if (
            not isinstance(pointer.get("repair_run_id"), str) or not pointer.get("repair_run_id")
            or not isinstance(pointer.get("repair_code_sha256"), str)
            or not SHA256_RE.fullmatch(pointer["repair_code_sha256"])
            or not isinstance(repair_counts, dict)
            or set(repair_counts) != CLEAN_SOURCE_COLLECTIONS
            or any(type(repair_counts[name]) is not int or repair_counts[name] < 0 for name in CLEAN_SOURCE_COLLECTIONS)
        ):
            return "Thông tin repair của nguồn chưa đầy đủ hoặc không hợp lệ."
    return None


async def _load_current(db: AsyncDatabase, run_id: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    pointer = await db["source_manifest_registry"].find_one({"_id": "olist"})
    if not isinstance(pointer, dict) or (run_id is not None and pointer.get("run_id") != run_id):
        return pointer if isinstance(pointer, dict) else None, None
    manifest = await db["source_manifests"].find_one({"_id": pointer.get("run_id")})
    return pointer, manifest if isinstance(manifest, dict) else None


async def current_source_manifest(db: AsyncDatabase, actor_id: str) -> dict[str, Any]:
    try:
        pointer, manifest = await _load_current(db)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Không đọc được registry nguồn Olist.") from exc
    if pointer is None:
        return {"available": False, "candidate": None, "message": "Chưa có registry nguồn Olist."}

    digest = pointer.get("source_manifest_sha256")
    integrity_error = (
        validate_source_manifest_pair(pointer, manifest, digest)
        if isinstance(manifest, dict) and isinstance(digest, str) and SHA256_RE.fullmatch(digest)
        else "Thiếu manifest ứng viên hoặc SHA-256 hợp lệ."
    )
    attempt = pointer.get("approval_attempt")
    attempt = attempt if isinstance(attempt, dict) else None
    if attempt and (
        attempt.get("action") not in {"APPROVE", "REVOKE"}
        or not isinstance(attempt.get("attempt_id"), str)
        or not isinstance(attempt.get("actor_id"), str)
        or not isinstance(attempt.get("reason"), str)
        or not isinstance(attempt.get("started_at"), datetime)
    ):
        integrity_error = "Trạng thái thao tác duyệt đang dở bị lỗi; cần kiểm tra thủ công."
        attempt = None
    has_review_lock = (
        pointer.get("status") in {"APPROVAL_IN_PROGRESS", "REVOCATION_IN_PROGRESS"}
        or (isinstance(pointer.get("writer_lock_owner"), str)
            and pointer["writer_lock_owner"].startswith("source-review:"))
    )
    if has_review_lock and (
        attempt is None
        or pointer.get("status") not in {"APPROVAL_IN_PROGRESS", "REVOCATION_IN_PROGRESS"}
        or pointer.get("writer_lock_owner") != f"source-review:{attempt.get('attempt_id')}"
    ):
        integrity_error = "Khóa review và trạng thái registry không khớp; cần kiểm tra thủ công."
        attempt = None
    elif "writer_lock_owner" in pointer and not has_review_lock:
        integrity_error = "Registry đang bị khóa bởi một writer; hiện chưa thể review nguồn."
    is_pending = (
        pointer.get("status") == "BUILDING"
        and pointer.get("approval_status") == "PENDING_REVIEW"
        and pointer.get("stage_status") in {"RAW_READY", "REPAIRED"}
        and "writer_lock_owner" not in pointer
        and isinstance(manifest, dict)
        and manifest.get("approval_status") == "PENDING_REVIEW"
    )
    candidate = {
        "run_id": pointer.get("run_id"),
        "data_version": pointer.get("data_version"),
        "scope": pointer.get("scope"),
        "stage_status": pointer.get("stage_status"),
        "status": pointer.get("status"),
        "approval_status": pointer.get("approval_status"),
        "source_manifest_sha256": digest,
        "output_collection_counts": pointer.get("output_collection_counts"),
        "repair_output_collection_counts": pointer.get("repair_output_collection_counts"),
        "reviewable": is_pending and integrity_error is None,
        "integrity_error": integrity_error,
        "attempt": None,
    }
    if attempt:
        candidate["attempt"] = {
            "action": attempt.get("action"),
            "reason": attempt.get("reason"),
            "started_at": attempt.get("started_at"),
            "can_resume": attempt.get("actor_id") == actor_id,
        }
    return {"available": True, "candidate": candidate, "message": None}


async def _append_audit_once(db: AsyncDatabase, event: dict[str, Any]) -> None:
    collection = db["source_manifest_audit"]
    existing = await collection.find_one({"_id": event["_id"]}, {"_id": 1, "run_id": 1, "action": 1})
    if existing:
        if existing.get("run_id") != event["run_id"] or existing.get("action") != event["action"]:
            raise HTTPException(status_code=409, detail="ID sự kiện kiểm toán đã được dùng cho thao tác khác.")
        return
    await collection.insert_one(event)


async def review_source_manifest(
    db: AsyncDatabase,
    *,
    action: str,
    run_id: str,
    expected_digest: str,
    reason: str,
    actor_id: str,
    actor_roles: list[str],
    correlation_id: str,
) -> dict[str, Any]:
    if action not in {"APPROVE", "REVOKE"}:
        raise ValueError("Unsupported source-review action")
    if not SHA256_RE.fullmatch(expected_digest):
        raise HTTPException(status_code=422, detail="SHA-256 manifest không hợp lệ.")
    try:
        pointer, manifest = await _load_current(db, run_id)
        if not isinstance(pointer, dict) or not isinstance(manifest, dict):
            raise HTTPException(status_code=409, detail="Nguồn đã thay đổi hoặc không còn là registry hiện hành.")
        integrity_error = validate_source_manifest_pair(pointer, manifest, expected_digest)
        if integrity_error:
            raise HTTPException(status_code=409, detail=integrity_error)

        attempt = pointer.get("approval_attempt")
        is_resume = pointer.get("status") in {"APPROVAL_IN_PROGRESS", "REVOCATION_IN_PROGRESS"}
        expected_progress_status = "APPROVAL_IN_PROGRESS" if action == "APPROVE" else "REVOCATION_IN_PROGRESS"
        if is_resume:
            if (
                pointer.get("status") != expected_progress_status
                or not isinstance(attempt, dict)
                or attempt.get("action") != action
                or attempt.get("source_manifest_sha256") != expected_digest
                or attempt.get("actor_id") != actor_id
                or attempt.get("reason") != reason
                or not isinstance(attempt.get("attempt_id"), str)
                or not isinstance(attempt.get("started_at"), datetime)
                or pointer.get("writer_lock_owner") != f"source-review:{attempt.get('attempt_id')}"
            ):
                raise HTTPException(status_code=409, detail="Một thao tác duyệt khác đang chạy hoặc cần được tiếp tục bởi đúng người khởi tạo.")
            attempt_id = attempt["attempt_id"]
        else:
            if "writer_lock_owner" in pointer:
                raise HTTPException(status_code=409, detail="Nguồn đang được một writer xử lý.")
            if action == "APPROVE":
                if pointer.get("status") != "BUILDING" or pointer.get("approval_status") != "PENDING_REVIEW" or manifest.get("approval_status") != "PENDING_REVIEW":
                    raise HTTPException(status_code=409, detail="Nguồn không còn ở trạng thái chờ duyệt.")
            elif pointer.get("status") != "READY" or pointer.get("approval_status") != "APPROVED" or manifest.get("approval_status") != "APPROVED":
                raise HTTPException(status_code=409, detail="Chỉ có thể thu hồi nguồn hiện hành đã được duyệt.")

            attempt_id = uuid4().hex
            attempt = {
                "attempt_id": attempt_id,
                "action": action,
                "actor_id": actor_id,
                "reason": reason,
                "source_manifest_sha256": expected_digest,
                "started_at": datetime.now(timezone.utc),
            }
            lock_filter = {
                "_id": "olist", "run_id": run_id,
                "data_version": pointer["data_version"],
                "source_manifest_sha256": expected_digest,
                "stage_status": pointer["stage_status"],
                "approval_status": pointer["approval_status"],
                "writer_lock_owner": {"$exists": False},
                "status": pointer["status"],
            }
            claimed = await db["source_manifest_registry"].update_one(
                lock_filter,
                {"$set": {
                    "status": expected_progress_status,
                    "writer_lock_owner": f"source-review:{attempt_id}",
                    "writer_lock_acquired_at": attempt["started_at"],
                    "approval_attempt": attempt,
                    "updated_at": attempt["started_at"],
                }},
            )
            if claimed.matched_count != 1:
                raise HTTPException(status_code=409, detail="Nguồn vừa thay đổi; hãy tải lại trước khi duyệt.")

        approval_record = {
            "approval_id": attempt_id,
            "actor_id": actor_id,
            "actor_roles": actor_roles,
            "reason": reason,
            "source_manifest_sha256": expected_digest,
            "reviewed_at": attempt["started_at"],
        }
        source_manifests = db["source_manifests"]
        manifest_state = manifest.get("approval_status")
        applied_record_key = "approval_record" if action == "APPROVE" else "revocation_record"
        applied_record = manifest.get(applied_record_key)
        already_applied = (
            manifest_state == ("APPROVED" if action == "APPROVE" else "REVOKED")
            and isinstance(applied_record, dict)
            and applied_record.get("approval_id") == attempt_id
        )
        if not already_applied:
            expected_manifest_states = ["PENDING_REVIEW"] if action == "APPROVE" else ["APPROVED"]
            update = await source_manifests.update_one(
                {"_id": run_id, "source_manifest_sha256": expected_digest, "approval_status": {"$in": expected_manifest_states}},
                {"$set": {
                    "approval_status": "APPROVED" if action == "APPROVE" else "REVOKED",
                    "approval_record" if action == "APPROVE" else "revocation_record": approval_record,
                    "updated_at": datetime.now(timezone.utc),
                }},
            )
            if update.matched_count != 1:
                raise HTTPException(status_code=409, detail="Manifest ứng viên đã đổi trạng thái trong lúc duyệt.")

        audit_event = {
            "_id": attempt_id,
            "event_type": "SOURCE_MANIFEST_APPROVAL" if action == "APPROVE" else "SOURCE_MANIFEST_REVOCATION",
            "action": action,
            "run_id": run_id,
            "data_version": pointer["data_version"],
            "source_manifest_sha256": expected_digest,
            "scope": pointer["scope"],
            "stage_status": pointer["stage_status"],
            "previous_approval_status": "PENDING_REVIEW" if action == "APPROVE" else "APPROVED",
            "target_approval_status": "APPROVED" if action == "APPROVE" else "REVOKED",
            "registry_status_when_decision_recorded": expected_progress_status,
            "actor_id": actor_id,
            "actor_roles": actor_roles,
            "reason": reason,
            "occurred_at": attempt["started_at"],
            "correlation_id": correlation_id,
        }
        await _append_audit_once(db, audit_event)

        next_status = "READY" if action == "APPROVE" else "REVOKED"
        next_approval_status = "APPROVED" if action == "APPROVE" else "REVOKED"
        finalized = await db["source_manifest_registry"].update_one(
            {
                "_id": "olist", "run_id": run_id,
                "source_manifest_sha256": expected_digest,
                "status": expected_progress_status,
                "approval_status": pointer["approval_status"],
                "writer_lock_owner": f"source-review:{attempt_id}",
            },
            {"$set": {
                "status": next_status,
                "approval_status": next_approval_status,
                "approval_record" if action == "APPROVE" else "revocation_record": approval_record,
                "updated_at": datetime.now(timezone.utc),
            }, "$unset": {
                "writer_lock_owner": "",
                "writer_lock_acquired_at": "",
                "approval_attempt": "",
            }},
        )
        if finalized.matched_count != 1:
            raise HTTPException(status_code=409, detail="Không thể công bố thay đổi; registry vẫn bị khóa an toàn.")
        return {
            "run_id": run_id,
            "source_manifest_sha256": expected_digest,
            "status": next_status,
            "approval_status": next_approval_status,
            "approval_id": attempt_id,
            "action": action,
        }
    except HTTPException:
        raise
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Không thể hoàn tất workflow duyệt nguồn; registry vẫn đóng fail-closed.") from exc


async def list_source_manifest_audit(db: AsyncDatabase, limit: int = 50) -> list[dict[str, Any]]:
    try:
        cursor = db["source_manifest_audit"].find({}, projection={"_id": 0}).sort("occurred_at", -1).limit(limit)
        return [item async for item in cursor]
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Không đọc được audit nguồn Olist.") from exc
