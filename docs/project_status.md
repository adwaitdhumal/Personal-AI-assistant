# Project Status

Tracking project milestones, progress, and deliverable verification for the Personal AI Desktop Assistant.

---

## Milestone Roadmap

| Milestone | Name | Status | Date |
| :--- | :--- | :---: | :--- |
| **M0** | Architecture & Repository Foundation | ✅ Complete | 2026-10-05 |
| **M1** | Basic AI Assistant (Conversation & Context) | ✅ Complete | 2026-10-05 |
| **M2** | Voice Interface (Speech-to-Text & Text-to-Speech) | ✅ Complete | 2026-10-05 |
| **M3** | Tool Execution & PC Control Foundation | ✅ Complete | 2026-10-05 |
| **M4** | Controlled PC Actions & Windows Integration | ✅ Complete | 2026-10-05 |
| **M5** | Web Intelligence | ✅ Complete | 2026-10-05 |
| **M6** | Wake Word / Hands-Free Activation | ✅ Complete | 2026-10-05 |
| **M7** | Screen Vision | ⬜ Not Started | Pending |
| **M8** | Persistent Memory & Context Management | ⬜ Not Started | Pending |
| **M9** | Advanced Agent / Planning | ⬜ Not Started | Pending |
| **M10** | Desktop GUI / Systems Polish | ⬜ Not Started | Pending |

> **Roadmap Note**: Retrieval-Augmented Generation (RAG) has been permanently deferred as an optional post-M10 capability per architectural steering.

---

## M6 Deliverables Checklist (Wake Word / Hands-Free Activation)

All milestone deliverables for M6 have been completed and verified:

- [x] **WakeWordDetector Protocol (`src/voice/wake/interfaces/detector.py`)**: Defined async-first `WakeWordDetector` protocol (`typing.Protocol`) with `@runtime_checkable`, requiring `start()`, `process_frame()`, `reset()`, and `close()`.
- [x] **Typed Wake Models (`src/voice/wake/interfaces/models.py`)**: `WakeWordState`, `WakeWordConfig`, and `WakeDetectionResult` (supporting confidence scores, detected phrase, and `remaining_audio` for one-shot utterances).
- [x] **Wake Word Exception Hierarchy (`src/voice/wake/interfaces/exceptions.py`, `src/voice/interfaces/exceptions.py`)**: `WakeWordError`, `WakeWordConfigError`, `WakeWordTimeoutError`, `WakeWordEngineUnavailableError`, and `InvalidStateTransitionError`.
- [x] **Concrete Detectors (`src/voice/wake/detectors/`)**:
  - `MockWakeWordDetector`: Deterministic, offline wake-word detector with configurable triggers, simulated error injection, and one-shot audio passthrough.
  - `OpenWakeWordDetector`: Local ONNX-based openWakeWord detector. Honestly enforces that custom phrase "Hey Addy" requires a trained `.onnx` model file rather than faking detection.
  - `create_wake_word_detector`: Factory constructing detectors based on settings.
- [x] **Explicit Voice State Machine (`src/voice/service/state_machine.py`)**: `VoiceStateMachine` managing full voice lifecycle (`IDLE`, `LISTENING_FOR_WAKE_WORD`, `WAKE_DETECTED`, `LISTENING_FOR_COMMAND`, `PROCESSING`, `SPEAKING`, `STOPPING`, `ERROR`), transition policy enforcement, and multi-subscriber change notifications.
- [x] **Hands-Free Integration (`src/voice/service/voice_assistant.py`)**:
  - Implemented `listen_for_wake_word()` and `listen_for_wake_word_and_respond()`.
  - Added one-shot utterance support ("Hey Addy, <command>" in single breath).
  - Implemented `run_hands_free()` continuous listening loop with `max_turns` and `asyncio.Event` cancellation.
  - Added self-activation prevention: `activation_cooldown` suppresses wake-word triggers during and immediately following TTS playback.
- [x] **Security Boundary Preservation**: Hands-free voice activation strictly routes commands through `AgentOrchestrator` -> `ToolRegistry` -> `PermissionManager` -> `ToolExecutor`. Whitelist and permission tiers remain non-bypassable.
- [x] **Configuration (`src/config/settings.py`, `.env.example`)**: Added `WakeWordSettings` (`WAKE_WORD_ENABLED`, `WAKE_WORD_DETECTOR`, `WAKE_WORD_PHRASE`, `WAKE_WORD_SENSITIVITY`, `WAKE_WORD_MODEL_PATH`, `WAKE_WORD_COOLDOWN_SECONDS`).
- [x] **Local Wake Word Model Infrastructure (M6.1 - `models/`, `models/README.md`)**:
  - Downloaded official base feature extractor models: `melspectrogram.onnx`, `embedding_model.onnx`, `silero_vad.onnx`.
  - Comprehensive guide documenting the synthetic audio dataset training and ONNX export pipeline for custom "Hey Addy" models.
  - Transparent error handling: `OpenWakeWordDetector` strictly raises `WakeWordConfigError` when a custom phrase lacks a valid `.onnx` model file, avoiding fake detection.
- [x] **Ambient Activation UI Overlay (M6.2 - `src/ui/`)**:
  - `OverlayVisualState` (`HIDDEN`, `ACTIVATING`, `LISTENING`, `PROCESSING`, `SPEAKING`, `DEACTIVATING`, `ERROR`) & `OverlayConfig` (`src/ui/models.py`).
  - `AmbientActivationOverlay` (`src/ui/activation_overlay.py`): Native Win32 DWM 32-bit per-pixel alpha layered window (`UpdateLayeredWindow`, `ULW_ALPHA`, `AC_SRC_ALPHA`) with pure 2D organic floating light clouds on an inward rounded track.
  - **Inward Peak Luminance Profile**: Visual energy peak floats inside the display ($d_{\text{inward}} \approx 42\text{px}$ downscaled), diffusing softly toward the bezel ($\le 0.4$) and center, eliminating hard border strips.
  - **Rounded Track Geometry ($r_{\text{corner}} = 50\text{px}$)**: Eliminates 90-degree corners and linear edge piecewise seams; dynamic orientation $(\sigma_x, \sigma_y)$ follows track tangent.
  - **Wide Dark Gaps & Simultaneous Multi-Color Palette**: 4 drifting clouds leave $>55\%$ perimeter dark; simultaneous Magenta, Cyan, Violet, and Blue active in all states; asynchronous speech cadence in `SPEAKING`.
  - **Button-Origin 4-Phase Activation**: Phase A bloom -> Phase B expanding wavefront -> Phase C ignition -> Phase D ambient takeover.
  - **Hardware Upscaling Pipeline**: $512 \times 288$ NumPy calculation buffer + GDI `StretchBlt(HALFTONE)` hardware upscaling, rendering at 65+ FPS with $<8\%$ CPU. Full click-through center (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`). Headless fallback for CI.
  - `ActivationUIController` (`src/ui/controller.py`): Decoupled observer mapping `VoiceStateMachine` events to overlay visual states, with origin coordinate tracking (`set_origin()`, `activate(origin_x, origin_y)`, `deactivate()`).
- [x] **Automated Testing**: 57 unit and integration tests across M6, M6.1, and M6.2 (55 unit + 2 integration; 17 activation UI unit tests). Full regression suite passes cleanly: **364 passed, 1 skipped, 0 failed**.
- [x] **Manual Verification Script (`scripts/test_wake_word.py`)**: Interactive CLI script supporting `--ui-test` standalone 5-phase Siri-style ambient demo, `--live` microphone listening, `--no-ui` console mode, and transparent mode reporting (`REAL LOCAL WAKE-WORD DETECTION`, `SIMULATION (Mock Detector)`, or `STATUS: BLOCKED BY MODEL AVAILABILITY`).

All milestone deliverables for M5 have been completed and verified:

- [x] **Web Search Protocol (`src/search/interfaces/provider.py`)**: Defined async-first `WebSearchProvider` protocol (`typing.Protocol`) with `@runtime_checkable`.
- [x] **Typed Search Models (`src/search/interfaces/models.py`)**: `SearchRequest` (with query validation and bounds), `SearchResultItem` (title, url, snippet, source domain), and `WebSearchResponse` (query, results, total_results, provider_name, latency_ms).
- [x] **Search Exceptions (`src/search/interfaces/exceptions.py`)**: Exception hierarchy (`WebSearchError`, `WebSearchConfigError`, `WebSearchRateLimitError`, `WebSearchTimeoutError`, `WebSearchProviderError`).
- [x] **Concrete Providers (`src/search/providers/`)**:
  - `DuckDuckGoSearchProvider`: Non-keyed, lightweight web search using `httpx` and standard library `html.parser`.
  - `TavilySearchProvider`: Agentic search API with structured output and credential error translation.
  - `MockWebSearchProvider`: Deterministic, offline provider for unit and integration testing.
  - `create_web_search_provider`: Provider factory reading layered configuration.
- [x] **Explicit WebSearchTool (`src/tools/web/search.py`)**: Concrete `web_search` tool inheriting `BaseTool`. Enforces query validation, length caps (<= 500 chars), result clamping (1-10, default 5), and timeout containment.
- [x] **Configuration Integration (`src/config/settings.py`, `.env.example`)**: Added `WebSearchSettings` (`SEARCH_PROVIDER`, `SEARCH_API_KEY`, `SEARCH_MAX_RESULTS`, `SEARCH_TIMEOUT`).
- [x] **Permission Policy (`src/tools/permissions/policy.py`)**: Evaluates `web_search` as `SAFE`. Natural text queries containing `&`, `$`, `<`, `>` are exempted from shell injection pattern matching without compromising system safety.
- [x] **Tool Registry Integration**: `create_default_windows_registry` automatically pre-populates `web_search`.
- [x] **Agent Orchestrator Integration**: Multi-turn tool calling and source-grounded response generation verified.
- [x] **Automated Testing**: 39 new unit tests + 3 new integration tests. Complete test suite passes: 304 passed, 1 skipped, 0 failed.
- [x] **Manual Verification Script (`scripts/test_web_search.py`)**: Validates configuration, provider factory, missing credentials error containment, mock search, and live search.

---

## M4 Deliverables Checklist (Controlled PC Actions & Windows Integration)

All milestone deliverables for M4 have been completed and verified:

- [x] **Safe URL Tool (`src/tools/windows/open_url.py`)**: `OpenUrlTool` (`open_url`) opening validated HTTP/HTTPS URLs in the default browser. Strict URL parsing blocks malicious pseudo-protocols (`file://`, `javascript:`, `cmd:`, `powershell:`).
- [x] **Safe Folder Tool (`src/tools/windows/open_folder.py`)**: `OpenFolderTool` (`open_folder`) safely launching Windows File Explorer on canonicalized, whitelisted user folders (Downloads, Documents, Desktop, Pictures, Music, Videos, workspace). Blocks path traversal (`..`), root drives (`C:\`), Windows system roots (`C:\Windows`), and Program Files.
- [x] **Media Control Tool (`src/tools/windows/media_control.py`)**: `MediaControlTool` (`control_media`) emitting native Windows virtual key codes (`VK_MEDIA_PLAY_PAUSE`, `VK_MEDIA_NEXT_TRACK`, `VK_MEDIA_PREV_TRACK`, `VK_MEDIA_STOP`) via `ctypes.windll.user32.keybd_event`. Zero shell execution.
- [x] **Volume Control Tool (`src/tools/windows/volume_control.py`)**: `VolumeControlTool` (`manage_volume`) inspecting (`get`), muting (`mute`/`unmute`), and setting (`set`) Windows master output volume via the Windows Core Audio COM API (`pycaw`). Enforces action-aware permission tiers (`manage_volume:set` requires confirmation).
- [x] **Controlled Screenshot Tool (`src/tools/windows/screenshot.py`)**: `ScreenshotTool` (`capture_screenshot`) capturing screens boundedly in memory via `mss`/`Pillow`. Returns structured metadata (dimensions, byte size, format, timestamp) with zero unwanted disk storage. Zero vision/LLM analysis in M4 (reserved for M7).
- [x] **Active Window Tool (`src/tools/windows/active_window.py`)**: `ActiveWindowTool` (`get_active_window`) inspecting the foreground window title and process name via `user32.GetForegroundWindow` and `psutil.Process`.
- [x] **Action-Aware Permissions (`src/tools/permissions/`)**: Enhanced `PermissionPolicy` and `PermissionManager` to evaluate permission tiers based on tool arguments (e.g., `manage_volume` action `set` is `CONFIRMATION_REQUIRED`, while `get` is `SAFE`).
- [x] **Registry Expansion (`src/tools/windows/__init__.py`)**: `create_default_windows_registry()` registers all 12 system & controlled action tools.
- [x] **Automated Testing**: 42 new unit tests across all 6 new tools + 5 new integration tests in `test_tools_orchestration_e2e.py`. Total test suite passes: 262 passed, 1 skipped, 0 failed.
- [x] **Manual Verification**: Updated `scripts/test_tools.py` with demonstrations of M4 tools.

---

## M3 Deliverables Checklist (Tool Execution & PC Control Foundation)

All milestone deliverables for M3 have been completed and verified:

- [x] **Tool Protocol & Base Model (`src/tools/interfaces/`)**: Declarative `Tool` protocol, `BaseTool`, and typed `ToolResult`, `ToolDefinition`, and `ToolCall` models.
- [x] **Tool Registry (`src/tools/registry/`)**: Central registry for tool discovery, lookup, duplicate protection, unregistration, and OpenAI-compatible schema export.
- [x] **Permission Management & Policy (`src/tools/permissions/`)**: Independent `PermissionManager` and `PermissionPolicy` with explicit tiers (`SAFE`, `CONFIRMATION_REQUIRED`, `BLOCKED`). Rejects shell injection patterns and path traversal out of hand.
- [x] **Tool Executor (`src/tools/executor/`)**: Coordinated execution pipeline with pre-execution schema argument validation, permission checks, timing metrics, and non-crashing exception containment.
- [x] **Initial Windows Safe Tools (`src/tools/windows/`)**:
  - `SystemInfoTool` (`get_system_info`): Queries real-time CPU, RAM, disk, and OS platform metrics.
  - `AppLauncherTool` (`open_application`): Strictly whitelisted desktop application launcher (zero shell execution).
  - `AppStatusTool` (`get_application_status`): Process inspector checking running applications and instance counts.
  - `FileSearchTool` (`search_files`): Bounded read-only filename pattern search skipping sensitive/system directories.
  - `FileMetadataTool` (`get_file_metadata`): Inspects file size, timestamps, and attributes without modifying data.
  - `FileReadTool` (`read_file_text`): Safe, size-bounded text reader with binary detection.
- [x] **Agent Orchestrator Integration**: `AgentOrchestrator` seamlessly executes both native `tool_calls` and structured JSON fallback calls, records tool output in context, and prompts for natural-language synthesis.
- [x] **Voice Assistant Compatibility**: Preserved complete transparency for `VoiceAssistant` adapter without audio-layer refactoring.
- [x] **Testing & Verification**: 215 automated tests passing (unit and end-to-end integration) and manual verification script `scripts/test_tools.py`.

---

## M2 Deliverables Checklist (Voice Interface)

- [x] **STT/TTS Protocols**: Strongly-typed `STTProvider` and `TTSProvider` protocols.
- [x] **In-Memory Audio**: `AudioData` buffer model with zero permanent disk writes.
- [x] **STT Providers**: `OpenAIWhisperSTTProvider` cloud and `MockSTTProvider`.
- [x] **TTS Providers**: `WindowsSapiTTSProvider` local offline and `OpenAITTSProvider` cloud.
- [x] **Hardware Management**: `AudioDeviceManager`, `AudioRecorder`, and `AudioPlayer` via `sounddevice`.
- [x] **Voice Assistant Adapter**: `VoiceAssistant` wrapping `AgentOrchestrator` with graceful fallback.

---

## M1 Deliverables Checklist (Basic AI Assistant)

- [x] **Concrete LLM Provider**: `OpenAIProvider` wrapping AsyncOpenAI.
- [x] **Provider Factory**: `create_llm_provider` instantiation factory.
- [x] **Conversation Context**: `ConversationContext` with sliding window pruning.
- [x] **Agent Orchestrator**: `AgentOrchestrator` text pipeline.
- [x] **Interactive CLI**: `scripts/run_assistant.py` REPL.

---

## M0 Deliverables Checklist (Architecture & Foundation)

- [x] **Git Repository Setup**: Repository initialized with standard `.gitignore`.
- [x] **Packaging (`pyproject.toml`)**: Modern PEP 621 packaging standard.
- [x] **Configuration System (`src/config/settings.py`)**: Layered settings using `pydantic-settings`.
- [x] **Structured Logging (`src/config/logging.py`)**: Centralized `structlog` setup.
- [x] **LLM Provider Interface (`src/llm/interfaces/`)**: Asynchronous `LLMProvider` Protocol.
