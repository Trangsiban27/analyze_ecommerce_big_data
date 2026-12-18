# Chapter 2 · Active R1 generation audit

**Status:** `PASS_CURRENT_GENERATION`. This audit reads the active registry, manifest, clean collection counts, and indexes; it writes no MongoDB data.

| Check | Result |
|---|---|
| `active_registry_and_manifest_approved_and_unlocked` | PASS |
| `source_manifest_contract_valid` | PASS |
| `active_repair_code_matches_workspace_and_audit` | PASS |
| `active_clean_counts_match_registry` | PASS |
| `active_clean_counts_match_full_snapshot_transform` | PASS |
| `active_source_and_repair_lineage_match_transform` | PASS |
| `required_clean_indexes_present` | PASS |
| `full_snapshot_transform_audit_passes` | PASS |

- Active repair run: `08901c8f5be346f9825c966a4f36670d`
- Active repair code SHA-256: `a3ec2bc6da404b6b40fd16aba315ec948a4876e8316193621feda3ca9ea92b52`
- Workspace repair code SHA-256: `a3ec2bc6da404b6b40fd16aba315ec948a4876e8316193621feda3ca9ea92b52`
- Active clean counts: `{"clean_geo_city": 6343, "clean_geo_zip": 19011, "clean_orders": 99441, "clean_products": 32951, "clean_sellers": 3095, "repair_log": 16}`
- Full-snapshot R1 transform counts: `{"clean_geo_city": 6343, "clean_geo_zip": 19011, "clean_orders": 99441, "clean_products": 32951, "clean_sellers": 3095, "repair_log": 16}`
- Raw source lineage digest: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Transform audit: [g0-ch2-r1-transform-audit-20261218-v6/report.md](../g0-ch2-r1-transform-audit-20261218-v6/report.md)

The audit does not write, replace, or approve collections. It verifies that the separately published and Admin-approved active generation matches the current deterministic full-snapshot transform, source lineage, code hash, counts, and required indexes.
