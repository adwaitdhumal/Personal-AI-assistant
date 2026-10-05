"""End-to-end integration tests for the Voice Interface (M2).

Verifies the complete pipeline without live API dependencies:
  Audio Input -> STTProvider -> AgentOrchestrator (with ConversationContext) -> TTSProvider -> Audio Output
"""

from __future__ import annotations

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.voice.interfaces.models import AudioData
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from tests.integration.test_assistant_e2e import E2EConformingProvider


class TestVoicePipelineE2E:
    """Integration test suite for the complete Voice Interface pipeline."""

    async def test_full_voice_turn_flow(self) -> None:
        """Verify: Audio -> STT -> Orchestrator -> Context -> TTS -> Audio."""
        # 1. Core LLM & Orchestration (from M1)
        llm_provider = E2EConformingProvider()
        context = ConversationContext(system_prompt="You are a personal voice assistant.")
        orchestrator = AgentOrchestrator(provider=llm_provider, context=context)

        # 2. Voice Providers (M2)
        stt = MockSTTProvider(transcription="What is the weather today?")
        tts = MockTTSProvider(sample_rate=16000)

        # 3. Voice Assistant Adapter
        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
        )

        # 4. Generate input audio buffer (1 second PCM)
        input_audio = AudioData.from_pcm(b"\x00\x00" * 16000, sample_rate=16000)

        # 5. Process turn
        result = await assistant.process_audio(input_audio)

        # 6. Verify full pipeline results
        assert result.success is True
        assert result.transcription == "What is the weather today?"
        assert "Echo: What is the weather today?" in result.response_text
        assert result.audio_output is not None
        assert result.audio_output.format == "wav"
        assert result.audio_output.duration_seconds > 0.0

        # 7. Verify ConversationContext state
        messages = context.get_messages()
        assert len(messages) == 3  # System prompt + 1 user + 1 assistant
        assert messages[0].role.value == "system"
        assert messages[1].content == "What is the weather today?"
        assert "Echo: What is the weather today?" in messages[2].content

    async def test_multi_turn_voice_conversation(self) -> None:
        """Verify context accumulates across multiple voice turns."""
        llm_provider = E2EConformingProvider()
        context = ConversationContext(system_prompt="Voice Assistant")
        orchestrator = AgentOrchestrator(provider=llm_provider, context=context)

        stt = MockSTTProvider()
        tts = MockTTSProvider()
        assistant = VoiceAssistant(orchestrator=orchestrator, stt=stt, tts=tts)

        # Turn 1
        stt.transcription = "Turn 1 voice prompt"
        turn1 = await assistant.process_audio(AudioData.from_pcm(b"\x00\x00" * 1000))
        assert "turn 1" in turn1.response_text
        assert context.message_count == 2

        # Turn 2
        stt.transcription = "Turn 2 voice prompt"
        turn2 = await assistant.process_audio(AudioData.from_pcm(b"\x00\x00" * 1000))
        assert "turn 2" in turn2.response_text
        assert context.message_count == 4

        # Verify LLM received full history on turn 2
        delivered_to_llm = llm_provider.last_received_messages
        assert len(delivered_to_llm) == 4  # system + user1 + assistant1 + user2
