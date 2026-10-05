"""Unit tests for WebSearchTool."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.search.interfaces.exceptions import (
    WebSearchConfigError,
    WebSearchProviderError,
    WebSearchRateLimitError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import SearchResultItem, WebSearchResponse
from src.search.providers.mock_provider import MockWebSearchProvider
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.web.search import WebSearchTool


class TestWebSearchTool:
    """Tests for WebSearchTool execution, validation, and permission handling."""

    def test_tool_metadata(self) -> None:
        tool = WebSearchTool()
        assert tool.name == "web_search"
        assert tool.permission_tier == "safe"
        schema = tool.parameters_schema
        assert "query" in schema["required"]
        assert "max_results" in schema["properties"]

    async def test_successful_search_execution(self) -> None:
        canned = [
            SearchResultItem(
                title="Python Release 3.13",
                url="https://www.python.org/downloads/release/python-3130/",
                snippet="Python 3.13 is now available.",
                source="python.org",
            )
        ]
        provider = MockWebSearchProvider(canned_results=canned)
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "latest python release", "max_results": 1})

        assert result.success is True
        assert result.tool_name == "web_search"
        assert result.result_data["query"] == "latest python release"
        assert result.result_data["total_results"] == 1
        assert len(result.result_data["results"]) == 1
        assert result.result_data["results"][0]["title"] == "Python Release 3.13"
        assert result.result_data["results"][0]["url"] == "https://www.python.org/downloads/release/python-3130/"
        assert result.result_data["provider"] == "mock"

    async def test_empty_results_handled_cleanly(self) -> None:
        provider = MockWebSearchProvider(canned_results=[])
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "query with no hits"})

        assert result.success is True
        assert result.result_data["total_results"] == 0
        assert result.result_data["results"] == []

    async def test_missing_or_non_string_query_fails_validation(self) -> None:
        tool = WebSearchTool()
        result = await tool.execute({"query": None})
        assert result.success is False
        assert "must be a non-empty string" in str(result.error)

        result2 = await tool.execute({})
        assert result2.success is False
        assert "must be a non-empty string" in str(result2.error)

    async def test_empty_string_query_fails_validation(self) -> None:
        tool = WebSearchTool()
        result = await tool.execute({"query": "   "})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_excessively_long_query_fails_validation(self) -> None:
        tool = WebSearchTool()
        long_query = "a" * 501
        result = await tool.execute({"query": long_query})
        assert result.success is False
        assert "exceeds maximum length" in str(result.error)

    async def test_max_results_clamping(self) -> None:
        provider = MockWebSearchProvider()
        tool = WebSearchTool(provider=provider)

        # Clamps upper bound to 10
        await tool.execute({"query": "clamping test", "max_results": 50})
        assert provider.recorded_requests[-1].max_results == 10

        # Clamps lower bound to 1
        await tool.execute({"query": "clamping test", "max_results": -5})
        assert provider.recorded_requests[-1].max_results == 1

        # Fallback on invalid non-integer string
        await tool.execute({"query": "clamping test", "max_results": "invalid"})
        assert provider.recorded_requests[-1].max_results == 5

    async def test_config_error_contained(self) -> None:
        provider = MockWebSearchProvider(simulate_error=WebSearchConfigError("API key missing", provider="mock"))
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "test"})
        assert result.success is False
        assert "configuration error" in str(result.error).lower()

    async def test_timeout_error_contained(self) -> None:
        provider = MockWebSearchProvider(simulate_error=WebSearchTimeoutError("Request timed out", provider="mock"))
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "test"})
        assert result.success is False
        assert "timed out" in str(result.error).lower()

    async def test_rate_limit_error_contained(self) -> None:
        provider = MockWebSearchProvider(simulate_error=WebSearchRateLimitError("Quota exceeded", provider="mock"))
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "test"})
        assert result.success is False
        assert "rate limit exceeded" in str(result.error).lower()

    async def test_provider_error_contained(self) -> None:
        provider = MockWebSearchProvider(simulate_error=WebSearchProviderError("Upstream 500", provider="mock"))
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "test"})
        assert result.success is False
        assert "provider error" in str(result.error).lower()

    async def test_unexpected_exception_contained(self) -> None:
        provider = MockWebSearchProvider(simulate_error=RuntimeError("Unexpected crash"))
        tool = WebSearchTool(provider=provider)

        result = await tool.execute({"query": "test"})
        assert result.success is False
        assert "unexpected error" in str(result.error).lower()

    def test_permission_manager_evaluates_web_search_as_safe(self) -> None:
        tool = WebSearchTool()
        manager = PermissionManager()

        decision = manager.evaluate(tool, {"query": "standard search query"})
        assert decision.allowed is True
        assert decision.tier == PermissionTier.SAFE

    def test_permission_manager_allows_complex_natural_language_queries(self) -> None:
        """Verify queries with characters like &, $, <, > do not trigger shell false positives."""
        tool = WebSearchTool()
        manager = PermissionManager()

        queries = [
            "Python & Rust comparison",
            "Apple stock $AAPL vs Microsoft $MSFT",
            "What does a > b mean in Python?",
            "AT&T corporate headquarters",
        ]
        for q in queries:
            decision = manager.evaluate(tool, {"query": q})
            assert decision.allowed is True, f"Query '{q}' should not be blocked."
