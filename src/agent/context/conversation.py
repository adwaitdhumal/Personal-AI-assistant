"""Conversation context management.

Maintains multi-turn conversation history, handles optional system instructions,
and supports sliding-window pruning to manage context length. Decoupled from
any specific LLM provider or UI implementation.
"""

from __future__ import annotations

from typing import Any

from src.llm.interfaces.models import Message, MessageRole


class ConversationContext:
    """Manages ordered conversation messages with optional system prompt and sliding window."""

    def __init__(
        self,
        system_prompt: str | None = None,
        max_messages: int | None = None,
    ) -> None:
        """Initialize the conversation context.

        Args:
            system_prompt: Optional instructions prepended to every conversation.
            max_messages: Optional maximum number of recent non-system messages to keep.
                          When exceeded, older conversational messages are pruned.
        """
        self._system_prompt = system_prompt
        self._max_messages = max_messages
        self._messages: list[Message] = []

    @property
    def system_prompt(self) -> str | None:
        """Current system prompt, if any."""
        return self._system_prompt

    def set_system_prompt(self, prompt: str | None) -> None:
        """Update or clear the active system prompt."""
        self._system_prompt = prompt

    @property
    def max_messages(self) -> int | None:
        """Maximum number of conversation messages retained."""
        return self._max_messages

    def add_message(self, message: Message) -> None:
        """Append a message to the conversation history."""
        self._messages.append(message)
        self._prune_if_needed()

    def add_user_message(self, content: str) -> Message:
        """Append a user message and return the constructed Message instance."""
        msg = Message(role=MessageRole.USER, content=content)
        self.add_message(msg)
        return msg

    def add_assistant_message(
        self,
        content: str,
        tool_calls: list[Any] | None = None,
    ) -> Message:
        """Append an assistant message and return the constructed Message instance."""
        msg = Message(role=MessageRole.ASSISTANT, content=content, tool_calls=tool_calls)
        self.add_message(msg)
        return msg

    def add_tool_message(
        self,
        content: str,
        name: str | None = None,
        tool_call_id: str | None = None,
    ) -> Message:
        """Append a tool result message to the conversation history."""
        msg = Message(
            role=MessageRole.TOOL,
            content=content,
            name=name,
            tool_call_id=tool_call_id,
        )
        self.add_message(msg)
        return msg

    def add_system_message(self, content: str) -> Message:
        """Append an explicit system message to the conversation history."""
        msg = Message(role=MessageRole.SYSTEM, content=content)
        self.add_message(msg)
        return msg

    def get_messages(self) -> list[Message]:
        """Return the complete message list for an LLM call.

        If a system prompt is defined and the first message is not already
        a system message, a system Message is prepended to the returned list.
        """
        messages: list[Message] = []

        if self._system_prompt:
            messages.append(
                Message(role=MessageRole.SYSTEM, content=self._system_prompt)
            )

        messages.extend(self._messages)
        return messages

    def clear(self) -> None:
        """Clear all conversation history.

        Retains the configured system prompt.
        """
        self._messages.clear()

    @property
    def message_count(self) -> int:
        """Number of conversation messages currently stored (excluding system prompt)."""
        return len(self._messages)

    def _prune_if_needed(self) -> None:
        """Prune older conversation messages if exceeding max_messages limit."""
        if self._max_messages is not None and len(self._messages) > self._max_messages:
            excess = len(self._messages) - self._max_messages
            self._messages = self._messages[excess:]

    def to_dict(self) -> list[dict[str, Any]]:
        """Serialize the conversation messages to a list of dicts."""
        return [msg.model_dump() for msg in self._messages]

    @classmethod
    def from_dict(
        cls,
        data: list[dict[str, Any]],
        system_prompt: str | None = None,
        max_messages: int | None = None,
    ) -> ConversationContext:
        """Reconstruct a ConversationContext from serialized message dicts."""
        context = cls(system_prompt=system_prompt, max_messages=max_messages)
        for item in data:
            context.add_message(Message.model_validate(item))
        return context
