"""MongoDB validation rules for the immutable Olist raw collections."""

from __future__ import annotations

from typing import Any


STRING_OR_NULL = ["string", "null"]
NUMBER_OR_NULL = ["double", "int", "long", "decimal", "null"]
INTEGER_OR_NULL = ["int", "long", "null"]
DATE_OR_NULL = ["date", "null"]


RAW_VALIDATORS: dict[str, dict[str, Any]] = {
    "orders": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["_id", "order_id", "order_status", "items", "payments", "reviews", "timestamps"],
            "properties": {
                "_id": {"bsonType": "string"},
                "order_id": {"bsonType": "string"},
                "customer_id": {"bsonType": STRING_OR_NULL},
                "customer": {
                    "bsonType": ["object", "null"],
                    "properties": {
                        "customer_id": {"bsonType": STRING_OR_NULL},
                        "customer_unique_id": {"bsonType": STRING_OR_NULL},
                        "zip_code_prefix": {"bsonType": STRING_OR_NULL},
                        "city": {"bsonType": STRING_OR_NULL},
                        "state": {"bsonType": STRING_OR_NULL},
                    },
                },
                "order_status": {"bsonType": STRING_OR_NULL},
                "items": {
                    "bsonType": "array",
                    "items": {
                        "bsonType": "object",
                        "required": ["order_item_id", "product_id", "seller_id", "price", "freight_value"],
                        "properties": {
                            "order_item_id": {"bsonType": INTEGER_OR_NULL},
                            "product_id": {"bsonType": STRING_OR_NULL},
                            "seller_id": {"bsonType": STRING_OR_NULL},
                            "shipping_limit_date": {"bsonType": DATE_OR_NULL},
                            "price": {"bsonType": NUMBER_OR_NULL},
                            "freight_value": {"bsonType": NUMBER_OR_NULL},
                        },
                    },
                },
                "payments": {
                    "bsonType": "array",
                    "items": {
                        "bsonType": "object",
                        "required": ["payment_sequential", "payment_type", "payment_installments", "payment_value"],
                        "properties": {
                            "payment_sequential": {"bsonType": INTEGER_OR_NULL},
                            "payment_type": {"bsonType": STRING_OR_NULL},
                            "payment_installments": {"bsonType": INTEGER_OR_NULL},
                            "payment_value": {"bsonType": NUMBER_OR_NULL},
                        },
                    },
                },
                "reviews": {
                    "bsonType": "array",
                    "items": {
                        "bsonType": "object",
                        "required": ["review_id", "review_score", "comment_title", "comment_message", "creation_date", "answer_timestamp"],
                        "properties": {
                            "review_id": {"bsonType": STRING_OR_NULL},
                            "review_score": {"bsonType": INTEGER_OR_NULL},
                            "comment_title": {"bsonType": STRING_OR_NULL},
                            "comment_message": {"bsonType": STRING_OR_NULL},
                            "creation_date": {"bsonType": DATE_OR_NULL},
                            "answer_timestamp": {"bsonType": DATE_OR_NULL},
                        },
                    },
                },
                "timestamps": {
                    "bsonType": "object",
                    "required": ["purchase", "approved", "delivered_carrier", "delivered_customer", "estimated_delivery"],
                    "properties": {
                        "purchase": {"bsonType": DATE_OR_NULL},
                        "approved": {"bsonType": DATE_OR_NULL},
                        "delivered_carrier": {"bsonType": DATE_OR_NULL},
                        "delivered_customer": {"bsonType": DATE_OR_NULL},
                        "estimated_delivery": {"bsonType": DATE_OR_NULL},
                    },
                },
                "data_version": {"bsonType": "string"},
                "source_run_id": {"bsonType": "string"},
            },
        }
    },
    "products": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["_id", "product_id", "category", "name_length", "description_length", "photos_qty", "weight_g", "length_cm", "height_cm", "width_cm"],
            "properties": {
                "_id": {"bsonType": "string"},
                "product_id": {"bsonType": "string"},
                "category": {
                    "bsonType": ["object", "null"],
                    "properties": {
                        "name_pt": {"bsonType": STRING_OR_NULL},
                        "name_en": {"bsonType": STRING_OR_NULL},
                    },
                },
                "name_length": {"bsonType": INTEGER_OR_NULL},
                "description_length": {"bsonType": INTEGER_OR_NULL},
                "photos_qty": {"bsonType": INTEGER_OR_NULL},
                "weight_g": {"bsonType": INTEGER_OR_NULL},
                "length_cm": {"bsonType": INTEGER_OR_NULL},
                "height_cm": {"bsonType": INTEGER_OR_NULL},
                "width_cm": {"bsonType": INTEGER_OR_NULL},
                "data_version": {"bsonType": "string"},
                "source_run_id": {"bsonType": "string"},
            },
        }
    },
    "sellers": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["_id", "seller_id", "zip_code_prefix", "city", "state"],
            "properties": {
                "_id": {"bsonType": "string"},
                "seller_id": {"bsonType": "string"},
                "zip_code_prefix": {"bsonType": STRING_OR_NULL},
                "city": {"bsonType": STRING_OR_NULL},
                "state": {"bsonType": STRING_OR_NULL},
                "data_version": {"bsonType": "string"},
                "source_run_id": {"bsonType": "string"},
            },
        }
    },
    "geo_zip": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["_id", "zip_code_prefix", "source_rows", "coordinate_count", "location", "latitude_range", "longitude_range", "city", "state"],
            "properties": {
                "_id": {"bsonType": "string"},
                "zip_code_prefix": {"bsonType": "string"},
                "source_rows": {"bsonType": ["int", "long"]},
                "coordinate_count": {"bsonType": ["int", "long"]},
                "location": {
                    "bsonType": ["object", "null"],
                    "required": ["type", "coordinates"],
                    "properties": {
                        "type": {"bsonType": "string", "enum": ["Point"]},
                        "coordinates": {
                            "bsonType": "array",
                            "minItems": 2,
                            "maxItems": 2,
                            "items": {"bsonType": ["double", "int", "long", "decimal"]},
                        },
                    },
                },
                "latitude_range": {"bsonType": "array", "minItems": 2, "maxItems": 2, "items": {"bsonType": NUMBER_OR_NULL}},
                "longitude_range": {"bsonType": "array", "minItems": 2, "maxItems": 2, "items": {"bsonType": NUMBER_OR_NULL}},
                "city": {"bsonType": STRING_OR_NULL},
                "state": {"bsonType": STRING_OR_NULL},
                "data_version": {"bsonType": "string"},
                "source_run_id": {"bsonType": "string"},
            },
        }
    },
    "geolocation_raw": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["zip_code_prefix", "lat", "lng", "city", "state"],
            "properties": {
                "_id": {"bsonType": "objectId"},
                "zip_code_prefix": {"bsonType": STRING_OR_NULL},
                "lat": {"bsonType": NUMBER_OR_NULL},
                "lng": {"bsonType": NUMBER_OR_NULL},
                "city": {"bsonType": STRING_OR_NULL},
                "state": {"bsonType": STRING_OR_NULL},
                "data_version": {"bsonType": "string"},
                "source_run_id": {"bsonType": "string"},
            },
        }
    },
}

UNIQUE_CATALOG_KEYS = {
    "products": ("product_id", "product_id_unique"),
    "sellers": ("seller_id", "seller_id_unique"),
}


def create_validated_collections(database: Any, names: tuple[str, ...]) -> None:
    """Create loader targets with strict validators before inserting raw rows."""
    for name in names:
        database.create_collection(
            name,
            validator=RAW_VALIDATORS[name],
            validationLevel="strict",
            validationAction="error",
        )


def apply_validators(database: Any, names: tuple[str, ...] | None = None) -> None:
    """Attach strict validators to existing raw collections without rewriting data."""
    targets = names or tuple(RAW_VALIDATORS)
    existing = set(database.list_collection_names())
    for name in targets:
        if name not in existing:
            raise RuntimeError(f"Required raw collection is missing: {name}")
        database.command(
            "collMod",
            name,
            validator=RAW_VALIDATORS[name],
            validationLevel="strict",
            validationAction="error",
        )


def ensure_unique_catalog_key_indexes(database: Any) -> None:
    """Enforce the source business keys in addition to each document's _id."""
    for collection_name, (field_name, index_name) in UNIQUE_CATALOG_KEYS.items():
        database[collection_name].create_index(
            [(field_name, 1)],
            unique=True,
            name=index_name,
        )
