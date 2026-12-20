"""Shared Olist research scope and its source views for the MVP."""

RESEARCH_NAMESPACE = "olist-approved"
OLIST_SOURCE_DATASET = "olist"
OLIST_RESEARCH_VIEWS = frozenset({"auto", "orders", "clean_orders", "repaired", "orders_view"})
RESEARCHER_SCOPES = frozenset({RESEARCH_NAMESPACE})

# These are read-only artifacts in the same approved Olist namespace. They are
# not source selectors accepted by resolve_approved_source_context().
OLIST_V6_RESEARCH_COLLECTIONS = frozenset(
    {"v6_labels", "v6_split_membership", "v6_quality_reports"}
)
