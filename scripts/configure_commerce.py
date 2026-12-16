"""Create local Compose secrets for the demo."""
from pathlib import Path
import os
import secrets

ROOT = Path(__file__).resolve().parents[1]
USER_ID = "182bd524-5750-4eb8-9222-cfdc2aaed311"
ORIGIN = "http://127.0.0.1:8088"
keys = ("MONGO_ROOT_PASSWORD", "CATALOG_DB_PASSWORD", "CUSTOMER_DB_PASSWORD",
        "ORDER_DB_PASSWORD", "PAYMENT_DB_PASSWORD", "ANALYTICS_DB_PASSWORD",
        "CURSOR_SECRET", "COMMERCE_USER_PASSWORD", "COMMERCE_ADMIN_PASSWORD",
        "COMMERCE_ORDER_PAYMENT_TOKEN_SECRET", "COMMERCE_ORDER_CUSTOMER_TOKEN_SECRET",
        "COMMERCE_ORDER_CATALOG_TOKEN_SECRET",
        "COMMERCE_ORDER_RISK_TOKEN_SECRET",
        "COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET",
        "COMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET",
        "COMMERCE_PAYMENT_WEBHOOK_SECRET",
        "COMMERCE_ANALYTICS_DB_PASSWORD", "RESEARCH_PSEUDONYM_SECRET")
env_path = ROOT / ".env.commerce"
if not env_path.exists():
    values = {key: secrets.token_hex(
                  32 if key in {
                      "COMMERCE_ORDER_PAYMENT_TOKEN_SECRET",
                      "COMMERCE_ORDER_CUSTOMER_TOKEN_SECRET",
                      "COMMERCE_ORDER_CATALOG_TOKEN_SECRET",
                      "COMMERCE_ORDER_RISK_TOKEN_SECRET",
                      "COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET",
                      "COMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET",
                      "RESEARCH_PSEUDONYM_SECRET",
                  } else 16
              )
              for key in keys}
    values.update(
        COMMERCE_ORIGIN=ORIGIN,
        COMMERCE_DEMO_USER_ID=USER_ID,
        DATA_VERSION="1",
        RESEARCH_PSEUDONYM_NAMESPACE="olist-v6",
    )
    with os.fdopen(os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        stream.writelines(f"{key}={value}\n" for key, value in values.items())

else:
    settings = dict(line.split("=", 1) for line in env_path.read_text().splitlines()
                    if line and not line.startswith("#") and "=" in line)
    if not settings.get("COMMERCE_PAYMENT_WEBHOOK_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"COMMERCE_PAYMENT_WEBHOOK_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ORDER_PAYMENT_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_ORDER_PAYMENT_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ORDER_CUSTOMER_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_ORDER_CUSTOMER_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ORDER_CATALOG_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_ORDER_CATALOG_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ORDER_RISK_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_ORDER_RISK_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"\nCOMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("COMMERCE_ANALYTICS_DB_PASSWORD"):
        with env_path.open("a") as stream:
            stream.write(f"COMMERCE_ANALYTICS_DB_PASSWORD={secrets.token_hex(32)}\n")
    if not settings.get("RESEARCH_PSEUDONYM_SECRET"):
        with env_path.open("a") as stream:
            stream.write(f"RESEARCH_PSEUDONYM_SECRET={secrets.token_hex(32)}\n")
    if not settings.get("RESEARCH_PSEUDONYM_NAMESPACE"):
        with env_path.open("a") as stream:
            stream.write("RESEARCH_PSEUDONYM_NAMESPACE=olist-v6\n")
    if not settings.get("DATA_VERSION"):
        with env_path.open("a") as stream:
            stream.write("DATA_VERSION=1\n")

print("Cấu hình demo đã sẵn sàng. Mật khẩu hai tài khoản nằm trong .env.commerce.")
