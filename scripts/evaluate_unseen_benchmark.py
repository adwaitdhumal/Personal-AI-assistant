"""Blind evaluation of baseline vs candidate wake-word models on fresh unseen 4.0-hour continuous benchmark.

Models evaluated:
1. Baseline: models/hey_addy.onnx (SHA-256: a795017e...)
2. Candidate: models/hey_addy_candidate.onnx (SHA-256: d962b7c5...)

Benchmark:
4 x 60 min tracks in data/wake_word/continuous_unseen/
- continuous_unseen_ambient_noise.wav
- continuous_unseen_conversation.wav
- continuous_unseen_podcast_media.wav
- continuous_unseen_phonetic_distractors.wav
"""

from __future__ import annotations

import hashlib
import sys
import time
import wave
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import onnxruntime as ort
import psutil
from openwakeword.utils import AudioFeatures

BASELINE_PATH = Path("models/hey_addy.onnx")
CANDIDATE_PATH = Path("models/hey_addy_candidate.onnx")

EXPECTED_BASELINE_HASH = "a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17"
EXPECTED_CANDIDATE_HASH = "d962b7c516438f79187634ef6e399e6099f0a322d1134ad9f02ca259fd62661b"

UNSEEN_DIR = Path("data/wake_word/continuous_unseen")
CACHE_DIR = Path("data/wake_word/.cache")


def sha256_file(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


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


def extract_features_for_track(af: AudioFeatures, wav_path: Path) -> np.ndarray:
    cache_path = CACHE_DIR / f"unseen_feats_{wav_path.stem}.npz"
    if cache_path.exists():
        print(f"  Loaded cached features for {wav_path.name} from disk.", flush=True)
        return np.load(cache_path)["features"]

    print(f"  Streaming audio and extracting openWakeWord features for {wav_path.name} ...", flush=True)
    with wave.open(str(wav_path), "rb") as wf:
        pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)

    af.reset()
    features_list = []
    t0 = time.time()
    for i in range(0, len(pcm), 1280):
        chunk = pcm[i : i + 1280]
        if len(chunk) < 1280:
            chunk = np.pad(chunk, (0, 1280 - len(chunk)))
        af(chunk)
        f = af.get_features(16)
        features_list.append(f[0])

    elapsed = time.time() - t0
    arr = np.array(features_list, dtype=np.float32)
    dur_min = len(pcm) / 16000.0 / 60.0
    print(f"  Extracted {len(arr)} windows from {wav_path.name} ({dur_min:.1f}m audio in {elapsed:.1f}s).", flush=True)

    np.savez_compressed(cache_path, features=arr)
    return arr


def score_features_with_session(sess: ort.InferenceSession, feats: np.ndarray) -> np.ndarray:
    inp_name = sess.get_inputs()[0].name
    scores = []
    # Fast evaluation loop
    for i in range(len(feats)):
        s = float(sess.run(None, {inp_name: feats[i : i + 1]})[0][0, 0])
        scores.append(s)
    return np.array(scores, dtype=np.float32)


def main():
    t0 = time.time()
    print("=" * 80)
    print("  BLIND UNSEEN CONTINUOUS BENCHMARK EVALUATION (M12 Phase 1C.2)")
    print("=" * 80)

    # 1. Verify Model Hashes
    base_h = sha256_file(BASELINE_PATH)
    cand_h = sha256_file(CANDIDATE_PATH)

    print(f"Baseline Model:  {BASELINE_PATH} | SHA-256: {base_h}")
    print(f"Candidate Model: {CANDIDATE_PATH} | SHA-256: {cand_h}")

    if base_h != EXPECTED_BASELINE_HASH:
        print(f"FATAL: Baseline hash mismatch! Expected {EXPECTED_BASELINE_HASH}")
        sys.exit(1)
    if cand_h != EXPECTED_CANDIDATE_HASH:
        print(f"FATAL: Candidate hash mismatch! Expected {EXPECTED_CANDIDATE_HASH}")
        sys.exit(1)

    print("\n[Models Verified: Baseline and Candidate are unchanged and verified.]\n")

    # 2. Benchmark Audio Files
    files = [
        UNSEEN_DIR / "continuous_unseen_conversation.wav",
        UNSEEN_DIR / "continuous_unseen_ambient_noise.wav",
        UNSEEN_DIR / "continuous_unseen_podcast_media.wav",
        UNSEEN_DIR / "continuous_unseen_phonetic_distractors.wav",
    ]

    for f in files:
        if not f.exists():
            print(f"FATAL: {f} not found!")
            sys.exit(1)
        h = sha256_file(f)
        print(f"Benchmark Track: {f.name:<45} {h}")

    # 3. Create Inference Sessions
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    sess_base = ort.InferenceSession(str(BASELINE_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
    sess_cand = ort.InferenceSession(str(CANDIDATE_PATH), sess_options=opts, providers=["CPUExecutionProvider"])

    af = AudioFeatures(inference_framework="onnx")

    base_scores_by_track = {}
    cand_scores_by_track = {}

    print("\n" + "-" * 80)
    print("  Streaming Audio & Computing Scores for All 4 Tracks...")
    print("-" * 80)

    for f in files:
        feats = extract_features_for_track(af, f)
        
        t_s0 = time.time()
        b_sc = score_features_with_session(sess_base, feats)
        c_sc = score_features_with_session(sess_cand, feats)
        print(f"  Scored {len(feats)} frames with both models in {time.time()-t_s0:.2f}s.")
        
        base_scores_by_track[f.stem] = b_sc
        cand_scores_by_track[f.stem] = c_sc

    # 4. Blind Evaluation at Production Setting (T=3, Threshold=0.50)
    print("\n" + "=" * 80)
    print("  [BLIND RESULTS: PRODUCTION CONFIGURATION (T=3 frames, Threshold = 0.50)]")
    print("=" * 80)
    print(f"{'Track Name':<38} {'Baseline Triggers':<18} {'Baseline FA/hr':<16} {'Cand Triggers':<14} {'Cand FA/hr'}")
    print("-" * 95)

    tot_b_trig = 0
    tot_c_trig = 0
    tot_hr = 0.0

    for f in files:
        key = f.stem
        b_sc = base_scores_by_track[key]
        c_sc = cand_scores_by_track[key]
        dur_hr = len(b_sc) * 0.080 / 3600.0
        tot_hr += dur_hr

        b_trig = count_triggers(b_sc, threshold=0.50, temporal_frames=3)
        c_trig = count_triggers(c_sc, threshold=0.50, temporal_frames=3)

        tot_b_trig += b_trig
        tot_c_trig += c_trig

        b_fa = b_trig / dur_hr
        c_fa = c_trig / dur_hr

        clean_name = key.replace("continuous_unseen_", "")
        print(f"{clean_name:<38} {b_trig:<18} {b_fa:<16.2f} {c_trig:<14} {c_fa:.2f}")

    print("-" * 95)
    print(f"{'OVERALL UNSEEN BENCHMARK (4.0 Hours)':<38} {tot_b_trig:<18} {tot_b_trig/tot_hr:<16.2f} {tot_c_trig:<14} {tot_c_trig/tot_hr:.2f}")

    # 5. Diagnostic Threshold & Temporal Sweep Matrix for Candidate Model
    print("\n" + "=" * 80)
    print("  [CANDIDATE MODEL: UNSEEN BENCHMARK THRESHOLD & TEMPORAL SWEEP MATRIX]")
    print("=" * 80)
    print(f"{'Temporal Mode':<18} {'Threshold':<11} {'Total Audio':<14} {'Triggers':<10} {'FA / Hour'}")
    print("-" * 65)

    for tf, label in [(1, "T=1 (0ms)"), (2, "T=2 (80ms)"), (3, "T=3 (160ms)")]:
        for th in [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]:
            trigs = sum(count_triggers(cand_scores_by_track[f.stem], threshold=th, temporal_frames=tf) for f in files)
            fa = trigs / tot_hr
            print(f"{label:<18} {th:<11.2f} {tot_hr:<14.2f}h {trigs:<10} {fa:.2f} FA/hr")

    # 6. Track-by-track detailed trigger breakdown across thresholds
    print("\n" + "-" * 80)
    print("  Track Breakdown for Candidate Model across Thresholds (T=2 vs T=3)")
    print("-" * 80)
    print(f"{'Track Name':<32} {'T=2@0.50':<12} {'T=3@0.50':<12} {'T=2@0.55':<12} {'T=3@0.55'}")
    print("-" * 75)
    for f in files:
        sc = cand_scores_by_track[f.stem]
        dur_h = (len(sc) * 0.080) / 3600.0
        t2_50 = count_triggers(sc, threshold=0.50, temporal_frames=2) / dur_h
        t3_50 = count_triggers(sc, threshold=0.50, temporal_frames=3) / dur_h
        t2_55 = count_triggers(sc, threshold=0.55, temporal_frames=2) / dur_h
        t3_55 = count_triggers(sc, threshold=0.55, temporal_frames=3) / dur_h
        clean_name = f.stem.replace("continuous_unseen_", "")
        print(f"{clean_name:<32} {t2_50:<12.2f} {t3_50:<12.2f} {t2_55:<12.2f} {t3_55:.2f}")

    print(f"\nBlind evaluation completed in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    main()

