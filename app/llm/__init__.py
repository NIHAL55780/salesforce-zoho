"""LLM prompt construction and structured extraction."""

from app.llm.extractor import (
    CompetitiveExtractor,
    ExtractionError,
    ExtractionResult,
)
from app.llm.prompts import SYSTEM_ROLE, build_extraction_prompt
from app.llm.provider import (
    GroqStructuredOutputProvider,
    OpenAIStructuredOutputProvider,
    StructuredOutputProvider,
    create_llm_provider,
)

__all__ = [
    "CompetitiveExtractor",
    "ExtractionError",
    "ExtractionResult",
    "GroqStructuredOutputProvider",
    "OpenAIStructuredOutputProvider",
    "StructuredOutputProvider",
    "SYSTEM_ROLE",
    "build_extraction_prompt",
    "create_llm_provider",
]
