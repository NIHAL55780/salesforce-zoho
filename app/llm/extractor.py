"""Structured extraction pipeline for competitive intelligence snapshots."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.llm.prompts import CompetitorName, ProductName, build_extraction_prompt
from app.llm.provider import StructuredOutputProvider
from app.models.schema import CompetitiveSnapshot
from app.security.prompt_injection import UNTRUSTED_BOUNDARY_START
from app.validation.business_rules import (
    BusinessRuleViolation,
    validate_business_rules,
)

ExtractionStage = Literal[
    "json_parse",
    "schema_validation",
    "business_validation",
    "provider",
]


class ExtractionError(BaseModel):
    model_config = ConfigDict(strict=True)

    stage: ExtractionStage
    message: str
    details: list[str] = []


class ExtractionResult(BaseModel):
    model_config = ConfigDict(strict=True)

    success: bool
    snapshot: CompetitiveSnapshot | None = None
    error: ExtractionError | None = None


class CompetitiveExtractor:
    """Run the LLM extraction and validation pipeline."""

    def __init__(self, provider: StructuredOutputProvider) -> None:
        self._provider = provider

    def extract(
        self,
        competitor: CompetitorName,
        product: ProductName,
        webpage_text: str,
    ) -> ExtractionResult:
        json_schema = CompetitiveSnapshot.model_json_schema()
        prompt = build_extraction_prompt(
            competitor=competitor,
            product=product,
            webpage_text=webpage_text,
            json_schema=json_schema,
        )

        try:
            raw_output = self._provider.generate_structured_output(
                prompt=prompt,
                json_schema=json_schema,
            )
        except Exception as exc:
            return ExtractionResult(
                success=False,
                error=ExtractionError(
                    stage="provider",
                    message="LLM provider request failed.",
                    details=[str(exc)],
                ),
            )

        parsed_json, parse_error = _parse_json_output(raw_output)
        if parse_error is not None:
            return ExtractionResult(success=False, error=parse_error)

        snapshot, schema_error = _validate_schema(raw_output)
        if schema_error is not None:
            return ExtractionResult(success=False, error=schema_error)

        business_error = _validate_business_rules(snapshot)
        if business_error is not None:
            return ExtractionResult(success=False, error=business_error)

        return ExtractionResult(success=True, snapshot=snapshot)


def _parse_json_output(raw_output: str) -> tuple[dict[str, Any] | None, ExtractionError | None]:
    cleaned_output = _strip_markdown_json_fence(raw_output)
    try:
        parsed = json.loads(cleaned_output)
    except json.JSONDecodeError as exc:
        return None, ExtractionError(
            stage="json_parse",
            message="LLM output is not valid JSON.",
            details=[str(exc)],
        )

    if not isinstance(parsed, dict):
        return None, ExtractionError(
            stage="json_parse",
            message="LLM output must be a JSON object.",
            details=[f"Received type: {type(parsed).__name__}"],
        )

    return parsed, None


def _strip_markdown_json_fence(raw_output: str) -> str:
    stripped = raw_output.strip()
    fence_match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", stripped, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return stripped


def _validate_schema(
    raw_json: str,
) -> tuple[CompetitiveSnapshot | None, ExtractionError | None]:
    cleaned_output = _strip_markdown_json_fence(raw_json)
    try:
        snapshot = CompetitiveSnapshot.model_validate_json(cleaned_output)
    except ValidationError as exc:
        details = [
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        ]
        return None, ExtractionError(
            stage="schema_validation",
            message="LLM output failed Pydantic schema validation.",
            details=details,
        )

    return snapshot, None


def _validate_business_rules(
    snapshot: CompetitiveSnapshot,
) -> ExtractionError | None:
    business_result = validate_business_rules(snapshot)
    if business_result.is_valid:
        return None

    details = [
        _format_business_violation(violation)
        for violation in business_result.violations
    ]
    return ExtractionError(
        stage="business_validation",
        message="LLM output failed business-rule validation.",
        details=details,
    )


def _format_business_violation(violation: BusinessRuleViolation) -> str:
    return f"{violation.rule} at {violation.location}: {violation.message}"


def trusted_prompt_section(prompt: str) -> str:
    """Return the trusted instruction section of an extraction prompt."""
    if UNTRUSTED_BOUNDARY_START in prompt:
        return prompt.split(UNTRUSTED_BOUNDARY_START, maxsplit=1)[0]
    return prompt
