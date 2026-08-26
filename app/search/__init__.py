"""Web search for competitive CRM pricing and feature intelligence."""

from app.search.web_search import (
    CompetitiveWebSearch,
    SearchProvider,
    SearchResult,
    TavilySearchProvider,
    classify_source_type,
    search_salesforce_features,
    search_salesforce_pricing,
    search_zoho_features,
    search_zoho_pricing,
)

__all__ = [
    "CompetitiveWebSearch",
    "SearchProvider",
    "SearchResult",
    "TavilySearchProvider",
    "classify_source_type",
    "search_salesforce_features",
    "search_salesforce_pricing",
    "search_zoho_features",
    "search_zoho_pricing",
]
