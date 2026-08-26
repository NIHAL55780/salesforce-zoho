from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx
import pytest

from app.scraper.web_scraper import (
    WebPageFetchError,
    extract_readable_text,
    fetch_web_page,
)


SAMPLE_HTML = """
<!DOCTYPE html>
<html>
  <head>
    <title>Salesforce Sales Cloud Pricing</title>
    <style>.hidden { display: none; }</style>
    <script>window.location = "http://evil.example";</script>
  </head>
  <body>
    <noscript>Enable JavaScript to continue.</noscript>
    <h1>Sales Cloud Plans</h1>
    <p>Essentials   edition for small teams.</p>
    <p>Professional edition with advanced automation.</p>
  </body>
</html>
"""


def test_successful_page_retrieval() -> None:
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.text = SAMPLE_HTML

    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = mock_response

    page = fetch_web_page(
        "https://www.salesforce.com/products/sales-cloud/pricing/",
        client=mock_client,
    )

    mock_client.get.assert_called_once()
    call_kwargs = mock_client.get.call_args.kwargs
    assert call_kwargs["headers"]["User-Agent"]
    assert page.url == "https://www.salesforce.com/products/sales-cloud/pricing/"
    assert page.title == "Salesforce Sales Cloud Pricing"
    assert "Sales Cloud Plans" in page.text
    assert "Essentials edition for small teams." in page.text
    assert isinstance(page.retrieved_at, datetime)
    assert page.retrieved_at.tzinfo == timezone.utc


def test_invalid_url_raises_fetch_error() -> None:
    with pytest.raises(WebPageFetchError, match="Invalid URL"):
        fetch_web_page("not-a-valid-url")


def test_http_error_raises_fetch_error() -> None:
    mock_request = httpx.Request("GET", "https://www.zoho.com/crm/pricing.html")
    mock_response = MagicMock()
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "Not Found",
        request=mock_request,
        response=httpx.Response(status_code=404, request=mock_request),
    )

    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = mock_response

    with pytest.raises(WebPageFetchError, match="HTTP error while fetching"):
        fetch_web_page("https://www.zoho.com/crm/pricing.html", client=mock_client)


def test_html_cleaning_normalizes_whitespace() -> None:
    title, text = extract_readable_text(SAMPLE_HTML)

    assert title == "Salesforce Sales Cloud Pricing"
    assert "Essentials edition for small teams." in text
    assert "Professional edition with advanced automation." in text
    assert "   " not in text


def test_script_style_and_noscript_are_removed() -> None:
    html = """
    <html>
      <head>
        <title>Feature Page</title>
        <style>body { color: red; }</style>
        <script>alert("ignore me");</script>
      </head>
      <body>
        <noscript>Hidden fallback</noscript>
        <p>Visible feature description.</p>
      </body>
    </html>
    """

    _, text = extract_readable_text(html)

    assert "Visible feature description." in text
    assert "window.location" not in text
    assert "alert(" not in text
    assert "display: none" not in text
    assert "Hidden fallback" not in text


def test_text_length_limiting() -> None:
    html = "<html><head><title>Long</title></head><body><p>" + ("A" * 200) + "</p></body></html>"

    _, text = extract_readable_text(html, max_text_length=100)

    assert len(text) == 100
    assert text == "A" * 100


def test_fetch_web_page_applies_text_length_limit() -> None:
    long_body = "Z" * 300
    html = f"<html><head><title>Long Page</title></head><body><p>{long_body}</p></body></html>"

    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.text = html

    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = mock_response

    page = fetch_web_page(
        "https://www.zoho.com/crm/features.html",
        client=mock_client,
        max_text_length=120,
    )

    assert len(page.text) == 120
