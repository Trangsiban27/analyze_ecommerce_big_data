from typing import Literal

PriceBand = Literal["under_50", "50_to_100", "100_to_200", "200_plus"]
PRICE_BANDS = {
    "under_50": (0, 5_000),
    "50_to_100": (5_000, 10_000),
    "100_to_200": (10_000, 20_000),
    "200_plus": (20_000, None),
}


def price_band_for(price_minor: int) -> str:
    for band, (lower, upper) in PRICE_BANDS.items():
        if price_minor >= lower and (upper is None or price_minor < upper):
            return band
    raise ValueError(f"Invalid price in centavos: {price_minor}")


def facet_manifest_id(revision: int) -> str:
    return f"price_facets:v1:{revision}"


def facet_scope_id(batch: str, category_id: str, seller_id: str) -> dict[str, str]:
    return {"batch": batch, "category_id": category_id, "seller_id": seller_id}
