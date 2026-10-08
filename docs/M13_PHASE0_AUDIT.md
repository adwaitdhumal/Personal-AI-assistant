# M13 Phase 0 — Architecture & Repository Audit

**Audit Date**: 2026-10-09
**Auditor**: Implementation Engineer (read-only pass)
**Status**: AUDIT ONLY — No code changes made

---

## 1. Executive Summary

This document is the authoritative Phase 0 audit for Milestone 13 (M13). Its purpose is to perform a complete, read-only analysis of the M12 release baseline, assess the codebase's readiness to accept M13 features, and produce a concrete implementation plan. No implementation was performed during this audit.

**M12 Baseline**: Release `v0.1.0`, commit `4fd16de`, branch `master`. The working tree contains one unstaged change (`docs/M12_FINAL_ACCEPTANCE.md` modified). This is a documentation file only; all production code is frozen at the M12 state. No production code was touched during this audit.

**M13 Goals** (from specification):
1. Groq as an additional online LLM provider (OpenAI-compatible API)
2. Background/tray-first operation (app starts minimized to tray)
3. Passive "Hey Addy" activation visible as the primary UX
4. Ambient activation UI (already exists from M12)
5. Existing desktop GUI retained as a control center
6. No regression to M12 functionality or security

**Phase 0 Verdict**: **PHASE 0 PASS — READY FOR M13 IMPLEMENTATION**

The M12 codebase is architecturally well-positioned for all five M13 goals. Critical path items are identified and ordered in Section 13.

---

## 2. Git Baseline

| Item | Value |
|:---|:---|
| Branch | `master` |
| HEAD commit | `4fd16de` |
| Commit message | `chore(release): finalize M12 acceptance and release sign-off` |
| Release tag | `v0.1.0` |
| Working tree | One unstaged modification: `docs/M12_FINAL_ACCEPTANCE.md` (documentation file only) |
| Staged changes | None |
| Untracked files | None |

**Recent commits (last 5)**:
```
4fd16de chore(release): finalize M12 acceptance and release sign-off
8b78ddd feat(release): complete M12 Phase 4 production hardening
92b58b1 feat(wake-word): complete M12 Phase 3.1 extended physical microphone validation
aa8ad16 feat(wake-word): complete M12 Phase 3 real-world extended hands-free validation
d571a03 feat(wake-word): complete M12 Phase 2 real hands-free assistant integration
```

> [!NOTE]
> The one modified file (`docs/M12_FINAL_ACCEPTANCE.md`) does not affect any production module, test, configuration, or wake-word model. It is documentation only. M12 production code is intact and frozen.

---

## 3. Current Architecture

### 3.1 Repository Structure

```
g:\Personal AI assistant\
├── src/
│   ├── agent/
│   │   ├── context/              # ConversationContext (sliding window)
│   │   └── orchestrator/         # AgentOrchestrator (LLM ↔ tool loop)
│   ├── config/
│   │   ├── logging.py            # structlog + RotatingFileHandler
│   │   └── settings.py           # pydantic-settings, all sub-settings
│   ├── llm/
│   │   ├── interfaces/           # LLMProvider protocol, models, exceptions
│   │   └── providers/            # OpenAIProvider + factory
│   ├── memory/                   # SQLite memory, service, tools
│   ├── planning/                 # Planner, PlanExecutor, validator
│   ├── search/                   # Web search providers (DuckDuckGo, Tavily)
│   ├── tools/
│   │   ├── executor/             # ToolExecutor
│   │   ├── memory/               # 5 memory tools
│   │   ├── permissions/          # PermissionManager, PermissionPolicy
│   │   ├── registry/             # ToolRegistry
│   │   ├── web/                  # web_search tool
│   │   └── windows/              # 14 Windows-specific safe tools
│   ├── ui/
│   │   ├── activation_overlay.py # AmbientActivationOverlay (DWM layered)
│   │   ├── controller.py         # ActivationUIController
│   │   ├── models.py             # OverlayConfig, OverlayVisualState
│   │   └── desktop/
│   │       ├── app.py            # DesktopApp (lifecycle coordinator)
│   │       ├── async_bridge.py   # AsyncBridge (thread-safe asyncio ↔ Tk)
│   │       ├── main_window.py    # MainWindow (Tkinter dark theme)
│   │       ├── tray.py           # SystemTrayManager (pystray)
│   │       ├── components/       # Chat bubbles, voice indicator, activity bar
│   │       └── dialogs/          # Permission, Memory, Settings dialogs
│   ├── utils/
│   │   └── paths.py              # resolve_model_path(), resolve_database_path()
│   ├── vision/                   # Screen capture + GPT-4o vision
│   └── voice/
│       ├── audio/                # AudioRecorder, AudioPlayer
│       ├── interfaces/           # AudioData, exceptions
│       ├── service/
│       │   ├── state_machine.py  # VoiceStateMachine (8-state FSM)
│       │   └── voice_assistant.py # VoiceAssistant, run_hands_free()
│       ├── stt/                  # STT providers (OpenAI Whisper, SAPI mock)
│       ├── tts/                  # TTS providers (SAPI local, OpenAI)
│       └── wake/
│           ├── detectors/        # OpenWakeWordDetector, MockDetector, factory
│           └── interfaces/       # WakeWordDetector protocol, models, exceptions
├── models/
│   ├── hey_addy_phase1c3_candidate.onnx  # Production model (FROZEN)
│   ├── hey_addy.onnx                      # Rollback baseline (FROZEN)
│   ├── melspectrogram.onnx                # OWW feature extractor
│   ├── embedding_model.onnx               # OWW embeddings
│   └── silero_vad.onnx                    # VAD
├── tests/
│   ├── unit/          # 47 unit test files
│   └── integration/   # 8 integration test files
├── docs/              # Architecture, ADRs, project_status, M12 acceptance
├── scripts/           # Build, validation, manual test scripts
├── assets/            # Icons (app.ico, app.png)
├── packaging/         # PersonalAI.spec (PyInstaller)
├── pyproject.toml     # PEP 621, version=0.1.0
└── .env.example       # Environment variable template
```

### 3.2 Dependency Diagram (Current M12)

```
User Input (text/voice)
        │
        ▼
┌───────────────────────┐
│  DesktopApp           │  ← Tkinter MainWindow + SystemTrayManager
│  (ui/desktop/app.py)  │     + AmbientActivationOverlay
└──────────┬────────────┘
           │ injected
           ▼
┌───────────────────────┐    ┌──────────────────────┐
│  AgentOrchestrator    │◄───│  MemoryService        │
│  (agent/orchestrator) │    │  (SQLite)             │
│                       │◄───│  Planner              │
│                       │◄───│  ToolExecutor         │
└──────────┬────────────┘    └──────────────────────┘
           │ LLMProvider.complete()
           ▼
┌───────────────────────┐    Groq target  (M13)
│  OpenAIProvider       │──────────────────────────►
│  (base_url=None →     │    → Groq base_url
│   api.openai.com)     │    → groq-compatible model
└───────────────────────┘

VoiceAssistant (voice/service/)
  ├── STT: OpenAI Whisper / SAPI
  ├── TTS: SAPI / OpenAI
  ├── Wake: OpenWakeWordDetector (ONNX, CPU)
  └── StateMachine → DesktopApp.on_voice_state_changed()
```

---

## 4. LLM Provider Extension Analysis

### 4.1 Existing Provider Architecture

The LLM layer is built on the `typing.Protocol` pattern (ADR-004). The `LLMProvider` interface ([`src/llm/interfaces/provider.py`](file:///g:/Personal AI assistant/src/llm/interfaces/provider.py)) defines three required members:

- `provider_name: str` (property)
- `async complete(messages, **kwargs) -> LLMResponse`
- `async complete_stream(messages, **kwargs) -> AsyncIterator[LLMResponseChunk]`

The existing `OpenAIProvider` ([`src/llm/providers/openai_provider.py`](file:///g:/Personal AI assistant/src/llm/providers/openai_provider.py)) already accepts `base_url: str | None`. When `base_url` is provided, it is passed directly to `AsyncOpenAI(base_url=..., api_key=...)`.

**This is the critical finding for Groq integration**: Groq's API is fully OpenAI-compatible. `AsyncOpenAI(base_url="https://api.groq.com/openai/v1", api_key=GROQ_API_KEY)` is the officially documented Groq Python integration pattern. The existing `OpenAIProvider` class can serve Groq without modification — only the `base_url`, `api_key`, and model name need to differ.

### 4.2 Current Provider Factory

The factory ([`src/llm/providers/factory.py`](file:///g:/Personal AI assistant/src/llm/providers/factory.py)) currently supports only `"openai"`. It raises `ValueError` for any other `provider` string.

**For M13**, the factory needs to be extended with a `"groq"` branch that instantiates `OpenAIProvider` (or a thin `GroqProvider` subclass) with Groq's `base_url` and the configured Groq API key.

### 4.3 Settings Layer Analysis

[`src/config/settings.py`](file:///g:/Personal AI assistant/src/config/settings.py) defines `LLMSettings` with env prefix `LLM_`:

```python
class LLMSettings(BaseSettings):
    provider: str = ""
    model: str = ""
    api_key: str = ""
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout: float = 30.0
    base_url: str | None = None
```

The `base_url` field already exists and flows through to `OpenAIProvider`. For Groq, the user would set:
```env
LLM_PROVIDER=groq
LLM_API_KEY=gsk_...
LLM_MODEL=llama3-70b-8192        # or mixtral-8x7b-32768, etc.
LLM_BASE_URL=https://api.groq.com/openai/v1
```

Alternatively, a dedicated `GROQ_API_KEY` env var can be added without breaking existing `LLM_API_KEY` usage.

### 4.4 Exception Compatibility

Groq's Python SDK re-exports the same `openai` exception hierarchy. `OpenAIProvider`'s exception translation (Auth, RateLimit, Timeout, Connection, APIError) will work for Groq without modification.

### 4.5 Groq-Specific Considerations

| Consideration | Detail |
|:---|:---|
| Tool calling | Groq supports OpenAI-compatible `tools` schema. Orchestrator's `tools` kwarg passthrough works. |
| Streaming | Groq streaming is OpenAI-compatible. `complete_stream` works unchanged. |
| Rate limits | Groq Free tier: 30 req/min, 14,400 req/day. Rate limit errors will be translated to `LLMRateLimitError`. |
| Model names | `llama3-70b-8192`, `llama3-8b-8192`, `mixtral-8x7b-32768`, `gemma-7b-it`. Must be configurable. |
| Max tokens | Model-specific. `llama3-70b-8192` supports 8,192. Default `max_tokens=4096` is safe. |
| Temperature | Groq supports standard 0.0–2.0 range. No change needed. |
| No `base_url` auto-detection | Unlike OpenAI, `base_url` must be set explicitly or the factory must set it from `provider="groq"`. |

---

## 5. Groq Integration Design (Design Only)

This section describes the implementation design. **Nothing has been implemented.**

### 5.1 Option A: Factory-Resolved (Recommended)

Extend `create_llm_provider()` to detect `provider == "groq"` and instantiate `OpenAIProvider` with the Groq base URL automatically:

```python
# DESIGN ONLY — not implemented
if provider_name == "groq":
    return OpenAIProvider(
        api_key=settings.api_key,          # GROQ_API_KEY or LLM_API_KEY
        model=settings.model or "llama3-70b-8192",
        base_url=settings.base_url or "https://api.groq.com/openai/v1",
        timeout=settings.timeout,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
    )
```

`provider_name` would return `"groq"` to distinguish from OpenAI in logs.

### 5.2 Option B: Named GroqProvider (Alternative)

A thin wrapper `GroqProvider` that overrides `provider_name` and sets `base_url`:

```python
# DESIGN ONLY — not implemented
class GroqProvider(OpenAIProvider):
    @property
    def provider_name(self) -> str:
        return "groq"
```

Option A is preferred — less code, same behavior, Groq is truly just OpenAI with a different URL.

### 5.3 Settings Design

Two approaches:

**A. Extend `LLMSettings`** with `groq_api_key: str = ""` (env: `GROQ_API_KEY`). The factory picks `api_key` from `groq_api_key` when `provider == "groq"`, falling back to `api_key`.

**B. Keep existing `LLMSettings`** unchanged. The user sets `LLM_API_KEY` to their Groq API key when `LLM_PROVIDER=groq`. Simpler, fewer settings.

Option B is recommended for M13 simplicity; Option A can be added when dual-provider support (simultaneous OpenAI + Groq) is needed.

### 5.4 UI Settings Dialog

`SettingsDialog` ([`src/ui/desktop/dialogs/settings_dialog.py`](file:///g:/Personal AI assistant/src/ui/desktop/dialogs/settings_dialog.py)) will need an "AI Provider" dropdown updated to include `"groq"` and a Groq model selector. This is a UI-only change; no architecture change.

### 5.5 pyproject.toml

Groq does **not** require a separate SDK package. It is accessed through the existing `openai>=1.30.0` SDK with `base_url` parameter. No new dependency is needed.

---

## 6. Desktop/Tray Architecture Analysis

### 6.1 Current Startup Behavior

[`src/main.py`](file:///g:/Personal AI assistant/src/main.py) and [`src/__main__.py`](file:///g:/Personal AI assistant/src/__main__.py) call `DesktopApp.run()` which:
1. Calls `start()`:
   - Starts `AsyncBridge`
   - Creates `MainWindow` (Tkinter)
   - Creates `SystemTrayManager` and calls `tray_manager.start()`
   - Subscribes voice state listener
   - Starts `ActivationUIController`
2. Calls `window.mainloop()` — enters Tkinter event loop

**Current behavior**: MainWindow is created on startup and shown by default.

### 6.2 Required Change for Tray-First Mode

For M13 "background/tray-first" operation, the application should start with the main window **hidden** (withdrawn) rather than visible. The window should appear only when:
- User double-clicks tray icon / selects "Open Addy"
- User triggers "Hey Addy" and wants to inspect the conversation log

**Implementation approach** (design only):
- Add a `start_minimized: bool` flag to `AppSettings` (env: `APP_START_MINIMIZED`, default: `True` for frozen production)
- In `DesktopApp.start()`, after creating `MainWindow`, conditionally call `self.window.withdraw()` if `start_minimized=True`
- The hands-free listening loop (`start_hands_free_listening()`) should be called automatically on startup when tray-first mode is active

### 6.3 Single-Instance Protection

No single-instance mechanism currently exists. If the user launches two instances from the tray, both will start. For M13 tray-first mode, a mutex (`ctypes.windll.kernel32.CreateMutexW`) or a socket-based lock should be added to `src/main.py` to prevent duplicate tray icons.

### 6.4 Auto-Start Hands-Free on Launch

`DesktopApp.start_hands_free_listening()` currently must be called explicitly (it is not called automatically in `start()`). For tray-first mode, this should be automatically triggered at app startup when a wake detector is configured.

### 6.5 Tray Menu Extension

Current tray menu:
```
Open Addy
Start Listening / Stop Listening
Settings
───────────────
Quit
```

For M13 "Hey Addy" tray-first, no additional items are required. The existing "Start Listening / Stop Listening" item can toggle `start_hands_free_listening()` / `stop_hands_free_listening()`.

### 6.6 AsyncBridge and Headless Mode

`AsyncBridge` already supports headless mode. `SystemTrayManager` has `headless=True` bypass. Both are production-safe for tray-first operation.

---

## 7. Wake-Word Integration Analysis

### 7.1 Production Configuration (Frozen)

| Parameter | Value |
|:---|:---|
| Model | `models/hey_addy_phase1c3_candidate.onnx` |
| SHA-256 | `882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d` |
| Threshold | `0.55` |
| Temporal confirmation | T=4 frames / 240 ms |
| Cooldown | 12 frames / ~960 ms |
| Post-TTS cooldown | 1.0 s |
| Real-user recall | 100% (32/32) |
| Blind holdout FA/hr | 1.00 FA/hr |

All production invariants in `settings.py` and `openwakeword_detector.py` are intact and verified.

### 7.2 State Machine Health

`VoiceStateMachine` ([`src/voice/service/state_machine.py`](file:///g:/Personal AI assistant/src/voice/service/state_machine.py)) manages 8 states: `IDLE`, `LISTENING_FOR_WAKE_WORD`, `WAKE_DETECTED`, `LISTENING_FOR_COMMAND`, `PROCESSING`, `SPEAKING`, `STOPPING`, `ERROR`.

The state machine's listener subscription (`add_listener`) is correctly used by `DesktopApp.on_voice_state_changed()` to update both the `MainWindow` and `AmbientActivationOverlay`.

### 7.3 M13 Impact Assessment

M13 wake-word changes required: **None.** The wake detection pipeline is correct and approved. Tray-first mode simply means `start_hands_free_listening()` is called at startup rather than on user demand.

### 7.4 Production Guard Verification

`WakeWordSettings._sync_threshold_and_sensitivity()` enforces `detector = "openwakeword"` in production. `create_wake_word_detector()` raises `WakeWordConfigError` on mock in production. `DesktopApp._initialize_default_voice_assistant()` logs a warning and disables wake (not falls back to mock) if the model file is missing. All guards verified intact.

---

## 8. Security Impact Analysis

### 8.1 Tool Security

19 tools registered via `create_default_windows_registry()`. Verified zero `eval`, `exec`, `os.system`, or `shell=True` usage across all tools.

**Permission tiers (verified)**:

| Tool | Tier |
|:---|:---|
| `get_system_info`, `get_application_status`, `search_files`, `get_file_metadata`, `read_file_text`, `open_url`, `open_folder`, `control_media`, `capture_screenshot`, `get_active_window`, `web_search`, `search_memory`, `list_memories` | `SAFE` |
| `manage_volume` (set action), `screen_vision`, `remember`, `delete_memory`, `clear_memory` | `CONFIRMATION_REQUIRED` |
| `open_application` | `SAFE` (whitelist-enforced) |

### 8.2 Groq Security Impact

Adding Groq as a provider introduces **no new security surface**:
- Tool execution pipeline is provider-agnostic — Groq responses pass through the same `ToolRegistry` → `PermissionManager` → `ToolExecutor` path
- `GROQ_API_KEY` is treated the same as `OPENAI_API_KEY` — loaded from env/`.env`, never logged
- No new network access pattern (HTTPS to Groq's API is identical to OpenAI)
- No new tool is added in M13 Phase 1

### 8.3 Tray-First Security Impact

Tray-first startup changes the UX flow but not the security model:
- `start_hands_free_listening()` uses the same `VoiceAssistant` → `AgentOrchestrator` pipeline
- `PermissionManager.evaluate()` still gates all `CONFIRMATION_REQUIRED` actions
- The confirmation dialog requires the `MainWindow` to exist (permission dialogs pop the window); the window is hidden, not destroyed — `window.deiconify()` is called before dialog creation

### 8.4 Memory Injection / Prompt Injection Defense

Unchanged from M12. Memory is injected in `<user_memory>...</user_memory>` XML framing. Not modified in M13.

### 8.5 Single-Instance Mutex

Adding a Windows mutex for single-instance protection (recommended for M13) has no security risk — it is a standard Windows pattern.

---

## 9. Test Baseline

### 9.1 Full Regression Result

```
Pytest command: .venv\Scripts\pytest -q
Collected:      533 items
Passed:         532
Skipped:        1
Failed:         0
Duration:       50.27 s
```

**Test baseline confirmed: 532 passed, 1 skipped, 0 failed.** This matches the M12 Phase 5 acceptance record exactly.

### 9.2 Test File Inventory

| Category | Count | Location |
|:---|:---:|:---|
| Unit tests | 47 files | `tests/unit/` |
| Integration tests | 8 files | `tests/integration/` |
| **Total** | **55 files** | |

### 9.3 Coverage by Module

| Area | Test File(s) |
|:---|:---|
| Config / Settings | `test_config.py` |
| LLM Interfaces | `test_llm_interfaces.py`, `test_llm_exceptions.py` |
| OpenAI Provider | `test_openai_provider.py`, `test_provider_factory.py` |
| Orchestrator | `test_orchestrator.py` |
| Tools (all) | `test_tool_executor.py`, `test_tool_registry.py`, `test_permission_manager.py` + 12 individual tool tests |
| Voice | `test_voice_assistant.py`, `test_voice_state_machine.py`, `test_hands_free_voice_assistant.py` |
| Wake Word | `test_wake_detectors.py`, `test_wake_models_and_exceptions.py`, `test_hey_addy_model.py` |
| Memory | `test_memory.py` |
| Planning | `test_planning.py` |
| Desktop UI | `test_desktop_app.py` |
| Activation UI | `test_activation_ui.py` |
| Release infrastructure | `test_release_infrastructure.py` |
| Integration (E2E) | `test_voice_e2e.py`, `test_hands_free_e2e.py`, `test_hands_free_integration.py`, `test_tools_orchestration_e2e.py`, `test_planning_e2e.py`, `test_memory_e2e.py`, `test_screen_vision_e2e.py`, `test_desktop_app_e2e.py` |

### 9.4 Skipped Test

1 test is skipped (`tests/unit/test_hey_addy_model.py`) — this is a pre-existing skip (live model hardware test) that has been present since M12 and is expected. The skip is documented in M12 acceptance records.

---

## 10. Documentation Impact

### 10.1 Existing Documentation

| File | Status | Notes |
|:---|:---|:---|
| `README.md` | ✅ Present | Describes M12 state; will need M13 section |
| `docs/project_status.md` | ✅ Present | M12 marked Complete; needs M13 row added |
| `docs/decisions.md` | ✅ Present | ADR-001 through ADR-035; needs ADR-036 for Groq |
| `docs/architecture.md` | ✅ Present | Covers M12; needs M13 provider diagram update |
| `docs/testing.md` | ✅ Present | Testing strategy document |
| `docs/M12_FINAL_ACCEPTANCE.md` | ✅ Present (unstaged mod) | Documentation drift; does not affect any code |

### 10.2 M13 Documentation Additions Required

1. **`docs/decisions.md`**: New ADR-036 — Groq Integration Architecture
2. **`docs/project_status.md`**: Add M13 row and deliverables checklist
3. **`README.md`**: Update feature list (multi-provider LLM, tray-first UX)
4. **`.env.example`**: Add `GROQ_API_KEY` and `LLM_PROVIDER=groq` example block
5. **`docs/M13_PHASE0_AUDIT.md`**: This file (Phase 0 deliverable)

---

## 11. Proposed M13 Architecture

### 11.1 LLM Layer Change

```
LLMProvider (Protocol — unchanged)
    │
    ├── OpenAIProvider (unchanged)     → api.openai.com
    │
    └── OpenAIProvider (with base_url) → api.groq.com/openai/v1  ← NEW factory path
         provider_name = "groq"
```

The factory gains a `"groq"` branch. No new protocol, no new model schema, no new exception type.

### 11.2 Settings Layer Change

```python
# LLMSettings gains one optional field (design):
groq_api_key: str = ""   # env: GROQ_API_KEY (fallback to api_key)
```

Or simpler: keep `LLMSettings` unchanged; user sets `LLM_API_KEY=gsk_...` when `LLM_PROVIDER=groq`.

### 11.3 Startup Flow Change (Tray-First)

```
Current:         main.py → DesktopApp.run() → MainWindow (shown) → mainloop()

M13 tray-first:  main.py → DesktopApp.run()
                              → MainWindow (withdrawn, not visible)
                              → SystemTrayManager (running)
                              → start_hands_free_listening() ← auto-started
                              → mainloop()
                 User double-clicks tray → show_window() → MainWindow visible
                 "Hey Addy" detected → AmbientActivationOverlay → voice turn
```

### 11.4 M13 Architecture Dependency Diagram

```
Tray Icon (pystray, background)
    │ on_open → show_window()
    │ on_toggle → start/stop_hands_free_listening()
    │ on_quit → shutdown()
    ▼
DesktopApp (lifecycle coordinator)
    │
    ├── MainWindow (Tkinter, initially hidden)
    │     → shown on tray open or wake activation
    │
    ├── AmbientActivationOverlay (DWM, click-through)
    │     → ACTIVATING / LISTENING / PROCESSING / SPEAKING states
    │
    ├── VoiceAssistant
    │     ├── OpenWakeWordDetector (ONNX, CPU, always-on)
    │     ├── AudioRecorder / AudioPlayer
    │     ├── STT: OpenAI Whisper
    │     └── TTS: Windows SAPI / OpenAI
    │
    ├── AgentOrchestrator
    │     ├── LLMProvider ─── OpenAIProvider (openai)
    │     │               └── OpenAIProvider (groq)   ← M13 addition
    │     ├── ToolExecutor → PermissionManager → 19 tools
    │     ├── MemoryService (SQLite)
    │     └── Planner
    │
    └── AsyncBridge (thread-safe asyncio ↔ Tk)
```

---

## 12. Risks

| Risk | Severity | Likelihood | Mitigation |
|:---|:---:|:---:|:---|
| Groq rate limits (Free tier: 30 RPM) cause `LLMRateLimitError` during heavy voice use | Medium | Medium | Translate to friendly UI message; document rate limits in Settings dialog |
| Groq model names hard-coded / wrong | Low | Low | Validate model string in factory; catch `openai.NotFoundError` |
| Tray-first startup: PermissionDialog requires visible window | Medium | High | Call `show_window()` automatically before displaying permission dialogs; already partially done via `async_bridge.call_on_ui` |
| Single-instance: two tray icons from duplicate launches | Medium | Medium | Add Windows CreateMutexW guard in `src/main.py` |
| Hands-free auto-start with no LLM configured: silent failure | Low | Medium | Log clear diagnostic; tray tooltip "AI not configured" |
| Wake detector fails to load on first tray-first launch | Low | Low | Existing guard: disables wake word with log warning, does not crash |
| `docs/M12_FINAL_ACCEPTANCE.md` unstaged modification | Low | Current | Resolve by `git restore` or `git add + commit` before M13 Phase 1 begins |

---

## 13. Recommended Implementation Order

All items below are **design recommendations**. Nothing is implemented yet.

### Phase 1: Groq LLM Provider

**Scope**: Pure LLM layer — no UI, no voice, no tray changes.

1. Extend `create_llm_provider()` in `src/llm/providers/factory.py` with `"groq"` branch
2. Update `LLMSettings` / `.env.example` with Groq API key and example models
3. Update `SettingsDialog` AI tab to offer `"groq"` provider choice and model input
4. Add `"groq"` to provider factory error message
5. Write unit tests: `test_provider_factory.py` (groq branch), `test_openai_provider.py` (base_url parameter already tested)
6. Document ADR-036 in `docs/decisions.md`
7. Update `docs/project_status.md` with M13 row

**Estimated test additions**: 8–12 unit tests

### Phase 2: Tray-First Background Startup

**Scope**: `DesktopApp`, `src/main.py`, settings.

1. Add `APP_START_MINIMIZED` boolean to `AppSettings` (default `True` in production/frozen)
2. In `DesktopApp.start()`: withdraw `MainWindow` if `start_minimized=True`
3. Auto-call `start_hands_free_listening()` after `initialize_services()` when wake detector is configured
4. Add single-instance mutex in `src/main.py`
5. Ensure `PermissionDialog` and other dialogs call `show_window()` before displaying
6. Write unit tests for new startup flag behavior
7. Write integration tests for tray-first lifecycle

**Estimated test additions**: 10–15 tests

### Phase 3: UX Polish & Hardening

1. Update tray menu "Start/Stop Listening" to reflect auto-start state
2. Add tray tooltip indicating current state ("Addy — Listening", "Addy — Idle", "Addy — Not Configured")
3. Update `README.md` with M13 feature description
4. Full regression suite must pass: target ≥ 540 tests

---

## 14. Explicit Scope Boundaries

### M13 is IN scope:

- ✅ Groq as a second LLM provider (factory + settings + UI settings dialog)
- ✅ Tray-first / background-first startup behavior
- ✅ Auto-start hands-free listening on launch
- ✅ Single-instance protection mutex
- ✅ Settings UI update for Groq provider selection

### M13 is OUT of scope (explicitly excluded):

- ❌ Wake-word model changes (frozen at M12)
- ❌ Wake-word threshold / temporal / cooldown changes (frozen at M12)
- ❌ Retraining or fine-tuning any ONNX model
- ❌ RAG / Retrieval-Augmented Generation (permanently deferred per `project_status.md`)
- ❌ New autonomous agent behavior beyond existing orchestrator
- ❌ Removing or redesigning the desktop GUI
- ❌ Redesigning the security permission model
- ❌ New Windows installer / re-packaging (M11 packaging is sufficient)
- ❌ Any change to `models/hey_addy_phase1c3_candidate.onnx` or `models/hey_addy.onnx`
- ❌ New release version tag during M13 development (v0.2.0 will be tagged at M13 completion)

### M13 must not regress:

- 532 passed, 1 skipped, 0 failed baseline
- Wake-word SHA-256 `882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d` unchanged
- Mock detector forbidden in production
- Zero shell/eval/exec tools
- All 19 existing tools pass permission tiers unchanged

---

## 15. Phase 0 Verdict

### Git Baseline

| Check | Result |
|:---|:---|
| Branch = master | ✅ |
| HEAD = 4fd16de | ✅ |
| Release tag v0.1.0 present | ✅ |
| No untracked files | ✅ |
| Unstaged change | ⚠️ `docs/M12_FINAL_ACCEPTANCE.md` (documentation only, not production code) |

### Test Baseline

| Check | Result |
|:---|:---|
| Full regression: 532 passed | ✅ |
| 0 failures | ✅ |
| 1 skipped (pre-existing, expected) | ✅ |

### Architecture Readiness

| M13 Goal | Readiness | Notes |
|:---|:---:|:---|
| Groq LLM provider | ✅ Ready | `OpenAIProvider` already supports `base_url`; factory needs one new branch |
| Tray-first startup | ✅ Ready | `MainWindow.withdraw()` + `start_hands_free_listening()` auto-call |
| Passive Hey Addy | ✅ Ready | Already fully implemented and validated in M12 |
| Ambient UI | ✅ Ready | `AmbientActivationOverlay` fully operational from M12 |
| GUI as control center | ✅ Ready | No structural change needed |
| Security non-regression | ✅ Ready | Groq goes through same tool pipeline |

### Verdict

```
╔══════════════════════════════════════════════════════╗
║  PHASE 0 PASS — READY FOR M13 IMPLEMENTATION         ║
║                                                      ║
║  Git:   master @ 4fd16de (v0.1.0)                   ║
║  Tests: 532 passed, 1 skipped, 0 failed              ║
║  Wake:  SHA-256 verified, all guards intact          ║
║  Groq:  OpenAIProvider base_url path confirmed       ║
║  Tray:  DesktopApp supports withdraw + hands-free    ║
╚══════════════════════════════════════════════════════╝
```

**Awaiting architect approval to proceed to M13 Phase 1 implementation.**

---

*Audit performed by: Implementation Engineer*
*Date: 2026-10-09*
*No code was modified during this audit.*
