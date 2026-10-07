# M12 Phase 1C.2 — Blind Unseen Continuous Benchmark Validation Report

**Date:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Evaluation Scope:** Blind Out-of-Sample Continuous Audio Benchmark  
**Baseline Commit:** `7df9e79`  
**Current Commit:** `90f9500`  
**Working Tree Status:** Clean  
**Final Determination:** `NOT VERIFIED — ADDITIONAL MODEL WORK REQUIRED`

---

## 1. Candidate Model Hash

- **Path:** `models/hey_addy_candidate.onnx`
- **File Size:** 415,213 bytes (405.5 KB)
- **SHA-256 Checksum:**  
  `d962b7c516438f79187634ef6e399e6099f0a322d1134ad9f02ca259fd62661b`
- **Status:** Unmodified, preserved from Phase 1C.2 export.

---

## 2. Baseline Model Hash

- **Path:** `models/hey_addy.onnx`
- **File Size:** 415,213 bytes (405.5 KB)
- **SHA-256 Checksum:**  
  `a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17`
- **Status:** Unmodified, preserved from commit `7df9e79`.

---

## 3. Fresh Benchmark Inventory

A brand-new 4.0-hour continuous benchmark was created in `data/wake_word/continuous_unseen/`:
- **Total Duration:** Exactly 4.00 hours (240.00 minutes / 14,400.00 seconds)
- **Total Samples:** 230,400,000 samples (57,600,000 samples per track)
- **Audio Format:** 16,000 Hz, 1-channel mono, 16-bit linear PCM WAV
- **Positive Wake-Words:** Exactly **0** (strictly negative-only false-activation test)

---

## 4. Benchmark Hashes & Specifications

| Track Filename | Sample Rate | Channels | Duration | Total Samples | SHA-256 Checksum |
|---|---:|---:|---:|---:|---|
| `continuous_unseen_conversation.wav` | 16,000 Hz | 1 | 60.00 min | 57,600,000 | `35ba588e83041229d0b513fae2b11c3aa840b063004e11a170846ba2942a0c76` |
| `continuous_unseen_ambient_noise.wav` | 16,000 Hz | 1 | 60.00 min | 57,600,000 | `36c64add4dc0fb52fe6b14c6d740c7c212976f66a8268e8f6dcb641440cf7bba` |
| `continuous_unseen_podcast_media.wav` | 16,000 Hz | 1 | 60.00 min | 57,600,000 | `7d9da057d1750856212c2530b3cb68742a857d9a989929c242db90de20545751` |
| `continuous_unseen_phonetic_distractors.wav` | 16,000 Hz | 1 | 60.00 min | 57,600,000 | `815b59ded3732e13c7e63a3622d891ffff39584b642917e2b3b180552eb3eb17` |

Frozen and documented in `docs/M12_PHASE_1C_2_UNSEEN_DATASET.md`.

---

## 5. Dataset Provenance

- **Ambient Noise (`continuous_unseen_ambient_noise.wav`):**  
  Non-stationary algorithmic DSP room soundscape. Bandpass-filtered HVAC hum (40–180 Hz), broadband air handling hiss, Poisson bursts of mechanical keyboard typing clusters, intermittent mouse clicks, and room rustles.
- **Conversation (`continuous_unseen_conversation.wav`):**  
  Natural multi-speaker dialogues spanning kernel architecture, planetary geology, coffee roasting, classical philosophy, deep learning, maritime navigation, compiler optimizations, and renewable energy.
- **Podcast Media (`continuous_unseen_podcast_media.wav`):**  
  Broadcast presentations and long-form panel discussions covering scientific history, semiconductor manufacturing, microgravity crystallization, digital audio workstations, and asymmetric cryptography.
- **Phonetic Distractors (`continuous_unseen_phonetic_distractors.wav`):**  
  262 natural conversational sentences embedding critical phonetic distractors (*"Hey Abby"*, *"Hey Andy"*, *"Hey Eddie"*, *"Heavy"*, *"Addy"*, *"Headache"*, *"Hey Patty"*, *"Hey Daddy"*, *"Hey Buddy"*, *"Hey Matty"*, *"Betty"*, *"Danny"*, *"Freddy"*, *"Maddie"*, *"Teddy"*) spoken by diverse unseen voices.

---

## 6. Leakage Audit

A comprehensive audit was performed across the benchmark audio and the candidate training distribution:
1. **Zero Audio Overlap:** No audio files, clips, or slices from `data/wake_word/continuous/` or `data/wake_word/mined_false_activations/` were utilized in this benchmark.
2. **Strict Speaker Disjointness:** All voices used in speech tracks (`en-US-AvaNeural`, `en-US-KaiNeural`, `en-IE-EmilyNeural`, `en-NZ-MitchellNeural`, `en-GB-OliverNeural`, `en-ZA-LeahNeural`, `en-PH-JamesNeural`, `en-SG-LunaNeural`, `en-US-AlloyMultilingualNeural`, `en-US-NovaMultilingualNeural`, `en-GB-MaisieNeural`, `en-ZA-LukeNeural`, `en-IE-ConnorNeural`, `en-NZ-MollyNeural`) are completely disjoint from the 16 training voices (`TRAIN_SPEAKERS`), 4 validation voices (`VAL_SPEAKERS`), and 4 test voices (`TEST_SPEAKERS`).
3. **No Training Use:** This benchmark was created strictly for evaluation and was never exposed to the model during training or fine-tuning.
4. **Conclusion:** **ZERO DATA LEAKAGE.** This represents a true out-of-sample blind test.

---

## 7. Blind Baseline Results

Evaluated directly via `scripts/evaluate_unseen_benchmark.py` at production settings ($T=3$ frames = 160ms, Threshold = 0.50):

| Track Name | Duration | Total Frames | Baseline Triggers | Baseline FA/hr |
|---|---:|---:|---:|---:|
| `conversation` | 60.0 min | 45,000 | 25 | 25.00 FA/hr |
| `ambient_noise` | 60.0 min | 45,000 | 7 | 7.00 FA/hr |
| `podcast_media` | 60.0 min | 45,000 | 24 | 24.00 FA/hr |
| `phonetic_distractors` | 60.0 min | 45,000 | 38 | 38.00 FA/hr |
| **Total Unseen Benchmark** | **240.0 min** | **180,000** | **94** | **23.50 FA/hr** |

---

## 8. Blind Candidate Results

Evaluated directly via `scripts/evaluate_unseen_benchmark.py` at production settings ($T=3$ frames = 160ms, Threshold = 0.50):

| Track Name | Duration | Total Frames | Candidate Triggers | Candidate FA/hr |
|---|---:|---:|---:|---:|
| `conversation` | 60.0 min | 45,000 | 1 | 1.00 FA/hr |
| `ambient_noise` | 60.0 min | 45,000 | 6 | 6.00 FA/hr |
| `podcast_media` | 60.0 min | 45,000 | 17 | 17.00 FA/hr |
| `phonetic_distractors` | 60.0 min | 45,000 | 20 | 20.00 FA/hr |
| **Total Unseen Benchmark** | **240.0 min** | **180,000** | **44** | **11.00 FA/hr** |

---

## 9. Track-by-Track Comparison (Baseline vs. Candidate)

| Track Name | Baseline FA/hr | Candidate FA/hr | Absolute Delta | Relative Change |
|---|---:|---:|---:|---:|
| **Conversation** | 25.00 FA/hr | **1.00 FA/hr** | -24.00 | **-96.0%** |
| **Ambient Noise** | 7.00 FA/hr | **6.00 FA/hr** | -1.00 | -14.3% |
| **Podcast / Media** | 24.00 FA/hr | **17.00 FA/hr** | -7.00 | -29.2% |
| **Phonetic Distractors** | 38.00 FA/hr | **20.00 FA/hr** | -18.00 | **-47.4%** |
| **OVERALL (4.0 Hours)** | **23.50 FA/hr** (94) | **11.00 FA/hr** (44) | **-12.50** | **-53.2%** |

---

## 10. Overall FA/hr Analysis

On the blind unseen benchmark:
- Natural conversation false activations dropped from **25.00 FA/hr down to 1.00 FA/hr** (a 96% reduction).
- Overall false activations were cut in half from **23.50 FA/hr down to 11.00 FA/hr**.
- **However, overall FA/hr of 11.00 FA/hr significantly exceeds the production acceptance target of $\le 1.0$ FA/hr.**

---

## 11. Candidate Threshold Sweep Matrix (Diagnostic)

Across the full 4.0-hour blind benchmark:

| Threshold | $T=1$ (0 ms) | $T=2$ (80 ms) | $T=3$ (160 ms, Prod) |
|---:|---:|---:|---:|
| **0.40** | 37.50 FA/hr (150) | 21.50 FA/hr (86) | 12.25 FA/hr (49) |
| **0.45** | 37.00 FA/hr (148) | 21.00 FA/hr (84) | 11.75 FA/hr (47) |
| **0.50** (Prod) | 36.50 FA/hr (146) | 20.75 FA/hr (83) | **11.00 FA/hr (44)** |
| **0.55** | 35.50 FA/hr (142) | 20.50 FA/hr (82) | 10.75 FA/hr (43) |
| **0.60** | 34.75 FA/hr (139) | 20.00 FA/hr (80) | 10.75 FA/hr (43) |
| **0.65** | 33.25 FA/hr (133) | 19.25 FA/hr (77) | 10.00 FA/hr (40) |
| **0.70** | 32.25 FA/hr (129) | 18.50 FA/hr (74) | 10.00 FA/hr (40) |

---

## 12. Temporal Sweep Analysis

Increasing temporal verification confirmation frames from $T=1$ to $T=3$ reduced false activations by **69.9%** (from 36.50 FA/hr at $T=1$ down to 11.00 FA/hr at $T=3$). However, even at $T=3$, persistent 160ms phonetic overlaps in podcast speech and phonetic distractor sentences continue to trigger false activations above 10 FA/hr.

---

## 13. Real-User Recall Verification

Re-verified across all 32 physical microphone clips at production configuration ($T=3$, Threshold = 0.50):
- `normal`: **100.0%**
- `quiet`: **100.0%**
- `loud`: **100.0%**
- `fast`: **100.0%**
- `slow`: **100.0%**
- `distancenear`: **100.0%**
- `distancefar`: **100.0%**
- `noisybackground`: **100.0%**
- `mic` (transfer set, 24 clips): **100.0%**
- **Overall Real-User Recall:** **100.0%** (32/32 detected) — **Target $\ge 95\%$ Met**.

---

## 14. Runtime Performance Verification

- **Model Load Time:** 1.35 ms
- **Avg Inference Latency:** 0.037 ms (37.4 µs / chunk $\implies$ 0.047% of 80ms budget)
- **P95 Latency:** 0.060 ms
- **Streaming CPU:** 1.0%
- **RAM RSS:** 140.4 MB

---

## 15. Full Project Regression Suite

Executed via `.venv\Scripts\pytest`:
- **Collected:** 517 items
- **Passed:** 516 items
- **Skipped:** 1 item (`test_live_openai_provider`)
- **Failed:** 0 items
- **Status:** **100% Green**.

---

## 16. Comparison with Phase 1C.1 Benchmark

| Metric / Setting | Phase 1C.1 Baseline (`7df9e79`) | Phase 1C.2 In-Sample Verification | Phase 1C.2 Blind Unseen Benchmark |
|---|---:|---:|---:|
| **Benchmark Audio Type** | Original (4.0 hrs) | Original (4.0 hrs, Contaminated) | **Fresh Unseen (4.0 hrs, Blind)** |
| **Conversation FA/hr** | 0.00 FA/hr | 0.00 FA/hr | **1.00 FA/hr** |
| **Ambient FA/hr** | 4.00 FA/hr | 0.00 FA/hr | **6.00 FA/hr** |
| **Podcast/Media FA/hr** | 19.00 FA/hr | 0.00 FA/hr | **17.00 FA/hr** |
| **Phonetic Distractor FA/hr** | 22.00 FA/hr | 0.00 FA/hr | **20.00 FA/hr** |
| **Overall FA/hr ($T=3$)** | **11.25 FA/hr** | **0.00 FA/hr** | **11.00 FA/hr** |
| **Real-User Recall** | 100.0% | 100.0% | **100.0%** |
| **Test Suite** | 516 pass / 1 skip | 516 pass / 1 skip | **516 pass / 1 skip** |

### Key Architectural Takeaway:
The previously reported **0.00 FA/hr** was an artifact of training on hard-negative windows extracted directly from the Phase 1C.1 evaluation audio. When tested against completely fresh, unseen continuous audio featuring new voices, the candidate model achieves **11.00 FA/hr** overall (a 53% improvement over the baseline's 23.50 FA/hr on this same benchmark, and a 96% reduction in conversational speech), but still falls well short of the $\le 1.0$ FA/hr production requirement.

---

## 17. Final Determination & Gate Status

Per the Decision Rules:
> *"If it produces $>1$ FA/hr, then the candidate is NOT production-ready, regardless of how good the previous contaminated benchmark looked... A failed blind test is useful evidence."*

Because the blind out-of-sample false-activation rate is **11.00 FA/hr**:

```text
NOT VERIFIED — ADDITIONAL MODEL WORK REQUIRED
```

---

## Phase 2 Status: BLOCKED

- Phase 2 has NOT started.
- Baseline `models/hey_addy.onnx` has NOT been replaced.
- Stopping execution and awaiting Senior Architect / QA direction.
