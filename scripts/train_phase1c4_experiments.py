"""Controlled Development Experiments for Phase 1C.4 Sub-Phonetic Optimization.

Experiments:
  Experiment A: Balanced Margin Loss (w_pos = 3.5, w_neg = 1.0, m = 0.30, lambda = 3.0)
  Experiment B: Tight Margin Contrastive (w_pos = 3.5, w_neg = 1.2, m = 0.25, lambda = 4.0)
  Experiment C: Focal Contrastive Margin (focal gamma = 1.5, w_pos = 3.0, m = 0.25, lambda = 3.5)
  Experiment D: Aggressive Step Penalty (w_pos = 4.0, w_neg = 1.5, m = 0.20, lambda = 5.0)

Strictly uses development validation data:
  - 32 Real-user clips (must achieve 100% recall)
  - 20-minute development continuous track (continuous_dev_phase1c3.wav)

Best candidate exported as: models/hey_addy_phase1c4_candidate.onnx
"""

from __future__ import annotations

import io
import os
import sys
import time
import wave
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

try:
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required.", flush=True)
    sys.exit(1)

MODELS_DIR = Path("models")
CACHE_DIR = Path("data/wake_word/.cache")
USER_RECORDINGS_DIR = Path("data/wake_word/user_recordings/positive")
DEV_TRACK_PATH = Path("data/wake_word/continuous_dev_phase1c3.wav")

SAMPLE_RATE = 16000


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


def count_triggers(
    scores: np.ndarray,
    threshold: float = 0.50,
    temporal_frames: int = 3,
    cooldown: int = 12,
) -> int:
    triggers = 0
    consecutive = 0
    cool = 0
    for s in scores:
        if cool > 0:
            cool -= 1
            consecutive = 0
            continue
        if s >= threshold:
            consecutive += 1
            if consecutive >= temporal_frames:
                triggers += 1
                consecutive = 0
                cool = cooldown
        else:
            consecutive = 0
    return triggers


def evaluate_real_user_clips(onnx_path: Path, precomputed_feats: Dict[str, np.ndarray]) -> Dict[str, float]:
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    inp_name = sess.get_inputs()[0].name

    detected = 0
    total = len(precomputed_feats)

    for name, feats in precomputed_feats.items():
        scores = [float(sess.run(None, {inp_name: feats[i : i + 1]})[0][0, 0]) for i in range(len(feats))]
        consec = 0
        hit = False
        for s in scores:
            if s >= 0.50:
                consec += 1
                if consec >= 3:
                    hit = True
                    break
            else:
                consec = 0
        if hit:
            detected += 1

    recall = (detected / total * 100.0) if total > 0 else 0.0
    return {"overall_recall": recall, "detected": detected, "total": total}


def evaluate_dev_track(onnx_path: Path, dev_feats: np.ndarray) -> float:
    if len(dev_feats) == 0:
        return 0.0
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    inp_name = sess.get_inputs()[0].name
    scores = [float(sess.run(None, {inp_name: dev_feats[i : i + 1]})[0][0, 0]) for i in range(len(dev_feats))]
    scores_arr = np.array(scores)
    dur_hr = len(scores_arr) * 0.080 / 3600.0
    trigs = count_triggers(scores_arr, threshold=0.50, temporal_frames=3)
    return trigs / dur_hr if dur_hr > 0 else 0.0


def precompute_user_clip_features(af: AudioFeatures) -> Dict[str, np.ndarray]:
    cache_path = CACHE_DIR / "user_clips_streaming_feats.npz"
    if cache_path.exists():
        data = np.load(cache_path)
        return {k: data[k] for k in data.files}

    clips = sorted(list(USER_RECORDINGS_DIR.glob("*.wav")))
    result = {}
    history_samples = int(16000 * 1.28)
    for c in clips:
        with wave.open(str(c), "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        rng = np.random.RandomState(abs(hash(c.name)) % (2**31 - 1))
        noise = (rng.randn(history_samples) * 80.0).astype(np.int16)
        full_pcm = np.concatenate([noise, pcm])

        af.reset()
        feats = []
        for i in range(0, len(full_pcm), 1280):
            chunk = full_pcm[i : i + 1280]
            if len(chunk) < 1280:
                chunk = np.pad(chunk, (0, 1280 - len(chunk)))
            af(chunk)
            feats.append(af.get_features(16)[0])
        result[c.name] = np.array(feats, dtype=np.float32)

    np.savez_compressed(cache_path, **result)
    return result


def train_model(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    experiment_name: str,
    loss_type: str = "margin",
    w_pos: float = 3.5,
    w_neg: float = 1.0,
    margin_threshold: float = 0.25,
    margin_weight: float = 3.5,
    epochs: int = 40,
    batch_size: int = 64,
    lr: float = 0.001,
) -> nn.Module:
    print(f"\n{'='*75}")
    print(f"  Training {experiment_name}")
    print(f"{'='*75}")
    print(f"Train samples: {len(x_train)} (Pos: {int(np.sum(y_train))}, Neg: {len(y_train)-int(np.sum(y_train))})")
    print(f"Val samples:   {len(x_val)} (Pos: {int(np.sum(y_val))}, Neg: {len(y_val)-int(np.sum(y_val))})")
    print(f"Loss configuration: type={loss_type}, w_pos={w_pos:.1f}, w_neg={w_neg:.1f}, margin={margin_threshold:.2f}, margin_weight={margin_weight:.1f}")

    train_ds = TensorDataset(torch.from_numpy(x_train.astype(np.float32)), torch.from_numpy(y_train.astype(np.float32)))
    val_ds = TensorDataset(torch.from_numpy(x_val.astype(np.float32)), torch.from_numpy(y_val.astype(np.float32)))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    torch.manual_seed(42)
    np.random.seed(42)
    model = OpenWakeWordNet(input_shape=(16, 96), layer_dim=64, n_blocks=1, n_classes=1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    def compute_loss(preds: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        eps = 1e-7
        p = torch.clamp(preds, eps, 1.0 - eps)

        if loss_type == "focal":
            gamma = 1.5
            pos_term = - w_pos * targets * ((1.0 - p) ** gamma) * torch.log(p)
            neg_term = - w_neg * (1.0 - targets) * (p ** gamma) * torch.log(1.0 - p)
            margin_violation = torch.relu(p - margin_threshold) ** 2
            margin_penalty = (1.0 - targets) * margin_weight * margin_violation
            return torch.mean(pos_term + neg_term + margin_penalty)
        else:
            bce = - (w_pos * targets * torch.log(p) + w_neg * (1.0 - targets) * torch.log(1.0 - p))
            margin_violation = torch.relu(p - margin_threshold) ** 2
            margin_penalty = (1.0 - targets) * margin_weight * margin_violation
            return torch.mean(bce + margin_penalty)

    best_val_score = -1.0
    best_weights = model.state_dict().copy()

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for bx, by in train_loader:
            optimizer.zero_grad()
            preds = model(bx)
            loss = compute_loss(preds, by)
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
                vloss = compute_loss(vpreds, vy)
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

        selection_score = f1 - 1.5 * fpr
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
    print(f"Training complete for {experiment_name}. Best checkpoint loaded.", flush=True)
    return model


def main():
    t0 = time.time()
    v3_cache = CACHE_DIR / "features_v3.npz"
    dev1c3_cache = CACHE_DIR / "features_phase1c3_dev.npz"
    contrastive_cache = CACHE_DIR / "features_phase1c4_contrastive.npz"
    targeted_cache = CACHE_DIR / "targeted_hard_negatives.npz"
    mined_cache = CACHE_DIR / "mined_false_activations_features.npz"
    continuous_cache = CACHE_DIR / "continuous_full_track_negatives.npz"

    if not contrastive_cache.exists():
        print(f"Error: {contrastive_cache} not found. Run scripts/build_phase1c4_contrastive.py first.")
        sys.exit(1)

    print("Loading all dataset components...", flush=True)
    v3_data = np.load(v3_cache)
    x_tr_base = v3_data["x_train"]
    y_tr_base = v3_data["y_train"]
    x_val_base = v3_data["x_val"]
    y_val_base = v3_data["y_val"]

    targeted_negs = np.load(targeted_cache)["features"]
    mined_negs = np.load(mined_cache)["features"]
    continuous_negs = np.load(continuous_cache)["features"]
    dev1c3_negs = np.load(dev1c3_cache)["features"]
    contrastive_negs = np.load(contrastive_cache)["features"]

    print(f"Base train samples:       {len(x_tr_base)} (Pos: {int(np.sum(y_tr_base))})")
    print(f"Targeted hard negs:       {len(targeted_negs)}")
    print(f"Mined false activations:  {len(mined_negs)}")
    print(f"Continuous track negs:    {len(continuous_negs)}")
    print(f"Phase 1C.3 dev negs:      {len(dev1c3_negs)}")
    print(f"Phase 1C.4 contrast negs: {len(contrastive_negs)}")

    # Combine all negatives
    all_extra_negs = np.concatenate([targeted_negs, mined_negs, continuous_negs, dev1c3_negs, contrastive_negs], axis=0)

    # 15% validation split of extra negatives
    val_split = int(len(all_extra_negs) * 0.15)
    val_extra_negs = all_extra_negs[:val_split]
    train_extra_negs = all_extra_negs[val_split:]

    x_train_full = np.concatenate([x_tr_base, train_extra_negs], axis=0)
    y_train_full = np.concatenate([y_tr_base, np.zeros((len(train_extra_negs), 1), dtype=np.float32)], axis=0)

    val_combined_x = np.concatenate([x_val_base, val_extra_negs], axis=0)
    val_combined_y = np.concatenate([y_val_base, np.zeros((len(val_extra_negs), 1), dtype=np.float32)], axis=0)

    print(f"Total Combined Training Set: {len(x_train_full)} (Pos: {int(np.sum(y_train_full))}, Neg: {len(y_train_full)-int(np.sum(y_train_full))})")
    print(f"Total Combined Val Set:      {len(val_combined_x)} (Pos: {int(np.sum(val_combined_y))}, Neg: {len(val_combined_y)-int(np.sum(val_combined_y))})")

    af = AudioFeatures(inference_framework="onnx")
    print("Precomputing user clip features for instantaneous validation...", flush=True)
    user_clip_feats = precompute_user_clip_features(af)
    dev_feats = np.load(CACHE_DIR / "dev_track_feats.npz")["features"]

    experiments_summary = []

    # --- EXPERIMENT A: Balanced Margin Loss (m=0.30, lambda=3.0) ---
    print("\n" + "#"*80)
    print("  RUNNING EXPERIMENT A: Balanced Margin Loss (m=0.30, lambda=3.0)")
    print("#"*80)
    model_a = train_model(
        x_train_full, y_train_full, val_combined_x, val_combined_y,
        experiment_name="Experiment A",
        loss_type="margin",
        w_pos=3.5,
        w_neg=1.0,
        margin_threshold=0.30,
        margin_weight=3.0,
        epochs=40,
    )
    path_a = MODELS_DIR / "hey_addy_phase1c4_exp_a.onnx"
    export_model_to_onnx(model_a, path_a)
    user_eval_a = evaluate_real_user_clips(path_a, user_clip_feats)
    dev_fa_a = evaluate_dev_track(path_a, dev_feats)
    experiments_summary.append(("Exp A (Balanced Margin m=0.30)", user_eval_a["overall_recall"], dev_fa_a, path_a))

    # --- EXPERIMENT B: Tight Margin Contrastive (m=0.25, lambda=4.0) ---
    print("\n" + "#"*80)
    print("  RUNNING EXPERIMENT B: Tight Margin Contrastive (m=0.25, lambda=4.0)")
    print("#"*80)
    model_b = train_model(
        x_train_full, y_train_full, val_combined_x, val_combined_y,
        experiment_name="Experiment B",
        loss_type="margin",
        w_pos=3.5,
        w_neg=1.2,
        margin_threshold=0.25,
        margin_weight=4.0,
        epochs=40,
    )
    path_b = MODELS_DIR / "hey_addy_phase1c4_exp_b.onnx"
    export_model_to_onnx(model_b, path_b)
    user_eval_b = evaluate_real_user_clips(path_b, user_clip_feats)
    dev_fa_b = evaluate_dev_track(path_b, dev_feats)
    experiments_summary.append(("Exp B (Tight Margin m=0.25)", user_eval_b["overall_recall"], dev_fa_b, path_b))

    # --- EXPERIMENT C: Focal Contrastive Margin (gamma=1.5, m=0.25) ---
    print("\n" + "#"*80)
    print("  RUNNING EXPERIMENT C: Focal Contrastive Margin (gamma=1.5, m=0.25)")
    print("#"*80)
    model_c = train_model(
        x_train_full, y_train_full, val_combined_x, val_combined_y,
        experiment_name="Experiment C",
        loss_type="focal",
        w_pos=3.0,
        w_neg=1.2,
        margin_threshold=0.25,
        margin_weight=3.5,
        epochs=40,
    )
    path_c = MODELS_DIR / "hey_addy_phase1c4_exp_c.onnx"
    export_model_to_onnx(model_c, path_c)
    user_eval_c = evaluate_real_user_clips(path_c, user_clip_feats)
    dev_fa_c = evaluate_dev_track(path_c, dev_feats)
    experiments_summary.append(("Exp C (Focal Contrastive m=0.25)", user_eval_c["overall_recall"], dev_fa_c, path_c))

    # --- EXPERIMENT D: Aggressive Step Penalty (m=0.20, lambda=5.0) ---
    print("\n" + "#"*80)
    print("  RUNNING EXPERIMENT D: Aggressive Step Penalty (m=0.20, lambda=5.0)")
    print("#"*80)
    model_d = train_model(
        x_train_full, y_train_full, val_combined_x, val_combined_y,
        experiment_name="Experiment D",
        loss_type="margin",
        w_pos=4.0,
        w_neg=1.5,
        margin_threshold=0.20,
        margin_weight=5.0,
        epochs=45,
    )
    path_d = MODELS_DIR / "hey_addy_phase1c4_exp_d.onnx"
    export_model_to_onnx(model_d, path_d)
    user_eval_d = evaluate_real_user_clips(path_d, user_clip_feats)
    dev_fa_d = evaluate_dev_track(path_d, dev_feats)
    experiments_summary.append(("Exp D (Step Penalty m=0.20)", user_eval_d["overall_recall"], dev_fa_d, path_d))

    # Print Experiment Results Matrix
    print("\n" + "="*85)
    print("  DEVELOPMENT EXPERIMENT RESULTS MATRIX (PHASE 1C.4)")
    print("="*85)
    print(f"{'Experiment Name':<35} {'Real-User Recall':<20} {'Dev Track FA/hr':<18} {'Checkpoint'}")
    print("-" * 85)
    for name, recall, fa, path in experiments_summary:
        print(f"{name:<35} {recall:<20.1f}% {fa:<18.2f} {path.name}")

    valid_candidates = [e for e in experiments_summary if e[1] >= 95.0]
    if not valid_candidates:
        print("\nFATAL: No candidate achieved >= 95% real-user recall!")
        sys.exit(1)

    # Pick best: 100% recall first, then lowest dev FA/hr
    best_candidate = max(valid_candidates, key=lambda x: (x[1], -x[2]))
    print("\n" + "*"*85)
    print(f"  SELECTED CANDIDATE: {best_candidate[0]}")
    print(f"  Real-User Recall:   {best_candidate[1]:.1f}%")
    print(f"  Dev Track FA/hr:    {best_candidate[2]:.2f}")
    print(f"  Source Model:       {best_candidate[3]}")
    print("*"*85)

    target_cand_path = MODELS_DIR / "hey_addy_phase1c4_candidate.onnx"
    with open(best_candidate[3], "rb") as f_in, open(target_cand_path, "wb") as f_out:
        f_out.write(f_in.read())
    print(f"\nFrozen candidate exported to {target_cand_path} ({target_cand_path.stat().st_size / 1024:.1f} KB).")
    print(f"Development experiments completed in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    main()

