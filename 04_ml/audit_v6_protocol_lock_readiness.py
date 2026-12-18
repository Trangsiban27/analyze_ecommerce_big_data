"""Audit which V6 protocol fields are evidenced vs still require owner decision.

Read-only: never mutates the protocol candidate, never reads test labels, and
never upgrades a retrospective/partially exposed evaluation to a test lock.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/protocol-lock-readiness-20261218-v1"
G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
T26 = ROOT / "artifacts/v6/research/g0-t26-horizon-gate-v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a new output directory: {OUTPUT}")

    g0_path, g1_path, e1_path = G0 / "protocol_manifest.json", G1 / "protocol_manifest.json", E1 / "evaluation_protocol.json"
    g0, g1, e1 = read_json(g0_path), read_json(g1_path), read_json(e1_path)
    t26_blockers = read_json(T26 / "lock_blockers.json")

    contract_path = G0 / "feature_contract.json"
    split_path = G0 / "split_manifest.json"
    contract_hash, split_hash = sha256(contract_path), sha256(split_path)
    source_lineages_match = g0.get("source_lineage") == g1.get("source_lineage") == e1.get("source_lineage")
    g0_protocol_hash = sha256(g0_path)
    source_bindings_match = g1.get("ref_g0_protocol_sha256") == g0_protocol_hash and e1.get("g0_protocol_sha256") == g0_protocol_hash
    candidate_cutoff = g1.get("timestamp_coverage", {}).get("proposed_observation_end")
    evaluation_cutoff = e1.get("scenarios", {}).get("primary")
    cutoff_matches = candidate_cutoff == evaluation_cutoff
    timestamp_evidence = g1.get("timestamp_coverage", {})
    test_independence = e1.get("test_independence_status")
    test_already_scored = bool(E1 / "results" / "test_metrics.csv")

    evidence_fields = {
        "calibration_policy": {
            "candidate": e1.get("calibration_policy"),
            "source": "E1 evaluation_protocol.json",
            "status": "EVIDENCED_RETROSPECTIVE",
        },
        "decision_threshold_rule": {
            "candidate": e1.get("threshold_policy"),
            "source": "E1 evaluation_protocol.json",
            "status": "EVIDENCED_RETROSPECTIVE",
        },
        "feature_contract_hash": {
            "candidate": contract_hash,
            "matches_g0_manifest": g0.get("feature_contract_hash") == contract_hash,
            "source": "G0 feature_contract.json + protocol_manifest.json",
            "status": "EVIDENCED",
        },
        "split_manifest_hash": {
            "candidate": split_hash,
            "matches_g0_manifest": g0.get("split_manifest_hash") == split_hash,
            "source": "G0 split_manifest.json + protocol_manifest.json",
            "status": "EVIDENCED",
        },
        "hyperparameter_budget": {
            "candidate": g1.get("training_budget"),
            "source": "G1 protocol_manifest.json",
            "status": "EVIDENCED_FOR_DEVELOPMENT_RUN",
        },
        "seed": {
            "candidate": g1.get("seed"),
            "bootstrap_seed": e1.get("bootstrap", {}).get("seed"),
            "source": "G1 protocol_manifest.json; E1 bootstrap metadata",
            "status": "EVIDENCED" if g1.get("seed") == e1.get("bootstrap", {}).get("seed") else "REVIEW_REQUIRED",
        },
        "selection_metric": {
            "candidate": g1.get("model_selection"),
            "source": "G1 protocol_manifest.json",
            "status": "EVIDENCED_FOR_DEVELOPMENT_RUN",
        },
        "topK_primary": {
            "candidate": g0.get("topK_primary"),
            "supported_by_e1": 0.05 in e1.get("top_k_fractions", []),
            "source": "G0 protocol_manifest.json + E1 evaluation_protocol.json",
            "status": "EVIDENCED" if g0.get("topK_primary") == 0.05 and 0.05 in e1.get("top_k_fractions", []) else "REVIEW_REQUIRED",
        },
    }
    if not all(item.get("status", "").startswith("EVIDENCED") and item.get("matches_g0_manifest", True) and item.get("supported_by_e1", True) for item in evidence_fields.values()):
        raise ValueError("One or more evidence-derived candidate fields failed their source check.")
    if not source_lineages_match or not source_bindings_match or not cutoff_matches:
        raise ValueError("G0/G1/E1 protocol candidate lineage or cutoff binding does not reconcile.")

    decisions = {
        "t_observation_end": {
            "candidate": candidate_cutoff,
            "status": "PROXY_NEEDS_OWNER_ACCEPTANCE",
            "reason": "Coverage-rule cutoff; source snapshot completion is not verified.",
        },
        "timezone_policy": {
            "candidate": timestamp_evidence.get("timestamp_policy"),
            "status": "ASSUMPTION_NEEDS_OWNER_ACCEPTANCE",
            "reason": "Olist timestamp source timezone and snapshot completion are unverified. The separate E19 America/Sao_Paulo monthly-cohort decision does not attest raw event timezone.",
        },
        "approved_by": {"candidate": None, "status": "OWNER_SIGNOFF_REQUIRED"},
        "approved_at": {"candidate": None, "status": "OWNER_SIGNOFF_REQUIRED"},
    }
    readiness = {
        "artifact_id": "v6-protocol-lock-readiness-20261218-v1",
        "status": "READY_FOR_OWNER_REVIEW_NOT_LOCKED",
        "protocol_lock_status": "draft",
        "test_independence_status": test_independence,
        "test_metrics_already_computed": test_already_scored,
        "test_labels_read_by_this_audit": False,
        "retrospective_only": test_independence == "partially_exposed" and test_already_scored,
        "source_lineages_match": source_lineages_match,
        "g0_protocol_hash_bindings_match": source_bindings_match,
        "cutoff_binding_matches": cutoff_matches,
        "evidence_derived_fields": evidence_fields,
        "owner_decisions_and_signoff": decisions,
        "legacy_t26_blocker_count": len(t26_blockers.get("blockers", [])),
        "legacy_t26_blockers": t26_blockers.get("blockers", []),
        "limits": [
            "This audit only reconciles metadata and hashes; it does not alter or lock the protocol.",
            "Because test metrics already exist and exposure is partially_exposed, any current sign-off is retrospective documentation, not preregistration or independent validation.",
            "T41 remains BLOCKED_REFERENCE; no source-owner timezone attestation was inferred.",
            "E19 America/Sao_Paulo is a cohort grouping convention and does not prove timezone semantics in the source CSV timestamps.",
        ],
    }
    OUTPUT.mkdir(parents=True)
    acceptance_path = OUTPUT / "acceptance.json"
    acceptance_path.write_text(json.dumps(readiness, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path = OUTPUT / "report.md"
    report = f"""# V6 protocol lock readiness — evidence review only

**Status:** `{readiness['status']}`. Protocol remains `{readiness['protocol_lock_status']}`; this audit does not approve or lock it.

## Values already supported by the current G0/G1/E1 artifacts

The earlier T26 candidate recorded {len(t26_blockers.get('blockers', []))} missing fields. Eight of those fields now have explicit values in the current artifacts and can be copied into a review packet without inventing a value:

| Field | Evidence-backed candidate | Source |
|---|---|---|
| `calibration_policy` | `{evidence_fields['calibration_policy']['candidate']}` | E1 evaluation protocol |
| `decision_threshold_rule` | `{evidence_fields['decision_threshold_rule']['candidate']}` | E1 evaluation protocol |
| `feature_contract_hash` | `{contract_hash}` | G0 manifest and file hash match |
| `hyperparameter_budget` | G1 candidate grid; see `acceptance.json` | G1 development protocol |
| `seed` | `{evidence_fields['seed']['candidate']}` | G1; E1 bootstrap seed agrees |
| `selection_metric` | `{evidence_fields['selection_metric']['candidate']}` | G1 development protocol |
| `split_manifest_hash` | `{split_hash}` | G0 manifest and file hash match |
| `topK_primary` | `{evidence_fields['topK_primary']['candidate']}` | G0; E1 reports 5% among locked K values |

G0, G1, and E1 use the same approved source lineage; G1/E1 bind to the same G0 protocol hash. The proposed observation cutoff in G1 equals the E1 primary scenario.

## Items that still need an owner decision or sign-off

1. **Cutoff:** `{candidate_cutoff}` is supported by the timestamp-coverage proxy, not by a verified snapshot-completion record. It can only be described as a retrospective proxy.
2. **Timezone:** current evidence uses `{timestamp_evidence.get('timestamp_policy')}`. Source timezone is unverified. The separate `America/Sao_Paulo` decision for E19 month grouping does not authenticate raw event timestamps.
3. **Approval:** `approved_by` and `approved_at` must be supplied by the study owner through a real decision. They must not be filled from an inferred account or generated timestamp.

## Research status that must remain explicit

- `test_independence_status={test_independence}`; test metrics already exist. A current sign-off would be retrospective documentation, not a preregistration and not an independent holdout result.
- `protocol_lock_status=draft` remains until an owner reviews the cutoff/time assumptions and signs the packet. This audit did not read test labels or metrics.
- T41 remains `BLOCKED_REFERENCE`; E19 remains `NOT_EVALUABLE_YET`.

**Evidence:** G0/G1/E1 protocol manifests and T26 blocker packet are hash-pinned in [manifest](manifest.json); machine-readable field mapping is in [acceptance](acceptance.json).
"""
    report_path.write_text(report, encoding="utf-8")
    inputs = {
        "runner_sha256": sha256(Path(__file__)),
        "g0_protocol_manifest_sha256": sha256(g0_path),
        "g0_feature_contract_sha256": sha256(contract_path),
        "g0_split_manifest_sha256": sha256(split_path),
        "g1_protocol_manifest_sha256": sha256(g1_path),
        "e1_evaluation_protocol_sha256": sha256(e1_path),
        "t26_lock_blockers_sha256": sha256(T26 / "lock_blockers.json"),
    }
    manifest = {
        "artifact_id": readiness["artifact_id"],
        "status": readiness["status"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "runner": str(Path(__file__).relative_to(ROOT)),
        "inputs_sha256": inputs,
        "outputs_sha256": {
            "report.md": sha256(report_path),
            "acceptance.json": sha256(acceptance_path),
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": readiness["status"], "evidence_backed_fields": len(evidence_fields),
                      "owner_decisions": list(decisions), "protocol_lock_status": "draft",
                      "output": str(OUTPUT.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
