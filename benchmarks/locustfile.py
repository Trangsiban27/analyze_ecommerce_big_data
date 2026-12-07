"""Locust load-test user profile for Olist Read-Only Analytics API (Experiment E13)."""

from __future__ import annotations

from locust import HttpUser, between, task


class OlistAnalyticsUser(HttpUser):
    """Simulates dashboard & explorer users across Olist read-only endpoints."""

    wait_time = between(0.1, 0.5)

    @task(3)
    def stats_overview(self) -> None:
        self.client.get("/stats/overview", name="GET /stats/overview")

    @task(2)
    def stats_timeseries(self) -> None:
        self.client.get(
            "/stats/timeseries?granularity=month",
            name="GET /stats/timeseries",
        )

    @task(2)
    def geo_overview(self) -> None:
        self.client.get("/geo/overview", name="GET /geo/overview")

    @task(2)
    def geo_grid(self) -> None:
        self.client.get("/geo/grid?limit=200", name="GET /geo/grid")

    @task(2)
    def orders_list(self) -> None:
        self.client.get("/orders?limit=25", name="GET /orders")

    @task(2)
    def sellers_list(self) -> None:
        self.client.get("/sellers?min_orders=20&limit=25", name="GET /sellers")

    @task(1)
    def spark_sql_bundle(self) -> None:
        self.client.get("/stats/spark-sql", name="GET /stats/spark-sql")

    @task(1)
    def week7_analytics(self) -> None:
        self.client.get("/experiments/week7", name="GET /experiments/week7")
