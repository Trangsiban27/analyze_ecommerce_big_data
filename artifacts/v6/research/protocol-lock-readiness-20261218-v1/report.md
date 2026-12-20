# V6 protocol lock readiness — evidence review only

**Status:** `READY_FOR_OWNER_REVIEW_NOT_LOCKED`. Protocol remains `draft`; this audit does not approve or lock it.

## Values already supported by the current G0/G1/E1 artifacts

The earlier T26 candidate recorded 12 missing fields. Eight of those fields now have explicit values in the current artifacts and can be copied into a review packet without inventing a value:

| Field | Evidence-backed candidate | Source |
|---|---|---|
| `calibration_policy` | `Platt on val_calibrate; identity on constant scores or degenerate fit` | E1 evaluation protocol |
| `decision_threshold_rule` | `Score of the order at the 5% boundary on val_calibrate` | E1 evaluation protocol |
| `feature_contract_hash` | `657d9a6b81bd5bffa3edef0912fecd53183c44d3ae63d82e9cc3b900cf428e02` | G0 manifest and file hash match |
| `hyperparameter_budget` | G1 candidate grid; see `acceptance.json` | G1 development protocol |
| `seed` | `42` | G1; E1 bootstrap seed agrees |
| `selection_metric` | `AP_low on val_tune; first configuration wins exact ties` | G1 development protocol |
| `split_manifest_hash` | `bd5bbb8150c13337494707055545ab646c65be8ff772a8f3783152f73fe79c4f` | G0 manifest and file hash match |
| `topK_primary` | `0.05` | G0; E1 reports 5% among locked K values |

G0, G1, and E1 use the same approved source lineage; G1/E1 bind to the same G0 protocol hash. The proposed observation cutoff in G1 equals the E1 primary scenario.

## Items that still need an owner decision or sign-off

1. **Cutoff:** `2018-09-02T23:59:59` is supported by the timestamp-coverage proxy, not by a verified snapshot-completion record. It can only be described as a retrospective proxy.
2. **Timezone:** current evidence uses `preserve_source_calendar_naive`. Source timezone is unverified. The separate `America/Sao_Paulo` decision for E19 month grouping does not authenticate raw event timestamps.
3. **Approval:** `approved_by` and `approved_at` must be supplied by the study owner through a real decision. They must not be filled from an inferred account or generated timestamp.

## Research status that must remain explicit

- `test_independence_status=partially_exposed`; test metrics already exist. A current sign-off would be retrospective documentation, not a preregistration and not an independent holdout result.
- `protocol_lock_status=draft` remains until an owner reviews the cutoff/time assumptions and signs the packet. This audit did not read test labels or metrics.
- T41 remains `BLOCKED_REFERENCE`; E19 remains `NOT_EVALUABLE_YET`.

**Evidence:** G0/G1/E1 protocol manifests and T26 blocker packet are hash-pinned in [manifest](manifest.json); machine-readable field mapping is in [acceptance](acceptance.json).
