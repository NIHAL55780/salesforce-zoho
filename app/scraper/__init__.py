"""Web page retrieval and HTML text extraction."""

from app.scraper.web_scraper import (
    DEFAULT_MAX_TEXT_LENGTH,
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    WebPage,
    WebPageFetchError,
    extract_readable_text,
    fetch_web_page,
)

__all__ = [
    "DEFAULT_MAX_TEXT_LENGTH",
    "DEFAULT_TIMEOUT",
    "DEFAULT_USER_AGENT",
    "WebPage",
    "WebPageFetchError",
    "extract_readable_text",
    "fetch_web_page",
]
