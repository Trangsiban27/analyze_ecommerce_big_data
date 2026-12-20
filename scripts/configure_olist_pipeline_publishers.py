"""Provision only the scoped feature/precompute publishers in local Olist Mongo."""

from __future__ import annotations

import secrets
import sys
from pathlib import Path
from urllib.parse import quote_plus

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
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
    ensure_feature_publisher_role,
    ensure_precompute_publisher_role,
    ensure_user,
    read_env,
    write_env,
)


def publisher_uri(username: str, password: str) -> str:
    return (
        f"mongodb://{username}:{quote_plus(password)}"
        f"@127.0.0.1:27017/{DATABASE}?authSource={DATABASE}"
    )


def verify_user(database, username: str, role_name: str) -> None:
    result = database.command("usersInfo", {"user": username, "db": DATABASE})
    users = result.get("users", [])
    expected = [{"role": role_name, "db": DATABASE}]
    if len(users) != 1 or users[0].get("roles") != expected:
        raise RuntimeError(f"Mongo principal {username!r} does not have only its scoped role.")


def main() -> None:
    current = read_env(ENV_PATH)
    root_uri = current.get("MONGO_ADMIN_URI")
    if not root_uri:
        raise RuntimeError("MONGO_ADMIN_URI is required; restore the existing local .env first.")

    feature_password = current.get("FEATURE_PUBLISHER_DB_PASSWORD") or secrets.token_urlsafe(32)
    precompute_password = current.get("PRECOMPUTE_PUBLISHER_DB_PASSWORD") or secrets.token_urlsafe(32)
    feature_uri = publisher_uri(FEATURE_PUBLISHER_USER, feature_password)
    precompute_uri = publisher_uri(PRECOMPUTE_PUBLISHER_USER, precompute_password)

    with MongoClient(root_uri, serverSelectionTimeoutMS=4000) as client:
        client.admin.command("ping")
        database = client[DATABASE]
        ensure_feature_publisher_role(database)
        ensure_user(
            database, FEATURE_PUBLISHER_USER, feature_password,
            [{"role": FEATURE_PUBLISHER_ROLE, "db": DATABASE}],
        )
        ensure_precompute_publisher_role(database)
        ensure_user(
            database, PRECOMPUTE_PUBLISHER_USER, precompute_password,
            [{"role": PRECOMPUTE_PUBLISHER_ROLE, "db": DATABASE}],
        )
        verify_user(database, FEATURE_PUBLISHER_USER, FEATURE_PUBLISHER_ROLE)
        verify_user(database, PRECOMPUTE_PUBLISHER_USER, PRECOMPUTE_PUBLISHER_ROLE)

    # Persist only these two scoped publisher credentials and URIs. Existing
    # Olist/Commerce users, passwords, roles, and environment files are untouched.
    write_env(ENV_PATH, {
        "FEATURE_PUBLISHER_DB_PASSWORD": feature_password,
        "PRECOMPUTE_PUBLISHER_DB_PASSWORD": precompute_password,
        "FEATURE_PUBLISHER_MONGO_URI": feature_uri,
        "PRECOMPUTE_PUBLISHER_MONGO_URI": precompute_uri,
    })
    print({
        "status": "PROVISIONED",
        "principals": {
            FEATURE_PUBLISHER_USER: {
                "role": FEATURE_PUBLISHER_ROLE,
                "read_collections": list(FEATURE_READ_COLLECTIONS),
                "write_collections": list(FEATURE_WRITE_COLLECTIONS),
            },
            PRECOMPUTE_PUBLISHER_USER: {
                "role": PRECOMPUTE_PUBLISHER_ROLE,
                "read_collections": list(PRECOMPUTE_READ_COLLECTIONS),
                "write_collections": list(PRECOMPUTE_WRITE_COLLECTIONS),
            },
        },
        "registry_write_scope": "source_manifest_registry only",
        "raw_or_clean_source_write_grant": False,
    })


if __name__ == "__main__":
    main()
