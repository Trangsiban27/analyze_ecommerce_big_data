"""Reconcile historical V6 per-file code hashes with a repository commit."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/protocol-code-commit-reconstruction-v1"
CANDIDATE_COMMIT = "f3aef1d239cc66bfc525d0e3d4a56a79091aa762"
MANIFESTS = (
    (
        "E1 retrospective evaluation",
        "artifacts/v6/research/e1-retrospective-h60-v1/evaluation_protocol.json",
        "evaluation_code_sha256",
    ),
    (
        "G1 H=60 development",
        "artifacts/v6/research/g1-development-h60-v1/protocol_manifest.json",
        "code_sha256",
    ),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str) -> bytes:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, check=True
    )
    return result.stdout


def main() -> int:
    commit_info = git(
        "show", "-s", "--format=%H%x00%aI%x00%s", CANDIDATE_COMMIT
    ).decode("utf-8").split("\x00")
    commit_sha, commit_date, commit_subject = [part.strip() for part in commit_info]
    generated_at = datetime.now(timezone.utc)

    evaluations: list[dict[str, object]] = []
    for label, relative_manifest, hash_key in MANIFESTS:
        manifest_path = ROOT / relative_manifest
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        expected_hashes = manifest.get(hash_key)
        if not isinstance(expected_hashes, dict) or not expected_hashes:
            raise ValueError(f"Missing hash map {hash_key!r} in {relative_manifest}")

        files = []
        for relative_file, expected_sha in sorted(expected_hashes.items()):
            candidate = git("show", f"{CANDIDATE_COMMIT}:{relative_file}")
            actual_sha = sha256(candidate)
            files.append(
                {
                    "path": relative_file,
                    "expected_sha256": expected_sha,
                    "candidate_commit_sha256": actual_sha,
                    "matches": actual_sha == expected_sha,
                }
            )

        evaluations.append(
            {
                "label": label,
                "manifest": relative_manifest,
                "manifest_sha256": sha256(manifest_bytes),
                "hash_field": hash_key,
                "files_checked": len(files),
                "files_matching": sum(bool(item["matches"]) for item in files),
                "files": files,
            }
        )

    all_match = all(
        item["files_checked"] == item["files_matching"] for item in evaluations
    )
    acceptance = {
        "artifact_id": "v6-protocol-code-commit-reconstruction-v1",
        "status": (
            "CONTENT_HASH_MATCH_RECONSTRUCTED_NOT_CAPTURED"
            if all_match
            else "CONTENT_HASH_MISMATCH"
        ),
        "candidate_commit": commit_sha,
        "candidate_commit_date": commit_date,
        "candidate_commit_subject": commit_subject,
        "audit_generated_at_utc": generated_at.isoformat(),
        "audit_generated_at_ict": generated_at.astimezone(
            ZoneInfo("Asia/Ho_Chi_Minh")
        ).isoformat(),
        "evaluations": evaluations,
        "interpretation": (
            "All named code files match the candidate commit by SHA-256. "
            "The historical G1/E1 manifests did not record a git commit ID, "
            "so this reconstructs a content-identical source commit; it does "
            "not prove the exact worktree commit or execution timestamp."
        ),
        "does_not_change": {
            "protocol_lock_status": "draft",
            "test_independence_status": "partially_exposed",
            "independent_validation_claim": False,
        },
    }

    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "acceptance.json").write_text(
        json.dumps(acceptance, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    result_lines = []
    for evaluation in evaluations:
        result_lines.append(
            f"- {evaluation['label']}: "
            f"{evaluation['files_matching']}/{evaluation['files_checked']} code-file hashes match."
        )
    report = "\n".join(
        [
            "# V6 historical code commit content-match audit",
            "",
            f"**Status:** `{acceptance['status']}`",
            "",
            f"Candidate commit: `{commit_sha}` ({commit_date}; {commit_subject}).",
            "",
            "## Results",
            "",
            *result_lines,
            "",
            "## Interpretation and limits",
            "",
            acceptance["interpretation"],
            "",
            "This report does not turn the historical retrospective analysis into a preregistration or independent test. The protocol remains `draft`; test exposure remains `partially_exposed`.",
            "",
            "Input manifest hashes and per-file comparisons are recorded in [acceptance.json](acceptance.json).",
            "",
        ]
    )
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")
    print(
        f"{acceptance['status']}: "
        + ", ".join(
            f"{item['files_matching']}/{item['files_checked']}"
            for item in evaluations
        )
    )
    return 0 if all_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
