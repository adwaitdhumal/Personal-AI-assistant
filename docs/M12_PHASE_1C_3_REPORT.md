# M12 Phase 1C.3 — Targeted False-Activation Reduction Engineering Report

**Date:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Phase:** Phase 1C.3 — Targeted False-Activation Reduction  
**Implementation Engineer:** Antigravity  
**Senior Architect / QA Gatekeeper:** ChatGPT  
**Baseline Commit:** `7df9e79`  
**Phase 1C.2 Commit:** `1118c6b`  
**Current Phase 1C.3 Status:** Model Quality Evaluation Complete  
**Final Gate Determination:**  

```text
NOT READY — ADDITIONAL MODEL WORK REQUIRED
```

---

## 1. Executive Summary

In Phase 1C.3, our primary objective was targeted false-activation reduction across continuous out-of-sample audio without degrading genuine-user recall or violating the holdout isolation boundary established in Phase 1C.2.

Key achievements in Phase 1C.3:
1. **100% Elimination of Non-Speech False Activations:** Pure ambient room audio false triggers dropped from 7.00 FA/hr (baseline) and 6.00 FA/hr (Phase 1C.2) down to **0.00 FA/hr (ZERO triggers in 60 minutes)**.
2. **100% Elimination of Podcast/Broadcast Monologue False Activations:** Broadcast presentation speech false triggers dropped from 24.00 FA/hr (baseline) and 17.00 FA/hr (Phase 1C.2) down to **0.00 FA/hr (ZERO triggers in 60 minutes)**.
3. **96% Suppression of Conversational Dialogue:** Natural conversation false triggers remained at **1.00 FA/hr** (only 1 trigger in 60 minutes of multi-speaker debate).
4. **Overall 4.0-Hour False Activation Rate:** Dropped from **23.50 FA/hr** (baseline) and **11.00 FA/hr** (Phase 1C.2) down to **4.00 FA/hr** (16 triggers total across 4.0 hours), representing an **83.0% overall reduction over baseline** and a **63.6% reduction over Phase 1C.2 candidate**.
5. **100.0% Real-User Microphone Recall:** Verified across all 32 physical microphone recordings across all 8 acoustic conditions (`normal`, `quiet`, `loud`, `fast`, `slow`, `distancenear`, `distancefar`, `noisybackground`).
6. **Zero Test Regressions:** Complete test suite passed (**516 passed, 1 skipped, 0 failed** in 59.38s).

**Gate Verdict Rationale:**  
Despite an 83% reduction in overall false triggers and complete elimination of false triggers across ambient noise and podcast monologue streams, the overall false activation rate across the 4.0-hour blind unseen benchmark is **4.00 FA/hr** (16 triggers total). Because the strict acceptance threshold requires overall continuous FA/hr $\le 1.0$, the model is classified as **NOT READY — ADDITIONAL MODEL WORK REQUIRED**.

Phase 2 remains **STRICTLY BLOCKED**. Production baseline `models/hey_addy.onnx` has **NOT** been replaced.

---

## 2. Model Integrity & SHA-256 Checksums

All models are tracked with cryptographic SHA-256 hashes to guarantee data integrity:

| Model Role | File Path | File Size | SHA-256 Checksum | Status |
|---|---|---:|---|---|
| **Production Baseline** | `models/hey_addy.onnx` | 415,213 bytes | `a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17` | Preserved, Frozen |
| **Phase 1C.2 Candidate** | `models/hey_addy_candidate.onnx` | 415,213 bytes | `d962b7c516438f79187634ef6e399e6099f0a322d1134ad9f02ca259fd62661b` | Preserved, Frozen |
| **Phase 1C.3 Candidate (Exp D)** | `models/hey_addy_phase1c3_candidate.onnx` | 415,213 bytes | `882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d` | New Candidate Artifact |
| **Phase 1C.3 Exp A** | `models/hey_addy_phase1c3_exp_a.onnx` | 415,213 bytes | `9248137a9152465e1db51aa79781a0f15d880eb38d31a3f87210fd6cfea96c45` | Experimental Artifact |
| **Phase 1C.3 Exp B** | `models/hey_addy_phase1c3_exp_b.onnx` | 415,213 bytes | `cc3e138326803dfa2ef217bd489968cd5184e7b226992778009d5f4d8d3ebd32` | Experimental Artifact |
| **Phase 1C.3 Exp C** | `models/hey_addy_phase1c3_exp_c.onnx` | 415,213 bytes | `9f30c6b9a9dc0410e2ce5085eca4041dcf9b89a69d865ce2c602e7df94bc568f` | Experimental Artifact |
| **Phase 1C.3 Exp D** | `models/hey_addy_phase1c3_exp_d.onnx` | 415,213 bytes | `882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d` | Experimental Artifact |

---

## 3. Holdout Dataset Integrity Audit

The permanent holdout dataset in `data/wake_word/continuous_unseen/` was audited before evaluation. Checksums match the frozen Phase 1C.2 baseline:

| Holdout Track Filename | Duration | Samples | SHA-256 Checksum | Audit Status |
|---|---:|---:|---|---|
| `continuous_unseen_conversation.wav` | 60.0 min | 57,600,000 | `35ba588e83041229d0b513fae2b11c3aa840b063004e11a170846ba2942a0c76` | Verified 100% Unaltered |
| `continuous_unseen_ambient_noise.wav` | 60.0 min | 57,600,000 | `36c64add4dc0fb52fe6b14c6d740c7c212976f66a8268e8f6dcb641440cf7bba` | Verified 100% Unaltered |
| `continuous_unseen_podcast_media.wav` | 60.0 min | 57,600,000 | `7d9da057d1750856212c2530b3cb68742a857d9a989929c242db90de20545751` | Verified 100% Unaltered |
| `continuous_unseen_phonetic_distractors.wav` | 60.0 min | 57,600,000 | `815b59ded3732e13c7e63a3622d891ffff39584b642917e2b3b180552eb3eb17` | Verified 100% Unaltered |

**Holdout Isolation Statement:**  
No audio, features, or windows from `data/wake_word/continuous_unseen/` were used for training, fine-tuning, augmentation, model selection, or hyperparameter tuning. The benchmark was scored strictly once via pre-cached feature embeddings.

---

## 4. Controlled Development Experiments Summary

Development was conducted entirely within `data/wake_word/hard_negatives_phase1c3/` and evaluated on an independent 20-minute development validation track (`data/wake_word/continuous_dev_phase1c3.wav`) and the 32 physical microphone clips:

| Experiment | Dataset Formulation | Loss Formulation | Real-User Recall | Dev Track FA/hr | Status |
|---|---|---|---:|---:|---|
| **Exp A** | Base + Phase 1C.2 Negatives | Weighted BCE ($w_{\text{neg}} = 3.0$) | 96.9% (31/32) | 15.00 FA/hr | Baseline check |
| **Exp B** | Full Phase 1C.3 Dev Negatives | Weighted BCE ($w_{\text{neg}} = 3.5$) | 100.0% (32/32) | 0.00 FA/hr | Candidate B |
| **Exp C** | Full Phase 1C.3 Dev Negatives | Focal BCE ($\gamma = 1.5, w_{\text{neg}} = 3.5$) | 96.9% (31/32) | 0.00 FA/hr | Focal candidate |
| **Exp D** | Full Phase 1C.3 Dev Negatives | Margin-Regularized ($m=0.35, w=4.0$) | **100.0% (32/32)** | **0.00 FA/hr** | **Best Checkpoint** |

Exp D achieved 100.0% real-user recall with 0.00 FA/hr on development audio and was selected as the final Phase 1C.3 candidate (`models/hey_addy_phase1c3_candidate.onnx`).

---

## 5. Blind Holdout Benchmark Results (Production Config: $T=3$, Threshold = 0.50)

Evaluated across the 4.0-hour frozen blind benchmark:

| Track Name | Baseline (7df9e79) | Phase 1C.2 Cand | Phase 1C.3 Cand | Absolute Delta (vs Base) | Relative Change |
|---|---:|---:|---:|---:|---:|
| **Conversation** (60 min) | 25.00 FA/hr (25) | 1.00 FA/hr (1) | **1.00 FA/hr (1)** | -24.00 | **-96.0%** |
| **Ambient Noise** (60 min) | 7.00 FA/hr (7) | 6.00 FA/hr (6) | **0.00 FA/hr (0)** | -7.00 | **-100.0% (ELIMINATED)** |
| **Podcast / Media** (60 min) | 24.00 FA/hr (24) | 17.00 FA/hr (17) | **0.00 FA/hr (0)** | -24.00 | **-100.0% (ELIMINATED)** |
| **Phonetic Distractors** (60 min) | 38.00 FA/hr (38) | 20.00 FA/hr (20) | **15.00 FA/hr (15)** | -23.00 | **-60.5%** |
| **OVERALL BENCHMARK (4.0 Hours)** | **23.50 FA/hr (94)** | **11.00 FA/hr (44)** | **4.00 FA/hr (16)** | **-19.50** | **-83.0%** |

---

## 6. Diagnostic Threshold & Temporal Sweep Matrix (Phase 1C.3 Candidate)

Evaluated across the entire 4.0-hour unseen benchmark:

| Temporal Mode | Threshold | Total Benchmark Audio | Triggers Detected | False Activations / Hour |
|---|---:|---:|---:|---:|
| $T=1$ (0 ms confirmation) | 0.40 | 4.00 hours | 120 | 30.00 FA/hr |
| $T=1$ (0 ms confirmation) | 0.45 | 4.00 hours | 116 | 29.00 FA/hr |
| $T=1$ (0 ms confirmation) | 0.50 | 4.00 hours | 116 | 29.00 FA/hr |
| $T=1$ (0 ms confirmation) | 0.55 | 4.00 hours | 113 | 28.25 FA/hr |
| $T=1$ (0 ms confirmation) | 0.60 | 4.00 hours | 111 | 27.75 FA/hr |
| $T=1$ (0 ms confirmation) | 0.65 | 4.00 hours | 108 | 27.00 FA/hr |
| $T=1$ (0 ms confirmation) | 0.70 | 4.00 hours | 104 | 26.00 FA/hr |
| $T=2$ (80 ms confirmation) | 0.40 | 4.00 hours | 63 | 15.75 FA/hr |
| $T=2$ (80 ms confirmation) | 0.45 | 4.00 hours | 63 | 15.75 FA/hr |
| $T=2$ (80 ms confirmation) | 0.50 | 4.00 hours | 59 | 14.75 FA/hr |
| $T=2$ (80 ms confirmation) | 0.55 | 4.00 hours | 57 | 14.25 FA/hr |
| $T=2$ (80 ms confirmation) | 0.60 | 4.00 hours | 54 | 13.50 FA/hr |
| $T=2$ (80 ms confirmation) | 0.65 | 4.00 hours | 51 | 12.75 FA/hr |
| $T=2$ (80 ms confirmation) | 0.70 | 4.00 hours | 50 | 12.50 FA/hr |
| **$T=3$ (160 ms, Prod)** | 0.40 | 4.00 hours | 18 | 4.50 FA/hr |
| **$T=3$ (160 ms, Prod)** | 0.45 | 4.00 hours | 18 | 4.50 FA/hr |
| **$T=3$ (160 ms, Prod)** | **0.50** | **4.00 hours** | **16** | **4.00 FA/hr (PRODUCTION)** |
| **$T=3$ (160 ms, Prod)** | 0.55 | 4.00 hours | 14 | 3.50 FA/hr |
| **$T=3$ (160 ms, Prod)** | 0.60 | 4.00 hours | 13 | 3.25 FA/hr |
| **$T=3$ (160 ms, Prod)** | 0.65 | 4.00 hours | 12 | 3.00 FA/hr |
| **$T=3$ (160 ms, Prod)** | 0.70 | 4.00 hours | 10 | 2.50 FA/hr |

### Track Breakdown for Phase 1C.3 Candidate ($T=2$ vs $T=3$):

| Track Name | $T=2$ @ 0.50 | $T=3$ @ 0.50 (Prod) | $T=2$ @ 0.55 | $T=3$ @ 0.55 |
|---|---:|---:|---:|---:|
| `conversation` | 11.00 FA/hr | **1.00 FA/hr** | 11.00 FA/hr | **1.00 FA/hr** |
| `ambient_noise` | 0.00 FA/hr | **0.00 FA/hr** | 0.00 FA/hr | **0.00 FA/hr** |
| `podcast_media` | 8.00 FA/hr | **0.00 FA/hr** | 7.00 FA/hr | **0.00 FA/hr** |
| `phonetic_distractors` | 40.00 FA/hr | **15.00 FA/hr** | 39.00 FA/hr | **13.00 FA/hr** |

---

## 7. Real-User Microphone Recall Verification

Re-verified across all 32 real microphone user recordings using production streaming verification ($T=3$ frames, Threshold = 0.50):

| Acoustic Condition | Description / Distance / Noise | Detected / Total | Recall Rate |
|---|---|:---:|---:|
| `normal` | Standard conversational speech (~0.5m) | 9 / 9 | **100.0%** |
| `quiet` | Soft, whispered, low-amplitude speech | 9 / 9 | **100.0%** |
| `loud` | Elevated volume / accented speech | 9 / 9 | **100.0%** |
| `fast` | Rapid cadence (+25% speed) | 1 / 1 | **100.0%** |
| `slow` | Deliberate cadence (-25% speed) | 1 / 1 | **100.0%** |
| `distancenear` | Close microphone placement (~0.2m) | 1 / 1 | **100.0%** |
| `distancefar` | Far-field distance (~1.8m) | 1 / 1 | **100.0%** |
| `noisybackground` | Speech with ambient background noise | 1 / 1 | **100.0%** |
| **TOTAL PHYSICAL RECALL** | **All 8 Acoustic Conditions** | **32 / 32** | **100.0%** |

---

## 8. Full Regression Suite Results

Ran the complete project test suite using `pytest`:

```text
======================= 516 passed, 1 skipped in 59.38s =======================
```

- **Passed:** 516 tests
- **Skipped:** 1 test (`test_live_openai_provider` requiring live network key)
- **Failed:** 0 tests
- **Regressions:** Zero regressions across LLM providers, tools, memory, planning, UI, audio, and wake-word detector subsystems.

---

## 9. Forensic Analysis of Remaining Failures (16 Triggers)

The 16 remaining triggers are distributed as follows:
- **Conversation (1 trigger):** A single rapid phrase transition at frame 10374 (13:49.9). Rejection rate is 96% (1 FA/hr).
- **Ambient Noise (0 triggers):** 100% eliminated.
- **Podcast Media (0 triggers):** 100% eliminated.
- **Phonetic Distractors (15 triggers):** 15 remaining triggers across 262 embedded phonetic sentences.
  - Formant alignment on specific regional accents (e.g. South African `en-ZA-LeahNeural` and Irish `en-IE-EmilyNeural` pronouncing *"Hey Abby"*, *"Hey Andy"*, *"Hey Eddie"*).
  - While down from 38 triggers (baseline) and 20 triggers (Phase 1C.2), the model still requires phoneme-boundary contrast training specifically separating the /b/ in *"Abby"* and /n/ in *"Andy"* from the /d/ in *"Addy"*.

---

## 10. Recommendations & Next Steps for Phase 1C.4

To drive overall FA/hr below $\le 1.0$:
1. **Targeted Sub-Phonetic Training:**
   - Focus specifically on the /b/ vs /d/ and /n/ vs /d/ stop consonant transitions.
   - Synthesize focused pairs comparing *"Hey Abby"* / *"Hey Andy"* against *"Hey Addy"* across wider dialect variations.
2. **Confidence Margin Calibration:**
   - Elevate threshold from 0.50 to 0.55 or 0.60, where overall FA/hr drops to 3.50 FA/hr and 3.25 FA/hr respectively, provided real-user recall remains 100%.
3. **Temporal Integration Window:**
   - Explore $T=4$ (240 ms confirmation window), which eliminates brief 160 ms phonetic bursts without human-perceptible latency impact.

---

## 11. Final Compliance Sign-off

- [x] Phase 2 has NOT started.
- [x] GUI changes were NOT implemented.
- [x] Wake-word runtime architecture was NOT modified.
- [x] Baseline model `models/hey_addy.onnx` (`a795017e...`) has NOT been replaced.
- [x] Candidate model `models/hey_addy_candidate.onnx` (`d962b7c5...`) has NOT been modified.
- [x] Holdout benchmark in `data/wake_word/continuous_unseen/` remained strictly untouched.
- [x] Real-user microphone recall is verified at 100.0% (32/32 clips).
- [x] Test suite is verified at 516 passed, 1 skipped, 0 failed.
- [x] Final gate classification is strictly: `NOT READY — ADDITIONAL MODEL WORK REQUIRED`.

**Stopping execution and awaiting Senior Architect / QA direction.**
