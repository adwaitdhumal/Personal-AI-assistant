"""Interactive CLI script for testing the Personal AI Assistant (M1).

Demonstrates the end-to-end text conversation flow:
  User Terminal Input -> AgentOrchestrator -> LLMProvider -> Terminal Output

Usage:
    python scripts/run_assistant.py
"""

from __future__ import annotations

import asyncio
import sys

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.logging import setup_logging
from src.config.settings import get_settings
from src.llm.interfaces.exceptions import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from src.llm.providers.factory import create_llm_provider


async def main() -> None:
    settings = get_settings()

    # Configure structured logging to standard error with configured level
    setup_logging(
        level=settings.logging.level,
        log_format=settings.logging.format,
    )

    print("=" * 60)
    print("  Personal AI Assistant - Text Interface (M1)")
    print("=" * 60)

    # Validate provider configuration
    if not settings.llm.provider:
        print("\n[!] LLM provider is not configured.")
        print("    Please set LLM_PROVIDER in your .env file or environment.")
        print("    Example: LLM_PROVIDER=openai\n")
        return

    if not settings.llm.api_key:
        print(f"\n[!] API key not found for provider '{settings.llm.provider}'.")
        print("    Please set LLM_API_KEY in your .env file or environment.")
        print("    Example: LLM_API_KEY=sk-...\n")
        return

    try:
        provider = create_llm_provider(settings.llm)
    except Exception as err:
        print(f"\n[x] Failed to initialize provider '{settings.llm.provider}': {err}\n")
        return

    context = ConversationContext(
        system_prompt="You are a helpful, concise AI desktop assistant running on Windows.",
    )
    orchestrator = AgentOrchestrator(provider=provider, context=context)

    print(f"Provider: {provider.provider_name}")
    print(f"Model:    {settings.llm.model or 'default'}")
    print(f"Timeout:  {settings.llm.timeout}s")
    print("-" * 60)
    print("Commands:")
    print("  /clear   - Clear conversation history")
    print("  /history - Display current conversation messages")
    print("  /stream  - Toggle streaming mode (default: ON)")
    print("  /exit    - Exit assistant")
    print("=" * 60 + "\n")

    use_streaming = True

    while True:
        try:
            user_input = input("User > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting. Goodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("/exit", "/quit", "exit", "quit"):
            print("Goodbye!")
            break

        if user_input.lower() == "/clear":
            context.clear()
            print("[✓] Conversation history cleared.\n")
            continue

        if user_input.lower() == "/history":
            messages = context.get_messages()
            print(f"\n--- History ({len(messages)} messages) ---")
            for idx, msg in enumerate(messages, 1):
                preview = msg.content[:80] + ("..." if len(msg.content) > 80 else "")
                print(f"  {idx}. [{msg.role.value}] {preview}")
            print("----------------------------------\n")
            continue

        if user_input.lower() == "/stream":
            use_streaming = not use_streaming
            print(f"[✓] Streaming is now {'ON' if use_streaming else 'OFF'}.\n")
            continue

        print("\nAssistant > ", end="", flush=True)

        try:
            if use_streaming:
                async for token in orchestrator.handle_message_stream(user_input):
                    print(token, end="", flush=True)
                print("\n")
            else:
                response = await orchestrator.handle_message(user_input)
                print(response + "\n")
        except LLMAuthenticationError as err:
            print(f"\n[x] Authentication Error: {err}")
            print("    Please check that your API key is valid.\n")
        except LLMRateLimitError as err:
            print(f"\n[x] Rate Limit Error: {err}")
            print("    Please wait before sending more requests.\n")
        except LLMTimeoutError as err:
            print(f"\n[x] Request Timed Out: {err}")
            print("    The provider took too long to respond.\n")
        except LLMConnectionError as err:
            print(f"\n[x] Connection Error: {err}")
            print("    Failed to reach provider. Check network connection.\n")
        except LLMError as err:
            print(f"\n[x] Provider Error: {err}\n")
        except Exception as err:
            print(f"\n[x] Unexpected Error: {err}\n")


if __name__ == "__main__":
    asyncio.run(main())
