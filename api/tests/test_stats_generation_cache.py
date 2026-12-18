"""Source-generation cache isolation for W1 overview and timeseries routes."""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from pathlib import Path
from typing import Any

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.cache import CacheService
from app.routers import stats


@pytest.mark.parametrize("endpoint", ["overview", "timeseries"])
def test_stats_cache_misses_and_loads_from_the_pinned_source_generation(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    generations = [
        {"cache_identity": "olist-approved:run-1", "data_version": "reused-version"},
        {"cache_identity": "olist-approved:run-1", "data_version": "reused-version"},
        {"cache_identity": "olist-approved:run-2", "data_version": "reused-version"},
        {"cache_identity": "olist-approved:run-2", "data_version": "reused-version"},
    ]
    resolved: list[str] = []
    loaded: list[str] = []

    async def resolve_context(_db: Any, _source: str | None = None) -> dict[str, str]:
        context = generations[len(resolved)]
        resolved.append(context["cache_identity"])
        return context

    async def load_stats(_db: Any, **kwargs: Any) -> dict[str, Any]:
        context = kwargs.get("source_context")
        assert isinstance(context, dict)
        identity = context["cache_identity"]
        loaded.append(identity)
        generation_count = 1 if identity.endswith("run-1") else 2
        if endpoint == "overview":
            return {
                "source": "orders",
                "feature_collection": "orders_view",
                "order_count": generation_count * 100,
            }
        return {
            "source": "orders",
            "granularity": "month",
            "points": [{
                "period": f"generation-{generation_count}",
                "order_count": generation_count * 100,
                "revenue": 0.0,
            }],
        }

    monkeypatch.setattr(stats, "resolve_approved_source_context", resolve_context)
    loader_name = "fetch_overview_kpis" if endpoint == "overview" else "fetch_timeseries"
    monkeypatch.setattr(stats, loader_name, load_stats)
    cache = CacheService("", data_version="1", mode="memory")
    settings = SimpleNamespace(mongo_max_time_ms=10_000)

    async def request() -> dict[str, Any]:
        common = {
            "source": "orders",
            "date_from": None,
            "date_to": None,
            "state": None,
            "category": None,
            "db": object(),
            "cache": cache,
            "settings": settings,
        }
        if endpoint == "overview":
            return await stats.stats_overview(**common)
        return await stats.stats_timeseries(granularity="month", **common)

    async def scenario() -> list[dict[str, Any]]:
        return [await request() for _ in range(4)]

    responses = asyncio.run(scenario())

    assert [response["cached"] for response in responses] == [False, True, False, True]
    assert resolved == [
        "olist-approved:run-1",
        "olist-approved:run-1",
        "olist-approved:run-2",
        "olist-approved:run-2",
    ]
    assert loaded == ["olist-approved:run-1", "olist-approved:run-2"]
    assert [response["source_generation"] for response in responses] == [
        "olist-approved:run-1",
        "olist-approved:run-1",
        "olist-approved:run-2",
        "olist-approved:run-2",
    ]
    if endpoint == "overview":
        assert all(response["data_version"] == "reused-version" for response in responses)
        assert [response["order_count"] for response in responses] == [100, 100, 200, 200]
    else:
        assert [response["points"][0]["period"] for response in responses] == [
            "generation-1",
            "generation-1",
            "generation-2",
            "generation-2",
        ]
