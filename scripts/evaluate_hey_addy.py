"""Phase 1C Comprehensive Offline Evaluation Script for 'Hey Addy' Wake-Word Model.

Evaluates:
1. Synthetic held-out test dataset across thresholds [0.40 - 0.70]
2. Real user positive recordings broken down by condition:
   - Normal voice
   - Quiet voice
   - Loud voice
   - Fast speech (+25%)
   - Slow speech
   - Distance near (<0.5m)
   - Distance far (1.5-2m)
   - Noisy background
3. Phonetic distractor rejection and max activation score:
   - Suffix 'Addy' alone (without 'Hey')
   - Phonetic neighbors ('Heavy', 'Headache', 'Hey Abby', 'Hey Eddie', 'Hey Andy', 'Hey Buddy', 'Daddy', 'Ready')
4. Continuous Audio Evaluation across 2.0 Hours of unattended audio:
   - continuous_ambient_noise.wav (0.5 hr)
   - continuous_conversation.wav (0.5 hr)
   - continuous_podcast_media.wav (0.5 hr)
   - continuous_phonetic_distractors.wav (0.5 hr)
   Measures false activations per hour (FA/hr) for single-frame, 2-frame, and 3-frame temporal verification.
5. Hardware performance benchmarks (load time, inference latency, CPU, RAM)
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import wave
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import psutil

try:
    import onnxruntime as ort
except ImportError:
    print("Error: onnxruntime is required.", flush=True)
    sys.exit(1)

try:
    import openwakeword
    from openwakeword.utils import AudioFeatures
except ImportError:
    print("Error: openwakeword is required.", flush=True)
    sys.exit(1)

MODEL_PATH = Path("models/hey_addy.onnx")
CACHE_PATH = Path("data/wake_word/.cache/features.npz")
USER_RECORDINGS_DIR = Path("data/wake_word/user_recordings")
CONTINUOUS_DIR = Path("data/wake_word/continuous")
CONTINUOUS_SCORES_CACHE = Path("data/wake_word/.cache/continuous_scores.npz")

THRESHOLDS = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]


def measure_model_load_time(model_path: Path, runs: int = 10) -> Tuple[float, ort.InferenceSession]:
    durations = []
    sess = None
    for _ in range(runs):
        t0 = time.perf_counter()
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        sess = ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        durations.append(time.perf_counter() - t0)
    avg_load_ms = (sum(durations) / len(durations)) * 1000.0
    return avg_load_ms, sess


def measure_inference_latency(sess: ort.InferenceSession, runs: int = 1000) -> Dict[str, float]:
    input_name = sess.get_inputs()[0].name
    dummy_input = np.random.randn(1, 16, 96).astype(np.float32)

    for _ in range(50):
        sess.run(None, {input_name: dummy_input})

    latencies_ms = []
    for _ in range(runs):
        t0 = time.perf_counter()
        sess.run(None, {input_name: dummy_input})
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "avg_ms": float(np.mean(latencies_ms)),
        "min_ms": float(np.min(latencies_ms)),
        "max_ms": float(np.max(latencies_ms)),
        "p95_ms": float(np.percentile(latencies_ms, 95)),
    }


def measure_system_resource_usage(sess: ort.InferenceSession, duration_sec: float = 3.0) -> Dict[str, float]:
    process = psutil.Process(os.getpid())
    input_name = sess.get_inputs()[0].name
    dummy_input = np.random.randn(1, 16, 96).astype(np.float32)

    process.cpu_percent(interval=None)
    start_ram_mb = process.memory_info().rss / (1024 * 1024)

    start_time = time.time()
    while time.time() - start_time < duration_sec:
        t0 = time.perf_counter()
        sess.run(None, {input_name: dummy_input})
        elapsed = time.perf_counter() - t0
        time.sleep(max(0.0, 0.080 - elapsed))

    measured_cpu_pct = process.cpu_percent(interval=None)
    measured_ram_mb = process.memory_info().rss / (1024 * 1024)

    return {
        "cpu_percent": float(measured_cpu_pct),
        "ram_rss_mb": float(measured_ram_mb),
        "ram_delta_mb": float(measured_ram_mb - start_ram_mb),
    }


def load_wav_file(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        pcm = np.frombuffer(frames, dtype=np.int16)
        if wf.getnchannels() > 1:
            pcm = pcm[:: wf.getnchannels()]
    return pcm


def evaluate_feature_matrix(
    sess: ort.InferenceSession,
    x: np.ndarray,
    y: np.ndarray,
    name: str,
) -> Dict[float, Dict[str, float]]:
    input_name = sess.get_inputs()[0].name
    preds = [float(sess.run(None, {input_name: sample[None, :]})[0][0, 0]) for sample in x]
    preds = np.array(preds)
    targets = y.flatten()

    results = {}
    print(f"\n--- {name} (N = {len(x)} samples: {int(np.sum(targets))} Pos, {int(len(targets) - np.sum(targets))} Neg) ---", flush=True)
    print(f"{'Threshold':<11}{'TP':<6}{'FN':<6}{'TN':<6}{'FP':<6}{'Recall':<10}{'Precision':<12}{'FPR':<8}", flush=True)
    print("-" * 65, flush=True)

    for th in THRESHOLDS:
        bin_preds = (preds >= th).astype(int)
        tp = int(np.sum((bin_preds == 1) & (targets == 1)))
        fn = int(np.sum((bin_preds == 0) & (targets == 1)))
        tn = int(np.sum((bin_preds == 0) & (targets == 0)))
        fp = int(np.sum((bin_preds == 1) & (targets == 0)))

        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

        results[th] = {
            "tp": tp,
            "fn": fn,
            "tn": tn,
            "fp": fp,
            "recall": recall,
            "precision": precision,
            "fpr": fpr,
        }
        print(f"{th:<11.2f}{tp:<6}{fn:<6}{tn:<6}{fp:<6}{recall*100:<9.1f}%{precision*100:<11.1f}%{fpr*100:<7.2f}%", flush=True)

    return results


def evaluate_audio_files_streaming(
    sess: ort.InferenceSession,
    preprocessor: AudioFeatures,
    files: List[Path],
    threshold: float,
    temporal_verification_frames: int = 1,
    prepend_history_sec: float = 1.28,
) -> List[Tuple[str, float, bool]]:
    """Simulate real 80ms streaming evaluation for audio files with temporal verification."""
    input_name = sess.get_inputs()[0].name
    results = []

    history_samples = int(16000 * prepend_history_sec)
    rng = np.random.RandomState(42)

    for f in files:
        pcm = load_wav_file(f)
        if history_samples > 0:
            noise = (rng.randn(history_samples) * 30.0).astype(np.int16)
            pcm = np.concatenate([noise, pcm])

        preprocessor.reset()
        max_score = 0.0
        detected = False
        consecutive_hits = 0

        # Feed 1280 samples (80ms) per step
        for i in range(0, len(pcm), 1280):
            chunk = pcm[i : i + 1280]
            if len(chunk) < 1280:
                chunk = np.pad(chunk, (0, 1280 - len(chunk)))
            preprocessor(chunk)
            feats = preprocessor.get_features(16)
            out = float(sess.run(None, {input_name: feats})[0][0, 0])
            if out > max_score:
                max_score = out

            if out >= threshold:
                consecutive_hits += 1
                if consecutive_hits >= temporal_verification_frames:
                    detected = True
            else:
                consecutive_hits = 0

        results.append((f.name, max_score, detected))

    return results


def extract_continuous_scores(
    sess: ort.InferenceSession,
    preprocessor: AudioFeatures,
    wav_path: Path,
) -> np.ndarray:
    """Stream an entire continuous WAV file ONCE and extract prediction scores for every 80ms frame."""
    input_name = sess.get_inputs()[0].name
    pcm = load_wav_file(wav_path)
    preprocessor.reset()

    scores = []
    total_chunks = len(pcm) // 1280
    t0 = time.time()

    for i in range(0, len(pcm), 1280):
        chunk = pcm[i : i + 1280]
        if len(chunk) < 1280:
            chunk = np.pad(chunk, (0, 1280 - len(chunk)))
        preprocessor(chunk)
        feats = preprocessor.get_features(16)
        score = float(sess.run(None, {input_name: feats})[0][0, 0])
        scores.append(score)

    elapsed = time.time() - t0
    audio_dur = len(pcm) / 16000.0
    print(f"    Extracted {len(scores)} frames from {wav_path.name} ({audio_dur/60:.1f} min audio in {elapsed:.1f}s, {elapsed/audio_dur*100:.1f}% realtime)", flush=True)
    return np.array(scores, dtype=np.float32)


def count_triggers_from_scores(
    scores: np.ndarray,
    threshold: float,
    temporal_verification_frames: int = 1,
    cooldown_frames: int = 12,
) -> int:
    """Fast trigger count with refractory cooldown over precomputed scores."""
    triggers = 0
    consecutive_hits = 0
    cooldown = 0

    for s in scores:
        if cooldown > 0:
            cooldown -= 1
            consecutive_hits = 0
            continue

        if s >= threshold:
            consecutive_hits += 1
            if consecutive_hits >= temporal_verification_frames:
                triggers += 1
                consecutive_hits = 0
                cooldown = cooldown_frames
        else:
            consecutive_hits = 0

    return triggers


def run_full_evaluation() -> None:
    if not MODEL_PATH.exists():
        print(f"Error: Model not found at {MODEL_PATH}", flush=True)
        sys.exit(1)

    print("=" * 80, flush=True)
    print("  Phase 1C Comprehensive Wake-Word Robustness & Quality Evaluation", flush=True)
    print("=" * 80, flush=True)
    print(f"Model: {MODEL_PATH.resolve()} ({MODEL_PATH.stat().st_size / 1024:.1f} KB)", flush=True)

    # 1. Hardware Performance Benchmarks
    avg_load_ms, sess = measure_model_load_time(MODEL_PATH)
    latency_stats = measure_inference_latency(sess, runs=1000)
    system_stats = measure_system_resource_usage(sess, duration_sec=3.0)

    print(f"\n[Hardware Performance Benchmarks (Measured)]", flush=True)
    print(f"  Model Load Time:       {avg_load_ms:.2f} ms", flush=True)
    print(f"  Avg Inference Latency: {latency_stats['avg_ms']:.3f} ms ({latency_stats['avg_ms']*1000:.1f} µs)", flush=True)
    print(f"  Min Inference Latency: {latency_stats['min_ms']:.3f} ms", flush=True)
    print(f"  Max Inference Latency: {latency_stats['max_ms']:.3f} ms", flush=True)
    print(f"  P95 Inference Latency: {latency_stats['p95_ms']:.3f} ms", flush=True)
    print(f"  Streaming CPU Usage:   {system_stats['cpu_percent']:.1f}%", flush=True)
    print(f"  RAM Usage (RSS):       {system_stats['ram_rss_mb']:.1f} MB", flush=True)

    # 2. Synthetic Test Set Evaluation
    if CACHE_PATH.exists():
        data = np.load(CACHE_PATH)
        x_synth = data["x_test"]
        y_synth = data["y_test"]
        synth_results = evaluate_feature_matrix(sess, x_synth, y_synth, "Synthetic Held-Out Test Set (Unseen Speakers)")
    else:
        synth_results = {}

    # 3. Real User Audio Files Discovery
    pos_dir = USER_RECORDINGS_DIR / "positive"
    neg_dir = USER_RECORDINGS_DIR / "distractor"
    noise_dir = USER_RECORDINGS_DIR / "noise"

    pos_files = list(pos_dir.glob("*.wav")) if pos_dir.exists() else []
    neg_files = list(neg_dir.glob("*.wav")) if neg_dir.exists() else []
    noise_files = list(noise_dir.glob("*.wav")) if noise_dir.exists() else []

    print(f"\n[Real Dataset Discovery]", flush=True)
    print(f"  User Positive Clips:   {len(pos_files)}", flush=True)
    print(f"  User Distractor Clips: {len(neg_files)}", flush=True)
    print(f"  Room Noise Clips:      {len(noise_files)}", flush=True)

    af = AudioFeatures(inference_framework="onnx")

    # 4. Detailed Condition Breakdown on Real User Positive Audio
    print("\n" + "=" * 80, flush=True)
    print("  Real User Positive Recordings: Condition Breakdown (Threshold 0.50, Temporal = 2 frames)", flush=True)
    print("=" * 80, flush=True)
    pos_eval = evaluate_audio_files_streaming(sess, af, pos_files, threshold=0.50, temporal_verification_frames=2)

    condition_groups: Dict[str, List[Tuple[str, float, bool]]] = {}
    for fname, score, det in pos_eval:
        cond = "other"
        for c in ["normal", "quiet", "loud", "fast", "slow", "distance_near", "distance_far", "noisy_background", "mic_"]:
            if c in fname:
                cond = c.replace("_", "")
                break
        condition_groups.setdefault(cond, []).append((fname, score, det))

    print(f"{'Condition':<20}{'Total':<8}{'Detected':<10}{'Recall':<10}{'Avg Max Score'}", flush=True)
    print("-" * 65, flush=True)
    for cond, items in sorted(condition_groups.items()):
        total = len(items)
        dets = sum(1 for _, _, d in items if d)
        rec = (dets / total) * 100 if total > 0 else 0.0
        avg_c = sum(s for _, s, _ in items) / total if total > 0 else 0.0
        print(f"{cond:<20}{total:<8}{dets:<10}{rec:<9.1f}%{avg_c:.4f}", flush=True)

    # 5. Phonetic Distractor Analysis
    print("\n" + "=" * 80, flush=True)
    print("  Phonetic Distractor Rejection (Threshold 0.50, Temporal = 2 frames)", flush=True)
    print("=" * 80, flush=True)
    neg_eval = evaluate_audio_files_streaming(sess, af, neg_files, threshold=0.50, temporal_verification_frames=2)

    distractor_groups: Dict[str, List[Tuple[str, float, bool]]] = {}
    for fname, score, det in neg_eval:
        label = "generic_speech"
        for dist in ["addy", "daddy", "ready", "heavy", "headache", "hey_abby", "hey_eddie", "hey_andy", "hey_buddy"]:
            if dist in fname.lower():
                label = dist
                break
        distractor_groups.setdefault(label, []).append((fname, score, det))

    print(f"{'Distractor Phrase':<22}{'Total':<8}{'Rejected':<10}{'Rejection Rate':<16}{'Max Score'}", flush=True)
    print("-" * 65, flush=True)
    for dist, items in sorted(distractor_groups.items()):
        total = len(items)
        rejs = sum(1 for _, _, d in items if not d)
        rej_rate = (rejs / total) * 100 if total > 0 else 0.0
        max_s = max(s for _, s, _ in items) if items else 0.0
        print(f"{dist:<22}{total:<8}{rejs:<10}{rej_rate:<15.1f}%{max_s:.4f}", flush=True)

    # 6. Continuous Audio Benchmark Across 2.0 Hours
    print("\n" + "=" * 80, flush=True)
    print("  Continuous Unattended Audio Benchmark (4 Tracks x 30 min = 2.0 Hours Total)", flush=True)
    print("=" * 80, flush=True)
    cont_files = sorted(CONTINUOUS_DIR.glob("*.wav")) if CONTINUOUS_DIR.exists() else []

    if cont_files:
        print(f"Found {len(cont_files)} continuous audio files in {CONTINUOUS_DIR}:", flush=True)
        cached_scores = {}
        CONTINUOUS_SCORES_CACHE.parent.mkdir(parents=True, exist_ok=True)
        if CONTINUOUS_SCORES_CACHE.exists():
            try:
                data = np.load(CONTINUOUS_SCORES_CACHE)
                for cf in cont_files:
                    if cf.stem in data:
                        cached_scores[cf.stem] = data[cf.stem]
            except Exception:
                cached_scores = {}

        # Extract features for any missing tracks
        need_cache_save = False
        for cf in cont_files:
            if cf.stem not in cached_scores:
                print(f"  Streaming & precomputing scores for: {cf.name} ...", flush=True)
                cached_scores[cf.stem] = extract_continuous_scores(sess, af, cf)
                need_cache_save = True
            else:
                dur_m = len(cached_scores[cf.stem]) * 0.080 / 60.0
                print(f"  Loaded cached scores for: {cf.name} ({dur_m:.1f} min)", flush=True)

        if need_cache_save:
            np.savez_compressed(CONTINUOUS_SCORES_CACHE, **cached_scores)
            print("  Continuous scores cached to disk.", flush=True)

        # Threshold sweep across temporal verification configs
        print("\n" + "-" * 80, flush=True)
        print("  Continuous Audio False Activations Sweep Table", flush=True)
        print("-" * 80, flush=True)
        print(f"{'Temporal Mode':<18}{'Threshold':<11}{'Total Audio':<14}{'Triggers':<10}{'FA / Hour'}", flush=True)
        print("-" * 65, flush=True)

        total_audio_sec = sum(len(scores) * 0.080 for scores in cached_scores.values())
        total_audio_hr = total_audio_sec / 3600.0

        for temp_frames, label in [(1, "1 frame (0ms)"), (2, "2 frames (80ms)"), (3, "3 frames (160ms)")]:
            for th in [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]:
                tot_trig = 0
                for scores in cached_scores.values():
                    tot_trig += count_triggers_from_scores(scores, threshold=th, temporal_verification_frames=temp_frames)
                fa_rate = tot_trig / total_audio_hr if total_audio_hr > 0 else 0.0
                print(f"{label:<18}{th:<11.2f}{total_audio_hr:<14.2f}h{tot_trig:<10}{fa_rate:.2f} FA/hr", flush=True)

        # Track-by-track breakdown at recommended operating point (threshold=0.50 and 0.55, temporal=2 and temporal=3)
        print("\n" + "-" * 80, flush=True)
        print("  Track-by-Track Breakdown (Threshold 0.50 & 0.55, Temporal=2 and Temporal=3)", flush=True)
        print("-" * 80, flush=True)
        print(f"{'Track Name':<32}{'Dur':<7}{'T=2@0.50':<12}{'T=3@0.50':<12}{'T=2@0.55':<12}{'T=3@0.55'}", flush=True)
        print("-" * 80, flush=True)
        for cf in cont_files:
            sc = cached_scores[cf.stem]
            dur_m = len(sc) * 0.080 / 60.0
            dur_h = dur_m / 60.0
            t2_50 = count_triggers_from_scores(sc, threshold=0.50, temporal_verification_frames=2) / dur_h
            t3_50 = count_triggers_from_scores(sc, threshold=0.50, temporal_verification_frames=3) / dur_h
            t2_55 = count_triggers_from_scores(sc, threshold=0.55, temporal_verification_frames=2) / dur_h
            t3_55 = count_triggers_from_scores(sc, threshold=0.55, temporal_verification_frames=3) / dur_h
            print(f"{cf.name:<32}{dur_m:<6.1f}m{t2_50:<12.2f}{t3_50:<12.2f}{t2_55:<12.2f}{t3_55:.2f}", flush=True)

    # 7. Final Phase 1C Assessment
    normal_voice_items = [item for cond, items in condition_groups.items() if cond == "normal" for item in items]
    normal_recall = (sum(1 for _, _, d in normal_voice_items if d) / len(normal_voice_items) * 100) if normal_voice_items else 0.0
    fast_voice_items = [item for cond, items in condition_groups.items() if cond == "fast" for item in items]
    fast_recall = (sum(1 for _, _, d in fast_voice_items if d) / len(fast_voice_items) * 100) if fast_voice_items else 0.0
    far_voice_items = [item for cond, items in condition_groups.items() if cond == "distancefar" for item in items]
    far_recall = (sum(1 for _, _, d in far_voice_items if d) / len(far_voice_items) * 100) if far_voice_items else 0.0

    print("\n" + "=" * 80, flush=True)
    print("  Phase 1C Quality Assessment & Threshold Recommendation", flush=True)
    print("=" * 80, flush=True)
    print(f"Normal Voice Recall (target >= 95%):       {normal_recall:.1f}%", flush=True)
    print(f"Fast Speech Recall (+25%, Phase 1B: 0%):    {fast_recall:.1f}%", flush=True)
    print(f"Far-Field Speech Recall (1.5-2m, 1B: 3.3%): {far_recall:.1f}%", flush=True)
    print(f"Synthetic Held-Out Recall (0.50):           {synth_results.get(0.50, {}).get('recall', 0)*100:.1f}%", flush=True)
    print(f"Synthetic Distractor FPR (0.50):            {synth_results.get(0.50, {}).get('fpr', 0)*100:.2f}%", flush=True)


def main() -> None:
    run_full_evaluation()


if __name__ == "__main__":
    main()
