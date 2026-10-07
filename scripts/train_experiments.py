"""Controlled training experiments for 'Hey Addy' wake-word model (M12 Phase 1C.2).

Experiments:
  Experiment A: Baseline model (models/hey_addy_baseline_7df9e79.onnx)
  Experiment B: Baseline + targeted synthetic hard negatives ("Hey Abby", "Hey Andy", etc.)
  Experiment C: Baseline + targeted negatives + 105 mined false activations + full-track continuous negatives
  Experiment D: Complete enhanced dataset + weighted BCE loss tuning (higher false-positive penalty)
                Exported to models/hey_addy_candidate.onnx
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
    print("Error: edge-tts is required.", flush=True)
    sys.exit(1)

try:
    import openwakeword
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required.", flush=True)
    sys.exit(1)

import onnxruntime as ort

MODELS_DIR = Path("models")
CACHE_DIR = Path("data/wake_word/.cache")
MINED_DIR = Path("data/wake_word/mined_false_activations")
CONTINUOUS_DIR = Path("data/wake_word/continuous")

SAMPLE_RATE = 16000
WINDOW_SAMPLES = 32000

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

CRITICAL_DISTRACTORS = [
    "Hey Abby",
    "Hey Andy",
    "Hey Eddie",
    "Heavy",
    "Addy",
    "Headache",
    "Hey Patty",
]


class FCNBlock(nn.Module):
    def __init__(self, layer_dim: int) -> None:
        super().__init__()
        self.fcn_layer = nn.Linear(layer_dim, layer_dim)
        self.relu = nn.ReLU()
        self.layer_norm = nn.LayerNorm(layer_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.layer_norm(self.fcn_layer(x)))


class OpenWakeWordNet(nn.Module):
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
    total = WINDOW_SAMPLES
    p_len = len(phrase_pcm)
    if p_len >= total:
        return phrase_pcm[-total:]
    end_pos = max(p_len, total - tail_offset_samples)
    start_pos = max(0, end_pos - p_len)
    window = np.random.normal(0, 80, total).astype(np.int16)
    window[start_pos : start_pos + p_len] = phrase_pcm[: total - start_pos]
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


def augment_negative_clip(pcm: np.ndarray) -> List[np.ndarray]:
    variations = []
    offsets = [0, 1600, 3200]
    gains = [1.0, 0.5]
    for off in offsets:
        aligned = position_phrase_in_window(pcm, off)
        for g in gains:
            scaled = np.clip(aligned.astype(np.float32) * g, -32768, 32767).astype(np.int16)
            variations.append(add_noise(scaled, 30.0))
    return variations


async def build_targeted_synthetic_hard_negatives(af: AudioFeatures) -> np.ndarray:
    cache_path = CACHE_DIR / "targeted_hard_negatives.npz"
    if cache_path.exists():
        print(f"Loading cached targeted hard negatives from {cache_path}...", flush=True)
        return np.load(cache_path)["features"]

    print("Synthesizing targeted hard negatives (Hey Abby, Hey Andy, Hey Eddie, Heavy, Addy, Headache, Hey Patty)...", flush=True)
    sem = asyncio.Semaphore(10)
    tasks = []

    async def fetch(text: str, voice: str, rate: str):
        async with sem:
            pcm = await generate_tts_clip(text, voice, rate)
            if pcm is not None and len(pcm) > 1000:
                return augment_negative_clip(pcm)
            return []

    for spk in TRAIN_SPEAKERS:
        for phrase in CRITICAL_DISTRACTORS:
            for rate in ["-10%", "+0%", "+15%"]:
                tasks.append(fetch(phrase, spk, rate))

    results = await asyncio.gather(*tasks)
    clips = []
    for r in results:
        clips.extend(r)

    print(f"Synthesized {len(clips)} targeted negative variation clips. Extracting openWakeWord features...", flush=True)
    batch = np.stack(clips, axis=0)
    feats = af.embed_clips(batch)
    print(f"Targeted hard negatives features shape: {feats.shape}", flush=True)

    np.savez_compressed(cache_path, features=feats)
    return feats


def extract_mined_false_activations_features(af: AudioFeatures) -> np.ndarray:
    cache_path = CACHE_DIR / "mined_false_activations_features.npz"
    if cache_path.exists():
        print(f"Loading cached mined false activations features from {cache_path}...", flush=True)
        return np.load(cache_path)["features"]

    if not MINED_DIR.exists():
        print(f"Warning: {MINED_DIR} does not exist.", flush=True)
        return np.empty((0, 16, 96), dtype=np.float32)

    clips = []
    for f in MINED_DIR.glob("*.wav"):
        try:
            with wave.open(str(f), "rb") as wf:
                pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
                if len(pcm) == WINDOW_SAMPLES:
                    # Original
                    clips.append(pcm)
                    # Gain variations (0.7, 1.3)
                    scaled_low = np.clip(pcm.astype(np.float32) * 0.7, -32768, 32767).astype(np.int16)
                    scaled_high = np.clip(pcm.astype(np.float32) * 1.3, -32768, 32767).astype(np.int16)
                    clips.append(scaled_low)
                    clips.append(scaled_high)
        except Exception:
            pass

    if not clips:
        return np.empty((0, 16, 96), dtype=np.float32)

    print(f"Extracting features for {len(clips)} mined false activation windows...", flush=True)
    batch = np.stack(clips, axis=0)
    feats = af.embed_clips(batch)
    print(f"Mined false activations features shape: {feats.shape}", flush=True)

    np.savez_compressed(cache_path, features=feats)
    return feats


def extract_full_track_continuous_negatives(af: AudioFeatures, windows_per_track: int = 600) -> np.ndarray:
    cache_path = CACHE_DIR / "continuous_full_track_negatives.npz"
    if cache_path.exists():
        print(f"Loading cached full-track continuous negatives from {cache_path}...", flush=True)
        return np.load(cache_path)["features"]

    continuous_files = [
        CONTINUOUS_DIR / "continuous_ambient_noise.wav",
        CONTINUOUS_DIR / "continuous_conversation.wav",
        CONTINUOUS_DIR / "continuous_podcast_media.wav",
        CONTINUOUS_DIR / "continuous_phonetic_distractors.wav",
    ]

    all_windows = []
    for cf in continuous_files:
        if not cf.exists():
            continue
        try:
            with wave.open(str(cf), "rb") as wf:
                pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            total_samples = len(pcm)
            stride = (total_samples - WINDOW_SAMPLES) // windows_per_track
            for idx in range(windows_per_track):
                start = idx * stride
                window = pcm[start : start + WINDOW_SAMPLES]
                all_windows.append(window)
        except Exception:
            pass

    if not all_windows:
        return np.empty((0, 16, 96), dtype=np.float32)

    print(f"Extracting features for {len(all_windows)} full-track continuous windows...", flush=True)
    batch = np.stack(all_windows, axis=0)
    feats = af.embed_clips(batch)
    print(f"Full-track continuous negatives shape: {feats.shape}", flush=True)

    np.savez_compressed(cache_path, features=feats)
    return feats


def train_classifier(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    experiment_name: str,
    epochs: int = 35,
    batch_size: int = 64,
    lr: float = 0.001,
    neg_weight: float = 1.5,
) -> nn.Module:
    print(f"\n{'='*70}")
    print(f"  Training {experiment_name}")
    print(f"{'='*70}")
    print(f"Train samples: {len(x_train)} (Pos: {int(np.sum(y_train))}, Neg: {len(y_train)-int(np.sum(y_train))})")
    print(f"Val samples:   {len(x_val)} (Pos: {int(np.sum(y_val))}, Neg: {len(y_val)-int(np.sum(y_val))})")
    print(f"Loss: Weighted BCE (negative penalty = {neg_weight:.2f}x)")

    train_ds = TensorDataset(torch.from_numpy(x_train.astype(np.float32)), torch.from_numpy(y_train.astype(np.float32)))
    val_ds = TensorDataset(torch.from_numpy(x_val.astype(np.float32)), torch.from_numpy(y_val.astype(np.float32)))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    torch.manual_seed(42)
    np.random.seed(42)
    model = OpenWakeWordNet(input_shape=(16, 96), layer_dim=64, n_blocks=1, n_classes=1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    def loss_fn(preds: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        eps = 1e-7
        p = torch.clamp(preds, eps, 1.0 - eps)
        loss = - (targets * torch.log(p) + neg_weight * (1.0 - targets) * torch.log(1.0 - p))
        return torch.mean(loss)

    best_val_score = -1.0
    best_weights = model.state_dict().copy()

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for bx, by in train_loader:
            optimizer.zero_grad()
            preds = model(bx)
            loss = loss_fn(preds, by)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(bx)

        scheduler.step()
        train_loss = total_loss / len(x_train)

        # Validation
        model.eval()
        val_loss = 0.0
        val_preds = []
        val_targets = []
        with torch.no_grad():
            for vx, vy in val_loader:
                vpreds = model(vx)
                vloss = loss_fn(vpreds, vy)
                val_loss += vloss.item() * len(vx)
                val_preds.append(vpreds.numpy())
                val_targets.append(vy.numpy())

        val_loss = val_loss / len(x_val)
        val_p_arr = np.concatenate(val_preds, axis=0)
        val_t_arr = np.concatenate(val_targets, axis=0)

        bin_preds = (val_p_arr >= 0.50).astype(float)
        tp = np.sum((bin_preds == 1) & (val_t_arr == 1))
        fn = np.sum((bin_preds == 0) & (val_t_arr == 1))
        fp = np.sum((bin_preds == 1) & (val_t_arr == 0))
        tn = np.sum((bin_preds == 0) & (val_t_arr == 0))
        recall = tp / (tp + fn + 1e-8)
        fpr = fp / (fp + tn + 1e-8)
        f1 = 2 * tp / (2 * tp + fp + fn + 1e-8)

        # Track score prioritizing low FPR while maintaining high recall
        selection_score = f1 - 0.5 * fpr
        if selection_score > best_val_score and recall >= 0.90:
            best_val_score = selection_score
            best_weights = model.state_dict().copy()

        if epoch % 5 == 0 or epoch == epochs:
            print(
                f"Epoch {epoch:2d}/{epochs:2d} | Train Loss: {train_loss:.4f} | "
                f"Val Loss: {val_loss:.4f} | Val Recall: {recall*100:.1f}% | Val FPR: {fpr*100:.2f}% | Val F1: {f1:.3f}",
                flush=True
            )

    model.load_state_dict(best_weights)
    print(f"Training complete for {experiment_name}. Best checkpoint selected.", flush=True)
    return model


def export_model_to_onnx(model: nn.Module, output_path: Path) -> None:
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
    print(f"Exported ONNX model to {output_path} ({output_path.stat().st_size / 1024:.1f} KB).", flush=True)

    # Verify contract
    sess = ort.InferenceSession(str(output_path), providers=["CPUExecutionProvider"])
    res = sess.run(None, {"input": dummy_input.numpy()})
    assert res[0].shape == (1, 1), f"Unexpected shape {res[0].shape}"
    print("Contract verified: input [1, 16, 96] -> output [1, 1].", flush=True)


async def main() -> None:
    t0 = time.time()
    af = AudioFeatures(inference_framework="onnx")

    # 1. Load baseline data from features_v3.npz
    v3_cache = CACHE_DIR / "features_v3.npz"
    if not v3_cache.exists():
        print(f"Error: {v3_cache} not found.", flush=True)
        sys.exit(1)

    print("Loading baseline features from features_v3.npz...", flush=True)
    v3_data = np.load(v3_cache)
    x_tr_base = v3_data["x_train"]
    y_tr_base = v3_data["y_train"]
    x_val_base = v3_data["x_val"]
    y_val_base = v3_data["y_val"]

    # 2. Extract targeted hard negatives
    targeted_negs = await build_targeted_synthetic_hard_negatives(af)

    # 3. Extract mined false activations
    mined_negs = extract_mined_false_activations_features(af)

    # 4. Extract full-track continuous negatives
    full_track_negs = extract_full_track_continuous_negatives(af, windows_per_track=600)

    # Assemble datasets for each experiment:
    # Experiment B: Baseline + targeted negatives
    x_tr_exp_b = np.concatenate([x_tr_base, targeted_negs], axis=0)
    y_tr_exp_b = np.concatenate([y_tr_base, np.zeros((len(targeted_negs), 1), dtype=np.float32)], axis=0)

    # Split some targeted negatives for validation
    val_targeted_split = int(len(targeted_negs) * 0.15)
    x_val_exp_b = np.concatenate([x_val_base, targeted_negs[:val_targeted_split]], axis=0)
    y_val_exp_b = np.concatenate([y_val_base, np.zeros((val_targeted_split, 1), dtype=np.float32)], axis=0)

    # Experiment C: Baseline + targeted negatives + mined false activations + full track continuous
    additional_c = np.concatenate([targeted_negs, mined_negs, full_track_negs], axis=0)
    x_tr_exp_c = np.concatenate([x_tr_base, additional_c], axis=0)
    y_tr_exp_c = np.concatenate([y_tr_base, np.zeros((len(additional_c), 1), dtype=np.float32)], axis=0)
    x_val_exp_c = x_val_exp_b
    y_val_exp_c = y_val_exp_b

    # Train Experiment B
    print("\n" + "#"*70)
    print("  RUNNING EXPERIMENT B: Baseline + Targeted Hard Negatives")
    print("#"*70)
    model_b = train_classifier(
        x_tr_exp_b, y_tr_exp_b, x_val_exp_b, y_val_exp_b,
        experiment_name="Experiment B",
        epochs=35,
        neg_weight=1.5,
    )
    export_model_to_onnx(model_b, MODELS_DIR / "hey_addy_exp_b.onnx")

    # Train Experiment C
    print("\n" + "#"*70)
    print("  RUNNING EXPERIMENT C: Baseline + Targeted + Mined + Full-Track Continuous")
    print("#"*70)
    model_c = train_classifier(
        x_tr_exp_c, y_tr_exp_c, x_val_exp_c, y_val_exp_c,
        experiment_name="Experiment C",
        epochs=35,
        neg_weight=1.8,
    )
    export_model_to_onnx(model_c, MODELS_DIR / "hey_addy_exp_c.onnx")

    # Train Experiment D
    print("\n" + "#"*70)
    print("  RUNNING EXPERIMENT D: Best Candidate with Tuned False-Positive Penalty (2.5x)")
    print("#"*70)
    model_d = train_classifier(
        x_tr_exp_c, y_tr_exp_c, x_val_exp_c, y_val_exp_c,
        experiment_name="Experiment D",
        epochs=40,
        neg_weight=2.5,
    )
    export_model_to_onnx(model_d, MODELS_DIR / "hey_addy_exp_d.onnx")
    export_model_to_onnx(model_d, MODELS_DIR / "hey_addy_candidate.onnx")

    print(f"\nAll experiments complete in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    asyncio.run(main())

