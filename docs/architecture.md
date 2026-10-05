# Architecture Overview

This document describes the architectural principles, component structures, security model, and roadmap design for the Personal AI Desktop Assistant.

---

## Design Principles

The assistant architecture is governed by four primary design pillars:

1. **Clean Architecture**: Business logic and orchestrations are completely decoupled from external frameworks, GUI libraries, and OS-specific automation calls. Dependencies point inwards toward core business protocols.
2. **Separation of Concerns**: Each subsystem (configuration, logging, LLM interaction, audio I/O, tool execution, memory, and persistence) is encapsulated in dedicated packages with explicit boundaries and single responsibilities.
3. **Provider Abstraction**: All external service providers (LLM backends, Speech-to-Text, Text-to-Speech) are defined via static structural typing (`typing.Protocol`). The core system never depends directly on vendor SDKs (e.g., OpenAI, Anthropic, local Ollama); implementations can be swapped without touching core logic.
4. **Security-First**: Autonomous model actions are treated as untrusted inputs. Every tool invocation must be verified against an explicit permission layer before OS execution occurs, preventing unintended modifications or arbitrary execution.

---

## Current Architecture (M2 Status)

The assistant features decoupled text orchestration (M1) and a non-invasive voice interface adapter (M2):

```text
                                  [ Microphone ]
                                        |
                                        v (AudioData / PCM WAV)
                             +-----------------------+
                             |      STTProvider      |
                             | (Whisper / Mock STT)  |
                             +-----------------------+
                                        |
                                        v (Transcribed Text)
+-----------------------------------------------------------------------------------+
|                        src/voice/service/voice_assistant.py                       |
|  VoiceAssistant: external adapter connecting audio to the core agent              |
+-----------------------------------------------------------------------------------+
                                        |
                                        v (User Input)
+-----------------------------------------------------------------------------------+
|                       src/agent/orchestrator/orchestrator.py                      |
|  AgentOrchestrator: coordinates input, history, model, and streaming tokens       |
|  (Remains 100% decoupled and independent of audio devices or speech formats)       |
+-----------------------------------------------------------------------------------+
                         |                               |
                         v                               v
+------------------------------------+   +------------------------------------------+
| src/agent/context/conversation.py  |   |        src/llm/providers/factory.py      |
|  - ConversationContext             |   |         - create_llm_provider(settings)  |
|  - Ordered message history         |   +------------------------------------------+
|  - System prompt management        |                     |
|  - Sliding-window pruning          |                     v
+------------------------------------+   +------------------------------------------+
                                         |   src/llm/providers/openai_provider.py   |
                                         |    - OpenAIProvider (AsyncOpenAI client) |
                                         +------------------------------------------+
                                        |
                                        v (Assistant Text Response)
                             +-----------------------+
                             |      TTSProvider      |
                             | (OpenAI / SAPI / Mock)|
                             +-----------------------+
                                        |
                                        v (AudioData / WAV)
                                   [ Speaker ]
```

- **Configuration (`src/config/settings.py`)**: Built on `pydantic-settings` with `AppSettings`, `LLMSettings`, `STTSettings`, `TTSSettings`, and `AudioSettings`.
- **Structured Logging (`src/config/logging.py`)**: Structured contextual key-value logging via `structlog`.
- **LLM Layer (`src/llm/`)**: `LLMProvider` Protocol, domain exceptions (`LLMError`), and concrete `OpenAIProvider`.
- **Conversation Context (`src/agent/context/`)**: Multi-turn history management with sliding-window pruning.
- **Agent Orchestrator (`src/agent/orchestrator/`)**: Pure text conversational coordinator.
- **Voice Subsystem (`src/voice/`)**:
  - `interfaces/`: `STTProvider` and `TTSProvider` protocols, `AudioData` in-memory models, and domain exceptions (`AudioError`, `STTError`, `TTSError`).
  - `stt/`: `OpenAIWhisperSTTProvider` and `MockSTTProvider`.
  - `tts/`: `OpenAITTSProvider`, `WindowsSapiTTSProvider` (offline native Windows), and `MockTTSProvider`.
  - `audio/`: `AudioDeviceManager`, `AudioRecorder`, and `AudioPlayer` wrapping PortAudio (`sounddevice`).
  - `service/`: `VoiceAssistant` adapter executing the complete voice pipeline with graceful degradation.


---

## Target Architecture

The target end-to-end architecture consists of layered subsystems isolating user interfaces from execution engines:

```text
+-----------------------------------------------------------------------------------+
|                                       User                                        |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                   Input Layer                                     |
|               (Desktop GUI / System Tray / Audio STT / Global Hotkeys)            |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                 AI Orchestrator                                   |
|            (Dialogue Flow, Prompt Templating, Agent Execution Loop)               |
+-----------------------------------------+-----------------------------------------+
                                          |
             +----------------------------+----------------------------+
             |                            |                            |
             v                            v                            v
+-------------------------+  +-------------------------+  +-------------------------+
|      LLM Provider       |  |      Memory Engine      |  |     Knowledge (RAG)     |
| (Local / Cloud Protocol)|  | (Short-term / Vector DB)|  | (Local Document Search) |
+-------------------------+  +-------------------------+  +-------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                  Tool Registry                                    |
|             (Function Schemas, Parameter Definitions, Capability Index)           |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                Permission Layer                                   |
|             (Policy Engine: Safe Operations vs Confirmation Gateways)             |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                  Tool Executor                                    |
|          (File System, Process Launch, Windows UI Automation, Shell API)          |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                  Response Layer                                   |
|                  (Formatted Text GUI Display / Text-to-Speech Audio)              |
+-----------------------------------------------------------------------------------+
```

---

## Provider Abstraction Pattern

To avoid vendor lock-in and enable offline execution (e.g., local Whisper and Ollama), all AI and voice services use protocol-based abstraction. Implementations conform structurally without requiring explicit inheritance:

```text
                              <<Protocol>>
                              LLMProvider
                       + complete() -> LLMResponse
                       + complete_stream() -> AsyncIterator[Chunk]
                                    ▲
                                    │
               +--------------------+--------------------+
               │                                         │
       OpenAIProvider                             OllamaProvider
   (Cloud gpt-4o / mini)                     (Local Llama / Mistral)


                              <<Protocol>>
                              STTProvider
                       + transcribe(audio) -> str
                       + transcribe_stream(audio_stream) -> AsyncIterator[str]
                                    ▲
                                    │
               +--------------------+--------------------+
               │                                         │
       LocalWhisperProvider                       CloudSTTProvider
   (Faster-Whisper / ONNX)                   (OpenAI Whisper / Deepgram)


                              <<Protocol>>
                              TTSProvider
                       + synthesize(text) -> bytes
                       + synthesize_stream(text) -> AsyncIterator[bytes]
                                    ▲
                                    │
               +--------------------+--------------------+
               │                                         │
        LocalTTSProvider                          CloudTTSProvider
      (Piper / System SAPI)                    (ElevenLabs / OpenAI TTS)
```

### Key Advantages

- **Duck Typing with Static Type Checking**: Providers satisfy `typing.Protocol` with `@runtime_checkable`, enabling strict `mypy` validation without subclass coupling.
- **Async-First Execution**: All I/O-bound operations use `async` / `await` and asynchronous iterators for low-latency streaming back to the user interface.

---

## Security Model

The assistant integrates deep operating system controls. Because Large Language Models can hallucinate or be targeted by prompt injection, tool execution requires a defense-in-depth security boundary:

```text
[ LLM Generation ]
        │
        ▼
[ Tool Selection ]  ── (Model chooses function & arguments)
        │
        ▼
[ Tool Registry ]   ── (Validates schema, types, and bounds)
        │
        ▼
[ Permission Validation ] ── (Evaluates security category)
        │
        ├── Safe Operation? ──────────────────────────┐
        │                                             │
        └── Sensitive Operation?                      │
                 │                                    │
                 ▼                                    │
        [ User Prompt Modal ]                         │
        (Explicit Confirmation Required)              │
                 │                                    │
        Approved?│                                    │
        ├── No ──┴─► [ Abort with Rejection Notice ]  │
        └── Yes ─┬────────────────────────────────────┘
                 │
                 ▼
        [ Tool Executor ]
                 │
                 ▼
        [ Host OS Execution ] (Windows API / Files / Shell)
```

### Operation Categories

| Category | Policy | Examples |
| :--- | :--- | :--- |
| **Safe Operations** | Auto-execute without user interruption | Read local help, search documentation, query memory, perform calculations, inspect system volume status, retrieve weather. |
| **Confirmation-Required** | Require interactive user consent modal | Writing/deleting local files, launching external executables, executing PowerShell commands, modifying Windows registry, terminating running processes. |

---

## Technology Stack

Current foundation stack (M0):

- **Language Runtime**: Python 3.11+
- **Configuration & Validation**: `pydantic` (v2.5+), `pydantic-settings` (v2.1+)
- **Environment Management**: `python-dotenv` (v1.0+)
- **Structured Logging**: `structlog` (v24.1+)
- **Testing Framework**: `pytest` (v8.0+), `pytest-asyncio` (v0.23+)
