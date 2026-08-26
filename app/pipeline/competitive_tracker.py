"""End-to-end pipeline for Salesforce vs Zoho competitive tracking."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from app.llm.extractor import CompetitiveExtractor, ExtractionResult
from app.llm.prompts import CompetitorName, ProductName, build_extraction_prompt
from app.llm.provider import StructuredOutputProvider, create_llm_provider
from app.models.schema import CompetitiveSnapshot, Competitor
from app.scraper.web_scraper import WebPage, fetch_web_page
from app.search.web_search import (
    CompetitiveWebSearch,
    SearchResult,
    TavilySearchProvider,
)
from app.security.prompt_injection import SecurityAssessment, assess_untrusted_content

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "validated"


def _load_environment() -> None:
    """Load environment variables from the project .env file if present."""
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")

PIPELINE_STAGES = (
    "SEARCH",
    "PAGE_RETRIEVAL",
    "SECURITY_SCAN",
    "PROMPT_BUILD",
    "LLM_EXTRACTION",
    "PYDANTIC_VALIDATION",
    "BUSINESS_VALIDATION",
    "SNAPSHOT_CREATED",
)

StageName = Literal[
    "SEARCH",
    "PAGE_RETRIEVAL",
    "SECURITY_SCAN",
    "PROMPT_BUILD",
    "LLM_EXTRACTION",
    "PYDANTIC_VALIDATION",
    "BUSINESS_VALIDATION",
    "SNAPSHOT_CREATED",
]


@dataclass(frozen=True)
class CompetitorTarget:
    company: CompetitorName
    product: ProductName
    vendor_key: Literal["salesforce", "zoho"]


COMPETITOR_TARGETS: tuple[CompetitorTarget, ...] = (
    CompetitorTarget(
        company="Salesforce",
        product="Sales Cloud",
        vendor_key="salesforce",
    ),
    CompetitorTarget(
        company="Zoho",
        product="Zoho CRM",
        vendor_key="zoho",
    ),
)


class PipelineResult(BaseModel):
    model_config = ConfigDict(strict=True)

    success: bool
    snapshot: CompetitiveSnapshot | None = None
    output_path: str | None = None
    stage_logs: list[str] = []
    errors: list[str] = []


@dataclass
class PipelineDependencies:
    web_search: CompetitiveWebSearch
    page_fetcher: Callable[[str], WebPage]
    extractor: CompetitiveExtractor
    output_dir: Path = DEFAULT_OUTPUT_DIR


@dataclass
class CompetitiveTracker:
    dependencies: PipelineDependencies
    stage_logs: list[str] = field(default_factory=list)

    def run(self) -> PipelineResult:
        competitors: list[Competitor] = []
        errors: list[str] = []

        for target in COMPETITOR_TARGETS:
            competitor, competitor_errors = self._process_competitor(target)
            errors.extend(competitor_errors)
            if competitor is not None:
                competitors.append(competitor)

        if len(competitors) != len(COMPETITOR_TARGETS):
            return PipelineResult(
                success=False,
                stage_logs=list(self.stage_logs),
                errors=errors or ["Pipeline did not produce all required competitors."],
            )

        snapshot = self._build_snapshot(competitors)
        output_path = save_validated_snapshot(snapshot, self.dependencies.output_dir)
        self._log_stage(
            "SNAPSHOT_CREATED",
            f"Saved validated snapshot to {output_path}",
        )

        return PipelineResult(
            success=True,
            snapshot=snapshot,
            output_path=str(output_path),
            stage_logs=list(self.stage_logs),
        )

    def _process_competitor(
        self,
        target: CompetitorTarget,
    ) -> tuple[Competitor | None, list[str]]:
        errors: list[str] = []

        self._log_stage(
            "SEARCH",
            f"Searching official pricing and feature sources for {target.company} {target.product}.",
        )
        search_results = self._search_competitor_sources(target)
        selected_sources = select_official_sources(search_results)
        if not selected_sources:
            message = f"No sources found for {target.company} {target.product}."
            errors.append(message)
            return None, errors

        self._log_stage(
            "PAGE_RETRIEVAL",
            f"Retrieving {len(selected_sources)} source page(s) for {target.company}.",
        )
        pages = [self.dependencies.page_fetcher(result.url) for result in selected_sources]
        webpage_text = _combine_page_text(pages)

        self._log_stage(
            "SECURITY_SCAN",
            f"Running indirect prompt injection assessment for {target.company}.",
        )
        security_assessment = assess_untrusted_content(webpage_text)
        if security_assessment.risk_level == "high_risk":
            self._log_stage(
                "SECURITY_SCAN",
                (
                    f"High-risk content detected for {target.company}: "
                    f"{', '.join(security_assessment.detected_patterns)}"
                ),
            )

        self._log_stage(
            "PROMPT_BUILD",
            f"Building security-aware extraction prompt for {target.company}.",
        )
        _ = build_extraction_prompt(
            competitor=target.company,
            product=target.product,
            webpage_text=webpage_text,
            json_schema=CompetitiveSnapshot.model_json_schema(),
        )

        extraction_result = self._run_extraction(target, webpage_text)
        if not extraction_result.success or extraction_result.snapshot is None:
            message = _format_extraction_failure(target.company, extraction_result)
            errors.append(message)
            return None, errors

        competitor = _extract_competitor(extraction_result.snapshot, target.company)
        if competitor is None:
            errors.append(
                f"Validated snapshot for {target.company} did not contain expected competitor data."
            )
            return None, errors

        return competitor, errors

    def _search_competitor_sources(self, target: CompetitorTarget) -> list[SearchResult]:
        if target.vendor_key == "salesforce":
            pricing = self.dependencies.web_search.search_salesforce_pricing(max_results=5)
            features = self.dependencies.web_search.search_salesforce_features(max_results=5)
        else:
            pricing = self.dependencies.web_search.search_zoho_pricing(max_results=5)
            features = self.dependencies.web_search.search_zoho_features(max_results=5)
        return pricing + features

    def _run_extraction(
        self,
        target: CompetitorTarget,
        webpage_text: str,
    ) -> ExtractionResult:
        self._log_stage(
            "LLM_EXTRACTION",
            f"Sending untrusted webpage data to LLM for {target.company}.",
        )
        extraction_result = self.dependencies.extractor.extract(
            competitor=target.company,
            product=target.product,
            webpage_text=webpage_text,
        )

        if not extraction_result.success:
            self._log_extraction_failure(extraction_result)
            return extraction_result

        self._log_stage(
            "PYDANTIC_VALIDATION",
            f"Pydantic strict validation succeeded for {target.company}.",
        )
        self._log_stage(
            "BUSINESS_VALIDATION",
            f"Business-rule validation succeeded for {target.company}.",
        )
        return extraction_result

    def _log_extraction_failure(self, extraction_result: ExtractionResult) -> None:
        if extraction_result.error is None:
            return

        stage_map = {
            "provider": "LLM_EXTRACTION",
            "json_parse": "LLM_EXTRACTION",
            "schema_validation": "PYDANTIC_VALIDATION",
            "business_validation": "BUSINESS_VALIDATION",
        }
        stage = stage_map.get(extraction_result.error.stage, "LLM_EXTRACTION")
        details = "; ".join(extraction_result.error.details) or extraction_result.error.message
        self._log_stage(stage, f"Extraction failed during {stage}: {details}")

    def _build_snapshot(self, competitors: list[Competitor]) -> CompetitiveSnapshot:
        retrieved_at = datetime.now(timezone.utc)
        return CompetitiveSnapshot(
            schema_version="1.0",
            snapshot_id=_generate_snapshot_id(retrieved_at),
            retrieved_at=retrieved_at,
            competitors=competitors,
        )

    def _log_stage(self, stage: StageName, message: str) -> None:
        log_line = f"[{stage}] {message}"
        logger.info(log_line)
        self.stage_logs.append(log_line)


def select_official_sources(
    search_results: list[SearchResult],
    *,
    max_sources: int = 2,
) -> list[SearchResult]:
    """Rank and select the most relevant official sources."""
    ranked = sorted(
        search_results,
        key=_official_source_rank,
        reverse=True,
    )

    selected: list[SearchResult] = []
    seen_urls: set[str] = set()
    for result in ranked:
        if result.url in seen_urls:
            continue
        if result.source_type != "official":
            continue
        selected.append(result)
        seen_urls.add(result.url)
        if len(selected) >= max_sources:
            break

    if selected:
        return selected

    for result in ranked:
        if result.url in seen_urls:
            continue
        selected.append(result)
        seen_urls.add(result.url)
        if len(selected) >= max_sources:
            break

    return selected


def _official_source_rank(result: SearchResult) -> tuple[int, int]:
    text = f"{result.title} {result.url} {result.snippet}".lower()
    official_score = 100 if result.source_type == "official" else 0
    relevance_score = sum(
        keyword in text
        for keyword in ("pricing", "price", "plan", "feature", "billing", "crm")
    )
    return official_score, relevance_score


def _combine_page_text(pages: list[WebPage]) -> str:
    sections = []
    for page in pages:
        sections.append(
            "\n".join(
                [
                    f"SOURCE URL: {page.url}",
                    f"PAGE TITLE: {page.title}",
                    page.text,
                ]
            )
        )
    return "\n\n---\n\n".join(sections)


def _extract_competitor(
    snapshot: CompetitiveSnapshot,
    company: CompetitorName,
) -> Competitor | None:
    for competitor in snapshot.competitors:
        if competitor.company == company:
            return competitor
    return None


def _generate_snapshot_id(retrieved_at: datetime) -> str:
    timestamp = retrieved_at.strftime("%Y%m%dT%H%M%SZ")
    return f"competitive-{timestamp}-{uuid4().hex[:8]}"


def _format_extraction_failure(
    company: CompetitorName,
    extraction_result: ExtractionResult,
) -> str:
    if extraction_result.error is None:
        return f"Extraction failed for {company}."
    return (
        f"Extraction failed for {company} at {extraction_result.error.stage}: "
        f"{extraction_result.error.message}"
    )


def save_validated_snapshot(
    snapshot: CompetitiveSnapshot,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    """Persist a validated snapshot. Raw LLM output must never be saved here."""
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{snapshot.snapshot_id}.json"
    output_path.write_text(
        json.dumps(snapshot.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return output_path


def create_default_dependencies(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> PipelineDependencies:
    _load_environment()
    search_provider = TavilySearchProvider()
    llm_provider = create_llm_provider()
    return PipelineDependencies(
        web_search=CompetitiveWebSearch(search_provider),
        page_fetcher=fetch_web_page,
        extractor=CompetitiveExtractor(llm_provider),
        output_dir=output_dir,
    )


def run_pipeline(
    dependencies: PipelineDependencies | None = None,
) -> PipelineResult:
    tracker = CompetitiveTracker(
        dependencies=dependencies or create_default_dependencies()
    )
    return tracker.run()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    try:
        result = run_pipeline()
    except Exception as exc:
        logger.exception("Pipeline execution failed.")
        return 1

    if not result.success:
        for error in result.errors:
            logger.error(error)
        return 1

    logger.info("Pipeline completed successfully.")
    if result.output_path:
        logger.info("Validated snapshot saved to %s", result.output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
