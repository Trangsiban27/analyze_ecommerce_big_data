# V6 canonical labels and split membership publication

**Status:** `PUBLISHED_COMPLETE`

The publication uses append-only, data-versioned Mongo collections. The writer has `find`, `insert`, `createCollection`, `createIndex`, and `listIndexes` only on the three V6 output collections; no update/delete permission is required. The `v6_quality_reports` COMPLETE document is inserted last and serves as the publication marker.

- Snapshot ID: `f35607e5ab324790989cc982bf8697b0:1:08901c8f5be346f9825c966a4f36670d:08c62034c406`
- Source run / data version: `f35607e5ab324790989cc982bf8697b0` / `1`
- H: `60` days
- Protocol SHA-256: `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`
- Canonical label documents: 99,441
- Split membership documents: 125,285
- Excluded invalid-purchase source orders: 0
- Excluded orders after primary observation cutoff: 20
- Timestamp policy: source timestamps remain naive; cohort timezone metadata is `America/Sao_Paulo`; source-owner attestation remains `BLOCKED_REFERENCE`.
