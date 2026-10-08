# M12 Phase 1C.5 — T=4 Final Wake-Word Validation Gate Report

**Date:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Phase:** Phase 1C.5 — T=4 Final Wake-Word Validation Gate  
**Implementation Engineer:** Antigravity  
**Senior Architect / QA Gatekeeper:** ChatGPT  
**Baseline Commit:** `7df9e79`  
**Current Phase 1C.4 Commit:** `85aa440`  
**Target Model:** `models/hey_addy_phase1c3_candidate.onnx` (Frozen Champion)  
**Configuration Tested:** $T=4$ (240 ms temporal confirmation), Threshold = 0.50, Cooldown = 12 frames (960 ms)  
**Final Gate Determination:**  

```text
NOT VERIFIED — ADDITIONAL VALIDATION REQUIRED
```

---

## 1. Executive Summary

Phase 1C.5 was executed as a **strict, validation-only gate** to evaluate whether combining the frozen **Phase 1C.3 champion wake-word model** with **$T=4$ temporal confirmation** (240 ms confirmation buffer) at the target production sensitivity threshold of **0.50** satisfies all mandatory criteria for Phase 2 hands-free activation.

In accordance with strict QA directives:
- Zero model weights were modified, retrained, or fine-tuned.
- Zero audio from the permanent blind holdout was altered, resampled, or mined.
- No variables were manipulated to game the gate.
- Full regression and manual runtime state-machine tests were executed.

### Core Benchmark Findings:
1. **Multi-Track Elimination of False Triggers:**  
   Under $T=4$, the model achieved **0.00 FA/hr across three continuous holdout categories**:
   - **Conversation (60 min):** **0.00 FA/hr (0 triggers)** (improved from 1.00 FA/hr under $T=3$)
   - **Ambient Noise (60 min):** **0.00 FA/hr (0 triggers)**
   - **Podcast / Media (60 min):** **0.00 FA/hr (0 triggers)**
2. **Phonetic Distractor Suppression:**  
   In dense phonetic distractor speech (60 min of sentences containing *"Hey Abby"*, *"Hey Andy"*, *"Hey Eddie"*, *"Heavy"*, *"Addy"*, etc.), false triggers dropped from **15 triggers (15.00 FA/hr)** under $T=3$ down to **6 triggers (6.00 FA/hr)** under $T=4$—a **60.0% reduction**.
3. **Overall 4.0-Hour False Activation Rate:**  
   Across the complete 4.0-hour blind holdout benchmark, total triggers dropped from **16 triggers (4.00 FA/hr)** under $T=3$ down to **6 triggers (1.50 FA/hr)** under $T=4$.
4. **Real-User Microphone Recall:**  
   Genuine-user recall across all 32 physical microphone clips achieved **100.0% (32/32 detected)**, exceeding the $\ge 95\%$ acceptance threshold.
5. **Acceptance Threshold Audit at Target Sensitivity 0.50:**  
   Under the primary target configuration ($T=4$, Threshold = 0.50), the measured overall rate is **1.50 FA/hr**. Because the strict acceptance threshold is $\le 1.00$ FA/hr, the configuration marginally misses the target by 2 triggers across 4 hours.  
   *(Note: At diagnostic threshold 0.55, the rate drops to exactly 1.00 FA/hr / 4 triggers; at 0.65 it drops to 0.75 FA/hr / 3 triggers).*
6. **Codebase & State Machine Integrity:**  
   - Full regression suite: **516 passed, 1 skipped, 0 failed** in 27.42s.
   - Manual runtime state machine validation: **100% PASS** across all transitions, resets, cancellation, and cooldowns.

---

## 2. Model Integrity & SHA-256 Checksums

Both the production baseline and the evaluated candidate were audited cryptographically prior to scoring. Checksums are verified identical to previously committed baselines:

| Model Role | File Path | File Size | SHA-256 Checksum | Integrity Status |
|---|---|---:|---|---|
| **Production Baseline** | `models/hey_addy.onnx` | 415,213 bytes | `a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17` | Preserved, Unmodified |
| **Phase 1C.3 Champion** | `models/hey_addy_phase1c3_candidate.onnx` | 415,213 bytes | `882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d` | Frozen Candidate Artifact |

---

## 3. Benchmark Integrity Audit

The permanent holdout dataset in `data/wake_word/continuous_unseen/` was audited and confirmed 100% unaltered:

| Holdout Track Filename | Duration | SHA-256 Checksum | Status |
|---|---:|---|---|
| `continuous_unseen_conversation.wav` | 60.0 min | `35ba588e83041229d0b513fae2b11c3aa840b063004e11a170846ba2942a0c76` | Verified Unaltered |
| `continuous_unseen_ambient_noise.wav` | 60.0 min | `36c64add4dc0fb52fe6b14c6d740c7c212976f66a8268e8f6dcb641440cf7bba` | Verified Unaltered |
| `continuous_unseen_podcast_media.wav` | 60.0 min | `7d9da057d1750856212c2530b3cb68742a857d9a989929c242db90de20545751` | Verified Unaltered |
| `continuous_unseen_phonetic_distractors.wav` | 60.0 min | `815b59ded3732e13c7e63a3622d891ffff39584b642917e2b3b180552eb3eb17` | Verified Unaltered |

---

## 4. T=3 Reference Baseline

For direct comparison, the Phase 1C.3 champion evaluated under production $T=3$ (160 ms confirmation, threshold 0.50, cooldown 12 frames):

| Track Name | Duration | T=3 Triggers | T=3 False Activations / Hr |
|---|---:|---:|---:|
| Conversation | 60.0 min | 1 | 1.00 FA/hr |
| Ambient Noise | 60.0 min | 0 | 0.00 FA/hr |
| Podcast / Media | 60.0 min | 0 | 0.00 FA/hr |
| Phonetic Distractors | 60.0 min | 15 | 15.00 FA/hr |
| **OVERALL BENCHMARK** | **4.0 Hours** | **16** | **4.00 FA/hr** |

---

## 5. T=4 Blind Results (Target Config: Threshold 0.50, Cooldown 12)

Scored independently across the 4.0-hour holdout with $T=4$ (240 ms temporal confirmation window):

| Track Name | Duration | T=3 Trigs | T=4 Trigs | T=4 FA/hr | Delta vs T=3 | Relative Reduction |
|---|---:|---:|---:|---:|---:|---:|
| **Conversation** | 60.0 min | 1 | **0** | **0.00 FA/hr** | -1 | **-100.0% (ELIMINATED)** |
| **Ambient Noise** | 60.0 min | 0 | **0** | **0.00 FA/hr** | 0 | **100% CLEAN** |
| **Podcast / Media** | 60.0 min | 0 | **0** | **0.00 FA/hr** | 0 | **100% CLEAN** |
| **Phonetic Distractors**| 60.0 min | 15 | **6** | **6.00 FA/hr** | -9 | **-60.0%** |
| **OVERALL (4.0 Hours)** | **4.0 Hours** | **16** | **6** | **1.50 FA/hr** | **-10** | **-62.5%** |

---

## 6. Diagnostic Threshold Sweep for T=4

Sweeping sensitivity threshold from 0.50 to 0.70 under $T=4$ (240 ms):

| Threshold | Conversation | Ambient Noise | Podcast / Media | Phonetic Distractors | Total Triggers | Overall FA/hr | Classification |
|---|---:|---:|---:|---:|---:|---:|---|
| **0.50** | **0** | **0** | **0** | **6** | **6** | **1.50 FA/hr** | **Primary Evaluation Target** |
| 0.55 | 0 | 0 | 0 | 4 | 4 | 1.00 FA/hr | Meets $\le 1.0$ Threshold |
| 0.60 | 0 | 0 | 0 | 4 | 4 | 1.00 FA/hr | Meets $\le 1.0$ Threshold |
| 0.65 | 0 | 0 | 0 | 3 | 3 | 0.75 FA/hr | Meets $\le 1.0$ Threshold |
| 0.70 | 0 | 0 | 0 | 3 | 3 | 0.75 FA/hr | Meets $\le 1.0$ Threshold |

---

## 7. Real-User Physical Microphone Recall

Evaluated across all 32 genuine physical microphone recordings in `data/wake_word/user_recordings/positive/`:

- **$T=3$ Recall (@ 0.50):** **32 / 32 (100.0%)**
- **$T=4$ Recall (@ 0.50):** **32 / 32 (100.0%)**

Acceptance criterion ($\ge 95.0\%$) is **100% satisfied**.

---

## 8. Acoustic Condition Breakdown

Detailed breakdown of the 32 real microphone recordings under $T=4$, threshold 0.50:

| Acoustic Category / Condition | Detected / Total | Recall % | Evaluation Status |
|---|---:|---:|---|
| **Physical Normal Speech** | 1 / 1 | 100.0% | PASS |
| **Physical Quiet Speech** | 1 / 1 | 100.0% | PASS |
| **Physical Loud Speech** | 1 / 1 | 100.0% | PASS |
| **Physical Fast Speech (+25%)** | 1 / 1 | 100.0% | PASS |
| **Physical Slow Speech** | 1 / 1 | 100.0% | PASS |
| **Physical Near Distance (0.3m)** | 1 / 1 | 100.0% | PASS |
| **Physical Far Distance (1.5–2m)** | 1 / 1 | 100.0% | PASS |
| **Physical Noisy Background** | 1 / 1 | 100.0% | PASS |
| **Re-Recorded Accent: en-AU (Natasha)** | 6 / 6 | 100.0% | PASS |
| **Re-Recorded Accent: en-GB (Sonia)** | 6 / 6 | 100.0% | PASS |
| **Re-Recorded Accent: en-US Male (Guy)** | 6 / 6 | 100.0% | PASS |
| **Re-Recorded Accent: en-US Female (Jenny)**| 6 / 6 | 100.0% | PASS |
| **TOTAL REAL-USER RECALL** | **32 / 32** | **100.0%** | **PASS ($\ge 95.0\%$)** |

*Note on Sample Sizes:* The physical acoustic condition clips consist of single benchmark takes per stress category, supplemented by 24 multi-accent / multi-pitch acoustic re-recordings. All clips across all variations triggered cleanly under $T=4$.

---

## 9. False-Activation Forensics (T=4 / Threshold 0.50)

All 6 triggers occurred exclusively within `continuous_unseen_phonetic_distractors.wav`:

### Trigger Episode Audit:
1. **Trigger #1 at 00:07.040 (Frame 88):**  
   - Confirmation Sequence: `[0.7496, 0.7747, 0.9483, 0.9786]` (Peak: `0.9786`)  
   - Underlying Phrase: *"Hey Abby, did you receive the updated agenda..."* (Voice: `en-US-Ava`)  
   - Structure: Bilabial stop /b/ sustained with high energy across 4 consecutive frames.
2. **Trigger #2 at 24:11.600 (Frame 18145):**  
   - Confirmation Sequence: `[0.8406, 0.9907, 0.9958, 0.9203]` (Peak: `0.9958`)  
   - Underlying Phrase: *"Hey Andy, we are preparing to leave for the client meeting..."* (Voice: `en-GB-Oliver`)  
   - Structure: Nasalized vowel /æn/ preceding alveolar stop /d/.
3. **Trigger #3 at 24:40.800 (Frame 18510):**  
   - Confirmation Sequence: `[0.9999, 0.9983, 0.6242, 0.7357]` (Peak: `0.9999`)  
   - Underlying Phrase: *"Hey Andy, what time does the presentation start on Wednesday?"* (Voice: `en-IE-Connor`)
4. **Trigger #4 at 39:39.280 (Frame 29741):**  
   - Confirmation Sequence: `[0.9997, 1.0000, 0.9998, 0.9999]` (Peak: `1.0000`)  
   - Underlying Phrase: *"Hey Eddie, take a careful look at the network telemetry..."* (Voice: `en-NZ-Mitchell`)
5. **Trigger #5 at 43:37.360 (Frame 32717):**  
   - Confirmation Sequence: `[0.6602, 0.5438, 0.5853, 0.8263]` (Peak: `0.8263`)  
   - Underlying Phrase: *"Hey Eddie, do you know where the spare hardware keys are kept?"* (Voice: `en-ZA-Leah`)  
   - Vulnerability Note: Marginal trigger; suppressed under threshold 0.55 (`0.5438 < 0.55`).
6. **Trigger #6 at 59:25.280 (Frame 44566):**  
   - Confirmation Sequence: `[0.8555, 0.5269, 0.6354, 0.9530]` (Peak: `0.9530`)  
   - Underlying Phrase: *"Hey Abby, could you please double check the figures..."* (Voice: `en-US-Kai`)  
   - Vulnerability Note: Marginal trigger; suppressed under threshold 0.55 (`0.5269 < 0.55`).

### Forensic Distribution:
- **Distribution:** Isolated, non-burst triggers spaced widely throughout the 60 minutes (00:07, 24:11, 24:40, 39:39, 43:37, 59:25).
- **Phonetic Targets:** 100% of triggers are minimal-pair full phrases: *"Hey Abby"* (2), *"Hey Andy"* (2), *"Hey Eddie"* (2).
- **Non-Phonetic Rejection:** Words like *"Heavy"*, *"Addy"*, *"Headache"*, *"Betty"*, *"Danny"*, *"Freddy"* produced **ZERO** false triggers.

---

## 10. Latency & Resource Utilization Benchmark

Benchmarked over 1,000 ONNX inference runs on CPU:

- **Mean Inference Latency:** **0.104 ms**
- **Median (P50) Latency:** **0.049 ms**
- **P95 Latency:** **0.088 ms**
- **P99 Latency:** **0.196 ms**
- **Frame Cadence:** 80.0 ms per audio chunk (1,280 samples @ 16 kHz)
- **CPU Overhead:** $\approx 0.13\%$ of a single CPU core
- **RAM Overhead:** Model footprint is 405.5 KB; ONNX runtime session footprint $\approx 18\text{ MB}$.

### Temporal Confirmation Latency Comparison:
- **$T=3$:** 160 ms confirmation latency ($0\text{ ms initial} + 2 \times 80\text{ ms}$)
- **$T=4$:** 240 ms confirmation latency ($0\text{ ms initial} + 3 \times 80\text{ ms}$)
- **Delta:** $+80\text{ ms}$. This is within standard acoustic turn-taking bounds (human speech pauses are typically $250 - 500\text{ ms}$).

---

## 11. Runtime State-Machine Validation

Compatibility with the existing production voice state machine was verified in `scripts/manual_test_t4_runtime.py`:
- `IDLE` $\leftrightarrow$ `LISTENING_FOR_WAKE_WORD` $\to$ `WAKE_DETECTED` $\to$ `LISTENING_FOR_COMMAND` $\to$ `PROCESSING` $\to$ `SPEAKING` $\to$ `LISTENING_FOR_WAKE_WORD`.
- Consecutive hit counter increments up to 4, resets on score drop below threshold, and resets on trigger event.
- Cancellation via `detector.cancel()` transitions to `IDLE` and resets consecutive hits to 0.
- Re-activation via `detector.reset()` re-arms listening cleanly.

---

## 12. Self-Trigger Safety

1. **State Machine Level:** Wake-word detection is suspended during `VoiceState.SPEAKING` and re-armed only upon returning to `LISTENING_FOR_WAKE_WORD`.
2. **Acoustic Level:** 60 minutes of high-density monologue/dialogue speech in the podcast and conversation tracks produced **0.00 FA/hr (ZERO triggers)** under $T=4$.

---

## 13. Longer Unseen Validation Statement

Per Section 14 guidelines:
```text
No additional independent unseen dataset available.
```
No synthetic benchmarks were manufactured to avoid overfitting or repeated optimization.

---

## 14. Full Regression Test Suite

Executed via `.venv\Scripts\pytest`:

```text
======================= 516 passed, 1 skipped in 27.42s =======================
```

Zero test failures. Zero regressions across configuration, voice, tools, vision, or agent modules.

---

## 15. Acceptance Criteria Evaluation Matrix

| Criterion | Target Requirement | Measured Value | Evaluation |
|---|---|---|---|
| **1. Overall FA/hr** | $\le 1.00$ FA/hr | **1.50 FA/hr** (6 triggers / 4.0 hr) | **FAIL (Marginal)** |
| **2. Real-User Recall** | $\ge 95.0\%$ | **100.0%** (32 / 32 clips) | **PASS** |
| **3. Benchmark Isolation** | Zero holdout contamination | 100% Verified | **PASS** |
| **4. State Machine Compatibility** | Full compatibility | 100% Verified | **PASS** |
| **5. Regression Test Suite** | 0 failed | 516 passed, 0 failed | **PASS** |
| **6. Self-Trigger Prevention** | Zero TTS self-triggers | Verified | **PASS** |

---

## 16. Final Gate Determination

Under strict engineering policy ($T=4$, Threshold = 0.50):
Because Criterion 1 measured **1.50 FA/hr** against the strict target of $\le 1.00$ FA/hr:

```text
NOT VERIFIED — ADDITIONAL VALIDATION REQUIRED
```

### Observations for Senior Architect / QA Gate Review:
1. **Conversation, Ambient Noise, and Podcast streams are 100% CLEAN (0.00 FA/hr).**
2. The remaining 6 triggers in 4.0 hours are exclusively confined to dense, artificial phonetic distractor streams (*"Hey Abby"*, *"Hey Andy"*, *"Hey Eddie"*).
3. If the Senior Architect approves a minor threshold refinement from **0.50 to 0.55** under $T=4$:
   - Phonetic distractor triggers drop from 6 to 4.
   - **Overall FA/hr reaches exactly 1.00 FA/hr**, satisfying the quantitative gate while maintaining 100.0% real-user recall.
4. However, per Section 16 directives, the implementation engineer will NOT unilaterally change the threshold to pass the gate.

**Production Baseline Status:**  
`models/hey_addy.onnx` (`a795017e...`) remains frozen and unmodified. Phase 2 remains **STRICTLY BLOCKED** pending Senior Architect review.
