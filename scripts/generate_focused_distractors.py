"""Generate an extended corpus of focused phonetic distractors for Phase 1C.1 testing.

Generates clips across 8 distinct speakers and 3 cadence rates for:
- "Hey Teddy"
- "Hey Freddy"
- "Hey Danny"
- "Hey Matty"
- "Hey Patty"
- "Hey Betty"
- "Maddie"
- "Betty"
- "Daddy" (alone)
- "Teddy" (alone)
- "Freddy" (alone)
"""

from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

import numpy as np
import scipy.signal as signal
import soundfile as sf

try:
    import edge_tts
except ImportError:
    print("Error: edge-tts is required.")
    sys.exit(1)

OUTPUT_DIR = Path("data/wake_word/focused_distractors")
SAMPLE_RATE = 16000

TEST_SPEAKERS = [
    "en-US-JennyNeural",
    "en-US-GuyNeural",
    "en-US-AriaNeural",
    "en-US-DavisNeural",
    "en-GB-SoniaNeural",
    "en-GB-RyanNeural",
    "en-AU-NatashaNeural",
    "en-CA-LiamNeural",
]

PHRASES = [
    "Hey Teddy",
    "Hey Freddy",
    "Hey Danny",
    "Hey Matty",
    "Hey Patty",
    "Hey Betty",
    "Maddie",
    "Betty",
    "Teddy",
    "Freddy",
    "Danny",
    "Daddy",
]

RATES = ["-10%", "+0%", "+15%"]


async def synthesize_clip(phrase: str, speaker: str, rate: str, sem: asyncio.Semaphore) -> None:
    safe_name = f"{phrase.lower().replace(' ', '_')}_{speaker}_{rate.replace('%', '').replace('+', 'p').replace('-', 'm')}.wav"
    out_file = OUTPUT_DIR / safe_name
    if out_file.exists():
        return

    async with sem:
        try:
            c = edge_tts.Communicate(phrase, speaker, rate=rate)
            raw = bytearray()
            async for chunk in c.stream():
                if chunk["type"] == "audio":
                    raw.extend(chunk["data"])
            if not raw:
                return
            data, sr = sf.read(io.BytesIO(raw))
            if data.ndim > 1:
                data = data.mean(axis=1)
            if sr != SAMPLE_RATE:
                samples = int(len(data) * SAMPLE_RATE / sr)
                data = signal.resample(data, samples)
            pcm = (data * 32767).astype(np.int16)
            with wave.open(str(out_file), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(pcm.tobytes())
        except Exception as e:
            print(f"Error synthesizing {phrase} ({speaker}): {e}")


async def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(10)
    tasks = []
    for p in PHRASES:
        for s in TEST_SPEAKERS:
            for r in RATES:
                tasks.append(synthesize_clip(p, s, r, sem))

    print(f"Synthesizing {len(tasks)} focused phonetic distractor clips...")
    await asyncio.gather(*tasks)
    created = list(OUTPUT_DIR.glob("*.wav"))
    print(f"Successfully created {len(created)} clips in {OUTPUT_DIR}.")


if __name__ == "__main__":
    import wave
    asyncio.run(main())

