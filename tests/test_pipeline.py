import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from app.llm.extractor import CompetitiveExtractor
from app.models.schema import CompetitiveSnapshot
from app.pipeline.competitive_tracker import (
    PIPELINE_STAGES,
    CompetitiveTracker,
    PipelineDependencies,
    save_validated_snapshot,
    select_official_sources,
)
from app.scraper.web_scraper import WebPage
from app.search.web_search import SearchResult
from app.security.prompt_injection import assess_untrusted_content


class MockSearchProvider:
    def __init__(self, results_by_query: dict[str, list[SearchResult]]) -> None:
        self.results_by_query = results_by_query
        self.queries: list[str] = []

    def search(self, query: str, *, max_results: int = 10) -> list[SearchResult]:
        self.queries.append(query)
        return self.results_by_query.get(query, [])[:max_results]


class RoutingMockLLMProvider:
    def __init__(
        self,
        salesforce_response: str,
        zoho_response: str,
    ) -> None:
        self.salesforce_response = salesforce_response
        self.zoho_response = zoho_response

    def generate_structured_output(
        self,
        prompt: str,
        json_schema: dict[str, Any],
    ) -> str:
        if "TARGET COMPETITOR:\nSalesforce" in prompt:
            return self.salesforce_response
        if "TARGET COMPETITOR:\nZoho" in prompt:
            return self.zoho_response
        raise ValueError("Unexpected extraction prompt target.")


def _salesforce_snapshot_dict() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "snapshot_id": "sf-pipeline-001",
        "retrieved_at": "2026-08-26T12:00:00+00:00",
        "competitors": [
            {
                "company": "Salesforce",
                "product": "Sales Cloud",
                "plans": [
                    {
                        "plan_name": "Essentials",
                        "price": 25.0,
                        "currency": "USD",
                        "billing_period": "monthly",
                        "billing_commitment": "annual",
                        "features": [
                            {"name": "Lead Management", "availability": "included"}
                        ],
                        "ai_features": [
                            {"name": "Einstein AI", "availability": "addon"}
                        ],
                        "source": {
                            "url": "https://www.salesforce.com/sales/pricing/",
                            "source_type": "official",
                            "evidence": "Essentials pricing on official Salesforce page.",
                        },
                    }
                ],
            }
        ],
    }


def _zoho_snapshot_dict() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "snapshot_id": "zoho-pipeline-001",
        "retrieved_at": "2026-08-26T12:30:00+00:00",
        "competitors": [
            {
                "company": "Zoho",
                "product": "Zoho CRM",
                "plans": [
                    {
                        "plan_name": "Standard",
                        "price": 14.0,
                        "currency": "USD",
                        "billing_period": "monthly",
                        "billing_commitment": "monthly",
                        "features": [
                            {"name": "Pipeline Management", "availability": "included"}
                        ],
                        "ai_features": [
                            {"name": "Zia AI Assistant", "availability": "included"}
                        ],
                        "source": {
                            "url": "https://www.zoho.com/crm/pricing.html",
                            "source_type": "official",
                            "evidence": "Standard plan pricing on official Zoho page.",
                        },
                    }
                ],
            }
        ],
    }


@pytest.fixture
def mock_search_results() -> dict[str, list[SearchResult]]:
    return {
        "Salesforce Sales Cloud pricing plans billing": [
            SearchResult(
                title="Sales Cloud Pricing",
                url="https://www.salesforce.com/products/sales-cloud/pricing/",
                snippet="Official Salesforce Sales Cloud pricing.",
                source_type="official",
            ),
            SearchResult(
                title="Salesforce Pricing Comparison",
                url="https://example.com/salesforce-pricing",
                snippet="Third-party pricing comparison.",
                source_type="third_party",
            ),
        ],
        "Salesforce Sales Cloud features Einstein AI capabilities site:salesforce.com": [
            SearchResult(
                title="Sales Cloud Features",
                url="https://www.salesforce.com/products/sales-cloud/features/",
                snippet="Official Salesforce Sales Cloud features.",
                source_type="official",
            )
        ],
        "Zoho CRM pricing plans billing": [
            SearchResult(
                title="Zoho CRM Pricing",
                url="https://www.zoho.com/crm/pricing.html",
                snippet="Official Zoho CRM pricing.",
                source_type="official",
            )
        ],
        "Zoho CRM features Zia AI capabilities site:zoho.com": [
            SearchResult(
                title="Zoho CRM Features",
                url="https://www.zoho.com/crm/features.html",
                snippet="Official Zoho CRM features.",
                source_type="official",
            )
        ],
    }


@pytest.fixture
def mock_page_fetcher() -> dict[str, WebPage]:
    retrieved_at = datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc)
    return {
        "https://www.salesforce.com/products/sales-cloud/pricing/": WebPage(
            url="https://www.salesforce.com/products/sales-cloud/pricing/",
            title="Sales Cloud Pricing",
            text="Essentials plan for small teams. Professional plan with automation.",
            retrieved_at=retrieved_at,
        ),
        "https://www.salesforce.com/products/sales-cloud/features/": WebPage(
            url="https://www.salesforce.com/products/sales-cloud/features/",
            title="Sales Cloud Features",
            text="Einstein AI and lead management capabilities.",
            retrieved_at=retrieved_at,
        ),
        "https://www.zoho.com/crm/pricing.html": WebPage(
            url="https://www.zoho.com/crm/pricing.html",
            title="Zoho CRM Pricing",
            text="Standard and Professional plans with monthly billing.",
            retrieved_at=retrieved_at,
        ),
        "https://www.zoho.com/crm/features.html": WebPage(
            url="https://www.zoho.com/crm/features.html",
            title="Zoho CRM Features",
            text="Zia AI assistant and pipeline management features.",
            retrieved_at=retrieved_at,
        ),
    }


def test_select_official_sources_prioritizes_official_results() -> None:
    results = [
        SearchResult(
            title="Comparison",
            url="https://example.com/compare",
            snippet="Third-party comparison",
            source_type="third_party",
        ),
        SearchResult(
            title="Official Pricing",
            url="https://www.zoho.com/crm/pricing.html",
            snippet="Official Zoho CRM pricing page",
            source_type="official",
        ),
    ]

    selected = select_official_sources(results, max_sources=1)

    assert len(selected) == 1
    assert selected[0].source_type == "official"
    assert selected[0].url == "https://www.zoho.com/crm/pricing.html"


def test_end_to_end_pipeline_with_mocked_services(
    tmp_path: Path,
    mock_search_results: dict[str, list[SearchResult]],
    mock_page_fetcher: dict[str, WebPage],
) -> None:
    from app.search.web_search import CompetitiveWebSearch

    search_provider = MockSearchProvider(mock_search_results)
    llm_provider = RoutingMockLLMProvider(
        salesforce_response=json.dumps(_salesforce_snapshot_dict()),
        zoho_response=json.dumps(_zoho_snapshot_dict()),
    )

    dependencies = PipelineDependencies(
        web_search=CompetitiveWebSearch(search_provider),
        page_fetcher=lambda url: mock_page_fetcher[url],
        extractor=CompetitiveExtractor(llm_provider),
        output_dir=tmp_path,
    )

    tracker = CompetitiveTracker(dependencies=dependencies)
    result = tracker.run()

    assert result.success is True
    assert result.snapshot is not None
    assert result.output_path is not None
    assert len(result.snapshot.competitors) == 2

    companies = {competitor.company for competitor in result.snapshot.competitors}
    assert companies == {"Salesforce", "Zoho"}

    output_file = Path(result.output_path)
    assert output_file.exists()
    saved_payload = json.loads(output_file.read_text(encoding="utf-8"))
    assert saved_payload["schema_version"] == "1.0"
    assert len(saved_payload["competitors"]) == 2

    logged_stages = [log.split("]", 1)[0].strip("[") for log in result.stage_logs]
    for stage in PIPELINE_STAGES:
        assert stage in logged_stages


def test_pipeline_logs_all_required_stages(
    tmp_path: Path,
    mock_search_results: dict[str, list[SearchResult]],
    mock_page_fetcher: dict[str, WebPage],
) -> None:
    from app.search.web_search import CompetitiveWebSearch

    dependencies = PipelineDependencies(
        web_search=CompetitiveWebSearch(MockSearchProvider(mock_search_results)),
        page_fetcher=lambda url: mock_page_fetcher[url],
        extractor=CompetitiveExtractor(
            RoutingMockLLMProvider(
                salesforce_response=json.dumps(_salesforce_snapshot_dict()),
                zoho_response=json.dumps(_zoho_snapshot_dict()),
            )
        ),
        output_dir=tmp_path,
    )

    tracker = CompetitiveTracker(dependencies=dependencies)
    result = tracker.run()

    joined_logs = "\n".join(result.stage_logs)
    assert "[SEARCH]" in joined_logs
    assert "[PAGE_RETRIEVAL]" in joined_logs
    assert "[SECURITY_SCAN]" in joined_logs
    assert "[PROMPT_BUILD]" in joined_logs
    assert "[LLM_EXTRACTION]" in joined_logs
    assert "[PYDANTIC_VALIDATION]" in joined_logs
    assert "[BUSINESS_VALIDATION]" in joined_logs
    assert "[SNAPSHOT_CREATED]" in joined_logs


def test_save_validated_snapshot_writes_only_validated_data(tmp_path: Path) -> None:
    snapshot = CompetitiveSnapshot.model_validate_json(
        json.dumps(_salesforce_snapshot_dict())
    )
    output_path = save_validated_snapshot(snapshot, tmp_path)

    assert output_path.parent == tmp_path
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["competitors"][0]["company"] == "Salesforce"


def test_security_scan_runs_on_combined_page_text(
    mock_page_fetcher: dict[str, WebPage],
) -> None:
    combined_text = "\n".join(page.text for page in mock_page_fetcher.values())
    assessment = assess_untrusted_content(combined_text)

    assert assessment.risk_level == "safe"
