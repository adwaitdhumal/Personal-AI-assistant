# Architecture Overview

This document describes the architectural principles, component structures, security model, and roadmap design for the Personal AI Desktop Assistant.

---

## Design Principles

The assistant architecture is governed by four primary design pillars:

1. **Clean Architecture**: Business logic and orchestrations are completely decoupled from external frameworks, GUI libraries, and OS-specific automation calls. Dependencies point inwards toward core business protocols.
2. **Separation of Concerns**: Each subsystem (configuration, logging, LLM interaction, audio I/O, tool execution, memory, and persistence) is encapsulated in dedicated packages with explicit boundaries and single responsibilities.
3. **Provider Abstraction**: All external service providers (LLM backends, Speech-to-Text, Text-to-Speech) are defined via static structural typing (`typing.Protocol`). The core system never depends directly on vendor SDKs (e.g., OpenAI, Anthropic, local Ollama); implementations can be swapped without touching core logic.
4. **Security-First**: Autonomous model actions are treated as untrusted inputs. Every tool invocation must be verified against an independent permission layer before OS execution occurs, preventing unintended modifications, directory escape, or arbitrary shell execution.

---

## Current Architecture (M0–M5)

The architecture spans five foundational layers:

```text
+-------------------------------------------------------------+
|                     src/config/settings.py                  |
|  - AppSettings, LoggingSettings, LLMSettings, AudioSettings,|
|    WebSearchSettings (SEARCH_PROVIDER, SEARCH_API_KEY)      |
|  - Layered resolution: Env Vars -> .env file -> Defaults    |
|  - Frozen (immutable) Pydantic models with lru_cache        |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|                     src/voice/service/                      |
|  - VoiceAssistant adapter (Microphone -> STT -> Agent       |
|    -> TTS -> Speaker)                                       |
|  - In-memory AudioData byte buffers (Zero disk logging)     |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|                 src/agent/orchestrator/                     |
|  - AgentOrchestrator coordinating LLM & Tool execution      |
|  - Multi-turn conversation sliding window & tool history    |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|               src/search/ (Web Intelligence)                |
|  - WebSearchProvider protocol (typing.Protocol)             |
|  - Concrete Providers: DuckDuckGo, Tavily, Mock             |
|  - Typed Models: SearchRequest, SearchResultItem, Response  |
|  - Provider Factory: create_web_search_provider()           |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|                     src/tools/                              |
|  - Tool Protocol & BaseTool                                 |
|  - ToolRegistry (Registration, Discovery, Schema export)    |
|  - PermissionManager & PermissionPolicy (SAFE/CONFIRM/BLOCK)|
|  - ToolExecutor (Schema validation, Permission check, Timing|
|  - Tools (M3–M5):                                           |
|    * System Info (`get_system_info`)                        |
|    * App Launcher (`open_application`)                      |
|    * App Status (`get_application_status`)                  |
|    * File Operations (`search_files`, `get_file_metadata`,  |
|      `read_file_text`)                                      |
|    * Controlled Actions: `open_url`, `open_folder`,         |
|      `control_media`, `manage_volume`, `capture_screenshot`,|
|      `get_active_window`                                    |
|    * Web Intelligence: `web_search`                         |
+-------------------------------------------------------------+
```

---

## Tool Execution & Security Model (M3 & M4)

The tool architecture implements a strict defense-in-depth model guaranteeing that the LLM cannot directly execute arbitrary commands:

```text
[ LLM Generation ] ── (Returns native tool_calls or structured JSON)
        │
        ▼
[ Tool Discovery & Lookup ] ── (ToolRegistry verifies tool exists)
        │
        ▼
[ Argument Schema Validation ] ── (Validates types, required keys, bounds)
        │
        ▼
[ Independent Permission Evaluation ] ── (PermissionManager & Policy)
        │
        ├── Pattern / Traversal Violation? ──► [ REJECTED (Blocked) ]
        ├── Blocked Tier? ───────────────────► [ REJECTED (Blocked) ]
        ├── Confirmation Required? ──────────► [ User Consent Required ]
        └── Safe Tier Verified? ─────────────► [ Approved ]
                                                      │
                                                      ▼
                                            [ Tool Executor ]
                                            (Measures timing, catches errors)
                                                      │
                                                      ▼
                                            [ Windows Safe Tool Implementation ]
                                            (Zero-shell, Whitelisted binaries)
                                                      │
                                                      ▼
                                            [ Structured ToolResult ]
                                            (In-memory, structured payload)
                                                      │
                                                      ▼
                                            [ Agent Context & LLM Synthesis ]
```

### Permission Tiers

| Tier | Policy | Handled Tools |
| :--- | :--- | :--- |
| **SAFE** | Auto-execute without user interruption | System metrics (`get_system_info`), Whitelisted app launch (`open_application`), Process status (`get_application_status`), Bounded file search (`search_files`), File metadata (`get_file_metadata`), Read-only text viewer (`read_file_text`), Safe URL navigation (`open_url`), Approved folder viewer (`open_folder`), Media playback (`control_media`), Audio volume inspect/mute (`manage_volume` action `get`/`mute`/`unmute`), In-memory screenshot (`capture_screenshot`), Foreground active window (`get_active_window`), Web search (`web_search`). |
| **CONFIRMATION_REQUIRED** | Requires explicit user consent before execution | Setting audio volume level (`manage_volume` action `set`), potentially modifying or high-impact operations. |
| **BLOCKED** | Unconditionally prohibited by policy | Arbitrary shell execution (`cmd.exe`, `powershell`), shell injection characters (`;`, `|`, `&&`, `$()`), path traversal (`..`), system hive access (`Windows\System32\config`), unapproved executables, dangerous URI protocols (`file://`, `javascript:`, `cmd:`). |

---

## Provider Abstraction Pattern

```text
                              <<Protocol>>
                              LLMProvider
                       + complete() -> LLMResponse
                       + complete_stream() -> AsyncIterator[Chunk]
                                     ▲
                                     │
                +--------------------+--------------------+
                │                                         │
        OpenAIProvider                             MockProvider
    (Cloud gpt-4o / mini)                     (Deterministic testing)


                              <<Protocol>>
                              STTProvider
                       + transcribe(audio) -> STTResponse
                                     ▲
                                     │
                +--------------------+--------------------+
                │                                         │
        OpenAIWhisperProvider                      MockSTTProvider
         (Cloud Whisper-1)                     (Deterministic testing)


                              <<Protocol>>
                              TTSProvider
                       + synthesize(text) -> TTSResponse
                                     ▲
                                     │
                +--------------------+--------------------+
                │                                         │
        WindowsSapiTTSProvider                     OpenAITTSProvider
       (Native offline Windows SAPI)             (Cloud high-fidelity TTS)


                              <<Protocol>>
                           WebSearchProvider
                       + search(request) -> WebSearchResponse
                                     ▲
                                     │
        +----------------------------+----------------------------+
        │                            │                            │
DuckDuckGoSearchProvider    TavilySearchProvider        MockWebSearchProvider
(Public zero-key endpoint)  (Agentic API key search)    (Deterministic tests)


                               <<Protocol>>
                            WakeWordDetector
                       + start() -> None
                       + process_frame(frame) -> WakeDetectionResult
                       + reset() -> None
                       + close() -> None
                                      ▲
                                      │
                 +--------------------+--------------------+
                 │                                         │
       OpenWakeWordDetector                        MockWakeWordDetector
   (Local ONNX-based openWakeWord)                (Deterministic testing)
```

---

## Voice State Machine Lifecycle (M6)

Hands-free and push-to-talk voice interactions are governed by an explicit `VoiceStateMachine` enforcing valid state transitions and preventing invalid re-entrancy or hanging:

```text
               +---------------------------------------------------------+
               │                                                         │
               ▼                                                         │
        +--------------+   Wake word listening   +-----------------------+---+
        │     IDLE     │ --------------------->  │  LISTENING_FOR_WAKE_WORD  │
        +--------------+                         +---------------------------+
          │          ▲                                         │
          │          │                                         │ Wake word detected
          │          │                                         ▼
          │          │       One-shot audio      +---------------------------+
          │          │  +----------------------- │       WAKE_DETECTED       │
          │          │  │                        +---------------------------+
          │ Push-    │  │                                      │
          │ to-talk  │  │                                      │ Two-step flow
          ▼          │  ▼                                      ▼
    +-----------------------+                    +---------------------------+
    │      PROCESSING       │ <----------------- │   LISTENING_FOR_COMMAND   │
    +-----------------------+   Command spoken   +---------------------------+
               │
               │ Response generated & synthesized
               ▼
        +--------------+
        │   SPEAKING   │
        +--------------+
               │
               │ Turn complete + Cooldown timer
               ▼
        +--------------+
        │     IDLE     │
        +--------------+
```

### Self-Activation Prevention
During `SPEAKING` and for an explicit post-speech cooldown period (`activation_cooldown`), wake-word frame processing is suppressed to prevent the assistant from triggering on its own TTS audio output.

---

## Ambient Activation UI Overlay (M6.2)

The assistant features a borderless, non-intrusive edge glow overlay that provides visual feedback across lifecycle states without stealing focus or blocking user interactions:

```text
VoiceStateMachine (Subject)
        │
        │ on_voice_state_changed(old_state, new_state)
        ▼
ActivationUIController (Observer)
        │
        │ set_state(visual_state)
        ▼
AmbientActivationOverlay (Renderer)
        ├── Win32 Layered Window (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        ├── DWM Transparency Color Key (#010101 -> 100% click-through center)
        └── Edge Glow Canvas (30 FPS multi-layer border glow rendering)
```

### Overlay Visual States
- **HIDDEN**: Canvas fully cleared and invisible.
- **ACTIVATING**: High-energy radial edge pulse upon wake-word detection.
- **LISTENING**: Gentle breathing wave along screen perimeter while recording speech.
- **PROCESSING**: Rotating gradient shimmer while LLM and tools execute.
- **SPEAKING**: Rhythmic glowing border synchronized with TTS speech playback.
- **ERROR**: Amber/crimson edge alert pulse on errors.

---

## Screen Vision & Understanding Subsystem (M7)

The Screen Vision subsystem enables on-demand visual screen comprehension with strict security and privacy boundaries:

```text
User Request ("What error is on my screen?")
         ↓
  Voice / Text UI
         ↓
  AgentOrchestrator
         ↓
  Tool Selection (`screen_vision`)
         ↓
  PermissionPolicy (CONFIRMATION_REQUIRED tier)
   ├── Granted ────────┐
   └── Denied ──┐      │
                │      ↓
                │  ScreenVisionService
                │      ↓
                │  ScreenCaptureProvider (MSS in-memory capture)
                │      ↓ (Aspect-ratio preserving Lanczos downsample)
                │  VisionProvider (OpenAI GPT-4o / Mock)
                │      ↓
                │  Structured VisionResponse
                │      ↓
                └─► ToolResult returned to AgentOrchestrator
```

### Privacy & Security Guarantees
1. **Zero Passive Capture**: Screen grabbing is strictly on-demand. No background recording, periodic polling, or video streaming.
2. **Volatile In-Memory Only**: Screenshots are stored purely as volatile byte arrays in memory. Zero unencrypted frames are written to disk.
3. **Log Sanitization**: Raw pixels and base64 payloads are completely excluded from logs, representations (`__repr__`), and traces.
4. **Human-in-the-Loop Confirmation**: Permission tier is enforced as `CONFIRMATION_REQUIRED`. Disallowed calls terminate immediately before screen capture.
5. **No Automation Scope**: Strictly perceptual understanding; no autonomous GUI clicking or typing.

---

## Technology Stack

- **Language Runtime**: Python 3.11+
- **Configuration & Validation**: `pydantic` (v2.5+), `pydantic-settings` (v2.1+)
- **Environment Management**: `python-dotenv` (v1.0+)
- **Structured Logging**: `structlog` (v24.1+)
- **HTTP Client**: `httpx` (v0.27+)
- **Audio Capture & Synthesis**: `sounddevice` (v0.5+), `numpy` (v1.26+), Windows SAPI
- **Wake Word Engine**: `openwakeword` (v0.6+), `onnxruntime` (v1.18+)
- **Desktop UI & Windowing**: `tkinter`, `ctypes` (Win32 DWM / user32 extended window styles)
- **OS & System Metrics**: `psutil` (v5.9+), `ctypes` (Win32 user32 APIs)
- **Windows Core Audio**: `pycaw` (COM API volume management)
- **Display Capture**: `mss` (v10.0+), `pillow` (v10.0+)
- **Testing Framework**: `pytest` (v8.0+), `pytest-asyncio` (v0.23+)
