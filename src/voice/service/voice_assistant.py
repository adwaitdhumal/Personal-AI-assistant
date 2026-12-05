"""Voice assistant adapter service.

Connects speech input (Microphone/AudioData) to the existing AgentOrchestrator
and returns speech output (TTS/Speaker). The AgentOrchestrator remains completely
independent of audio and hardware concerns.

M6 extends this adapter with hands-free wake-word detection, explicit state
machine management, self-activation prevention, and one-shot utterance support.
"""

from __future__ import annotations

import asyncio
import re
from typing import AsyncIterator, Callable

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
from src.voice.tts.normalizer import normalize_for_speech
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.models import WakeDetectionResult
from src.voice.wake.interfaces.exceptions import WakeWordError


_WHISPER_NOISE_TAG_RE = re.compile(
    r"^[\(\[\*][a-zA-Z0-9_\s\-\.\,\!\?]+[\)\]\*]$",
    re.IGNORECASE,
)

_COMMON_NOISE_HALLUCINATIONS = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thanks for watching!",
    "please subscribe",
    "please subscribe.",
    "subscribe",
    "subscribe.",
    "you",
    "you.",
    "the",
    "the.",
    "a",
    "i",
    "i'm sorry to find",
    "i'm sorry to find.",
    "i'm sorry.",
    "i don't know how to do that",
    "i don't know how to do that.",
    "i don't know.",
    "i don't know",
}

_NOISE_SUBSTRING_MARKERS = (
    "subtitles by",
    "translated by",
    "transcribed by",
    "captioned by",
    "all rights reserved",
    "amara.org",
)


def is_unintelligible_or_noise(text: str) -> bool:
    """Determine whether transcribed text represents silence, noise, or a known STT hallucination.

    Args:
        text: Raw transcription string from the STT provider.

    Returns:
        True if the text is empty, punctuation-only, a non-speech tag, or a known
        hallucination; False if it represents an intelligible candidate command.
    """
    if not text or not text.strip():
        return True

    stripped = text.strip()

    # 1. Check if string contains no alphanumeric characters (e.g. '.', '...', '???', '---', ',')
    alnum_content = re.sub(r"[^\w\s]", "", stripped).strip()
    if not alnum_content:
        return True

    # 2. Too short to be a meaningful command (e.g., single stray letter from audio artifact), but allow single digits (e.g. '1')
    if len(alnum_content) < 2 and not alnum_content.isdigit():
        return True

    # 3. Audio tags like [music], (applause), *laughter*, [blank_audio], [silence]
    if _WHISPER_NOISE_TAG_RE.match(stripped):
        return True

    # Musical note or sound symbol characters
    if any(char in stripped for char in ("♪", "♫", "♬", "♩")):
        return True

    # 4. Known Whisper silence/noise phantom hallucinations (case-insensitive)
    lower = stripped.lower()
    if lower in _COMMON_NOISE_HALLUCINATIONS:
        return True

    if alnum_content.lower() in _COMMON_NOISE_HALLUCINATIONS:
        return True

    # 5. Subtitle credits and artifact phrases
    for marker in _NOISE_SUBSTRING_MARKERS:
        if marker in lower:
            return True

    return False


def is_audio_capture_error(exc: BaseException) -> bool:
    """Determine whether an exception is confirmed to originate in audio capture hardware or stream."""
    if isinstance(exc, AudioDeviceError):
        return True
    cause = getattr(exc, "__cause__", None)
    if isinstance(cause, AudioDeviceError):
        return True
    return False


def calculate_backoff_delay(
    consecutive_failures: int,
    initial_delay: float = 1.0,
    multiplier: float = 2.0,
    max_delay: float = 30.0,
) -> float:
    """Calculate bounded exponential backoff delay."""
    if consecutive_failures <= 0:
        return 0.0
    delay = initial_delay * (multiplier ** (consecutive_failures - 1))
    return min(delay, max_delay)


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
        recovery_initial_delay: float = 1.0,
        recovery_multiplier: float = 2.0,
        recovery_max_delay: float = 30.0,
        recovery_max_consecutive_failures: int = 5,
        on_audio_status_change: Callable[[bool, str], None] | None = None,
        on_confirmation: Any | None = None,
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
        self._recovery_initial_delay = recovery_initial_delay
        self._recovery_multiplier = recovery_multiplier
        self._recovery_max_delay = recovery_max_delay
        self._recovery_max_consecutive_failures = recovery_max_consecutive_failures
        self._on_audio_status_change = on_audio_status_change
        self._on_confirmation = on_confirmation
        self._consecutive_capture_failures = 0
        self._is_audio_degraded = False
        self._cached_prompt_audio: AudioData | None = None
        self._logger = get_logger("voice.assistant")

    @property
    def is_audio_degraded(self) -> bool:
        """Whether audio capture is currently in a degraded state."""
        return self._is_audio_degraded

    @property
    def consecutive_capture_failures(self) -> int:
        """Current count of consecutive audio capture failures."""
        return self._consecutive_capture_failures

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

        # Digital silence check: if PCM signal energy is negligible (< 15.0 RMS), reject before STT
        if self._recorder is not None and audio.duration_seconds >= 1.0:
            try:
                # Read raw PCM from WAV content (skip 44 byte header if WAV)
                raw_pcm = audio.content[44:] if audio.format.lower() == "wav" and len(audio.content) > 44 else audio.content
                rms = AudioRecorder._compute_pcm_rms(raw_pcm)
                if rms < 15.0:
                    self._logger.info(
                        "audio_rejected_as_silence",
                        rms=round(rms, 2),
                        duration=round(audio.duration_seconds, 2),
                    )
                    self._state_machine.transition_to(VoiceState.IDLE, reason="rejected_silence_audio")
                    return VoiceTurnResult(
                        transcription="",
                        response_text="",
                        audio_output=None,
                        success=True,
                    )
            except Exception:
                pass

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

        if not user_text or is_unintelligible_or_noise(user_text):
            self._logger.info(
                "transcription_rejected_as_noise",
                reason="noise_or_hallucination" if user_text else "empty_transcription",
                char_length=len(user_text) if user_text else 0,
                has_alnum=bool(re.search(r"\w", user_text)) if user_text else False,
            )
            self._state_machine.transition_to(VoiceState.IDLE, reason="rejected_noise_transcription")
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
        response_text = await self._orchestrator.handle_message(
            user_text,
            on_confirmation=self._on_confirmation,
        )

        # Synthesize audio via TTS provider
        audio_output: AudioData | None = None
        try:
            speech_text = normalize_for_speech(response_text)
            self._logger.debug(
                "synthesizing_speech",
                tts_provider=self._tts.provider_name,
                text_length=len(speech_text),
                raw_length=len(response_text),
            )
            if speech_text:
                tts_resp = await self._tts.synthesize(speech_text)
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

    async def _generate_in_memory_stream(self) -> AsyncIterator[AudioData]:
        """Generate simulated silence chunks when no physical recorder is attached."""
        while True:
            await asyncio.sleep(0.005)
            yield AudioData.from_pcm(b"\x00\x00" * 1280)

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
            stream = self._recorder.stream_chunks(chunk_duration=0.08)
        else:
            stream = self._generate_in_memory_stream()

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
            except AudioDeviceError as e:
                self._logger.error("wake_word_audio_device_error", error=str(e))
                self._state_machine.transition_to(VoiceState.ERROR, reason=f"audio_device_error: {e}")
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

        # Stop active continuous wake-listening stream cleanly so microphone is isolated
        if self._recorder is not None:
            try:
                self._recorder.close()
            except Exception:
                pass

        try:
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
                        # Use cached prompt audio if already synthesized to eliminate subprocess delay
                        if self._cached_prompt_audio is None:
                            prompt_text = normalize_for_speech(self._activation_prompt_text)
                            if prompt_text:
                                prompt_tts = await self._tts.synthesize(prompt_text)
                                self._cached_prompt_audio = prompt_tts.audio_data
                        if self._cached_prompt_audio is not None:
                            await self._player.play(self._cached_prompt_audio)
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
        finally:
            # Guarantee state machine returns to IDLE if turn was interrupted or failed in non-idle state
            if self._state_machine.current_state not in (VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.ERROR):
                self._state_machine.force_state(VoiceState.IDLE, reason="turn_cleanup")

    async def run_hands_free(
        self,
        stop_event: asyncio.Event | None = None,
        max_turns: int | None = None,
        command_duration: float = 5.0,
        recovery_initial_delay: float | None = None,
        recovery_multiplier: float | None = None,
        recovery_max_delay: float | None = None,
        recovery_max_consecutive_failures: int | None = None,
    ) -> AsyncIterator[VoiceTurnResult]:
        """Continuous background hands-free listening loop with bounded backoff audio recovery.

        Listens for wake words, processes commands, speaks responses, and resumes
        listening continuously until cancelled or stop_event is set.

        Recoverable errors (confirmed to originate in audio capture hardware or stream)
        trigger bounded exponential backoff (1s, 2s, 4s, 8s, 16s, capped at 30s) and degraded
        mode after 5 consecutive failures. Non-recoverable errors are raised immediately.

        Args:
            stop_event: Optional asyncio.Event to trigger loop termination.
            max_turns: Optional limit on completed turns (useful for tests).
            command_duration: Duration to record commands in seconds.
            recovery_initial_delay: Initial retry backoff in seconds (default 1.0).
            recovery_multiplier: Exponential backoff factor (default 2.0).
            recovery_max_delay: Maximum retry backoff in seconds (default 30.0).
            recovery_max_consecutive_failures: Failures before degraded mode (default 5).

        Yields:
            VoiceTurnResult for each completed turn.
        """
        turns_completed = 0
        self._consecutive_capture_failures = 0
        self._is_audio_degraded = False

        init_delay = recovery_initial_delay if recovery_initial_delay is not None else self._recovery_initial_delay
        multiplier = recovery_multiplier if recovery_multiplier is not None else self._recovery_multiplier
        max_delay = recovery_max_delay if recovery_max_delay is not None else self._recovery_max_delay
        max_failures = (
            recovery_max_consecutive_failures
            if recovery_max_consecutive_failures is not None
            else self._recovery_max_consecutive_failures
        )

        try:
            while True:
                if stop_event is not None and stop_event.is_set():
                    break

                if max_turns is not None and turns_completed >= max_turns:
                    break

                try:
                    result = await self.listen_for_wake_word_and_respond(
                        command_duration=command_duration,
                    )
                    turns_completed += 1

                    # Reset consecutive-failure counter only after audio capture genuinely recovers
                    if self._consecutive_capture_failures > 0 or self._is_audio_degraded:
                        self._logger.info(
                            "audio_capture_recovered",
                            previous_failures=self._consecutive_capture_failures,
                        )
                        self._consecutive_capture_failures = 0
                        self._is_audio_degraded = False
                        if self._on_audio_status_change:
                            try:
                                self._on_audio_status_change(False, "Audio capture recovered")
                            except Exception as cb_exc:
                                self._logger.debug("audio_status_callback_error", error=str(cb_exc))

                    yield result
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    if not is_audio_capture_error(e):
                        self._logger.error("hands_free_non_recoverable_error", error=str(e))
                        if self._state_machine.current_state != VoiceState.IDLE:
                            self._state_machine.force_state(
                                VoiceState.IDLE,
                                reason=f"non_recoverable_error: {e}",
                            )
                        raise

                    self._consecutive_capture_failures += 1

                    # Calculate bounded exponential backoff
                    delay = calculate_backoff_delay(
                        self._consecutive_capture_failures,
                        initial_delay=init_delay,
                        multiplier=multiplier,
                        max_delay=max_delay,
                    )

                    # When failure threshold reached, enter degraded-mode polling
                    if self._consecutive_capture_failures >= max_failures:
                        if not self._is_audio_degraded:
                            self._is_audio_degraded = True
                            self._logger.warning(
                                "audio_capture_degraded_mode_entered",
                                consecutive_failures=self._consecutive_capture_failures,
                                max_delay=max_delay,
                            )
                            if self._on_audio_status_change:
                                try:
                                    self._on_audio_status_change(
                                        True,
                                        f"Microphone unavailable ({self._consecutive_capture_failures} failures)",
                                    )
                                except Exception as cb_exc:
                                    self._logger.debug("audio_status_callback_error", error=str(cb_exc))
                        # In degraded mode, poll at max_delay
                        delay = max_delay

                    self._logger.warning(
                        "audio_capture_failure_backing_off",
                        error=str(e),
                        consecutive_failures=self._consecutive_capture_failures,
                        backoff_delay=delay,
                        is_degraded=self._is_audio_degraded,
                    )

                    if self._state_machine.current_state != VoiceState.ERROR:
                        self._state_machine.force_state(
                            VoiceState.ERROR,
                            reason=f"audio_capture_failure: {e}",
                        )

                    # Cancellable interruptible wait
                    if stop_event is not None:
                        try:
                            await asyncio.wait_for(stop_event.wait(), timeout=delay)
                            # stop_event was signaled; exit cleanly without waiting
                            break
                        except asyncio.TimeoutError:
                            # Delay elapsed normally; retry on next iteration
                            pass
                    else:
                        await asyncio.sleep(delay)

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
            if self._is_audio_degraded and self._on_audio_status_change:
                try:
                    self._on_audio_status_change(False, "Hands-free loop stopped")
                except Exception:
                    pass
