# Research namespace and data-view RBAC gap

**Date:** 2026-12-16  
**Status:** User selected one shared approved Olist scope for the MVP; source policy is now explicit and enforced. Per-account view grants are intentionally not part of this deployment.

## Current behavior

- `research_principal` resolves the Commerce session and derives the shared `olist-approved` scope only when the verified roles include `RESEARCHER`; `require_permission` requires both that scope and the matching `research.read` / `research.run` role permission. An Admin gains the scope only when also assigned `RESEARCHER`.
- Research reads resolve one global Olist registry pointer and fail closed unless its source manifest is approved, ready, and unlocked. A caller may select from the fixed Olist view set (`auto`, `orders`, `clean_orders`, `repaired`, `orders_view`); each selected view is checked against that global registry and its lineage.
- The shared scope is an API entitlement, not new provenance for every artifact. Existing legacy `/stats/r` summaries remain labeled `LEGACY_UNVERIFIED`; Spark History remains curated operational metadata without source lineage. Their existing field allowlists and separate lineage/readiness gates still apply.
- Neither the identity claims nor the source resolver bind the requesting account to an individual namespace, protocol, or subset of those views. All accounts with `RESEARCHER` share the same active approved Olist view set.

## Boundary and decision

The current single-source deployment has one global approved Olist context, so role plus global registry approval does prevent access to unapproved source generations. It does not provide per-account data-view isolation if additional namespaces, research protocols, or purpose-specific views are introduced. The V6 permission table describes scoped access, while the source currently implements shared Olist scope.

Decision: use one shared `olist-approved` namespace. The API derives this scope only from a verified `RESEARCHER` role, requires it for `research.read`/`research.run`, resolves source-backed reads through the global approved Olist registry, and limits source selection to the fixed Olist view set. Cache identities now include the namespace. Admin without the additional `RESEARCHER` role receives no scope. New Olist source views remain blocked until explicitly added to policy. This scope does not upgrade legacy artifacts to source-verified evidence.

Per-account/protocol grants are intentionally out of scope while the project has one shared Olist research dataset. Revisit only if separate datasets, projects, protocols, or researcher groups are introduced.

## Verification

- Read `api/app/authz.py`, `api/app/db.py`, research route dependencies, and the V6 permission/status sections; implemented the selected shared-scope policy in `api/app/research_scope.py` and the two gate modules.
- Python AST parse and `git diff --check` passed. No tests, build, database access, or runtime requests were performed.
