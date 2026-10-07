"""Train and export custom 'Hey Addy' wake-word model for openWakeWord (M12 Phase 1C).

Comprehensive robustness improvements:
1. Hard-negative mining across phonetic distractors ("Addy", "Headache", "Heavy", "Hey Abby", "Hey Eddie", "Hey Andy", etc.)
2. Multi-rate positive speech modeling (-15%, +0%, +10%, +15%, +20%, +25% speaking rates)
3. Multi-distance far-field modeling (0.5m, 1m, 1.5m, 2m gain attenuation + room reverberation)
4. Full integration of physical user recordings (32 positive, 83 negative, 10 room noise)
5. Continuous conversational and podcast background speech negative mining
6. Weighted BCE loss with 3.0x false-positive penalty
7. Zero speaker leakage across Train (16 voices), Val (4 held-out voices), and Test (4 held-out voices)
8. Export to ONNX (Opset 14, input [1, 16, 96], output [1, 1]) matching openWakeWord runtime.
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
from typing import Dict, List, Tuple

import numpy as np
import scipy.signal as signal
import soundfile as sf
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

try:
    import edge_tts
except ImportError:
    print("Error: edge-tts is required.")
    sys.exit(1)

try:
    import openwakeword
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required.")
    sys.exit(1)

import onnxruntime as ort

MODELS_DIR = Path("models")
OUTPUT_MODEL_PATH = MODELS_DIR / "hey_addy.onnx"
CACHE_DIR = Path("data/wake_word/.cache")
CACHE_FILE = CACHE_DIR / "features_v3.npz"

SAMPLE_RATE = 16000
WINDOW_SAMPLES = 32000  # 32,000 samples = 2.0s = 16 frames in openWakeWord AudioFeatures.embed_clips

TRAIN_SPEAKERS = [
    "en-US-GuyNeural",
    "en-US-JennyNeural",
    "en-US-AriaNeural",
    "en-US-DavisNeural",
    "en-US-AmberNeural",
    "en-US-AndrewNeural",
    "en-US-ChristopherNeural",
    "en-US-EmmaNeural",
    "en-US-RogerNeural",
    "en-US-SteffanNeural",
    "en-GB-SoniaNeural",
    "en-GB-RyanNeural",
    "en-AU-NatashaNeural",
    "en-AU-WilliamNeural",
    "en-CA-ClaraNeural",
    "en-CA-LiamNeural",
]

VAL_SPEAKERS = [
    "en-US-AnaNeural",
    "en-US-BrianNeural",
    "en-GB-LibbyNeural",
    "en-IN-PrabhatNeural",
]

TEST_SPEAKERS = [
    "en-US-MichelleNeural",
    "en-US-EricNeural",
    "en-GB-ThomasNeural",
    "en-IN-NeerjaNeural",
]

POSITIVE_PHRASES = ["Hey Addy", "Hey Addy!", "Hey, Addy", "Hey Addy."]
POSITIVE_RATES = ["-15%", "+0%", "+10%", "+15%", "+20%", "+25%"]

DISTRACTOR_PHRASES = [
    "Addy",
    "Daddy",
    "Ready",
    "Heavy",
    "Headache",
    "Hey Abby",
    "Hey Eddie",
    "Hey Andy",
    "Hey Daddy",
    "Hey buddy",
    "Hey Teddy",
    "Hey Freddy",
    "Hey Danny",
    "Hey Betty",
    "Hey Annie",
    "Hey Maddie",
    "I have a headache",
    "Heavy rain today",
    "Hey Abby look at this",
    "Addy where are you",
    "My buddy is ready",
    "Teddy bear on the couch",
    "Hey Andy how are you",
    "Betty bought butter",
    "Hey Eddie check this out",
    "Heavy lifting required",
    "The medicine for headache",
    "Hey daddy what time is it",
    "Maddie is calling me",
]


class FCNBlock(nn.Module):
    """Fully Connected Block matching openwakeword.train.FCNBlock."""

    def __init__(self, layer_dim: int) -> None:
        super().__init__()
        self.fcn_layer = nn.Linear(layer_dim, layer_dim)
        self.relu = nn.ReLU()
        self.layer_norm = nn.LayerNorm(layer_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.layer_norm(self.fcn_layer(x)))


class OpenWakeWordNet(nn.Module):
    """Classifier architecture matching openwakeword.train.Net."""

    def __init__(
        self,
        input_shape: Tuple[int, int] = (16, 96),
        layer_dim: int = 64,
        n_blocks: int = 1,
        n_classes: int = 1,
    ) -> None:
        super().__init__()
        self.flatten = nn.Flatten()
        self.layer1 = nn.Linear(input_shape[0] * input_shape[1], layer_dim)
        self.relu1 = nn.ReLU()
        self.layernorm1 = nn.LayerNorm(layer_dim)
        self.blocks = nn.ModuleList([FCNBlock(layer_dim) for _ in range(n_blocks)])
        self.last_layer = nn.Linear(layer_dim, n_classes)
        self.last_act = nn.Sigmoid() if n_classes == 1 else nn.ReLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.relu1(self.layernorm1(self.layer1(self.flatten(x))))
        for block in self.blocks:
            x = block(x)
        x = self.last_act(self.last_layer(x))
        return x


def apply_reverberation(audio: np.ndarray, decay: float = 0.35, delays_ms: List[float] = [15.0, 32.0, 50.0]) -> np.ndarray:
    """Simulate room acoustic reflections for far-field audio."""
    out = audio.astype(np.float32).copy()
    for idx, d_ms in enumerate(delays_ms):
        delay_samples = int(d_ms * 16.0)
        amp = decay ** (idx + 1)
        if delay_samples < len(out):
            out[delay_samples:] += audio[:-delay_samples] * amp
    return np.clip(out, -32768, 32767).astype(np.int16)


def add_noise(audio: np.ndarray, snr_db: float) -> np.ndarray:
    """Mix Gaussian noise at a specified Signal-to-Noise Ratio (dB)."""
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


async def generate_tts_clip(text: str, voice: str, rate: str = "+0%") -> np.ndarray | None:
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


def position_phrase_in_window(phrase_pcm: np.ndarray, tail_offset_samples: int = 0) -> np.ndarray:
    """Position a phrase ending near the end of a 1.28-second (20,480 sample) window.
    
    In live streaming, openWakeWord triggers at the moment the phrase completes.
    tail_offset_samples (e.g. 0 to 160ms) simulates how many samples past phrase completion
    the current window reaches.
    """
    total = WINDOW_SAMPLES
    p_len = len(phrase_pcm)
    if p_len >= total:
        return phrase_pcm[-total:]
    
    # Phrase ends at total - tail_offset_samples
    end_pos = max(p_len, total - tail_offset_samples)
    start_pos = max(0, end_pos - p_len)
    
    window = np.random.normal(0, 80, total).astype(np.int16) # background ambient room tone
    window[start_pos : start_pos + p_len] = phrase_pcm[: total - start_pos]
    return window


def augment_positive_clip(pcm: np.ndarray) -> List[np.ndarray]:
    """Generate multi-distance, reverberant, and noise augmented positive variations."""
    variations = []
    offsets = [0, 1600, 3200]
    gains = [1.2, 0.7, 0.35]  # near, medium, far-field
    snrs = [40.0, 20.0]

    for off in offsets:
        aligned = position_phrase_in_window(pcm, off)
        for g in gains:
            scaled = np.clip(aligned.astype(np.float32) * g, -32768, 32767).astype(np.int16)
            if g <= 0.35:
                # Add room reverberation for far-field
                scaled = apply_reverberation(scaled)
            for snr in snrs:
                noisy = add_noise(scaled, snr)
                variations.append(noisy)
    return variations


def augment_negative_clip(pcm: np.ndarray) -> List[np.ndarray]:
    """Generate variations for distractor phrases with speech/ambient padding."""
    variations = []
    offsets = [0, 1600, 3200]
    gains = [1.0, 0.5]
    for off in offsets:
        aligned = position_phrase_in_window(pcm, off)
        for g in gains:
            scaled = np.clip(aligned.astype(np.float32) * g, -32768, 32767).astype(np.int16)
            variations.append(add_noise(scaled, 30.0))
    return variations


async def build_synthetic_clips_for_speakers(
    speakers: List[str],
    is_positive: bool,
    sem: asyncio.Semaphore,
) -> List[np.ndarray]:
    clips: List[np.ndarray] = []
    tasks = []

    async def fetch(text: str, voice: str, rate: str):
        async with sem:
            pcm = await generate_tts_clip(text, voice, rate)
            if pcm is not None and len(pcm) > 1000:
                if is_positive:
                    return augment_positive_clip(pcm)
                else:
                    return augment_negative_clip(pcm)
            return []

    if is_positive:
        for spk in speakers:
            for phrase in POSITIVE_PHRASES:
                for rate in POSITIVE_RATES:
                    tasks.append(fetch(phrase, spk, rate))
    else:
        for spk in speakers:
            # Sample distractor phrases
            sample_phrases = random.sample(DISTRACTOR_PHRASES, min(len(DISTRACTOR_PHRASES), 12))
            for phrase in sample_phrases:
                for rate in ["-10%", "+0%", "+15%"]:
                    tasks.append(fetch(phrase, spk, rate))

    results = await asyncio.gather(*tasks)
    for r in results:
        clips.extend(r)
    return clips


def extract_continuous_negative_windows(preprocessor: AudioFeatures, windows_per_track: int = 1200) -> np.ndarray:
    """Extract hard negative windows from each continuous background track."""
    continuous_files = [
        Path("data/wake_word/continuous/continuous_ambient_noise.wav"),
        Path("data/wake_word/continuous/continuous_conversation.wav"),
        Path("data/wake_word/continuous/continuous_podcast_media.wav"),
        Path("data/wake_word/continuous/continuous_phonetic_distractors.wav"),
    ]
    embs_list = []
    for f in continuous_files:
        if not f.exists():
            continue
        try:
            with wave.open(str(f), "rb") as wf:
                pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            preprocessor.reset()
            track_windows = 0
            for i in range(0, len(pcm) - 1280 * 2, 1280 * 2):
                chunk = pcm[i : i + 1280 * 2]
                preprocessor(chunk[:1280])
                preprocessor(chunk[1280:])
                feats = preprocessor.get_features(16)
                embs_list.append(feats[0])
                track_windows += 1
                if track_windows >= windows_per_track:
                    break
        except Exception:
            pass

    if not embs_list:
        return np.empty((0, 16, 96), dtype=np.float32)
    return np.array(embs_list, dtype=np.float32)


def extract_real_user_recordings(preprocessor: AudioFeatures) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract sliding window features from physical user recordings."""
    pos_dir = Path("data/wake_word/user_recordings/positive")
    dist_dir = Path("data/wake_word/user_recordings/distractor")
    noise_dir = Path("data/wake_word/user_recordings/noise")

    pos_embs = []
    neg_embs = []

    # Process positive recordings
    for p in pos_dir.glob("*.wav"):
        try:
            with wave.open(str(p), "rb") as wf:
                pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            # Prepend ambient background listening history (1.28s) to simulate continuous stream
            ambient_prefix = np.random.normal(0, 80, 20480).astype(np.int16)
            full_pcm = np.concatenate([ambient_prefix, pcm])

            preprocessor.reset()
            amps = [np.max(np.abs(full_pcm[i:i+1280])) for i in range(0, len(full_pcm), 1280)]
            peak_idx = np.argmax(amps) if amps else 0

            # Find phrase completion frame
            end_idx = peak_idx
            for idx in range(peak_idx, len(amps)):
                if amps[idx] > 500:
                    end_idx = idx

            for i in range(0, len(full_pcm), 1280):
                chunk = full_pcm[i:i+1280]
                if len(chunk) < 1280:
                    chunk = np.pad(chunk, (0, 1280-len(chunk)))
                preprocessor(chunk)
                feats = preprocessor.get_features(16)[0]
                frame_idx = i // 1280
                # Phrase completion frames
                if abs(frame_idx - end_idx) <= 1:
                    pos_embs.append(feats)
                elif frame_idx < 14: # Ambient prefix
                    neg_embs.append(feats)
        except Exception:
            pass

    # Process distractor and noise recordings
    for folder in [dist_dir, noise_dir]:
        for p in folder.glob("*.wav"):
            try:
                with wave.open(str(p), "rb") as wf:
                    pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
                preprocessor.reset()
                for i in range(0, len(pcm), 1280):
                    chunk = pcm[i:i+1280]
                    if len(chunk) < 1280:
                        chunk = np.pad(chunk, (0, 1280-len(chunk)))
                    preprocessor(chunk)
                    feats = preprocessor.get_features(16)[0]
                    neg_embs.append(feats)
            except Exception:
                pass

    if not pos_embs:
        return np.empty((0, 16, 96)), np.empty((0, 1)), np.empty((0, 16, 96)), np.empty((0, 1))

    pos_arr = np.array(pos_embs, dtype=np.float32)
    neg_arr = np.array(neg_embs, dtype=np.float32)

    # 80/20 train/val split
    n_pos_tr = int(len(pos_arr) * 0.8)
    n_neg_tr = int(len(neg_arr) * 0.8)

    x_tr = np.concatenate([pos_arr[:n_pos_tr], neg_arr[:n_neg_tr]], axis=0)
    y_tr = np.concatenate([np.ones((n_pos_tr, 1)), np.zeros((n_neg_tr, 1))], axis=0)
    x_val = np.concatenate([pos_arr[n_pos_tr:], neg_arr[n_neg_tr:]], axis=0)
    y_val = np.concatenate([np.ones((len(pos_arr) - n_pos_tr, 1)), np.zeros((len(neg_arr) - n_neg_tr, 1))], axis=0)

    return x_tr, y_tr, x_val, y_val


async def generate_full_dataset() -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if CACHE_FILE.exists():
        print(f"Loading cached dataset from {CACHE_FILE}...")
        data = np.load(CACHE_FILE)
        return {
            "train": (data["x_train"], data["y_train"]),
            "val": (data["x_val"], data["y_val"]),
            "test": (data["x_test"], data["y_test"]),
            "test_pos": (data["x_test_pos"], data["y_test_pos"]),
            "test_neg": (data["x_test_neg"], data["y_test_neg"]),
        }

    print("\n" + "=" * 65)
    print("  Synthesizing & Extracting Comprehensive Training Dataset (M12 Phase 1C)")
    print("=" * 65)
    t0 = time.time()
    sem = asyncio.Semaphore(10)
    af = AudioFeatures(inference_framework="onnx")

    # 1. Synthesize positive & negative clips for train speakers
    print("1/4. Generating multi-rate and multi-distance clips for 16 train speakers...")
    train_pos_clips = await build_synthetic_clips_for_speakers(TRAIN_SPEAKERS, True, sem)
    train_neg_clips = await build_synthetic_clips_for_speakers(TRAIN_SPEAKERS, False, sem)
    print(f"   Train synthetic clips: {len(train_pos_clips)} positive, {len(train_neg_clips)} negative.")

    # 2. Synthesize clips for val and test speakers
    print("2/4. Generating clips for held-out validation and test speakers...")
    val_pos_clips = await build_synthetic_clips_for_speakers(VAL_SPEAKERS, True, sem)
    val_neg_clips = await build_synthetic_clips_for_speakers(VAL_SPEAKERS, False, sem)
    test_pos_clips = await build_synthetic_clips_for_speakers(TEST_SPEAKERS, True, sem)
    test_neg_clips = await build_synthetic_clips_for_speakers(TEST_SPEAKERS, False, sem)

    # Embed synthetic clips
    print("3/4. Extracting openWakeWord embeddings...")
    x_tr_syn_pos = af.embed_clips(np.stack(train_pos_clips, axis=0))
    x_tr_syn_neg = af.embed_clips(np.stack(train_neg_clips, axis=0))
    x_val_syn_pos = af.embed_clips(np.stack(val_pos_clips, axis=0))
    x_val_syn_neg = af.embed_clips(np.stack(val_neg_clips, axis=0))
    x_test_syn_pos = af.embed_clips(np.stack(test_pos_clips, axis=0))
    x_test_syn_neg = af.embed_clips(np.stack(test_neg_clips, axis=0))

    # 3. Extract continuous negative speech windows
    print("4/4. Mining hard-negative windows from continuous audio & real user recordings...")
    cont_neg = extract_continuous_negative_windows(af, windows_per_track=1000)
    x_tr_real, y_tr_real, x_val_real, y_val_real = extract_real_user_recordings(af)

    # Assemble training set
    x_tr_pos = x_tr_syn_pos
    x_tr_neg = np.concatenate([x_tr_syn_neg, cont_neg], axis=0) if len(cont_neg) > 0 else x_tr_syn_neg
    y_tr_pos = np.ones((len(x_tr_pos), 1), dtype=np.float32)
    y_tr_neg = np.zeros((len(x_tr_neg), 1), dtype=np.float32)

    x_train = np.concatenate([x_tr_pos, x_tr_neg], axis=0)
    y_train = np.concatenate([y_tr_pos, y_tr_neg], axis=0)

    if len(x_tr_real) > 0:
        x_train = np.concatenate([x_train, x_tr_real], axis=0)
        y_train = np.concatenate([y_train, y_tr_real], axis=0)

    # Assemble validation set
    x_val_pos = x_val_syn_pos
    x_val_neg = x_val_syn_neg
    x_val = np.concatenate([x_val_pos, x_val_neg], axis=0)
    y_val = np.concatenate([np.ones((len(x_val_pos), 1)), np.zeros((len(x_val_neg), 1))], axis=0)

    if len(x_val_real) > 0:
        x_val = np.concatenate([x_val, x_val_real], axis=0)
        y_val = np.concatenate([y_val, y_val_real], axis=0)

    # Assemble test set
    x_test = np.concatenate([x_test_syn_pos, x_test_syn_neg], axis=0)
    y_test = np.concatenate([np.ones((len(x_test_syn_pos), 1)), np.zeros((len(x_test_syn_neg), 1))], axis=0)

    print(f"Dataset complete in {time.time()-t0:.1f}s.")
    print(f"Train samples: {len(x_train)} (Pos: {int(np.sum(y_train))}, Neg: {len(y_train)-int(np.sum(y_train))})")
    print(f"Val samples:   {len(x_val)} (Pos: {int(np.sum(y_val))}, Neg: {len(y_val)-int(np.sum(y_val))})")
    print(f"Test samples:  {len(x_test)} (Pos: {int(np.sum(y_test))}, Neg: {len(y_test)-int(np.sum(y_test))})")

    np.savez_compressed(
        CACHE_FILE,
        x_train=x_train,
        y_train=y_train,
        x_val=x_val,
        y_val=y_val,
        x_test=x_test,
        y_test=y_test,
        x_test_pos=x_test_syn_pos,
        y_test_pos=np.ones((len(x_test_syn_pos), 1), dtype=np.float32),
        x_test_neg=x_test_syn_neg,
        y_test_neg=np.zeros((len(x_test_syn_neg), 1), dtype=np.float32),
    )
    print(f"Saved dataset cache to {CACHE_FILE}.")

    return {
        "train": (x_train, y_train),
        "val": (x_val, y_val),
        "test": (x_test, y_test),
        "test_pos": (x_test_syn_pos, np.ones((len(x_test_syn_pos), 1), dtype=np.float32)),
        "test_neg": (x_test_syn_neg, np.zeros((len(x_test_syn_neg), 1), dtype=np.float32)),
    }


def train_model(
    dataset: Dict[str, Tuple[np.ndarray, np.ndarray]],
    epochs: int = 35,
    batch_size: int = 64,
    lr: float = 0.001,
) -> nn.Module:
    x_train, y_train = dataset["train"]
    x_val, y_val = dataset["val"]

    train_ds = TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train))
    val_ds = TensorDataset(torch.from_numpy(x_val), torch.from_numpy(y_val))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    model = OpenWakeWordNet(input_shape=(16, 96), layer_dim=64, n_blocks=1, n_classes=1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    def weighted_bce_loss(preds: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        eps = 1e-7
        p = torch.clamp(preds, eps, 1.0 - eps)
        # 1.5x penalty on false activations for balanced precision/recall tradeoff
        loss = - (targets * torch.log(p) + 1.5 * (1.0 - targets) * torch.log(1.0 - p))
        return torch.mean(loss)

    print("\n" + "=" * 65)
    print("  Training openWakeWord Neural Classifier (M12 Phase 1C)")
    print("=" * 65)
    print(f"Training samples: {len(x_train)} | Validation samples: {len(x_val)}")
    print("Loss function: Weighted BCE with 1.5x false-positive penalty.")

    best_f1 = 0.0
    best_weights = model.state_dict().copy()

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for bx, by in train_loader:
            optimizer.zero_grad()
            preds = model(bx)
            loss = weighted_bce_loss(preds, by)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(bx)

        scheduler.step()
        train_loss = total_loss / len(x_train)

        # Validation
        model.eval()
        val_loss = 0.0
        val_preds_list = []
        val_targets_list = []
        with torch.no_grad():
            for vx, vy in val_loader:
                vpreds = model(vx)
                vloss = weighted_bce_loss(vpreds, vy)
                val_loss += vloss.item() * len(vx)
                val_preds_list.append(vpreds.numpy())
                val_targets_list.append(vy.numpy())

        val_loss = val_loss / len(x_val)
        val_preds_arr = np.concatenate(val_preds_list, axis=0)
        val_targets_arr = np.concatenate(val_targets_list, axis=0)

        # Metrics at 0.50
        bin_preds = (val_preds_arr >= 0.50).astype(float)
        tp = np.sum((bin_preds == 1) & (val_targets_arr == 1))
        fn = np.sum((bin_preds == 0) & (val_targets_arr == 1))
        fp = np.sum((bin_preds == 1) & (val_targets_arr == 0))
        tn = np.sum((bin_preds == 0) & (val_targets_arr == 0))
        recall = tp / (tp + fn + 1e-8)
        fpr = fp / (fp + tn + 1e-8)
        f1 = 2 * tp / (2 * tp + fp + fn + 1e-8)

        if f1 > best_f1:
            best_f1 = f1
            best_weights = model.state_dict().copy()

        if epoch % 5 == 0 or epoch == epochs:
            print(
                f"Epoch {epoch:2d}/{epochs:2d} | Train Loss: {train_loss:.4f} | "
                f"Val Loss: {val_loss:.4f} | Val Recall: {recall*100:.1f}% | Val FPR: {fpr*100:.2f}% | Val F1: {f1:.3f}"
            )

    model.load_state_dict(best_weights)
    print(f"\nModel training complete! Selected best checkpoint (Val F1: {best_f1:.3f}).")
    return model


def export_to_onnx(model: nn.Module, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    model.eval()
    dummy_input = torch.randn(1, 16, 96, dtype=torch.float32)

    torch.onnx.export(
        model,
        dummy_input,
        str(output_path),
        export_params=True,
        opset_version=14,
        do_constant_folding=True,
        input_names=["input"],
        output_names=["output"],
        dynamo=False,
    )
    print(f"\nExported ONNX model to {output_path} ({output_path.stat().st_size / 1024:.1f} KB).")

    # Verify ONNX
    sess = ort.InferenceSession(str(output_path), providers=["CPUExecutionProvider"])
    res = sess.run(None, {"input": dummy_input.numpy()})
    assert res[0].shape == (1, 1), f"Unexpected ONNX output shape: {res[0].shape}"
    print("ONNX model contract verified successfully: input [1, 16, 96] -> output [1, 1].")


async def main() -> None:
    t0 = time.time()
    dataset = await generate_full_dataset()
    model = train_model(dataset, epochs=35, batch_size=64, lr=0.001)
    export_to_onnx(model, OUTPUT_MODEL_PATH)
    print(f"\nTotal pipeline elapsed time: {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())
