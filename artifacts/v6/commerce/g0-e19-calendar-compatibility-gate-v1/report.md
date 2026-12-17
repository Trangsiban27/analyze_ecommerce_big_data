# E19 source-calendar compatibility gate · source audit

**Status:** `PASS_SOURCE_GUARD_BLOCKS_UNVERIFIED_SOURCE`

## Change

- The G0 reference builder now requires identical source-calendar attestations in the G0 protocol and A_core feature contract.
- The attestation must state `VERIFIED`, `source_timezone=America/Sao_Paulo`, `purchase_month_timezone=America/Sao_Paulo`, and `timestamp_policy=PRESERVE_SOURCE_CALENDAR`.
- Its evidence file must be a basename inside the G0 artifact directory, be listed in `artifacts_sha256`, and match `evidence_sha256`.
- Spark validates and copies that compatibility metadata into the Commerce run manifest. The API rejects the E19 reference if the metadata is missing or invalid and exposes only the normalized verified fields.
- The E19 v3 protocol and V6 spec document the gate. Existing G0/G1/model/reference artifacts were not rewritten.

## Current checked-in source

The current G0 protocol has `source_lineage=null` and no `source_calendar_compatibility`; its feature contract says the timezone is unverified. It therefore cannot produce a v3 reference. This is expected: the code now blocks an unsupported calendar comparison. Source lineage approval is also still pending. E19 remains `NOT_EVALUABLE_YET`.

## Checks and limits

Static inspection confirms the builder → Spark → API checks and their shared calendar contract. Python AST parsing and `git diff --check` are used as source/syntax checks; no test suite, source CSV, batch, R process, API, database, browser, or Compose stack was run. This does not verify any source timezone or mark E19 eligible.

See [machine-readable audit](calendar_compatibility_gate_audit.json).
