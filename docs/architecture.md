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

## Current Architecture (M0–M3)

The architecture spans four foundational layers:

```text
+-------------------------------------------------------------+
|                     src/config/settings.py                  |
|  - AppSettings, LoggingSettings, LLMSettings, AudioSettings |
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
|                     src/tools/                              |
|  - Tool Protocol & BaseTool                                 |
|  - ToolRegistry (Registration, Discovery, Schema export)    |
|  - PermissionManager & PermissionPolicy (SAFE/CONFIRM/BLOCK)|
|  - ToolExecutor (Schema validation, Permission check, Timing|
|  - Windows Tools: System Info, App Launcher, File Search/   |
|    Metadata/Read, Process Status                            |
+-------------------------------------------------------------+
```

---

## Tool Execution & Security Model (M3)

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
                                                      │
                                                      ▼
                                            [ Agent Context & LLM Synthesis ]
```

### Permission Tiers

| Tier | Policy | Handled Tools |
| :--- | :--- | :--- |
| **SAFE** | Auto-execute without user interruption | System hardware metrics (`get_system_info`), Whitelisted application launch (`open_application`), Process status (`get_application_status`), Bounded file search (`search_files`), File metadata (`get_file_metadata`), Read-only text viewer (`read_file_text`). |
| **CONFIRMATION_REQUIRED** | Requires explicit user consent before execution | Potentially modifying or high-impact operations (file creation, terminating tasks). |
| **BLOCKED** | Unconditionally prohibited by policy | Arbitrary shell execution (`cmd.exe`, `powershell`), shell injection characters (`;`, `|`, `&&`, `$()`), path traversal (`..`), system hive access (`Windows\System32\config`), unapproved executables. |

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
```

---

## Technology Stack

- **Language Runtime**: Python 3.11+
- **Configuration & Validation**: `pydantic` (v2.5+), `pydantic-settings` (v2.1+)
- **Environment Management**: `python-dotenv` (v1.0+)
- **Structured Logging**: `structlog` (v24.1+)
- **Audio Capture & Synthesis**: `sounddevice` (v0.5+), `numpy` (v1.26+), Windows SAPI
- **OS & System Metrics**: `psutil` (v5.9+)
- **Testing Framework**: `pytest` (v8.0+), `pytest-asyncio` (v0.23+)
