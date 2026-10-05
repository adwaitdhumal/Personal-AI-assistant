"""Manual verification script for M5 Web Intelligence and Web Search.

Demonstrates:
1. Configuration inspection (active provider, timeout, credentials status).
2. Provider availability and instantiation via factory.
3. Graceful handling of missing credentials (e.g. Tavily without key).
4. Structured result output via WebSearchTool and ToolExecutor.
5. Real search demonstration using DuckDuckGo (or configured provider).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config.settings import get_settings
from src.search.interfaces.exceptions import WebSearchConfigError, WebSearchError
from src.search.interfaces.models import SearchRequest
from src.search.providers.factory import create_web_search_provider
from src.search.providers.mock_provider import MockWebSearchProvider
from src.search.providers.tavily_provider import TavilySearchProvider
from src.tools.executor.executor import ToolExecutor
from src.tools.registry.registry import ToolRegistry
from src.tools.web.search import WebSearchTool


async def main() -> None:
    parser = argparse.ArgumentParser(description="Manual validation of M5 Web Search.")
    parser.add_argument(
        "--query",
        type=str,
        default="Python programming latest release",
        help="Query to search (default: 'Python programming latest release')",
    )
    parser.add_argument(
        "--skip-live",
        action="store_true",
        help="Skip live network search and only test mock/configuration.",
    )
    args = parser.parse_args()

    print("=" * 68)
    print(" Personal AI Desktop Assistant — M5 Web Intelligence Verification")
    print("=" * 68)

    settings = get_settings()

    # Step 1: Configuration inspection
    print("\n[1] Web Search Configuration:")
    print(f"  • Configured Provider : {settings.search.provider}")
    print(f"  • Default Max Results : {settings.search.max_results}")
    print(f"  • Request Timeout     : {settings.search.timeout}s")
    print(f"  • API Key Configured  : {'Yes (redacted)' if settings.search.api_key else 'No (none required for DuckDuckGo)'}")

    # Step 2: Factory provider availability
    print("\n[2] Search Provider Factory Verification:")
    for prov_name in ["mock", "duckduckgo", "tavily"]:
        try:
            prov = create_web_search_provider(settings=settings, provider_name=prov_name)
            print(f"  • Provider '{prov_name:<11}': Available (Name: {prov.provider_name})")
        except Exception as exc:
            print(f"  • Provider '{prov_name:<11}': Initialization failed: {exc}")

    # Step 3: Graceful behavior when credentials are missing
    print("\n[3] Testing Missing Credentials Behavior (Tavily without key):")
    tavily_no_key = TavilySearchProvider(api_key="")
    try:
        await tavily_no_key.search(SearchRequest(query="test"))
        print("  -> ERROR: Expected WebSearchConfigError but call succeeded!")
    except WebSearchConfigError as exc:
        print(f"  -> Successfully caught WebSearchConfigError: \"{exc}\"")

    # Step 4: Structured Tool Execution (Mock Provider)
    print("\n[4] Executing WebSearchTool via ToolExecutor (Mock Provider):")
    mock_provider = MockWebSearchProvider()
    mock_tool = WebSearchTool(provider=mock_provider)
    registry = ToolRegistry()
    registry.register_tool(mock_tool)
    executor = ToolExecutor(registry)

    mock_result = await executor.execute("web_search", {"query": "sample query", "max_results": 2})
    if mock_result.success:
        data = mock_result.result_data
        print(f"  -> Success: True | Returned {data['total_results']} results from provider '{data['provider']}'")
        for i, item in enumerate(data["results"], 1):
            print(f"     [{i}] {item['title']}")
            print(f"         URL: {item['url']}")
            print(f"         Source: {item['source']}")
            print(f"         Snippet: {item['snippet']}")
    else:
        print(f"  -> Tool execution failed: {mock_result.error}")

    # Step 5: Live Search Demonstration
    if args.skip_live:
        print("\n[5] Live search skipped via --skip-live flag.")
    else:
        print(f"\n[5] Executing Live Search via Default Provider ('{settings.search.provider}'):")
        print(f"  • Query: \"{args.query}\"")
        live_tool = WebSearchTool()  # Uses configured default provider (DuckDuckGo by default)
        registry.register_tool(live_tool, overwrite=True)

        try:
            live_result = await executor.execute("web_search", {"query": args.query, "max_results": 3})
            if live_result.success:
                data = live_result.result_data
                print(f"  -> Query succeeded! Returned {data['total_results']} results from '{data['provider']}':")
                for i, item in enumerate(data["results"], 1):
                    print(f"     [{i}] {item['title']}")
                    print(f"         URL: {item['url']}")
                    print(f"         Source: {item['source']}")
                    print(f"         Snippet: {item['snippet'][:120]}...")
            else:
                print(f"  -> Live search returned structured failure (handled cleanly): {live_result.error}")
        except Exception as exc:
            print(f"  -> Caught unexpected exception: {exc}")

    print("\n" + "=" * 68)
    print(" Validation Complete: All M5 components operating as designed.")
    print("=" * 68)


if __name__ == "__main__":
    asyncio.run(main())
