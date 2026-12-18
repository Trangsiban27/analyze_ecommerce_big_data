# Chapter 2 · Active R1 generation audit

**Status:** `PROMOTION_PENDING`. This audit reads the active registry and source manifest; it writes no MongoDB data.

| Check | Result |
|---|---|
| Active registry and manifest approved, unlocked | PASS |
| Active R1 code hash matches workspace implementation | MISMATCH |
| Active clean order count matches full-snapshot R1 transform | MISMATCH |

- Active repair run: `e7fb235783874f9baaf44c5084c18d6e`
- Active repair code SHA-256: `4b10610306493927db08964de238bce00fe4dc9d79811c3eb3f922bdea16671a`
- Workspace repair code SHA-256: `97d04e455032c4e6b7adfb17335df0f8c14f67d5c176d74307232fdb64cd2672`
- Active `clean_orders`: 99,433
- Current full-snapshot R1 transform `clean_orders`: 99,441
- Raw source lineage digest: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`

The new implementation keeps the full 99,441 source orders; the approved active collection has 99,433. The current R1 transform is therefore **not active**. Promoting it changes the research source generation and requires a separately reviewed publication path; this read-only comparison does not write, replace, or approve any collection.
