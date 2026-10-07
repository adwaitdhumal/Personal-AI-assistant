"""Synthesize Phase 1C.3 Hard-Negative Dataset and Development Continuous Track.

Target:
1. Podcast/monologue presentations with broadcast cadence.
2. High-density phonetic distractors across diverse accents and speech rates.
3. Realistic non-speech ambient room transients (keyboard clicks, mouse clicks, HVAC hums).
4. Continuous multi-speaker development track for fast checkpoint FA/hr validation.

Strictly preserves holdout isolation: Uses ONLY novel development voices, never touching
continuous_unseen/ or any holdout speakers.
"""

from __future__ import annotations

import asyncio
import io
import math
import os
import random
import sys
import time
import wave
from pathlib import Path
from typing import List, Tuple

import numpy as np
import scipy.signal as signal
import soundfile as sf

try:
    import edge_tts
except ImportError:
    print("Error: edge-tts is required.", flush=True)
    sys.exit(1)

try:
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required.", flush=True)
    sys.exit(1)

OUTPUT_DIR = Path("data/wake_word/hard_negatives_phase1c3")
CACHE_DIR = Path("data/wake_word/.cache")
DEV_TRACK_PATH = Path("data/wake_word/continuous_dev_phase1c3.wav")

SAMPLE_RATE = 16000
WINDOW_SAMPLES = 32000  # 2.0s window for openWakeWord clip embedding

DEV_VOICES = [
    "en-GB-ThomasNeural",
    "en-GB-LibbyNeural",
    "en-US-BrianNeural",
    "en-US-MichelleNeural",
    "en-US-EricNeural",
    "en-US-AnaNeural",
    "en-IN-PrabhatNeural",
    "en-IN-NeerjaNeural",
    "en-NG-AbeoNeural",
    "en-NG-EzinneNeural",
    "en-SG-WayneNeural",
    "en-PH-RosaNeural",
    "en-HK-SamNeural",
    "en-HK-YanNeural",
    "en-KE-ChilembaNeural",
    "en-KE-AsiliaNeural",
]

MONOLOGUE_TEXTS = [
    "Welcome back to our continuing exploration of computer systems architecture and compiler design.",
    "Now let's examine the foundational principles that govern modern high performance computing.",
    "In this segment we will cover memory coherence protocols and cache invalidation strategies.",
    "Here is what we discovered during our benchmark analysis of distributed query engines.",
    "As we know from recent research, low latency audio processing demands strict real time guarantees.",
    "When looking at the big picture, software engineering is all about managing system complexity.",
    "The fundamental question here is how we balance throughput against tail latency in production.",
    "It is important to emphasize that hardware accelerators behave quite differently under load.",
    "To begin our discussion, let us trace the path of an audio buffer from the microphone driver.",
    "Today we have a special presentation on the evolution of operating system kernels over thirty years.",
    "Notice how the frequency response of the acoustic filter attenuates high order harmonics.",
    "Let us turn our attention to the latest advancements in digital signal processing techniques.",
    "Throughout this lecture we will demonstrate why deterministic memory allocation is crucial.",
    "Let me explain how convolutional feature maps capture spectrotemporal patterns in raw audio.",
    "Our guest today brings twenty years of engineering leadership in safety critical systems.",
    "Before we conclude this episode, let us review the main takeaways from the experimental data.",
    "As many listeners have pointed out, acoustic reverberation introduces significant phase distortion.",
    "In the following section we analyze why neural networks sometimes produce confident false positives.",
    "Good morning everyone and welcome to our weekly deep dive into distributed systems engineering.",
    "Let us carefully examine how modern neural voice activity detectors handle non-speech acoustic events.",
]

PHONETIC_PHRASES = [
    # Critical near-matches
    "Hey Abby",
    "Hey Andy",
    "Hey Eddie",
    "Heavy",
    "Addy",
    "Headache",
    "Hey Patty",
    "Hey Daddy",
    "Hey Buddy",
    "Hey Matty",
    "Betty",
    "Danny",
    "Freddy",
    "Maddie",
    "Teddy",
    # Extended sentence carriers
    "Hey Abby can you take notes during this engineering review",
    "I believe hey andy was asking about the memory footprint earlier",
    "Hey eddie called to check if the deployment completed successfully",
    "Be careful when lifting that server chassis because it is very heavy",
    "Please addy these items to the procurement request for next quarter",
    "I have had a mild headache all afternoon from staring at telemetry dashboards",
    "Hey patty said she will finish reviewing the pull request by five",
    "Hey daddy look at the robot simulation running on the workstation",
    "Hey buddy do you know where the spare network patch cables are stored",
    "Hey matty let us coordinate the integration tests before merge",
    "Danny and freddy confirmed that the database backup finished cleanly",
    "Betty told maddie that the new release candidate passed all regression suites",
    "Teddy mentioned that the acoustic model needs another validation round",
    "Hey add some salt and pepper to the soup before tasting it",
    "Hey add a new task to our sprint backlog for wake word tuning",
    "We need to add a few more test cases for far field reverberation",
    "Hey abby told me that the system latency was under twenty milliseconds",
    "Hey andy please confirm if the microphone gain is set to nominal level",
    "Hey eddie we should benchmark the audio pipeline under heavy CPU load",
    "Heavy network traffic caused a temporary spike in streaming latency",
]


async def fetch_tts(text: str, voice: str, rate: str = "+0%") -> np.ndarray | None:
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate)
        raw_mp3 = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                raw_mp3.extend(chunk["data"])
        if not raw_mp3:
            return None
        audio_data, sr = sf.read(io.BytesIO(raw_mp3))
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)
        if sr != SAMPLE_RATE:
            samples = int(len(audio_data) * SAMPLE_RATE / sr)
            audio_data = signal.resample(audio_data, samples)
        return (audio_data * 32767).astype(np.int16)
    except Exception:
        return None


def position_in_window(pcm: np.ndarray, offset_samples: int = 0) -> np.ndarray:
    total = WINDOW_SAMPLES
    p_len = len(pcm)
    if p_len >= total:
        return pcm[-total:]
    end_pos = max(p_len, total - offset_samples)
    start_pos = max(0, end_pos - p_len)
    window = np.random.normal(0, 70, total).astype(np.int16)
    window[start_pos : start_pos + p_len] = pcm[: total - start_pos]
    return window


def add_noise(audio: np.ndarray, snr_db: float) -> np.ndarray:
    if snr_db >= 50.0:
        return audio.copy()
    audio_f = audio.astype(np.float32)
    sig_power = np.mean(audio_f**2)
    if sig_power <= 1e-4:
        return audio.copy()
    target_noise_power = sig_power / (10 ** (snr_db / 10))
    noise = np.random.normal(0, 1, len(audio))
    noise = noise * np.sqrt(target_noise_power / (np.mean(noise**2) + 1e-8))
    noisy = np.clip(audio_f + noise, -32768, 32767).astype(np.int16)
    return noisy


def generate_ambient_transient_window() -> np.ndarray:
    """Simulate mechanical typing, mouse clicks, and room hum within a 2.0s window."""
    total = WINDOW_SAMPLES
    # 1. Base room hum (bandpass filtered noise, 50-180 Hz)
    white = np.random.normal(0, 80, total)
    sos = signal.butter(2, [50, 180], btype="bandpass", fs=SAMPLE_RATE, output="sos")
    hum = signal.sosfilt(sos, white) * 3.0

    # 2. Add Poisson mechanical click bursts
    n_clicks = random.randint(1, 6)
    click_signal = np.zeros(total, dtype=np.float32)
    for _ in range(n_clicks):
        pos = random.randint(1000, total - 2000)
        dur = random.randint(80, 320)  # 5-20 ms click
        t = np.linspace(0, dur / SAMPLE_RATE, dur)
        freq = random.uniform(1500, 5000)
        decay = np.exp(-t * random.uniform(200, 600))
        click = np.sin(2 * np.pi * freq * t) * decay * random.uniform(4000, 16000)
        click_signal[pos : pos + dur] += click

    # 3. Add occasional low desk thud
    if random.random() < 0.4:
        pos = random.randint(2000, total - 4000)
        dur = random.randint(800, 2400)
        t = np.linspace(0, dur / SAMPLE_RATE, dur)
        freq = random.uniform(60, 150)
        decay = np.exp(-t * 25)
        thud = np.sin(2 * np.pi * freq * t) * decay * random.uniform(5000, 14000)
        click_signal[pos : pos + dur] += thud

    combined = hum + click_signal
    return np.clip(combined, -32768, 32767).astype(np.int16)


async def main():
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 75)
    print("  BUILDING PHASE 1C.3 DEVELOPMENT HARD-NEGATIVE DATASET")
    print("=" * 75)
    print(f"Novel Development Voices: {len(DEV_VOICES)} voices")
    print(f"Output directory: {OUTPUT_DIR}")

    sem = asyncio.Semaphore(12)

    async def fetch_task(text: str, voice: str, rate: str):
        async with sem:
            return await fetch_tts(text, voice, rate)

    # 1. Synthesize Monologue Speech Clips
    print("\n[1/4] Synthesizing broadcast monologue presentations...", flush=True)
    mono_tasks = []
    for txt in MONOLOGUE_TEXTS:
        for v in DEV_VOICES[:8]:
            for r in ["-10%", "+0%", "+15%"]:
                mono_tasks.append((txt, v, r))

    mono_results = await asyncio.gather(*(fetch_task(t, v, r) for t, v, r in mono_tasks))
    mono_clips = [pcm for pcm in mono_results if pcm is not None and len(pcm) > 16000]
    print(f"Generated {len(mono_clips)} monologue speech segments.", flush=True)

    # 2. Synthesize High-Density Phonetic Distractors
    print("\n[2/4] Synthesizing multi-accent phonetic distractors...", flush=True)
    phon_tasks = []
    for txt in PHONETIC_PHRASES:
        for v in DEV_VOICES:
            for r in ["-10%", "+0%", "+15%", "+25%"]:
                phon_tasks.append((txt, v, r))

    phon_results = await asyncio.gather(*(fetch_task(t, v, r) for t, v, r in phon_tasks))
    phon_clips = [pcm for pcm in phon_results if pcm is not None and len(pcm) > 3000]
    print(f"Generated {len(phon_clips)} phonetic distractor segments.", flush=True)

    # 3. Create Augmented Windows
    print("\n[3/4] Augmenting windows and generating non-speech room transients...", flush=True)
    all_windows = []

    # Windowing monologues (slice into 2.0s windows with stride 1.0s)
    for pcm in mono_clips:
        stride = 16000
        for start in range(0, len(pcm) - WINDOW_SAMPLES, stride):
            win = pcm[start : start + WINDOW_SAMPLES]
            all_windows.append(win)
            # Add mild compression / gain variant
            scaled = np.clip(win.astype(np.float32) * 1.3, -32768, 32767).astype(np.int16)
            all_windows.append(add_noise(scaled, 28.0))

    # Windowing phonetic distractors (position with varied alignments and gains)
    for pcm in phon_clips:
        for off in [0, 1600, 3200]:
            w = position_in_window(pcm, off)
            all_windows.append(w)
            # Volume variation
            w_loud = np.clip(w.astype(np.float32) * 1.25, -32768, 32767).astype(np.int16)
            all_windows.append(add_noise(w_loud, 25.0))

    # Generate non-speech room transients (keyboard bursts, clicks, hums)
    n_transients = 1500
    for _ in range(n_transients):
        all_windows.append(generate_ambient_transient_window())

    print(f"Total synthetic negative windows assembled: {len(all_windows)}", flush=True)

    # 4. Extract openWakeWord Features
    print("\n[4/4] Extracting openWakeWord 16x96 feature embeddings in batches...", flush=True)
    af = AudioFeatures(inference_framework="onnx")
    batch_size = 512
    feature_batches = []
    
    for i in range(0, len(all_windows), batch_size):
        batch = np.stack(all_windows[i : i + batch_size], axis=0)
        feats = af.embed_clips(batch)
        feature_batches.append(feats)
        if (i // batch_size) % 5 == 0:
            print(f"  Processed {min(i + batch_size, len(all_windows))}/{len(all_windows)} windows...", flush=True)

    all_feats = np.concatenate(feature_batches, axis=0)
    print(f"Feature matrix complete: {all_feats.shape} float32", flush=True)

    # Save to cache
    out_cache = CACHE_DIR / "features_phase1c3_dev.npz"
    np.savez_compressed(out_cache, features=all_feats)
    print(f"Saved Phase 1C.3 development hard-negative features to {out_cache} ({out_cache.stat().st_size / (1024*1024):.1f} MB)", flush=True)

    # 5. Build Continuous Development Track for Fast Checkpoint Validation
    print("\nBuilding 20-minute continuous development validation track...", flush=True)
    dev_audio_blocks = []
    # Concatenate monologue segments, distractors, and ambient periods
    for _ in range(15):
        # Monologue block
        if mono_clips:
            dev_audio_blocks.append(random.choice(mono_clips))
        # Ambient silence / room hum
        hum_samples = np.random.normal(0, 100, int(SAMPLE_RATE * random.uniform(3.0, 8.0))).astype(np.int16)
        dev_audio_blocks.append(hum_samples)
        # Distractor phrase
        if phon_clips:
            dev_audio_blocks.append(random.choice(phon_clips))
        # Transient burst
        dev_audio_blocks.append(generate_ambient_transient_window())

    dev_pcm = np.concatenate(dev_audio_blocks)
    target_samples = 20 * 60 * SAMPLE_RATE  # 20 minutes
    if len(dev_pcm) < target_samples:
        repeats = math.ceil(target_samples / len(dev_pcm))
        dev_pcm = np.tile(dev_pcm, repeats)[:target_samples]
    else:
        dev_pcm = dev_pcm[:target_samples]

    with wave.open(str(DEV_TRACK_PATH), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(dev_pcm.tobytes())

    print(f"Created development validation track: {DEV_TRACK_PATH} ({len(dev_pcm)/SAMPLE_RATE/60.0:.1f} min)", flush=True)
    print(f"\nPhase 1C.3 dataset build finished in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())

