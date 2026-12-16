# Quality profile provenance · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 10/10
- Contracts failed: 0
- Profile provenance: `LEGACY_UNVERIFIED`

`GET /quality/profile` reads the configured profiling CSV without a source manifest or current registry lineage. The API response now names this limitation, the Pydantic and TypeScript contracts carry the fixed status, and the Quality page explains that `research.read` access does not make the artifact V6 evidence.

This audit covers source contracts only. No test, build, API, MongoDB, or browser was run; a profile report with approved Olist lineage remains unavailable.

See [machine-readable checks](quality_profile_provenance_audit.json).
