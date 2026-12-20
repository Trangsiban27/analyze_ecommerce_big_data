from __future__ import annotations

import hashlib
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from commerce import (
    SESSION_COOKIE, ApiError, PageNumber, admin, application, customer, database, has_role, require_permission,
    apply_role_change, decode_cursor, encode_cursor, expected_origin, mongo, mutation_origin, normalize_account_roles,
    now, page_offset, principal, public,
    read_session_token, require_service_auth, require_service_auth_bound_to_path, require_service_auth_from_issuers,
    unauthenticated,
)

app = application("customer")
SESSION_PATH = "/api"
DEMO_ADMIN_ID = "c02f9d54-0ed5-4de7-908e-e9e35640551d"
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
DUMMY_PASSWORD_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
State = Annotated[str, StringConstraints(pattern=r"^(AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)$")]
ZipCode = Annotated[str, StringConstraints(pattern=r"^[0-9]{5}-?[0-9]{3}$")]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=24,
                                         pattern=r"^\+?[0-9][0-9 ()-]{6,22}[0-9]$")]
DeliveryInstructions = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ProfilePatch(BaseModel):
    name: ShortText


class Profile(BaseModel):
    customer_id: str
    name: str
    email: str
    account_status: Literal["ACTIVE", "BLOCKED"]
    created_at: datetime


class AddressInput(BaseModel):
    label: ShortText
    recipient_name: ShortText
    recipient_phone: Phone
    street: ShortText
    number: ShortText
    city: ShortText
    state: State
    zip_code: ZipCode
    delivery_instructions: DeliveryInstructions = ""


class Address(AddressInput):
    recipient_name: ShortText | None = None
    recipient_phone: Phone | None = None
    delivery_instructions: DeliveryInstructions = ""
    address_id: str


class AdminCustomer(Profile):
    roles: list[Literal["USER", "STAFF", "ADMIN", "RESEARCHER"]]
    identity_account_present: bool


class CustomersPage(BaseModel):
    items: list[AdminCustomer]
    next_cursor: str | None
    has_more: bool
    total_matching: int | None = None


class SessionOptions(BaseModel):
    portal: Literal["shop", "admin"] = "shop"
    remember: bool = False


class LoginRequest(SessionOptions):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: SecretStr


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    name: ShortText
    password: SecretStr = Field(min_length=12, max_length=256)


class DemoLoginAvailability(BaseModel):
    enabled: bool


class SessionUser(BaseModel):
    sub: str
    email: str
    name: str
    role: Literal["USER", "ADMIN"]
    roles: list[Literal["USER", "STAFF", "ADMIN", "RESEARCHER"]] = Field(default_factory=list)
    account_status: Literal["ACTIVE", "BLOCKED"]


class SessionResponse(BaseModel):
    user: SessionUser
    expires_at: int
    correlation_id: str


class LoginResponse(BaseModel):
    user: SessionUser
    portal: Literal["shop", "admin"]
    expires_in: int


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["STAFF", "RESEARCHER"]
    action: Literal["grant", "revoke"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]


class IdentityRoleAuditEntry(BaseModel):
    audit_id: str
    actor_id: str
    actor_role: str
    subject_id: str
    # ADMIN grants are restricted to audited break-glass provisioning; this schema
    # also needs to render those records without widening the self-service role API.
    role: Literal["STAFF", "RESEARCHER", "ADMIN"]
    action: Literal["identity.role.grant", "identity.role.revoke"]
    roles_before: list[str]
    roles_after: list[str]
    reason: str
    occurred_at: datetime
    correlation_id: str


class IdentityRoleAuditPage(BaseModel):
    items: list[IdentityRoleAuditEntry]


def secure_cookie() -> bool:
    return os.environ["COMMERCE_ORIGIN"].startswith("https://")


def ensure_customer(claims: dict) -> dict:
    return database().customers.find_one_and_update(
        {"_id": claims["sub"]},
        {"$setOnInsert": {
            "customer_id": claims["sub"], "name": claims["name"], "email": claims["email"],
            "account_status": "ACTIVE", "created_at": now(),
        }},
        upsert=True, return_document=ReturnDocument.AFTER,
    )


@asynccontextmanager
async def lifespan(_app):
    db = database()
    db.customers.create_index([("created_at", -1), ("_id", -1)], name="customer_created")
    db.customers.create_index([("account_status", 1), ("created_at", -1), ("_id", -1)], name="customer_status")
    db.addresses.create_index([("customer_id", 1), ("created_at", 1)])
    db.accounts.create_index("email", unique=True)
    db.sessions.create_index("expires_at", expireAfterSeconds=0)
    db.sessions.create_index([("account_id", 1)], name="session_account")
    db.identity_role_audit.create_index([("subject_id", 1), ("occurred_at", -1)], name="identity_audit_subject_time")
    db.identity_role_audit.create_index([("actor_id", 1), ("occurred_at", -1)], name="identity_audit_actor_time")
    for ident, role, email, name, password_key in (
        (os.environ["COMMERCE_DEMO_USER_ID"], "USER", "ana.paula@olist.demo", "Ana Paula", "COMMERCE_USER_PASSWORD"),
        (DEMO_ADMIN_ID, "ADMIN", "admin.ops@olist.demo", "Quản trị Olist", "COMMERCE_ADMIN_PASSWORD"),
    ):
        db.accounts.update_one({"_id": ident}, {"$setOnInsert": {
            "email": email, "name": name, "role": role, "password_hash": PASSWORDS.hash(os.environ[password_key]),
        }}, upsert=True)
        if role == "USER":
            ensure_customer({"sub": ident, "email": email, "name": name})
    yield


app.router.lifespan_context = lifespan


def session_key(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def account_claims(record: dict) -> dict:
    role = record["role"]
    roles = normalize_account_roles(record)
    has_user_role = "USER" in roles
    customer_profile = (database().customers.find_one({"_id": record["_id"]}) or {}) if has_user_role else {}
    account_status = customer_profile.get("account_status") if has_user_role else "ACTIVE"
    if account_status not in {"ACTIVE", "BLOCKED"}:
        raise ApiError(503, "IDENTITY_STATUS_UNAVAILABLE", "Không thể xác minh trạng thái tài khoản.")
    return {"sub": record["_id"], "role": role, "roles": roles,
            "name": customer_profile.get("name", record["name"]),
            "email": record["email"], "account_status": account_status}


def local_principal(request: Request, token: str | None = Depends(read_session_token)) -> dict:
    if not token:
        raise unauthenticated()
    db = database()
    session = db.sessions.find_one({"_id": session_key(token), "expires_at": {"$gt": now()}})
    account = db.accounts.find_one({"_id": session["account_id"]}) if session else None
    if not account:
        raise unauthenticated()
    claims = {**account_claims(account), "exp": int(session["expires_at"].timestamp())}
    request.state.actor_id = claims["sub"]
    request.state.actor_role = claims["role"]
    return claims


app.dependency_overrides[principal] = local_principal


def issue_session(account: dict, payload: SessionOptions, response: Response, token: str | None,
                  request: Request):
    roles = normalize_account_roles(account)
    portal_allowed = (
        bool({"ADMIN", "RESEARCHER"}.intersection(roles))
        if payload.portal == "admin"
        else "USER" in roles
    )
    if not portal_allowed:
        raise ApiError(403, "FORBIDDEN", "Tài khoản này không có role phù hợp với khu vực đã chọn.")
    user = account_claims(account)
    db = database()
    ttl = (7 * 24 if payload.remember else 8) * 3600
    new_token = secrets.token_urlsafe(32)
    db.sessions.insert_one({"_id": session_key(new_token), "account_id": account["_id"],
                            "expires_at": now() + timedelta(seconds=ttl)})
    if token:
        db.sessions.delete_one({"_id": session_key(token)})
    response.set_cookie(SESSION_COOKIE, new_token, max_age=ttl if payload.remember else None,
                        path=SESSION_PATH, httponly=True, secure=secure_cookie(), samesite="lax")
    request.state.actor_id = user["sub"]
    request.state.actor_role = user["role"]
    return {"user": user, "portal": payload.portal, "expires_in": ttl}


@app.post("/api/auth/login", response_model=LoginResponse, dependencies=[Depends(mutation_origin)],
          responses={401: {"description": "Invalid credentials"}, 403: {"description": "Forbidden"}})
def login(payload: LoginRequest, response: Response, request: Request,
          token: str | None = Depends(read_session_token)):
    password = payload.password.get_secret_value()
    if len(password) > 256:
        raise ApiError(400, "VALIDATION_ERROR", "Mật khẩu vượt quá giới hạn độ dài.")
    account = database().accounts.find_one({"email": payload.email.lower()})
    digest = account["password_hash"] if account else DUMMY_PASSWORD_HASH
    try:
        PASSWORDS.verify(digest, password)
    except VerifyMismatchError:
        raise ApiError(401, "UNAUTHORIZED", "Email hoặc mật khẩu chưa đúng.") from None
    if not account:
        raise ApiError(401, "UNAUTHORIZED", "Email hoặc mật khẩu chưa đúng.")
    return issue_session(account, payload, response, token, request)


@app.post("/api/auth/register", response_model=Profile, status_code=201, dependencies=[Depends(mutation_origin)])
def register(payload: Registration, request: Request):
    customer_id = str(uuid4())
    profile = {"customer_id": customer_id, "name": payload.name, "email": payload.email.lower(),
               "account_status": "ACTIVE", "created_at": now()}
    account = {"_id": customer_id, "name": payload.name, "email": profile["email"], "role": "USER",
               "password_hash": PASSWORDS.hash(payload.password.get_secret_value())}
    db = database()

    def create(session):
        db.accounts.insert_one(account, session=session)
        db.customers.insert_one({"_id": customer_id, **profile}, session=session)

    try:
        with mongo().start_session() as session:
            session.with_transaction(create)
    except DuplicateKeyError as exc:
        raise ApiError(409, "ACCOUNT_EXISTS", "Email này đã có tài khoản.") from exc
    request.state.actor_id = customer_id
    request.state.actor_role = "USER"
    return profile


def demo_login_origin(request: Request) -> str | None:
    if os.getenv("COMMERCE_DEMO_QUICK_LOGIN") != "true":
        return None
    return expected_origin(request, loopback_only=True)


@app.get("/api/auth/demo", response_model=DemoLoginAvailability)
def demo_login_availability(request: Request):
    return {"enabled": demo_login_origin(request) is not None}


@app.post("/api/auth/demo", response_model=LoginResponse,
          responses={403: {"description": "Origin not allowed"}, 404: {"description": "Demo unavailable"}})
def demo_login(payload: SessionOptions, request: Request, response: Response,
               token: str | None = Depends(read_session_token)):
    origin = demo_login_origin(request)
    if origin is None:
        raise ApiError(404, "NOT_FOUND", "Đăng nhập nhanh chỉ có trong bản demo local.")
    if request.headers.get("origin") != origin:
        raise ApiError(403, "FORBIDDEN", "Nguồn yêu cầu không hợp lệ.")
    ident = DEMO_ADMIN_ID if payload.portal == "admin" else os.environ["COMMERCE_DEMO_USER_ID"]
    account = database().accounts.find_one({"_id": ident})
    if not account:
        raise ApiError(404, "NOT_FOUND", "Tài khoản demo chưa sẵn sàng.")
    return issue_session(account, payload, response, token, request)


@app.post("/api/auth/logout", dependencies=[Depends(mutation_origin)])
def logout(response: Response, request: Request, token: str | None = Depends(read_session_token)):
    if token:
        db = database()
        session = db.sessions.find_one({"_id": session_key(token), "expires_at": {"$gt": now()}})
        if session and (account := db.accounts.find_one({"_id": session["account_id"]})):
            request.state.actor_id = account["_id"]
            request.state.actor_role = account["role"]
        db.sessions.delete_one({"_id": session_key(token)})
    response.delete_cookie(SESSION_COOKIE, path=SESSION_PATH, httponly=True, secure=secure_cookie(), samesite="lax")
    return {"ok": True}


@app.get("/api/auth/me", response_model=SessionResponse)
def auth_me(request: Request, claims: dict = Depends(local_principal)):
    return {"user": claims, "correlation_id": request.state.correlation_id, "expires_at": claims["exp"]}


@app.get("/internal/auth/session", dependencies=[Depends(
    require_service_auth_from_issuers("customer", "customer.session.resolve", ("analytics", "order", "catalog"))
)])
def internal_session(claims: dict = Depends(local_principal)):
    return claims


@app.get("/internal/auth/staff/{account_id}", dependencies=[Depends(require_service_auth_bound_to_path(
    "customer", "customer.staff.read", "order"
))])
def internal_staff(account_id: UUID):
    ident = str(account_id)
    db = database()
    account = db.accounts.find_one({"_id": ident}, {"_id": 1, "role": 1, "roles": 1})
    if not account:
        raise ApiError(404, "STAFF_NOT_FOUND", "Không tìm thấy nhân viên đủ điều kiện.")
    roles = normalize_account_roles(account)
    if "STAFF" not in roles:
        raise ApiError(404, "STAFF_NOT_FOUND", "Không tìm thấy nhân viên đủ điều kiện.")
    if "USER" in roles:
        profile = db.customers.find_one({"_id": ident}, {"account_status": 1}) or {}
        if profile.get("account_status") != "ACTIVE":
            raise ApiError(404, "STAFF_NOT_FOUND", "Không tìm thấy nhân viên đủ điều kiện.")
    return {"staff_id": ident}


@app.get("/internal/auth/admin", dependencies=[Depends(admin)])
def admin_session():
    return {"authorized": True}


@app.get("/internal/auth/admin-or-researcher")
def admin_or_researcher_session(claims: dict = Depends(principal)):
    if not (has_role(claims, "ADMIN") or has_role(claims, "RESEARCHER")):
        raise ApiError(403, "FORBIDDEN", "Trang này dành cho quản trị viên hoặc nhà nghiên cứu.")
    return {"authorized": True}


@app.get("/internal/auth/research", dependencies=[Depends(require_permission("research.read"))])
def research_session():
    return {"authorized": True}


@app.post("/api/admin/accounts/{account_id}/roles", dependencies=[Depends(mutation_origin)])
def change_account_role(account_id: str, payload: RoleChange, request: Request,
                        claims: dict = Depends(require_permission("identity.roles.manage"))):
    if account_id == claims["sub"]:
        raise ApiError(403, "FORBIDDEN", "Không thể tự cấp hoặc thu hồi role của chính mình.")

    db = database()
    result: dict = {}

    def write(session):
        account = db.accounts.find_one({"_id": account_id}, session=session)
        if not account:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy tài khoản.")
        before = normalize_account_roles(account)
        after, changed = apply_role_change(before, payload.role, payload.action)
        revoked_sessions = 0
        if changed:
            db.accounts.update_one({"_id": account_id}, {"$set": {"roles": after}}, session=session)
            db.identity_role_audit.insert_one({
                "_id": str(uuid4()),
                "actor_id": claims["sub"],
                "actor_role": claims["role"],
                "subject_id": account_id,
                "role": payload.role,
                "action": f"identity.role.{payload.action}",
                "roles_before": before,
                "roles_after": after,
                "reason": payload.reason,
                "occurred_at": now(),
                "correlation_id": request.state.correlation_id,
            }, session=session)
            revoked_sessions = db.sessions.delete_many({"account_id": account_id}, session=session).deleted_count
        result.update({"account_id": account_id, "roles": after, "changed": changed,
                       "revoked_sessions": revoked_sessions})

    with mongo().start_session() as session:
        session.with_transaction(write)
    request.state.actor_id = claims["sub"]
    request.state.actor_role = claims["role"]
    return result


@app.get("/api/admin/accounts/{account_id}/roles/audit", response_model=IdentityRoleAuditPage)
def account_role_audit(
    account_id: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    _claims: dict = Depends(require_permission("audit.read")),
):
    projection = {
        "_id": 1, "actor_id": 1, "actor_role": 1, "subject_id": 1,
        "role": 1, "action": 1, "roles_before": 1, "roles_after": 1,
        "reason": 1, "occurred_at": 1, "correlation_id": 1,
    }
    docs = database().identity_role_audit.find(
        {"subject_id": account_id}, projection
    ).sort([("occurred_at", -1), ("_id", -1)]).limit(limit)
    return {
        "items": [
            {
                "audit_id": str(doc["_id"]),
                **{key: doc[key] for key in projection if key != "_id" and key in doc},
            }
            for doc in docs
        ]
    }


@app.get("/internal/customers/{customer_id}/addresses/{address_id}", response_model=Address,
         dependencies=[Depends(require_service_auth_bound_to_path(
             "customer", "customer.address.read", "order", ("customer_id", "address_id")
         ))])
def checkout_address(customer_id: str, address_id: str):
    doc = database().addresses.find_one({"_id": address_id, "customer_id": customer_id})
    if not doc:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy địa chỉ giao hàng.")
    return public(doc)


@app.get("/api/user/me", response_model=Profile)
def profile(claims: dict = Depends(customer)):
    return public(ensure_customer(claims))


@app.patch("/api/user/me", response_model=Profile, dependencies=[Depends(mutation_origin)])
def update_profile(payload: ProfilePatch, claims: dict = Depends(customer)):
    ensure_customer(claims)
    doc = database().customers.find_one_and_update({"_id": claims["sub"]}, {"$set": payload.model_dump()},
                                                   return_document=ReturnDocument.AFTER)
    return public(doc)


@app.get("/api/user/me/addresses", response_model=list[Address])
def addresses(claims: dict = Depends(customer)):
    return [public(doc) for doc in database().addresses.find({"customer_id": claims["sub"]}).sort("created_at", 1)]


@app.post("/api/user/me/addresses", response_model=Address, status_code=201, dependencies=[Depends(mutation_origin)])
def create_address(payload: AddressInput, claims: dict = Depends(customer)):
    ident = str(uuid4())
    doc = {"_id": ident, "address_id": ident, "customer_id": claims["sub"], "created_at": now(), **payload.model_dump()}
    database().addresses.insert_one(doc)
    return public(doc)


@app.patch("/api/user/me/addresses/{ident}", response_model=Address, dependencies=[Depends(mutation_origin)])
def update_address(ident: str, payload: AddressInput, claims: dict = Depends(customer)):
    doc = database().addresses.find_one_and_update(
        {"_id": ident, "customer_id": claims["sub"]}, {"$set": payload.model_dump()}, return_document=ReturnDocument.AFTER,
    )
    if not doc:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy địa chỉ.")
    return public(doc)


@app.delete("/api/user/me/addresses/{ident}", status_code=204, dependencies=[Depends(mutation_origin)])
def delete_address(ident: str, claims: dict = Depends(customer)):
    if not database().addresses.delete_one({"_id": ident, "customer_id": claims["sub"]}).deleted_count:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy địa chỉ.")


@app.get("/api/admin/customers", response_model=CustomersPage, dependencies=[Depends(admin)])
def customers(limit: Annotated[int, Query(ge=1, le=100)] = 24, cursor: Annotated[str, Query(max_length=2048)] = "",
              status: Literal["", "ACTIVE", "BLOCKED"] = "", page: PageNumber = None):
    offset = page_offset(page, limit, cursor)
    filters = {"account_status": status} if status else {}
    if cursor:
        value = decode_cursor(cursor)
        try:
            if value["scope"] != "customers" or value["status"] != status or value["limit"] != limit:
                raise ValueError
            last = datetime.fromisoformat(value["last"])
            filters["$or"] = [{"created_at": {"$lt": last}}, {"created_at": last, "_id": {"$lt": value["id"]}}]
        except (ValueError, KeyError, TypeError) as exc:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc
    collection = database().customers
    total = collection.count_documents(filters) if page is not None else None
    docs = []
    if total is None or offset < total:
        docs = list(collection.find(filters).sort([("created_at", -1), ("_id", -1)]).skip(offset).limit(limit + 1))
    more = len(docs) > limit
    items = docs[:limit]
    token = encode_cursor({"scope": "customers", "status": status, "limit": limit,
                           "last": items[-1]["created_at"].isoformat(), "id": items[-1]["_id"]}) if more else None
    account_ids = [doc["_id"] for doc in items]
    accounts = {
        account["_id"]: account
        for account in database().accounts.find(
            {"_id": {"$in": account_ids}}, {"_id": 1, "role": 1, "roles": 1}
        )
    }
    return {
        "items": [
            {
                **public(doc),
                "roles": normalize_account_roles(accounts[doc["_id"]]) if doc["_id"] in accounts else [],
                "identity_account_present": doc["_id"] in accounts,
            }
            for doc in items
        ],
        "has_more": more,
        "next_cursor": token,
        "total_matching": total,
    }
