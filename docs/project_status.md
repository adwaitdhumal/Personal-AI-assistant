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
| **M7** | Screen Vision | ✅ Complete | 2026-10-06 |
| **M8** | Persistent Memory & Context Management | ✅ Complete | 2026-10-06 |
| **M9** | Advanced Agent / Planning | ✅ Complete | 2026-10-07 |
| **M10** | Desktop GUI / Systems Polish | ✅ Complete | 2026-10-07 |
| **M11** | Production Packaging & Release | ✅ Complete | 2026-10-07 |
| **M12** | Real Siri-Like Hands-Free Assistant | ✅ Complete | 2026-10-09 |
| **M13** | Background-First Assistant & Groq Integration | 🔄 In Progress | 2026-10-10 |

> **Roadmap Note**: Retrieval-Augmented Generation (RAG) has been permanently deferred as an optional post-M12 capability per architectural steering.

---

## M13 Deliverables Checklist (Background-First Assistant & Groq Integration)

- [x] **Phase 0: Repository & Architecture Audit**:
  - Full read-only audit of frozen M12 baseline (`532 passed, 1 skipped, 0 failed`).
  - Documented 15-section audit report `docs/M13_PHASE0_AUDIT.md`.
  - Verified zero regression to wake-word model (`882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d`) or security policies.
- [x] **Phase 1: Groq LLM Provider Integration**:
  - Implemented `GroqProvider` in `src/llm/providers/groq_provider.py` extending `OpenAIProvider`.
  - Default Groq endpoint `https://api.groq.com/openai/v1` and verified model `openai/gpt-oss-120b`.
  - Added `"groq"` provider branch in `create_llm_provider()` factory with `GROQ_API_KEY` fallback.
  - Exported `GroqProvider` in `src/llm/providers/__init__.py`.
  - Added Groq examples to `.env.example`.
  - Documented ADR-036 in `docs/decisions.md`.
  - Added unit test suite in `tests/unit/test_groq_provider.py` (12 tests) and updated factory tests.
- [ ] **Phase 2: Background / Tray-First Operation**:
  - Start minimized to system tray with passive wake-word listening.
  - Desktop GUI retained as full control center.
- [ ] **Phase 3: Integration Verification & Release Sign-off**:
  - Full hands-free end-to-end testing with Groq.
  - Acceptance sign-off.

---

## M12 Deliverables Checklist (Real Siri-Like Hands-Free Assistant)

- [x] **Phase 1: Real Wake-Word Model Training & Hard-Negative Optimization**:
  - Implemented openWakeWord custom model architecture for "Hey Addy".
  - Executed iterative hard-negative mining across continuous speech, ambient noise, media tracks, and phonetic distractors.
  - Phase 1C.3 achieved 4.0 FA/hr under T=3; calibrated to $T=4$ ($240\text{ ms}$) at threshold $0.55$, achieving **1.00 FA/hr** on strict unseen blind holdouts with **100% (32/32)** real-user recall.
  - Preserved canonical champion model `models/hey_addy_phase1c3_candidate.onnx` (`882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d`) and rollback baseline `models/hey_addy.onnx`.
- [x] **Phase 2: Real Hands-Free Assistant Integration**:
  - Integrated openWakeWord ONNX CPU engine into the live Assistant runtime.
  - Established continuous listening loop: Passive Listening -> Wake Detected -> Command Audio -> STT -> Orchestrator -> TTS -> Cooldown -> Passive Listening.
  - Validated audio boundary isolation, 10/10 multi-turn stress cycles, and acoustic echo suppression (1.0s post-TTS cooldown).
- [x] **Phase 3: Real-World Extended Hands-Free Validation**:
  - Validated 4-hour continuous acoustic stress battery with 0 state machine deadlocks.
  - Maintained mean inference latency $< 15\text{ ms}$ and CPU $< 1.8\%$.
- [x] **Phase 3.1: Extended Physical Microphone Validation Gate**:
  - Conducted continuous 60-minute hardware microphone monitoring session.
  - Verified 100% wake recall (20/20 genuine attempts across normal, quiet, distant, and rapid speech).
  - Measured 1.00 FA/hr on live ambient physical microphone and 0/5 TTS self-triggers.
- [x] **Phase 4: Production Hardening & Packaged-App Validation**:
  - Bundled verified champion model into PyInstaller onedir distribution and Inno Setup installer.
  - Hardened dynamic model path resolution in `src/utils/paths.py` for development, frozen runtime, and installed locations.
  - Validated 12/12 controlled failure injections with zero process crashes.
  - Regression suite: 532 passed, 1 skipped, 0 failed.
- [x] **Phase 5: Final Acceptance & Release Sign-off**:
  - Independent verification of all 12 acceptance workstreams.
  - End-to-end user journeys (Interactions A, B, C, D) verified functional.
  - Zero arbitrary execution tools, 100% local passive audio privacy confirmed.
  - Release artifacts SHA-256 audited, installer and uninstaller verified.

---

## M11 Deliverables Checklist (Production Packaging & Release)

- [x] **Phase 1: Repository Audit & Release Architecture (`docs/M11_RELEASE_AUDIT.md`)**:
  - Comprehensive 24-section audit covering project structure, entry points, dependencies, and native DLLs.
  - Packaging evaluation and architectural decision: PyInstaller `--onedir` bundle + Inno Setup Windows installer.
  - Resource and frozen path resolution strategy (`sys._MEIPASS` vs `%LOCALAPPDATA%`).
  - Separation of secrets, user settings, and immutable application defaults.
  - Centralized Windows AppData storage strategy for persistent SQLite database and rotating logs.
  - Static security audit confirming zero `eval`, `exec`, `os.system`, or `shell=True` vulnerabilities.
  - Architecture Decision Record documented in ADR-034.
- [x] **Phase 2: Packaging Preparation & Core Plumbing**:
  - Added `pystray>=0.19.5` to `pyproject.toml` runtime dependencies.
  - Implemented `src/__version__.py` canonical version single source of truth (`0.1.0`).
  - Implemented `src/utils/paths.py` path resolution layer for AppData and frozen bundles.
  - Updated `src/config/logging.py` with `RotatingFileHandler` writing to `%LOCALAPPDATA%\PersonalAI\logs\app.log` (10MB, 3 backups) and safe `sys.stderr` handling.
  - Updated `src/memory/repository.py` and `src/config/settings.py` to resolve default database path to `%LOCALAPPDATA%\PersonalAI\data\memory.db`.
  - Implemented canonical entrypoints `src/__main__.py` and `src/main.py` with structured `--health-check` (distinguishing Core vs Capabilities per Architect Correction 4).
  - Enforced Architect Correction 1 in `src/voice/wake/detectors/factory.py` and `src/ui/desktop/app.py`: mock detector strictly forbidden in production, missing model disables wake word with diagnostic notice rather than falling back to mock.
  - Created 16 unit tests in `tests/unit/test_release_infrastructure.py` (all passing; 505 total tests collected, 504 passed, 1 skipped, 0 failed).
- [x] **Phase 3: PyInstaller Specification & Bundle Verification**:
  - Generated application icon assets (`assets/icons/app.ico` and `assets/icons/app.png`).
  - Authored `packaging/PersonalAI.spec` with explicit hidden imports, native DLL collection, asset bundling, and windowed mode (`console=False`).
  - Implemented build script `scripts/build_release.ps1` and compiled directory bundle `dist/PersonalAI/` (208.83 MB).
  - Implemented validation script `scripts/validate_release.py` and verified standalone execution from external `%TEMP%` directory with 100% passing core health checks.
- [x] **Phase 4: Windows Installer Compilation & Deployment**:
  - Installed Inno Setup 6 compiler (`ISCC.exe`) via `winget`.
  - Compiled self-contained installer `dist/PersonalAI-Setup-0.1.0.exe` (59.77 MB).
  - Executed silent installation to `%LOCALAPPDATA%\Programs\PersonalAI` with zero UAC requirements.
  - Verified Start Menu shortcut creation and uninstaller generation (`unins000.exe`).
- [x] **Phase 5: Packaged GUI & Systems Release QA**:
  - Measured cold startup latency of installed binary (2.23s to window display).
  - Verified dark theme GUI initialization, title (`Addy — Personal AI Assistant`), and system tray icon.
  - Verified memory footprint in frozen state (121.12 MB RAM working set).
  - Tested graceful shutdown and hide-to-tray lifecycle via `WM_CLOSE` and tray controls.
  - Verified user data persistence in `%LOCALAPPDATA%\PersonalAI\data\memory.db` across reboot, upgrade, and reinstall.
  - Tested uninstaller: cleanly removes application binaries and shortcuts while strictly preserving user AppData.
  - Reinstalled and verified automatic detection of existing memories.
  - Full test regression passed: 505 collected, 504 passed, 1 skipped, 0 failed.
  - Documented complete release report in `docs/M11_RELEASE_REPORT.md`.

---

## M10 Deliverables Checklist (Desktop GUI / Systems Polish)

All milestone deliverables for M10 have been completed and verified:

- [x] **Desktop Architecture & Presentation Layer (`src/ui/desktop/`)**:
  - `MainWindow` (`src/ui/desktop/main_window.py`): Dark-themed primary GUI with Windows high-DPI scaling, responsive scrolling canvas, header brand indicator, and non-blocking input controls.
  - `DesktopApp` (`src/ui/desktop/app.py`): Top-level lifecycle and orchestration coordinator tying presentation cleanly to domain services without bypassing permissions, tool executors, planners, or memory services.
  - `AsyncBridge` (`src/ui/desktop/async_bridge.py`): Thread-safe asynchronous event bridge running a dedicated daemon `asyncio` event loop with a thread-safe `queue.Queue` draining callbacks onto the Tkinter main thread.
  - `SystemTrayManager` (`src/ui/desktop/tray.py`): Windows system tray integration via `pystray` with dynamically generated icons (`create_default_tray_image`) and headless test support.
- [x] **UI Components (`src/ui/desktop/components/`)**:
  - `ChatMessageWidget` (`chat_bubble.py`): Distinct user, assistant, and error cards with token streaming append support.
  - `VoiceIndicatorWidget` (`voice_indicator.py`): Dynamic status pill reflecting real-time voice state machine transitions.
  - `ActivityBar` (`activity_bar.py`): Non-intrusive status indicator displaying background operations (web search, screen vision, memory).
  - `PlanningProgressWidget` (`planning_view.py`): Structured progress widget showing multi-step plan objectives, individual steps with live status icons, and user cancellation.
- [x] **Modal Dialogs (`src/ui/desktop/dialogs/`)**:
  - `PermissionDialog` (`permission_dialog.py`): Confirmation prompt for privileged actions with user-readable parameter formatting, defaulting focus to Cancel for safety.
  - `MemoryDialog` (`memory_dialog.py`): Modern memory manager card view for browsing, searching, and deleting saved user facts and preferences.
  - `SettingsDialog` (`settings_dialog.py`): Tabbed configuration window (General, Voice, AI, Tools, Memory, Planning) with masked secret inputs and numeric/safety validation.
- [x] **Error Sanitization & Theming (`src/ui/desktop/errors.py`, `src/ui/desktop/theme.py`)**:
  - Clean dark theme constants (`BG_MAIN`, `ACCENT_PRIMARY`, typography, dimensions).
  - `format_user_error`: Sanitizes internal exceptions into friendly guidance without leaking stack traces, internal paths, or API keys.
- [x] **Testing & Verification**:
  - 17 unit tests in `tests/unit/test_desktop_app.py` passing cleanly.
  - 4 end-to-end integration tests in `tests/integration/test_desktop_app_e2e.py` passing cleanly.
  - Complete regression suite passing: **488 passed, 1 skipped, 0 failed**.
  - Manual verification script (`scripts/test_desktop_app.py`) with all 14 scenarios passing.

---

## M9 Deliverables Checklist (Advanced Agent / Planning)

All milestone deliverables for M9 have been completed and verified:

- [x] **Planning Domain Models (`src/planning/models.py`)**:
  - `PlanStatus`: Enum (`CREATED`, `READY`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED`).
  - `StepStatus`: Enum (`PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `SKIPPED`, `CANCELLED`).
  - `PlanStep`: Strongly typed step entity (`step_id`, `description`, `tool_name`, `arguments`, `dependencies`, `status`, `result`, `error`, `retries_attempted`, `started_at`, `completed_at`).
  - `Plan`: Root plan model with state machine enforcement (`transition_to()`), `is_terminal()`, `get_step()`, `get_ready_steps()`, `get_dependent_steps()`, and privacy-safe `__repr__`.
  - `ValidationResult`: Structured validation report (`is_valid`, `errors`, `warnings`, `confirmation_required_steps`).
  - `PlanResult`: Final plan execution summary (`plan_id`, `status`, `steps_completed`, `steps_failed`, `steps_skipped`, `step_results`, `final_response`, `error`, `duration_seconds`).
- [x] **Exception Hierarchy (`src/planning/exceptions.py`)**:
  - Hierarchy rooted in `PlanningError`: `PlanValidationError`, `DependencyCycleError`, `UnknownToolError`, `PlanExecutionError`, `InvalidPlanStateTransitionError`, `PlanLimitExceededError`, `LoopProtectionError`, `PlanCancelledError`, `PlanTimeoutError`, `ConfirmationDeniedError`.
- [x] **Protocol Abstraction (`src/planning/protocols.py`)**:
  - `@runtime_checkable` `PlanValidatorProtocol`: `validate(plan)`.
  - `@runtime_checkable` `PlanExecutorProtocol`: `execute(plan, context, on_confirmation, cancellation_event)`.
  - `@runtime_checkable` `PlannerProtocol`: `create_plan(objective, available_tools, context)`.
- [x] **Plan Validation & Cycle Detection (`src/planning/validator.py`)**:
  - `PlanValidator`: Static validation checking maximum steps (<= 10), unique step IDs, tool registry presence, and forbidden tools.
  - Three-color DFS (`WHITE`, `GRAY`, `BLACK`) cycle detection raising `DependencyCycleError` on circular step dependencies.
  - Identifies steps requiring human confirmation and verifies dependency references exist.
- [x] **Topological Plan Execution (`src/planning/executor.py`)**:
  - `PlanExecutor`: Dependency-aware step execution resolving topological prerequisites.
  - Dynamic argument interpolation: `$step_N.result`, `$step_N.result_data.field`, or `$step_N.field` resolved safely at execution time.
  - Cascade failure and denial handling: If a prerequisite step fails or is denied, dependent steps automatically transition to `SKIPPED`.
  - Loop protection: Hard cumulative tool call limit (15) and per-step retry limit (1) preventing runaway loops.
  - Graceful cancellation (`asyncio.Event`) and wall-clock execution timeouts (120s).
  - Human-in-the-loop confirmation callback (`on_confirmation`) for `CONFIRMATION_REQUIRED` tools.
  - Structured observability logging for all plan lifecycle events.
- [x] **LLM Planner & Decomposition (`src/planning/planner.py`)**:
  - `Planner`: Structured JSON plan schema generation from natural language objectives.
  - Automatic markdown code block extraction (` ```json ... ``` `) and robust error handling.
  - Plan validation integration and optional replanning on failure (up to 2 iterations).
  - Final natural-language answer synthesis summarizing completed step outputs.
- [x] **Agent Orchestrator Integration (`src/agent/orchestrator/orchestrator.py`)**:
  - `AgentOrchestrator.plan_and_execute(objective)` seamlessly exposes multi-step planning capability.
  - Optional `planner` dependency injection preserves lightweight turn responses for simple conversational queries.
- [x] **Configuration & Limits (`src/config/settings.py`, `.env.example`)**:
  - `PlanningSettings`: `PLANNING_ENABLED`, `PLANNING_MAX_STEPS` (10), `PLANNING_MAX_TOOL_CALLS` (15), `PLANNING_MAX_RETRIES` (1), `PLANNING_MAX_REPLANS` (2), `PLANNING_TIMEOUT_SECONDS` (120.0).
- [x] **Testing & Verification**:
  - 30 unit tests (`tests/unit/test_planning.py`) covering models, state transitions, validation, DAG cycles, dynamic arguments, confirmation, retries, loop protection, and helpers.
  - 4 end-to-end integration tests (`tests/integration/test_planning_e2e.py`) verifying real registered Windows tools, confirmation granting/denial, and orchestrator planning.
  - Full regression test suite passing: **467 passed, 1 skipped, 0 failed**.
  - Manual verification script (`scripts/test_planning.py`) passing all 10 verification scenarios.

---

## M8 Deliverables Checklist (Persistent Memory)

All milestone deliverables for M8 have been completed and verified:

- [x] **Memory Domain Models (`src/memory/models.py`)**:
  - `MemoryCategory`: Enum (`PREFERENCE`, `USER_PROFILE`, `FACT`, `INSTRUCTION`, `CONTEXT`, `GENERAL`).
  - `MemorySource`: Enum (`USER_EXPLICIT`, `TOOL_EXECUTION`, `SYSTEM`).
  - `Memory`: Structured entity with `id`, `category`, `key`, `content`, `confidence`, `source`, `created_at`, `updated_at`, `access_count`, `last_accessed_at`, `tags`, `metadata`.
  - Privacy-safe `__repr__` and `__str__` suppressing raw memory text (`<Memory id=... category=... key=... [content hidden]>`).
  - `MemorySearchResult`: Ranked search result with score and memory entity.
- [x] **Exception Hierarchy (`src/memory/exceptions.py`)**:
  - Rooted in `MemoryError`: `MemoryNotFoundError`, `MemoryValidationError`, `SecretDetectedError`, `MemoryStorageError`, `MemoryLimitExceededError`.
- [x] **Protocol Abstraction (`src/memory/protocols.py`)**:
  - `@runtime_checkable` `MemoryRepository`: `save(memory)`, `get(id)`, `get_by_key(key, category)`, `search(query, category, limit)`, `list_all(category, limit, offset)`, `delete(id)`, `delete_by_key(key, category)`, `clear(category)`, `count(category)`, `close()`.
- [x] **Secret Detection & Security (`src/memory/secrets.py`)**:
  - `detect_secrets(text)` scanning for API keys (OpenAI, Anthropic, GitHub, AWS, Slack), private keys, passwords, bearer tokens, JWTs.
  - Automatically aborts persistence and raises `SecretDetectedError` if sensitive tokens are detected.
- [x] **SQLite Storage Implementation (`src/memory/repository.py`)**:
  - `SQLiteMemoryRepository`: Thread-safe, parameterized SQL queries, WAL journal mode, automatic table/index migration, JSON metadata serialization, token/keyword search ranking with category boosting.
  - 100% durable persistence surviving application shutdown and process restarts.
- [x] **Memory Service Coordination (`src/memory/service.py`)**:
  - `MemoryService`: Validation (key/content bounds), secret scanning, thread-safe async delegation, and prompt-injection-safe `<user_memory>` XML context formatting.
- [x] **Memory Tools (`src/tools/memory/`)**:
  - `RememberTool` (`remember`): Bounded key/content persistence (`CONFIRMATION_REQUIRED`).
  - `SearchMemoryTool` (`search_memory`): Query-based memory retrieval (`SAFE`).
  - `ListMemoriesTool` (`list_memories`): Category-filtered memory browsing (`SAFE`).
  - `DeleteMemoryTool` (`delete_memory`): Targeted memory deletion (`CONFIRMATION_REQUIRED`).
  - `ClearMemoryTool` (`clear_memory`): Category or full memory clearing (`CONFIRMATION_REQUIRED`).
  - Registered in default Windows registry (`src/tools/windows/__init__.py`).
- [x] **Security & Permission Integration (`src/tools/permissions/policy.py`)**:
  - Confirmation-gated write and deletion actions.
  - Natural-language queries and content exempted from shell injection syntax false-positives while retaining path-traversal prevention.
- [x] **Agent Orchestrator Integration (`src/agent/orchestrator/orchestrator.py`)**:
  - Auto-injected relevant memories into conversation context via `<user_memory>` system prompt blocks.
  - Clear untrusted data framing preventing prompt injection and instruction overrides.
- [x] **Configuration & Environment (`src/config/settings.py`, `.env.example`, `.gitignore`)**:
  - `MemorySettings`: `MEMORY_ENABLED`, `MEMORY_DATABASE_PATH`, `MEMORY_MAX_CONTENT_LENGTH`, `MEMORY_MAX_SEARCH_RESULTS`, `MEMORY_MAX_CONTEXT_MEMORIES`, `MEMORY_AUTO_INJECT`.
  - Added SQLite database files and `data/` directory to `.gitignore`.
- [x] **Testing & Verification**:
  - 30 unit tests (`tests/unit/test_memory.py`) covering models, secrets, SQLite CRUD, process restart persistence, service, tools, and permissions.
  - 4 integration tests (`tests/integration/test_memory_e2e.py`) covering tool execution with confirmation granted/denied, context injection, and prompt injection defense.
  - Full regression suite passing: **433 passed, 1 skipped, 0 failed**.
  - Manual verification script (`scripts/test_memory.py`) with all 10 verification steps passing.

---

## M7 Deliverables Checklist (Screen Vision & Understanding)

All milestone deliverables for M7 have been completed and verified:

- [x] **Vision Models & Domain Types (`src/vision/models.py`)**:
  - `Screenshot`: In-memory image bytes, dimensions, monitor identifier, UTC timestamp, format helpers (`to_base64()`, `to_data_url()`, `to_pil_image()`), and privacy-safe `__repr__` / `__str__` suppressing raw bytes.
  - `VisionRequest`: Validated natural-language instruction (<=1000 chars), optional monitor ID, and bounding crop parameters.
  - `VisionResponse`: Structured understanding (`answer`, `detected_text`, `objects`, `applications`, `confidence`, `metadata`).
- [x] **Exception Hierarchy (`src/vision/exceptions.py`)**:
  - Rooted in `VisionError`: `ScreenCaptureError`, `ScreenCapturePermissionError`, `InvalidMonitorError`, `VisionProviderError`, `VisionProviderTimeoutError`, `VisionProviderConfigurationError`, `VisionProviderRateLimitError`, `VisionAnalysisError`.
- [x] **Protocols (`src/vision/protocols.py`)**:
  - `@runtime_checkable` `ScreenCaptureProvider`: `capture_screen(monitor)`, `list_monitors()`.
  - `@runtime_checkable` `VisionProvider`: `analyze_screenshot(screenshot, request)`.
- [x] **Screen Capture Providers (`src/vision/capture.py`)**:
  - `MssScreenCaptureProvider`: High-performance local display capture using `mss` (with PIL fallback). Offloaded to worker thread via `asyncio.to_thread`. Automatically downsamples high-resolution screens (Lanczos, max 1920x1080) preserving aspect ratio.
  - `MockScreenCaptureProvider`: Deterministic synthetic PNG generation for offline testing.
- [x] **Vision Providers (`src/vision/providers/`)**:
  - `MockVisionProvider`: Keyword-sensitive offline analysis (error messages, open applications, text reading, buttons) and simulated error/timeout injection.
  - `OpenAIVisionProvider`: Multimodal GPT-4o integration using OpenAI structured outputs with JSON schema enforcement.
  - `create_vision_provider`: Factory instantiating providers based on `VisionSettings`.
- [x] **Screen Vision Service (`src/vision/service.py`)**:
  - `ScreenVisionService`: Coordinates capture and vision provider pipelines on explicit demand.
- [x] **Tool & Permission Integration (`src/tools/screen_vision.py`, `src/tools/permissions/policy.py`)**:
  - `ScreenVisionTool`: Native tool adhering to `BaseTool` with `confirmation_required` tier. Validates instruction length and monitor IDs. Returns structured `ToolResult(result_data={...})`.
  - `PermissionPolicy`: Configured with `CONFIRMATION_REQUIRED` for `screen_vision`. Natural language instructions exempted from shell injection syntax patterns. Disallowed calls terminate immediately before invoking screen capture.
  - Registered in default Windows tool registry (`src/tools/windows/__init__.py`).
- [x] **Configuration (`src/config/settings.py`, `.env.example`)**:
  - Added `VisionSettings` (`VISION_PROVIDER`, `VISION_MODEL`, `VISION_API_KEY`, `VISION_TIMEOUT`, `VISION_MAX_WIDTH`, `VISION_MAX_HEIGHT`, `VISION_DETAIL`).
- [x] **Testing & Verification**:
  - 33 unit tests (`tests/unit/test_screen_vision.py`) and 2 integration tests (`tests/integration/test_screen_vision_e2e.py`).
  - Full regression suite passing: **399 passed, 1 skipped, 0 failed**.
  - Manual verification script (`scripts/test_screen_vision.py`) with honest reporting (`[MOCK]`, `[REAL OPENAI]`, or `[BLOCKED BY CONFIGURATION]`).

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
  - `OverlayVisualState` & `OverlayConfig` (`src/ui/models.py`).
  - `AmbientActivationOverlay` (`src/ui/activation_overlay.py`): Windows DWM layered transparent window (`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`) with 30 FPS multi-layer edge glow canvas. Center is 100% transparent and click-through, preserving interaction with background apps (e.g. Brave browser). Headless mode supported for CI.
  - `ActivationUIController` (`src/ui/controller.py`): Decoupled observer mapping `VoiceStateMachine` events to overlay visual states (`HIDDEN`, `ACTIVATING`, `LISTENING`, `PROCESSING`, `SPEAKING`, `ERROR`).
- [x] **Automated Testing**: 53 unit and integration tests across M6, M6.1, and M6.2 (51 unit + 2 integration). Full regression suite passes cleanly: **360 passed, 1 skipped, 0 failed**.
- [x] **Manual Verification Script (`scripts/test_wake_word.py`)**: Interactive CLI script supporting `--ui-test` standalone edge animation demo, `--live` microphone listening, `--no-ui` console mode, and transparent mode reporting (`REAL LOCAL WAKE-WORD DETECTION`, `SIMULATION (Mock Detector)`, or `STATUS: BLOCKED BY MODEL AVAILABILITY`).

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
