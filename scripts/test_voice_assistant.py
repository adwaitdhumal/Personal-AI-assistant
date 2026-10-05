"""Manual hardware test script for Voice Interface (M2).

Validates:
1. Audio device discovery and selection (Microphone & Speaker)
2. Speech-to-Text transcription
3. AgentOrchestrator reasoning
4. Text-to-Speech synthesis and playback

Usage:
    python scripts/test_voice_assistant.py [--duration SECONDS] [--offline]
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.logging import setup_logging
from src.config.settings import get_settings
from src.llm.providers.factory import create_llm_provider
from src.voice.audio.device_manager import AudioDeviceManager
from src.voice.audio.player import AudioPlayer
from src.voice.audio.recorder import AudioRecorder
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.factory import create_stt_provider
from src.voice.tts.factory import create_tts_provider


async def run_voice_test(duration: float = 4.0, force_offline: bool = False) -> None:
    settings = get_settings()

    setup_logging(
        level=settings.logging.level,
        log_format=settings.logging.format,
    )

    print("=" * 65)
    print("  Personal AI Assistant - Voice Interface Test (M2)")
    print("=" * 65)

    # 1. Audio Hardware Discovery
    print("\n[1] Querying Audio Devices...")
    manager = AudioDeviceManager()
    devices = manager.list_devices()

    if not devices:
        print("  [x] No audio devices found on this system!")
        return

    print(f"  Found {len(devices)} total audio endpoint(s):")
    for dev in devices:
        types = []
        if dev.is_input:
            types.append("IN")
        if dev.is_output:
            types.append("OUT")
        type_str = "/".join(types)
        print(f"    [{dev.id:2d}] {dev.name} ({type_str}, {int(dev.default_sample_rate)}Hz)")

    default_in = manager.get_default_input_device()
    default_out = manager.get_default_output_device()

    print("\n[2] Selected Devices:")
    if default_in:
        print(f"  Input  (Mic):     [{default_in.id}] {default_in.name}")
    else:
        print("  Input  (Mic):     None detected!")

    if default_out:
        print(f"  Output (Speaker): [{default_out.id}] {default_out.name}")
    else:
        print("  Output (Speaker): None detected!")

    if not default_in:
        print("\n[!] Cannot proceed with microphone test: No input device available.")
        return

    # 2. Providers Initialization
    print("\n[3] Initializing Voice Providers:")
    # STT Provider
    if force_offline or not settings.stt.provider:
        stt_provider_name = "mock" if not settings.stt.api_key else "openai"
    else:
        stt_provider_name = settings.stt.provider

    stt_settings = settings.stt.model_copy(update={"provider": stt_provider_name})
    try:
        stt = create_stt_provider(stt_settings)
        print(f"  STT Provider: {stt.provider_name}")
    except Exception as e:
        print(f"  [x] STT Provider failed to initialize: {e}")
        return

    # TTS Provider
    if force_offline or not settings.tts.provider:
        tts_provider_name = "sapi"  # Native offline Windows TTS by default!
    else:
        tts_provider_name = settings.tts.provider

    tts_settings = settings.tts.model_copy(update={"provider": tts_provider_name})
    try:
        tts = create_tts_provider(tts_settings)
        print(f"  TTS Provider: {tts.provider_name} (offline local)")
    except Exception as e:
        print(f"  [x] TTS Provider failed to initialize: {e}")
        return

    # LLM Provider
    llm_settings = settings.llm
    if not llm_settings.provider or not llm_settings.api_key:
        print("  LLM Provider: Using local deterministic echo agent (no LLM_API_KEY set)")
        from tests.unit.test_orchestrator import MockLLMProvider

        llm = MockLLMProvider(["Hello! I heard your voice and am responding through your speakers."])
    else:
        llm = create_llm_provider(llm_settings)
        print(f"  LLM Provider: {llm.provider_name}")

    # Build Voice Assistant
    orchestrator = AgentOrchestrator(provider=llm)
    recorder = AudioRecorder(sample_rate=16000, channels=1, device=default_in.id if default_in else None)
    player = AudioPlayer(device=default_out.id if default_out else None)
    assistant = VoiceAssistant(
        orchestrator=orchestrator,
        stt=stt,
        tts=tts,
        recorder=recorder,
        player=player,
    )

    # 3. Interactive Voice Test Turn
    print("\n" + "=" * 65)
    print(f"  READY: Recording {duration:.1f} seconds of audio from your microphone.")
    print("  Speak into your microphone now...")
    print("=" * 65)

    input("\nPress ENTER to start recording... ")
    print(f">> [RECORDING for {duration:.1f}s] Speak now! ...", flush=True)

    try:
        result = await assistant.listen_and_respond(duration=duration)
    except Exception as e:
        print(f"\n[x] Voice turn failed: {e}")
        return

    print("\n" + "-" * 65)
    print("  VOICE TURN REPORT")
    print("-" * 65)
    print(f"  Transcription:      {result.transcription or '(none / empty)'}")
    print(f"  Assistant Response: {result.response_text or '(none)'}")
    print(f"  TTS Audio Output:   {'Generated successfully' if result.audio_output else 'None'}")
    if result.audio_output:
        print(f"  Audio Duration:     {result.audio_output.duration_seconds:.2f}s ({result.audio_output.size_bytes} bytes)")
    print(f"  Status:             {'SUCCESS' if result.success else 'FAILED: ' + str(result.error_message)}")
    print("=" * 65 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Personal AI Assistant Voice Interface Test")
    parser.add_argument("--duration", type=float, default=4.0, help="Recording duration in seconds")
    parser.add_argument("--offline", action="store_true", help="Force local offline SAPI and mock STT")
    args = parser.parse_args()

    asyncio.run(run_voice_test(duration=args.duration, force_offline=args.offline))


if __name__ == "__main__":
    main()
