"""Catalog operations used by Order. Inventory writes stay in the Catalog database."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from commerce import (ApiError, database, mongo, now, require_service_auth,
                      require_service_auth_bound_to_path, service_resource_digest,
                      verify_service_resource_claims)

router = APIRouter(prefix="/internal", tags=["checkout"])
Sku = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]


class OfferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skus: list[Sku] = Field(min_length=1, max_length=50)


class CheckoutOffer(BaseModel):
    sku: str
    name: str
    product_id: str
    seller_id: str
    seller_state: str
    price_minor: int
    price_version: int
    available: int


class ReservationLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: Sku
    qty: int = Field(ge=1, le=99, strict=True)
    price_minor: int = Field(ge=0, strict=True)
    price_version: int = Field(ge=1, strict=True)


class ReservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: UUID
    items: list[ReservationLine] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_skus(self):
        if len({item.sku for item in self.items}) != len(self.items):
            raise ValueError("Each SKU must occur once.")
        return self


class ReservationResult(BaseModel):
    status: Literal["RESERVED", "CONSUMED", "RELEASED", "RESTORED", "REJECTED"]
    reason: str | None = None


@router.post("/checkout/offers", response_model=list[CheckoutOffer])
def checkout_offers(payload: OfferRequest,
                    claims: dict = Depends(require_service_auth("catalog", "catalog.checkout.offers.read"))):
    skus = sorted(payload.skus)
    verify_service_resource_claims(claims, {"skus_sha256": service_resource_digest(skus)})
    db = database()
    stock = {doc["_id"]: doc for doc in db.inventory.find({"_id": {"$in": skus}})}
    return [
        {"sku": doc["_id"], "product_id": doc["product_id"], "seller_id": doc["seller_id"],
         "seller_state": doc["seller_state"],
         "name": doc["name"], "price_minor": doc["price_minor"], "price_version": doc.get("price_version", 1),
         "available": max(stock[doc["_id"]]["on_hand"] - stock[doc["_id"]]["reserved"], 0)
         if doc["_id"] in stock else 0}
        for doc in db.offers.find({"_id": {"$in": skus}, "visible": True})
    ]


def rejection(db, session, items):
    skus = [item["sku"] for item in items]
    offers = {
        doc["_id"]: doc for doc in db.offers.find({"_id": {"$in": skus}, "visible": True}, session=session)
    }
    stock = {doc["_id"]: doc for doc in db.inventory.find({"_id": {"$in": skus}}, session=session)}
    for item in items:
        offer = offers.get(item["sku"])
        if (offer is None or offer["price_minor"] != item["price_minor"]
                or offer.get("price_version", 1) != item["price_version"]):
            return "OFFER_CHANGED"
        row = stock.get(item["sku"])
        if row is None or row["on_hand"] - row["reserved"] < item["qty"]:
            return "STOCK_UNAVAILABLE"
    return None


@router.post("/reservations", response_model=ReservationResult)
def reserve(payload: ReservationRequest,
            claims: dict = Depends(require_service_auth("catalog", "catalog.inventory.reservation.create"))):
    order_id = str(payload.order_id)
    items = sorted((item.model_dump() for item in payload.items), key=lambda item: item["sku"])
    verify_service_resource_claims(claims, {
        "order_id": order_id,
        "items_sha256": service_resource_digest(items),
    })
    db = database()

    def write(session):
        previous = db.reservations.find_one({"_id": order_id}, session=session)
        if previous:
            if previous["items"] != items:
                raise ApiError(409, "RESERVATION_CONFLICT", "Lượt giữ tồn không khớp với đơn.")
            return previous
        reason = rejection(db, session, items)
        if not reason:
            for item in items:
                db.inventory.update_one({"_id": item["sku"]}, {"$inc": {"reserved": item["qty"]}}, session=session)
        result = {"_id": order_id, "items": items, "status": "REJECTED" if reason else "RESERVED",
                  "reason": reason, "updated_at": now()}
        db.reservations.insert_one(result, session=session)
        return result

    with mongo().start_session() as session:
        return session.with_transaction(write)


def _update_reservation(order_id: UUID, action: Literal["consume", "release", "restore"]):
    db = database()
    initial, final = {
        "consume": ("RESERVED", "CONSUMED"),
        "release": ("RESERVED", "RELEASED"),
        "restore": ("CONSUMED", "RESTORED"),
    }[action]

    def write(session):
        reservation = db.reservations.find_one({"_id": str(order_id)}, session=session)
        if not reservation:
            raise ApiError(404, "RESERVATION_NOT_FOUND", "Không tìm thấy lượt giữ tồn.")
        if reservation["status"] == final:
            return reservation
        if reservation["status"] != initial:
            raise ApiError(409, "RESERVATION_CONFLICT", "Trạng thái lượt giữ tồn không hợp lệ.")
        for item in reservation["items"]:
            qty = item["qty"]
            filters = {"_id": item["sku"]}
            if action != "restore":
                filters["reserved"] = {"$gte": qty}
            if action == "consume":
                filters["on_hand"] = {"$gte": qty}
            increments = {
                "consume": {"on_hand": -qty, "reserved": -qty},
                "release": {"reserved": -qty},
                "restore": {"on_hand": qty},
            }[action]
            result = db.inventory.update_one(filters, {"$inc": increments}, session=session)
            if result.modified_count != 1:
                raise ApiError(409, "INVENTORY_INCONSISTENT", "Cần đối soát số lượng tồn kho.")
        changes = {"status": final, "updated_at": now()}
        db.reservations.update_one({"_id": str(order_id)}, {"$set": changes}, session=session)
        return {**reservation, **changes}

    with mongo().start_session() as session:
        return session.with_transaction(write)


@router.post("/reservations/{order_id}/consume", response_model=ReservationResult,
             dependencies=[Depends(require_service_auth_bound_to_path(
                 "catalog", "catalog.inventory.reservation.consume", "order"
             ))])
def consume_reservation(order_id: UUID):
    return _update_reservation(order_id, "consume")


@router.post("/reservations/{order_id}/release", response_model=ReservationResult,
             dependencies=[Depends(require_service_auth_bound_to_path(
                 "catalog", "catalog.inventory.reservation.release", "order"
             ))])
def release_reservation(order_id: UUID):
    return _update_reservation(order_id, "release")


@router.post("/reservations/{order_id}/restore", response_model=ReservationResult,
             dependencies=[Depends(require_service_auth_bound_to_path(
                 "catalog", "catalog.inventory.reservation.restore", "order"
             ))])
def restore_reservation(order_id: UUID):
    return _update_reservation(order_id, "restore")
