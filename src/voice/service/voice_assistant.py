"""Voice assistant adapter service.

Connects speech input (Microphone/AudioData) to the existing AgentOrchestrator
and returns speech output (TTS/Speaker). The AgentOrchestrator remains completely
independent of audio and hardware concerns.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.logging import get_logger
from src.voice.audio.player import AudioPlayer
from src.voice.audio.recorder import AudioRecorder
from src.voice.interfaces.exceptions import (
    AudioDeviceError,
    EmptyAudioError,
    STTError,
    TTSError,
)
from src.voice.interfaces.models import AudioData
from src.voice.interfaces.stt import STTProvider
from src.voice.interfaces.tts import TTSProvider


class VoiceTurnResult(BaseModel):
    """Result of a single voice conversation turn."""

    transcription: str
    response_text: str
    audio_output: AudioData | None = None
    success: bool = True
    error_message: str | None = None


class VoiceAssistant:
    """Voice adapter around the core AgentOrchestrator."""

    def __init__(
        self,
        orchestrator: AgentOrchestrator,
        stt: STTProvider,
        tts: TTSProvider,
        recorder: AudioRecorder | None = None,
        player: AudioPlayer | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._stt = stt
        self._tts = tts
        self._recorder = recorder
        self._player = player
        self._logger = get_logger("voice.assistant")

    @property
    def orchestrator(self) -> AgentOrchestrator:
        """The underlying text orchestrator."""
        return self._orchestrator

    @property
    def stt(self) -> STTProvider:
        """Active Speech-to-Text provider."""
        return self._stt

    @property
    def tts(self) -> TTSProvider:
        """Active Text-to-Speech provider."""
        return self._tts

    async def process_audio(self, audio: AudioData) -> VoiceTurnResult:
        """Process an in-memory AudioData buffer through STT -> Orchestrator -> TTS.

        Args:
            audio: In-memory AudioData recording.

        Returns:
            A VoiceTurnResult with transcription, text response, and audio response.

        Raises:
            EmptyAudioError: If audio is empty.
            STTError: If transcription fails.
            LLMError: If orchestrator reasoning fails.
        """
        if audio.is_empty:
            raise EmptyAudioError("Cannot process empty audio.")

        self._logger.debug(
            "transcribing_audio",
            stt_provider=self._stt.provider_name,
            audio_size=audio.size_bytes,
        )

        stt_resp = await self._stt.transcribe(audio)
        user_text = stt_resp.text.strip()

        if not user_text:
            self._logger.info("transcription_empty")
            return VoiceTurnResult(
                transcription="",
                response_text="",
                audio_output=None,
                success=True,
            )

        self._logger.info(
            "transcription_received",
            text_length=len(user_text),
            stt_provider=self._stt.provider_name,
        )

        # Delegate pure text conversation to existing AgentOrchestrator
        response_text = await self._orchestrator.handle_message(user_text)

        # Synthesize audio via TTS provider
        audio_output: AudioData | None = None
        try:
            self._logger.debug(
                "synthesizing_speech",
                tts_provider=self._tts.provider_name,
                text_length=len(response_text),
            )
            tts_resp = await self._tts.synthesize(response_text)
            audio_output = tts_resp.audio_data
        except TTSError as tts_err:
            # Degrade gracefully: return text answer even if voice synthesis fails
            self._logger.warning(
                "tts_synthesis_failed",
                error=str(tts_err),
                tts_provider=self._tts.provider_name,
            )
            return VoiceTurnResult(
                transcription=user_text,
                response_text=response_text,
                audio_output=None,
                success=False,
                error_message=f"TTS synthesis failed: {tts_err}",
            )

        return VoiceTurnResult(
            transcription=user_text,
            response_text=response_text,
            audio_output=audio_output,
            success=True,
        )

    async def listen_and_respond(self, duration: float = 5.0) -> VoiceTurnResult:
        """Record from microphone, process the turn, and play the response on speakers.

        Args:
            duration: Recording duration in seconds.

        Returns:
            VoiceTurnResult of the completed turn.

        Raises:
            AudioDeviceError: If microphone or speaker hardware encounters an error.
            asyncio.CancelledError: If the operation was cancelled.
        """
        if self._recorder is None:
            raise AudioDeviceError("AudioRecorder is not configured for this VoiceAssistant.")

        try:
            audio_input = await self._recorder.record(duration=duration)
        except asyncio.CancelledError:
            self._logger.info("recording_cancelled")
            raise

        result = await self.process_audio(audio_input)

        if result.audio_output and self._player is not None:
            try:
                await self._player.play(result.audio_output)
            except asyncio.CancelledError:
                self._logger.info("playback_cancelled")
                raise
            except Exception as e:
                self._logger.error("playback_failed", error=str(e))
                # Do not discard result if playback fails
                result.error_message = f"Speaker playback failed: {e}"

        return result
