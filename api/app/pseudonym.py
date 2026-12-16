"""Dataset-scoped pseudonymous references for Olist research views."""

from __future__ import annotations

import hashlib
import hmac


MIN_PSEUDONYM_SECRET_BYTES = 32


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
