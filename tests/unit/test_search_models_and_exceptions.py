"""Unit tests for web search data models and exceptions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.search.interfaces.exceptions import (
    WebSearchConfigError,
    WebSearchError,
    WebSearchProviderError,
    WebSearchRateLimitError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import (
    SearchRequest,
    SearchResultItem,
    WebSearchResponse,
)


class TestSearchModelsAndExceptions:
    """Tests for typed models and error hierarchy in search subsystem."""

    def test_search_request_valid(self) -> None:
        req = SearchRequest(query="python 3.12 release date", max_results=5)
        assert req.query == "python 3.12 release date"
        assert req.max_results == 5
        assert req.timeout is None

    def test_search_request_validation_empty_query_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(query="")

    def test_search_request_bounds(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(query="test", max_results=0)
        with pytest.raises(ValidationError):
            SearchRequest(query="test", max_results=25)

    def test_search_result_item(self) -> None:
        item = SearchResultItem(
            title="Official Python Site",
            url="https://www.python.org",
            snippet="The official home of Python.",
            source="python.org",
            extra={"rank": 1},
        )
        assert item.title == "Official Python Site"
        assert item.url == "https://www.python.org"
        assert item.source == "python.org"
        assert item.extra["rank"] == 1

    def test_web_search_response(self) -> None:
        item = SearchResultItem(
            title="Python News",
            url="https://news.python.org",
            snippet="Latest news.",
            source="python.org",
        )
        resp = WebSearchResponse(
            query="python news",
            results=[item],
            total_results=1,
            provider_name="mock",
            latency_ms=12.5,
        )
        assert resp.total_results == 1
        assert resp.provider_name == "mock"
        assert resp.latency_ms == 12.5

    def test_exception_inheritance(self) -> None:
        base = WebSearchError("base error", provider="test")
        assert isinstance(base, Exception)
        assert base.provider == "test"

        cfg_err = WebSearchConfigError("missing key", provider="tavily")
        assert isinstance(cfg_err, WebSearchError)

        rate_err = WebSearchRateLimitError("rate limited", provider="ddg")
        assert isinstance(rate_err, WebSearchError)

        timeout_err = WebSearchTimeoutError("timed out", provider="mock")
        assert isinstance(timeout_err, WebSearchError)

        prov_err = WebSearchProviderError("http 500", provider="test")
        assert isinstance(prov_err, WebSearchError)
