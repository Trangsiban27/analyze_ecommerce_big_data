# G0 · RBAC source-manifest review workflow v1

**Status:** `IMPLEMENTED_SOURCE_REVIEW_PENDING_RUNTIME`

## Scope

Add a role-gated operator path to review and revoke the current Olist `RAW_DATASET` manifest. The workflow writes only source review metadata through a separate Mongo principal. It does not approve a snapshot, start research jobs, or change order records as part of this phase.

## Implemented

- Added `research.source.approve` to the `ADMIN` permission bundle. This permission is independent of `research.read` and `research.run`; a Researcher cannot approve/revoke sources, and Admin does not gain research-read/run access through this permission. Candidate reads and approve/revoke mutations require the new permission. Audit history requires `audit.read`.
- Added `GET /admin/source-manifests/current`, `POST /admin/source-manifests/{run_id}/approve`, `POST /admin/source-manifests/{run_id}/revoke`, and bounded `GET /admin/source-manifests/audit`. Mutations require a matching SHA-256 and a 10–500 character reason. Stale registry state returns `409`.
- Approval verifies the registry/candidate identity, raw scope, paired registry/manifest approval states, stage, run/version, output collection set/counts, source-file/code hash metadata and manifest digest. `REPAIRED` candidates must also carry repair identity, code hash and counts. No raw order rows are returned to the review UI.
- Approval and revocation claim the registry with a compare-and-set review lock. Intermediate states are rejected by existing source readers/writers. The candidate record is updated, an append-only audit event is inserted, and the registry is finalized last. Errors keep the source unavailable. Retrying an in-progress review requires the same actor, action, digest and reason.
- Added a separate `source_approval_service` Mongo user and `source_manifest_approver` role. It can find/update only the registry and source-manifest metadata, and find/insert/create only the audit collection; it has no raw collection access and no audit update/delete privilege. The regular `analytics_service` reader stays separate.
- Added the Admin page at `/admin/source-review` in Commerce mode, with candidate counts/digest, confirmation input, reason, approve/revoke/resume actions and recent audit events. Its copy explains that already-running reads may finish after revocation starts.
- Updated the API health shape, Compose environment, Mongo setup script, README and V6 RBAC/source-manifest sections.

## Readiness and limits

The implementation is source-reviewed only. Mongo user provisioning, effective grants, API startup against a configured reviewer URI, approval/revocation against a live registry, and UI runtime were not verified. No source was approved or revoked in this phase. Run `scripts/configure_olist_mongo.py` in the target environment to create/update the separate reviewer principal and refresh `.env` / `.env.commerce`, then recreate the Analytics API so it receives the URI.

Mongo is configured as a standalone service, so the workflow uses a fail-closed state machine rather than a multi-document transaction. A process interruption can leave the registry locked in an in-progress state. The same Admin account can resume only with the exact action, digest and reason; if that actor is unavailable or metadata is inconsistent, an operator must inspect and recover the registry manually. The audit row is append-only through this principal, but a Mongo root account remains able to alter it.

The review lock blocks new source reads and writers after it is claimed. Existing requests that resolved the approved registry before revocation may finish; the project does not yet coordinate readers with a lease. The manifest digest covers candidate identity and recorded output counts, not a cryptographic digest of every Mongo document. Runtime mutation by another privileged Mongo user remains outside this workflow's detection.

No tests, builds, setup scripts, database mutations, research runners or UI runtime were run. `git diff --check` and source-level cross-file review were used; this is not runtime acceptance evidence.

## Changed areas

FastAPI permission/dependency/router/service and health schema; Mongo user provisioning and Compose wiring; Admin React route/page/client types; ingest metadata cleanup; README and `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.
