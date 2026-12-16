"""Shared Olist research scope and its source views for the MVP."""

RESEARCH_NAMESPACE = "olist-approved"
OLIST_SOURCE_DATASET = "olist"
OLIST_RESEARCH_VIEWS = frozenset({"auto", "orders", "clean_orders", "repaired", "orders_view"})
RESEARCHER_SCOPES = frozenset({RESEARCH_NAMESPACE})
