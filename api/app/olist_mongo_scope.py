"""Audited Olist collections exposed by the Analytics Mongo Inspector."""

from __future__ import annotations


# Keep this list bounded to collections referenced by the Olist Analytics API.
# The source-approval audit collection is intentionally excluded because it is
# accessed through the separate source_approval_service principal/database URI.
OLIST_MONGO_INSPECTOR_COLLECTIONS: frozenset[str] = frozenset(
    {
        "orders",
        "products",
        "sellers",
        "geo_zip",
        "geolocation_raw",
        "clean_orders",
        "clean_products",
        "clean_sellers",
        "clean_geo_zip",
        "clean_geo_city",
        "order_features_orders",
        "order_features_clean_orders",
        "orders_view",
        "route_matrix",
        "agg_sellers",
        "geo_grid",
        "source_manifest_registry",
        "source_manifests",
        "repair_log",
        "experiment_results",
        "shap_summary",
        "mapreduce_benchmarks",
        "mapreduce_results",
        "week7_experiments",
        "pipeline_benchmarks",
        "api_benchmarks",
        "shap_values",
        "predictions",
        "agg_monthly_revenue",
        "agg_late_by_state",
        "agg_review_by_delivery",
        "agg_low_rating_by_category",
        "agg_distance_delivery_review",
        "agg_payment_mix",
        "agg_state_comparison",
        "query_timings",
        "v6_labels",
        "v6_split_membership",
        "v6_quality_reports",
    }
)
