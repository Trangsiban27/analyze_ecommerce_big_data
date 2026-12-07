"""Unit and syntax tests for Week 7 benchmarks (E10, E13, Locust profile)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
BENCH_DIR = PROJECT_DIR / "benchmarks"
for _p in (str(BENCH_DIR), str(PROJECT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from e10_pipeline_scale import (  # noqa: E402
    compute_h5_summary,
    parse_scales,
    percentile_ms,
)
from e13_api_cache_bench import (  # noqa: E402
    WEIGHTED_ROUTES,
    compute_h9_summary,
    expand_route_schedule,
    parse_user_levels,
    summarize_latencies,
)


def test_locustfile_syntax_and_tasks() -> None:
    locust_path = BENCH_DIR / "locustfile.py"
    source = locust_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    class_names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    assert "OlistAnalyticsUser" in class_names
    for route in ("/stats/overview", "/geo/overview", "/geo/grid", "/orders", "/sellers"):
        assert route in source


def test_e10_summary_and_helpers() -> None:
    assert parse_scales("1, 2, 5, 10") == [1, 2, 5, 10]
    assert round(percentile_ms([10.0, 20.0, 30.0, 40.0], 50), 2) == 25.0

    mock_runs = [
        {"scale": 1, "pipeline": "P1", "median_ms": 900.0, "python_peak_mb": 4.0, "result_groups": 500},
        {"scale": 1, "pipeline": "P2", "median_ms": 120.0, "python_peak_mb": 1.5, "result_groups": 500},
        {"scale": 1, "pipeline": "P3", "median_ms": 380.0, "python_peak_mb": 65.0, "result_groups": 500},
        {"scale": 10, "pipeline": "P1", "median_ms": 3200.0, "python_peak_mb": 4.2, "result_groups": 500},
        {"scale": 10, "pipeline": "P2", "median_ms": 750.0, "python_peak_mb": 1.6, "result_groups": 500},
        {"scale": 10, "pipeline": "P3", "median_ms": 3900.0, "python_peak_mb": 640.0, "result_groups": 500},
    ]
    h5 = compute_h5_summary(mock_runs)
    assert h5["parity_all_scales_passed"] is True
    assert h5["h5_passed"] is True
    assert h5["p2_speedup_vs_p3_at_max_scale"] == 5.2


def test_e13_summary_and_helpers() -> None:
    assert parse_user_levels("10, 50, 100") == [10, 50, 100]
    schedule = expand_route_schedule(WEIGHTED_ROUTES)
    assert len(schedule) == sum(w for _, w in WEIGHTED_ROUTES)

    lat = summarize_latencies([5.0, 10.0, 15.0, 20.0], total_requests=4, errors=0, elapsed_seconds=0.5)
    assert lat["rps"] == 8.0
    assert lat["error_rate_pct"] == 0.0
    assert lat["p50_ms"] == 12.5

    mock_runs = [
        {"regime": "C0_off", "concurrent_users": 100, "rps": 85.0, "p95_ms": 950.0},
        {"regime": "C1_memory", "concurrent_users": 100, "rps": 420.0, "p95_ms": 180.0},
        {"regime": "C2_redis_cold", "concurrent_users": 100, "rps": 110.0, "p95_ms": 700.0},
        {"regime": "C2_redis_warm", "concurrent_users": 100, "rps": 390.0, "p95_ms": 210.0},
    ]
    h9 = compute_h9_summary(mock_runs)
    assert h9["h9_passed"] is True
    assert h9["speedup_c2_warm_vs_c0_rps"] == 4.59
    assert h9["p95_latency_reduction_c2_vs_c0_pct"] > 70.0
