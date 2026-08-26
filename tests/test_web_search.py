from unittest.mock import MagicMock

import httpx
import pytest

from app.search.web_search import (
    SALESFORCE_FEATURES_QUERY,
    SALESFORCE_PRICING_QUERY,
    ZOHO_FEATURES_QUERY,
    ZOHO_PRICING_QUERY,
    CompetitiveWebSearch,
    SearchResult,
    TavilySearchProvider,
    classify_source_type,
    search_salesforce_features,
    search_salesforce_pricing,
    search_zoho_features,
    search_zoho_pricing,
)


class FakeSearchProvider:
    def __init__(self, results: list[SearchResult]) -> None:
        self.results = results
        self.queries: list[str] = []

    def search(self, query: str, *, max_results: int = 10) -> list[SearchResult]:
        self.queries.append(query)
        assert max_results == 5
        return self.results


@pytest.fixture
def mixed_search_results() -> list[SearchResult]:
    return [
        SearchResult(
            title="Salesforce Sales Cloud Pricing",
            url="https://www.salesforce.com/products/sales-cloud/pricing/",
            snippet="Compare Sales Cloud editions and pricing.",
            source_type="third_party",
        ),
        SearchResult(
            title="Sales Cloud Pricing Compared",
            url="https://example.com/salesforce-pricing",
            snippet="Third-party comparison of CRM pricing.",
            source_type="third_party",
        ),
        SearchResult(
            title="Zoho CRM Pricing",
            url="https://www.zoho.com/crm/pricing.html",
            snippet="Zoho CRM plan pricing and billing options.",
            source_type="third_party",
        ),
    ]


def test_classify_salesforce_official_domain() -> None:
    assert (
        classify_source_type(
            "https://www.salesforce.com/products/sales-cloud/pricing/",
            "salesforce",
        )
        == "official"
    )
    assert (
        classify_source_type(
            "https://help.salesforce.com/s/articleView",
            "salesforce",
        )
        == "official"
    )


def test_classify_zoho_official_domain() -> None:
    assert (
        classify_source_type("https://www.zoho.com/crm/pricing.html", "zoho")
        == "official"
    )
    assert (
        classify_source_type("https://www.zoho.in/crm/pricing.html", "zoho")
        == "official"
    )


def test_classify_third_party_domain() -> None:
    assert (
        classify_source_type("https://www.g2.com/products/salesforce/pricing", "salesforce")
        == "third_party"
    )
    assert (
        classify_source_type("https://www.capterra.com/zoho-crm/", "zoho")
        == "third_party"
    )


def test_search_salesforce_pricing_uses_expected_query_and_prioritizes_official(
    mixed_search_results: list[SearchResult],
) -> None:
    provider = FakeSearchProvider(mixed_search_results)

    results = search_salesforce_pricing(provider, max_results=5)

    assert provider.queries == [SALESFORCE_PRICING_QUERY]
    assert results[0].url.startswith("https://www.salesforce.com/")
    assert results[0].source_type == "official"
    assert any(result.source_type == "third_party" for result in results)


def test_search_salesforce_features_uses_expected_query() -> None:
    provider = FakeSearchProvider([])

    search_salesforce_features(provider, max_results=5)

    assert provider.queries == [SALESFORCE_FEATURES_QUERY]


def test_search_zoho_pricing_uses_expected_query_and_prioritizes_official(
    mixed_search_results: list[SearchResult],
) -> None:
    provider = FakeSearchProvider(mixed_search_results)

    results = search_zoho_pricing(provider, max_results=5)

    assert provider.queries == [ZOHO_PRICING_QUERY]
    assert results[0].url.startswith("https://www.zoho.com/")
    assert results[0].source_type == "official"


def test_search_zoho_features_uses_expected_query() -> None:
    provider = FakeSearchProvider([])

    search_zoho_features(provider, max_results=5)

    assert provider.queries == [ZOHO_FEATURES_QUERY]


def test_competitive_web_search_delegates_to_provider(
    mixed_search_results: list[SearchResult],
) -> None:
    provider = FakeSearchProvider(mixed_search_results)
    service = CompetitiveWebSearch(provider)

    pricing_results = service.search_salesforce_pricing(max_results=5)
    feature_results = service.search_zoho_features(max_results=5)

    assert provider.queries == [SALESFORCE_PRICING_QUERY, ZOHO_FEATURES_QUERY]
    assert pricing_results[0].source_type == "official"
    assert feature_results[0].source_type == "official"
    assert feature_results[0].url.startswith("https://www.zoho.com/")


def test_tavily_provider_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    with pytest.raises(ValueError, match="TAVILY_API_KEY is required"):
        TavilySearchProvider()


def test_tavily_provider_maps_api_response(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "results": [
            {
                "title": "Sales Cloud Pricing",
                "url": "https://www.salesforce.com/sales/pricing/",
                "content": "Explore Sales Cloud plans and billing options.",
            }
        ]
    }

    mock_client = MagicMock(spec=httpx.Client)
    mock_client.post.return_value = mock_response

    provider = TavilySearchProvider(api_key="test-key", client=mock_client)
    results = provider.search("Salesforce Sales Cloud pricing", max_results=3)

    mock_client.post.assert_called_once_with(
        "https://api.tavily.com/search",
        json={
            "api_key": "test-key",
            "query": "Salesforce Sales Cloud pricing",
            "max_results": 3,
            "include_answer": False,
        },
    )
    assert len(results) == 1
    assert results[0].title == "Sales Cloud Pricing"
    assert results[0].url == "https://www.salesforce.com/sales/pricing/"
    assert results[0].snippet == "Explore Sales Cloud plans and billing options."
    assert results[0].source_type == "third_party"


def test_search_results_do_not_contain_hardcoded_prices(
    mixed_search_results: list[SearchResult],
) -> None:
    provider = FakeSearchProvider(mixed_search_results)

    results = search_salesforce_pricing(provider, max_results=5)

    for result in results:
        combined_text = f"{result.title} {result.snippet}".lower()
        assert "$" not in combined_text
        assert "usd" not in combined_text
