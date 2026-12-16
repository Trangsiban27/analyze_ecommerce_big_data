# Quality profile cache freshness · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 5/5
- Contracts failed: 0
- Profile provenance: `LEGACY_UNVERIFIED`

The cache key now includes the configured report's nanosecond mtime/ctime, size, and inode. Replacing or rewriting a profile CSV at the same path produces a new key instead of serving the prior cached result for up to 24 hours.

This does not add source lineage or promote the report. The audit did not run the profile generator, API, Redis, test suite, build, database, or browser.

See [machine-readable checks](quality_profile_cache_audit.json).
