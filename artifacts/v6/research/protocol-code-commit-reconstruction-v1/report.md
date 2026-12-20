# V6 historical code commit content-match audit

**Status:** `CONTENT_HASH_MATCH_RECONSTRUCTED_NOT_CAPTURED`

Candidate commit: `f3aef1d239cc66bfc525d0e3d4a56a79091aa762` (2026-12-15T08:26:05+07:00; feat: implement V6 research and commerce platform).

## Results

- E1 retrospective evaluation: 12/12 code-file hashes match.
- G1 H=60 development: 4/4 code-file hashes match.

## Interpretation and limits

All named code files match the candidate commit by SHA-256. The historical G1/E1 manifests did not record a git commit ID, so this reconstructs a content-identical source commit; it does not prove the exact worktree commit or execution timestamp.

This report does not turn the historical retrospective analysis into a preregistration or independent test. The protocol remains `draft`; test exposure remains `partially_exposed`.

Input manifest hashes and per-file comparisons are recorded in [acceptance.json](acceptance.json).
