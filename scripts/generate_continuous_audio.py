"""Generate long-duration continuous audio benchmarks for unattended wake-word QA.

Phase 1C.1 Extended Validation:
Generates 4 distinct continuous audio tracks of 60.0 minutes each (4.0 hours total):
1. continuous_ambient_noise.wav (60 min): Real & synthetic room tone, AC hum, keyboard, silence.
2. continuous_conversation.wav (60 min): Natural multi-turn dialogue across tech, everyday topics.
3. continuous_podcast_media.wav (60 min): Monologue discussions, lectures, broadcast news narration.
4. continuous_phonetic_distractors.wav (60 min): Conversational speech densely populated with
   phonetic neighbor words ("Addy", "Headache", "Heavy", "Hey Abby", "Hey Eddie", "Hey Andy",
   "Hey Buddy", "Hey Daddy", "Hey Teddy", "Hey Freddy", "Hey Danny", "Ready", "Betty", "Maddie").

Total duration: 4.0 hours of continuous audio (180,000 80ms chunks).
"""

from __future__ import annotations

import asyncio
import io
import random
import sys
import time
import wave
from pathlib import Path
from typing import List

import numpy as np
import scipy.signal as signal
import soundfile as sf

try:
    import edge_tts
except ImportError:
    print("Error: edge-tts is required.")
    sys.exit(1)

OUTPUT_DIR = Path("data/wake_word/continuous")
SAMPLE_RATE = 16000

SPEAKERS = [
    "en-US-GuyNeural",
    "en-US-JennyNeural",
    "en-US-AriaNeural",
    "en-US-DavisNeural",
    "en-US-AmberNeural",
    "en-US-AndrewNeural",
    "en-GB-SoniaNeural",
    "en-GB-RyanNeural",
    "en-AU-NatashaNeural",
    "en-CA-LiamNeural",
]

CONVERSATION_SENTENCES = [
    "Hey there, did you get a chance to review the pull request submitted this morning?",
    "Yes, I looked over the changes and left a couple of inline comments on the database queries.",
    "The query performance seems much better with the composite index added yesterday.",
    "I agree, we should probably run the load test against the staging cluster before merging.",
    "What time is our sync scheduled for this afternoon?",
    "It is set for two thirty PM right after the product demo.",
    "Perfect, I will prepare the presentation slides and update the release checklist.",
    "Make sure to mention the latency improvements on the search endpoint as well.",
    "Will do. Are we still planning to migrate the remaining microservices next week?",
    "That is the plan, provided the security review completes without any blocking items.",
    "I talked to the security lead, and they only requested minor updates to the token expiration policy.",
    "That should be easy to address in a small follow-up commit.",
    "Have you tested the application on Windows eleven yet?",
    "Yes, everything runs smoothly, including the background tray icon and notifications.",
    "Great, let's keep an eye on memory usage over longer sessions.",
    "Sounds good, I will set up automated monitoring to track RSS across twenty-four hours.",
    "Let's grab some coffee before the standup meeting begins.",
    "Sure thing, let's meet in the kitchen in five minutes.",
    "Did you configure the automated database backup job to run every midnight?",
    "Yes, snapshots are encrypted and replicated across secondary storage regions.",
    "The network latency between our services dropped significantly after the update.",
    "That confirms the routing changes had the positive impact we anticipated.",
]

PODCAST_SENTENCES = [
    "Welcome to today's episode of Deep Dive into Technology and Modern Systems Architecture.",
    "In this session, we explore the evolution of edge computing and on-device machine learning models.",
    "For decades, centralized cloud architectures dominated enterprise software deployment.",
    "However, modern hardware accelerators, neural engines, and efficient quantized representations have enabled unprecedented capabilities directly on local personal computers.",
    "When computing happens locally, latency drops from hundreds of milliseconds to mere microseconds.",
    "Furthermore, privacy is inherently preserved because sensitive biometric signals, voice data, and user documents never leave the local machine.",
    "Consider the difference between streaming continuous microphone audio over the internet versus executing lightweight inference locally.",
    "Local neural architectures require thoughtful design, bounded resource envelopes, and disciplined verification against false triggers.",
    "In the second part of our discussion, we will examine the mathematics behind mel-spectrogram feature extractors and temporal convolutional networks.",
    "Stay tuned as we break down the operational challenges and trade-offs of always-listening desktop assistants.",
    "Continuous speech processing in the background presents unique engineering trade-offs between responsiveness and power consumption.",
    "Acoustic noise suppression algorithms must operate with minimal memory footprint while handling variable signal-to-noise ratios.",
]

DISTRACTOR_SENTENCES = [
    "I woke up this morning with a terrible headache that won't seem to go away.",
    "Did you take any medicine for that headache before coming to the office?",
    "I took some aspirin, but the heavy rain outside is making everything gloomy.",
    "There was really heavy traffic on the highway this morning near the bridge.",
    "Hey Abby, can you pass me the documentation folder from the shelf?",
    "Abby said she would be back in ten minutes after finishing her call with Eddie.",
    "Hey Eddie, did you see the new schedule posted by management?",
    "Eddie and Andy were both working on the front-end layout yesterday evening.",
    "Hey Andy, what do you think about the revised navigation menu design?",
    "Andy thought it looked great, but suggested we check with Buddy first.",
    "Hey Buddy, are you ready to deploy the latest build to the testing lab?",
    "My buddy said he will be ready as soon as the unit tests finish running.",
    "Make sure the teddy bear on the sofa doesn't fall off while moving the boxes.",
    "Betty bought some fresh butter and baked cookies for the team celebration.",
    "Hey Betty, thanks so much for bringing those delicious snacks today.",
    "Addy was mentioned in the historical novel we were discussing last Friday.",
    "Addy wrote a wonderful letter about her travels across southern Europe.",
    "Hey Daddy, can we go to the park later if the weather clears up?",
    "Daddy promised we would visit the science museum over the weekend.",
    "Maddie is calling from the lobby to ask for visitor access badges.",
    "Hey Maddie, I will come downstairs right now to open the front doors.",
    "Hey Teddy, are you ready to present the roadmap to the stakeholders?",
    "Teddy said he will be ready in fifteen minutes.",
    "Hey Freddy, can you check if the server is responding on port eight thousand?",
    "Freddy is debugging the network connection in the server room.",
    "Hey Danny, do you know where the extra power adapters are kept?",
    "Danny left the power cables in the drawer next to the printer.",
    "Hey Matty, have you completed the audio benchmark script?",
    "Matty and Patty are reviewing the test results together.",
    "He has a really heavy backpack filled with heavy textbooks.",
    "A terrible headache forced him to take a break from the monitor.",
    "Are you ready, or should we wait for everybody else?",
    "Everybody is ready to leave for the conference.",
    "Addy is a nickname that was popular several decades ago.",
    "Hey Annie, can you hear me through this microphone clearly?",
    "Hey Ellie, what time is the client presentation scheduled for?",
    "Hey Sammy, did you review the continuous integration logs?",
]


async def synthesize_sentence(text: str, voice: str, rate: str = "+0%") -> np.ndarray | None:
    try:
        c = edge_tts.Communicate(text, voice, rate=rate)
        raw = bytearray()
        async for chunk in c.stream():
            if chunk["type"] == "audio":
                raw.extend(chunk["data"])
        if not raw:
            return None
        data, sr = sf.read(io.BytesIO(raw))
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != SAMPLE_RATE:
            samples = int(len(data) * SAMPLE_RATE / sr)
            data = signal.resample(data, samples)
        return (data * 32767).astype(np.int16)
    except Exception:
        return None


async def build_continuous_track(
    name: str,
    sentences: List[str],
    target_duration_minutes: float = 60.0,
    concurrency: int = 8,
) -> Path:
    target_samples = int(target_duration_minutes * 60.0 * SAMPLE_RATE)
    out_file = OUTPUT_DIR / f"{name}.wav"
    if out_file.exists():
        with wave.open(str(out_file), "rb") as wf:
            dur_min = (wf.getnframes() / SAMPLE_RATE) / 60.0
            if dur_min >= target_duration_minutes * 0.95:
                print(f"Track {out_file.name} already exists ({dur_min:.1f} min). Reusing.")
                return out_file

    print(f"\nSynthesizing continuous track '{name}' (Target: {target_duration_minutes} min)...")
    accumulated_audio: List[np.ndarray] = []
    current_samples = 0
    sem = asyncio.Semaphore(concurrency)

    # Pre-synthesize the sentence pool
    async def fetch_one(sentence: str, voice: str, rate: str):
        async with sem:
            return await synthesize_sentence(sentence, voice, rate)

    tasks = []
    for s in sentences:
        for v in random.sample(SPEAKERS, 2):
            for r in ["-10%", "+0%", "+10%"]:
                tasks.append(fetch_one(s, v, r))

    sentence_audio = await asyncio.gather(*tasks)
    sentence_audio = [pcm for pcm in sentence_audio if pcm is not None and len(pcm) > 1000]

    if not sentence_audio:
        raise RuntimeError("Failed to synthesize sentences for continuous track.")

    print(f"Generated sentence pool: {len(sentence_audio)} distinct clips.")

    # Assemble into continuous audio with random pauses and ambient room tone
    rng = random.Random(42)
    while current_samples < target_samples:
        clip = rng.choice(sentence_audio)
        accumulated_audio.append(clip)
        current_samples += len(clip)

        # Add natural conversational pause (0.4s to 1.8s) with light room noise
        pause_samples = int(rng.uniform(0.4, 1.8) * SAMPLE_RATE)
        pause_clip = np.random.normal(0, 80, pause_samples).astype(np.int16)
        accumulated_audio.append(pause_clip)
        current_samples += pause_samples

    full_pcm = np.concatenate(accumulated_audio)[:target_samples]
    with wave.open(str(out_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(full_pcm.tobytes())

    actual_min = len(full_pcm) / (SAMPLE_RATE * 60.0)
    print(f"Saved {out_file.name} ({actual_min:.1f} min, {out_file.stat().st_size / (1024*1024):.1f} MB)")
    return out_file


def build_ambient_noise_track(target_duration_minutes: float = 60.0) -> Path:
    target_samples = int(target_duration_minutes * 60.0 * SAMPLE_RATE)
    out_file = OUTPUT_DIR / "continuous_ambient_noise.wav"
    if out_file.exists():
        with wave.open(str(out_file), "rb") as wf:
            dur_min = (wf.getnframes() / SAMPLE_RATE) / 60.0
            if dur_min >= target_duration_minutes * 0.95:
                print(f"Track {out_file.name} already exists ({dur_min:.1f} min). Reusing.")
                return out_file

    print(f"\nSynthesizing ambient room noise track (Target: {target_duration_minutes} min)...")
    noise_clips = []
    current_samples = 0
    rng = np.random.default_rng(42)

    # Mix real room noise clips from data/wake_word/user_recordings/noise if available
    real_noise_files = list(Path("data/wake_word/user_recordings/noise").glob("*.wav"))
    real_noise_pcms = []
    for f in real_noise_files:
        try:
            with wave.open(str(f), "rb") as wf:
                real_noise_pcms.append(np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16))
        except Exception:
            pass

    while current_samples < target_samples:
        seg_len = int(rng.uniform(2.0, 10.0) * SAMPLE_RATE)
        mode = rng.choice(["real", "pink", "hum", "silence"])
        if mode == "real" and real_noise_pcms:
            pcm = rng.choice(real_noise_pcms)
            if len(pcm) >= seg_len:
                clip = pcm[:seg_len]
            else:
                repeats = int(np.ceil(seg_len / len(pcm)))
                clip = np.tile(pcm, repeats)[:seg_len]
        elif mode == "hum":
            t = np.linspace(0, seg_len / SAMPLE_RATE, seg_len, endpoint=False)
            clip = (np.sin(2 * np.pi * 60.0 * t) * 400 + np.sin(2 * np.pi * 120.0 * t) * 150).astype(np.int16)
        elif mode == "pink":
            w = rng.normal(0, 300, seg_len)
            b = [0.049922035, -0.095993537, 0.050612699, -0.004408786]
            a = [1, -2.494956002, 2.017265875, -0.522189400]
            clip = np.clip(signal.lfilter(b, a, w), -32768, 32767).astype(np.int16)
        else:
            clip = np.zeros(seg_len, dtype=np.int16)

        noise_clips.append(clip)
        current_samples += seg_len

    full_pcm = np.concatenate(noise_clips)[:target_samples]
    with wave.open(str(out_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(full_pcm.tobytes())

    actual_min = len(full_pcm) / (SAMPLE_RATE * 60.0)
    print(f"Saved {out_file.name} ({actual_min:.1f} min, {out_file.stat().st_size / (1024*1024):.1f} MB)")
    return out_file


async def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print("=" * 70)
    print("  Generating 4.0-Hour Continuous Speech Evaluation Benchmark (Phase 1C.1)")
    print("=" * 70)

    build_ambient_noise_track(target_duration_minutes=60.0)
    await build_continuous_track("continuous_conversation", CONVERSATION_SENTENCES, 60.0)
    await build_continuous_track("continuous_podcast_media", PODCAST_SENTENCES, 60.0)
    await build_continuous_track("continuous_phonetic_distractors", DISTRACTOR_SENTENCES, 60.0)

    elapsed = time.time() - t0
    print(f"\nAll continuous audio tracks generated successfully in {elapsed:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())
