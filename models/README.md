# Wake Word Models Directory

This directory stores trained ONNX models for local neural wake-word detection.

---

## Architecture Overview (M6.1)

The assistant uses **openWakeWord** with **ONNX Runtime** for 100% local, privacy-first, zero-cloud wake word inference.

```text
Microphone (16kHz 16-bit PCM)
    ↓
AudioFeatures (melspectrogram.onnx + embedding_model.onnx)
    ↓ (16 × 96 embedding frames)
Target Model (e.g. models/hey_addy.onnx)
    ↓
Activation Score [0.0 – 1.0]
    ↓ (if score >= sensitivity)
VoiceStateMachine: WAKE_DETECTED
```

---

## Built-In Models vs. Custom Phrase Models

`openWakeWord` includes out-of-the-box pre-trained models for standard benchmark phrases:
- `alexa`
- `hey_jarvis`
- `hey_mycroft`
- `timer`
- `weather`

For the project's custom phrase **"Hey Addy"**, a dedicated custom-trained ONNX model is required:
```text
models/hey_addy.onnx
```

---

## How to Generate / Train a Custom "Hey Addy" Model

To train a high-accuracy, production-grade `hey_addy.onnx` classifier without false triggers:

### 1. Synthetic Audio Generation
Using openWakeWord's official dataset generation pipeline:
- Generate 2,000–5,000 synthetic audio clips of the target phrase *"Hey Addy"* using multiple TTS voices (e.g. Piper TTS, Coqui TTS).
- Include variations with diverse pitch, speed, and acoustic reverberation.
- Generate phonetically similar negative clips (e.g. *"Hey Abby"*, *"Hey Eddie"*, *"Heavy"*, *"Headache"*, *"Hey Daddy"*).

### 2. Feature Extraction
Run all positive and negative audio samples through openWakeWord's feature extractor:
```python
from openwakeword.utils import AudioFeatures

features = AudioFeatures(inference_framework="onnx")
# Extracts 16 × 96 embeddings (1536 float values per 1.28s audio window)
```

### 3. Model Training
Train a 2-layer Feedforward Classifier (MLP):
- Input: `[1, 16, 96]` (flattened to 1536)
- Hidden Layer 1: Linear(1536, 64) + ReLU
- Hidden Layer 2: Linear(64, 32) + ReLU
- Output: Linear(32, 1) + Sigmoid

### 4. ONNX Export
Export the trained PyTorch/scikit-learn weights to ONNX format:
- Input node name: `onnx::Flatten_0` or `input`, shape: `[1, 16, 96]`
- Output node shape: `[1, 1]` float

### 5. Deployment
Place the resulting ONNX file here:
```text
models/hey_addy.onnx
```
And configure `.env`:
```env
WAKE_WORD_ENABLED=true
WAKE_WORD_DETECTOR=openwakeword
WAKE_WORD_PHRASE=Hey Addy
WAKE_WORD_SENSITIVITY=0.5
WAKE_WORD_MODEL_PATH=models/hey_addy.onnx
```

---

## Security & Privacy Verification

- Wake word inference runs **strictly on local CPU** via ONNX Runtime.
- **Zero audio is streamed or uploaded** to any cloud service while listening for the wake word.
- No arbitrary shell or subprocess execution paths exist within the wake-word or UI subsystems.
