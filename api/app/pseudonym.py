"""Dataset-scoped pseudonymous references for Olist research views."""

from __future__ import annotations

import hashlib
import hmac
import base64
import json

from cryptography.fernet import Fernet, InvalidToken


MIN_PSEUDONYM_SECRET_BYTES = 32
ORDER_DETAIL_REFERENCE_TTL_SECONDS = 7 * 24 * 60 * 60


def validate_pseudonym_config(secret: str, namespace: str) -> None:
    if len(secret.encode("utf-8")) < MIN_PSEUDONYM_SECRET_BYTES:
        raise ValueError("Research pseudonymization is not configured with a strong secret.")
    if not namespace.strip() or len(namespace) > 128:
        raise ValueError("Research pseudonym namespace is not configured.")


def pseudonym_key_id(secret: str) -> str:
    """Return a non-secret cache discriminator that changes when the key rotates."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def order_reference(
    order_id: str,
    *,
    source: str,
    namespace: str,
    secret: str,
) -> str:
    """Create a stable, source- and dataset-scoped pseudonymous order reference."""
    validate_pseudonym_config(secret, namespace)
    message = "\0".join(("olist-research-order-ref:v1", namespace, source, order_id)).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"ord_{digest[:32]}"


def _order_detail_cipher(secret: str, namespace: str) -> Fernet:
    validate_pseudonym_config(secret, namespace)
    key_material = hashlib.sha256(
        b"olist-research-order-detail:v1\0"
        + namespace.encode("utf-8")
        + b"\0"
        + secret.encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def order_detail_reference(
    order_id: str,
    *,
    source: str,
    data_version: str,
    namespace: str,
    secret: str,
    key_namespace: str | None = None,
) -> str:
    """Issue a short-lived encrypted route token without exposing the source order ID."""
    if not all(isinstance(value, str) and value for value in (order_id, source, data_version)):
        raise ValueError("Order detail reference requires complete source identity.")
    payload = json.dumps(
        {
            "v": 1,
            "order_id": order_id,
            "source": source,
            "data_version": data_version,
            "namespace": namespace,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return _order_detail_cipher(secret, key_namespace or namespace).encrypt(payload).decode("ascii")


def decode_order_detail_reference(
    token: str,
    *,
    key_namespace: str,
    secret: str,
) -> dict[str, str]:
    """Verify and decrypt a recent order reference using the configured root namespace."""
    try:
        payload = _order_detail_cipher(secret, key_namespace).decrypt(
            token.encode("ascii"), ttl=ORDER_DETAIL_REFERENCE_TTL_SECONDS
        )
        record = json.loads(payload)
    except (InvalidToken, UnicodeEncodeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Order detail reference is invalid or expired.") from exc
    if (
        not isinstance(record, dict)
        or record.get("v") != 1
        or not all(
            isinstance(record.get(key), str) and record[key]
            for key in ("order_id", "source", "data_version", "namespace")
        )
    ):
        raise ValueError("Order detail reference is invalid or expired.")
    return {key: record[key] for key in ("order_id", "source", "data_version", "namespace")}
