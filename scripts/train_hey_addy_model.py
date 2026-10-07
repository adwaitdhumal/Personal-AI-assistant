"""Train and export custom "Hey Addy" wake-word model for openWakeWord.

Follows the official openWakeWord custom model architecture and training
methodology:
1. Generates acoustic dataset (positive phrase, phonetic distractors, normal speech)
2. Partitions dataset across held-out speakers (Train / Validation / Test)
3. Applies acoustic data augmentation (temporal shift, SNR noise mixing, gain scaling)
4. Extracts 16x96 embeddings via openwakeword.utils.AudioFeatures
5. Trains PyTorch binary classifier (FCNBlock architecture matching openwakeword.train)
6. Exports optimized ONNX model to models/hey_addy.onnx
"""

from __future__ import annotations

import argparse
import asyncio
import io
import os
import random
import sys
import time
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
    print("Error: edge-tts is required for synthetic audio generation.")
    sys.exit(1)

try:
    import openwakeword
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required for embedding extraction.")
    sys.exit(1)

import onnxruntime as ort

MODELS_DIR = Path("models")
OUTPUT_MODEL_PATH = MODELS_DIR / "hey_addy.onnx"
CACHE_PATH = Path("data/wake_word/.cache/features.npz")
SAMPLE_RATE = 16000
DURATION_SECONDS = 2.0
TOTAL_SAMPLES = int(SAMPLE_RATE * DURATION_SECONDS)  # 32,000 samples = 16 frames in openWakeWord

# Speaker Partitioning (Zero speaker overlap between Train, Validation, and Test)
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

POSITIVE_PHRASES = [
    "Hey Addy",
    "Hey Addy!",
    "Hey, Addy",
    "Hey Addy.",
]

# Strict phonetic distractors to suppress false activations
DISTRACTOR_PHRASES = [
    "Addy",          # Suffix alone (crucial: must not trigger without "Hey")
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
]

SPEECH_PHRASES = [
    "How are you doing today",
    "Open Google Chrome please",
    "What is the time right now",
    "Search for the latest news",
    "Check my screen for any errors",
    "Can you help me with this problem",
    "Please mute the audio",
    "Turn up the computer volume",
    "Tell me about the universe",
    "Let's summarize this article",
    "Play some soft jazz music",
    "Thank you very much",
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


async def generate_tts_clip(text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> np.ndarray | None:
    """Generate 16kHz mono PCM16 from edge-tts."""
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        raw_mp3 = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                raw_mp3.extend(chunk["data"])

        if len(raw_mp3) == 0:
            return None

        audio_data, sr = sf.read(io.BytesIO(raw_mp3))
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)

        if sr != SAMPLE_RATE:
            samples = int(len(audio_data) * SAMPLE_RATE / sr)
            audio_data = signal.resample(audio_data, samples)

        pcm16 = (audio_data * 32767).astype(np.int16)
        return pcm16
    except Exception:
        return None


def pad_or_crop_to_window(audio: np.ndarray, target_length: int = TOTAL_SAMPLES, offset_samples: int = 0) -> np.ndarray:
    """Place the audio clip inside a 2-second window with optional temporal offset."""
    if len(audio) >= target_length:
        start = max(0, (len(audio) - target_length) // 2 + offset_samples)
        start = min(start, len(audio) - target_length)
        return audio[start : start + target_length]

    # Center placement plus offset
    total_pad = target_length - len(audio)
    pad_before = max(0, min(total_pad, total_pad // 2 + offset_samples))
    pad_after = target_length - len(audio) - pad_before
    return np.pad(audio, (pad_before, pad_after), mode="constant")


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


def augment_clip(base_audio: np.ndarray, is_positive: bool) -> List[np.ndarray]:
    """Generate multiple augmented audio variations from a single base clip."""
    variations: List[np.ndarray] = []
    offsets = [-3200, -1600, 0, 1600, 3200] if is_positive else [-1600, 0, 1600]
    snrs = [40.0, 24.0, 16.0]
    gains = [0.8, 1.0, 1.25]

    for offset in offsets:
        padded = pad_or_crop_to_window(base_audio, TOTAL_SAMPLES, offset_samples=offset)
        for snr in snrs:
            noisy = add_noise(padded, snr)
            for gain in gains:
                scaled = np.clip(noisy.astype(np.float32) * gain, -32768, 32767).astype(np.int16)
                variations.append(scaled)

    return variations


async def synthesize_partition(
    speakers: List[str],
    is_positive: bool,
    max_base_per_speaker: int = 4,
) -> List[np.ndarray]:
    """Synthesize and augment audio clips for a specific partition of speakers."""
    all_clips: List[np.ndarray] = []
    phrases = POSITIVE_PHRASES if is_positive else (DISTRACTOR_PHRASES + SPEECH_PHRASES)

    for spk in speakers:
        selected_phrases = phrases if is_positive else random.sample(phrases, min(len(phrases), max_base_per_speaker))
        for phrase in selected_phrases:
            pcm = await generate_tts_clip(phrase, spk)
            if pcm is not None and len(pcm) > 1000:
                augmented = augment_clip(pcm, is_positive)
                all_clips.extend(augmented)

    return all_clips


def generate_pure_noise_clips(count: int) -> List[np.ndarray]:
    """Generate pure silence and environmental noise clips."""
    clips: List[np.ndarray] = []
    for _ in range(count):
        noise_type = random.choice(["silence", "white", "pink", "hum"])
        if noise_type == "silence":
            clips.append(np.zeros(TOTAL_SAMPLES, dtype=np.int16))
        elif noise_type == "white":
            amp = random.randint(100, 1500)
            clips.append(np.random.normal(0, amp, TOTAL_SAMPLES).astype(np.int16))
        elif noise_type == "pink":
            w = np.random.normal(0, 1000, TOTAL_SAMPLES)
            b = [0.049922035, -0.095993537, 0.050612699, -0.004408786]
            a = [1, -2.494956002, 2.017265875, -0.522189400]
            pink = signal.lfilter(b, a, w)
            clips.append(np.clip(pink, -32768, 32767).astype(np.int16))
        elif noise_type == "hum":
            freq = random.choice([50.0, 60.0])
            t = np.linspace(0, DURATION_SECONDS, TOTAL_SAMPLES, endpoint=False)
            hum = (np.sin(2 * np.pi * freq * t) * 800 + np.sin(2 * np.pi * freq * 2 * t) * 300).astype(np.int16)
            clips.append(hum)
    return clips


def extract_features(audio_clips: List[np.ndarray], preprocessor: AudioFeatures, batch_size: int = 64) -> np.ndarray:
    """Extract (N, 16, 96) embeddings from audio clips."""
    if not audio_clips:
        return np.empty((0, 16, 96), dtype=np.float32)
    matrix = np.stack(audio_clips, axis=0)
    embeddings = preprocessor.embed_clips(matrix, batch_size=batch_size)
    return embeddings.astype(np.float32)


async def build_dataset() -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """Synthesize, augment, and extract features for train, val, and test splits."""
    if CACHE_PATH.exists():
        print(f"Loading cached dataset from {CACHE_PATH}...")
        data = np.load(CACHE_PATH)
        return {
            "train": (data["x_train"], data["y_train"]),
            "val": (data["x_val"], data["y_val"]),
            "test": (data["x_test"], data["y_test"]),
            "test_pos": (data["x_test_pos"], data["y_test_pos"]),
            "test_neg": (data["x_test_neg"], data["y_test_neg"]),
        }

    print("=" * 65)
    print("  Synthesizing Audio Dataset via Edge-TTS & Audio Augmentation")
    print("=" * 65)

    print(f"Generating positive train clips ({len(TRAIN_SPEAKERS)} speakers)...")
    train_pos_audio = await synthesize_partition(TRAIN_SPEAKERS, is_positive=True, max_base_per_speaker=4)
    print(f"  -> Generated {len(train_pos_audio)} positive train clips.")

    print(f"Generating negative train clips (distractors + speech)...")
    train_neg_audio = await synthesize_partition(TRAIN_SPEAKERS, is_positive=False, max_base_per_speaker=6)
    train_neg_audio.extend(generate_pure_noise_clips(len(train_pos_audio) // 3))
    print(f"  -> Generated {len(train_neg_audio)} negative train clips.")

    print(f"Generating validation clips ({len(VAL_SPEAKERS)} held-out speakers)...")
    val_pos_audio = await synthesize_partition(VAL_SPEAKERS, is_positive=True, max_base_per_speaker=3)
    val_neg_audio = await synthesize_partition(VAL_SPEAKERS, is_positive=False, max_base_per_speaker=4)
    val_neg_audio.extend(generate_pure_noise_clips(len(val_pos_audio) // 3))
    print(f"  -> Generated {len(val_pos_audio)} pos, {len(val_neg_audio)} neg validation clips.")

    print(f"Generating test clips ({len(TEST_SPEAKERS)} held-out speakers)...")
    test_pos_audio = await synthesize_partition(TEST_SPEAKERS, is_positive=True, max_base_per_speaker=3)
    test_neg_audio = await synthesize_partition(TEST_SPEAKERS, is_positive=False, max_base_per_speaker=4)
    test_neg_audio.extend(generate_pure_noise_clips(len(test_pos_audio) // 3))
    print(f"  -> Generated {len(test_pos_audio)} pos, {len(test_neg_audio)} neg test clips.")

    print("\nExtracting 16x96 embeddings via openWakeWord AudioFeatures frontend...")
    af = AudioFeatures(inference_framework="onnx")

    t0 = time.time()
    x_train_pos = extract_features(train_pos_audio, af)
    x_train_neg = extract_features(train_neg_audio, af)
    x_val_pos = extract_features(val_pos_audio, af)
    x_val_neg = extract_features(val_neg_audio, af)
    x_test_pos = extract_features(test_pos_audio, af)
    x_test_neg = extract_features(test_neg_audio, af)
    print(f"Feature extraction completed in {time.time() - t0:.2f} seconds.")

    x_train = np.concatenate([x_train_pos, x_train_neg], axis=0)
    y_train = np.concatenate([np.ones((len(x_train_pos), 1), dtype=np.float32), np.zeros((len(x_train_neg), 1), dtype=np.float32)], axis=0)

    x_val = np.concatenate([x_val_pos, x_val_neg], axis=0)
    y_val = np.concatenate([np.ones((len(x_val_pos), 1), dtype=np.float32), np.zeros((len(x_val_neg), 1), dtype=np.float32)], axis=0)

    x_test = np.concatenate([x_test_pos, x_test_neg], axis=0)
    y_test = np.concatenate([np.ones((len(x_test_pos), 1), dtype=np.float32), np.zeros((len(x_test_neg), 1), dtype=np.float32)], axis=0)

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        CACHE_PATH,
        x_train=x_train,
        y_train=y_train,
        x_val=x_val,
        y_val=y_val,
        x_test=x_test,
        y_test=y_test,
        x_test_pos=x_test_pos,
        y_test_pos=np.ones((len(x_test_pos), 1), dtype=np.float32),
        x_test_neg=x_test_neg,
        y_test_neg=np.zeros((len(x_test_neg), 1), dtype=np.float32),
    )
    print(f"Cached extracted features to {CACHE_PATH}")

    return {
        "train": (x_train, y_train),
        "val": (x_val, y_val),
        "test": (x_test, y_test),
        "test_pos": (x_test_pos, np.ones((len(x_test_pos), 1), dtype=np.float32)),
        "test_neg": (x_test_neg, np.zeros((len(x_test_neg), 1), dtype=np.float32)),
    }


def train_model(
    dataset: Dict[str, Tuple[np.ndarray, np.ndarray]],
    epochs: int = 25,
    batch_size: int = 64,
    lr: float = 0.001,
) -> nn.Module:
    """Train openWakeWord binary classifier with Adam optimizer."""
    x_train, y_train = dataset["train"]
    x_val, y_val = dataset["val"]

    train_ds = TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train))
    val_ds = TensorDataset(torch.from_numpy(x_val), torch.from_numpy(y_val))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    model = OpenWakeWordNet(input_shape=(16, 96), layer_dim=64, n_blocks=1, n_classes=1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    criterion = nn.BCELoss()

    print("\n" + "=" * 65)
    print("  Training openWakeWord Neural Classifier")
    print("=" * 65)
    print(f"Training samples: {len(x_train)} | Validation samples: {len(x_val)}")
    print(f"Architecture: Net(Linear(1536->64) -> LayerNorm -> ReLU -> FCNBlock(64->64) -> Linear(64->1) -> Sigmoid)")

    best_val_loss = float("inf")
    best_weights = model.state_dict()

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for bx, by in train_loader:
            optimizer.zero_grad()
            preds = model(bx)
            loss = criterion(preds, by)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(bx)

        train_loss = total_loss / len(x_train)

        # Validation
        model.eval()
        val_loss = 0.0
        val_preds_list = []
        val_targets_list = []
        with torch.no_grad():
            for vx, vy in val_loader:
                vpreds = model(vx)
                vloss = criterion(vpreds, vy)
                val_loss += vloss.item() * len(vx)
                val_preds_list.append(vpreds.numpy())
                val_targets_list.append(vy.numpy())

        val_loss = val_loss / len(x_val)
        val_preds_arr = np.concatenate(val_preds_list, axis=0)
        val_targets_arr = np.concatenate(val_targets_list, axis=0)

        # Compute metrics at default 0.5 threshold
        bin_preds = (val_preds_arr >= 0.5).astype(float)
        tp = np.sum((bin_preds == 1) & (val_targets_arr == 1))
        fn = np.sum((bin_preds == 0) & (val_targets_arr == 1))
        fp = np.sum((bin_preds == 1) & (val_targets_arr == 0))
        tn = np.sum((bin_preds == 0) & (val_targets_arr == 0))
        recall = tp / (tp + fn + 1e-8)
        fpr = fp / (fp + tn + 1e-8)

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_weights = model.state_dict().copy()

        if epoch % 5 == 0 or epoch == epochs:
            print(
                f"Epoch {epoch:02d}/{epochs:02d} | Train Loss: {train_loss:.4f} | "
                f"Val Loss: {val_loss:.4f} | Val Recall: {recall*100:.1f}% | Val FPR: {fpr*100:.2f}%"
            )

    model.load_state_dict(best_weights)
    print(f"\nTraining completed. Best validation loss: {best_val_loss:.4f}")
    return model


def export_to_onnx(model: nn.Module, output_path: Path) -> None:
    """Export trained PyTorch model to ONNX with input [1, 16, 96] and output [1, 1]."""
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
    print(f"Exported ONNX model successfully -> {output_path.resolve()}")


def verify_onnx_model(onnx_path: Path) -> None:
    """Verify exported ONNX model with ONNX Runtime and openWakeWord."""
    print("\n" + "=" * 65)
    print("  Validating ONNX Model Runtime Contracts")
    print("=" * 65)
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    inputs = sess.get_inputs()
    outputs = sess.get_outputs()

    print(f"ONNX Model File: {onnx_path.name} ({onnx_path.stat().st_size / 1024:.1f} KB)")
    print(f"Inputs: {[(i.name, i.shape, i.type) for i in inputs]}")
    print(f"Outputs: {[(o.name, o.shape, o.type) for o in outputs]}")

    assert len(inputs) == 1, "Expected exactly 1 input tensor"
    assert inputs[0].shape[1:] == [16, 96], f"Expected input shape [batch, 16, 96], got {inputs[0].shape}"
    assert len(outputs) == 1, "Expected exactly 1 output tensor"
    assert outputs[0].shape[1:] == [1], f"Expected output shape [batch, 1], got {outputs[0].shape}"

    # Verify deterministic inference
    dummy = np.random.randn(1, 16, 96).astype(np.float32)
    out1 = sess.run(None, {inputs[0].name: dummy})[0]
    out2 = sess.run(None, {inputs[0].name: dummy})[0]
    assert np.allclose(out1, out2), "Inference must be strictly deterministic"
    assert 0.0 <= out1[0, 0] <= 1.0, f"Confidence score must be in range [0, 1], got {out1[0, 0]}"
    print("ONNX Runtime validation passed! Input and output contracts strictly verified.")

    # Verify loading via openwakeword.Model
    oww = openwakeword.Model(wakeword_models=[str(onnx_path)], inference_framework="onnx")
    dummy_audio = np.zeros(1280, dtype=np.int16)
    preds = oww.predict(dummy_audio)
    print(f"openWakeWord Model.predict() verified: {preds}")
    print("Model is 100% compatible with openWakeWord!")


async def run_pipeline() -> None:
    dataset = await build_dataset()
    model = train_model(dataset)
    export_to_onnx(model, OUTPUT_MODEL_PATH)
    verify_onnx_model(OUTPUT_MODEL_PATH)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train custom 'Hey Addy' openWakeWord model.")
    parser.add_argument("--epochs", type=int, default=25, help="Number of training epochs")
    args = parser.parse_args()

    asyncio.run(run_pipeline())


if __name__ == "__main__":
    main()
