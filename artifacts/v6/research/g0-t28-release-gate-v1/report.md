# T28 · Model release gate audit

**Result:** `PARTIAL_V6` — the fail-closed loader behavior is regression-tested, but there is no real evaluated bundle to release.

The Commerce loader requires the locked protocol manifest, release manifest, matching model/protocol/artifact hashes, and PASS evidence for T11, T12, T21, T22. The evidence paths must stay inside the bundle directory. The focused API suite passed: 11 passed, 1 warning in 1.96s. It exercises a valid synthetic `EVALUATED_V6` bundle and rejects eight tampered cases including unlocked protocol, missing/failed gate, path traversal, and hash mismatch.

The available G1 bundle is `DEVELOPMENT_ONLY` with protocol status `draft`, `test_metrics_computed=false`, test independence `partially_exposed`, and no release manifest. Checkout scoring remains `EXPERIMENTAL_ONLY`; the code does not promote `SERVING_PARITY_PASS`.

Therefore the technical release gate passes its synthetic regression, while T28 cannot pass for a real evaluated release until a locked, hash-complete bundle and gate logs exist. The historical test exposure remains documented and cannot be upgraded to independent validation by this artifact.

See [machine-readable audit](t28_audit.json), [captured API tests](test_output.txt), and [earlier gate design report](../g2-release-gate-v1/report.md).
