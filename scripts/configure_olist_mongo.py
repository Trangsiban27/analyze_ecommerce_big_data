"""Provision the local Olist Mongo users and write ignored Compose credentials."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote_plus

from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError, ServerSelectionTimeoutError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from app.olist_mongo_scope import OLIST_MONGO_INSPECTOR_COLLECTIONS  # noqa: E402


ENV_PATH = ROOT / ".env"
COMMERCE_ENV_PATH = ROOT / ".env.commerce"
DATABASE = "olist"
ROOT_USER = "olist_root"
ANALYTICS_USER = "analytics_service"
ANALYTICS_ROLE = "olist_analytics_reader"
SOURCE_APPROVAL_USER = "source_approval_service"
MAPREDUCE_PUBLISHER_USER = "mapreduce_publisher_service"
MAPREDUCE_PUBLISHER_ROLE = "olist_mapreduce_publisher"
MAPREDUCE_COLLECTIONS = ("mapreduce_results", "mapreduce_benchmarks")


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return {
        key: value
        for line in path.read_text().splitlines()
        if line and not line.lstrip().startswith("#") and "=" in line
        for key, value in [line.split("=", 1)]
    }


def write_env(path: Path, values: dict[str, str]) -> None:
    existing = path.read_text().splitlines() if path.exists() else []
    output: list[str] = []
    written: set[str] = set()
    for line in existing:
        if line and not line.lstrip().startswith("#") and "=" in line:
            key = line.split("=", 1)[0]
            if key in values:
                output.append(f"{key}={values[key]}")
                written.add(key)
                continue
        output.append(line)
    output.extend(f"{key}={value}" for key, value in values.items() if key not in written)

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write("\n".join(output) + "\n")
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def ensure_user(database, username: str, password: str, roles: list[dict[str, str]]) -> None:
    existing = database.command("usersInfo", {"user": username, "db": database.name})
    if existing.get("users"):
        database.command("updateUser", username, pwd=password, roles=roles)
    else:
        database.command("createUser", username, pwd=password, roles=roles)


def ensure_analytics_reader_role(database) -> None:
    collections = sorted(OLIST_MONGO_INSPECTOR_COLLECTIONS)
    privileges = [
        {"resource": {"db": DATABASE, "collection": ""}, "actions": ["listCollections"]},
        *[
            {
                "resource": {"db": DATABASE, "collection": collection},
                "actions": ["find", "listIndexes"],
            }
            for collection in collections
        ],
    ]
    existing = database.command("rolesInfo", {"role": ANALYTICS_ROLE, "db": DATABASE})
    if existing.get("roles"):
        database.command("updateRole", ANALYTICS_ROLE, privileges=privileges, roles=[])
    else:
        database.command("createRole", ANALYTICS_ROLE, privileges=privileges, roles=[])


def ensure_source_approval_role(database) -> None:
    privileges = [
        {"resource": {"db": DATABASE, "collection": "source_manifest_registry"}, "actions": ["find", "update"]},
        {"resource": {"db": DATABASE, "collection": "source_manifests"}, "actions": ["find", "update"]},
        {"resource": {"db": DATABASE, "collection": "source_manifest_audit"}, "actions": ["find", "insert", "createCollection"]},
    ]
    existing = database.command("rolesInfo", {"role": "source_manifest_approver", "db": DATABASE})
    if existing.get("roles"):
        database.command("updateRole", "source_manifest_approver", privileges=privileges, roles=[])
    else:
        database.command("createRole", "source_manifest_approver", privileges=privileges, roles=[])


def ensure_mapreduce_publisher_role(database) -> None:
    privileges = [
        {
            "resource": {"db": DATABASE, "collection": collection},
            "actions": ["find", "insert", "remove", "createCollection"],
        }
        for collection in MAPREDUCE_COLLECTIONS
    ]
    existing = database.command("rolesInfo", {"role": MAPREDUCE_PUBLISHER_ROLE, "db": DATABASE})
    if existing.get("roles"):
        database.command("updateRole", MAPREDUCE_PUBLISHER_ROLE, privileges=privileges, roles=[])
    else:
        database.command("createRole", MAPREDUCE_PUBLISHER_ROLE, privileges=privileges, roles=[])


def provision_existing_mongo(
    root_uri: str,
    analytics_password: str,
    source_approval_password: str,
    mapreduce_publisher_password: str,
) -> str:
    root_client = MongoClient(root_uri, serverSelectionTimeoutMS=2500)
    try:
        root_client.admin.command("usersInfo", 1)
        client = root_client
        mode = "authenticated"
    except ServerSelectionTimeoutError:
        root_client.close()
        return "not_running"
    except PyMongoError:
        root_client.close()
        client = MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=2500)
        try:
            client.admin.command("usersInfo", 1)
            mode = "currently_unauthenticated"
        except ServerSelectionTimeoutError:
            client.close()
            return "not_running"
        except OperationFailure as exc:
            client.close()
            raise RuntimeError(
                "MongoDB requires authentication but .env root credentials could not authenticate. "
                "Keep the existing secret file and provision with its valid root account."
            ) from exc

    try:
        ensure_user(
            client.admin,
            ROOT_USER,
            read_env(ENV_PATH)["MONGO_ROOT_PASSWORD"],
            [{"role": "root", "db": "admin"}],
        )
        ensure_analytics_reader_role(client[DATABASE])
        ensure_user(
            client[DATABASE],
            ANALYTICS_USER,
            analytics_password,
            [{"role": ANALYTICS_ROLE, "db": DATABASE}],
        )
        ensure_source_approval_role(client[DATABASE])
        ensure_user(
            client[DATABASE],
            SOURCE_APPROVAL_USER,
            source_approval_password,
            [{"role": "source_manifest_approver", "db": DATABASE}],
        )
        ensure_mapreduce_publisher_role(client[DATABASE])
        ensure_user(
            client[DATABASE],
            MAPREDUCE_PUBLISHER_USER,
            mapreduce_publisher_password,
            [{"role": MAPREDUCE_PUBLISHER_ROLE, "db": DATABASE}],
        )
        return mode
    finally:
        client.close()


def main() -> None:
    current = read_env(ENV_PATH)
    local_probe = MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=1200)
    try:
        local_probe.admin.command("ping")
        mongo_running = True
    except ServerSelectionTimeoutError:
        mongo_running = False
    finally:
        local_probe.close()

    if not mongo_running:
        volume = subprocess.run(
            ["docker", "volume", "inspect", "olist_mongo_data"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if volume.returncode == 0:
            raise RuntimeError(
                "The existing Olist volume is present but MongoDB is stopped. Start its current "
                "container without recreating it, then rerun this script to provision users before enabling auth."
            )

    has_existing_credentials = bool(
        current.get("MONGO_ROOT_PASSWORD") and current.get("ANALYTICS_DB_PASSWORD")
    )
    if not has_existing_credentials:
        probe = MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=1200)
        try:
            probe.admin.command("usersInfo", 1)
        except ServerSelectionTimeoutError:
            pass
        except OperationFailure as exc:
            probe.close()
            raise RuntimeError(
                "MongoDB already requires authentication but .env is missing its credentials. "
                "Restore the existing local .env before running this setup script."
            ) from exc
        finally:
            probe.close()

    root_password = current.get("MONGO_ROOT_PASSWORD") or secrets.token_urlsafe(32)
    analytics_password = current.get("ANALYTICS_DB_PASSWORD") or secrets.token_urlsafe(32)
    source_approval_password = current.get("SOURCE_APPROVAL_DB_PASSWORD") or secrets.token_urlsafe(32)
    mapreduce_publisher_password = current.get("MAPREDUCE_PUBLISHER_DB_PASSWORD") or secrets.token_urlsafe(32)
    research_pseudonym_secret = current.get("RESEARCH_PSEUDONYM_SECRET") or secrets.token_hex(32)
    research_pseudonym_namespace = current.get("RESEARCH_PSEUDONYM_NAMESPACE") or "olist-v6"
    data_version = current.get("DATA_VERSION") or "1"
    encoded_root = quote_plus(root_password)
    encoded_analytics = quote_plus(analytics_password)
    encoded_source_approval = quote_plus(source_approval_password)
    encoded_mapreduce_publisher = quote_plus(mapreduce_publisher_password)
    root_uri = (
        f"mongodb://{ROOT_USER}:{encoded_root}@127.0.0.1:27017/admin?authSource=admin"
    )
    host_uri = (
        f"mongodb://{ANALYTICS_USER}:{encoded_analytics}"
        f"@127.0.0.1:27017/{DATABASE}?authSource={DATABASE}"
    )
    source_approval_uri = (
        f"mongodb://{SOURCE_APPROVAL_USER}:{encoded_source_approval}"
        f"@127.0.0.1:27017/{DATABASE}?authSource={DATABASE}"
    )
    source_approval_api_uri = (
        f"mongodb://{SOURCE_APPROVAL_USER}:{encoded_source_approval}"
        f"@mongodb:27017/{DATABASE}?authSource={DATABASE}"
    )
    mapreduce_publisher_uri = (
        f"mongodb://{MAPREDUCE_PUBLISHER_USER}:{encoded_mapreduce_publisher}"
        f"@127.0.0.1:27017/{DATABASE}?authSource={DATABASE}"
    )
    mapreduce_publisher_api_uri = (
        f"mongodb://{MAPREDUCE_PUBLISHER_USER}:{encoded_mapreduce_publisher}"
        f"@mongodb:27017/{DATABASE}?authSource={DATABASE}"
    )
    write_env(
        ENV_PATH,
        {
            "MONGO_ROOT_PASSWORD": root_password,
            "ANALYTICS_DB_PASSWORD": analytics_password,
            "SOURCE_APPROVAL_DB_PASSWORD": source_approval_password,
            "MAPREDUCE_PUBLISHER_DB_PASSWORD": mapreduce_publisher_password,
            "MONGO_DATABASE": DATABASE,
            "MONGO_URI": host_uri,
            "MONGO_ADMIN_URI": root_uri,
            "SOURCE_APPROVAL_MONGO_URI": source_approval_uri,
            "SOURCE_APPROVAL_API_URI": source_approval_api_uri,
            "MAPREDUCE_PUBLISHER_MONGO_URI": mapreduce_publisher_uri,
            "MAPREDUCE_PUBLISHER_API_URI": mapreduce_publisher_api_uri,
            "RESEARCH_PSEUDONYM_SECRET": research_pseudonym_secret,
            "RESEARCH_PSEUDONYM_NAMESPACE": research_pseudonym_namespace,
            "DATA_VERSION": data_version,
        },
    )

    mode = provision_existing_mongo(
        root_uri,
        analytics_password,
        source_approval_password,
        mapreduce_publisher_password,
    )
    if COMMERCE_ENV_PATH.exists():
        commerce_values = read_env(COMMERCE_ENV_PATH)
        commerce_uri = host_uri.replace("127.0.0.1", "host.docker.internal")
        commerce_values["ANALYTICS_MONGO_URI"] = commerce_uri
        commerce_values["SOURCE_APPROVAL_MONGO_URI"] = source_approval_uri.replace(
            "127.0.0.1", "host.docker.internal"
        )
        if not commerce_values.get("RESEARCH_PSEUDONYM_SECRET"):
            commerce_values["RESEARCH_PSEUDONYM_SECRET"] = secrets.token_hex(32)
        if not commerce_values.get("RESEARCH_PSEUDONYM_NAMESPACE"):
            commerce_values["RESEARCH_PSEUDONYM_NAMESPACE"] = "olist-v6"
        if not commerce_values.get("DATA_VERSION"):
            commerce_values["DATA_VERSION"] = data_version
        write_env(COMMERCE_ENV_PATH, commerce_values)

    if mode == "not_running":
        print("Đã tạo .env local; Mongo chưa chạy. Init script sẽ tạo các principal Olist giới hạn trên volume mới.")
    elif mode == "currently_unauthenticated":
        print("Đã provision các principal Olist giới hạn; cần recreate Mongo để bật auth.")
    else:
        print("Đã đồng bộ các principal Mongo Olist với quyền giới hạn theo collection.")


if __name__ == "__main__":
    main()
