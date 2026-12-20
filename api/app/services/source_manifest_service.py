"""RBAC-facing review workflow for Olist source-manifest activation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.source_manifest_contract import (
    CLEAN_SOURCE_COLLECTIONS,
    RAW_SOURCE_COLLECTIONS,
    SHA256_RE,
    source_manifest_digest as _manifest_digest,
    validate_source_manifest_pair,
)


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
        "repair_run_id": pointer.get("repair_run_id"),
        "repair_code_sha256": pointer.get("repair_code_sha256"),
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
                or attempt.get("repair_run_id") != pointer.get("repair_run_id")
                or attempt.get("repair_code_sha256") != pointer.get("repair_code_sha256")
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
                "repair_run_id": pointer.get("repair_run_id"),
                "repair_code_sha256": pointer.get("repair_code_sha256"),
                "repair_output_collection_counts": pointer.get("repair_output_collection_counts"),
                "started_at": datetime.now(timezone.utc),
            }
            lock_filter = {
                "_id": "olist", "run_id": run_id,
                "data_version": pointer["data_version"],
                "source_manifest_sha256": expected_digest,
                "repair_run_id": pointer.get("repair_run_id"),
                "repair_code_sha256": pointer.get("repair_code_sha256"),
                "stage_status": pointer["stage_status"],
                "approval_status": pointer["approval_status"],
                "writer_lock_owner": {"$exists": False},
                "status": pointer["status"],
            }
            if pointer.get("stage_status") == "REPAIRED":
                lock_filter["repair_run_id"] = pointer.get("repair_run_id")
                lock_filter["repair_code_sha256"] = pointer.get("repair_code_sha256")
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
            "repair_run_id": attempt.get("repair_run_id"),
            "repair_code_sha256": attempt.get("repair_code_sha256"),
            "repair_output_collection_counts": attempt.get("repair_output_collection_counts"),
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
            "repair_run_id": attempt.get("repair_run_id"),
            "repair_code_sha256": attempt.get("repair_code_sha256"),
            "repair_output_collection_counts": attempt.get("repair_output_collection_counts"),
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
