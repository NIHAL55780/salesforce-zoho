"""Web search abstraction for Salesforce Sales Cloud and Zoho CRM research."""

from __future__ import annotations

import os
from typing import Literal, Protocol
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

Vendor = Literal["salesforce", "zoho"]
SourceType = Literal["official", "third_party"]

SALESFORCE_OFFICIAL_DOMAINS = ("salesforce.com",)
ZOHO_OFFICIAL_DOMAINS = ("zoho.com", "zoho.eu", "zoho.in")

SALESFORCE_PRICING_QUERY = "Salesforce Sales Cloud pricing plans billing"
SALESFORCE_FEATURES_QUERY = (
    "Salesforce Sales Cloud features Einstein AI capabilities site:salesforce.com"
)
ZOHO_PRICING_QUERY = "Zoho CRM pricing plans billing"
ZOHO_FEATURES_QUERY = "Zoho CRM features Zia AI capabilities site:zoho.com"

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class SearchResult(BaseModel):
    model_config = ConfigDict(strict=True)

    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    snippet: str
    source_type: SourceType


class SearchProvider(Protocol):
    """Interface for pluggable web search backends."""

    def search(self, query: str, *, max_results: int = 10) -> list[SearchResult]:
        """Execute a web search and return normalized results."""


class TavilySearchProvider:
    """Tavily Search API provider (https://tavily.com)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        client: httpx.Client | None = None,
        search_url: str = TAVILY_SEARCH_URL,
    ) -> None:
        resolved_key = api_key or os.environ.get("TAVILY_API_KEY")
        if not resolved_key:
            raise ValueError(
                "TAVILY_API_KEY is required. Set it in the environment or pass api_key."
            )
        self._api_key = resolved_key
        self._search_url = search_url
        self._client = client or httpx.Client(timeout=30.0)
        self._owns_client = client is None

    def search(self, query: str, *, max_results: int = 10) -> list[SearchResult]:
        response = self._client.post(
            self._search_url,
            json={
                "api_key": self._api_key,
                "query": query,
                "max_results": max_results,
                "include_answer": False,
            },
        )
        response.raise_for_status()
        payload = response.json()
        return [
            SearchResult(
                title=result["title"],
                url=result["url"],
                snippet=result.get("content", ""),
                source_type="third_party",
            )
            for result in payload.get("results", [])
        ]

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> TavilySearchProvider:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class CompetitiveWebSearch:
    """High-level search interface for Salesforce and Zoho competitive research."""

    def __init__(self, provider: SearchProvider) -> None:
        self._provider = provider

    def search_salesforce_pricing(self, *, max_results: int = 10) -> list[SearchResult]:
        return search_salesforce_pricing(self._provider, max_results=max_results)

    def search_salesforce_features(self, *, max_results: int = 10) -> list[SearchResult]:
        return search_salesforce_features(self._provider, max_results=max_results)

    def search_zoho_pricing(self, *, max_results: int = 10) -> list[SearchResult]:
        return search_zoho_pricing(self._provider, max_results=max_results)

    def search_zoho_features(self, *, max_results: int = 10) -> list[SearchResult]:
        return search_zoho_features(self._provider, max_results=max_results)


def classify_source_type(url: str, vendor: Vendor) -> SourceType:
    """Classify a result URL as official or third-party for the given vendor."""
    hostname = urlparse(url).netloc.lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]

    official_domains = (
        SALESFORCE_OFFICIAL_DOMAINS
        if vendor == "salesforce"
        else ZOHO_OFFICIAL_DOMAINS
    )

    for domain in official_domains:
        if hostname == domain or hostname.endswith(f".{domain}"):
            return "official"

    return "third_party"


def _apply_source_classification(
    results: list[SearchResult],
    vendor: Vendor,
) -> list[SearchResult]:
    classified = [
        result.model_copy(
            update={"source_type": classify_source_type(result.url, vendor)}
        )
        for result in results
    ]
    return _prioritize_official_sources(classified)


def _prioritize_official_sources(results: list[SearchResult]) -> list[SearchResult]:
    """Return results with official company sources listed first."""
    official = [result for result in results if result.source_type == "official"]
    third_party = [result for result in results if result.source_type == "third_party"]
    return official + third_party


def search_salesforce_pricing(
    provider: SearchProvider,
    *,
    max_results: int = 10,
) -> list[SearchResult]:
    raw_results = provider.search(SALESFORCE_PRICING_QUERY, max_results=max_results)
    return _apply_source_classification(raw_results, "salesforce")


def search_salesforce_features(
    provider: SearchProvider,
    *,
    max_results: int = 10,
) -> list[SearchResult]:
    raw_results = provider.search(SALESFORCE_FEATURES_QUERY, max_results=max_results)
    return _apply_source_classification(raw_results, "salesforce")


def search_zoho_pricing(
    provider: SearchProvider,
    *,
    max_results: int = 10,
) -> list[SearchResult]:
    raw_results = provider.search(ZOHO_PRICING_QUERY, max_results=max_results)
    return _apply_source_classification(raw_results, "zoho")


def search_zoho_features(
    provider: SearchProvider,
    *,
    max_results: int = 10,
) -> list[SearchResult]:
    raw_results = provider.search(ZOHO_FEATURES_QUERY, max_results=max_results)
    return _apply_source_classification(raw_results, "zoho")
