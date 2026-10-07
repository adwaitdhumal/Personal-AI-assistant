"""Blind evaluation of Phase 1C.3 candidate wake-word model against the permanent holdout benchmark.

Evaluates:
  1. Baseline: models/hey_addy.onnx (SHA-256: a795017e...)
  2. Phase 1C.2 Candidate: models/hey_addy_candidate.onnx (SHA-256: d962b7c5...)
  3. Phase 1C.3 Candidate: models/hey_addy_phase1c3_candidate.onnx

Benchmark:
  4 x 60 min tracks in data/wake_word/continuous_unseen/
  Evaluated using pre-cached feature embeddings to strictly preserve data isolation.
"""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import onnxruntime as ort

BASELINE_PATH = Path("models/hey_addy.onnx")
CANDIDATE_1C2_PATH = Path("models/hey_addy_candidate.onnx")
CANDIDATE_1C3_PATH = Path("models/hey_addy_phase1c3_candidate.onnx")

EXPECTED_BASELINE_HASH = "a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17"
EXPECTED_1C2_HASH = "d962b7c516438f79187634ef6e399e6099f0a322d1134ad9f02ca259fd62661b"

UNSEEN_DIR = Path("data/wake_word/continuous_unseen")
CACHE_DIR = Path("data/wake_word/.cache")

EXPECTED_TRACK_HASHES = {
    "continuous_unseen_conversation.wav": "35ba588e83041229d0b513fae2b11c3aa840b063004e11a170846ba2942a0c76",
    "continuous_unseen_ambient_noise.wav": "36c64add4dc0fb52fe6b14c6d740c7c212976f66a8268e8f6dcb641440cf7bba",
    "continuous_unseen_podcast_media.wav": "7d9da057d1750856212c2530b3cb68742a857d9a989929c242db90de20545751",
    "continuous_unseen_phonetic_distractors.wav": "815b59ded3732e13c7e63a3622d891ffff39584b642917e2b3b180552eb3eb17",
}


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


def score_features_with_session(sess: ort.InferenceSession, feats: np.ndarray) -> np.ndarray:
    inp_name = sess.get_inputs()[0].name
    scores = []
    for i in range(len(feats)):
        s = float(sess.run(None, {inp_name: feats[i : i + 1]})[0][0, 0])
        scores.append(s)
    return np.array(scores, dtype=np.float32)


def main():
    t0 = time.time()
    print("=" * 85)
    print("  BLIND UNSEEN CONTINUOUS BENCHMARK EVALUATION (M12 Phase 1C.3)")
    print("=" * 85)

    # 1. Verify Model Integrity & Hashes
    base_h = sha256_file(BASELINE_PATH)
    c1c2_h = sha256_file(CANDIDATE_1C2_PATH)
    if not CANDIDATE_1C3_PATH.exists():
        print(f"FATAL: Phase 1C.3 candidate {CANDIDATE_1C3_PATH} does not exist!")
        sys.exit(1)
    c1c3_h = sha256_file(CANDIDATE_1C3_PATH)

    print(f"Baseline Model (Prod):        {BASELINE_PATH} | SHA-256: {base_h}")
    print(f"Phase 1C.2 Candidate:         {CANDIDATE_1C2_PATH} | SHA-256: {c1c2_h}")
    print(f"Phase 1C.3 Candidate:         {CANDIDATE_1C3_PATH} | SHA-256: {c1c3_h}")

    if base_h != EXPECTED_BASELINE_HASH:
        print(f"FATAL: Baseline hash mismatch! Expected {EXPECTED_BASELINE_HASH}")
        sys.exit(1)
    if c1c2_h != EXPECTED_1C2_HASH:
        print(f"FATAL: Phase 1C.2 Candidate hash mismatch! Expected {EXPECTED_1C2_HASH}")
        sys.exit(1)

    print("\n[Integrity Verified: Baseline and Phase 1C.2 candidate models are pristine.]\n")

    # 2. Verify Holdout Audio Integrity
    print("Verifying Holdout Benchmark Hashes...")
    for filename, exp_hash in EXPECTED_TRACK_HASHES.items():
        p = UNSEEN_DIR / filename
        if not p.exists():
            print(f"FATAL: Benchmark file {p} not found!")
            sys.exit(1)
        actual_h = sha256_file(p)
        if actual_h != exp_hash:
            print(f"FATAL: Benchmark audio altered! {filename} hash mismatch: {actual_h} != {exp_hash}")
            sys.exit(1)
        print(f"  Holdout Track: {filename:<45} {actual_h} (OK)")

    print("\n[Holdout Isolation Verified: Permanent holdout dataset is 100% unaltered.]\n")

    # 3. Load Sessions
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    sess_base = ort.InferenceSession(str(BASELINE_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
    sess_1c2 = ort.InferenceSession(str(CANDIDATE_1C2_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
    sess_1c3 = ort.InferenceSession(str(CANDIDATE_1C3_PATH), sess_options=opts, providers=["CPUExecutionProvider"])

    tracks = [
        "continuous_unseen_conversation",
        "continuous_unseen_ambient_noise",
        "continuous_unseen_podcast_media",
        "continuous_unseen_phonetic_distractors",
    ]

    base_scores = {}
    c1c2_scores = {}
    c1c3_scores = {}

    print("-" * 85)
    print("  Evaluating All 3 Models on 4.0-Hour Blind Unseen Benchmark...")
    print("-" * 85)

    for tr in tracks:
        feat_path = CACHE_DIR / f"unseen_feats_{tr}.npz"
        if not feat_path.exists():
            print(f"FATAL: Cached features {feat_path} not found!")
            sys.exit(1)
        feats = np.load(feat_path)["features"]
        print(f"  Scoring {tr:<42} ({len(feats)} frames / 60.0 min)...", flush=True)

        t_s = time.time()
        base_sc = score_features_with_session(sess_base, feats)
        c1c2_sc = score_features_with_session(sess_1c2, feats)
        c1c3_sc = score_features_with_session(sess_1c3, feats)
        print(f"    Completed in {time.time()-t_s:.2f}s.")

        base_scores[tr] = base_sc
        c1c2_scores[tr] = c1c2_sc
        c1c3_scores[tr] = c1c3_sc

    # 4. Production Configuration Comparison (T=3 frames, Threshold = 0.50)
    print("\n" + "=" * 95)
    print("  [BLIND RESULTS: PRODUCTION CONFIGURATION (T=3 frames, Threshold = 0.50)]")
    print("=" * 95)
    print(f"{'Track Name':<32} {'Baseline FA/hr':<18} {'1C.2 Cand FA/hr':<18} {'1C.3 Cand Trigs':<16} {'1C.3 Cand FA/hr'}")
    print("-" * 95)

    tot_base_trigs = 0
    tot_1c2_trigs = 0
    tot_1c3_trigs = 0
    tot_hrs = 0.0

    for tr in tracks:
        dur_h = (len(base_scores[tr]) * 0.080) / 3600.0
        tot_hrs += dur_h

        b_trig = count_triggers(base_scores[tr], threshold=0.50, temporal_frames=3)
        c2_trig = count_triggers(c1c2_scores[tr], threshold=0.50, temporal_frames=3)
        c3_trig = count_triggers(c1c3_scores[tr], threshold=0.50, temporal_frames=3)

        tot_base_trigs += b_trig
        tot_1c2_trigs += c2_trig
        tot_1c3_trigs += c3_trig

        clean_name = tr.replace("continuous_unseen_", "")
        print(f"{clean_name:<32} {b_trig/dur_h:<18.2f} {c2_trig/dur_h:<18.2f} {c3_trig:<16} {c3_trig/dur_h:.2f} FA/hr")

    print("-" * 95)
    base_overall_fa = tot_base_trigs / tot_hrs
    c1c2_overall_fa = tot_1c2_trigs / tot_hrs
    c1c3_overall_fa = tot_1c3_trigs / tot_hrs
    print(f"{'OVERALL (4.0 Hours)':<32} {base_overall_fa:<18.2f} {c1c2_overall_fa:<18.2f} {tot_1c3_trigs:<16} {c1c3_overall_fa:.2f} FA/hr")

    # 5. Diagnostic Threshold & Temporal Sweep Matrix for Phase 1C.3 Candidate
    print("\n" + "=" * 85)
    print("  [PHASE 1C.3 CANDIDATE: THRESHOLD & TEMPORAL SWEEP MATRIX (4.0-HOUR BENCHMARK)]")
    print("=" * 85)
    print(f"{'Temporal Mode':<18} {'Threshold':<11} {'Total Audio':<14} {'Triggers':<10} {'FA / Hour'}")
    print("-" * 70)

    for tf, label in [(1, "T=1 (0ms)"), (2, "T=2 (80ms)"), (3, "T=3 (160ms, Prod)")]:
        for th in [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]:
            trigs = sum(count_triggers(c1c3_scores[tr], threshold=th, temporal_frames=tf) for tr in tracks)
            fa = trigs / tot_hrs
            prod_flag = " <-- PRODUCTION" if (tf == 3 and th == 0.50) else ""
            print(f"{label:<18} {th:<11.2f} {tot_hrs:<14.2f}h {trigs:<10} {fa:.2f} FA/hr{prod_flag}")

    # 6. Detailed Track Breakdown for Phase 1C.3 Candidate across Thresholds
    print("\n" + "-" * 85)
    print("  Track Breakdown for Phase 1C.3 Candidate (T=2 vs T=3)")
    print("-" * 85)
    print(f"{'Track Name':<32} {'T=2@0.50':<12} {'T=3@0.50':<12} {'T=2@0.55':<12} {'T=3@0.55'}")
    print("-" * 80)
    for tr in tracks:
        sc = c1c3_scores[tr]
        dur_h = (len(sc) * 0.080) / 3600.0
        t2_50 = count_triggers(sc, threshold=0.50, temporal_frames=2) / dur_h
        t3_50 = count_triggers(sc, threshold=0.50, temporal_frames=3) / dur_h
        t2_55 = count_triggers(sc, threshold=0.55, temporal_frames=2) / dur_h
        t3_55 = count_triggers(sc, threshold=0.55, temporal_frames=3) / dur_h
        clean_name = tr.replace("continuous_unseen_", "")
        print(f"{clean_name:<32} {t2_50:<12.2f} {t3_50:<12.2f} {t2_55:<12.2f} {t3_55:.2f}")

    print(f"\nPhase 1C.3 Blind evaluation completed in {time.time()-t0:.1f}s.")


if __name__ == "__main__":
    main()

