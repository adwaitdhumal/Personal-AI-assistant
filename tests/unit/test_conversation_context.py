"""Unit tests for ConversationContext."""

from __future__ import annotations

import pytest

from src.agent.context.conversation import ConversationContext
from src.llm.interfaces.models import Message, MessageRole


class TestConversationContext:
    """Tests for ConversationContext."""

    def test_empty_initialization(self) -> None:
        ctx = ConversationContext()
        assert ctx.system_prompt is None
        assert ctx.max_messages is None
        assert ctx.message_count == 0
        assert ctx.get_messages() == []

    def test_initialization_with_system_prompt(self) -> None:
        ctx = ConversationContext(system_prompt="You are a helpful assistant.")
        assert ctx.system_prompt == "You are a helpful assistant."
        assert ctx.message_count == 0

        messages = ctx.get_messages()
        assert len(messages) == 1
        assert messages[0].role == MessageRole.SYSTEM
        assert messages[0].content == "You are a helpful assistant."

    def test_add_user_message(self) -> None:
        ctx = ConversationContext()
        msg = ctx.add_user_message("Hello")
        assert msg.role == MessageRole.USER
        assert msg.content == "Hello"
        assert ctx.message_count == 1

        messages = ctx.get_messages()
        assert len(messages) == 1
        assert messages[0].content == "Hello"

    def test_add_assistant_message(self) -> None:
        ctx = ConversationContext()
        msg = ctx.add_assistant_message("Hi there!")
        assert msg.role == MessageRole.ASSISTANT
        assert msg.content == "Hi there!"
        assert ctx.message_count == 1

    def test_multi_turn_history_order(self) -> None:
        ctx = ConversationContext(system_prompt="Instructions")
        ctx.add_user_message("Turn 1 question")
        ctx.add_assistant_message("Turn 1 answer")
        ctx.add_user_message("Turn 2 question")

        assert ctx.message_count == 3
        messages = ctx.get_messages()
        assert len(messages) == 4  # system + 3 turns
        assert messages[0].role == MessageRole.SYSTEM
        assert messages[1].content == "Turn 1 question"
        assert messages[2].content == "Turn 1 answer"
        assert messages[3].content == "Turn 2 question"

    def test_sliding_window_pruning(self) -> None:
        ctx = ConversationContext(
            system_prompt="Instructions",
            max_messages=3,
        )
        ctx.add_user_message("M1")
        ctx.add_assistant_message("M2")
        ctx.add_user_message("M3")
        ctx.add_assistant_message("M4")  # Exceeds max_messages=3

        assert ctx.message_count == 3
        messages = ctx.get_messages()
        # Should keep system prompt + last 3 non-system messages (M2, M3, M4)
        assert len(messages) == 4
        assert messages[0].role == MessageRole.SYSTEM
        assert messages[1].content == "M2"
        assert messages[2].content == "M3"
        assert messages[3].content == "M4"

    def test_clear_resets_history_retains_system_prompt(self) -> None:
        ctx = ConversationContext(system_prompt="Instructions")
        ctx.add_user_message("Hello")
        ctx.add_assistant_message("Hi")

        ctx.clear()
        assert ctx.message_count == 0
        messages = ctx.get_messages()
        assert len(messages) == 1
        assert messages[0].role == MessageRole.SYSTEM

    def test_set_system_prompt(self) -> None:
        ctx = ConversationContext()
        assert ctx.system_prompt is None
        ctx.set_system_prompt("New instructions")
        assert ctx.system_prompt == "New instructions"
        messages = ctx.get_messages()
        assert len(messages) == 1
        assert messages[0].content == "New instructions"

    def test_serialization_and_deserialization(self) -> None:
        ctx = ConversationContext(system_prompt="Sys")
        ctx.add_user_message("U1")
        ctx.add_assistant_message("A1")

        serialized = ctx.to_dict()
        assert len(serialized) == 2
        assert serialized[0]["role"] == "user"
        assert serialized[0]["content"] == "U1"

        restored = ConversationContext.from_dict(serialized, system_prompt="Sys")
        assert restored.message_count == 2
        messages = restored.get_messages()
        assert len(messages) == 3
        assert messages[0].content == "Sys"
        assert messages[1].content == "U1"
        assert messages[2].content == "A1"
