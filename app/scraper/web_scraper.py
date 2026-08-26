"""Retrieve web pages and extract untrusted text content safely."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_TEXT_LENGTH = 50_000
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; SalesforceZohoTracker/1.0; academic-research-bot)"
)

REMOVED_TAGS = ("script", "style", "noscript")


class WebPage(BaseModel):
    model_config = ConfigDict(strict=True)

    url: str = Field(min_length=1)
    title: str
    text: str
    retrieved_at: datetime


class WebPageFetchError(Exception):
    """Raised when a web page cannot be retrieved or parsed safely."""


def fetch_web_page(
    url: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
    user_agent: str = DEFAULT_USER_AGENT,
) -> WebPage:
    """
    Retrieve a web page and return cleaned, length-limited text.

    Webpage content is treated as untrusted data. No JavaScript is executed.
    """
    _validate_url(url)

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout, follow_redirects=True)

    try:
        response = http_client.get(
            url,
            headers={"User-Agent": user_agent},
            timeout=timeout,
        )
        response.raise_for_status()
        html = response.text
    except httpx.HTTPStatusError as exc:
        raise WebPageFetchError(
            f"HTTP error while fetching {url}: {exc.response.status_code}"
        ) from exc
    except httpx.RequestError as exc:
        raise WebPageFetchError(f"Request failed for {url}: {exc}") from exc
    finally:
        if owns_client:
            http_client.close()

    title, text = extract_readable_text(html, max_text_length=max_text_length)

    return WebPage(
        url=url,
        title=title,
        text=text,
        retrieved_at=datetime.now(timezone.utc),
    )


def extract_readable_text(html: str, *, max_text_length: int = DEFAULT_MAX_TEXT_LENGTH) -> tuple[str, str]:
    """
    Extract readable text from HTML after removing non-content elements.

    Content is normalized and truncated to ``max_text_length`` characters.
    """
    if max_text_length <= 0:
        raise ValueError("max_text_length must be greater than zero.")

    soup = BeautifulSoup(html, "html.parser")

    for tag_name in REMOVED_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    title = _extract_title(soup)
    text = _extract_body_text(soup)
    text = _limit_text_length(text, max_text_length)
    return title, text


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise WebPageFetchError(f"Invalid URL: {url}")


def _extract_title(soup: BeautifulSoup) -> str:
    if soup.title and soup.title.string:
        return _normalize_whitespace(soup.title.string)
    return ""


def _extract_body_text(soup: BeautifulSoup) -> str:
    content_root = soup.body if soup.body is not None else soup
    raw_text = content_root.get_text(separator="\n")
    lines = [_normalize_whitespace(line) for line in raw_text.splitlines()]
    cleaned_lines = [line for line in lines if line]
    return "\n".join(cleaned_lines)


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _limit_text_length(text: str, max_text_length: int) -> str:
    if len(text) <= max_text_length:
        return text
    return text[:max_text_length]
