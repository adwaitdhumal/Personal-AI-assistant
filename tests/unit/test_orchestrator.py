"""Unit tests for AgentOrchestrator."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.exceptions import LLMAuthenticationError, LLMError, LLMTimeoutError
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    MessageRole,
    TokenUsage,
)
from src.llm.interfaces.provider import LLMProvider
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.registry.registry import ToolRegistry


class DummyConfirmTool(BaseTool):
    """Tool requiring user confirmation."""

    name = "dummy_confirm"
    description = "A privileged action requiring user confirmation."
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
        },
        "required": ["action"],
    }
    permission_tier = "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        action = arguments.get("action", "")
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data=f"CONFIRMED_ACTION: {action}",
        )


class MockLLMProvider:
    """Mock provider satisfying LLMProvider protocol for unit testing."""

    def __init__(self, responses: list[str] | None = None) -> None:
        self._responses = responses or ["Mock assistant reply"]
        self._call_count = 0
        self.received_messages: list[list[Message]] = []
        self.received_kwargs: list[dict[str, Any]] = []
        self.received_stream_kwargs: list[dict[str, Any]] = []
        self.stream_closed = False

    @property
    def provider_name(self) -> str:
        return "mock"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        self.received_messages.append(messages)
        self.received_kwargs.append(dict(kwargs))
        idx = min(self._call_count, len(self._responses) - 1)
        content = self._responses[idx]
        self._call_count += 1
        return LLMResponse(
            content=content,
            model="mock-v1",
            usage=TokenUsage(prompt_tokens=5, completion_tokens=10),
            finish_reason="stop",
        )

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        self.received_messages.append(messages)
        self.received_stream_kwargs.append(dict(kwargs))
        idx = min(self._call_count, len(self._responses) - 1)
        full_text = self._responses[idx]
        self._call_count += 1
        try:
            for word in full_text.split(" "):
                yield LLMResponseChunk(content=word + " ", model="mock-v1")
        finally:
            self.stream_closed = True


class FailingMockLLMProvider:
    """Mock provider that simulates API failures."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    @property
    def provider_name(self) -> str:
        return "failing-mock"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        raise self._error

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        raise self._error
        yield LLMResponseChunk()  # pragma: no cover


class TestAgentOrchestrator:
    """Tests for AgentOrchestrator."""

    def test_satisfies_contract_and_initialization(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider, system_prompt="System instructions")
        assert orchestrator.provider is provider
        assert orchestrator.context.system_prompt == "System instructions"
        assert orchestrator.context.message_count == 0

    async def test_handle_message_success(self) -> None:
        provider = MockLLMProvider(responses=["The capital of France is Paris."])
        orchestrator = AgentOrchestrator(provider=provider)

        result = await orchestrator.handle_message("What is the capital of France?")

        assert result == "The capital of France is Paris."
        assert orchestrator.context.message_count == 2  # 1 user + 1 assistant

        messages = orchestrator.context.get_messages()
        assert messages[0].role == MessageRole.USER
        assert messages[0].content == "What is the capital of France?"
        assert messages[1].role == MessageRole.ASSISTANT
        assert messages[1].content == "The capital of France is Paris."

    async def test_handle_message_multi_turn(self) -> None:
        provider = MockLLMProvider(
            responses=["My name is Assistant.", "You asked what my name is."]
        )
        orchestrator = AgentOrchestrator(provider=provider)

        reply1 = await orchestrator.handle_message("Who are you?")
        assert reply1 == "My name is Assistant."

        reply2 = await orchestrator.handle_message("What did I just ask?")
        assert reply2 == "You asked what my name is."

        assert orchestrator.context.message_count == 4
        # Verify provider received cumulative history on turn 2
        assert len(provider.received_messages[1]) == 3  # user1, assistant1, user2

    async def test_empty_user_input_raises_value_error(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider)

        with pytest.raises(ValueError) as exc_info:
            await orchestrator.handle_message("")
        assert "User input cannot be empty" in str(exc_info.value)

        with pytest.raises(ValueError):
            await orchestrator.handle_message("   ")

    async def test_handle_message_stream_success(self) -> None:
        provider = MockLLMProvider(responses=["Hello beautiful world"])
        orchestrator = AgentOrchestrator(provider=provider)

        tokens: list[str] = []
        async for token in orchestrator.handle_message_stream("Greet the world"):
            tokens.append(token)

        assert "".join(tokens).strip() == "Hello beautiful world"
        # Context should contain the full accumulated response
        assert orchestrator.context.message_count == 2
        last_msg = orchestrator.context.get_messages()[-1]
        assert last_msg.role == MessageRole.ASSISTANT
        assert last_msg.content.strip() == "Hello beautiful world"

    async def test_empty_input_on_stream_raises_value_error(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider)

        with pytest.raises(ValueError):
            async for _ in orchestrator.handle_message_stream("   "):
                pass  # pragma: no cover

    async def test_error_propagation_authentication(self) -> None:
        failing_provider = FailingMockLLMProvider(
            LLMAuthenticationError("Bad credentials", provider="test", status_code=401)
        )
        orchestrator = AgentOrchestrator(provider=failing_provider)

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await orchestrator.handle_message("Hi")
        assert exc_info.value.status_code == 401

    async def test_error_propagation_timeout(self) -> None:
        failing_provider = FailingMockLLMProvider(
            LLMTimeoutError("Timed out after 30s", provider="test")
        )
        orchestrator = AgentOrchestrator(provider=failing_provider)

        with pytest.raises(LLMTimeoutError):
            await orchestrator.handle_message("Hi")

    async def test_handle_message_strips_orchestration_arguments(self) -> None:
        """Orchestrator must pop and not pass orchestration arguments to the LLMProvider."""
        provider = MockLLMProvider(responses=["Done."])
        orchestrator = AgentOrchestrator(provider=provider)

        async def fake_confirm(tool_call: Any) -> bool:
            return True

        def fake_activity(tool_name: str, desc: str) -> None:
            pass

        res = await orchestrator.handle_message(
            "Hello",
            on_confirmation=fake_confirm,
            on_tool_activity=fake_activity,
            cancellation_event=asyncio.Event(),
            cancellation_token="token-123",
            cancel_event=asyncio.Event(),
            temperature=0.5,
        )

        assert res == "Done."
        assert len(provider.received_kwargs) == 1
        rec_kw = provider.received_kwargs[0]
        assert rec_kw["temperature"] == 0.5
        for forbidden in (
            "on_confirmation",
            "on_tool_activity",
            "cancellation_event",
            "cancellation_token",
            "cancel_event",
            "use_planning",
        ):
            assert forbidden not in rec_kw

    async def test_handle_message_stream_strips_orchestration_arguments(self) -> None:
        """Orchestrator streaming must pop and not pass orchestration arguments to LLMProvider."""
        provider = MockLLMProvider(responses=["Streamed reply"])
        orchestrator = AgentOrchestrator(provider=provider)

        async def fake_confirm(tool_call: Any) -> bool:
            return True

        def fake_activity(tool_name: str, desc: str) -> None:
            pass

        tokens = []
        async for token in orchestrator.handle_message_stream(
            "Hello stream",
            on_confirmation=fake_confirm,
            on_tool_activity=fake_activity,
            cancellation_event=asyncio.Event(),
            cancellation_token=MagicMock(),
            cancel_event=asyncio.Event(),
            max_tokens=100,
        ):
            tokens.append(token)

        assert "".join(tokens).strip() == "Streamed reply"
        assert len(provider.received_stream_kwargs) == 1
        rec_kw = provider.received_stream_kwargs[0]
        assert rec_kw["max_tokens"] == 100
        for forbidden in (
            "on_confirmation",
            "on_tool_activity",
            "cancellation_event",
            "cancellation_token",
            "cancel_event",
            "use_planning",
        ):
            assert forbidden not in rec_kw

    async def test_handle_message_invokes_on_confirmation_for_gated_tool_when_approved(self) -> None:
        """When a tool requires confirmation, on_confirmation is awaited and approval allows execution."""
        registry = ToolRegistry()
        registry.register_tool(DummyConfirmTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        tool_call_json = '{"tool": "dummy_confirm", "arguments": {"action": "wipe_disk"}}'
        provider = MockLLMProvider(responses=[tool_call_json, "Action executed successfully."])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        confirmed_calls = []

        async def on_confirm(tc: Any) -> bool:
            confirmed_calls.append(tc)
            return True

        reply = await orchestrator.handle_message("Run privileged tool", on_confirmation=on_confirm)

        assert reply == "Action executed successfully."
        assert len(confirmed_calls) == 1
        assert confirmed_calls[0].tool_name == "dummy_confirm"
        assert confirmed_calls[0].arguments == {"action": "wipe_disk"}

        # Verify tool output was recorded in context
        tool_messages = [m for m in orchestrator.context.get_messages() if m.role == MessageRole.TOOL]
        assert len(tool_messages) == 1
        assert "CONFIRMED_ACTION: wipe_disk" in tool_messages[0].content

    async def test_handle_message_invokes_on_confirmation_for_gated_tool_when_denied(self) -> None:
        """When a user denies confirmation, the tool execution is blocked and denial recorded."""
        registry = ToolRegistry()
        registry.register_tool(DummyConfirmTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        tool_call_json = '{"tool": "dummy_confirm", "arguments": {"action": "delete_db"}}'
        provider = MockLLMProvider(responses=[tool_call_json, "Permission was denied."])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        async def on_confirm(tc: Any) -> bool:
            return False  # Denied

        reply = await orchestrator.handle_message("Delete database", on_confirmation=on_confirm)

        assert reply == "Permission was denied."
        tool_messages = [m for m in orchestrator.context.get_messages() if m.role == MessageRole.TOOL]
        assert len(tool_messages) == 1
        assert "requires explicit user confirmation" in tool_messages[0].content

    async def test_handle_message_invokes_on_tool_activity(self) -> None:
        """Tool execution emits on_tool_activity progress notifications."""
        registry = ToolRegistry()
        registry.register_tool(DummyConfirmTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        tool_call_json = '{"tool": "dummy_confirm", "arguments": {"action": "status"}}'
        provider = MockLLMProvider(responses=[tool_call_json, "Done."])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        activity_events = []

        def on_activity(name: str, desc: str) -> None:
            activity_events.append((name, desc))

        await orchestrator.handle_message(
            "Check status",
            on_confirmation=AsyncMock(return_value=True),
            on_tool_activity=on_activity,
        )

        assert len(activity_events) == 1
        assert activity_events[0][0] == "dummy_confirm"
        assert "dummy_confirm" in activity_events[0][1]

    async def test_handle_message_use_planning_forwards_confirmation_callback(self) -> None:
        """Passing use_planning=True in handle_message forwards on_confirmation to plan_and_execute."""
        mock_planner = MagicMock()
        plan_result = MagicMock()
        plan_result.final_response = "Plan completed"
        mock_planner.execute_objective = AsyncMock(return_value=plan_result)

        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider, planner=mock_planner)

        async def fake_confirm(step: Any) -> bool:
            return True

        res = await orchestrator.handle_message(
            "Plan my schedule",
            use_planning=True,
            on_confirmation=fake_confirm,
        )

        assert res == "Plan completed"
        mock_planner.execute_objective.assert_awaited_once_with(
            objective="Plan my schedule",
            on_confirmation=fake_confirm,
        )

    async def test_handle_message_stream_cancellation_and_partial_response(self) -> None:
        """Cancelling stream stops token yielding, closes stream, and saves partial response in context."""
        provider = MockLLMProvider(responses=["WordOne WordTwo WordThree WordFour WordFive"])
        orchestrator = AgentOrchestrator(provider=provider)

        cancel_event = asyncio.Event()
        received_tokens = []

        async for token in orchestrator.handle_message_stream("Count up", cancellation_event=cancel_event):
            received_tokens.append(token.strip())
            if len(received_tokens) == 2:
                cancel_event.set()

        # Caller receives only the tokens emitted prior to cancellation
        assert received_tokens == ["WordOne", "WordTwo"]

        # Stream was safely closed
        assert provider.stream_closed is True

        # Context contains the partial response accumulated up to cancellation
        messages = list(orchestrator.context.get_messages())
        assert len(messages) == 2
        assert messages[0].role == MessageRole.USER
        assert messages[0].content == "Count up"
        assert messages[1].role == MessageRole.ASSISTANT
        assert messages[1].content == "WordOne WordTwo "

    async def test_post_tool_execution_http_429_returns_deterministic_response(self) -> None:
        """Simulate LLM throwing Groq/OpenAI HTTP 429 rate limit error after tool execution."""
        from src.tools.windows.app_launcher import AppLauncherTool
        from src.llm.interfaces.exceptions import LLMRateLimitError

        registry = ToolRegistry()
        launcher = AppLauncherTool(approved_apps={"notepad": ["notepad.exe"]})
        registry.register_tool(launcher)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        class RateLimited429Provider(MockLLMProvider):
            def __init__(self) -> None:
                super().__init__(responses=['{"tool": "open_application", "arguments": {"application": "Notepad"}}'])
                self.calls = 0

            async def complete(self, messages: list[Message], **kwargs: object) -> LLMResponse:
                self.calls += 1
                if self.calls == 1:
                    return await super().complete(messages, **kwargs)
                raise LLMRateLimitError(
                    "HTTP Request: POST https://api.groq.com/openai/v1/chat/completions 429 Too Many Requests",
                    provider="groq",
                    status_code=429,
                )

        provider = RateLimited429Provider()
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        with patch("asyncio.create_subprocess_exec") as mock_proc:
            mock_proc.return_value = MagicMock(pid=1234)
            # The tool executes successfully; the turn 2 LLM call raises 429; orchestrator returns deterministic confirmation
            response = await orchestrator.handle_message("please bring up notepad")

        assert response == "Opening Notepad."
        messages = list(orchestrator.context.get_messages())
        assistant_msgs = [m for m in messages if m.role == MessageRole.ASSISTANT]
        assert any("Opening Notepad." in m.content for m in assistant_msgs)

    async def test_post_tool_execution_failed_tool_does_not_claim_success_on_rate_limit(self) -> None:
        """When a tool fails and subsequent LLM call hits 429 rate limit, never claim success."""
        from src.tools.windows.app_launcher import AppLauncherTool
        from src.llm.interfaces.exceptions import LLMRateLimitError

        registry = ToolRegistry()
        launcher = AppLauncherTool()  # Empty default registry, requested app not installed
        registry.register_tool(launcher)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        class RateLimited429Provider(MockLLMProvider):
            def __init__(self) -> None:
                super().__init__(responses=['{"tool": "open_application", "arguments": {"application": "nonexistent_app"}}'])
                self.calls = 0

            async def complete(self, messages: list[Message], **kwargs: object) -> LLMResponse:
                self.calls += 1
                if self.calls == 1:
                    return await super().complete(messages, **kwargs)
                raise LLMRateLimitError("Groq 429 Too Many Requests", provider="groq", status_code=429)

        provider = RateLimited429Provider()
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        response = await orchestrator.handle_message("launch nonexistent_app")
        # Must report failure cleanly without claiming success
        assert "couldn't open" in response.lower() or "not installed" in response.lower() or "not found" in response.lower()
        assert "Opening" not in response

    async def test_post_tool_execution_llm_rate_limit_fallback_response(self) -> None:
        """When LLM throws LLMError after a tool executes (e.g. HTTP 429), return resilient fallback."""
        from src.tools.windows.app_launcher import AppLauncherTool

        registry = ToolRegistry()
        launcher = AppLauncherTool(approved_apps={"spotify": ["spotify.exe"]})
        registry.register_tool(launcher)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        # First call emits tool call JSON; second call simulates rate limit failure
        class RateLimitedProvider(MockLLMProvider):
            def __init__(self) -> None:
                super().__init__(responses=['{"tool": "open_application", "arguments": {"application": "Spotify"}}'])
                self.calls = 0

            async def complete(self, messages: list[Message], **kwargs: object) -> LLMResponse:
                self.calls += 1
                if self.calls == 1:
                    return await super().complete(messages, **kwargs)
                raise LLMError("Groq 429 rate limit exceeded. Please wait before retrying.")

        provider = RateLimitedProvider()
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        with patch("asyncio.create_subprocess_exec") as mock_proc:
            mock_proc.return_value = MagicMock(pid=777)
            response = await orchestrator.handle_message("open spotify")

        assert response == "Opening Spotify."
        messages = list(orchestrator.context.get_messages())
        assistant_msgs = [m for m in messages if m.role == MessageRole.ASSISTANT]
        assert any("Opening Spotify." in m.content for m in assistant_msgs)

    def test_system_prompt_contains_routing_rules_for_open_application_and_open_url(self) -> None:
        """Default tool system prompt must instruct LLM to route desktop apps to open_application and web URLs to open_url."""
        from src.tools.windows.app_launcher import AppLauncherTool
        from src.tools.windows.open_url import OpenUrlTool

        registry = ToolRegistry()
        registry.register_tool(AppLauncherTool())
        registry.register_tool(OpenUrlTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
        orchestrator = AgentOrchestrator(provider=MockLLMProvider(), tool_executor=executor)
        prompt = orchestrator._default_tool_system_prompt()
        assert "open_application" in prompt
        assert "open_url" in prompt
        assert "Do NOT use 'open_url' to open desktop software" in prompt

    async def test_fast_path_time_query_bypasses_llm(self) -> None:
        """Deterministic time query must return immediately without calling LLM."""
        provider = MockLLMProvider(responses=["Unused LLM response"])
        orchestrator = AgentOrchestrator(provider=provider)

        reply = await orchestrator.handle_message("what time is it?")
        assert "The current time is" in reply
        # Verify LLM was completely bypassed
        assert len(provider.received_messages) == 0

    async def test_fast_path_volume_get_executes_tool_without_llm(self) -> None:
        """Deterministic volume query executes local tool directly without calling LLM."""
        from src.tools.windows.volume_control import VolumeControlTool

        tool = VolumeControlTool()
        mock_ev = MagicMock()
        mock_ev.GetMasterVolumeLevelScalar.return_value = 0.70
        mock_ev.GetMute.return_value = 0

        registry = ToolRegistry()
        registry.register_tool(tool)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
        provider = MockLLMProvider(responses=["Unused LLM response"])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            reply = await orchestrator.handle_message("what is the volume")

        assert "The current volume is 70%." in reply
        assert len(provider.received_messages) == 0

    async def test_fast_path_volume_set_with_confirmation_approved(self) -> None:
        """Deterministic volume set triggers on_confirmation and executes tool upon approval."""
        from src.tools.windows.volume_control import VolumeControlTool

        tool = VolumeControlTool()
        mock_ev = MagicMock()
        mock_ev.GetMasterVolumeLevelScalar.return_value = 1.0

        registry = ToolRegistry()
        registry.register_tool(tool)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
        provider = MockLLMProvider(responses=["Unused LLM response"])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        confirmed_calls = []

        async def confirm_cb(tc: Any) -> bool:
            confirmed_calls.append(tc)
            return True

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            reply = await orchestrator.handle_message("turn volume to 100%", on_confirmation=confirm_cb)

        assert "Volume set to 100%." in reply
        assert len(confirmed_calls) == 1
        assert confirmed_calls[0].tool_name == "manage_volume"
        assert confirmed_calls[0].arguments == {"action": "set", "level_percent": 100}
        assert len(provider.received_messages) == 0

    async def test_fast_path_volume_set_with_confirmation_denied(self) -> None:
        """Deterministic volume set stops immediately when user denies confirmation."""
        from src.tools.windows.volume_control import VolumeControlTool

        tool = VolumeControlTool()
        mock_ev = MagicMock()

        registry = ToolRegistry()
        registry.register_tool(tool)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
        provider = MockLLMProvider(responses=["Unused LLM response"])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        async def deny_cb(tc: Any) -> bool:
            return False

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            reply = await orchestrator.handle_message("turn volume to 100%", on_confirmation=deny_cb)

        assert "Action cancelled" in reply
        assert "manage_volume" in reply
        assert len(provider.received_messages) == 0
        mock_ev.SetMasterVolumeLevelScalar.assert_not_called()

    async def test_bounded_failure_policy_terminates_repeated_identical_tool_calls(self) -> None:
        """When an LLM repeatedly generates an identical failing tool call, the loop terminates on the second call."""
        registry = ToolRegistry()
        registry.register_tool(DummyConfirmTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        tool_call_json = '{"tool": "dummy_confirm", "arguments": {"action": "broken_action"}}'
        # LLM keeps emitting the exact same failing tool call
        provider = MockLLMProvider(responses=[tool_call_json, tool_call_json, tool_call_json, tool_call_json])
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor, max_tool_iterations=5)

        # Do not provide on_confirmation so dummy_confirm fails with permission disallowance
        reply = await orchestrator.handle_message("Trigger broken tool")

        # The loop must terminate early after detecting identical failure (at iteration 2, not iteration 5)
        assert len(provider.received_messages) == 2
        assert "Could not" in reply or "requires explicit user confirmation" in reply or "action could not be completed" in reply

    async def test_fast_path_file_search_executes_tool_without_llm(self) -> None:
        """Verify file search command runs through FastPathRouter without hitting LLM."""
        from src.tools.windows.file_search import FileSearchTool
        registry = ToolRegistry()
        tool = FileSearchTool()
        registry.register_tool(tool)
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        fake_matches = [{"name": "report.pdf", "path": "C:\\Docs\\report.pdf", "size_bytes": 1024}]
        with patch.object(tool, "execute", new_callable=AsyncMock) as mock_exec:
            from src.tools.interfaces.models import ToolResult
            mock_exec.return_value = ToolResult(
                success=True,
                tool_name="search_files",
                result_data={"query": "report.pdf", "matches": fake_matches, "match_count": 1},
            )
            reply = await orchestrator.handle_message("find file report.pdf")

        assert "Found report.pdf at C:\\Docs\\report.pdf" in reply
        assert len(provider.received_messages) == 0
        mock_exec.assert_awaited_once_with({"query": "report.pdf"})

    def test_system_prompt_contains_concise_voice_output_policy(self) -> None:
        """Default system prompts must include Concise Voice Output Policy for voice-first interactions."""
        from src.tools.windows.app_launcher import AppLauncherTool

        registry = ToolRegistry()
        registry.register_tool(AppLauncherTool())
        executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
        orchestrator = AgentOrchestrator(provider=MockLLMProvider(), tool_executor=executor)

        prompt = orchestrator._default_tool_system_prompt()
        assert "Concise Voice Output Policy" in prompt
        assert "1 to 3 sentences maximum" in prompt
        assert "Never use conversational filler" in prompt
        assert "Opening Brave." in prompt

    def test_open_application_not_installed_concise_error(self) -> None:
        """When an application is not installed, fallback error is direct and concise without apologies."""
        from src.tools.interfaces.models import ToolResult

        orchestrator = AgentOrchestrator(provider=MockLLMProvider())
        res = ToolResult(
            success=False,
            tool_name="open_application",
            error="Application 'brave' is not installed or could not be found.",
        )
        msg = orchestrator._generate_fallback_tool_response(
            tool_name="open_application",
            result=res,
            arguments={"application": "Brave"},
        )
        assert msg == "I couldn't open Brave because it is not installed."
