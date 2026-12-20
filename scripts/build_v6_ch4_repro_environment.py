"""Capture the local Python/R environment for reproducing Chapter 4."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
OUTPUT = ROOT / "artifacts/v6/research/ch4-r-repro-environment-20261219-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite environment record: {OUTPUT}")
    source_manifest_path = SOURCE / "manifest.json"
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    for relative, expected in source_manifest["source_code_sha256"].items():
        source_path = ROOT / relative
        if not source_path.is_file() or sha256(source_path) != expected:
            raise RuntimeError(f"Current source code differs from the Chapter 4 reference bundle: {relative}")

    packages = subprocess.run(
        [sys.executable, "-m", "pip", "freeze"], cwd=ROOT, check=True, text=True, capture_output=True,
    ).stdout
    r_session = subprocess.run(
        ["Rscript", "--vanilla", "-e", "cat(paste(capture.output(sessionInfo()), collapse='\\n'))"],
        cwd=ROOT, check=True, text=True, capture_output=True,
    ).stdout.rstrip() + "\n"
    r_version_result = subprocess.run(
        ["Rscript", "--version"], cwd=ROOT, check=True, text=True, capture_output=True,
    )
    r_version = (r_version_result.stdout or r_version_result.stderr).strip() or "R version unavailable"

    OUTPUT.mkdir(parents=True)
    python_path = OUTPUT / "python-packages.txt"
    python_path.write_text(packages, encoding="utf-8")
    r_path = OUTPUT / "sessionInfo.txt"
    r_path.write_text(r_session, encoding="utf-8")
    environment = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "python_executable": ".venv/bin/python",
        "r_version": r_version,
        "r_session_info_sha256": sha256(r_path),
        "source_artifact_id": "v6-ch4-current-lineage-v2",
        "source_run_id": source_manifest["source_lineage"]["source_run_id"],
        "source_data_version": source_manifest["source_lineage"]["source_data_version"],
        "source_manifest_sha256": source_manifest["source_lineage"]["source_manifest_sha256"],
        "evaluation_protocol_sha256": source_manifest["evaluation_protocol_sha256"],
        "formal_protocol_lock_status": source_manifest["formal_protocol_lock_status"],
        "test_independence_status": source_manifest["test_independence_status"],
        "requirements_sha256": sha256(ROOT / "requirements.txt"),
        "reference_bundle_manifest_sha256": sha256(source_manifest_path),
        "python_packages_sha256": sha256(python_path),
        "seed": 42,
        "r_invocation": "Rscript --vanilla",
    }
    environment_path = OUTPUT / "environment.json"
    write_json(environment_path, environment)
    manifest = {
        "artifact_id": "v6-ch4-repro-environment-v1",
        "status": "CAPTURED_AND_SOURCE_HASH_VERIFIED",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_code_sha256": source_manifest["source_code_sha256"],
        "files_sha256": {
            "python-packages.txt": sha256(python_path),
            "sessionInfo.txt": sha256(r_path),
            "environment.json": sha256(environment_path),
        },
    }
    write_json(OUTPUT / "manifest.json", manifest)
    print(json.dumps({"status": manifest["status"], "output": str(OUTPUT.relative_to(ROOT)), "python_packages": len(packages.splitlines()), "r_version": r_version}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
