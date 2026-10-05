"""Voice assistant adapter service.

Connects speech input (Microphone/AudioData) to the existing AgentOrchestrator
and returns speech output (TTS/Speaker). The AgentOrchestrator remains completely
independent of audio and hardware concerns.

M6 extends this adapter with hands-free wake-word detection, explicit state
machine management, self-activation prevention, and one-shot utterance support.
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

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
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.exceptions import WakeWordError
from src.voice.wake.interfaces.models import WakeDetectionResult


class VoiceTurnResult(BaseModel):
    """Result of a single voice conversation turn."""

    transcription: str
    response_text: str
    audio_output: AudioData | None = None
    success: bool = True
    error_message: str | None = None
    wake_detection: WakeDetectionResult | None = None


class VoiceAssistant:
    """Voice adapter around the core AgentOrchestrator."""

    def __init__(
        self,
        orchestrator: AgentOrchestrator,
        stt: STTProvider,
        tts: TTSProvider,
        recorder: AudioRecorder | None = None,
        player: AudioPlayer | None = None,
        wake_detector: WakeWordDetector | None = None,
        state_machine: VoiceStateMachine | None = None,
        activation_cooldown: float = 2.0,
        prompt_on_activation: bool = True,
        activation_prompt_text: str = "Yes?",
    ) -> None:
        self._orchestrator = orchestrator
        self._stt = stt
        self._tts = tts
        self._recorder = recorder
        self._player = player
        self._wake_detector = wake_detector
        self._state_machine = state_machine or VoiceStateMachine()
        self._activation_cooldown = activation_cooldown
        self._prompt_on_activation = prompt_on_activation
        self._activation_prompt_text = activation_prompt_text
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

    @property
    def wake_detector(self) -> WakeWordDetector | None:
        """Configured wake-word detector, if any."""
        return self._wake_detector

    @property
    def state_machine(self) -> VoiceStateMachine:
        """Explicit state machine managing voice lifecycle."""
        return self._state_machine

    @property
    def state(self) -> VoiceState:
        """Current lifecycle state of the voice assistant."""
        return self._state_machine.current_state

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

        # Transition to processing state if currently idle
        if self._state_machine.current_state in (VoiceState.IDLE, VoiceState.LISTENING_FOR_COMMAND):
            self._state_machine.transition_to(VoiceState.PROCESSING, reason="processing_command_audio")

        self._logger.debug(
            "transcribing_audio",
            stt_provider=self._stt.provider_name,
            audio_size=audio.size_bytes,
        )

        try:
            stt_resp = await self._stt.transcribe(audio)
            user_text = stt_resp.text.strip()
        except STTError:
            self._state_machine.transition_to(VoiceState.IDLE, reason="stt_failed")
            raise

        if not user_text:
            self._logger.info("transcription_empty")
            self._state_machine.transition_to(VoiceState.IDLE, reason="empty_transcription")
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
            self._state_machine.transition_to(VoiceState.IDLE, reason="tts_synthesis_failed")
            return VoiceTurnResult(
                transcription=user_text,
                response_text=response_text,
                audio_output=None,
                success=False,
                error_message=f"TTS synthesis failed: {tts_err}",
            )

        if self._state_machine.current_state == VoiceState.PROCESSING:
            self._state_machine.transition_to(VoiceState.SPEAKING, reason="speech_ready")

        return VoiceTurnResult(
            transcription=user_text,
            response_text=response_text,
            audio_output=audio_output,
            success=True,
        )

    async def listen_and_respond(self, duration: float = 5.0) -> VoiceTurnResult:
        """Record from microphone, process the turn, and play the response on speakers.

        Push-to-talk mode.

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

        if self._state_machine.current_state == VoiceState.IDLE:
            self._state_machine.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="push_to_talk_recording")

        try:
            audio_input = await self._recorder.record(duration=duration)
        except asyncio.CancelledError:
            self._logger.info("recording_cancelled")
            self._state_machine.transition_to(VoiceState.IDLE, reason="recording_cancelled")
            raise
        except Exception as e:
            self._state_machine.transition_to(VoiceState.ERROR, reason=f"recorder_failed: {e}")
            raise

        result = await self.process_audio(audio_input)

        if result.audio_output and self._player is not None:
            try:
                await self._player.play(result.audio_output)
            except asyncio.CancelledError:
                self._logger.info("playback_cancelled")
                self._state_machine.transition_to(VoiceState.IDLE, reason="playback_cancelled")
                raise
            except Exception as e:
                self._logger.error("playback_failed", error=str(e))
                result.error_message = f"Speaker playback failed: {e}"

        if self._state_machine.current_state == VoiceState.SPEAKING:
            self._state_machine.transition_to(VoiceState.IDLE, reason="turn_completed")

        return result

    async def listen_for_wake_word(
        self,
        audio_stream: AsyncIterator[AudioData] | None = None,
        timeout: float | None = None,
    ) -> WakeDetectionResult:
        """Listen for the wake word from an audio stream or continuous microphone.

        Args:
            audio_stream: Optional stream of AudioData chunks. If omitted, uses self._recorder.
            timeout: Optional maximum time in seconds to wait for detection.

        Returns:
            WakeDetectionResult containing detection details and any trailing audio.

        Raises:
            WakeWordError: If detector is unconfigured or encounters an error.
            AudioDeviceError: If microphone stream fails.
            asyncio.TimeoutError: If timeout expires before wake detection.
        """
        if self._wake_detector is None:
            raise WakeWordError("No WakeWordDetector configured for this VoiceAssistant.")

        if not self._wake_detector.is_available:
            raise WakeWordError("WakeWordDetector is not available or uninitialized.")

        self._state_machine.transition_to(
            VoiceState.LISTENING_FOR_WAKE_WORD,
            reason="started_listening_for_wake_word",
        )

        await self._wake_detector.start()

        stream: AsyncIterator[AudioData]
        if audio_stream is not None:
            stream = audio_stream
        elif self._recorder is not None:
            stream = self._recorder.stream_chunks(chunk_duration=0.1)
        elif self._wake_detector is not None:
            stream = self._generate_in_memory_stream()
        else:
            self._state_machine.transition_to(VoiceState.IDLE, reason="no_audio_source")
            raise AudioDeviceError("No audio stream or AudioRecorder provided for wake word listening.")

        async def _detection_loop() -> WakeDetectionResult:
            try:
                async for chunk in stream:
                    detection = await self._wake_detector.detect(chunk)
                    if detection.detected:
                        self._logger.info(
                            "wake_word_detected",
                            phrase=detection.phrase,
                            confidence=detection.confidence,
                        )
                        self._state_machine.transition_to(
                            VoiceState.WAKE_DETECTED,
                            reason=f"wake_word_detected: {detection.phrase}",
                        )
                        return detection
            except asyncio.CancelledError:
                self._logger.info("wake_word_listening_cancelled")
                await self._wake_detector.cancel()
                self._state_machine.transition_to(VoiceState.IDLE, reason="listening_cancelled")
                raise
            except Exception as e:
                self._logger.error("wake_word_listening_error", error=str(e))
                self._state_machine.transition_to(VoiceState.ERROR, reason=f"wake_detection_error: {e}")
                raise WakeWordError(f"Error while listening for wake word: {e}") from e

            # If stream ended without detection
            self._state_machine.transition_to(VoiceState.IDLE, reason="stream_exhausted")
            return WakeDetectionResult(detected=False, phrase=self._wake_detector.phrase)

        if timeout is not None:
            return await asyncio.wait_for(_detection_loop(), timeout=timeout)
        return await _detection_loop()

    async def listen_for_wake_word_and_respond(
        self,
        audio_stream: AsyncIterator[AudioData] | None = None,
        command_duration: float = 5.0,
    ) -> VoiceTurnResult:
        """Execute a complete hands-free interaction cycle.

        1. Listens for wake word ("Hey Addy").
        2. Detects wake word -> transitions to WAKE_DETECTED.
        3. If one-shot utterance with trailing audio is present, processes it directly.
        4. Otherwise, prompts ("Yes?") and listens for user command.
        5. Transcribes command, executes via AgentOrchestrator and ToolExecutor.
        6. Synthesizes and plays audio response.
        7. Enforces self-activation cooldown before returning to IDLE.

        Args:
            audio_stream: Stream of audio chunks for wake word detection.
            command_duration: Recording length in seconds for command capture.

        Returns:
            VoiceTurnResult with transcription, answer, and wake detection metadata.
        """
        # Step 1: Detect wake word
        wake_result = await self.listen_for_wake_word(audio_stream=audio_stream)
        if not wake_result.detected:
            return VoiceTurnResult(
                transcription="",
                response_text="",
                success=False,
                error_message="Wake word not detected.",
                wake_detection=wake_result,
            )

        command_audio: AudioData | None = None

        # Step 2: One-shot utterance evaluation
        if (
            wake_result.remaining_audio is not None
            and not wake_result.remaining_audio.is_empty
            and wake_result.remaining_audio.duration_seconds >= 0.5
        ):
            self._logger.info(
                "one_shot_utterance_detected",
                duration=wake_result.remaining_audio.duration_seconds,
            )
            command_audio = wake_result.remaining_audio
            self._state_machine.transition_to(
                VoiceState.PROCESSING,
                reason="one_shot_utterance_command_ready",
            )
        else:
            # Step 3: Two-step flow — prompt user and listen for command
            if (
                self._prompt_on_activation
                and self._player is not None
                and self._activation_prompt_text
            ):
                try:
                    prompt_tts = await self._tts.synthesize(self._activation_prompt_text)
                    await self._player.play(prompt_tts.audio_data)
                except Exception as e:
                    self._logger.warning("activation_prompt_failed", error=str(e))

            self._state_machine.transition_to(
                VoiceState.LISTENING_FOR_COMMAND,
                reason="awaiting_user_command",
            )

            if self._recorder is None:
                self._state_machine.transition_to(VoiceState.IDLE, reason="no_recorder_for_command")
                raise AudioDeviceError("AudioRecorder is required to record user voice command.")

            command_audio = await self._recorder.record(duration=command_duration)
            self._state_machine.transition_to(
                VoiceState.PROCESSING,
                reason="command_audio_recorded",
            )

        # Step 4: Transcribe and handle command
        turn_result = await self.process_audio(command_audio)
        turn_result.wake_detection = wake_result

        # Step 5: Play response on speaker
        if turn_result.audio_output and self._player is not None:
            try:
                await self._player.play(turn_result.audio_output)
            except Exception as e:
                self._logger.error("playback_failed", error=str(e))
                turn_result.error_message = f"Speaker playback failed: {e}"

        # Step 6: Prevent self-activation via post-playback cooldown
        if self._activation_cooldown > 0:
            self._logger.debug("self_activation_cooldown", seconds=self._activation_cooldown)
            await asyncio.sleep(self._activation_cooldown)

        # Step 7: Transition back to IDLE
        if self._state_machine.current_state == VoiceState.SPEAKING:
            self._state_machine.transition_to(VoiceState.IDLE, reason="turn_and_cooldown_completed")

        return turn_result

    async def _generate_in_memory_stream(self) -> AsyncIterator[AudioData]:
        """Generate in-memory audio chunks when running without a physical microphone."""
        while True:
            yield AudioData.from_pcm(b"\x00\x00" * 1280)
            await asyncio.sleep(0.01)

    async def run_hands_free(
        self,
        audio_stream: AsyncIterator[AudioData] | None = None,
        stop_event: asyncio.Event | None = None,
        max_turns: int | None = None,
        command_duration: float = 5.0,
    ) -> AsyncIterator[VoiceTurnResult]:
        """Continuous background hands-free listening loop.

        Listens for wake words, processes commands, speaks responses, and resumes
        listening continuously until cancelled or stop_event is set.

        Args:
            audio_stream: Optional explicit stream of AudioData chunks.
            stop_event: Optional asyncio.Event to trigger loop termination.
            max_turns: Optional limit on completed turns (useful for tests).
            command_duration: Duration to record commands in seconds.

        Yields:
            VoiceTurnResult for each completed turn.
        """
        turns_completed = 0
        consecutive_errors = 0

        try:
            while True:
                if stop_event is not None and stop_event.is_set():
                    break

                if max_turns is not None and turns_completed >= max_turns:
                    break

                try:
                    result = await self.listen_for_wake_word_and_respond(
                        audio_stream=audio_stream,
                        command_duration=command_duration,
                    )
                    turns_completed += 1
                    consecutive_errors = 0
                    yield result
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self._logger.warning("hands_free_turn_error", error=str(e))
                    if self._state_machine.current_state != VoiceState.IDLE:
                        self._state_machine.force_state(
                            VoiceState.IDLE,
                            reason=f"hands_free_error_recovery: {e}",
                        )
                    consecutive_errors += 1
                    if consecutive_errors >= 5:
                        raise WakeWordError(
                            f"Hands-free loop aborted after multiple consecutive failures: {e}"
                        ) from e
                    await asyncio.sleep(0.05)

        except asyncio.CancelledError:
            self._logger.info("hands_free_loop_cancelled")
            if self._wake_detector:
                await self._wake_detector.cancel()
            if self._state_machine.current_state != VoiceState.IDLE:
                self._state_machine.force_state(VoiceState.IDLE, reason="loop_cancelled")
            raise
        finally:
            if self._wake_detector:
                await self._wake_detector.stop()
            if self._state_machine.current_state != VoiceState.IDLE:
                self._state_machine.force_state(VoiceState.IDLE, reason="loop_finished")
