"""Verify the Week 1 Commerce stack through the local gateway."""
from __future__ import annotations

import argparse
import http.cookiejar
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = dict(
    line.split("=", 1) for line in (ROOT / ".env.commerce").read_text().splitlines()
    if line and "=" in line and not line.startswith("#")
)
ORIGIN = SETTINGS["COMMERCE_ORIGIN"]


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))


def open_url(session, path, status=200, *, method=None, payload=None, origin=None, headers=None):
    endpoint = path if path.startswith("http") else ORIGIN + path
    if urlsplit(endpoint).netloc != urlsplit(ORIGIN).netloc:
        raise AssertionError("Smoke test uses the configured Commerce gateway only")
    data = None
    headers = {"X-Correlation-Id": str(uuid4()), **(headers or {})}
    if origin is not None:
        headers["Origin"] = origin
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = Request(endpoint, data=data, method=method, headers=headers)
    try:
        response = session.open(req, timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        body = response.read()
        if response.status != status:
            error = "response"
            if response.headers.get_content_type() == "application/json":
                error = json.loads(body).get("error", {}).get("code", "response")
            raise AssertionError(f"{urlsplit(endpoint).path}: expected {status}, got {response.status} ({error})")
        return body, response.headers


def api(session, path, status=200, **options):
    output, headers = open_url(session, path, status, **options)
    return (json.loads(output) if output else None), headers


def login(session, portal, email, password_key):
    user, headers = api(session, "/api/auth/login", method="POST", payload={
        "portal": portal, "email": email, "password": SETTINGS[password_key],
    })
    assert "HttpOnly" in headers["Set-Cookie"]
    assert user["portal"] == portal and "access_token" not in user
    return headers["Set-Cookie"].split(";", 1)[0]


def main():
    anonymous = client()
    for path, base in (('/shop/', '/shop/'), ('/login', '/admin/')):
        html, _ = open_url(anonymous, path)
        assert f'{base}assets/'.encode() in html
    api(anonymous, "/health")
    api(anonymous, "/api/admin/products", 401)
    api(anonymous, "/api/admin/analytics/health", 401)

    list_path = "/api/user/catalog/products?limit=4"
    first, _ = api(anonymous, list_path)
    same, cached = api(anonymous, list_path)
    assert first == same and cached["X-Cache"] == "HIT"
    assert len(first["items"]) == 4 and first["next_cursor"]
    assert first["items"][0]["available"] == 1
    next_path = list_path + "&" + urlencode({"cursor": first["next_cursor"]})
    following, _ = api(anonymous, next_path)
    assert not {item["sku"] for item in first["items"]} & {item["sku"] for item in following["items"]}
    api(anonymous, next_path + "&q=ten-khac", 400)
    item = first["items"][0]
    product, _ = api(anonymous, "/api/user/catalog/products/" + item["product_id"])
    assert item["sku"] in {offer["sku"] for offer in product["offers"]}
    categories, _ = api(anonymous, "/api/user/catalog/categories")
    assert categories

    user = client()
    api(user, "/api/auth/login", 401, method="POST",
        payload={"portal": "shop", "email": "ana.paula@olist.demo", "password": str(uuid4())})
    api(user, "/api/auth/login", 403, method="POST", payload={
        "portal": "admin", "email": "ana.paula@olist.demo", "password": SETTINGS["COMMERCE_USER_PASSWORD"],
    })
    old_cookie = login(user, "shop", "ana.paula@olist.demo", "COMMERCE_USER_PASSWORD")
    user_session, _ = api(user, "/api/auth/me")
    assert user_session["user"]["role"] == "USER"
    denied, headers = api(user, "/api/admin/products", 403)
    assert denied["error"]["code"] == "FORBIDDEN" and headers["X-Correlation-Id"] == denied["correlation_id"]
    api(user, "/api/admin/customers", 403)
    api(user, "/api/admin/analytics/health", 403)
    profile, _ = api(user, "/api/user/me")
    result, _ = api(user, "/api/user/me", method="PATCH", payload={"name": profile["name"]})
    assert result["customer_id"] == profile["customer_id"]
    address = {"label": "Smoke Week 1", "street": "Rua de teste", "number": "1",
               "city": "São Paulo", "state": "SP", "zip_code": "01310-000"}
    created, _ = api(user, "/api/user/me/addresses", 201, method="POST", payload=address)
    url = "/api/user/me/addresses/" + created["address_id"]
    try:
        address["number"] = "2"
        updated, _ = api(user, url, method="PATCH", payload=address)
        assert updated["number"] == "2"
    finally:
        api(user, url, 204, method="DELETE")
    api(user, "/api/auth/logout", method="POST")
    api(user, "/api/auth/me", 401)
    replay = Request(ORIGIN + "/api/auth/me", headers={"Cookie": old_cookie})
    try:
        client().open(replay, timeout=15).close()
    except HTTPError as exc:
        assert exc.status == 401
        exc.close()
    else:
        raise AssertionError("The previous session must be invalid after logout")

    admin = client()
    login(admin, "admin", "admin.ops@olist.demo", "COMMERCE_ADMIN_PASSWORD")
    admin_session, _ = api(admin, "/api/auth/me")
    assert admin_session["user"]["role"] == "ADMIN"
    admin_catalog, _ = api(admin, "/api/admin/products")
    customers, _ = api(admin, "/api/admin/customers")
    assert admin_catalog["items"] and any(row["customer_id"] == profile["customer_id"] for row in customers["items"])
    api(admin, "/api/user/me", 403)
    api(admin, "/api/admin/analytics/health")
    demo, _ = api(anonymous, "/api/auth/demo")
    if demo["enabled"]:
        api(anonymous, "/api/auth/demo", 403, method="POST", payload={"portal": "admin"}, origin="https://other.example")
        api(anonymous, "/api/auth/demo", 403, method="POST", payload={"portal": "admin"})
        for portal, role, email in (("shop", "USER", "ana.paula@olist.demo"), ("admin", "ADMIN", "admin.ops@olist.demo")):
            quick = client()
            account, headers = api(quick, "/api/auth/demo", method="POST", payload={"portal": portal}, origin=ORIGIN)
            assert account["user"]["email"] == email and "HttpOnly" in headers["Set-Cookie"]
            session, _ = api(quick, "/api/auth/me")
            assert session["user"]["role"] == role
            api(quick, "/api/admin/products", 200 if role == "ADMIN" else 403)
            api(quick, "/api/auth/logout", method="POST", origin=ORIGIN)
    else:
        api(anonymous, "/api/auth/demo", 404, method="POST", payload={"portal": "admin"}, origin=ORIGIN)
    print("PASS: two sites, native login and logout, role boundaries, seed, cursor, Redis cache, profile and address CRUD.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", choices=("localhost", "127.0.0.1"), help="Verify a loopback alias at the configured port.")
    args = parser.parse_args()
    if args.host:
        origin = urlsplit(ORIGIN)
        if origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
            parser.error("--host requires a loopback COMMERCE_ORIGIN")
        port = f":{origin.port}" if origin.port else ""
        ORIGIN = f"{origin.scheme}://{args.host}{port}"
    main()
