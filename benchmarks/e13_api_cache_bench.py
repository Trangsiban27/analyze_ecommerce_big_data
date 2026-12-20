"""Experiment E13 (H9): API Cache Benchmark (`C0` off vs `C1` LRU memory vs `C2` Redis).

Runs concurrent `asyncio` + `httpx` workloads across 10, 50, and 100 concurrent users
against isolated temporary FastAPI/uvicorn instances configured with `CACHE_MODE=off`,
`CACHE_MODE=memory`, and `CACHE_MODE=redis` (cold & warm) without interrupting `:8000`.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import httpx
import numpy as np
from pymongo import MongoClient
from redis import Redis

BENCH_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BENCH_DIR.parent
DEFAULT_OUTPUT_PATH = PROJECT_DIR / "04_ml" / "output" / "api_benchmarks.json"

BENCH_DATA_VERSION = "bench_e13"

WEIGHTED_ROUTES: tuple[tuple[str, int], ...] = (
    ("/stats/overview", 3),
    ("/stats/timeseries?granularity=month", 2),
    ("/geo/overview", 2),
    ("/geo/grid?limit=200", 2),
    ("/orders?limit=25", 2),
    ("/sellers?min_orders=20&limit=25", 2),
    ("/stats/spark-sql", 1),
)


def expand_route_schedule(routes: Sequence[tuple[str, int]] = WEIGHTED_ROUTES) -> list[str]:
    expanded: list[str] = []
    for path, weight in routes:
        expanded.extend([path] * max(1, int(weight)))
    return expanded


def parse_user_levels(raw: str) -> list[int]:
    vals = [int(tok.strip()) for tok in raw.split(",") if tok.strip()]
    if not vals or any(v < 1 for v in vals):
        raise ValueError(f"Expected positive integer concurrency levels, got {raw!r}")
    return vals


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def summarize_latencies(
    latencies_ms: Sequence[float],
    *,
    total_requests: int,
    errors: int,
    elapsed_seconds: float,
) -> dict[str, Any]:
    arr = np.asarray(latencies_ms, dtype=np.float64) if latencies_ms else np.array([0.0])
    rps = (total_requests / elapsed_seconds) if elapsed_seconds > 0 else 0.0
    err_pct = (errors / total_requests * 100.0) if total_requests > 0 else 0.0
    return {
        "total_requests": int(total_requests),
        "errors": int(errors),
        "error_rate_pct": round(err_pct, 2),
        "elapsed_seconds": round(elapsed_seconds, 4),
        "rps": round(rps, 2),
        "mean_ms": round(float(np.mean(arr)), 2),
        "min_ms": round(float(np.min(arr)), 2),
        "p50_ms": round(float(np.percentile(arr, 50)), 2),
        "p95_ms": round(float(np.percentile(arr, 95)), 2),
        "p99_ms": round(float(np.percentile(arr, 99)), 2),
        "max_ms": round(float(np.max(arr)), 2),
    }


def flush_bench_redis_keys(redis_url: str, data_version: str = BENCH_DATA_VERSION) -> int:
    """Delete only isolated benchmark keys (`olist:v{data_version}:*`) from Redis."""
    client = Redis.from_url(redis_url, decode_responses=False, socket_timeout=2.0)
    try:
        pattern = f"olist:v{data_version}:*"
        keys = list(client.scan_iter(match=pattern, count=500))
        if keys:
            return int(client.delete(*keys))
        return 0
    finally:
        client.close()


async def _wait_for_health(base_url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_sec
    async with httpx.AsyncClient(base_url=base_url, timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                resp = await client.get("/health")
                if resp.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for temporary API server at {base_url}")


async def _fetch_cache_stats(client: httpx.AsyncClient) -> dict[str, Any]:
    resp = await client.get("/system/cache-stats")
    resp.raise_for_status()
    return dict(resp.json())


def _bearer_headers(bearer_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {bearer_token}"}


async def _prime_routes(base_url: str, routes: Sequence[str], bearer_token: str) -> None:
    unique_routes = list(dict.fromkeys(routes))
    async with httpx.AsyncClient(
        base_url=base_url, timeout=30.0, headers=_bearer_headers(bearer_token)
    ) as client:
        for path in unique_routes:
            resp = await client.get(path)
            if resp.status_code >= 400:
                detail = resp.text.replace("\n", " ")[:300]
                raise RuntimeError(
                    f"Route priming failed for {path}: HTTP {resp.status_code}: {detail}"
                )


async def run_load_burst(
    base_url: str,
    *,
    concurrency: int,
    total_requests: int,
    routes: Sequence[str],
    bearer_token: str,
) -> dict[str, Any]:
    """Execute `total_requests` across `concurrency` async workers and compute stats."""
    limits = httpx.Limits(
        max_connections=max(20, concurrency + 20),
        max_keepalive_connections=max(20, concurrency + 20),
    )
    async with httpx.AsyncClient(
        base_url=base_url,
        limits=limits,
        timeout=30.0,
        headers=_bearer_headers(bearer_token),
    ) as client:
        stats_before = await _fetch_cache_stats(client)

        sem = asyncio.Semaphore(concurrency)
        latencies_ms: list[float] = []
        errors = 0

        async def _one_request(idx: int) -> None:
            nonlocal errors
            path = routes[idx % len(routes)]
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    if resp.status_code >= 400:
                        errors += 1
                except httpx.HTTPError:
                    errors += 1
                finally:
                    latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_wall0 = time.perf_counter()
        await asyncio.gather(*(_one_request(i) for i in range(total_requests)))
        wall_sec = time.perf_counter() - t_wall0

        stats_after = await _fetch_cache_stats(client)

    tot_before = stats_before.get("totals", {})
    tot_after = stats_after.get("totals", {})
    d_hits = max(0, int(tot_after.get("hits", 0)) - int(tot_before.get("hits", 0)))
    d_misses = max(0, int(tot_after.get("misses", 0)) - int(tot_before.get("misses", 0)))
    d_bypassed = max(0, int(tot_after.get("bypassed", 0)) - int(tot_before.get("bypassed", 0)))
    d_reads = d_hits + d_misses
    hit_rate = round(d_hits / d_reads, 4) if d_reads > 0 else 0.0

    summary = summarize_latencies(
        latencies_ms,
        total_requests=total_requests,
        errors=errors,
        elapsed_seconds=wall_sec,
    )
    summary.update(
        {
            "cache_hits": d_hits,
            "cache_misses": d_misses,
            "cache_bypassed": d_bypassed,
            "cache_hit_rate": hit_rate,
        }
    )
    return summary


def _start_temp_uvicorn(
    *,
    port: int,
    cache_mode: str,
    mongo_uri: str,
    database: str,
    redis_url: str,
    auth_token_secret: str,
) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env.update(
        {
            "MONGO_URI": mongo_uri,
            "MONGO_DATABASE": database,
            "REDIS_URL": redis_url,
            "CACHE_MODE": cache_mode,
            "DATA_VERSION": BENCH_DATA_VERSION,
            # Isolated loopback-only server; never use a production identity token.
            "APP_ENV": "test",
            "AUTH_DEMO_ENABLED": "true",
            "AUTH_TOKEN_SECRET": auth_token_secret,
            "COMMERCE_AUTH_INTERNAL_URL": "",
            "PYTHONPATH": f"{PROJECT_DIR}{os.pathsep}{PROJECT_DIR / 'api'}",
        }
    )
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]
    return subprocess.Popen(
        cmd,
        cwd=str(PROJECT_DIR / "api"),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _make_benchmark_token(secret: str) -> str:
    """Sign a short-lived ADMIN+RESEARCHER token for the isolated benchmark API."""
    now = int(time.time())
    claims = {
        "sub": "e13-local-benchmark",
        "email": "e13-local-benchmark@localhost",
        "name": "E13 isolated benchmark",
        "role": "ADMIN",
        "roles": ["ADMIN", "RESEARCHER"],
        "account_status": "ACTIVE",
        "customer_state": "SP",
        "iat": now,
        "exp": now + 3600,
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    signature = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    return f"{encoded}.{encoded_signature}"


def compute_h9_summary(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize C0 vs C1 vs C2_cold vs C2_warm speedups and H9 validation."""
    by_mode_users = {(str(r["regime"]), int(r["concurrent_users"])): r for r in runs}
    users = sorted({int(r["concurrent_users"]) for r in runs})
    max_u = max(users) if users else 100

    c0_max = by_mode_users.get(("C0_off", max_u), {})
    c1_max = by_mode_users.get(("C1_memory", max_u), {})
    c2_warm_max = by_mode_users.get(("C2_redis_warm", max_u), {})
    c2_cold_max = by_mode_users.get(("C2_redis_cold", max_u), {})

    speedup_c2_vs_c0 = (
        round(float(c2_warm_max["rps"]) / float(c0_max["rps"]), 2)
        if c0_max.get("rps") and c2_warm_max.get("rps")
        else None
    )
    speedup_c1_vs_c0 = (
        round(float(c1_max["rps"]) / float(c0_max["rps"]), 2)
        if c0_max.get("rps") and c1_max.get("rps")
        else None
    )
    p95_drop_pct = (
        round((1.0 - float(c2_warm_max["p95_ms"]) / float(c0_max["p95_ms"])) * 100.0, 2)
        if c0_max.get("p95_ms") and c2_warm_max.get("p95_ms")
        else None
    )
    h9_passed = bool(
        speedup_c2_vs_c0 is not None
        and speedup_c2_vs_c0 > 1.5
        and p95_drop_pct is not None
        and p95_drop_pct > 25.0
    )
    return {
        "user_levels": users,
        "max_concurrency": max_u,
        "c0_rps_at_max": c0_max.get("rps"),
        "c1_rps_at_max": c1_max.get("rps"),
        "c2_cold_rps_at_max": c2_cold_max.get("rps"),
        "c2_warm_rps_at_max": c2_warm_max.get("rps"),
        "c0_p95_ms_at_max": c0_max.get("p95_ms"),
        "c1_p95_ms_at_max": c1_max.get("p95_ms"),
        "c2_warm_p95_ms_at_max": c2_warm_max.get("p95_ms"),
        "speedup_c2_warm_vs_c0_rps": speedup_c2_vs_c0,
        "speedup_c1_vs_c0_rps": speedup_c1_vs_c0,
        "p95_latency_reduction_c2_vs_c0_pct": p95_drop_pct,
        "h9_passed": h9_passed,
        "h9_conclusion": (
            f"Tại {max_u} người dùng đồng thời, C2 (Redis warm) tăng thông lượng {speedup_c2_vs_c0}× "
            f"({c2_warm_max.get('rps')} vs {c0_max.get('rps')} RPS của C0) và giảm p95 latency {p95_drop_pct}% "
            f"({c2_warm_max.get('p95_ms')} ms vs {c0_max.get('p95_ms')} ms); C1 (LRU memory) đạt {c1_max.get('rps')} RPS."
        ),
    }


async def _run_benchmark_async(
    *,
    user_levels: Sequence[int],
    requests_multiplier: int,
    mongo_uri: str,
    database: str,
    redis_url: str,
    base_url: str | None,
    bearer_token: str,
    auth_token_secret: str,
    weighted_routes: Sequence[tuple[str, int]],
) -> list[dict[str, Any]]:
    routes = expand_route_schedule(weighted_routes)
    runs: list[dict[str, Any]] = []

    if base_url:
        await _wait_for_health(base_url)
        await _prime_routes(base_url, routes, bearer_token)
        for u in user_levels:
            n_req = max(60, u * requests_multiplier)
            metrics = await run_load_burst(
                base_url,
                concurrency=u,
                total_requests=n_req,
                routes=routes,
                bearer_token=bearer_token,
            )
            runs.append(
                {
                    "regime": "C2_redis_warm",
                    "cache_mode": "redis",
                    "label": "C2 Redis (Warm External)",
                    "concurrent_users": int(u),
                    **metrics,
                }
            )
        return runs

    regimes: list[tuple[str, str, str]] = [
        ("C0_off", "off", "C0 No Cache (CACHE_MODE=off)"),
        ("C1_memory", "memory", "C1 In-Process LRU (CACHE_MODE=memory)"),
        ("C2_redis", "redis", "C2 Redis Cache-Aside (CACHE_MODE=redis)"),
    ]

    for regime_id, mode, label in regimes:
        port = find_free_port()
        url = f"http://127.0.0.1:{port}"
        proc = _start_temp_uvicorn(
            port=port,
            cache_mode=mode,
            mongo_uri=mongo_uri,
            database=database,
            redis_url=redis_url,
            auth_token_secret=auth_token_secret,
        )
        try:
            await _wait_for_health(url)
            if mode == "memory":
                await _prime_routes(url, routes, bearer_token)

            if mode in ("off", "memory"):
                for u in user_levels:
                    n_req = max(60, u * requests_multiplier)
                    metrics = await run_load_burst(
                        url,
                        concurrency=u,
                        total_requests=n_req,
                        routes=routes,
                        bearer_token=bearer_token,
                    )
                    runs.append(
                        {
                            "regime": regime_id,
                            "cache_mode": mode,
                            "label": label,
                            "concurrent_users": int(u),
                            **metrics,
                        }
                    )
            else:
                # Measure C2 cold (flushed Redis) and C2 warm (populated Redis) at each user level
                for u in user_levels:
                    n_req = max(60, u * requests_multiplier)
                    flush_bench_redis_keys(redis_url)
                    cold_metrics = await run_load_burst(
                        url,
                        concurrency=u,
                        total_requests=n_req,
                        routes=routes,
                        bearer_token=bearer_token,
                    )
                    runs.append(
                        {
                            "regime": "C2_redis_cold",
                            "cache_mode": "redis",
                            "label": "C2 Redis Cold (Flushed + Stampede Lock)",
                            "concurrent_users": int(u),
                            **cold_metrics,
                        }
                    )
                    await _prime_routes(url, routes, bearer_token)
                    warm_metrics = await run_load_burst(
                        url,
                        concurrency=u,
                        total_requests=n_req,
                        routes=routes,
                        bearer_token=bearer_token,
                    )
                    runs.append(
                        {
                            "regime": "C2_redis_warm",
                            "cache_mode": "redis",
                            "label": "C2 Redis Warm (Cache Hit)",
                            "concurrent_users": int(u),
                            **warm_metrics,
                        }
                    )
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            if mode == "redis":
                flush_bench_redis_keys(redis_url)

    # Compute speedup vs C0 per user level
    c0_by_u = {int(r["concurrent_users"]): r for r in runs if r["regime"] == "C0_off"}
    for row in runs:
        base = c0_by_u.get(int(row["concurrent_users"]))
        if base and base.get("rps"):
            row["speedup_vs_c0_rps"] = round(float(row["rps"]) / float(base["rps"]), 2)
            row["p95_ratio_vs_c0"] = (
                round(float(row["p95_ms"]) / float(base["p95_ms"]), 3)
                if base.get("p95_ms")
                else None
            )
        else:
            row["speedup_vs_c0_rps"] = None
            row["p95_ratio_vs_c0"] = None

    return runs


def run_e13_benchmarks(
    *,
    user_levels: Sequence[int] = (10, 50, 100),
    requests_multiplier: int = 3,
    mongo_uri: str = "mongodb://127.0.0.1:27017",
    database: str = "olist",
    redis_url: str = "redis://127.0.0.1:6380/0",
    base_url: str | None = None,
    bearer_token: str | None = None,
    excluded_routes: Sequence[str] = (),
    output_path: Path = DEFAULT_OUTPUT_PATH,
    write_mongo: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    if dry_run:
        excluded = set(excluded_routes)
        return {
            "dry_run": True,
            "user_levels": list(user_levels),
            "regimes": ["C0_off", "C1_memory", "C2_redis_cold", "C2_redis_warm"],
            "routes": [r[0] for r in WEIGHTED_ROUTES if r[0].split("?", 1)[0] not in excluded],
            "excluded_routes": sorted(excluded),
        }

    excluded = set(excluded_routes)
    all_route_paths = {path.split("?", 1)[0] for path, _ in WEIGHTED_ROUTES}
    unknown_exclusions = excluded - all_route_paths
    if unknown_exclusions:
        raise ValueError(f"Unknown route exclusions: {sorted(unknown_exclusions)}")
    weighted_routes = tuple(
        (path, weight)
        for path, weight in WEIGHTED_ROUTES
        if path.split("?", 1)[0] not in excluded
    )
    if not weighted_routes:
        raise ValueError("Cannot benchmark with all routes excluded.")

    if base_url and not bearer_token:
        raise ValueError(
            "External API benchmarking requires E13_BEARER_TOKEN for the research routes."
        )

    auth_token_secret = secrets.token_urlsafe(48)
    effective_bearer_token = bearer_token or _make_benchmark_token(auth_token_secret)

    t0 = time.perf_counter()
    runs = asyncio.run(
        _run_benchmark_async(
            user_levels=user_levels,
            requests_multiplier=requests_multiplier,
            mongo_uri=mongo_uri,
            database=database,
            redis_url=redis_url,
            base_url=base_url,
            bearer_token=effective_bearer_token,
            auth_token_secret=auth_token_secret,
            weighted_routes=weighted_routes,
        )
    )
    summary = compute_h9_summary(runs)
    summary["h9_thresholds_passed_on_included_routes"] = summary["h9_passed"]
    summary["coverage_complete"] = not excluded
    if excluded:
        summary["h9_passed"] = False
        summary["h9_status"] = "PARTIAL_ROUTE_COVERAGE"
    else:
        summary["h9_status"] = "PASS" if summary["h9_passed"] else "FAIL"
    payload = {
        "_id": "e13_api_cache_bench",
        "experiment": "E13",
        "hypothesis": "H9",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "user_levels": [int(u) for u in user_levels],
        "requests_multiplier": int(requests_multiplier),
        "included_routes": [path for path, _ in weighted_routes],
        "excluded_routes": sorted(excluded),
        "route_coverage_status": "PARTIAL" if excluded else "COMPLETE",
        "summary": summary,
        "runs": runs,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    disk_payload = {k: v for k, v in payload.items() if k != "_id"}
    output_path.write_text(json.dumps(disk_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if write_mongo:
        with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
            client.admin.command("ping")
            client[database]["api_benchmarks"].replace_one(
                {"_id": "e13_api_cache_bench"}, payload, upsert=True
            )

    return disk_payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Experiment E13 (H9): API Cache Benchmark across C0/C1/C2."
    )
    parser.add_argument("--users", default="10,50,100")
    parser.add_argument("--requests-multiplier", type=int, default=3)
    parser.add_argument("--mongo-uri", default=os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"))
    parser.add_argument("--database", default=os.getenv("MONGO_DATABASE", "olist"))
    parser.add_argument("--redis-url", default=os.getenv("REDIS_URL", "redis://127.0.0.1:6380/0"))
    parser.add_argument("--base-url", default=None)
    parser.add_argument(
        "--bearer-token",
        dest="bearer_token",
        default=os.getenv("E13_BEARER_TOKEN"),
        help="Bearer token for --base-url mode; prefer E13_BEARER_TOKEN to avoid shell history.",
    )
    parser.add_argument(
        "--exclude-routes",
        default="",
        help="Comma-separated route paths to omit when a fail-closed route is unavailable.",
    )
    parser.add_argument("--output-path", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--write-mongo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = run_e13_benchmarks(
        user_levels=parse_user_levels(args.users),
        requests_multiplier=args.requests_multiplier,
        mongo_uri=args.mongo_uri,
        database=args.database,
        redis_url=args.redis_url,
        base_url=args.base_url,
        bearer_token=args.bearer_token,
        excluded_routes=[path.strip() for path in args.exclude_routes.split(",") if path.strip()],
        output_path=args.output_path,
        write_mongo=args.write_mongo,
        dry_run=args.dry_run,
    )
    print(json.dumps(res.get("summary", res), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
