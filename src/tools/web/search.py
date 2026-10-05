"""Web search tool enabling controlled, structured web intelligence."""

from __future__ import annotations

from typing import Any

from src.search.interfaces.exceptions import (
    WebSearchConfigError,
    WebSearchError,
    WebSearchProviderError,
    WebSearchRateLimitError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import SearchRequest
from src.search.interfaces.provider import WebSearchProvider
from src.search.providers.factory import create_web_search_provider
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class WebSearchTool(BaseTool):
    """Tool enabling the assistant to search the web for up-to-date information.

    Security guarantees:
    - Read-only and non-destructive (safe permission tier).
    - Zero arbitrary URL fetching or browser crawling.
    - Zero shell execution or subprocess networking.
    - Queries are validated, length-capped, and results are bounded.
    - Provider is decoupled behind the WebSearchProvider abstraction.
    """

    DEFAULT_MAX_RESULTS = 5
    MAX_RESULTS_UPPER_BOUND = 10
    MAX_QUERY_LENGTH = 500

    def __init__(
        self,
        provider: WebSearchProvider | None = None,
        default_max_results: int = DEFAULT_MAX_RESULTS,
    ) -> None:
        self._provider_override = provider
        self._default_max_results = default_max_results

    @property
    def _provider(self) -> WebSearchProvider:
        """Lazily obtain search provider if not explicitly injected."""
        if self._provider_override is None:
            self._provider_override = create_web_search_provider()
        return self._provider_override

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Search the web for up-to-date information, news, documentation, or facts. "
            "Returns titles, URLs, snippets, and source domains."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query string (e.g. 'latest Python release', 'Windows 11 shortcuts').",
                },
                "max_results": {
                    "type": "integer",
                    "description": (
                        f"Maximum number of search results to return (between 1 and {self.MAX_RESULTS_UPPER_BOUND}, "
                        f"default {self.DEFAULT_MAX_RESULTS})."
                    ),
                    "default": self.DEFAULT_MAX_RESULTS,
                    "minimum": 1,
                    "maximum": self.MAX_RESULTS_UPPER_BOUND,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Validate search parameters, query provider, and return structured results."""
        raw_query = arguments.get("query")
        if not isinstance(raw_query, str):
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Argument 'query' must be a non-empty string.",
            )

        query = raw_query.strip()
        if not query:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Search query cannot be empty.",
            )

        if len(query) > self.MAX_QUERY_LENGTH:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search query exceeds maximum length of {self.MAX_QUERY_LENGTH} characters.",
            )

        # Validate and clamp max_results
        raw_max = arguments.get("max_results", self._default_max_results)
        try:
            max_results = int(raw_max)
        except (ValueError, TypeError):
            max_results = self._default_max_results

        max_results = max(1, min(self.MAX_RESULTS_UPPER_BOUND, max_results))

        request = SearchRequest(
            query=query,
            max_results=max_results,
        )

        try:
            response = await self._provider.search(request)
        except WebSearchConfigError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search configuration error: {exc}",
            )
        except WebSearchTimeoutError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search request timed out: {exc}",
            )
        except WebSearchRateLimitError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search rate limit exceeded: {exc}",
            )
        except WebSearchProviderError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search provider error: {exc}",
            )
        except WebSearchError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Search failed: {exc}",
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Unexpected error executing web search: {exc}",
            )

        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data={
                "query": response.query,
                "results": [item.model_dump() for item in response.results],
                "total_results": response.total_results,
                "provider": response.provider_name,
            },
        )
