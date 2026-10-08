"""Synthesize focused sub-phonetic contrastive hard negatives (Phase 1C.4).

Focuses specifically on resolving the high-confusion stop-consonant and vowel contrasts:
- "Hey Abby" (bilabial stop /b/ vs alveolar stop /d/)
- "Hey Andy" (alveolar nasal /n/ + stop /d/ vs intervocalic /d/)
- "Hey Eddie" (mid-front vowel /ɛ/ vs open-mid /æ/)
- "Heavy", "Addy", "Headache", "Hey Daddy", "Hey Matty", "Hey Patty", "Hey Buddy"

Strictly uses development voices only. Preserves holdout isolation.
"""

from __future__ import annotations

import asyncio
import io
import os
import random
import sys
import time
from pathlib import Path
from typing import List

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

OUTPUT_DIR = Path("data/wake_word/hard_negatives_phase1c4")
CACHE_DIR = Path("data/wake_word/.cache")

SAMPLE_RATE = 16000
WINDOW_SAMPLES = 32000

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

SUBPHONETIC_PHRASES = [
    # Hey Abby variants
    "Hey Abby",
    "Hey Abby can you hear me clearly",
    "Hey Abby what time is the meeting",
    "Hey Abby did you check the spreadsheet",
    "Hey Abby let us go over the design doc",
    "Hey Abby please turn down the volume",
    "Hey Abby do you have the latest build",
    "Hey Abby thanks for the quick update",
    # Hey Andy variants
    "Hey Andy",
    "Hey Andy are you ready for the presentation",
    "Hey Andy can you review my pull request",
    "Hey Andy what is the status of the release",
    "Hey Andy let us check the benchmark results",
    "Hey Andy did you deploy the new service",
    "Hey Andy where are the test logs stored",
    "Hey Andy please mute your microphone",
    # Hey Eddie variants
    "Hey Eddie",
    "Hey Eddie take a look at this commit",
    "Hey Eddie can you verify the server health",
    "Hey Eddie what time are we sync up today",
    "Hey Eddie is the database migration done",
    "Hey Eddie let us discuss the architecture",
    # Other near-matches
    "Heavy",
    "This server chassis is extremely heavy",
    "Heavy traffic is slowing down our network",
    "Addy",
    "Addy is working on the audio pipeline",
    "Please addy another line item to the budget",
    "Headache",
    "I have a slight headache from the bright monitors",
    "Hey Daddy",
    "Hey Daddy can you read me a bedtime story",
    "Hey Matty",
    "Hey Matty let us sync before the sprint planning",
    "Hey Patty",
    "Hey Patty please send over the meeting summary",
    "Hey Buddy",
    "Hey Buddy do you know where the cables are",
    "Betty and Danny are running the unit tests",
    "Freddy told Maddie that Teddy arrived safely",
    "Are you ready for the deployment gate review",
    "Hey Adam did you check the git status",
    "Hey Alan can you run the regression suite",
    "Hey Allie let us verify the audio thresholds",
    "Hey Annie please update the ticket priority",
    "Hey Anthony did you finish the integration test",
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


async def main():
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 75)
    print("  BUILDING PHASE 1C.4 SUB-PHONETIC CONTRASTIVE DATASET")
    print("=" * 75)

    sem = asyncio.Semaphore(12)

    async def fetch_task(text: str, voice: str, rate: str):
        async with sem:
            return await fetch_tts(text, voice, rate)

    tasks = []
    # Generate sub-phonetic phrases across all 16 development voices and 4 rates
    for txt in SUBPHONETIC_PHRASES:
        for v in DEV_VOICES:
            for r in ["-10%", "+0%", "+10%", "+20%"]:
                tasks.append(fetch_task(txt, v, r))

    print(f"Synthesizing {len(tasks)} focused sub-phonetic contrastive utterances...", flush=True)
    results = await asyncio.gather(*tasks)
    valid_clips = [pcm for pcm in results if pcm is not None and len(pcm) > 2000]
    print(f"Generated {len(valid_clips)} valid phonetic contrastive clips.", flush=True)

    # Augment with multiple offsets and gains
    all_windows = []
    offsets = [0, 800, 1600, 2400, 3200]
    gains = [0.8, 1.0, 1.25]
    for pcm in valid_clips:
        for off in offsets:
            w = position_in_window(pcm, off)
            for g in gains:
                scaled = np.clip(w.astype(np.float32) * g, -32768, 32767).astype(np.int16)
                all_windows.append(add_noise(scaled, 28.0))

    print(f"Total contrastive negative windows assembled: {len(all_windows)}", flush=True)

    # Extract openWakeWord 16x96 feature embeddings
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
    print(f"Contrastive feature matrix complete: {all_feats.shape} float32", flush=True)

    out_cache = CACHE_DIR / "features_phase1c4_contrastive.npz"
    np.savez_compressed(out_cache, features=all_feats)
    print(f"Saved Phase 1C.4 contrastive features to {out_cache} ({out_cache.stat().st_size / (1024*1024):.1f} MB)", flush=True)
    print(f"Build complete in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())

