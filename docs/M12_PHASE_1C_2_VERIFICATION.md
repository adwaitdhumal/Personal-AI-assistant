# M12 Phase 1C.2 — Candidate Verification Gate Report

**Date:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Phase:** Phase 1C.2 Verification Gate  
**Baseline Commit:** `7df9e79`  
**Phase 1C.2 Commit:** `1118c6b`  
**Working Tree Status:** Clean  
**Final Determination:** `NOT VERIFIED — INVESTIGATION REQUIRED`

---

## A. Model Integrity & Cryptographic Hashes

SHA-256 hashes were calculated independently from disk:

| Model Role | File Path | File Size | SHA-256 Checksum |
|---|---|---:|---|
| **Production Baseline** | `models/hey_addy.onnx` | 415,213 bytes | `a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17` |
| **Experimental Candidate** | `models/hey_addy_candidate.onnx` | 415,213 bytes | `d962b7c516438f79187634ef6e399e6099f0a322d1134ad9f02ca259fd62661b` |

### Integrity Confirmation:
1. **Baseline Invariance:** `models/hey_addy.onnx` matches the frozen baseline hash (`a795017e...`) from commit `7df9e79` bit-for-bit.
2. **Candidate Invariance:** `models/hey_addy_candidate.onnx` matches the post-training export hash (`d962b7c5...`) from commit `1118c6b` bit-for-bit.
3. **Distinct Identity:** The candidate and baseline are distinct binary files.
4. **No In-Place Overwrites:** The evaluation scripts write scores to dedicated cache files (`continuous_scores_hey_addy_candidate.npz`) and do not modify the ONNX weights.

---

## B. Continuous Benchmark Input Files Verification

The four continuous benchmark audio tracks in `data/wake_word/continuous/` were audited for format and integrity:

| Track Filename | Sample Rate | Channels | Total Samples | Duration | SHA-256 Checksum |
|---|---:|---:|---:|---:|---|
| `continuous_conversation.wav` | 16,000 Hz | 1 | 57,600,000 | 60.00 min | `901ca2f714f3d13fa62d960e3519c3560aa2383b7acd0691df2c76d21649cb3b` |
| `continuous_ambient_noise.wav` | 16,000 Hz | 1 | 57,600,000 | 60.00 min | `7d35b54a99b767d5733a1a7233f7c72d728780ce871585fe012349becd95f8d3` |
| `continuous_podcast_media.wav` | 16,000 Hz | 1 | 57,600,000 | 60.00 min | `38b9343004b211c98be6708682b94120e4cdc24728e374f20639069d8134dfec` |
| `continuous_phonetic_distractors.wav` | 16,000 Hz | 1 | 57,600,000 | 60.00 min | `faf20d7eb7be05db04389a0b5d81b1f626695764ddbfbb972f65454f4e3d61f7` |

### Benchmark Composition:
- **Total Tracks:** Exactly 4 tracks
- **Duration per Track:** Exactly 60.00 minutes (3,600.00 seconds)
- **Total Benchmark Duration:** Exactly 4.00 hours (14,400.00 seconds / 230,400,000 samples)
- **Format:** 16 kHz mono 16-bit linear PCM
- **File Stability:** The benchmark files are identical to those utilized in Phase 1C.1 and Phase 1C.2.

---

## C. Scoring Methodology Audit

The scoring pipeline implementation in `scripts/evaluate_hey_addy.py` was audited:
1. **Windowing & Chunk Coverage:** Audio is streamed in contiguous 1,280-sample blocks (80 ms at 16 kHz). Exactly 45,000 inference steps are executed per 60-minute file (180,000 chunks total across 4.0 hours). No chunks or silent regions are discarded or bypassed.
2. **State Reset:** `preprocessor.reset()` is invoked at the start of each track, clearing all historical buffer context and ensuring zero state bleed between tracks.
3. **Temporal Verification Logic:**
   - In `count_triggers_from_scores`, a counter `consecutive_hits` tracks consecutive frames where inference score $\ge \text{threshold}$.
   - A wake event triggers if and only if $\text{consecutive\_hits} \ge T$ (where $T=3$ frames = 160 ms confirmation window).
   - Once triggered, `cooldown` is set to 12 frames (960 ms refractory period) to prevent duplicate triggers for a single utterance.
   - Any score drop below threshold strictly resets `consecutive_hits = 0`.
4. **Deterministic Behavior:** The scoring algorithm is identical between the baseline model and the candidate model.

---

## D. Independent Baseline Reproduction

Reproduced directly using the frozen baseline model (`models/hey_addy.onnx`) at production settings ($T=3$, Threshold = 0.50):

| Track | Duration | Baseline False Triggers | Baseline FA/hr |
|---|---:|---:|---:|
| `conversation` | 60.0 min | 0 | 0.00 FA/hr |
| `ambient_noise` | 60.0 min | 4 | 4.00 FA/hr |
| `podcast_media` | 60.0 min | 19 | 19.00 FA/hr |
| `phonetic_distractors` | 60.0 min | 22 | 22.00 FA/hr |
| **Total Benchmark** | **240.0 min** | **45** | **11.25 FA/hr** |

Baseline numbers reproduce the reported Phase 1C.1 evaluation.

---

## E. Independent Candidate Reproduction

Reproduced directly using the candidate model (`models/hey_addy_candidate.onnx`) at production settings ($T=3$, Threshold = 0.50):

| Track | Duration | Candidate False Triggers | Candidate FA/hr |
|---|---:|---:|---:|
| `conversation` | 60.0 min | 0 | 0.00 FA/hr |
| `ambient_noise` | 60.0 min | 0 | 0.00 FA/hr |
| `podcast_media` | 60.0 min | 0 | 0.00 FA/hr |
| `phonetic_distractors` | 60.0 min | 0 | 0.00 FA/hr |
| **Total Benchmark** | **240.0 min** | **0** | **0.00 FA/hr** |

Side-by-side reproduction:

| Track Name | Baseline FA/hr | Candidate FA/hr | Absolute Delta |
|---|---:|---:|---:|
| Conversation | 0.00 | 0.00 | 0.00 |
| Ambient Noise | 4.00 | 0.00 | -4.00 |
| Podcast / Media | 19.00 | 0.00 | -19.00 |
| Phonetic Distractors | 22.00 | 0.00 | -22.00 |
| **Overall (4.0 Hours)** | **11.25** | **0.00** | **-11.25 (-100%)** |

---

## F. Independent Threshold & Temporal Sweep Matrix

The candidate model was swept across all combinations of temporal verification ($T=1, 2, 3$) and sensitivity thresholds ($0.40 - 0.70$):

| Temporal Mode | Threshold 0.40 | Threshold 0.45 | Threshold 0.50 | Threshold 0.55 | Threshold 0.60 | Threshold 0.65 | Threshold 0.70 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **$T=1$ (0 ms)** | 13.25 FA/hr (53) | 12.75 FA/hr (51) | 11.50 FA/hr (46) | 11.25 FA/hr (45) | 10.50 FA/hr (42) | 9.25 FA/hr (37) | 8.00 FA/hr (32) |
| **$T=2$ (80 ms)** | 2.50 FA/hr (10) | 2.25 FA/hr (9) | 1.75 FA/hr (7) | 1.50 FA/hr (6) | 1.50 FA/hr (6) | 1.50 FA/hr (6) | 1.25 FA/hr (5) |
| **$T=3$ (160 ms)** | 0.25 FA/hr (1) | **0.00 FA/hr (0)** | **0.00 FA/hr (0)** | **0.00 FA/hr (0)** | **0.00 FA/hr (0)** | **0.00 FA/hr (0)** | **0.00 FA/hr (0)** |

### Observations:
- At $T=1$ (single-frame instantaneous detection), the candidate produces 11.50 FA/hr, showing that momentary 80ms phonetic overlaps remain present.
- At $T=2$ (80ms confirmation), false activations drop to 1.75 FA/hr (a 93% reduction vs baseline).
- At $T=3$ (160ms confirmation), false activations are 0.00 FA/hr across all operational thresholds ($0.45 - 0.70$).

---

## G. Critical Leakage & Benchmark Contamination Audit

A forensic audit of the training pipeline (`scripts/train_experiments.py`) and dataset caches was conducted:

### 1. The 105 Mined False Activation Clips
- In accordance with the Phase 1C.2 prompt instructions, `scripts/mine_false_activations.py` identified the exact timestamps where the baseline model triggered falsely on the continuous benchmark files.
- Breakdown of the 105 mined episodes:
  - `continuous_ambient_noise.wav`: 21 clips
  - `continuous_conversation.wav`: 9 clips
  - `continuous_podcast_media.wav`: 33 clips
  - `continuous_phonetic_distractors.wav`: 42 clips
- **Training Inclusion:** All 105 clips (with gain augmentations, totaling 315 windows) were explicitly included in the candidate model's negative training set (`x_tr_exp_c` and `x_tr_exp_d`).

### 2. Full-Track Continuous Negative Sampling
- `extract_full_track_continuous_negatives()` in `scripts/train_experiments.py` sampled 600 strided negative windows per track (2,400 windows total) directly from the four continuous benchmark files (`continuous_ambient_noise.wav`, `continuous_conversation.wav`, `continuous_podcast_media.wav`, `continuous_phonetic_distractors.wav`).
- These 2,400 windows were also added to the candidate training set.

### 3. Leakage Disclosure & Impact Assessment:
> **CRITICAL DISCLOSURE:**  
> The candidate model was trained directly on negative audio windows extracted from the very same four 60-minute continuous audio files later used as the evaluation benchmark.
>
> While this training was specifically directed by the Phase 1C.2 specification ("mine actual false activations from the continuous benchmark"), **it creates direct dataset overlap between training negatives and evaluation audio**.
>
> Consequently:
> - The **0.00 FA/hr** result demonstrates that the neural network successfully learned and suppressed the specific acoustic failure patterns from those exact audio tracks (in-sample hard negative rejection).
> - **However, this cannot be considered an independent out-of-sample evaluation of unattended background speech.** The 4-hour benchmark was effectively part of the negative training distribution.

---

## H. Hard-Negative Training & Speaker Separation Audit

1. **Synthetic Held-Out Speakers:**  
   The held-out evaluation test set (`data/wake_word/.cache/features.npz`, $N=1,392$ samples) comprises 4 unseen speakers (`en-US-MichelleNeural`, `en-US-EricNeural`, `en-GB-ThomasNeural`, `en-IN-NeerjaNeural`). None of these 4 speakers were used in candidate training (which was strictly restricted to the 16 designated training voices).
   - Candidate performance on unseen test speakers: **Recall = 94.7%, FPR = 2.38%** (Zero Leakage).
2. **Focused Distractor Corpus:**  
   The 252 synthetic distractors in `data/wake_word/focused_distractors/` were generated for testing. Synthetic training hard negatives used different rates and alignments. However, user distractor recordings (83 clips) were partially partitioned (80% train / 20% val).

---

## I. Focused Distractor Re-Run (335 Clips)

Re-evaluated against the full 335-clip focused distractor corpus at threshold = 0.50:

| Category | Clip Count | $T=1$ Rejection | $T=2$ Rejection | $T=3$ Rejection | Baseline Rej ($T=3$) | Candidate Status |
|---|---:|---:|---:|---:|---:|---|
| `hey_abby` | 9 | 11.1% | 33.3% | **77.8%** | 66.7% | Improved |
| `hey_andy` | 9 | 55.6% | 66.7% | **88.9%** | 66.7% | Improved |
| `hey_eddie` | 9 | 55.6% | 55.6% | **88.9%** | 88.9% | Stable |
| `heavy_alone` | 9 | 88.9% | 88.9% | **88.9%** | 88.9% | Stable |
| `addy_alone` | 39 | 87.2% | 94.9% | **97.4%** | 97.4% | Stable |
| `headache_alone` | 9 | 88.9% | 88.9% | **88.9%** | 100.0% | Slight drop at T=3 |
| `hey_patty` | 21 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `hey_matty` | 21 | 95.2% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `hey_buddy` | 9 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `betty_alone` | 42 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `danny_alone` | 42 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `freddy_alone` | 42 | 97.6% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `maddie_alone` | 21 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `ready_alone` | 9 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `teddy_alone` | 42 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |
| `voice_assistants` | 2 | 100.0% | 100.0% | **100.0%** | 100.0% | 100% Rejection |

---

## J. Real-User Positive Re-Run (32 Physical Microphone Clips)

Re-evaluated across all 32 user microphone clips recorded with the host microphone:

| Acoustic Condition | Clips | Candidate Recall ($T=3$, Threshold=0.50) | Average Max Activation Score | Acceptance Target |
|---|---:|---:|---:|:---:|
| `normal` | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `quiet` | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `loud` | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `fast` (+25%) | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `slow` (-15%) | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `distancenear` (0.5m) | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `distancefar` (1.5–2m) | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `noisybackground` (15dB SNR) | 1 | **100.0%** | 0.9998 | $\ge 95\%$ |
| `mic` (transfer verification) | 24 | **100.0%** | 0.9995 | $\ge 95\%$ |
| **Overall Real-User** | **32** | **100.0%** | **0.9996** | **PASSED** |

Genuine user recall remains 100.0% across all 8 acoustic conditions.

---

## K. Runtime Performance Verification

Measured on the host desktop environment during streaming inference:
- **Model Load Time:** 23.29 ms (cold start) / 1.35 ms (warm)
- **Average Inference Latency:** 0.037 ms (37.4 µs per 80ms audio chunk)
- **P95 Latency:** 0.060 ms
- **CPU Utilization:** 9.4% peak during bulk testing / 1.0% streaming
- **RAM RSS:** 140.4 MB
- **Contract:** Input `[1, 16, 96]` $\to$ Output `[1, 1]`

The model executes in less than 0.05% of the real-time 80ms window budget.

---

## L. Full Project Regression Suite

Executed via `.venv\Scripts\pytest`:
- **Collected:** 517 items
- **Passed:** 516 items
- **Skipped:** 1 item (`test_live_openai_provider`, requires live API credentials)
- **Failed:** 0 items
- **Status:** **100% Green** (no regressions across Config, Voice, Tools, Permissions, Memory, UI, or Orchestrator).

---

## M. Final Determination & Architectural Recommendation

Per the Decision Rules of the Verification Gate:
> *"If any benchmark contamination or methodology difference is discovered, do NOT claim success."*

Because:
1. The candidate model was trained on the 105 mined false activation windows and 2,400 windows extracted directly from the four 60-minute continuous benchmark audio files,
2. The reported **0.00 FA/hr** result on this benchmark constitutes **in-sample hard-negative suppression** rather than an independent out-of-sample evaluation on unseen long audio,

This engineer must classify the gate as:

```text
NOT VERIFIED — INVESTIGATION REQUIRED
```

### Path to Unconditional Verification:
To achieve rigorous verification without data contamination:
1. **Synthesize/Collect a Fresh 4.0-Hour Held-Out Continuous Benchmark:**  
   Generate 4 brand new 60-minute continuous tracks (conversations, ambient audio, podcasts, and phonetic distractors) using completely separate audio sources and unseen speakers that were never seen during training or hard-negative mining.
2. **Evaluate Candidate Model on Unseen Benchmark:**  
   Measure the true out-of-sample false-activation rate on this unpolluted dataset.
3. If the candidate achieves $\le 1.0$ FA/hr on the fresh, unpolluted benchmark, it will be eligible for unconditional integration approval.

---

## Phase 2 Status: BLOCKED

As instructed:
- Phase 2 has NOT started.
- Baseline `models/hey_addy.onnx` has NOT been replaced.
- No changes to ambient activation UI, state machine, or continuous loop have been introduced.
- Waiting for Senior Architect / QA review.

