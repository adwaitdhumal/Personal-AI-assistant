"""Phase 1C.1 Extended Validation & Comprehensive Evaluation for 'Hey Addy' Wake-Word Model.

Validation Scope:
1. Hardware Performance Benchmarks (Model Load Time, Inference Latency, CPU %, RAM RSS)
2. Synthetic Held-Out Test Set (Unseen Speakers, N = 1,392) across thresholds [0.40 - 0.70]
3. Real User Positive Recordings (32 clips across 8 acoustic conditions + physical mic transfers)
4. Focused Phonetic Distractor Analysis (335 clips across 19 phonetic categories):
   - Suffix alone ("Addy", "Daddy", "Ready", "Teddy", "Freddy", "Danny", "Maddie", "Betty")
   - Acoustic neighbors without prefix ("Heavy", "Headache")
   - Prefix + Neighbor pairs ("Hey Abby", "Hey Eddie", "Hey Andy", "Hey Buddy", "Hey Daddy",
     "Hey Teddy", "Hey Freddy", "Hey Danny", "Hey Matty", "Hey Patty", "Hey Betty")
   - Full distribution metrics (Min, Mean, Median, P95, Max score) and multi-frame rejection rates
5. Extended Continuous 4.0-Hour Unattended Audio Benchmark (180,000 80ms chunks / 14,400s):
   - continuous_ambient_noise.wav (60 min)
   - continuous_conversation.wav (60 min)
   - continuous_podcast_media.wav (60 min)
   - continuous_phonetic_distractors.wav (60 min)
   - Threshold sweep [0.40 - 0.70] across Temporal = 1 frame, 2 frames, and 3 frames
   - Track-by-track breakdown and comparative analysis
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
FOCUSED_DISTRACTORS_DIR = Path("data/wake_word/focused_distractors")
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
    input_name = sess.get_inputs()[0].name
    results = []
    history_samples = int(16000 * prepend_history_sec)

    for f in files:
        pcm = load_wav_file(f)
        if history_samples > 0:
            # Consistent ambient noise history (~-45 dBFS)
            rng_file = np.random.RandomState(abs(hash(f.name)) % (2**31 - 1))
            noise = (rng_file.randn(history_samples) * 80.0).astype(np.int16)
            pcm = np.concatenate([noise, pcm])

        preprocessor.reset()
        max_score = 0.0
        detected = False
        consecutive_hits = 0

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


def extract_clip_streaming_scores(
    sess: ort.InferenceSession,
    preprocessor: AudioFeatures,
    file_path: Path,
    prepend_history_sec: float = 1.28,
) -> Tuple[str, List[float]]:
    input_name = sess.get_inputs()[0].name
    pcm = load_wav_file(file_path)
    history_samples = int(16000 * prepend_history_sec)
    if history_samples > 0:
        rng = np.random.RandomState(abs(hash(file_path.name)) % (2**31 - 1))
        noise = (rng.randn(history_samples) * 80.0).astype(np.int16)
        pcm = np.concatenate([noise, pcm])

    preprocessor.reset()
    scores = []
    for i in range(0, len(pcm), 1280):
        chunk = pcm[i : i + 1280]
        if len(chunk) < 1280:
            chunk = np.pad(chunk, (0, 1280 - len(chunk)))
        preprocessor(chunk)
        feats = preprocessor.get_features(16)
        s = float(sess.run(None, {input_name: feats})[0][0, 0])
        scores.append(s)
    return file_path.name, scores


def extract_continuous_scores(
    sess: ort.InferenceSession,
    preprocessor: AudioFeatures,
    wav_path: Path,
) -> np.ndarray:
    input_name = sess.get_inputs()[0].name
    pcm = load_wav_file(wav_path)
    preprocessor.reset()

    scores = []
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


def check_clip_triggered(
    scores: List[float],
    threshold: float,
    temporal_verification_frames: int = 1,
) -> bool:
    consecutive_hits = 0
    for s in scores:
        if s >= threshold:
            consecutive_hits += 1
            if consecutive_hits >= temporal_verification_frames:
                return True
        else:
            consecutive_hits = 0
    return False


def run_full_evaluation(
    model_path: Path = MODEL_PATH,
    scores_cache_path: Path | None = None,
) -> None:
    if not model_path.exists():
        print(f"Error: Model not found at {model_path}", flush=True)
        sys.exit(1)

    if scores_cache_path is None:
        if model_path == MODEL_PATH:
            scores_cache_path = CONTINUOUS_SCORES_CACHE
        else:
            scores_cache_path = Path(f"data/wake_word/.cache/continuous_scores_{model_path.stem}.npz")

    print("=" * 80, flush=True)
    print("  Phase 1C.1/1C.2 Extended Validation: Wake-Word Robustness & Distractors", flush=True)
    print("=" * 80, flush=True)
    print(f"Model: {model_path.resolve()} ({model_path.stat().st_size / 1024:.1f} KB)", flush=True)

    # 1. Hardware Performance Benchmarks
    avg_load_ms, sess = measure_model_load_time(model_path)
    latency_stats = measure_inference_latency(sess, runs=1000)
    system_stats = measure_system_resource_usage(sess, duration_sec=3.0)

    print(f"\n[1. Hardware Performance Benchmarks (Host Machine)]", flush=True)
    print(f"  Model Load Time:       {avg_load_ms:.2f} ms", flush=True)
    print(f"  Avg Inference Latency: {latency_stats['avg_ms']:.3f} ms ({latency_stats['avg_ms']*1000:.1f} µs)", flush=True)
    print(f"  Min Inference Latency: {latency_stats['min_ms']:.3f} ms", flush=True)
    print(f"  Max Inference Latency: {latency_stats['max_ms']:.3f} ms", flush=True)
    print(f"  P95 Inference Latency: {latency_stats['p95_ms']:.3f} ms", flush=True)
    print(f"  Streaming CPU Usage:   {system_stats['cpu_percent']:.1f}%", flush=True)
    print(f"  RAM Usage (RSS):       {system_stats['ram_rss_mb']:.1f} MB", flush=True)

    # 2. Synthetic Test Set Evaluation
    print(f"\n[2. Synthetic Held-Out Test Set (Unseen Speakers)]", flush=True)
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
    focused_files = list(FOCUSED_DISTRACTORS_DIR.glob("*.wav")) if FOCUSED_DISTRACTORS_DIR.exists() else []

    print(f"\n[3. Dataset Inventory for Extended Validation]", flush=True)
    print(f"  User Positive Clips:             {len(pos_files)}", flush=True)
    print(f"  User Negative/Distractor Clips:  {len(neg_files)}", flush=True)
    print(f"  Focused Synthetic Distractor Clips:{len(focused_files)}", flush=True)
    print(f"  Room Noise Clips:                {len(noise_files)}", flush=True)
    print(f"  Total Distractor Clips to test:  {len(neg_files) + len(focused_files)}", flush=True)

    af = AudioFeatures(inference_framework="onnx")

    # 4. Detailed Condition Breakdown on Real User Positive Audio
    print("\n" + "=" * 80, flush=True)
    print("  [4. Real User Positive Audio: Acoustic Condition Breakdown]", flush=True)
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

    # 5. Focused Phonetic Distractor Analysis
    print("\n" + "=" * 80, flush=True)
    print("  [5. Focused Phonetic Distractor Testing across 335 Discrete Clips]", flush=True)
    print("=" * 80, flush=True)

    all_distractor_files = neg_files + focused_files
    print(f"Extracting scores across {len(all_distractor_files)} phonetic distractor clips...", flush=True)

    clip_scores: List[Tuple[str, str, List[float]]] = []
    # Classify each distractor into granular phonetic categories
    categories = [
        ("addy_alone", ["addy", "user_addy", "mic_user_addy"]),
        ("daddy_alone", ["daddy", "user_daddy", "mic_user_daddy"]),
        ("ready_alone", ["ready", "user_ready", "mic_user_ready"]),
        ("teddy_alone", ["teddy"]),
        ("freddy_alone", ["freddy"]),
        ("danny_alone", ["danny"]),
        ("maddie_alone", ["maddie"]),
        ("betty_alone", ["betty"]),
        ("heavy_alone", ["heavy", "user_heavy", "mic_user_heavy"]),
        ("headache_alone", ["headache", "user_headache", "mic_user_headache"]),
        ("hey_abby", ["hey_abby"]),
        ("hey_eddie", ["hey_eddie"]),
        ("hey_andy", ["hey_andy"]),
        ("hey_buddy", ["hey_buddy"]),
        ("hey_daddy", ["hey_daddy"]),
        ("hey_teddy", ["hey_teddy"]),
        ("hey_freddy", ["hey_freddy"]),
        ("hey_danny", ["hey_danny"]),
        ("hey_matty", ["hey_matty"]),
        ("hey_patty", ["hey_patty"]),
        ("hey_betty", ["hey_betty"]),
        ("voice_assistants", ["hey_google", "hey_siri"]),
    ]

    for f in all_distractor_files:
        fn_lower = f.name.lower()
        matched_cat = "other_distractor"
        for cat_name, patterns in categories:
            if any(p in fn_lower for p in patterns):
                matched_cat = cat_name
                break
        _, scores = extract_clip_streaming_scores(sess, af, f)
        clip_scores.append((f.name, matched_cat, scores))

    # Compute detailed statistics per distractor category
    print(f"\n{'Category':<20}{'Clips':<7}{'Mean':<8}{'Med':<8}{'P95':<8}{'Max':<8}{'Rej T=1@0.50':<15}{'Rej T=2@0.50':<15}{'Rej T=3@0.50'}", flush=True)
    print("-" * 98, flush=True)

    cat_grouped: Dict[str, List[Tuple[str, List[float]]]] = {}
    for fn, cat, scs in clip_scores:
        cat_grouped.setdefault(cat, []).append((fn, scs))

    for cat_name in sorted(cat_grouped.keys()):
        items = cat_grouped[cat_name]
        all_maxes = [max(scs) for _, scs in items]
        mean_s = float(np.mean(all_maxes))
        med_s = float(np.median(all_maxes))
        p95_s = float(np.percentile(all_maxes, 95))
        max_s = float(np.max(all_maxes))

        # Rejection rates under different temporal verification settings
        t1_rejs = sum(1 for _, scs in items if not check_clip_triggered(scs, threshold=0.50, temporal_verification_frames=1))
        t2_rejs = sum(1 for _, scs in items if not check_clip_triggered(scs, threshold=0.50, temporal_verification_frames=2))
        t3_rejs = sum(1 for _, scs in items if not check_clip_triggered(scs, threshold=0.50, temporal_verification_frames=3))

        t1_rate = (t1_rejs / len(items)) * 100.0
        t2_rate = (t2_rejs / len(items)) * 100.0
        t3_rate = (t3_rejs / len(items)) * 100.0

        print(f"{cat_name:<20}{len(items):<7}{mean_s:<8.3f}{med_s:<8.3f}{p95_s:<8.3f}{max_s:<8.3f}{t1_rate:<14.1f}%{t2_rate:<14.1f}%{t3_rate:<14.1f}%", flush=True)

    # 6. Extended Continuous Audio Benchmark Across 4.0 Hours
    print("\n" + "=" * 80, flush=True)
    print("  [6. Extended Continuous Unattended Audio Benchmark (4 Tracks x 60 min = 4.0 Hours)]", flush=True)
    print("=" * 80, flush=True)

    cont_files = sorted(CONTINUOUS_DIR.glob("*.wav")) if CONTINUOUS_DIR.exists() else []

    if cont_files:
        print(f"Found {len(cont_files)} continuous audio files in {CONTINUOUS_DIR}:", flush=True)
        cached_scores = {}
        scores_cache_path.parent.mkdir(parents=True, exist_ok=True)
        if scores_cache_path.exists():
            try:
                data = np.load(scores_cache_path)
                for cf in cont_files:
                    if cf.stem in data:
                        cached_scores[cf.stem] = data[cf.stem]
            except Exception:
                cached_scores = {}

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
            np.savez_compressed(scores_cache_path, **cached_scores)
            print("  Continuous scores cached to disk.", flush=True)

        total_audio_sec = sum(len(scores) * 0.080 for scores in cached_scores.values())
        total_audio_hr = total_audio_sec / 3600.0

        print("\n" + "-" * 80, flush=True)
        print("  Continuous Audio False Activations Sweep Table (4.0 Hours)", flush=True)
        print("-" * 80, flush=True)
        print(f"{'Temporal Mode':<18}{'Threshold':<11}{'Total Audio':<14}{'Triggers':<10}{'FA / Hour'}", flush=True)
        print("-" * 65, flush=True)

        for temp_frames, label in [(1, "1 frame (0ms)"), (2, "2 frames (80ms)"), (3, "3 frames (160ms)")]:
            for th in [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]:
                tot_trig = 0
                for scores in cached_scores.values():
                    tot_trig += count_triggers_from_scores(scores, threshold=th, temporal_verification_frames=temp_frames)
                fa_rate = tot_trig / total_audio_hr if total_audio_hr > 0 else 0.0
                print(f"{label:<18}{th:<11.2f}{total_audio_hr:<14.2f}h{tot_trig:<10}{fa_rate:.2f} FA/hr", flush=True)

        print("\n" + "-" * 80, flush=True)
        print("  Track-by-Track Breakdown (Threshold 0.50 & 0.55, Temporal=2 and Temporal=3)", flush=True)
        print("-" * 80, flush=True)
        print(f"{'Track Name':<34}{'Dur':<7}{'T=2@0.50':<12}{'T=3@0.50':<12}{'T=2@0.55':<12}{'T=3@0.55'}", flush=True)
        print("-" * 85, flush=True)
        for cf in cont_files:
            sc = cached_scores[cf.stem]
            dur_m = len(sc) * 0.080 / 60.0
            dur_h = dur_m / 60.0
            t2_50 = count_triggers_from_scores(sc, threshold=0.50, temporal_verification_frames=2) / dur_h
            t3_50 = count_triggers_from_scores(sc, threshold=0.50, temporal_verification_frames=3) / dur_h
            t2_55 = count_triggers_from_scores(sc, threshold=0.55, temporal_verification_frames=2) / dur_h
            t3_55 = count_triggers_from_scores(sc, threshold=0.55, temporal_verification_frames=3) / dur_h
            print(f"{cf.name:<34}{dur_m:<6.1f}m{t2_50:<12.2f}{t3_50:<12.2f}{t2_55:<12.2f}{t3_55:.2f}", flush=True)

    # 7. Summary & Phase 1C.1 Assessment
    normal_voice_items = [item for cond, items in condition_groups.items() if cond == "normal" for item in items]
    normal_recall = (sum(1 for _, _, d in normal_voice_items if d) / len(normal_voice_items) * 100) if normal_voice_items else 0.0
    fast_voice_items = [item for cond, items in condition_groups.items() if cond == "fast" for item in items]
    fast_recall = (sum(1 for _, _, d in fast_voice_items if d) / len(fast_voice_items) * 100) if fast_voice_items else 0.0

    print("\n" + "=" * 80, flush=True)
    print("  [7. Phase 1C.1 Extended Validation Metrics Summary]", flush=True)
    print("=" * 80, flush=True)
    print(f"Normal Voice Recall (target >= 95%):       {normal_recall:.1f}%", flush=True)
    print(f"Fast Speech Recall (+25%):                  {fast_recall:.1f}%", flush=True)
    print(f"Synthetic Held-Out Recall (0.50):           {synth_results.get(0.50, {}).get('recall', 0)*100:.1f}%", flush=True)
    print(f"Synthetic Distractor FPR (0.50):            {synth_results.get(0.50, {}).get('fpr', 0)*100:.2f}%", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Hey Addy wake-word model")
    parser.add_argument("--model", type=Path, default=MODEL_PATH, help="Path to ONNX model")
    parser.add_argument("--scores-cache", type=Path, default=None, help="Path to continuous scores npz cache")
    args = parser.parse_args()
    run_full_evaluation(model_path=args.model, scores_cache_path=args.scores_cache)


if __name__ == "__main__":
    main()
