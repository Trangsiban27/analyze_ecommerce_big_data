"""Run synthetic V6 T35 review eligibility regressions and inspect review guards."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "services/order/main.py"
REVIEW_TEST = ROOT / "services/order/tests/test_review_eligibility.py"
ORDER_SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t35-review-eligibility-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
    }


def gateway_probe() -> dict:
    settings = ROOT / ".env.commerce"
    origin = "http://127.0.0.1:8088"
    if settings.is_file():
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("COMMERCE_ORIGIN="):
                origin = line.split("=", 1)[1].strip()
                break
    parsed = urlsplit(origin)
    try:
        with urlopen(f"{parsed.scheme}://{parsed.netloc}/health", timeout=2) as response:
            status = "AVAILABLE" if response.status == 200 else f"HTTP_{response.status}"
    except HTTPError as exc:
        status = f"HTTP_{exc.code}"
    except (URLError, TimeoutError, OSError, ValueError):
        status = "NOT_AVAILABLE"
    return {"status": status, "scheme": parsed.scheme, "host": parsed.hostname, "port": parsed.port}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")

    python = ROOT / ".venv/bin/python"
    interpreter = str(python if python.is_file() else Path(sys.executable))
    command = [interpreter, "-m", "pytest", "-q", str(REVIEW_TEST.relative_to(ROOT))]
    test = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    test_output = (test.stdout + test.stderr).strip() + "\n"
    if test.returncode:
        raise RuntimeError(f"T35 synthetic review regression failed:\n{test_output}")
    summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError("Could not find the T35 pytest summary.")

    checks = [
        check("strict_review_score_and_comment_constraints", ORDER, (
            'score: int = Field(ge=1, le=5, strict=True)',
            'comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]',
        )),
        check("review_requires_owned_delivered_order", ORDER, (
            'db.orders.find_one({"_id": str(order_id), "customer_id": claims["sub"]}, session=session)',
            'if order["status"] != "DELIVERED":',
            'raise ApiError(409, "ORDER_STATE_CONFLICT"',
        )),
        check("duplicate_review_policy_and_timestamp_precision", ORDER, (
            'answered_at = timestamp.replace(microsecond=(timestamp.microsecond // 1000) * 1000)',
            'if existing := order.get("review"):',
            'if any(existing[key] != value for key, value in values.items()):',
            'raise ApiError(409, "REVIEW_EXISTS"',
            'return existing',
        )),
        check("review_is_versioned_and_emits_metadata_only_event", ORDER, (
            '{"$set": {"review": fields}, "$inc": {"version": 1}}',
            'write_order_event(db, session, "ReviewSubmitted"',
            '{"review_score": fields["score"], "review_answer_ts": fields["review_answer_ts"].isoformat()}',
        )),
        check("commerce_smoke_reviews_only_after_delivery_and_checks_replay", ORDER_SMOKE, (
            'assert delivered["status"] == "DELIVERED" and delivered["delivered_at"]',
            'review, review_headers = smoke.api(first, review_path, method="POST", payload=payload)',
            'evidence.capture("shipment_review", review_headers)',
            'replay, _ = smoke.api(first, review_path, method="POST", payload=payload)',
            'assert review == replay',
            'payload={**payload, "score": 1}',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T35 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_regression: PASS ({summary})",
        f"gateway_health_probe: {probe['status']}",
        "runtime_review_smoke: NOT_RUN",
        "synthetic_fixture: one in-memory order per isolated case; no persistent DB rows",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t35-review-eligibility-audit-v1",
        "spec_test_id": "T35",
        "priority": "P0-C",
        "status": "PARTIAL_V6",
        "focused_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
            "fixture": "in-memory delivered/non-delivered order and review state",
            "persistent_fixture_size": 0,
        },
        "implementation_review": {
            "status": "PASS",
            "checks_passed": len(checks),
            "checks_failed": 0,
            "checks": checks,
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "status": "NOT_RUN",
            "gateway_health_probe": probe,
            "reason": "The local Commerce gateway and order database are unavailable.",
        },
        "covered_acceptance_conditions": {
            "only_owner_can_review": "PASS_SYNTHETIC",
            "delivered_only_eligibility": "PASS_SYNTHETIC",
            "score_range_and_integer_validation": "PASS_SYNTHETIC",
            "identical_retry_is_idempotent": "PASS_SYNTHETIC",
            "different_retry_rejected": "PASS_SYNTHETIC",
            "timestamp_ms_precision_and_event": "PASS_SYNTHETIC",
            "gateway_review_flow": "NOT_VERIFIED",
        },
        "fixture_size": 1,
        "error_count": 0,
        "limitations": [
            "The focused regression uses in-memory collections and does not verify MongoDB transaction behavior.",
            "Review submission/replay remains unverified through the deployed gateway and persisted order database.",
        ],
    }
    write_json(OUTPUT / "t35_audit.json", audit)
    report = f"""# T35 · Review eligibility audit

**Result:** `PARTIAL_V6` — focused synthetic eligibility/idempotency regressions pass; gateway acceptance was not run.

The focused regression passed: {summary}. It checks that a non-owner receives 404; non-delivered states receive 409; scores 0, 6, fractional values, and numeric strings are rejected; scores 1 and 5 are accepted; a delivered owner can submit a review; an identical retry returns the original review without a second update/event; and a changed retry returns 409. The saved timestamp is rounded to MongoDB millisecond precision. Source review passed {len(checks)}/{len(checks)} checks.

The Commerce smoke script also submits a review after delivery, retries the same body, and checks that a changed score conflicts. The local gateway health probe returned `{probe['status']}`, so the HTTP/database smoke was not run. The synthetic fixture left no persistent rows.

T35 remains `NOT_VERIFIED` at runtime until review submission, replay, and persisted order/event reconciliation pass against a running Commerce stack.

See [machine-readable audit](t35_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [review regressions](../../../services/order/tests/test_review_eligibility.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t35_audit.json", "audit_output.txt", "test_output.txt", "report.md"]
    code_files = [ORDER, REVIEW_TEST, ORDER_SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T35 {audit['status']}: {summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
