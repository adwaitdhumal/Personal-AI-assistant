"""Agent orchestrator.

The core application layer coordinating:
  User Input -> Conversation Context -> LLMProvider -> Tool Execution -> Text Response.

Decoupled from specific LLM providers, audio devices, UI frameworks, and OS specifics.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.fast_path import FastPathRouter
from src.config.logging import get_logger
from src.llm.interfaces.exceptions import LLMError
from src.llm.interfaces.models import LLMResponse, Message, MessageRole, ToolCall
from src.llm.interfaces.provider import LLMProvider
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult

ORCHESTRATION_ARGUMENTS: frozenset[str] = frozenset({
    "on_confirmation",
    "on_tool_activity",
    "use_planning",
    "cancellation_event",
    "cancellation_token",
    "cancel_event",
})


def _extract_json_tool_call(content: str) -> ToolCall | None:
    """Attempt to parse a structured JSON tool call from textual response content."""
    content_str = content.strip()
    if not content_str:
        return None

    # Handle markdown code blocks
    if "```json" in content_str:
        start = content_str.find("```json") + 7
        end = content_str.find("```", start)
        if end != -1:
            content_str = content_str[start:end].strip()
    elif "```" in content_str:
        start = content_str.find("```") + 3
        end = content_str.find("```", start)
        if end != -1:
            content_str = content_str[start:end].strip()

    if content_str.startswith("{") and content_str.endswith("}"):
        try:
            data = json.loads(content_str)
            if isinstance(data, dict):
                tool_name = data.get("tool") or data.get("name")
                arguments = data.get("arguments", {})
                if tool_name and isinstance(tool_name, str) and isinstance(arguments, dict):
                    return ToolCall(tool_name=tool_name, arguments=arguments)
        except Exception:
            return None

    return None


VOICE_CONCISE_POLICY = (
    "Concise Voice Output Policy:\n"
    "1. Brevity: You communicate primarily through voice. Always keep responses short, natural, and direct.\n"
    "2. General questions: Answer in 1 to 3 sentences maximum by default. Do not provide unsolicited tutorials, essays, or extensive background history unless the user explicitly asks for detailed explanations.\n"
    "3. Action confirmations: For simple actions or tool executions, provide one brief confirmation sentence (e.g., 'Opening Brave.', 'Volume set to 50%.', 'Found report.pdf.'). Never use conversational filler ('Certainly!', 'Sure thing!', 'I have gone ahead and...', 'Is there anything else I can help you with?').\n"
    "4. Error reporting: State what failed and the immediate actionable reason concisely without apologies (e.g., 'I couldn't open Brave because it is not installed.').\n"
    "5. Spoken clarity: Avoid raw markdown tables, URLs, or code blocks in spoken responses."
)


class AgentOrchestrator:
    """Orchestrates conversations and tool execution between user and LLM provider."""

    def __init__(
        self,
        provider: LLMProvider,
        context: ConversationContext | None = None,
        system_prompt: str | None = None,
        tool_executor: ToolExecutor | None = None,
        max_tool_iterations: int = 5,
        memory_service: Any | None = None,
        planner: Any | None = None,
    ) -> None:
        """Initialize the agent orchestrator.

        Args:
            provider: Any concrete object satisfying the LLMProvider protocol.
            context: Optional pre-configured ConversationContext.
            system_prompt: Optional default system prompt.
            tool_executor: Optional ToolExecutor for executing tools requested by LLM.
            max_tool_iterations: Maximum consecutive tool execution loops per user turn.
            memory_service: Optional MemoryService for injecting relevant long-term memory.
            planner: Optional Planner for multi-step execution.
        """
        self._provider = provider
        self._tool_executor = tool_executor
        self._max_tool_iterations = max_tool_iterations
        self._memory_service = memory_service
        self._planner = planner
        self._fast_router = FastPathRouter()
        self._logger = get_logger("agent.orchestrator")

        # Configure system prompt, optionally augmenting with tool schemas if executor is set
        final_system_prompt = system_prompt
        if self._tool_executor and not final_system_prompt:
            final_system_prompt = self._default_tool_system_prompt()

        self._context = context or ConversationContext(system_prompt=final_system_prompt)

    def _default_tool_system_prompt(self) -> str:
        """Construct system instructions detailing available tools, calling format, and voice conciseness."""
        if not self._tool_executor:
            return self._default_system_prompt()

        schemas = self._tool_executor.registry.get_definitions()
        if not schemas:
            return self._default_system_prompt()

        tool_descriptions = "\n".join(
            f"- {d.name}: {d.description} (Parameters: {json.dumps(d.parameters_schema)})"
            for d in schemas
        )

        return (
            "You are a helpful personal desktop AI assistant on Windows.\n\n"
            f"{VOICE_CONCISE_POLICY}\n\n"
            "You have access to the following approved tools to help the user:\n"
            f"{tool_descriptions}\n\n"
            "Routing rules:\n"
            "1. When the user asks to open, launch, or start an installed desktop application or program (e.g. Spotify, Discord, Chrome, Brave, VS Code, Excel, Notepad, Calculator, Settings), ALWAYS use the 'open_application' tool.\n"
            "2. Do NOT use 'open_url' to open desktop software. Use 'open_url' ONLY when the user explicitly requests to visit a website or URL in the web browser.\n"
            "3. If using text-based calling, respond ONLY with a JSON object in this format:\n"
            "{\n"
            '    "tool": "<tool_name>",\n'
            '    "arguments": {<arguments>}\n'
            "}\n"
            "When tool results are provided, synthesize a concise natural language response adhering strictly to the Concise Voice Output Policy."
        )

    def _default_system_prompt(self) -> str:
        """Construct default voice-first system prompt when no tool executor is attached."""
        return (
            "You are a helpful personal desktop AI assistant on Windows.\n\n"
            f"{VOICE_CONCISE_POLICY}"
        )

    def _generate_fallback_tool_response(
        self,
        tool_name: str,
        result: ToolResult,
        arguments: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> str:
        """Generate a concise natural-language response when LLM provider is unavailable."""
        args = arguments or {}
        if tool_name == "open_application":
            data = result.result_data or {}
            app = data.get("application") or args.get("application") or "the application"
            app_display = str(app).capitalize() if isinstance(app, str) else str(app)
            if result.success:
                return f"Opening {app_display}."
            if "not installed" in str(result.error).lower():
                return f"I couldn't open {app_display} because it is not installed."
            return f"I couldn't open {app_display}. {result.error or 'The application could not be launched.'}"

        if tool_name == "open_url":
            if result.success:
                return "Opened the link in your browser."
            return f"Failed to open link: {result.error}"

        if tool_name == "manage_volume":
            if result.success:
                data = result.result_data or {}
                action = str(args.get("action", "")).lower()
                if "volume_percent" in data:
                    pct = data["volume_percent"]
                    if data.get("is_muted"):
                        return f"Volume is {pct}%, but muted."
                    if action == "get":
                        return f"The current volume is {pct}%."
                    return f"Volume set to {pct}%."
                if data.get("is_muted") is True:
                    return "Volume muted."
                if data.get("is_muted") is False:
                    return "Volume unmuted."
                return "Volume updated."
            return f"Could not adjust volume: {result.error}"

        if tool_name == "control_media":
            if result.success:
                return "Media control executed."
            return f"Media control failed: {result.error}"

        if tool_name == "search_files":
            if result.success:
                data = result.result_data or {}
                matches = data.get("matches", [])
                query = data.get("query") or args.get("query", "files")
                if not matches:
                    return f"I couldn't find any files matching '{query}'."
                if len(matches) == 1:
                    return f"Found {matches[0]['name']} at {matches[0]['path']}."
                return f"Found {len(matches)} files matching '{query}', including {matches[0]['name']} at {matches[0]['path']}."
            return f"File search failed: {result.error}"

        if result.success:
            return "Action completed successfully."
        return f"The action could not be completed: {result.error or 'Operation failed.'}"

    @property
    def provider(self) -> LLMProvider:
        """The underlying LLMProvider instance."""
        return self._provider

    @property
    def context(self) -> ConversationContext:
        """The conversation context tracking message history."""
        return self._context

    @property
    def tool_executor(self) -> ToolExecutor | None:
        """The tool executor instance, if configured."""
        return self._tool_executor

    @property
    def memory_service(self) -> Any | None:
        """The memory service instance, if configured."""
        return self._memory_service

    @property
    def planner(self) -> Any | None:
        """The planner instance, if configured."""
        return self._planner

    async def plan_and_execute(
        self,
        objective: str,
        on_confirmation: Any | None = None,
    ) -> Any:
        """Execute a multi-step objective using the planner.

        Args:
            objective: Natural language task to decompose and execute.
            on_confirmation: Optional async confirmation callback.

        Returns:
            PlanResult detailing execution status and synthesized response.
        """
        if not self._planner:
            raise RuntimeError("Cannot plan: Planner is not configured on AgentOrchestrator.")

        self._context.add_user_message(objective.strip())
        plan_result = await self._planner.execute_objective(
            objective=objective.strip(),
            on_confirmation=on_confirmation,
        )
        if plan_result.final_response:
            self._context.add_assistant_message(plan_result.final_response)
        return plan_result

    async def handle_message(
        self,
        user_input: str,
        **kwargs: object,
    ) -> str:
        """Process a user text input, execute requested tools, and return the response."""
        if not user_input or not user_input.strip():
            raise ValueError("User input cannot be empty or whitespace.")

        clean_input = user_input.strip()

        # Pop orchestration, planning, and callback arguments so they never leak into LLM completion
        completion_kwargs: dict[str, Any] = dict(kwargs)
        on_confirmation: Any = completion_kwargs.pop("on_confirmation", None)
        on_tool_activity: Any = completion_kwargs.pop("on_tool_activity", None)
        use_planning: bool = bool(completion_kwargs.pop("use_planning", False))
        cancellation_event: Any = (
            completion_kwargs.pop("cancellation_event", None)
            or completion_kwargs.pop("cancellation_token", None)
            or completion_kwargs.pop("cancel_event", None)
        )
        for arg in ORCHESTRATION_ARGUMENTS:
            completion_kwargs.pop(arg, None)

        # If explicit planning is requested in kwargs or query starts with plan directive
        if use_planning and self._planner:
            res = await self.plan_and_execute(clean_input, on_confirmation=on_confirmation)
            return res.final_response or ""

        self._context.add_user_message(clean_input)

        # 1. Deterministic fast-path routing (bypasses LLM latency and rate limits)
        fast_route = self._fast_router.match(clean_input)
        if fast_route is not None:
            if fast_route.direct_response:
                self._context.add_assistant_message(fast_route.direct_response)
                self._logger.info("fast_path_routed_direct", intent=clean_input)
                return fast_route.direct_response

            if self._tool_executor and fast_route.tool_name:
                tool_obj = self._tool_executor.registry.get_tool(fast_route.tool_name)
                if tool_obj:
                    self._logger.info(
                        "fast_path_routed_tool",
                        tool=fast_route.tool_name,
                        arguments=fast_route.arguments,
                    )
                    user_confirmed = False
                    decision = self._tool_executor.permission_manager.evaluate(
                        tool_obj,
                        fast_route.arguments or {},
                        user_confirmed=False,
                    )
                    if decision.requires_confirmation:
                        if on_confirmation and callable(on_confirmation):
                            tc = ToolCall(tool_name=fast_route.tool_name, arguments=fast_route.arguments or {})
                            try:
                                conf_res = on_confirmation(tc)
                                if inspect.isawaitable(conf_res):
                                    user_confirmed = bool(await conf_res)
                                else:
                                    user_confirmed = bool(conf_res)
                            except Exception as conf_err:
                                self._logger.warning("fast_path_confirmation_failed", error=str(conf_err))
                                user_confirmed = False

                    if decision.requires_confirmation and not user_confirmed:
                        msg = f"Action cancelled: '{fast_route.tool_name}' requires confirmation."
                        self._context.add_assistant_message(msg)
                        return msg

                    result = await self._tool_executor.execute(
                        fast_route.tool_name,
                        fast_route.arguments or {},
                        user_confirmed=user_confirmed,
                    )
                    resp = self._generate_fallback_tool_response(
                        tool_name=fast_route.tool_name,
                        arguments=fast_route.arguments or {},
                        result=result,
                    )
                    self._context.add_assistant_message(resp)
                    return resp

        # Retrieve relevant user memory context if memory service is enabled
        memory_context = ""
        if (
            self._memory_service
            and getattr(self._memory_service, "settings", None)
            and getattr(self._memory_service.settings, "enabled", False)
            and getattr(self._memory_service.settings, "auto_inject", False)
        ):
            try:
                memory_context = await self._memory_service.get_relevant_context(clean_input)
            except Exception as mem_err:
                self._logger.debug("memory_context_retrieval_failed", error=str(mem_err))

        iteration = 0
        last_executed_tool_call: ToolCall | None = None
        last_executed_tool_result: ToolResult | None = None
        failed_tool_calls: set[tuple[str, str]] = set()

        while iteration < self._max_tool_iterations:
            iteration += 1
            messages = list(self._context.get_messages())

            # Inject memory context into system message if present
            if memory_context and messages:
                if messages[0].role == MessageRole.SYSTEM:
                    messages[0] = messages[0].model_copy(
                        update={"content": f"{messages[0].content}\n\n{memory_context}"}
                    )
                else:
                    messages.insert(
                        0,
                        Message(role=MessageRole.SYSTEM, content=memory_context),
                    )

            # Attach native tool schemas if available and supported
            call_kwargs = dict(completion_kwargs)
            if self._tool_executor and "tools" not in call_kwargs:
                schemas = self._tool_executor.registry.get_schemas()
                if schemas:
                    call_kwargs["tools"] = schemas

            self._logger.debug(
                "dispatching_completion",
                provider=self._provider.provider_name,
                message_count=len(messages),
                iteration=iteration,
            )

            try:
                response = await self._provider.complete(messages, **call_kwargs)
            except LLMError as err:
                self._logger.error(
                    "completion_failed",
                    provider=self._provider.provider_name,
                    error_type=type(err).__name__,
                    error_message=str(err),
                )
                if last_executed_tool_call is not None and last_executed_tool_result is not None:
                    fallback_text = self._generate_fallback_tool_response(
                        tool_name=last_executed_tool_call.tool_name,
                        arguments=last_executed_tool_call.arguments,
                        result=last_executed_tool_result,
                    )
                    self._context.add_assistant_message(fallback_text)
                    self._logger.info(
                        "using_fallback_tool_response_after_llm_error",
                        tool=last_executed_tool_call.tool_name,
                        fallback=fallback_text,
                    )
                    return fallback_text
                raise

            # Detect tool calls: either native response.tool_calls or JSON block in content
            tool_calls_to_execute: list[ToolCall] = []
            if response.tool_calls:
                tool_calls_to_execute.extend(response.tool_calls)
            elif self._tool_executor and response.content:
                parsed_call = _extract_json_tool_call(response.content)
                if parsed_call:
                    tool_calls_to_execute.append(parsed_call)

            # If no tools requested, we have the final assistant answer
            if not tool_calls_to_execute or not self._tool_executor:
                self._context.add_assistant_message(response.content)
                self._logger.info(
                    "completion_successful",
                    provider=self._provider.provider_name,
                    model=response.model,
                    total_tokens=response.usage.total_tokens,
                )
                return response.content

            # Record assistant turn with tool calls
            self._context.add_assistant_message(
                response.content,
                tool_calls=tool_calls_to_execute,
            )

            # Execute each requested tool and record the result
            for tc in tool_calls_to_execute:
                self._logger.info("orchestrator_executing_tool", tool=tc.tool_name)
                user_confirmed = False
                if self._tool_executor:
                    tool_obj = self._tool_executor.registry.get_tool(tc.tool_name)
                    if tool_obj and on_confirmation:
                        decision = self._tool_executor.permission_manager.evaluate(
                            tool_obj,
                            tc.arguments,
                            user_confirmed=False,
                        )
                        if decision.requires_confirmation:
                            try:
                                if callable(on_confirmation):
                                    conf_res = on_confirmation(tc)
                                    if inspect.isawaitable(conf_res):
                                        user_confirmed = bool(await conf_res)
                                    else:
                                        user_confirmed = bool(conf_res)
                            except Exception as conf_err:
                                self._logger.warning("on_confirmation_callback_failed", error=str(conf_err))
                                user_confirmed = False

                if on_tool_activity and callable(on_tool_activity):
                    try:
                        act_res = on_tool_activity(tc.tool_name, f"Executing {tc.tool_name}…")
                        if inspect.isawaitable(act_res):
                            await act_res
                    except Exception as act_err:
                        self._logger.debug("on_tool_activity_callback_failed", error=str(act_err))

                result: ToolResult = await self._tool_executor.execute_call(
                    tc,
                    user_confirmed=user_confirmed,
                )
                last_executed_tool_call = tc
                last_executed_tool_result = result

                # Format tool output as string for context
                if result.success:
                    result_payload = json.dumps(result.result_data)
                else:
                    result_payload = json.dumps({"error": result.error})

                self._context.add_tool_message(
                    content=result_payload,
                    name=tc.tool_name,
                    tool_call_id=tc.id or None,
                )

                # Bounded failure policy: detect repeated identical tool call failures across iterations
                tc_key = (tc.tool_name, json.dumps(tc.arguments or {}, sort_keys=True))
                if not result.success:
                    if tc_key in failed_tool_calls:
                        self._logger.warning("repeated_identical_tool_failure_terminating_loop", tool=tc.tool_name)
                        fallback_msg = self._generate_fallback_tool_response(
                            tool_name=tc.tool_name,
                            arguments=tc.arguments,
                            result=result,
                        )
                        self._context.add_assistant_message(fallback_msg)
                        return fallback_msg
                    failed_tool_calls.add(tc_key)



        # Reached max iterations fallback: return the last assistant response
        return response.content

    async def handle_message_stream(
        self,
        user_input: str,
        **kwargs: object,
    ) -> AsyncIterator[str]:
        """Stream the assistant response token-by-token for the given user input."""
        if not user_input or not user_input.strip():
            raise ValueError("User input cannot be empty or whitespace.")

        clean_input = user_input.strip()

        # Pop orchestration, planning, and callback arguments so they never leak into LLM completion
        stream_kwargs: dict[str, Any] = dict(kwargs)
        on_confirmation: Any = stream_kwargs.pop("on_confirmation", None)
        on_tool_activity: Any = stream_kwargs.pop("on_tool_activity", None)
        use_planning: bool = bool(stream_kwargs.pop("use_planning", False))
        cancellation_event: Any = (
            stream_kwargs.pop("cancellation_event", None)
            or stream_kwargs.pop("cancellation_token", None)
            or stream_kwargs.pop("cancel_event", None)
        )
        for arg in ORCHESTRATION_ARGUMENTS:
            stream_kwargs.pop(arg, None)

        self._context.add_user_message(clean_input)

        # Retrieve relevant user memory context if memory service is enabled
        memory_context = ""
        if (
            self._memory_service
            and getattr(self._memory_service, "settings", None)
            and getattr(self._memory_service.settings, "enabled", False)
            and getattr(self._memory_service.settings, "auto_inject", False)
        ):
            try:
                memory_context = await self._memory_service.get_relevant_context(clean_input)
            except Exception as mem_err:
                self._logger.debug("memory_stream_retrieval_failed", error=str(mem_err))

        messages = list(self._context.get_messages())
        if memory_context and messages:
            if messages[0].role == MessageRole.SYSTEM:
                messages[0] = messages[0].model_copy(
                    update={"content": f"{messages[0].content}\n\n{memory_context}"}
                )
            else:
                messages.insert(
                    0,
                    Message(role=MessageRole.SYSTEM, content=memory_context),
                )

        self._logger.debug(
            "dispatching_stream",
            provider=self._provider.provider_name,
            message_count=len(messages),
        )

        accumulated_chunks: list[str] = []

        try:
            stream = self._provider.complete_stream(messages, **stream_kwargs)
            try:
                async for chunk in stream:
                    if cancellation_event and hasattr(cancellation_event, "is_set") and cancellation_event.is_set():
                        self._logger.info("stream_cancelled_by_event")
                        break
                    if chunk.content:
                        accumulated_chunks.append(chunk.content)
                        yield chunk.content
            finally:
                if hasattr(stream, "aclose") and callable(getattr(stream, "aclose")):
                    try:
                        await stream.aclose()
                    except Exception as close_err:
                        self._logger.debug("stream_aclose_failed", error=str(close_err))
        except LLMError as err:
            self._logger.error(
                "stream_failed",
                provider=self._provider.provider_name,
                error_type=type(err).__name__,
                error_message=str(err),
            )
            raise

        full_content = "".join(accumulated_chunks)
        if full_content:
            self._context.add_assistant_message(full_content)

        self._logger.info(
            "stream_completed",
            provider=self._provider.provider_name,
            chunk_count=len(accumulated_chunks),
            total_chars=len(full_content),
        )
