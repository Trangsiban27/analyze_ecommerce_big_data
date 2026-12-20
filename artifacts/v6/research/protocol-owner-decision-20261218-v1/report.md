# V6 retrospective protocol owner decision

**Status:** `OWNER_APPROVED_RETROSPECTIVE_ONLY`

**Approved at:** 18/12/2026 22:42:43 ICT
**Approved by:** Project owner (explicit approval via conversation)

## Decisions

- Accept `2018-09-02T23:59:59` only as a retrospective coverage cutoff proxy. It does not identify the source snapshot completion time.
- Use `preserve_source_calendar_naive` as the retrospective timestamp processing assumption. This preserves the CSV calendar values without timezone conversion; it does not attest the source timezone.
- Record this owner approval at the timestamp above for retrospective reporting.

## Status retained

The formal protocol remains `draft`; test exposure remains `partially_exposed`. Results remain retrospective, with no claim of preregistration, independent validation, source-timezone attestation, or online quality. E19 remains `NOT_EVALUABLE_YET`, and T41 remains `BLOCKED_REFERENCE`.

Machine-readable decision: [decision.json](decision.json).
