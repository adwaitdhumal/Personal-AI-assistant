# M12 Phase 1C.2 — Fresh Unseen Continuous Benchmark Dataset

**Date Created:** 2026-10-08  
**Milestone:** M12 — Real Siri-Like Hands-Free Assistant  
**Purpose:** Out-of-sample blind verification benchmark for wake-word false activation testing  
**Status:** Frozen (Read-Only, Never to be used for training)

---

## 1. Dataset Overview

This dataset was created to resolve evaluation data leakage identified during the Phase 1C.2 Candidate Verification Gate. The candidate model was trained on hard negatives mined from the original Phase 1C.1 continuous audio tracks (`data/wake_word/continuous/`). This new benchmark in `data/wake_word/continuous_unseen/` provides **4.00 hours of strictly unseen continuous audio** featuring completely unseen speakers, fresh content, and zero data leakage.

- **Total Duration:** Exactly 4.00 hours (240.00 minutes / 14,400.00 seconds)
- **Total Samples:** 230,400,000 samples (57,600,000 samples per track)
- **Audio Format:** 16,000 Hz, 1-channel (mono), 16-bit Linear PCM WAV
- **Wake-Word Positives:** **Zero** (no target phrase *"Hey Addy"* exists in any track)

---

## 2. Benchmark Inventory & Cryptographic Checksums

| Filename | Duration | Total Samples | File Size | SHA-256 Checksum |
|---|---:|---:|---:|---|
| `continuous_unseen_ambient_noise.wav` | 60.00 min | 57,600,000 | 115,200,044 B (109.86 MB) | `36c64add4dc0fb52fe6b14c6d740c7c212976f66a8268e8f6dcb641440cf7bba` |
| `continuous_unseen_conversation.wav` | 60.00 min | 57,600,000 | 115,200,044 B (109.86 MB) | `35ba588e83041229d0b513fae2b11c3aa840b063004e11a170846ba2942a0c76` |
| `continuous_unseen_podcast_media.wav` | 60.00 min | 57,600,000 | 115,200,044 B (109.86 MB) | `7d9da057d1750856212c2530b3cb68742a857d9a989929c242db90de20545751` |
| `continuous_unseen_phonetic_distractors.wav` | 60.00 min | 57,600,000 | 115,200,044 B (109.86 MB) | `815b59ded3732e13c7e63a3622d891ffff39584b642917e2b3b180552eb3eb17` |

---

## 3. Track Profiles & Speaker Separation

### A. Ambient Noise (`continuous_unseen_ambient_noise.wav`)
- **Generation Method:** Algorithmic Digital Signal Processing (non-stationary room acoustics).
- **Acoustic Characteristics:** Low-frequency HVAC resonance (bandpass filtered 40–180 Hz pink/brown noise), broadband air handling hiss, Poisson-distributed mechanical keyboard bursts (simulating active office typing), intermittent mouse clicks, and room rustles.
- **Duration:** 3,600.00 seconds.

### B. Natural Conversation (`continuous_unseen_conversation.wav`)
- **Voices Used (Strictly Unseen):**  
  `en-US-AvaNeural`, `en-US-KaiNeural`, `en-IE-EmilyNeural`, `en-NZ-MitchellNeural`, `en-GB-OliverNeural`, `en-ZA-LeahNeural`, `en-PH-JamesNeural`, `en-SG-LunaNeural`.
- **Dialogue Topics:** Operating system kernel design, planetary geology, specialty coffee roasting, Hellenistic philosophy, deep learning architectures, maritime navigation, compiler optimization, astronomy, renewable energy.
- **Pacing & Dynamics:** Turn-taking transitions with natural pauses (0.4s – 1.8s) and room background noise bed.
- **Duration:** 3,600.00 seconds.

### C. Podcast / Media Broadcast (`continuous_unseen_podcast_media.wav`)
- **Voices Used (Strictly Unseen):**  
  `en-US-AlloyMultilingualNeural`, `en-US-NovaMultilingualNeural`, `en-GB-MaisieNeural`, `en-ZA-LukeNeural`, `en-IE-ConnorNeural`, `en-NZ-MollyNeural`.
- **Content:** Long-form monologues and panel discussions on scientific history, semiconductor manufacturing, microgravity research, digital audio workstations, and cryptographic history.
- **Dynamics:** Broadcast cadence, sponsor segments, natural pauses (0.5s – 2.2s).
- **Duration:** 3,600.00 seconds.

### D. Phonetic Distractors (`continuous_unseen_phonetic_distractors.wav`)
- **Voices Used (Strictly Unseen):**  
  `en-US-AvaNeural`, `en-GB-OliverNeural`, `en-IE-EmilyNeural`, `en-NZ-MitchellNeural`, `en-ZA-LeahNeural`, `en-US-KaiNeural`, `en-IE-ConnorNeural`, `en-NZ-MollyNeural`.
- **Content:** 262 newly authored conversational sentences embedding critical phonetic distractors (*"Hey Abby"*, *"Hey Andy"*, *"Hey Eddie"*, *"Heavy"*, *"Addy"*, *"Headache"*, *"Hey Patty"*, *"Hey Daddy"*, *"Hey Buddy"*, *"Hey Matty"*, *"Betty"*, *"Danny"*, *"Freddy"*, *"Maddie"*, *"Teddy"*).
- **Variations:** Multi-rate synthesis (-10% to +15%), random gain variations (0.75x to 1.15x), inter-sentence natural pauses.
- **Duration:** 3,600.00 seconds.

---

## 4. Leakage & Provenance Certification

1. **No Training Overlap:** None of these files or their constituent audio clips were present in any training, fine-tuning, or hard-negative mining runs.
2. **Speaker Separation:** All voices used in speech tracks are disjoint from the 16 training voices (`TRAIN_SPEAKERS`), 4 validation voices (`VAL_SPEAKERS`), and 4 test voices (`TEST_SPEAKERS`).
3. **Immutability:** This dataset is permanently frozen. No files in this directory may be modified or mined.

