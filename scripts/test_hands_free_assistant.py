"""Manual Live Test Tool for Real 'Hey Addy' Wake-Word Detector.

Uses the actual microphone stream, openWakeWord, and models/hey_addy.onnx.
Prints real-time confidence scores and detects 'Hey Addy' activations.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np

from src.voice.interfaces.models import AudioData
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.models import WakeWordConfig, WakeWordState

MODEL_PATH = Path("models/hey_addy.onnx")
CHUNK_SIZE = 1280  # 80 ms at 16 kHz
SAMPLE_RATE = 16000


def print_banner(model_path: Path, phrase: str, threshold: float) -> None:
    print("=" * 60)
    print("  Hands-Free Wake-Word Verification Tool")
    print("=" * 60)
    print("Detector: REAL LOCAL MODEL")
    print(f"Phrase: {phrase}")
    print(f"Model: {model_path.as_posix()}")
    print("Runtime: ONNX Runtime")
    print(f"Threshold: {threshold:.2f}")
    print("Status: READY")
    print("=" * 60)
    print("Listening... Speak 'Hey Addy' into your microphone.")
    print("Press Ctrl+C to terminate.")
    print("-" * 60)


async def run_live_test(threshold: float, duration: Optional[float] = None) -> None:
    """Run real-time microphone detection using OpenWakeWordDetector."""
    try:
        import sounddevice as sd
    except ImportError:
        print("Error: sounddevice is required for microphone streaming.")
        sys.exit(1)

    if not MODEL_PATH.exists():
        print(f"Error: Model not found at {MODEL_PATH.resolve()}")
        sys.exit(1)

    config = WakeWordConfig(
        phrase="Hey Addy",
        sensitivity=threshold,
        model_path=str(MODEL_PATH),
    )
    detector = OpenWakeWordDetector(config=config, model_path=str(MODEL_PATH))
    await detector.start()

    print_banner(MODEL_PATH, "Hey Addy", threshold)

    audio_queue: asyncio.Queue[bytes] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def audio_callback(indata: np.ndarray, frames: int, time_info: dict, status: int) -> None:
        if status:
            print(f"Audio stream status warning: {status}", file=sys.stderr)
        raw_bytes = indata.tobytes()
        loop.call_soon_threadsafe(audio_queue.put_nowait, raw_bytes)

    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype=np.int16,
        blocksize=CHUNK_SIZE,
        callback=audio_callback,
    )

    detections = 0
    start_time = time.time()

    with stream:
        try:
            while True:
                if duration and (time.time() - start_time >= duration):
                    break

                raw_bytes = await audio_queue.get()
                audio_data = AudioData(content=raw_bytes, format="pcm", sample_rate=SAMPLE_RATE)
                result = await detector.detect(audio_data)

                if result.confidence > 0.15:
                    bar_len = int(result.confidence * 30)
                    bar = "#" * bar_len + "-" * (30 - bar_len)
                    status_flag = " *** WAKE WORD DETECTED! ***" if result.detected else ""
                    print(f"[{time.strftime('%H:%M:%S')}] Conf: {result.confidence:.3f} |{bar}|{status_flag}")

                if result.detected:
                    detections += 1
                    # Debounce / sleep briefly to prevent immediate re-trigger on same utterance
                    await asyncio.sleep(0.5)

        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            await detector.stop()

    print("\n" + "=" * 60)
    print("Test Session Summary:")
    print(f"  Total Duration: {time.time() - start_time:.1f} s")
    print(f"  Detections:     {detections}")
    print("=" * 60)


async def run_file_test(wav_path: Path, threshold: float) -> None:
    """Run verification against a prerecorded WAV file."""
    import wave

    if not wav_path.exists():
        print(f"Error: WAV file not found at {wav_path.resolve()}")
        sys.exit(1)

    config = WakeWordConfig(
        phrase="Hey Addy",
        sensitivity=threshold,
        model_path=str(MODEL_PATH),
    )
    detector = OpenWakeWordDetector(config=config, model_path=str(MODEL_PATH))
    await detector.start()

    print_banner(MODEL_PATH, "Hey Addy", threshold)
    print(f"Feeding audio file: {wav_path.name}")

    with wave.open(str(wav_path), "rb") as wf:
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    pcm = np.frombuffer(raw, dtype=np.int16)
    detected = False
    max_conf = 0.0

    # Feed in 80ms chunks
    for i in range(0, len(pcm), CHUNK_SIZE):
        chunk = pcm[i : i + CHUNK_SIZE]
        if len(chunk) < CHUNK_SIZE:
            chunk = np.pad(chunk, (0, CHUNK_SIZE - len(chunk)))
        audio = AudioData(content=chunk.tobytes(), format="pcm", sample_rate=SAMPLE_RATE)
        res = await detector.detect(audio)
        if res.confidence > max_conf:
            max_conf = res.confidence
        if res.detected:
            detected = True
            print(f"  -> Detected at offset {i/SAMPLE_RATE:.2f}s with confidence: {res.confidence:.3f}")

    await detector.stop()
    print("-" * 60)
    print(f"Result: {'DETECTED' if detected else 'NOT DETECTED'} (Peak Confidence: {max_conf:.3f})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Real local wake-word detector test tool.")
    parser.add_argument("--real-model", action="store_true", help="Run with real local ONNX model")
    parser.add_argument("--threshold", type=float, default=0.55, help="Detection threshold")
    parser.add_argument("--duration", type=float, default=None, help="Max test duration in seconds")
    parser.add_argument("--file", type=str, default=None, help="Path to WAV file to evaluate")

    args = parser.parse_args()

    if args.file:
        asyncio.run(run_file_test(Path(args.file), args.threshold))
    elif args.real_model:
        asyncio.run(run_live_test(args.threshold, args.duration))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
