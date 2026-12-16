"""Re-run the Commerce T28 release-gate regressions and inspect the V6 bundle status."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "api"
ML = ROOT / "04_ml"
G0 = ROOT / "artifacts/v6/research/g0-development-probe"
G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
G1_BUNDLE = G1 / "xgb_bundle"
G1_PROTOCOL = G1 / "protocol_manifest.json"
OUTPUT = ROOT / "artifacts/v6/research/g0-t28-release-gate-v1"
sys.path.insert(0, str(API))
sys.path.insert(0, str(ML))
from app.ml.commerce_risk import REQUIRED_RELEASE_GATES  # noqa: E402
from v6_development_protocol import validate_source_lineage  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    g0_protocol_path = G0 / "protocol_manifest.json"
    g0_protocol = json.loads(g0_protocol_path.read_text(encoding="utf-8"))
    source_lineage = validate_source_lineage(g0_protocol.get("source_lineage"), "G0 protocol")
    command = [sys.executable, "-m", "pytest", "-q", "api/tests/test_commerce_risk.py"]
    test_run = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=True)
    test_output = (test_run.stdout + test_run.stderr).strip() + "\n"
    test_summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if test_summary is None:
        raise RuntimeError("Could not find the T28 pytest pass summary.")
    if tuple(REQUIRED_RELEASE_GATES) != ("T11", "T12", "T21", "T22"):
        raise RuntimeError("The release gate list no longer matches the V6 protocol.")

    metadata = json.loads((G1_BUNDLE / "metadata.json").read_text(encoding="utf-8"))
    protocol = json.loads(G1_PROTOCOL.read_text(encoding="utf-8"))
    g1_run_path = G1 / "development_run.json"
    g1_run = json.loads(g1_run_path.read_text(encoding="utf-8"))
    for role, value in (
        ("G1 protocol", protocol.get("source_lineage")),
        ("G1 run", g1_run.get("source_lineage")),
        ("G1 bundle metadata", metadata.get("source_lineage")),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise RuntimeError(f"{role} source lineage differs from G0.")
    if (protocol.get("ref_g0_protocol_sha256") != sha256(g0_protocol_path) or
            g1_run.get("artifact_sha256", {}).get("protocol_manifest.json") != sha256(G1_PROTOCOL)):
        raise RuntimeError("G1 protocol does not bind to the current G0 protocol.")
    for relative, expected in g1_run["artifact_sha256"].items():
        if sha256(G1 / relative) != expected:
            raise RuntimeError(f"G1 artifact hash mismatch: {relative}.")
    for relative, expected in g1_run["bundle"]["files_sha256"].items():
        if sha256(G1_BUNDLE / relative) != expected:
            raise RuntimeError(f"G1 bundle hash mismatch: {relative}.")
    bundle_files = g1_run["bundle"]["files_sha256"]
    bundle_digest = hashlib.sha256(
        json.dumps(bundle_files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if bundle_digest != g1_run["bundle"]["bundle_sha256"]:
        raise RuntimeError("G1 bundle digest does not match its file hash map.")
    if metadata.get("protocol_manifest_sha256") != sha256(G1_PROTOCOL):
        raise RuntimeError("G1 bundle metadata references a different protocol manifest.")
    if metadata.get("evidence") != "DEVELOPMENT_ONLY" or protocol.get("protocol_lock_status") != "draft":
        raise RuntimeError("The current G1 evidence/lock status changed; review T28 release claims.")
    release_manifest_present = (G1_BUNDLE / "release_manifest.json").is_file()
    if release_manifest_present:
        raise RuntimeError("A release manifest now exists in the G1 development bundle; audit it separately.")
    commerce_code = (API / "app/ml/commerce_risk.py").read_text(encoding="utf-8")
    if '"status": "EXPERIMENTAL"' not in commerce_code:
        raise RuntimeError("Checkout scoring no longer returns EXPERIMENTAL; inspect serving promotion behavior.")
    if "SERVING_PARITY_PASS" in commerce_code:
        raise RuntimeError("Commerce risk loader contains a serving-parity promotion state.")

    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    audit = {
        "audit_id": "v6-t28-release-gate-audit-v1",
        "status": "PARTIAL_V6",
        "source_lineage": source_lineage,
        "required_gates": list(REQUIRED_RELEASE_GATES),
        "focused_test_summary": test_summary,
        "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
        "synthetic_gate_behavior": "PASS",
        "current_g1_bundle": {
            "model_id": metadata["model_id"],
            "source_lineage": source_lineage,
            "evidence": metadata["evidence"],
            "protocol_lock_status": protocol["protocol_lock_status"],
            "test_independence_status": protocol["test_independence_status"],
            "test_metrics_computed": protocol["test_metrics_computed"],
            "release_manifest_present": release_manifest_present,
            "protocol_manifest_sha256": sha256(G1_PROTOCOL),
            "metadata_protocol_hash_matches": metadata.get("protocol_manifest_sha256") == sha256(G1_PROTOCOL),
        },
        "serving_promotion_state": "EXPERIMENTAL_ONLY",
        "evaluated_release_available": False,
        "limitations": [
            "The positive EVALUATED_V6 bundle is synthetic and only proves loader gate mechanics.",
            "No real EVALUATED_V6 bundle/release manifest with T11/T12/T21/T22 evidence exists in the current G1 artifact.",
            "T28 does not certify an independent test result; G1 remains development-only and test status is partially exposed.",
        ],
    }
    write_json(OUTPUT / "t28_audit.json", audit)
    report = f"""# T28 · Model release gate audit

**Result:** `PARTIAL_V6` — the fail-closed loader behavior is regression-tested, but there is no real evaluated bundle to release.

The Commerce loader requires the locked protocol manifest, release manifest, matching model/protocol/artifact hashes, and PASS evidence for {', '.join(REQUIRED_RELEASE_GATES)}. The evidence paths must stay inside the bundle directory. The focused API suite passed: {test_summary}. It exercises a valid synthetic `EVALUATED_V6` bundle and rejects eight tampered cases including unlocked protocol, missing/failed gate, path traversal, and hash mismatch.

The available G1 bundle is `{metadata['evidence']}` with protocol status `{protocol['protocol_lock_status']}`, `test_metrics_computed={str(protocol['test_metrics_computed']).lower()}`, test independence `{protocol['test_independence_status']}`, and no release manifest. Checkout scoring remains `{audit['serving_promotion_state']}`; the code does not promote `SERVING_PARITY_PASS`.

Therefore the technical release gate passes its synthetic regression, while T28 cannot pass for a real evaluated release until a locked, hash-complete bundle and gate logs exist. The historical test exposure remains documented and cannot be upgraded to independent validation by this artifact.

See [machine-readable audit](t28_audit.json), [captured API tests](test_output.txt), and [earlier gate design report](../g2-release-gate-v1/report.md).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    evidence = ["t28_audit.json", "test_output.txt", "report.md"]
    code_files = ["api/app/ml/commerce_risk.py", "api/tests/test_commerce_risk.py"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_lineage": source_lineage,
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {name: sha256(ROOT / name) for name in code_files},
        "g1_metadata_sha256": sha256(G1_BUNDLE / "metadata.json"),
        "g1_protocol_sha256": sha256(G1_PROTOCOL),
        "g1_run_sha256": sha256(g1_run_path),
        "g0_protocol_sha256": sha256(g0_protocol_path),
        "lineage_validator_sha256": sha256(ROOT / "04_ml/v6_development_protocol.py"),
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T28 {audit['status']}: synthetic gate {test_summary}; G1 remains DEVELOPMENT_ONLY/draft → {OUTPUT}")


if __name__ == "__main__":
    main()
