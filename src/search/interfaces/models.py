"""Data models for web search requests and responses."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class SearchRequest(BaseModel):
    """Encapsulates a search query and execution constraints."""

    model_config = ConfigDict(frozen=True)

    query: str = Field(..., min_length=1, max_length=500, description="The query string to search.")
    max_results: int = Field(default=5, ge=1, le=20, description="Maximum number of results.")
    timeout: float | None = Field(default=None, ge=1.0, le=60.0, description="Optional request timeout in seconds.")


class SearchResultItem(BaseModel):
    """An individual search result."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(..., description="Title of the result page or resource.")
    url: str = Field(..., description="Canonical URL of the result.")
    snippet: str = Field(default="", description="Summary snippet or preview text.")
    source: str = Field(default="", description="Source domain or provider identifier.")
    extra: dict[str, Any] = Field(default_factory=dict, description="Optional extra metadata.")


class WebSearchResponse(BaseModel):
    """Complete structured response from a search provider."""

    model_config = ConfigDict(frozen=True)

    query: str = Field(..., description="The query that was executed.")
    results: list[SearchResultItem] = Field(default_factory=list, description="List of search result items.")
    total_results: int = Field(default=0, description="Total number of returned results.")
    provider_name: str = Field(default="", description="Name of the provider that performed the search.")
    latency_ms: float = Field(default=0.0, description="Execution duration in milliseconds.")
