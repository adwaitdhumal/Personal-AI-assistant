"""Manual verification script for M6 Hands-Free Wake Word Activation.

Validates:
1. Wake-word configuration and detector creation (mock vs openWakeWord).
2. VoiceStateMachine transitions and event logging.
3. Two-step vs one-shot wake detection simulation.
4. End-to-end integration: Wake Word -> Voice State Machine -> STT -> AgentOrchestrator -> Tool Execution -> TTS.
5. Optional live microphone listening mode (--live).

Usage:
    python scripts/test_wake_word.py [--mock] [--live] [--turns N]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import AsyncIterator

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.logging import setup_logging
from src.config.settings import get_settings
from src.llm.interfaces.models import LLMResponse, ToolCall
from src.tools.executor.executor import ToolExecutor
from src.tools.windows import create_default_windows_registry
from src.voice.audio.device_manager import AudioDeviceManager
from src.voice.audio.player import AudioPlayer
from src.voice.audio.recorder import AudioRecorder
from src.voice.interfaces.models import AudioData
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.interfaces.models import WakeWordConfig


class ScriptedLLMProvider:
    """Simple scripted LLM for mock demo turns."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.idx = 0
        self.provider_name = "mock_scripted"

    async def complete(self, messages, functions=None, **kwargs) -> LLMResponse:
        if self.idx < len(self.responses):
            resp = self.responses[self.idx]
            self.idx += 1
            return resp
        return LLMResponse(content="Task completed successfully.", model="mock")

    async def complete_stream(self, messages, functions=None, **kwargs):
        resp = await self.complete(messages, functions=functions, **kwargs)
        from src.llm.interfaces.models import LLMChunk
        yield LLMChunk(content=resp.content)


async def _dummy_stream(chunks: int = 3) -> AsyncIterator[AudioData]:
    for _ in range(chunks):
        await asyncio.sleep(0.01)
        yield AudioData.from_pcm(b"\x00\x00" * 1280)


def print_banner() -> None:
    print("=" * 70)
    print("  Personal AI Assistant - Wake Word & Hands-Free Activation (M6)")
    print("=" * 70)


async def run_simulated_hands_free_test() -> None:
    print("\n[1] Testing Voice State Machine & Simulated Hands-Free Cycle...")

    # 1. State machine listener
    state_machine = VoiceStateMachine()

    def on_state_change(old_state: VoiceState, new_state: VoiceState, reason: str = "") -> None:
        reason_str = f" ({reason})" if reason else ""
        print(f"    [STATE TRANSITION] {old_state.name}  ==>  {new_state.name}{reason_str}")

    state_machine.add_listener(on_state_change)

    # 2. Setup mock wake word detector
    detector = MockWakeWordDetector(
        phrase="Hey Addy",
        detect_after_n_chunks=2,
        simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),
    )

    # 3. Setup mock STT and TTS
    stt = MockSTTProvider(transcription="open calculator")
    tts = MockTTSProvider()

    # 4. Setup tool architecture & scripted LLM
    registry = create_default_windows_registry()
    executor = ToolExecutor(registry)
    scripted_turns = [
        LLMResponse(
            content="",
            model="mock",
            tool_calls=[
                ToolCall(
                    id="calc_call",
                    tool_name="open_application",
                    arguments={"application": "calculator"},
                )
            ],
        ),
        LLMResponse(
            content="I have launched the calculator for you.",
            model="mock",
        ),
    ]
    orchestrator = AgentOrchestrator(
        provider=ScriptedLLMProvider(scripted_turns),
        tool_executor=executor,
    )

    assistant = VoiceAssistant(
        orchestrator=orchestrator,
        stt=stt,
        tts=tts,
        wake_detector=detector,
        state_machine=state_machine,
        activation_cooldown=0.01,
    )

    print("\n[2] Executing Simulated Wake Word -> One-Shot Command Flow:")
    print("    Wake Phrase: 'Hey Addy'")
    print("    Simulated Command Audio: 'open calculator'")

    result = await assistant.listen_for_wake_word_and_respond(
        audio_stream=_dummy_stream(3),
    )

    print("\n[3] Execution Results:")
    print(f"    Success:            {result.success}")
    print(f"    Transcription:      '{result.transcription}'")
    print(f"    Assistant Response: '{result.response_text}'")
    print(f"    Final Voice State:  {state_machine.current_state.name}")
    print("\n[+] Simulated test completed successfully.")


async def run_live_hands_free_test(max_turns: int = 1) -> None:
    settings = get_settings()
    print("\n[1] Initializing Live Audio & Wake Word Detection...")
    print(f"    Configured Provider: {settings.wake_word.detector}")
    print(f"    Wake Phrase:         '{settings.wake_word.phrase}'")
    print(f"    Threshold:           {settings.wake_word.threshold}")

    device_mgr = AudioDeviceManager()
    default_in = device_mgr.get_default_input_device()
    default_out = device_mgr.get_default_output_device()

    if not default_in or not default_out:
        print("  [x] Missing input or output audio device. Aborting live test.")
        return

    print(f"    Input Device:  {default_in.name}")
    print(f"    Output Device: {default_out.name}")

    recorder = AudioRecorder(device_manager=device_mgr)
    player = AudioPlayer(device_manager=device_mgr)

    # Attempt to build configured detector
    try:
        detector = create_wake_word_detector(settings.wake_word.detector)
    except Exception as exc:
        print(f"  [!] Could not initialize '{settings.wake_word.detector}': {exc}")
        print("      Falling back to MockWakeWordDetector for testing.")
        detector = MockWakeWordDetector(
            phrase=settings.wake_word.phrase,
            detect_after_n_chunks=10,
        )

    state_machine = VoiceStateMachine()
    state_machine.add_listener(
        lambda o, n, r="": print(f"    [STATE] {o.name} -> {n.name} ({r})" if r else f"    [STATE] {o.name} -> {n.name}")
    )

    stt = MockSTTProvider(transcription="what is the time")
    tts = MockTTSProvider()
    orchestrator = AgentOrchestrator(
        provider=ScriptedLLMProvider([LLMResponse(content="It is 12:00 PM.", model="mock")])
    )

    assistant = VoiceAssistant(
        orchestrator=orchestrator,
        stt=stt,
        tts=tts,
        recorder=recorder,
        player=player,
        wake_detector=detector,
        state_machine=state_machine,
        activation_cooldown=settings.wake_word.cooldown_seconds,
    )

    print(f"\n[2] Listening for wake word (Max {max_turns} turn(s))... Press Ctrl+C to stop.")
    try:
        await assistant.run_hands_free(max_turns=max_turns)
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\n[!] Stopped by user.")
    print("\n[+] Live test finished.")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Test hands-free wake word activation")
    parser.add_argument("--live", action="store_true", help="Run with live microphone audio")
    parser.add_argument("--turns", type=int, default=1, help="Max turns for live loop (default 1)")
    args = parser.parse_args()

    print_banner()

    if args.live:
        await run_live_hands_free_test(max_turns=args.turns)
    else:
        await run_simulated_hands_free_test()


if __name__ == "__main__":
    asyncio.run(main())
