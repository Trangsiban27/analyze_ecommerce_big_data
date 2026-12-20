"""Read-only audit of the scoped Olist feature/precompute Mongo principals."""

from __future__ import annotations

from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from configure_olist_mongo import (  # noqa: E402
    DATABASE,
    ENV_PATH,
    FEATURE_PUBLISHER_ROLE,
    FEATURE_PUBLISHER_USER,
    FEATURE_READ_COLLECTIONS,
    FEATURE_WRITE_COLLECTIONS,
    PRECOMPUTE_PUBLISHER_ROLE,
    PRECOMPUTE_PUBLISHER_USER,
    PRECOMPUTE_READ_COLLECTIONS,
    PRECOMPUTE_WRITE_COLLECTIONS,
    read_env,
)

READ_ACTIONS = ("find", "listIndexes", "collStats")
REGISTRY_ACTIONS = ("find", "update")
OUTPUT_ACTIONS = (
    "createCollection", "createIndex", "dropCollection", "find", "insert",
    "listIndexes", "remove", "update",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_privileges(read_collections: tuple[str, ...], write_collections: tuple[str, ...]) -> list[dict]:
    rows = [{"resource": {"db": DATABASE, "collection": ""}, "actions": ["listCollections"]}]
    rows.extend({"resource": {"db": DATABASE, "collection": name}, "actions": list(READ_ACTIONS)}
                for name in read_collections)
    rows.extend([
        {"resource": {"db": DATABASE, "collection": "source_manifest_registry"}, "actions": list(REGISTRY_ACTIONS)},
        {"resource": {"db": DATABASE, "collection": "source_manifests"}, "actions": ["find"]},
    ])
    rows.extend({"resource": {"db": DATABASE, "collection": name}, "actions": list(OUTPUT_ACTIONS)}
                for name in write_collections)
    return rows


def normalized_privileges(rows: list[dict]) -> list[dict]:
    return sorted(
        ({"resource": row["resource"], "actions": sorted(row["actions"])} for row in rows),
        key=lambda row: (row["resource"].get("db", ""), row["resource"].get("collection", "")),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path,
        default=ROOT / "artifacts/v6/research/g0-ch2-publisher-rbac-20261218-v1",
    )
    args = parser.parse_args()
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output_dir.exists():
        parser.error(f"Refusing to overwrite evidence: {output_dir}")
    env = read_env(ENV_PATH)
    root_uri = env.get("MONGO_ADMIN_URI")
    if not root_uri:
        parser.error("MONGO_ADMIN_URI is missing from the local .env")

    principals = {
        FEATURE_PUBLISHER_USER: (FEATURE_PUBLISHER_ROLE, FEATURE_READ_COLLECTIONS, FEATURE_WRITE_COLLECTIONS),
        PRECOMPUTE_PUBLISHER_USER: (
            PRECOMPUTE_PUBLISHER_ROLE, PRECOMPUTE_READ_COLLECTIONS, PRECOMPUTE_WRITE_COLLECTIONS,
        ),
    }
    checks: dict[str, bool] = {}
    details: dict[str, dict] = {}
    with MongoClient(root_uri, serverSelectionTimeoutMS=4000) as client:
        client.admin.command("ping")
        db = client[DATABASE]
        for username, (role_name, reads, writes) in principals.items():
            role_reply = db.command("rolesInfo", {"role": role_name, "db": DATABASE}, showPrivileges=True)
            roles = role_reply.get("roles", [])
            role = roles[0] if len(roles) == 1 else {}
            expected = normalized_privileges(expected_privileges(reads, writes))
            actual = normalized_privileges(role.get("privileges", []))
            role_check = len(roles) == 1 and role.get("roles", []) == [] and actual == expected

            user_reply = db.command("usersInfo", {"user": username, "db": DATABASE})
            users = user_reply.get("users", [])
            expected_roles = [{"role": role_name, "db": DATABASE}]
            user_check = len(users) == 1 and users[0].get("roles") == expected_roles
            checks[f"{role_name}_exact_collection_scope"] = role_check
            checks[f"{username}_has_only_its_scoped_role"] = user_check
            details[username] = {
                "role": role_name,
                "assigned_roles": users[0].get("roles", []) if users else [],
                "actual_privileges": actual,
                "expected_privileges": expected,
                "raw_or_clean_source_write_grants": [
                    row for row in actual
                    if row["resource"].get("collection") in {
                        "orders", "products", "sellers", "geo_zip", "geolocation_raw",
                        "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city",
                    }
                    and set(row["actions"]) - set(READ_ACTIONS)
                ],
            }
            checks[f"{username}_cannot_write_raw_or_clean_sources"] = (
                details[username]["raw_or_clean_source_write_grants"] == []
            )

    status = "PASS" if all(checks.values()) else "FAIL"
    runner = Path(__file__)
    report = {
        "artifact_id": "v6-ch2-publisher-rbac-audit-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "read_only": True,
        "mongo_write_attempted": False,
        "checks": checks,
        "principals": details,
        "runner": str(runner.relative_to(ROOT)),
        "runner_sha256": digest(runner),
    }
    output_dir.mkdir(parents=True)
    path = output_dir / "audit.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = "\n".join(f"| `{key}` | {'PASS' if value else 'FAIL'} |" for key, value in checks.items())
    (output_dir / "report.md").write_text(
        f"# Chapter 2 · pipeline publisher RBAC audit\n\n**Status:** `{status}`\n\n"
        f"| Check | Result |\n|---|---|\n{rows}\n\n"
        "The audit reads Mongo role and user definitions using the local admin connection. It writes no Mongo data and prints no credentials.\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": status, "checks": checks, "output": str(output_dir.relative_to(ROOT))}))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
