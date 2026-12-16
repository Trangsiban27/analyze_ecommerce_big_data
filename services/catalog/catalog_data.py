from pymongo import ASCENDING, DESCENDING

NEWEST = [("published_at", DESCENDING), ("_id", DESCENDING)]
PRICE = [("price_minor", ASCENDING), ("_id", ASCENDING)]
NAME = [("name_normalized", ASCENDING), ("_id", ASCENDING)]
FILTERS = ((), ("category_id",), ("seller_id",), ("category_id", "seller_id"))


def init_catalog(db):
    for label, suffix, prefixes in (
        ("newest", NEWEST, FILTERS),
        ("price", PRICE, (("category_id",), ("category_id", "seller_id"))),
        ("name", NAME, FILTERS),
        ("offers", PRICE, (("product_id",),)),
    ):
        for fields in prefixes:
            db.catalog_listings.create_index(
                [(field, ASCENDING) for field in fields] + suffix,
                name="_".join((label, *fields)),
                partialFilterExpression={"visible": True},
            )
    db.offers.create_index([("product_id", ASCENDING), ("seller_id", ASCENDING)], unique=True)
    db.catalog_listings.create_index(NEWEST, name="admin_newest")
    db.catalog_audit_events.create_index(
        [("resource_type", ASCENDING), ("resource_id", ASCENDING), ("occurred_at", DESCENDING)],
        name="catalog_audit_resource_time",
    )
    db.catalog_audit_events.create_index(
        [("resource_type", ASCENDING), ("product_id", ASCENDING), ("occurred_at", DESCENDING), ("_id", DESCENDING)],
        name="catalog_audit_product_time",
    )
    db.catalog_meta.update_one({"_id": "revision"}, {"$setOnInsert": {"value": 0}}, upsert=True)
