"""Generate fresh, strictly unseen 4.0-hour continuous audio benchmark (M12 Phase 1C.2).

Tracks:
1. continuous_unseen_ambient_noise.wav (60 min)
   Realistic room atmosphere: HVAC hum, keyboard typing bursts, mouse clicks, low-level room noise.
2. continuous_unseen_conversation.wav (60 min)
   Natural multi-speaker dialogue using voices strictly unseen during candidate training.
3. continuous_unseen_podcast_media.wav (60 min)
   Long-form podcast & interview presentations with unseen media voices.
4. continuous_unseen_phonetic_distractors.wav (60 min)
   Dense stream of natural sentences embedding phonetic distractors ("Hey Abby", "Hey Andy",
   "Hey Eddie", "Heavy", "Addy", "Headache", "Hey Patty", etc.) spoken by unseen voices.

Format:
  16 kHz, mono, 16-bit PCM WAV. Exactly 57,600,000 samples per track (60.00 min).
  Total benchmark: exactly 4.00 hours.
"""

from __future__ import annotations

import asyncio
import io
import os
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
    print("Error: edge-tts is required.", flush=True)
    sys.exit(1)

OUTPUT_DIR = Path("data/wake_word/continuous_unseen")
SAMPLE_RATE = 16000
TOTAL_SAMPLES = 57600000  # 60.00 min at 16 kHz

# Completely unseen voices (never in Train, Val, or Test splits)
UNSEEN_CONV_VOICES = [
    "en-US-AvaNeural",
    "en-US-KaiNeural",
    "en-IE-EmilyNeural",
    "en-NZ-MitchellNeural",
    "en-GB-OliverNeural",
    "en-ZA-LeahNeural",
    "en-PH-JamesNeural",
    "en-SG-LunaNeural",
]

UNSEEN_PODCAST_VOICES = [
    "en-US-AlloyMultilingualNeural",
    "en-US-NovaMultilingualNeural",
    "en-GB-MaisieNeural",
    "en-ZA-LukeNeural",
    "en-IE-ConnorNeural",
    "en-NZ-MollyNeural",
]

UNSEEN_DISTRACTOR_VOICES = [
    "en-US-AvaNeural",
    "en-GB-OliverNeural",
    "en-IE-EmilyNeural",
    "en-NZ-MitchellNeural",
    "en-ZA-LeahNeural",
    "en-US-KaiNeural",
    "en-IE-ConnorNeural",
    "en-NZ-MollyNeural",
]


async def fetch_tts(text: str, voice: str, rate: str = "+0%", sem: asyncio.Semaphore | None = None) -> np.ndarray | None:
    async def _do():
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate)
            raw_mp3 = bytearray()
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    raw_mp3.extend(chunk["data"])
            if not raw_mp3:
                return None
            data, sr = sf.read(io.BytesIO(raw_mp3))
            if data.ndim > 1:
                data = data.mean(axis=1)
            if sr != SAMPLE_RATE:
                samples = int(len(data) * SAMPLE_RATE / sr)
                data = signal.resample(data, samples)
            return (data * 32767).astype(np.int16)
        except Exception:
            return None

    if sem is not None:
        async with sem:
            return await _do()
    return await _do()


def generate_ambient_track(total_samples: int = TOTAL_SAMPLES) -> np.ndarray:
    print("Generating continuous_unseen_ambient_noise.wav (60 min DSP room soundscape)...", flush=True)
    rng = np.random.RandomState(101)
    
    # 1. Base room tone (pink/brown noise filtered)
    white = rng.randn(total_samples).astype(np.float32)
    # Low-pass filter for HVAC hum & room rumble
    b_hvac, a_hvac = signal.butter(3, [40.0 / 8000.0, 180.0 / 8000.0], btype="bandpass")
    hvac_hum = signal.lfilter(b_hvac, a_hvac, white) * 350.0
    
    # Air hiss
    b_air, a_air = signal.butter(2, 800.0 / 8000.0, btype="lowpass")
    air_hiss = signal.lfilter(b_air, a_air, white) * 80.0
    
    audio = hvac_hum + air_hiss + (white * 25.0)
    
    # 2. Add mechanical keyboard typing bursts (clusters every 10-30s)
    cur = int(SAMPLE_RATE * 5.0)
    while cur < total_samples - SAMPLE_RATE * 10:
        burst_len = rng.randint(5, 25)
        for _ in range(burst_len):
            click_len = rng.randint(150, 400)
            if cur + click_len >= total_samples:
                break
            click_noise = rng.randn(click_len)
            b_click, a_click = signal.butter(2, [1500.0 / 8000.0, 5000.0 / 8000.0], btype="bandpass")
            click_filt = signal.lfilter(b_click, a_click, click_noise) * rng.uniform(600.0, 1800.0)
            audio[cur : cur + click_len] += click_filt
            cur += rng.randint(int(SAMPLE_RATE * 0.08), int(SAMPLE_RATE * 0.25))
        cur += rng.randint(int(SAMPLE_RATE * 8.0), int(SAMPLE_RATE * 25.0))
        
    # 3. Add intermittent mouse clicks and room rustles
    cur = int(SAMPLE_RATE * 3.0)
    while cur < total_samples - SAMPLE_RATE * 5:
        # Mouse click
        mc_len = 120
        mc_noise = rng.randn(mc_len)
        b_mc, a_mc = signal.butter(2, [2000.0 / 8000.0, 6000.0 / 8000.0], btype="bandpass")
        mc_filt = signal.lfilter(b_mc, a_mc, mc_noise) * rng.uniform(800.0, 2200.0)
        audio[cur : cur + mc_len] += mc_filt
        cur += rng.randint(int(SAMPLE_RATE * 4.0), int(SAMPLE_RATE * 18.0))

    out = np.clip(audio, -32768, 32767).astype(np.int16)
    print(f"  Ambient track generated: {len(out)} samples ({len(out)/16000/60:.1f} min).", flush=True)
    return out


async def generate_conversation_track(sem: asyncio.Semaphore) -> np.ndarray:
    print("Generating continuous_unseen_conversation.wav (60 min dialogue)...", flush=True)
    topics = [
        "The development of modern operating system kernels required significant advances in virtual memory paging and hardware memory management units.",
        "When we examine planetary geology, Mars presents a fascinating study in volcanic plateaus, ancient river deltas, and polar ice deposition.",
        "Specialty coffee roasting relies on precise thermal control during the Maillard phase to balance sweetness, acidity, and aromatic complexity.",
        "Classical philosophy in the Hellenistic period diverged into Stoicism and Epicureanism, each proposing distinct frameworks for rational tranquility.",
        "Deep learning architectures have transitioned from convolutional neural networks toward transformer models based on self-attention mechanisms.",
        "Maritime navigation in the seventeenth century depended heavily on marine chronometers to solve the fundamental problem of calculating longitude.",
        "In photographic composition, controlling the contrast ratio between key and fill light determines the dramatic mood of a portrait.",
        "Urban planning studies show that walkable neighborhoods with accessible public transit significantly reduce individual transportation emissions.",
        "The physics of acoustic resonance explains why specific pipe organ geometries amplify fundamental frequencies while attenuating unwanted harmonics.",
        "Compiler optimization passes utilize control flow graphs and static single assignment form to identify dead code and hoist loop-invariant expressions.",
        "Astronomical surveys using space-based telescopes have cataloged thousands of exoplanets spanning terrestrial worlds to sub-Neptune gas giants.",
        "In renewable energy systems, integrating utility-scale battery storage smooths intermittent photovoltaic generation across diurnal demand peaks.",
        "Hydrological models track snowpack accumulation and meltwater runoff to forecast reservoir replenishment across arid river basins.",
        "Distributed database protocols such as Paxos and Raft maintain consensus across replicated state machines even under network partitions.",
        "Materials science research into solid-state electrolytes promises higher energy density and improved thermal stability for future electric vehicles.",
    ]
    
    tasks = []
    # Plan ~300 dialogue turns to cover 60 minutes
    rng = random.Random(202)
    for idx in range(250):
        t = topics[idx % len(topics)]
        v = UNSEEN_CONV_VOICES[idx % len(UNSEEN_CONV_VOICES)]
        rate = rng.choice(["-10%", "-5%", "+0%", "+5%", "+10%"])
        tasks.append(fetch_tts(t, v, rate, sem))
        
    clips = await asyncio.gather(*tasks)
    valid_clips = [c for c in clips if c is not None and len(c) > 0]
    print(f"  Synthesized {len(valid_clips)} dialogue turns. Assembling continuous 60-min audio stream...", flush=True)
    
    # Assemble into 60-minute stream
    stream = []
    tot = 0
    idx = 0
    np_rng = np.random.RandomState(202)
    
    while tot < TOTAL_SAMPLES:
        c = valid_clips[idx % len(valid_clips)]
        # Mix small gain variation
        g = np_rng.uniform(0.7, 1.1)
        scaled = np.clip(c.astype(np.float32) * g, -32768, 32767).astype(np.int16)
        stream.append(scaled)
        tot += len(scaled)
        
        # Natural conversational pause (0.4s to 1.8s of ambient silence)
        pause_len = np_rng.randint(int(SAMPLE_RATE * 0.4), int(SAMPLE_RATE * 1.8))
        pause = (np_rng.randn(pause_len) * 60.0).astype(np.int16)
        stream.append(pause)
        tot += len(pause)
        idx += 1
        
    cat = np.concatenate(stream)
    out = cat[:TOTAL_SAMPLES]
    print(f"  Conversation track generated: {len(out)} samples ({len(out)/16000/60:.1f} min).", flush=True)
    return out


async def generate_podcast_track(sem: asyncio.Semaphore) -> np.ndarray:
    print("Generating continuous_unseen_podcast_media.wav (60 min media/podcast)...", flush=True)
    podcast_scripts = [
        "Welcome back to the program. Today we are exploring the history of scientific instrumentation and the instruments that reshaped our perspective on the natural world.",
        "In this segment, our guest explains how micro-gravity experiments on the international space station provide unique insights into protein crystal growth.",
        "Before we dive into the second half of the interview, let us take a moment to acknowledge our sponsor who helps make this independent educational broadcast possible.",
        "When examining the economics of modern semiconductor manufacturing, the staggering capital expenditure required for extreme ultraviolet lithography creates immense barriers to entry.",
        "Thank you for joining us on this edition of the review. Be sure to subscribe on your favorite audio platform and join our community discussion forum.",
        "The transition from analog magnetic tape recording to digital multi-track workstations fundamentally altered the creative workflows of twentieth-century music production.",
        "One of the most persistent challenges in atmospheric science is modeling cloud micro-physics with sufficient spatial resolution across global circulation models.",
        "In our deep dive today, we break down how modern cryptography evolved from mechanical rotor machines like Enigma to asymmetric public-key systems based on modular arithmetic.",
        "As we wrap up today's panel conversation, each of our analysts shares their concluding perspective on sustainable agricultural technologies and soil conservation.",
        "Welcome listeners to episode seventy-four. This week we break down the technological innovations in battery chemistry driving modern high-performance consumer electronics.",
    ]
    
    tasks = []
    rng = random.Random(303)
    for idx in range(250):
        t = podcast_scripts[idx % len(podcast_scripts)]
        v = UNSEEN_PODCAST_VOICES[idx % len(UNSEEN_PODCAST_VOICES)]
        rate = rng.choice(["-5%", "+0%", "+5%", "+10%"])
        tasks.append(fetch_tts(t, v, rate, sem))
        
    clips = await asyncio.gather(*tasks)
    valid_clips = [c for c in clips if c is not None and len(c) > 0]
    print(f"  Synthesized {len(valid_clips)} podcast segments. Assembling continuous 60-min stream...", flush=True)
    
    stream = []
    tot = 0
    idx = 0
    np_rng = np.random.RandomState(303)
    
    while tot < TOTAL_SAMPLES:
        c = valid_clips[idx % len(valid_clips)]
        g = np_rng.uniform(0.8, 1.15)
        scaled = np.clip(c.astype(np.float32) * g, -32768, 32767).astype(np.int16)
        stream.append(scaled)
        tot += len(scaled)
        
        # Broadcast pacing pause (0.5s to 2.2s)
        pause_len = np_rng.randint(int(SAMPLE_RATE * 0.5), int(SAMPLE_RATE * 2.2))
        pause = (np_rng.randn(pause_len) * 75.0).astype(np.int16)
        stream.append(pause)
        tot += len(pause)
        idx += 1
        
    cat = np.concatenate(stream)
    out = cat[:TOTAL_SAMPLES]
    print(f"  Podcast track generated: {len(out)} samples ({len(out)/16000/60:.1f} min).", flush=True)
    return out


async def generate_phonetic_distractor_track(sem: asyncio.Semaphore) -> np.ndarray:
    print("Generating continuous_unseen_phonetic_distractors.wav (60 min phonetic distractors)...", flush=True)
    distractor_sentences = [
        "Hey Abby, did you receive the updated agenda for the executive briefing?",
        "Hey Abby, could you please double check the figures on slide four?",
        "Hey Abby, let me know when you have a free moment this afternoon.",
        "Hey Andy, we are preparing to leave for the client meeting right now.",
        "Hey Andy, did you finish compiling the release build this morning?",
        "Hey Andy, what time does the presentation start on Wednesday?",
        "Hey Eddie, take a careful look at the network telemetry on this dashboard.",
        "Hey Eddie, we need your approval on the production deployment ticket.",
        "Hey Eddie, do you know where the spare hardware keys are kept?",
        "Heavy precipitation is expected along the coastal highway through the weekend.",
        "The warehouse team carried out all the heavy lifting before the lunch hour.",
        "Heavy traffic on the bridge delayed the delivery trucks this morning.",
        "Addy mentioned that she will be traveling abroad for the upcoming conference.",
        "Is Addy planning to lead the retrospective discussion tomorrow afternoon?",
        "Addy sent an email earlier confirming her attendance at the workshop.",
        "I have had a throbbing headache since working late under the office lights.",
        "Drinking plenty of water usually helps relieve a mild tension headache.",
        "The doctor recommended rest and hydration to manage the persistent headache.",
        "Hey Patty, please hand me the folder containing the signed agreements.",
        "Hey Patty, can you verify the serial numbers on these newly arrived units?",
        "Hey Daddy, what time are we heading over to the park this afternoon?",
        "Hey Daddy, did you see where I left my notebook and pencils?",
        "Hey buddy, could you give me a quick hand moving this standing desk?",
        "Hey buddy, let me know if you want to grab lunch across the street.",
        "Hey Matty, do you remember which corridor leads to the testing facility?",
        "Betty brought a selection of fresh pastries for the morning standup meeting.",
        "Danny called to let us know that the replacement parts have been dispatched.",
        "Freddy said he will inspect the heating ventilation unit early next week.",
        "Maddie has completed drafting the project milestone timeline document.",
        "Teddy bears and stuffed animals were arranged neatly across the playroom shelf.",
        "Are you ready to initiate the end-to-end integration test sequence now?",
    ]
    
    tasks = []
    rng = random.Random(404)
    for idx in range(350):
        t = distractor_sentences[idx % len(distractor_sentences)]
        v = UNSEEN_DISTRACTOR_VOICES[idx % len(UNSEEN_DISTRACTOR_VOICES)]
        rate = rng.choice(["-10%", "-5%", "+0%", "+5%", "+10%", "+15%"])
        tasks.append(fetch_tts(t, v, rate, sem))
        
    clips = await asyncio.gather(*tasks)
    valid_clips = [c for c in clips if c is not None and len(c) > 0]
    print(f"  Synthesized {len(valid_clips)} phonetic distractor utterances. Assembling continuous 60-min stream...", flush=True)
    
    stream = []
    tot = 0
    idx = 0
    np_rng = np.random.RandomState(404)
    
    while tot < TOTAL_SAMPLES:
        c = valid_clips[idx % len(valid_clips)]
        g = np_rng.uniform(0.75, 1.15)
        scaled = np.clip(c.astype(np.float32) * g, -32768, 32767).astype(np.int16)
        stream.append(scaled)
        tot += len(scaled)
        
        # Natural inter-sentence pause (0.3s to 1.5s)
        pause_len = np_rng.randint(int(SAMPLE_RATE * 0.3), int(SAMPLE_RATE * 1.5))
        pause = (np_rng.randn(pause_len) * 70.0).astype(np.int16)
        stream.append(pause)
        tot += len(pause)
        idx += 1
        
    cat = np.concatenate(stream)
    out = cat[:TOTAL_SAMPLES]
    print(f"  Phonetic distractor track generated: {len(out)} samples ({len(out)/16000/60:.1f} min).", flush=True)
    return out


def save_wav(pcm: np.ndarray, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    sz_mb = path.stat().st_size / (1024 * 1024)
    print(f"Saved {path.name} ({sz_mb:.1f} MB, {len(pcm)} samples).", flush=True)


async def main():
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(10)
    
    print("\n" + "=" * 75)
    print("  GENERATING FRESH UNSEEN 4.0-HOUR CONTINUOUS AUDIO BENCHMARK (M12 Phase 1C.2)")
    print("=" * 75)
    
    # 1. Ambient noise (pure DSP)
    ambient_pcm = generate_ambient_track(TOTAL_SAMPLES)
    save_wav(ambient_pcm, OUTPUT_DIR / "continuous_unseen_ambient_noise.wav")
    del ambient_pcm
    
    # 2. Conversation
    conv_pcm = await generate_conversation_track(sem)
    save_wav(conv_pcm, OUTPUT_DIR / "continuous_unseen_conversation.wav")
    del conv_pcm
    
    # 3. Podcast media
    pod_pcm = await generate_podcast_track(sem)
    save_wav(pod_pcm, OUTPUT_DIR / "continuous_unseen_podcast_media.wav")
    del pod_pcm
    
    # 4. Phonetic distractors
    dist_pcm = await generate_phonetic_distractor_track(sem)
    save_wav(dist_pcm, OUTPUT_DIR / "continuous_unseen_phonetic_distractors.wav")
    del dist_pcm
    
    print(f"\nAll 4 fresh unseen continuous benchmark tracks generated in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())

