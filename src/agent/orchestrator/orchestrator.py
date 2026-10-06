"""Agent orchestrator.

The core application layer coordinating:
  User Input -> Conversation Context -> LLMProvider -> Tool Execution -> Text Response.

Decoupled from specific LLM providers, audio devices, UI frameworks, and OS specifics.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from src.agent.context.conversation import ConversationContext
from src.config.logging import get_logger
from src.llm.interfaces.exceptions import LLMError
from src.llm.interfaces.models import LLMResponse, Message, MessageRole, ToolCall
from src.llm.interfaces.provider import LLMProvider
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult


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
        self._logger = get_logger("agent.orchestrator")

        # Configure system prompt, optionally augmenting with tool schemas if executor is set
        final_system_prompt = system_prompt
        if self._tool_executor and not final_system_prompt:
            final_system_prompt = self._default_tool_system_prompt()

        self._context = context or ConversationContext(system_prompt=final_system_prompt)

    def _default_tool_system_prompt(self) -> str:
        """Construct system instructions detailing available tools and calling format."""
        if not self._tool_executor:
            return ""

        schemas = self._tool_executor.registry.get_definitions()
        if not schemas:
            return "You are a helpful personal desktop AI assistant."

        tool_descriptions = "\n".join(
            f"- {d.name}: {d.description} (Parameters: {json.dumps(d.parameters_schema)})"
            for d in schemas
        )

        return (
            "You are a helpful personal desktop AI assistant on Windows.\n"
            "You have access to the following approved tools to help the user:\n"
            f"{tool_descriptions}\n\n"
            "When the user requests an action that requires a tool, call the appropriate tool.\n"
            "If using text-based calling, respond ONLY with a JSON object in this format:\n"
            "{\n"
            '    "tool": "<tool_name>",\n'
            '    "arguments": {<arguments>}\n'
            "}\n"
            "When tool results are provided, synthesize a concise and helpful natural language response."
        )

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

        # If explicit planning is requested in kwargs or query starts with plan directive
        if kwargs.get("use_planning", False) and self._planner:
            res = await self.plan_and_execute(clean_input)
            return res.final_response or ""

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
                self._logger.debug("memory_context_retrieval_failed", error=str(mem_err))

        iteration = 0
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
            completion_kwargs: dict[str, Any] = dict(kwargs)
            if self._tool_executor and "tools" not in completion_kwargs:
                schemas = self._tool_executor.registry.get_schemas()
                if schemas:
                    completion_kwargs["tools"] = schemas

            self._logger.debug(
                "dispatching_completion",
                provider=self._provider.provider_name,
                message_count=len(messages),
                iteration=iteration,
            )

            try:
                response = await self._provider.complete(messages, **completion_kwargs)
            except LLMError as err:
                self._logger.error(
                    "completion_failed",
                    provider=self._provider.provider_name,
                    error_type=type(err).__name__,
                    error_message=str(err),
                )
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
                result: ToolResult = await self._tool_executor.execute_call(tc)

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
            stream = self._provider.complete_stream(messages, **kwargs)
            async for chunk in stream:
                if chunk.content:
                    accumulated_chunks.append(chunk.content)
                    yield chunk.content
        except LLMError as err:
            self._logger.error(
                "stream_failed",
                provider=self._provider.provider_name,
                error_type=type(err).__name__,
                error_message=str(err),
            )
            raise

        full_content = "".join(accumulated_chunks)
        self._context.add_assistant_message(full_content)

        self._logger.info(
            "stream_completed",
            provider=self._provider.provider_name,
            chunk_count=len(accumulated_chunks),
            total_chars=len(full_content),
        )
