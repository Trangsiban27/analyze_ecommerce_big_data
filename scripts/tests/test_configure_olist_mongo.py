from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.configure_olist_mongo import (  # noqa: E402
    DATABASE,
    REPAIR_READ_COLLECTIONS,
    REPAIR_WRITE_COLLECTIONS,
    ensure_repair_writer_role,
)


class _RoleDb:
    def __init__(self):
        self.created = None

    def command(self, action, *args, **kwargs):
        if action == "rolesInfo":
            return {"roles": []}
        if action == "createRole":
            self.created = {"role": args[0], **kwargs}
            return {"ok": 1}
        raise AssertionError(f"Unexpected MongoDB command: {action}")


def test_repair_writer_role_is_scoped_to_raw_and_repair_collections():
    database = _RoleDb()

    ensure_repair_writer_role(database)

    assert database.created is not None
    privileges = database.created["privileges"]
    reads = {
        privilege["resource"]["collection"]
        for privilege in privileges
        if privilege["actions"] == ["find", "listIndexes", "collStats"]
    }
    writes = {
        privilege["resource"]["collection"]
        for privilege in privileges
        if "insert" in privilege["actions"]
    }
    assert reads == set(REPAIR_READ_COLLECTIONS)
    assert writes == set(REPAIR_WRITE_COLLECTIONS)
    assert all(privilege["resource"]["db"] == DATABASE for privilege in privileges)
    assert all(privilege["resource"].get("collection") != "*" for privilege in privileges)
