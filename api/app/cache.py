"""Redis cache-aside helper with versioned keys, stampede lock, and fallback."""

from __future__ import annotations

import asyncio
import hashlib
from collections import defaultdict
from typing import Any, Awaitable, Callable

import orjson
from redis.asyncio import Redis
from redis.exceptions import RedisError


class CacheService:
    """Cache-aside wrapper that degrades cleanly when Redis is unavailable."""

    def __init__(self, redis_url: str, data_version: str = "1") -> None:
        self.redis_url = redis_url
        self.data_version = data_version
        self.client: Redis | None = None
        self.stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"hits": 0, "misses": 0, "bypassed": 0, "errors": 0}
        )

    async def connect(self) -> None:
        if self.client is None and self.redis_url:
            self.client = Redis.from_url(
                self.redis_url,
                decode_responses=False,
                socket_connect_timeout=0.5,
                socket_timeout=1.0,
            )

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def ping(self) -> bool:
        if self.client is None:
            return False
        try:
            return bool(await self.client.ping())
        except (RedisError, OSError):
            return False

    def build_key(self, namespace: str, params: dict[str, Any] | None = None) -> str:
        payload = orjson.dumps(params or {}, option=orjson.OPT_SORT_KEYS)
        digest = hashlib.sha256(payload).hexdigest()[:16]
        return f"olist:v{self.data_version}:{namespace}:{digest}"

    async def get_or_set(
        self,
        namespace: str,
        params: dict[str, Any] | None,
        ttl_seconds: int,
        loader: Callable[[], Awaitable[Any]],
    ) -> tuple[Any, bool]:
        """Return (payload, cache_hit). Bypass Redis silently on errors."""
        if self.client is None:
            self.stats[namespace]["bypassed"] += 1
            return await loader(), False

        key = self.build_key(namespace, params)
        lock_key = f"{key}:lock"
        try:
            cached = await self.client.get(key)
            if cached is not None:
                self.stats[namespace]["hits"] += 1
                return orjson.loads(cached), True

            self.stats[namespace]["misses"] += 1
            acquired = await self.client.set(lock_key, b"1", nx=True, ex=15)
            if not acquired:
                for _ in range(5):
                    await asyncio.sleep(0.06)
                    retry = await self.client.get(key)
                    if retry is not None:
                        return orjson.loads(retry), True

            value = await loader()
            try:
                encoded = orjson.dumps(value)
                await self.client.set(key, encoded, ex=ttl_seconds)
            finally:
                if acquired:
                    await self.client.delete(lock_key)
            return value, False
        except (RedisError, OSError):
            self.stats[namespace]["errors"] += 1
            self.stats[namespace]["bypassed"] += 1
            return await loader(), False

    def snapshot_stats(self) -> dict[str, Any]:
        totals = {"hits": 0, "misses": 0, "bypassed": 0, "errors": 0}
        by_namespace: dict[str, dict[str, int]] = {}
        for ns, counts in sorted(self.stats.items()):
            by_namespace[ns] = dict(counts)
            for k in totals:
                totals[k] += counts[k]
        total_reads = totals["hits"] + totals["misses"]
        hit_rate = (totals["hits"] / total_reads) if total_reads else 0.0
        return {
            "data_version": self.data_version,
            "totals": totals,
            "hit_rate": round(hit_rate, 4),
            "by_namespace": by_namespace,
        }
