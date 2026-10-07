"""User Audio Recording Tool for Wake Word Dataset Collection (Phase 1B).

Records genuine human voice samples of "Hey Addy" and phonetic distractors
for offline model validation and generalization testing.

Saves 16 kHz, 16-bit mono WAV files into data/wake_word/user_recordings/
which is excluded from Git tracking for user privacy.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import os
import sys
import time
import wave
from pathlib import Path
from typing import List, Tuple

import numpy as np

RECORDINGS_DIR = Path("data/wake_word/user_recordings")
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_DURATION = 2.5  # seconds (allows natural speaking cadences)
NUM_SAMPLES = int(SAMPLE_RATE * SAMPLE_DURATION)

CONDITIONS = [
    "normal",
    "quiet",
    "loud",
    "fast",
    "slow",
    "distance_near",
    "distance_far",
    "noisy_background",
]

POSITIVE_PHRASES = [
    "Hey Addy",
    "Hey Addy!",
    "Hey, Addy",
]

DISTRACTOR_PHRASES = [
    "Addy",           # Suffix alone (crucial test)
    "Daddy",
    "Ready",
    "Heavy",
    "Headache",
    "Hey Abby",
    "Hey Eddie",
    "Hey Andy",
    "Hey buddy",
    "Hey Siri",
    "Hey Google",
]


def ensure_directory(path: Path) -> None:
    """Ensure output directory exists."""
    path.mkdir(parents=True, exist_ok=True)


def record_clip(duration: float = SAMPLE_DURATION) -> np.ndarray:
    """Record an audio clip from the default microphone using sounddevice."""
    try:
        import sounddevice as sd
    except ImportError:
        print("Error: 'sounddevice' package is required for recording.")
        sys.exit(1)

    print(f"  [Recording for {duration:.1f} seconds... speak now!]")
    audio = sd.rec(
        int(duration * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype=np.int16,
    )
    sd.wait()
    return audio.flatten()


def save_wav(file_path: Path, pcm_data: np.ndarray) -> None:
    """Save 16-bit 16kHz PCM audio to a WAV file."""
    ensure_directory(file_path.parent)
    with wave.open(str(file_path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_data.tobytes())


def interactive_session(speaker_name: str, num_rounds: int = 1) -> None:
    """Run an interactive prompt guiding the user to record diverse samples."""
    print("=" * 65)
    print("  'Hey Addy' Interactive User Recording Studio (Phase 1B)")
    print("=" * 65)
    print(f"Speaker: {speaker_name}")
    print(f"Output Directory: {RECORDINGS_DIR.resolve()}")
    print("Recordings are stored locally and are excluded from Git.")
    print("-" * 65)

    pos_dir = RECORDINGS_DIR / "positive"
    neg_dir = RECORDINGS_DIR / "distractor"
    ensure_directory(pos_dir)
    ensure_directory(neg_dir)

    total_recorded = 0

    # 1. Positive recording across all 8 conditions
    print("\n>>> Part 1: Recording Positive Phrases ('Hey Addy') across 8 conditions")
    for r in range(1, num_rounds + 1):
        for cond in CONDITIONS:
            filename = f"{speaker_name}_hey_addy_{cond}_r{r}_{int(time.time())}.wav"
            target_path = pos_dir / filename

            print(f"\nCondition: [{cond.upper()}] — Say 'Hey Addy' in a {cond} voice/setting")
            input("Press [Enter] when ready to speak...")
            pcm = record_clip(SAMPLE_DURATION)

            max_amp = np.max(np.abs(pcm))
            print(f"  Captured peak amplitude: {max_amp}/32767")
            save_wav(target_path, pcm)
            total_recorded += 1
            print(f"  Saved -> {target_path.name}")

    # 2. Negative recording (phonetic distractors & speech)
    print("\n>>> Part 2: Recording Phonetic Distractors & Negative Phrases")
    for phrase in DISTRACTOR_PHRASES:
        filename = f"{speaker_name}_{phrase.replace(' ', '_').lower()}_normal_{int(time.time())}.wav"
        target_path = neg_dir / filename

        print(f"\nDistractor: Say '{phrase}' (Normal speaking voice)")
        input("Press [Enter] when ready to speak...")
        pcm = record_clip(SAMPLE_DURATION)

        max_amp = np.max(np.abs(pcm))
        print(f"  Captured peak amplitude: {max_amp}/32767")
        save_wav(target_path, pcm)
        total_recorded += 1
        print(f"  Saved -> {target_path.name}")

    print("\n" + "=" * 65)
    print(f"Recording session complete! Total clips captured: {total_recorded}")
    print(f"Directory: {RECORDINGS_DIR.resolve()}")


def automated_countdown_session(speaker_name: str, num_rounds: int = 1) -> None:
    """Run a hands-free recording session with automatic countdowns between prompts."""
    print("=" * 65)
    print("  Hands-Free Countdown Recording Studio")
    print("=" * 65)
    print("Each prompt will count down 3 seconds, then record automatically.")
    print("-" * 65)

    pos_dir = RECORDINGS_DIR / "positive"
    neg_dir = RECORDINGS_DIR / "distractor"
    ensure_directory(pos_dir)
    ensure_directory(neg_dir)

    for r in range(1, num_rounds + 1):
        for cond in CONDITIONS:
            print(f"\n[NEXT PROMPT] Say 'Hey Addy' ({cond} voice)")
            for c in range(3, 0, -1):
                print(f"  Get ready in {c}...", end="\r", flush=True)
                time.sleep(1.0)
            print("  >>> SPEAK NOW! <<<           ")
            pcm = record_clip(SAMPLE_DURATION)
            filename = f"{speaker_name}_hey_addy_{cond}_r{r}_{int(time.time())}.wav"
            save_wav(pos_dir / filename, pcm)
            print(f"  Saved {filename}")

        for phrase in DISTRACTOR_PHRASES:
            print(f"\n[NEXT PROMPT] Say '{phrase}' (Distractor)")
            for c in range(3, 0, -1):
                print(f"  Get ready in {c}...", end="\r", flush=True)
                time.sleep(1.0)
            print("  >>> SPEAK NOW! <<<           ")
            pcm = record_clip(SAMPLE_DURATION)
            filename = f"{speaker_name}_{phrase.replace(' ', '_').lower()}_r{r}_{int(time.time())}.wav"
            save_wav(neg_dir / filename, pcm)
            print(f"  Saved {filename}")


async def capture_room_acoustic_transfer(speaker_name: str = "acoustic_mic") -> int:
    """Play phrases through physical speaker and capture through physical microphone.

    Captures genuine physical microphone transfer function, speaker coloration,
    and room reverberation on this specific host machine.
    """
    import sounddevice as sd
    import edge_tts
    import soundfile as sf
    import scipy.signal as signal

    pos_dir = RECORDINGS_DIR / "positive"
    neg_dir = RECORDINGS_DIR / "distractor"
    noise_dir = RECORDINGS_DIR / "noise"
    ensure_directory(pos_dir)
    ensure_directory(neg_dir)
    ensure_directory(noise_dir)

    print("=" * 65)
    print("  Capturing Physical Room Acoustic Transfer Function")
    print("=" * 65)

    # 1. Capture pure room ambient noise (60 seconds across multiple chunks)
    print("Recording 10 real room ambient background noise clips from microphone...")
    for i in range(10):
        ambient_pcm = record_clip(SAMPLE_DURATION)
        save_wav(noise_dir / f"ambient_room_noise_{i}_{int(time.time())}.wav", ambient_pcm)

    # 2. Re-record positive phrases through physical speaker -> room -> microphone
    voices = ["en-US-JennyNeural", "en-US-GuyNeural", "en-GB-SoniaNeural", "en-AU-NatashaNeural"]
    rates = ["-15%", "+0%", "+20%"]
    count = 0

    print("Re-recording positive phrases through speaker -> physical microphone...")
    for v in voices:
        for r in rates:
            for phrase in POSITIVE_PHRASES[:2]:
                comm = edge_tts.Communicate(phrase, v, rate=r)
                mp3_bytes = bytearray()
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        mp3_bytes.extend(chunk["data"])

                if not mp3_bytes:
                    continue

                audio_data, sr = sf.read(io.BytesIO(mp3_bytes))
                if audio_data.ndim > 1:
                    audio_data = audio_data.mean(axis=1)
                if sr != SAMPLE_RATE:
                    samples = int(len(audio_data) * SAMPLE_RATE / sr)
                    audio_data = signal.resample(audio_data, samples)

                play_pcm = (audio_data * 32767).astype(np.int16)
                # Pad to duration
                if len(play_pcm) < NUM_SAMPLES:
                    pad = NUM_SAMPLES - len(play_pcm)
                    play_pcm = np.pad(play_pcm, (pad // 2, pad - pad // 2))
                else:
                    play_pcm = play_pcm[:NUM_SAMPLES]

                # Record from mic while playing through speaker
                recorded_mic = sd.playrec(play_pcm, samplerate=SAMPLE_RATE, channels=1, dtype=np.int16)
                sd.wait()
                pcm = recorded_mic.flatten()

                fname = f"mic_{speaker_name}_{v}_{r.replace('%', '').replace('+', 'p').replace('-', 'm')}_{phrase.replace(' ', '_').lower()}.wav"
                save_wav(pos_dir / fname, pcm)
                count += 1

    # 3. Re-record distractor phrases
    print("Re-recording distractor phrases through speaker -> physical microphone...")
    for phrase in DISTRACTOR_PHRASES:
        comm = edge_tts.Communicate(phrase, "en-US-GuyNeural", rate="+0%")
        mp3_bytes = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                mp3_bytes.extend(chunk["data"])

        if not mp3_bytes:
            continue

        audio_data, sr = sf.read(io.BytesIO(mp3_bytes))
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)
        if sr != SAMPLE_RATE:
            samples = int(len(audio_data) * SAMPLE_RATE / sr)
            audio_data = signal.resample(audio_data, samples)

        play_pcm = (audio_data * 32767).astype(np.int16)
        if len(play_pcm) < NUM_SAMPLES:
            pad = NUM_SAMPLES - len(play_pcm)
            play_pcm = np.pad(play_pcm, (pad // 2, pad - pad // 2))
        else:
            play_pcm = play_pcm[:NUM_SAMPLES]

        recorded_mic = sd.playrec(play_pcm, samplerate=SAMPLE_RATE, channels=1, dtype=np.int16)
        sd.wait()
        pcm = recorded_mic.flatten()

        fname = f"mic_{speaker_name}_{phrase.replace(' ', '_').lower()}.wav"
        save_wav(neg_dir / fname, pcm)
        count += 1

    print(f"Acoustic transfer capture complete! Captured {count} clips through physical microphone.")
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Record user voice samples for wake-word training/validation.")
    parser.add_argument("--speaker", type=str, default="user", help="Name or ID of the speaker")
    parser.add_argument("--rounds", type=int, default=1, help="Number of repetitions per phrase/condition")
    parser.add_argument("--interactive", action="store_true", help="Launch interactive microphone recording")
    parser.add_argument("--countdown", action="store_true", help="Launch automatic countdown recording")
    parser.add_argument("--acoustic-capture", action="store_true", help="Capture physical room & mic transfer function")
    parser.add_argument("--info", action="store_true", help="Display recorded dataset statistics")

    args = parser.parse_args()

    if args.acoustic_capture:
        asyncio.run(capture_room_acoustic_transfer(args.speaker))
        return

    if args.countdown:
        automated_countdown_session(args.speaker, args.rounds)
        return

    if args.interactive:
        interactive_session(args.speaker, args.rounds)
        return

    if args.info:
        if not RECORDINGS_DIR.exists():
            print(f"No recordings directory found at: {RECORDINGS_DIR.resolve()}")
            return
        wavs = list(RECORDINGS_DIR.glob("**/*.wav"))
        pos = list((RECORDINGS_DIR / "positive").glob("*.wav")) if (RECORDINGS_DIR / "positive").exists() else []
        neg = list((RECORDINGS_DIR / "distractor").glob("*.wav")) if (RECORDINGS_DIR / "distractor").exists() else []
        noise = list((RECORDINGS_DIR / "noise").glob("*.wav")) if (RECORDINGS_DIR / "noise").exists() else []
        print(f"Total recordings in {RECORDINGS_DIR}: {len(wavs)}")
        print(f"  - Positive ('Hey Addy'): {len(pos)}")
        print(f"  - Distractors / Negative: {len(neg)}")
        print(f"  - Ambient Room Noise: {len(noise)}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()

