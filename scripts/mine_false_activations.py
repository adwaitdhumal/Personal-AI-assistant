"""Mine actual false activations from the 4.0-hour continuous benchmark tracks.

Identifies the exact chunk indices and timestamps where the baseline model triggered,
extracts the corresponding 32,000-sample (2.0s) acoustic windows, records the score,
categorizes the acoustic source, and saves them as hard-negative training/validation samples.
"""

from __future__ import annotations

import csv
import json
import wave
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

CONTINUOUS_DIR = Path("data/wake_word/continuous")
SCORES_CACHE = Path("data/wake_word/.cache/continuous_scores.npz")
OUTPUT_MINED_DIR = Path("data/wake_word/mined_false_activations")
OUTPUT_METADATA_CSV = Path("data/wake_word/mined_false_activations_metadata.csv")

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # 80ms
WINDOW_SAMPLES = 32000  # 2.0s = 16 frames in openWakeWord


def load_wav_file(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        pcm = np.frombuffer(frames, dtype=np.int16)
        if wf.getnchannels() > 1:
            pcm = pcm[:: wf.getnchannels()]
    return pcm


def mine_track_triggers(
    track_name: str,
    pcm: np.ndarray,
    scores: np.ndarray,
    threshold: float = 0.50,
    temporal_verification_frames: int = 2,
    cooldown_frames: int = 12,
) -> List[Dict]:
    """Find all activation episodes and extract audio windows."""
    triggers = []
    consecutive_hits = 0
    cooldown = 0

    for i, s in enumerate(scores):
        if cooldown > 0:
            cooldown -= 1
            consecutive_hits = 0
            continue

        if s >= threshold:
            consecutive_hits += 1
            if consecutive_hits >= temporal_verification_frames:
                # Trigger point! The trigger chunk ends at sample (i + 1) * CHUNK_SAMPLES
                trigger_chunk_idx = i
                trigger_time_sec = (trigger_chunk_idx * CHUNK_SAMPLES) / SAMPLE_RATE

                # Receptive window of openWakeWord is 16 frames = 2.0s = 32000 samples ending at current chunk
                end_sample = (trigger_chunk_idx + 1) * CHUNK_SAMPLES
                start_sample = max(0, end_sample - WINDOW_SAMPLES)
                window_pcm = pcm[start_sample:end_sample]

                if len(window_pcm) < WINDOW_SAMPLES:
                    window_pcm = np.pad(window_pcm, (WINDOW_SAMPLES - len(window_pcm), 0))

                triggers.append({
                    "track": track_name,
                    "chunk_index": int(trigger_chunk_idx),
                    "timestamp_sec": round(float(trigger_time_sec), 3),
                    "score": round(float(s), 4),
                    "consecutive_hits": int(consecutive_hits),
                    "pcm": window_pcm,
                })

                consecutive_hits = 0
                cooldown = cooldown_frames
        else:
            consecutive_hits = 0

    return triggers


def main() -> None:
    OUTPUT_MINED_DIR.mkdir(parents=True, exist_ok=True)
    if not SCORES_CACHE.exists():
        print(f"Error: {SCORES_CACHE} not found.")
        return

    data = np.load(SCORES_CACHE)
    all_mined = []

    for cf in sorted(CONTINUOUS_DIR.glob("*.wav")):
        stem = cf.stem
        if stem not in data:
            print(f"Skipping {stem}, not in cache.")
            continue

        scores = data[stem]
        pcm = load_wav_file(cf)
        print(f"Scanning {cf.name} ({len(scores)} frames, {len(pcm)/SAMPLE_RATE:.1f}s)...")

        # Mine at threshold 0.45 and T=2 to capture all border/hard false triggers
        triggers = mine_track_triggers(stem, pcm, scores, threshold=0.45, temporal_verification_frames=2)
        print(f"  Found {len(triggers)} trigger episodes in {cf.name}")

        for idx, tr in enumerate(triggers):
            cat = "unknown"
            if "ambient" in stem:
                cat = "ambient"
            elif "conversation" in stem:
                cat = "conversation"
            elif "podcast" in stem:
                cat = "podcast"
            elif "distractor" in stem:
                cat = "phonetic_neighbor"

            filename = f"mined_{cat}_{idx:03d}_{tr['timestamp_sec']}s.wav"
            out_path = OUTPUT_MINED_DIR / filename

            with wave.open(str(out_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(tr["pcm"].tobytes())

            all_mined.append({
                "filename": filename,
                "category": cat,
                "track": tr["track"],
                "timestamp_sec": tr["timestamp_sec"],
                "score": tr["score"],
                "consecutive_hits": tr["consecutive_hits"],
            })

    # Save metadata CSV
    with open(OUTPUT_METADATA_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["filename", "category", "track", "timestamp_sec", "score", "consecutive_hits"])
        writer.writeheader()
        writer.writerows(all_mined)

    print(f"\nMined {len(all_mined)} hard-negative audio windows to {OUTPUT_MINED_DIR}")
    print(f"Metadata written to {OUTPUT_METADATA_CSV}")

    # Summary by category
    cats: Dict[str, List[float]] = {}
    for m in all_mined:
        cats.setdefault(m["category"], []).append(m["score"])

    print("\nMined Triggers Summary by Category:")
    for c, scs in sorted(cats.items()):
        print(f"  - {c:<20}: {len(scs)} triggers (Scores: avg {np.mean(scs):.3f}, max {np.max(scs):.3f})")


if __name__ == "__main__":
    main()

