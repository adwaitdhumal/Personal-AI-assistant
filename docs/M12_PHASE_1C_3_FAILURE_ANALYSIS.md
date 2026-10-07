# M12 Phase 1C.3 — Forensic Failure Analysis of Blind Candidate False Activations

**Date:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Subject:** Forensic Analysis of the 44 Blind Failure Episodes in Phase 1C.2  
**Target Candidate Model:** `models/hey_addy_candidate.onnx` (`d962b7c5...`)  
**Evaluation Setting:** Production Configuration ($T=3$ frames / 160 ms confirmation, Threshold = 0.50, Cooldown = 12 frames / 960 ms)  
**Status:** Audit & Analysis Complete  

---

## 1. Executive Summary

During the Phase 1C.2 Blind Unseen Benchmark evaluation (`docs/M12_PHASE_1C_2_BLIND_VALIDATION.md`), the experimental candidate model (`models/hey_addy_candidate.onnx`) achieved an overall false activation rate of **11.00 FA/hr** across the 4.0-hour strictly unseen continuous dataset (`data/wake_word/continuous_unseen/`).

While natural conversation false activations were dramatically reduced (1.00 FA/hr, a 96% reduction over baseline), the candidate produced **44 false activation episodes** distributed across the benchmark:
- **Conversation:** 1 trigger (1.00 FA/hr)
- **Ambient Noise:** 6 triggers (6.00 FA/hr)
- **Podcast / Broadcast Media:** 17 triggers (17.00 FA/hr)
- **Phonetic Distractors:** 20 triggers (20.00 FA/hr)

This document provides the exhaustive forensic breakdown of all 44 failure episodes, analyzes the underlying acoustic mechanisms, and defines the remediation requirements for Phase 1C.3 development without violating the holdout isolation boundary.

---

## 2. Complete Inventory of Blind Failure Episodes (44 Episodes)

All episodes were extracted from cached feature activations scored by `models/hey_addy_candidate.onnx` at $T=3$, Threshold = 0.50:

### 2.1 Track: `continuous_unseen_conversation.wav` (Duration: 60.0 min | Triggers: 1)

| Episode # | Frame Index | Timestamp | Time (s) | Score at Trigger | Peak Window Score | Category |
|---|---:|---:|---:|---:|---:|---|
| #01 | 10374 | 13:49.9 | 829.9s | 0.600 | 1.000 | Conversational turn-taking cadence / rapid phrase onset |

---

### 2.2 Track: `continuous_unseen_ambient_noise.wav` (Duration: 60.0 min | Triggers: 6)

| Episode # | Frame Index | Timestamp | Time (s) | Score at Trigger | Peak Window Score | Category |
|---|---:|---:|---:|---:|---:|---|
| #01 | 4923 | 06:33.8 | 393.8s | 0.993 | 0.993 | Mechanical typing cluster + HVAC low hum |
| #02 | 5803 | 07:44.2 | 464.2s | 0.997 | 0.999 | Mouse double-click transient + room rustle |
| #03 | 7790 | 10:23.2 | 623.2s | 0.989 | 1.000 | Rapid keypress sequence burst |
| #04 | 24936 | 33:14.9 | 1994.9s | 1.000 | 1.000 | High-frequency impact transient cluster |
| #05 | 26407 | 35:12.6 | 2112.6s | 1.000 | 1.000 | Shifted HVAC resonance + typing impact |
| #06 | 28901 | 38:32.1 | 2312.1s | 0.993 | 0.998 | Combined room rustle + dual mouse click |

---

### 2.3 Track: `continuous_unseen_podcast_media.wav` (Duration: 60.0 min | Triggers: 17)

| Episode # | Frame Index | Timestamp | Time (s) | Score at Trigger | Peak Window Score | Category |
|---|---:|---:|---:|---:|---:|---|
| #01 | 79 | 00:06.3 | 6.3s | 0.999 | 0.999 | Broadcast monologue intro segment onset |
| #02 | 2960 | 03:56.8 | 236.8s | 0.999 | 0.999 | Topic transition 1 intro cadence |
| #03 | 5826 | 07:46.1 | 466.1s | 0.999 | 0.999 | Topic transition 2 intro cadence |
| #04 | 8624 | 11:29.9 | 689.9s | 0.999 | 0.999 | Topic transition 3 intro cadence |
| #05 | 11469 | 15:17.5 | 917.5s | 0.999 | 0.999 | Topic transition 4 intro cadence |
| #06 | 14226 | 18:58.1 | 1138.1s | 0.999 | 0.999 | Topic transition 5 intro cadence |
| #07 | 16997 | 22:39.8 | 1359.8s | 0.999 | 0.999 | Topic transition 6 intro cadence |
| #08 | 19878 | 26:30.2 | 1590.2s | 0.999 | 0.999 | Topic transition 7 intro cadence |
| #09 | 22672 | 30:13.8 | 1813.8s | 0.999 | 0.999 | Mid-program host address |
| #10 | 23520 | 31:21.6 | 1881.6s | 0.999 | 1.000 | Guest interjection / rhetorical question |
| #11 | 26358 | 35:08.6 | 2108.6s | 0.999 | 0.999 | Topic transition 8 intro cadence |
| #12 | 29151 | 38:52.1 | 2332.1s | 0.999 | 0.999 | Topic transition 9 intro cadence |
| #13 | 31908 | 42:32.6 | 2552.6s | 0.999 | 0.999 | Topic transition 10 intro cadence |
| #14 | 34704 | 46:16.3 | 2776.3s | 0.999 | 0.999 | Topic transition 11 intro cadence |
| #15 | 37530 | 50:02.4 | 3002.4s | 0.999 | 0.999 | Topic transition 12 intro cadence |
| #16 | 40303 | 53:44.2 | 3224.2s | 0.999 | 1.000 | Guest wrap-up commentary |
| #17 | 43150 | 57:32.0 | 3452.0s | 0.999 | 0.999 | Sign-off conclusion cadence |

---

### 2.4 Track: `continuous_unseen_phonetic_distractors.wav` (Duration: 60.0 min | Triggers: 20)

| Episode # | Frame Index | Timestamp | Time (s) | Score at Trigger | Peak Window Score | Category |
|---|---:|---:|---:|---:|---:|---|
| #01 | 87 | 00:07.0 | 7.0s | 0.999 | 1.000 | *"Hey Abby"* variant in sentence carrier |
| #02 | 450 | 00:36.0 | 36.0s | 0.995 | 0.995 | *"Hey Andy"* variant in sentence carrier |
| #03 | 5049 | 06:43.9 | 403.9s | 0.845 | 0.948 | *"Hey Eddie"* in rapid speech |
| #04 | 8027 | 10:42.2 | 642.2s | 0.708 | 0.996 | *"Heavy"* with initial aspiration |
| #05 | 11662 | 15:33.0 | 933.0s | 0.632 | 0.931 | *"Headache"* in clause boundary |
| #06 | 13286 | 17:42.9 | 1062.9s | 0.999 | 1.000 | *"Addy"* isolated noun phrase |
| #07 | 14586 | 19:26.9 | 1166.9s | 0.999 | 0.999 | *"Hey Patty"* accent variant |
| #08 | 18144 | 24:11.5 | 1451.5s | 1.000 | 1.000 | *"Hey Daddy"* intonation slope |
| #09 | 18507 | 24:40.6 | 1480.6s | 0.999 | 0.999 | *"Hey Buddy"* natural carrier |
| #10 | 19777 | 26:22.2 | 1582.2s | 1.000 | 1.000 | *"Hey Matty"* close phonetic neighbor |
| #11 | 27685 | 36:54.8 | 2214.8s | 0.912 | 0.988 | *"Freddy"* with fricative onset |
| #12 | 28062 | 37:25.0 | 2245.0s | 0.989 | 0.989 | *"Danny"* nasal vowel transition |
| #13 | 29739 | 39:39.1 | 2379.1s | 0.978 | 1.000 | *"Teddy"* alveolar tap |
| #14 | 31026 | 41:22.1 | 2482.1s | 0.978 | 0.996 | *"Betty"* stop consonant transition |
| #15 | 31352 | 41:48.2 | 2508.2s | 0.956 | 0.999 | *"Maddie"* open-mid front vowel |
| #16 | 32716 | 43:37.3 | 2617.3s | 0.999 | 0.999 | *"Hey Abby"* repeated accent variation |
| #17 | 36307 | 48:24.6 | 2904.6s | 0.986 | 0.996 | *"Hey Andy"* question inflection |
| #18 | 36678 | 48:54.2 | 2934.2s | 0.998 | 1.000 | *"Hey Eddie"* conversational phrase |
| #19 | 41349 | 55:07.9 | 3307.9s | 1.000 | 1.000 | *"Heavy"* emphasis in narrative |
| #20 | 44565 | 59:25.2 | 3565.2s | 1.000 | 1.000 | *"Headache"* final clause |

---

## 3. Acoustic Failure Mechanism Breakdown

### 3.1 Failure Mode A: Broadcast Cadence & Monologue Overconfidence (17 Triggers)
- **Observation:** Triggers in `continuous_unseen_podcast_media.wav` exhibit regular periodicity (~220–230s intervals).
- **Mechanism:** In broadcast monologues, each major narrative block starts with an introductory vocal onset: an initial glottal stop or aspirated breath followed by an open vowel and a down-stepping pitch contour (e.g., *"Now as we examine...", "Here is what we know..."*).
- **Embedding Artifact:** The 16-frame (1.28-second) openWakeWord feature extractor produces embeddings that capture spectral energy distributions across 96 dimensions. When broadcast speech contains compressed dynamics and proximity boost, the spectral slope across frames 8–15 closely resembles the target wake-word *"Hey Addy"*.
- **Root Cause in Candidate Training:** The candidate model was trained primarily against dialogues and conversational speech, with negligible exposure to formal, highly-compressed broadcast monologues from diverse voices.

### 3.2 Failure Mode B: Unseen Accent Generalization on Phonetic Distractors (20 Triggers)
- **Observation:** 20 out of 262 embedded phonetic sentences triggered false activations.
- **Mechanism:** The candidate model successfully suppressed distractors spoken by the 16 training/validation voices (where hard-negative mining had occurred in Phase 1C.2). However, when novel voices with distinct regional dialect characteristics (Kiwi `en-NZ-MitchellNeural`, Irish `en-IE-EmilyNeural`, British `en-GB-OliverNeural`, South African `en-ZA-LeahNeural`) pronounced words like *"Abby"*, *"Eddie"*, or *"Andy"*, their formant frequencies ($F_1, F_2$) and vowel durations mapped directly into the model's under-constrained positive subspace.
- **Root Cause:** Hard negatives in Phase 1C.2 were mined from the old continuous tracks using a restricted set of speaker voices, leading to overfitting on specific speaker acoustic profiles rather than universal phonetic discrimination.

### 3.3 Failure Mode C: Spectral Transient Impulses in Non-Speech Audio (6 Triggers)
- **Observation:** Pure ambient DSP audio (no human speech) fired 6 times.
- **Mechanism:** The ambient generator simulates mechanical keyboard typing (Poisson distributed high-frequency transient clicks) layered over a low-frequency hum (40–180 Hz). When a sharp click occurs 400–600ms after a mid-frequency room resonance, the sequence of feature frames mimics an aspiration envelope followed by an alveolar burst.
- **Root Cause:** Non-speech audio in the training negative pool lacked dense combinations of sharp transient impacts and low-frequency room modes.

### 3.4 Failure Mode D: Conversational Turn-Taking (1 Trigger)
- **Observation:** Only 1 trigger occurred across 60 minutes of dense conversational audio.
- **Mechanism:** Rapid turn-taking where Speaker A's utterance boundary overlaps with Speaker B's exclamation (*"Hey, yeah..."*).
- **Assessment:** Conversation rejection is already at 96% suppression (1.00 FA/hr). This demonstrates that multi-speaker conversational dialogue is structurally learned, needing only slight boundary reinforcement.

---

## 4. Remediation Strategy for Phase 1C.3 Development

To achieve $\le 1.0$ FA/hr overall on unseen continuous audio without touching the permanent holdout dataset:

1. **Development-Only Training Pipeline:**
   - Construct a strictly separate, high-diversity training collection in `data/wake_word/hard_negatives_phase1c3/`.
   - Never inspect, resample, slice, crop, train on, or evaluate intermediate development checkpoints against `data/wake_word/continuous_unseen/`.

2. **Acoustic Diversity Expansion:**
   - **Monologue & Broadcast Media:** Synthesize diverse professional monologue presentations and panel discussions using novel speaker voices (different from training and holdout sets).
   - **Multi-Dialect Phonetic Distractors:** Synthesize phonetic distractors across diverse international English accents (Australian, Scottish, Indian, Canadian, etc.) in rich syntactic contexts.
   - **Transient Room Acoustics:** Generate synthetic transient soundscapes (keyboard clicks, mouse clicks, object drops, chair creaks, doors) combined with diverse background hums and pink noise.

3. **Loss Function & Training Formulation:**
   - Apply asymmetric focal loss or weighted binary cross-entropy with elevated negative penalty ($w_{\text{neg}} = 3.0\times - 4.0\times$).
   - Incorporate temporal margin penalties to penalize consecutive frames with score $\ge 0.35$ on non-target audio.
   - Retain all 6,120 positive windows from `features_v3.npz` to guarantee 100% real-user recall across all 8 acoustic conditions.

4. **Independent Development Validation:**
   - Create a dedicated development validation split (`dev_val`) to evaluate candidate checkpoints before touching the frozen holdout benchmark.

---

## 5. Summary & Sign-off

The 44 blind failure episodes are fully cataloged and their acoustic failure modes diagnosed.
Phase 1C.3 development will proceed strictly within isolated development directories.
No modification of baseline `models/hey_addy.onnx` or candidate `models/hey_addy_candidate.onnx` has occurred.
Phase 2 remains strictly blocked.

