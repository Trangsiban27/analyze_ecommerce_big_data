# Research namespace and data-view RBAC gap

**Date:** 2026-12-16  
**Status:** Source review only; no policy or authorization code changed.

## Current behavior

- `research_principal` resolves the Commerce session and `require_permission` grants `research.read` / `research.run` from the `RESEARCHER` role. An Admin gains those permissions only when the identity also carries `RESEARCHER`.
- Research reads resolve one global Olist registry pointer and fail closed unless its source manifest is approved, ready, and unlocked. A caller may select from the fixed Olist view set (`auto`, `orders`, `clean_orders`, `repaired`, `orders_view`); each selected view is checked against that global registry and its lineage.
- Neither the identity claims nor the source resolver bind the requesting account to an individual namespace, protocol, or subset of those views. All accounts with `RESEARCHER` share the same active approved Olist view set.

## Boundary and decision

The current single-source deployment has one global approved Olist context, so role plus global registry approval does prevent access to unapproved source generations. It does not provide per-account data-view isolation if additional namespaces, research protocols, or purpose-specific views are introduced. The V6 permission table describes scoped access, while the source currently implements shared Olist scope.

Two compatible policies are available:

1. **One shared Olist research scope:** explicitly define the approved Olist registry and fixed view set as the only research namespace; every `RESEARCHER` receives that same scope. This matches the current single-project deployment and needs no account-grant workflow.
2. **Per-account view grants:** store namespace/view/protocol grants per Researcher, manage them through an audited Admin flow, and filter every API query and cache key using the resolved grants. This supports future multi-project access but changes the identity and authorization model.

Recommendation: choose option 1 for the current Olist-only MVP and block newly introduced namespaces/views unless they are explicitly added to the policy. Adopt option 2 only when separate datasets, projects, or researcher groups are in scope.

## Verification

- Read `api/app/authz.py`, `api/app/db.py`, research route dependencies, and the V6 permission/status sections.
- No tests, build, database access, or runtime requests were performed.
