"""Export the Week 1 route contracts from the running Compose services."""
from pathlib import Path
import json
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--env-file", ".env.commerce", "-f", "compose.commerce.yml"]
TARGET = ROOT / "contracts/openapi"
TARGET.mkdir(parents=True, exist_ok=True)

for service in ("catalog", "customer", "order", "payment", "analytics-api"):
    source = "app.main" if service == "analytics-api" else "main"
    document = subprocess.check_output(
        [*COMPOSE, "exec", "-T", service, "python", "-c",
         f"import json; from {source} import app; print(json.dumps(app.openapi()))"],
        cwd=ROOT, text=True,
    )
    contract = json.loads(document)
    filename = service.removesuffix("-api")
    if service == "analytics-api":
        contract["servers"] = [{"url": "/api/admin/analytics"}]
        contract["paths"] = {path: operations for path, operations in contract["paths"].items()
                             if not path.startswith("/auth/")}
        for path, operations in contract["paths"].items():
            if path.startswith("/internal/"):
                operations["servers"] = [{"url": "http://analytics-api:8000"}]
        contract.setdefault("components", {}).setdefault("securitySchemes", {})["CommerceAdminSession"] = {
            "type": "apiKey", "in": "cookie", "name": "olist_commerce_session",
        }
        contract["security"] = [{"CommerceAdminSession": []}]
    (TARGET / f"{filename}.v1.yaml").write_text(yaml.safe_dump(contract, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"{filename}: {len(contract['paths'])} routes")
