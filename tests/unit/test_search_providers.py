"""Unit tests for WebSearchProvider implementations and factory."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.config.settings import AppSettings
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
from src.search.interfaces.provider import WebSearchProvider
from src.search.providers.duckduckgo_provider import DuckDuckGoSearchProvider
from src.search.providers.factory import create_web_search_provider
from src.search.providers.mock_provider import MockWebSearchProvider
from src.search.providers.tavily_provider import TavilySearchProvider


class TestMockWebSearchProvider:
    """Tests for MockWebSearchProvider behavior."""

    def test_satisfies_protocol(self) -> None:
        provider = MockWebSearchProvider()
        assert isinstance(provider, WebSearchProvider)
        assert provider.provider_name == "mock"

    async def test_search_default_generated_results(self) -> None:
        provider = MockWebSearchProvider()
        req = SearchRequest(query="python tutorials", max_results=2)
        resp = await provider.search(req)

        assert resp.query == "python tutorials"
        assert len(resp.results) == 2
        assert resp.total_results == 2
        assert "python tutorials" in resp.results[0].title
        assert len(provider.recorded_requests) == 1

    async def test_search_canned_results(self) -> None:
        canned = [
            SearchResultItem(
                title="Canned 1",
                url="https://canned.com/1",
                snippet="Snippet 1",
                source="canned.com",
            ),
            SearchResultItem(
                title="Canned 2",
                url="https://canned.com/2",
                snippet="Snippet 2",
                source="canned.com",
            ),
        ]
        provider = MockWebSearchProvider(canned_results=canned)
        req = SearchRequest(query="anything", max_results=1)
        resp = await provider.search(req)

        assert len(resp.results) == 1
        assert resp.results[0].title == "Canned 1"

    async def test_search_simulated_error(self) -> None:
        provider = MockWebSearchProvider(simulate_error=WebSearchTimeoutError("Timed out"))
        req = SearchRequest(query="fail query")

        with pytest.raises(WebSearchTimeoutError):
            await provider.search(req)


class TestDuckDuckGoSearchProvider:
    """Tests for DuckDuckGoSearchProvider using mocked HTTP responses."""

    def test_satisfies_protocol(self) -> None:
        provider = DuckDuckGoSearchProvider()
        assert isinstance(provider, WebSearchProvider)
        assert provider.provider_name == "duckduckgo"

    @patch("httpx.AsyncClient.post")
    async def test_successful_search_parsing(self, mock_post: AsyncMock) -> None:
        mock_html = """
        <html>
        <body>
            <div class="result results_links">
                <a class="result__url" href="https://www.python.org">python.org</a>
                <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.python.org&rut=1">Welcome to Python.org</a>
                <a class="result__snippet" href="#">The official home of the Python Programming Language.</a>
            </div>
            <div class="result results_links">
                <a class="result__a" href="https://docs.python.org/3/">Python 3 Documentation</a>
                <a class="result__snippet" href="#">Browse official documentation and tutorial.</a>
            </div>
        </body>
        </html>
        """
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.text = mock_html
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        provider = DuckDuckGoSearchProvider()
        req = SearchRequest(query="python official", max_results=2)
        resp = await provider.search(req)

        assert resp.query == "python official"
        assert len(resp.results) == 2
        assert resp.results[0].title == "Welcome to Python.org"
        assert resp.results[0].url == "https://www.python.org"
        assert resp.results[0].source == "www.python.org"
        assert "official home" in resp.results[0].snippet

        assert resp.results[1].title == "Python 3 Documentation"
        assert resp.results[1].url == "https://docs.python.org/3/"
        assert resp.results[1].source == "docs.python.org"

    @patch("httpx.AsyncClient.post")
    async def test_empty_results_page(self, mock_post: AsyncMock) -> None:
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.text = "<html><body><div class='no-results'>No results found</div></body></html>"
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        provider = DuckDuckGoSearchProvider()
        req = SearchRequest(query="zxcvbnmasdfghjklqwerty")
        resp = await provider.search(req)

        assert resp.results == []
        assert resp.total_results == 0

    @patch("httpx.AsyncClient.post", side_effect=httpx.TimeoutException("Timeout connecting"))
    async def test_timeout_translates_to_websearch_timeout_error(self, mock_post: AsyncMock) -> None:
        provider = DuckDuckGoSearchProvider()
        req = SearchRequest(query="timeout test")

        with pytest.raises(WebSearchTimeoutError) as exc_info:
            await provider.search(req)
        assert "timed out" in str(exc_info.value).lower()
        assert exc_info.value.provider == "duckduckgo"

    @patch("httpx.AsyncClient.post")
    async def test_http_error_translates_to_provider_error(self, mock_post: AsyncMock) -> None:
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 503
        mock_post.side_effect = httpx.HTTPStatusError("Service Unavailable", request=MagicMock(), response=mock_resp)

        provider = DuckDuckGoSearchProvider()
        req = SearchRequest(query="error test")

        with pytest.raises(WebSearchProviderError) as exc_info:
            await provider.search(req)
        assert "503" in str(exc_info.value)

    @patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("Network unreachable"))
    async def test_network_connection_error(self, mock_post: AsyncMock) -> None:
        provider = DuckDuckGoSearchProvider()
        req = SearchRequest(query="network test")

        with pytest.raises(WebSearchProviderError) as exc_info:
            await provider.search(req)
        assert "network connection failed" in str(exc_info.value).lower()


class TestTavilySearchProvider:
    """Tests for TavilySearchProvider."""

    def test_satisfies_protocol(self) -> None:
        provider = TavilySearchProvider(api_key="tvly-mock-key")
        assert isinstance(provider, WebSearchProvider)
        assert provider.provider_name == "tavily"

    async def test_missing_api_key_raises_config_error(self) -> None:
        provider = TavilySearchProvider(api_key="")
        req = SearchRequest(query="tavily test")

        with pytest.raises(WebSearchConfigError) as exc_info:
            await provider.search(req)
        assert "requires an api key" in str(exc_info.value).lower()

    @patch("httpx.AsyncClient.post")
    async def test_successful_tavily_search(self, mock_post: AsyncMock) -> None:
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "results": [
                {
                    "title": "Tavily Search Result",
                    "url": "https://example.com/tavily",
                    "content": "Useful snippet from Tavily API.",
                }
            ]
        }
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        provider = TavilySearchProvider(api_key="tvly-test")
        req = SearchRequest(query="test query")
        resp = await provider.search(req)

        assert len(resp.results) == 1
        assert resp.results[0].title == "Tavily Search Result"
        assert resp.results[0].url == "https://example.com/tavily"
        assert resp.results[0].snippet == "Useful snippet from Tavily API."
        assert resp.results[0].source == "example.com"

    @patch("httpx.AsyncClient.post")
    async def test_auth_failure_raises_config_error(self, mock_post: AsyncMock) -> None:
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 401
        mock_post.return_value = mock_resp

        provider = TavilySearchProvider(api_key="invalid-key")
        req = SearchRequest(query="auth test")

        with pytest.raises(WebSearchConfigError) as exc_info:
            await provider.search(req)
        assert "authentication failed" in str(exc_info.value).lower()

    @patch("httpx.AsyncClient.post")
    async def test_rate_limit_raises_rate_limit_error(self, mock_post: AsyncMock) -> None:
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 429
        mock_post.return_value = mock_resp

        provider = TavilySearchProvider(api_key="tvly-test")
        req = SearchRequest(query="rate limit test")

        with pytest.raises(WebSearchRateLimitError):
            await provider.search(req)


class TestWebSearchFactory:
    """Tests for create_web_search_provider factory."""

    def test_create_mock_provider(self) -> None:
        provider = create_web_search_provider(provider_name="mock")
        assert isinstance(provider, MockWebSearchProvider)

    def test_create_duckduckgo_provider(self) -> None:
        provider = create_web_search_provider(provider_name="duckduckgo")
        assert isinstance(provider, DuckDuckGoSearchProvider)

    def test_create_tavily_provider(self) -> None:
        settings = AppSettings()
        provider = create_web_search_provider(settings=settings, provider_name="tavily")
        assert isinstance(provider, TavilySearchProvider)

    def test_unsupported_provider_raises_value_error(self) -> None:
        with pytest.raises(ValueError) as exc_info:
            create_web_search_provider(provider_name="bing_unsupported")
        assert "Unsupported web search provider" in str(exc_info.value)
