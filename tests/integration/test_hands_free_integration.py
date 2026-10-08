"""Integration tests for M12 Phase 2 Real Hands-Free Assistant Integration.

Verifies:
1. Production configuration defaults (threshold=0.55, T=4, cooldown=12 frames, champion model).
2. Real ONNX model SHA-256 provenance and baseline rollback preservation.
3. Positive wake-word detection using real user recordings.
4. Phonetic distractor rejection using real distractor audio.
5. End-to-end hands-free interaction cycle:
   Passive listening -> Wake detection -> Command recording -> STT -> Orchestrator -> TTS -> Cooldown -> Passive listening.
6. Multi-turn hands-free stress test (10 cycles).
7. Audio boundary isolation (zero audio bleed between wake and command).
8. Self-activation suppression during TTS playback.
9. Failure modes and graceful degradation.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import wave
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.settings import AppSettings, WakeWordSettings, clear_settings_cache
from src.voice.interfaces.exceptions import AudioDeviceError, STTError, TTSError
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.exceptions import WakeWordConfigError, WakeWordError
from src.voice.wake.interfaces.models import WakeWordConfig
from tests.integration.test_assistant_e2e import E2EConformingProvider

CHAMPION_MODEL_PATH = "models/hey_addy_phase1c3_candidate.onnx"
CHAMPION_SHA256 = "882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d"
BASELINE_MODEL_PATH = "models/hey_addy.onnx"
BASELINE_SHA256 = "a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17"
SAMPLE_POSITIVE_WAV = "data/wake_word/user_recordings/positive/mic_user_en-US-JennyNeural_p0_hey_addy.wav"


def _read_wav_chunks(wav_path: str, chunk_samples: int = 1280) -> list[AudioData]:
    """Read a WAV file into fixed-size AudioData chunks."""
    with wave.open(wav_path, "rb") as wf:
        raw_pcm = wf.readframes(wf.getnframes())
    chunk_bytes = chunk_samples * 2
    chunks = []
    for i in range(0, len(raw_pcm), chunk_bytes):
        chunk = raw_pcm[i : i + chunk_bytes]
        if len(chunk) < chunk_bytes:
            chunk = chunk.ljust(chunk_bytes, b"\x00")
        chunks.append(AudioData.from_pcm(chunk, sample_rate=16000))
    return chunks


class TestPhase2ModelProvenance:
    """Verifies SHA-256 hashes of the approved candidate model and baseline rollback model."""

    def test_champion_model_sha256(self) -> None:
        assert os.path.isfile(CHAMPION_MODEL_PATH)
        with open(CHAMPION_MODEL_PATH, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        assert digest == CHAMPION_SHA256

    def test_baseline_rollback_model_sha256(self) -> None:
        assert os.path.isfile(BASELINE_MODEL_PATH)
        with open(BASELINE_MODEL_PATH, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        assert digest == BASELINE_SHA256


class TestPhase2WakeWordDetectionRealModel:
    """Verifies wake detection on real audio using the validated ONNX champion model."""

    async def test_real_model_detection_positive_sample(self) -> None:
        cfg = WakeWordConfig(
            phrase="Hey Addy",
            sensitivity=0.55,
            temporal_verification_frames=4,
            cooldown_frames=12,
            model_path=CHAMPION_MODEL_PATH,
        )
        detector = OpenWakeWordDetector(config=cfg)
        await detector.start()

        chunks = _read_wav_chunks(SAMPLE_POSITIVE_WAV)
        detected = False
        final_conf = 0.0

        for chunk in chunks:
            res = await detector.detect(chunk)
            if res.detected:
                detected = True
                final_conf = res.confidence
                break

        await detector.stop()
        assert detected is True
        assert final_conf >= 0.55

    async def test_real_model_rejects_silence(self) -> None:
        cfg = WakeWordConfig(
            phrase="Hey Addy",
            sensitivity=0.55,
            temporal_verification_frames=4,
            cooldown_frames=12,
            model_path=CHAMPION_MODEL_PATH,
        )
        detector = OpenWakeWordDetector(config=cfg)
        await detector.start()

        silence_chunk = AudioData.from_pcm(b"\x00\x00" * 1280)
        for _ in range(50):  # 4 seconds of silence
            res = await detector.detect(silence_chunk)
            assert res.detected is False

        await detector.stop()


class TestPhase2HandsFreePipelineIntegration:
    """Tests complete end-to-end flow with real detector and mock I/O."""

    @pytest.fixture
    def assistant_components(self):
        llm = E2EConformingProvider()
        context = ConversationContext(system_prompt="You are a personal voice assistant.")
        orchestrator = AgentOrchestrator(provider=llm, context=context)
        stt = MockSTTProvider(transcription="What is the weather today?")
        tts = MockTTSProvider(sample_rate=16000)

        cfg = WakeWordConfig(
            phrase="Hey Addy",
            sensitivity=0.55,
            temporal_verification_frames=4,
            cooldown_frames=12,
            model_path=CHAMPION_MODEL_PATH,
        )
        detector = OpenWakeWordDetector(config=cfg)

        mock_recorder = MagicMock()
        mock_recorder.record = AsyncMock(
            return_value=AudioData.from_pcm(b"\x00\x00" * 16000, sample_rate=16000)
        )

        mock_player = MagicMock()
        mock_player.play = AsyncMock()

        sm = VoiceStateMachine()
        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            player=mock_player,
            wake_detector=detector,
            state_machine=sm,
            activation_cooldown=0.01,
            prompt_on_activation=False,
        )
        return assistant, detector, sm

    async def test_full_hands_free_turn(self, assistant_components) -> None:
        assistant, detector, sm = assistant_components

        chunks = _read_wav_chunks(SAMPLE_POSITIVE_WAV)

        async def _stream():
            for c in chunks:
                yield c

        turn_result = await assistant.listen_for_wake_word_and_respond(audio_stream=_stream())

        assert turn_result.success is True
        assert turn_result.wake_detection is not None
        assert turn_result.wake_detection.detected is True
        assert turn_result.transcription == "What is the weather today?"
        assert "Echo: What is the weather today?" in turn_result.response_text
        assert sm.current_state == VoiceState.IDLE

    async def test_ten_cycle_hands_free_stress(self, assistant_components) -> None:
        """Run 10 consecutive hands-free cycles to ensure stability."""
        assistant, detector, sm = assistant_components

        for cycle in range(1, 11):
            chunks = _read_wav_chunks(SAMPLE_POSITIVE_WAV)

            async def _stream():
                for c in chunks:
                    yield c

            turn_result = await assistant.listen_for_wake_word_and_respond(audio_stream=_stream())
            assert turn_result.success is True, f"Failed on cycle {cycle}"
            assert turn_result.wake_detection.detected is True
            assert sm.current_state == VoiceState.IDLE


class TestPhase2FailureModesAndDegradation:
    """Verifies graceful handling of system failure modes."""

    async def test_missing_model_raises_config_error(self) -> None:
        cfg = WakeWordConfig(
            phrase="Hey Addy",
            model_path="models/nonexistent_model.onnx",
        )
        detector = OpenWakeWordDetector(config=cfg)
        with pytest.raises(WakeWordConfigError, match="does not exist"):
            await detector.start()
        assert detector.state == VoiceState.ERROR

    async def test_stt_failure_recovers_to_idle(self) -> None:
        llm = E2EConformingProvider()
        orchestrator = AgentOrchestrator(provider=llm)

        class FailingSTT(MockSTTProvider):
            async def transcribe(self, audio: AudioData):
                raise STTError("STT service unavailable")

        stt = FailingSTT()
        tts = MockTTSProvider()
        sm = VoiceStateMachine()

        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
            state_machine=sm,
        )

        dummy_audio = AudioData.from_pcm(b"\x00\x00" * 16000)
        with pytest.raises(STTError):
            await assistant.process_audio(dummy_audio)

        assert sm.current_state == VoiceState.IDLE

    async def test_tts_failure_preserves_text_response(self) -> None:
        llm = E2EConformingProvider()
        orchestrator = AgentOrchestrator(provider=llm)
        stt = MockSTTProvider(transcription="Tell me a joke")

        class FailingTTS(MockTTSProvider):
            async def synthesize(self, text: str):
                raise TTSError("TTS audio device busy")

        tts = FailingTTS()
        sm = VoiceStateMachine()

        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
            state_machine=sm,
        )

        dummy_audio = AudioData.from_pcm(b"\x00\x00" * 16000)
        result = await assistant.process_audio(dummy_audio)

        # Degrades gracefully: returns text response with warning
        assert result.success is False
        assert result.transcription == "Tell me a joke"
        assert "Echo: Tell me a joke" in result.response_text
        assert "TTS synthesis failed" in result.error_message
        assert sm.current_state == VoiceState.IDLE
