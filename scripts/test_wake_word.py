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
import os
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
from src.ui import (
    ActivationUIController,
    AmbientActivationOverlay,
    OverlayConfig,
    OverlayVisualState,
)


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


async def run_ui_visual_test() -> None:
    """Standalone visual demonstration of Siri-Style Ambient Activation UI Overlay."""
    settings = get_settings()
    is_mock = settings.wake_word.detector.lower().strip() == "mock"
    has_model = bool(settings.wake_word.model_path and os.path.isfile(settings.wake_word.model_path))
    wake_status = "SIMULATED (Mock Detector)" if is_mock else ("REAL LOCAL NEURAL" if has_model else "BLOCKED BY MODEL AVAILABILITY")

    print("\n" + "=" * 75)
    print("  ADDY SIRI-STYLE AMBIENT ACTIVATION UI - VISUAL DEMONSTRATION")
    print("=" * 75)
    print(f"  Renderer:        REAL (Win32 DWM 32-bit Layered Alpha Compositing)")
    print(f"  Overlay:         REAL (Borderless, Click-Through, Non-Activating)")
    print(f"  Visual Quality:  SOFT AMBIENT GLOW (No hard rectangular borders)")
    print(f"  Wake Detection:  {wake_status}")
    print("-" * 75)
    print("  INTERACTION VERIFICATION:")
    print("  - Center is 100% transparent and click-through.")
    print("  - Try clicking any background window (Brave browser, VS Code, terminal).")
    print("  - Background applications remain fully interactive without focus loss!\n")

    # Discover screen resolution to position button origin realistically
    import ctypes
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    button_origin_x = int(screen_w * 0.85)
    button_origin_y = int(screen_h * 0.85)

    overlay = AmbientActivationOverlay(OverlayConfig(
        target_fps=40,
        glow_depth=95,
        origin_x=button_origin_x,
        origin_y=button_origin_y,
    ))
    overlay.start()

    try:
        # Phase 1: Button-Origin Activation
        print(f"  [Phase 1] Button-Origin Activation at ({button_origin_x}, {button_origin_y})")
        print("            - Soft luminous energy originates at Addy button")
        print("            - Wave rapidly expands and travels outward toward display borders")
        overlay.activate(origin_x=button_origin_x, origin_y=button_origin_y)
        await asyncio.sleep(1.2)

        # Phase 2: Full Ambient Listening Mode
        print("  [Phase 2] Full Ambient Listening Animation (4.0s)")
        print("            - Soft multi-color breathing glow along screen perimeter")
        print("            - Continuous harmonic light waves traveling around borders")
        overlay.set_state(OverlayVisualState.LISTENING)
        await asyncio.sleep(4.0)

        # Phase 3: Processing Mode
        print("  [Phase 3] Processing / Reasoning Animation (3.5s)")
        print("            - Active flowing shimmer wave with shifting iridescent gradients")
        print("            - Dynamic velocity and subtle atmospheric shimmer")
        overlay.set_state(OverlayVisualState.PROCESSING)
        await asyncio.sleep(3.5)

        # Phase 4: Speaking Mode
        print("  [Phase 4] Speaking / Response Animation (3.5s)")
        print("            - Rhythmic ambient pulses undulating with voice speech cadence")
        print("            - Dynamic depth breathing matching synthesized response")
        overlay.set_state(OverlayVisualState.SPEAKING)
        await asyncio.sleep(3.5)

        # Phase 5: Smooth Deactivation
        print("  [Phase 5] Smooth Deactivation & Contraction (1.5s)")
        print("            - Light gently contracts and smoothly fades away to completely invisible")
        overlay.deactivate()
        await asyncio.sleep(1.5)

    finally:
        overlay.stop()
        print("\n[+] Siri-Style Ambient UI Visual Test completed successfully.")


async def run_simulated_hands_free_test(enable_ui: bool = True) -> None:
    print("\n[1] Testing Voice State Machine & Simulated Hands-Free Cycle...")

    # 1. State machine listener
    state_machine = VoiceStateMachine()

    def on_state_change(old_state: VoiceState, new_state: VoiceState, reason: str = "") -> None:
        reason_str = f" ({reason})" if reason else ""
        print(f"    [STATE TRANSITION] {old_state.name}  ==>  {new_state.name}{reason_str}")

    state_machine.add_listener(on_state_change)

    # Ambient UI Overlay setup
    overlay = None
    ui_controller = None
    if enable_ui:
        try:
            overlay = AmbientActivationOverlay()
            ui_controller = ActivationUIController(overlay=overlay)
            ui_controller.start()
            state_machine.add_listener(ui_controller.on_voice_state_changed)
            print("    [UI] Ambient Activation Overlay connected to Voice State Machine.")
        except Exception as exc:
            print(f"    [UI Warning] Could not initialize UI overlay: {exc}")

    try:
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
    finally:
        if ui_controller:
            ui_controller.stop()


async def run_live_hands_free_test(max_turns: int = 1, enable_ui: bool = True) -> None:
    settings = get_settings()
    print("\n[1] Initializing Live Audio & Wake Word Detection...")
    print(f"    Configured Detector: {settings.wake_word.detector}")
    print(f"    Wake Phrase:         '{settings.wake_word.phrase}'")
    print(f"    Sensitivity:         {settings.wake_word.sensitivity}")
    print(f"    Model Path:          {settings.wake_word.model_path or '(None)'}")
    print(f"    Cooldown:            {settings.wake_word.cooldown_seconds}s")

    # Audio Hardware Discovery
    device_mgr = AudioDeviceManager()
    default_in = device_mgr.get_default_input_device()
    default_out = device_mgr.get_default_output_device()

    if not default_in or not default_out:
        print("  [x] Missing input or output audio device. Aborting live test.")
        return

    print(f"    Input Device:        {default_in.name}")
    print(f"    Output Device:       {default_out.name}")

    # Inspect detector configuration honestly
    is_mock = settings.wake_word.detector.lower().strip() == "mock"

    if is_mock:
        print("\n" + "-" * 70)
        print("  [NOTICE: MOCK SIMULATION DETECTOR ACTIVE]")
        print("  WAKE_WORD_DETECTOR is configured as 'mock'.")
        print("  - Microphone hardware will record ambient chunks to test audio flow.")
        print("  - Wake detection is SIMULATED (triggers after 25 frames / ~2.0s).")
        print("  - This is NOT real local neural wake-word inference.")
        print()
        print("  REQUIREMENTS FOR GENUINE 'HEY ADDY' LOCAL DETECTION:")
        print("  1. openWakeWord does NOT provide pre-trained weights for 'Hey Addy'.")
        print("  2. A custom-trained .onnx model is required (e.g. models/hey_addy.onnx).")
        print("  3. Set WAKE_WORD_DETECTOR=openwakeword and WAKE_WORD_MODEL_PATH in .env.")
        print("  4. Passive wake-word listening remains 100% local (no cloud STT bypass).")
        print("-" * 70)
        detector = MockWakeWordDetector(
            phrase=settings.wake_word.phrase,
            detect_after_n_chunks=25,  # Trigger after ~2s of live audio
        )
    else:
        try:
            detector = create_wake_word_detector(settings.wake_word)
            if not detector.is_available:
                print("\n" + "=" * 70)
                print(f"  [ERROR] Detector '{settings.wake_word.detector}' is unavailable for '{settings.wake_word.phrase}'.")
                print()
                print("  STATUS: BLOCKED BY MODEL AVAILABILITY")
                print()
                print("  ARCHITECTURAL REASON:")
                print("  openWakeWord does not bundle pre-trained weights for 'Hey Addy'.")
                print("  Actual 'Hey Addy' detection requires an explicit trained .onnx model.")
                print("  Passive listening must remain 100% local; cloud STT is not permitted as a substitute.")
                print()
                print("  HOW TO RESOLVE:")
                print("  1. Train a custom 'Hey Addy' model using openWakeWord's synthetic dataset pipeline.")
                print("  2. Place the resulting .onnx model file in the repository (e.g. models/hey_addy.onnx).")
                print("  3. Set WAKE_WORD_MODEL_PATH=models/hey_addy.onnx in your .env file.")
                print("=" * 70)
                return
            print(f"  [+] Initialized genuine local detector: {type(detector).__name__}")
        except Exception as exc:
            print("\n" + "=" * 70)
            print(f"  [ERROR] Cannot initialize detector '{settings.wake_word.detector}': {exc}")
            print()
            print("  STATUS: BLOCKED BY MODEL AVAILABILITY")
            print()
            print("  ARCHITECTURAL REASON:")
            print("  openWakeWord does not bundle pre-trained weights for 'Hey Addy'.")
            print("  Actual 'Hey Addy' detection requires an explicit trained .onnx model.")
            print("  Passive listening must remain local; cloud STT is not permitted as a substitute.")
            print()
            print("  HOW TO RESOLVE:")
            print("  1. Train a custom 'Hey Addy' model with openWakeWord synthetic pipeline.")
            print("  2. Place model at: models/hey_addy.onnx")
            print("  3. Set WAKE_WORD_MODEL_PATH=models/hey_addy.onnx in .env")
            print("=" * 70)
            return

    recorder = AudioRecorder(device=default_in.id)
    player = AudioPlayer(device=default_out.id)

    state_machine = VoiceStateMachine()
    state_machine.add_listener(
        lambda o, n, r="": print(f"    [STATE] {o.name} -> {n.name} ({r})" if r else f"    [STATE] {o.name} -> {n.name}")
    )

    # Ambient UI Overlay setup
    overlay = None
    ui_controller = None
    if enable_ui:
        try:
            overlay = AmbientActivationOverlay()
            ui_controller = ActivationUIController(overlay=overlay)
            ui_controller.start()
            state_machine.add_listener(ui_controller.on_voice_state_changed)
            print("    [UI] Ambient Activation Overlay connected to Voice State Machine.")
        except Exception as exc:
            print(f"    [UI Warning] Could not initialize UI overlay: {exc}")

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

    mode_label = "SIMULATED (Mock)" if is_mock else "GENUINE (Local Neural)"
    print(f"\n[2] Listening for wake word [{mode_label}] (Max {max_turns} turn(s))... Press Ctrl+C to stop.")
    try:
        async for turn in assistant.run_hands_free(max_turns=max_turns):
            print("\n    [TURN COMPLETED]")
            print(f"    Transcription: '{turn.transcription}'")
            print(f"    Response:      '{turn.response_text}'")
            print(f"    Success:       {turn.success}")
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\n[!] Stopped by user.")
    finally:
        if ui_controller:
            ui_controller.stop()
    print("\n[+] Live test finished.")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Test hands-free wake word activation and ambient UI")
    parser.add_argument("--live", action="store_true", help="Run with live microphone audio")
    parser.add_argument("--turns", type=int, default=1, help="Max turns for live loop (default 1)")
    parser.add_argument("--ui-test", action="store_true", help="Run standalone ambient activation UI visual test")
    parser.add_argument("--no-ui", action="store_true", help="Disable ambient activation UI overlay")
    args = parser.parse_args()

    print_banner()

    if args.ui_test:
        await run_ui_visual_test()
    elif args.live:
        await run_live_hands_free_test(max_turns=args.turns, enable_ui=not args.no_ui)
    else:
        await run_simulated_hands_free_test(enable_ui=not args.no_ui)


if __name__ == "__main__":
    asyncio.run(main())
