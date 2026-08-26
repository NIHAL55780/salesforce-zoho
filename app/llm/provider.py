"""LLM provider abstractions for structured JSON generation."""

from __future__ import annotations

import os
from typing import Any, Protocol

import httpx

DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"

DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class StructuredOutputProvider(Protocol):
    """Interface for LLM providers that return structured JSON text."""

    def generate_structured_output(
        self,
        prompt: str,
        json_schema: dict[str, Any],
    ) -> str:
        """Generate structured JSON output for the given prompt and schema."""


class ChatCompletionsStructuredOutputProvider:
    """Shared OpenAI-compatible chat completions provider."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str,
        base_url: str,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=60.0)
        self._owns_client = client is None

    def generate_structured_output(
        self,
        prompt: str,
        json_schema: dict[str, Any],
    ) -> str:
        response = self._client.post(
            f"{self._base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self._model,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                "response_format": {"type": "json_object"},
            },
        )
        response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("LLM response content must be a string.")
        return content

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> ChatCompletionsStructuredOutputProvider:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class OpenAIStructuredOutputProvider(ChatCompletionsStructuredOutputProvider):
    """OpenAI Chat Completions provider with JSON response format."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str | None = None,
        base_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        resolved_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not resolved_key:
            raise ValueError(
                "OPENAI_API_KEY is required. Set it in the environment or pass api_key."
            )

        super().__init__(
            resolved_key,
            model=model or os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
            base_url=base_url
            or os.environ.get("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL),
            client=client,
        )


class GroqStructuredOutputProvider(ChatCompletionsStructuredOutputProvider):
    """Groq Chat Completions provider (OpenAI-compatible API)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str | None = None,
        base_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        resolved_key = api_key or os.environ.get("GROQ_API_KEY")
        if not resolved_key:
            raise ValueError(
                "GROQ_API_KEY is required. Set it in the environment or pass api_key."
            )

        super().__init__(
            resolved_key,
            model=model or os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL),
            base_url=base_url
            or os.environ.get("GROQ_BASE_URL", DEFAULT_GROQ_BASE_URL),
            client=client,
        )


def create_llm_provider(
    provider_name: str | None = None,
) -> StructuredOutputProvider:
    """Create an LLM provider based on environment configuration."""
    selected_provider = (
        provider_name or os.environ.get("LLM_PROVIDER", "groq")
    ).lower()

    if selected_provider == "openai":
        return OpenAIStructuredOutputProvider()

    if selected_provider == "groq":
        return GroqStructuredOutputProvider()

    raise ValueError(
        f"Unsupported LLM provider: {selected_provider!r}. "
        "Supported providers: groq, openai."
    )
