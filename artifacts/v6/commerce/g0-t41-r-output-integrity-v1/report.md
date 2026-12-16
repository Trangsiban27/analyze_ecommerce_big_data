# T41 R output integrity gate

**Ngày:** 2026-12-16  
**Trạng thái:** Source contract updated; runtime `NOT_VERIFIED`.

## Thay đổi

- The R completion marker now binds the exact Spark run manifest and every allowlisted R output with SHA-256.
- R takes an exclusive per-run lock so concurrent R writers cannot mix output generations. The operating system releases the lock when its process exits.
- R parses one captured manifest byte sequence, checks its digest before processing and before publishing, and binds that same digest into the marker.
- R publishes the completion marker by renaming a completed temporary file, so API readers cannot observe a partially written marker.
- The API verifies all hashes, reads each output once, and parses the same verified bytes. Missing, duplicate, malformed, mismatched hash entries, duplicate CSV headers, or malformed row shapes suppress all R tables.
- The API also validates required CSV headers before setting `r_report_available`; a valid header-only output remains available with zero rows.
- Added the `digest` and `filelock` packages to the R setup script and documented installation in the Commerce batch instructions.
- Updated the existing API fixture to include valid manifest/output hashes.

## Verification and limits

- Python AST parsing and `git diff --check`: passed.
- No tests, build, R run, Spark batch, Mongo access, or artifact regeneration was performed.
- SHA-256 detects stale or changed outputs relative to the marker. It is an integrity check within the local artifact directory, not a signature against an actor able to rewrite both outputs and marker.
- Existing completion markers without hashes are rejected; rerun the R step on an E19 v3 batch to publish new verified tables.
