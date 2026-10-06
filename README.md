# Personal AI Desktop Assistant

A production-quality, milestone-driven AI desktop assistant for Windows. Designed with clean architecture, provider abstraction, and security-first principles.

---

## Current Status

**M11 — Production Packaging & Release: Phase 2 Complete — Ready for Review (🔵)**

The application is fully packageable as a standalone Windows executable (`dist/PersonalAI/PersonalAI.exe`), verified outside the developer repository with persistent SQLite storage in `%LOCALAPPDATA%\PersonalAI\data\memory.db`, rotating diagnostic logs in `%LOCALAPPDATA%\PersonalAI\logs\app.log`, and an Inno Setup installer specification (`packaging/installer.iss`).

The core project supports:
- **Conversation & Orchestration (M1)**: Multi-turn dialogue, context sliding-window pruning, and OpenAI provider integration.
- **Voice Interface (M2)**: In-memory `AudioData` processing, STT (`OpenAIWhisperSTTProvider`), TTS (`WindowsSapiTTSProvider` offline, `OpenAITTSProvider` cloud), and hardware device management (`sounddevice`).
- **Tool Execution & Security Foundation (M3)**: Declarative `Tool` protocol, `ToolRegistry`, typed `ToolResult`, independent `PermissionManager` (Safe, Confirmation Required, Blocked), and safe Windows PC tools (CPU/RAM metrics, whitelisted app launcher, process status, bounded file search, file metadata, safe text reader).
- **Controlled PC Actions & Windows Integration (M4)**: Safe URL navigation (`open_url`), approved folder opening (`open_folder`), system media playback control (`control_media`), audio volume query and confirmation-gated adjustment (`manage_volume`), bounded in-memory screenshot capture (`capture_screenshot`), and active window inspection (`get_active_window`).
- **Web Intelligence (M5)**: Pluggable, async-first web search abstraction (`WebSearchProvider`), zero-credential public search (`DuckDuckGoSearchProvider`), API-keyed search (`TavilySearchProvider`), deterministic test provider (`MockWebSearchProvider`), and explicit typed tool (`WebSearchTool`).
- **Wake Word & Hands-Free Activation (M6)**: Local ONNX-based wake word engine (`WakeWordDetector`), privacy-first passive frame processing, explicit `VoiceStateMachine`, one-shot utterance support ("Hey Addy, open Chrome"), self-activation prevention with post-speech cooldown timer, and full preservation of the ToolRegistry / PermissionManager / ToolExecutor security boundary.
- **Screen Vision & Understanding (M7)**: On-demand screen understanding (`screen_vision`), volatile in-memory processing, automated aspect-ratio preserving downsampling (max 1920x1080), multimodal analysis (`OpenAIVisionProvider` GPT-4o with structured JSON schema outputs, `MockVisionProvider`), strict human-in-the-loop permission policy (`CONFIRMATION_REQUIRED`), and zero continuous background surveillance.
- **Persistent Memory & Context Management (M8)**: Durable user preferences and facts stored in local SQLite (WAL mode), explicit creation boundary, secret detection filter rejecting credentials/passwords/API keys, `<user_memory>` context isolation defending against prompt injection, and confirmation-gated write/delete operations.
- **Advanced Agent / Multi-Step Planning (M9)**: Bounded, permission-aware multi-step planning and execution layer (`Planner`, `PlanValidator`, `PlanExecutor`), Directed Acyclic Graph (DAG) dependency resolution, topological execution with dynamic argument interpolation (`$step_1.result_data.field`), human confirmation gating for sensitive actions, 3-color DFS cycle detection, loop protection (max 15 tool calls), transient retry policies, and cooperative cancellation.
- **Desktop GUI & Systems Polish (M10)**: Modern Windows desktop interface (`DesktopApp`, `MainWindow`), thread-safe `AsyncBridge` with decoupled background event loop and queue marshalling, system tray integration (`SystemTrayManager`) with minimize-to-tray, streaming chat cards, voice state indicator pill, activity status bar, live planning progress widget, modal permission dialog, interactive memory manager dialog, tabbed configuration settings, and sanitized user-facing error formatting.

---

## Features Implemented

- **Desktop GUI Application (M10)**:
  - `DesktopApp` controller coordinating presentation with all underlying domain services.
  - Native Windows high-DPI scaling (`windll.shcore.SetProcessDpiAwareness`) and modern dark theme palette.
  - Scrollable chat feed with distinct user prompts, markdown-friendly assistant bubbles, real-time token streaming append, and sanitized error cards.
  - Live `VoiceIndicatorWidget` pill reflecting voice state machine transitions (`IDLE`, `LISTENING`, `PROCESSING`, `SPEAKING`, `ERROR`).
  - Contextual `ActivityBar` displaying ongoing background operations (Web Search, Screen Vision, Memory).
  - Structured `PlanningProgressWidget` displaying multi-step plan objectives, live step execution status, and cooperative plan cancellation.
  - `PermissionDialog`: Modal confirmation for `CONFIRMATION_REQUIRED` actions with safe default keyboard focus (Cancel).
  - `MemoryDialog`: Interactive card-based memory manager for searching, viewing, and deleting saved user facts.
  - `SettingsDialog`: Tabbed configuration manager with masked API keys and validation.
  - `SystemTrayManager`: Background tray icon with status menu and clean window hide/restore.
- **Natural-Language Conversation**: Multi-turn dialogue with streaming token delivery and provider flexibility.
- **Advanced Agent / Multi-Step Planning (M9)**:
  - `Planner`: Decomposes compound objectives into structured JSON execution plans with topological step dependencies.
  - `PlanValidator`: Static validation with 3-color DFS cycle detection (`DependencyCycleError`), step limits (<= 10), duplicate ID checks, and unvetted tool protection.
  - `PlanExecutor`: Dependency-aware topological step executor, dynamic argument interpolation (`$step_1.result_data.field`), human confirmation gating (`CONFIRMATION_REQUIRED`), cascade skipping, loop protection (max 15 tool calls), transient retry policies, and cooperative cancellation (`asyncio.Event`).
  - `AgentOrchestrator.plan_and_execute()`: Multi-step planning coordination with final natural-language response synthesis.
- **Persistent Memory & Personalization (M8)**:
  - `remember`: Explicit creation and updating of long-term memories with confirmation gating (`CONFIRMATION_REQUIRED`).
  - `search_memory`: Keyword and category-scored memory lookup (`SAFE`).
  - `list_memories`: Browsing memories by category (`SAFE`).
  - `delete_memory` & `clear_memory`: Confirmation-gated deletion and clearing (`CONFIRMATION_REQUIRED`).
  - **Secret Detection**: Automatic rejection of API keys, private keys, passwords, bearer tokens, and JWTs prior to storage.
  - **Prompt Injection Defense**: Auto-injected memories in orchestrator wrapped in isolated `<user_memory>` XML blocks with explicit untrusted data instructions.
  - **Durable Local Storage**: Single-process SQLite with WAL journal mode; survives application shutdown without external cloud or vector database dependencies.
  - **Log Sanitization**: Memory content is masked in string representations and logs.
- **Hands-Free Voice & Ambient Activation UI (M6, M6.1, M6.2)**:
  - Local, privacy-first wake word detection ("Hey Addy") with zero ambient cloud streaming.
  - One-shot command utterance capture ("Hey Addy, what's the weather?" handled in a single breath).
  - Explicit `VoiceStateMachine` managing full voice lifecycle (`IDLE`, `LISTENING_FOR_WAKE_WORD`, `WAKE_DETECTED`, `LISTENING_FOR_COMMAND`, `PROCESSING`, `SPEAKING`, `STOPPING`, `ERROR`).
  - Self-activation prevention via post-speech acoustic cooldown.
  - High-accuracy Speech-to-Text (STT) and low-latency Text-to-Speech (TTS) with local Windows SAPI fallback.
  - **Ambient Activation UI Overlay**: Windows DWM borderless transparent glowing edge overlay with 100% click-through center. Underneath applications (such as Brave browser or IDEs) retain full keyboard and mouse interactivity without focus loss.
  - Decoupled `ActivationUIController` observer mapping state machine transitions to visual edge animations (`ACTIVATING`, `LISTENING`, `PROCESSING`, `SPEAKING`, `ERROR`, `HIDDEN`).
- **Screen Vision & Understanding (M7)**:
  - `screen_vision`: On-demand structured visual screen understanding answering user queries ("What error is on my screen?", "Read the text on screen", "What app is open?").
  - Strictly on-demand execution: Zero background video recording, streaming, or daemons.
  - In-memory volatile processing: Zero unencrypted image files written to disk.
  - Aspect-ratio preserving Lanczos downsampling (max 1920x1080) for optimal latency and token consumption.
  - Privacy logging suppression: Raw image bytes, base64 strings, and OCR dumps are masked in all logs.
  - Human confirmation boundary: Enforced `CONFIRMATION_REQUIRED` permission tier; unauthorized calls terminate before screen capture.
- **Safe Tool Execution & Controlled PC Actions**:
  - `get_system_info`: Real-time CPU, RAM, disk, and Windows OS metrics.
  - `open_application`: Safe launching of approved desktop applications (Chrome, Notepad, VS Code, Calc, Explorer) via strict whitelist without shell execution.
  - `get_application_status`: Process inspection and active status checking.
  - `search_files`: Bounded, read-only pattern search within user directories.
  - `get_file_metadata`: Detailed file size, timestamps, and attributes.
  - `read_file_text`: Bounded read-only text file viewer with binary detection and size limits.
  - `open_url`: Safe URL navigation in default browser (strict HTTP/HTTPS scheme validation, blocking malicious pseudo-protocols).
  - `open_folder`: Opening approved user folders (Downloads, Documents, Desktop, etc.) in File Explorer with strict traversal prevention.
  - `control_media`: Native media playback keys (play/pause, next, previous, stop) via Windows virtual key codes with zero shell invocation.
  - `manage_volume`: Audio level inspection (`safe`) and confirmation-required level setting (`manage_volume:set`) via Windows Core Audio COM API.
  - `capture_screenshot`: In-memory screen capture with structured dimensions and byte metadata, avoiding unprompted disk writes or premature vision model invocation.
  - `get_active_window`: Real-time foreground active window title and process identification via Windows API.
  - `web_search`: Safe, structured web search returning titles, canonical URLs, snippets, and source domains.
- **Security & Permissions**: Application-enforced security boundaries completely independent of LLM directives. Zero arbitrary shell execution, zero arbitrary HTTP requests, zero arbitrary URL fetching, zero browser automation.

---

## Quick Start

### Prerequisites

- Windows 10/11
- Python 3.11+
- Git

### Setup Instructions

1. **Clone the repository**:
   ```powershell
   git clone <repository-url>
   cd "Personal AI assistant"
   ```

2. **Create a virtual environment**:
   ```powershell
   python -m venv .venv
   ```

3. **Activate the virtual environment**:
   ```powershell
   .venv\Scripts\activate
   ```

4. **Install editable package and dev dependencies**:
   ```powershell
   pip install -e ".[dev]"
   ```

5. **Configure environment variables**:
   ```powershell
   copy .env.example .env
   ```

6. **Run System Health Check**:
   ```powershell
   python -m src --health-check
   ```

7. **Launch the Desktop Application**:
   ```powershell
   python -m src
   ```
   *(or run `python scripts/run_assistant.py` for the interactive terminal assistant)*

8. **Build Standalone Windows Release Bundle (M11)**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/build_release.ps1
   ```

9. **Validate Packaged Application Artifact**:
   ```powershell
   python scripts/validate_release.py
   ```

10. **Run the Packaged Desktop Application**:
    ```powershell
    dist\PersonalAI\PersonalAI.exe
    ```

11. **Run the complete test suite**:
    ```powershell
    pytest
    ```

12. **Verify desktop GUI manually**:
   ```powershell
   python scripts/test_desktop_app.py
   ```

13. **Verify safe tools manually**:
   ```powershell
   python scripts/test_tools.py
   ```

14. **Verify web search manually**:
   ```powershell
   python scripts/test_web_search.py
   ```

15. **Verify wake word & hands-free activation**:
   ```powershell
   python scripts/test_wake_word.py
   ```

16. **Verify ambient activation UI overlay**:
    ```powershell
    python scripts/test_wake_word.py --ui-test
    ```

17. **Verify screen vision manually**:
    ```powershell
    python scripts/test_screen_vision.py
    ```

18. **Verify persistent memory manually**:
    ```powershell
    python scripts/test_memory.py
    ```

19. **Verify multi-step planning manually**:
    ```powershell
    python scripts/test_planning.py
    ```

---

## Project Structure

```text
Personal AI assistant/
├── .env.example            # Sample configuration with documented variables
├── .gitignore              # Git ignore rules for Python, virtual environments, and secrets
├── pyproject.toml          # Packaging metadata, dependencies, and test tool configuration
├── README.md               # Repository overview and quick start guide
├── docs/                   # Milestone and architectural documentation
│   ├── architecture.md     # Clean architecture overview and system design
│   ├── decisions.md        # Architecture Decision Records (ADRs)
│   ├── project_status.md   # Milestone tracker and deliverables checklist
│   └── testing.md          # Test hierarchy, test conventions, and execution guides
├── models/                 # Local wake-word ONNX models & training guide (M6.1)
│   └── README.md           # Instructions for training & placing custom 'hey_addy.onnx'
├── scripts/                # Manual verification utilities
│   ├── run_assistant.py    # Interactive text assistant CLI (M1)
│   ├── test_desktop_app.py # Desktop GUI verification suite (M10)
│   ├── test_planning.py    # Multi-step planning verification (M9)
│   ├── test_memory.py      # Persistent memory verification (M8)
│   ├── test_screen_vision.py # Screen vision verification (M7)
│   ├── test_wake_word.py   # Hands-free, wake-word & ambient UI verification (M6, M6.1, M6.2)
│   ├── test_web_search.py  # Web intelligence verification (M5)
│   ├── test_tools.py       # Safe PC tools verification (M3 & M4)
│   └── test_voice_assistant.py # Microphone & speaker verification (M2)
├── src/                    # Application source code (src/ layout)
│   ├── agent/              # Orchestrator and conversation context
│   │   ├── context/        # ConversationContext with sliding window & tool history
│   │   └── orchestrator/   # AgentOrchestrator coordinating LLM, Memory, Planning & Tools
│   ├── config/             # Pydantic-settings & structlog logging
│   ├── llm/                # LLMProvider protocol, OpenAI implementation & factory
│   ├── memory/             # Persistent memory models, SQLite repo, secret detector, service (M8)
│   ├── planning/           # Multi-step planner, validator, executor, models & protocols (M9)
│   ├── search/             # Web search abstraction & providers (M5)
│   ├── tools/              # Tool execution, permissions, registry & tools (M3–M5, M7, M8)
│   │   ├── executor/       # ToolExecutor with argument validation & timing
│   │   ├── interfaces/     # Tool protocol, BaseTool, ToolResult, ToolDefinition
│   │   ├── memory/         # Persistent memory tools (remember, search, list, delete, clear)
│   │   ├── permissions/    # PermissionManager, PermissionPolicy, PermissionTier
│   │   ├── registry/       # ToolRegistry for discovery and schema export
│   │   ├── screen_vision.py # Screen vision tool (M7)
│   │   ├── web/            # Web tools (WebSearchTool)
│   │   └── windows/        # Safe Windows tools (system info, app launcher, files, URL, folder, media, volume, screenshot, active window)
│   ├── ui/                 # Ambient activation UI (M6.2) & Desktop application (M10)
│   │   ├── activation/     # Fullscreen glowing ambient edge activation overlay
│   │   └── desktop/        # Desktop GUI application, main window, bridge, tray, dialogs & components
│   ├── vision/             # Screen capture, downsampling, vision providers & service (M7)
│   └── voice/              # Audio capture, STT, TTS, state machine & wake word (M2, M6)
└── tests/                  # Test suite (488 passed, 1 skipped, 0 failed)
```

---

## Architecture

The project adheres to Clean Architecture and strict Separation of Concerns. Core interfaces are decoupled from specific vendors through Python protocols (`typing.Protocol`), and all external tool execution passes through an explicit permission validation boundary before touching the operating system.

For full architectural diagrams, component interactions, and security models, refer to [Architecture Overview](docs/architecture.md).

---

## License

This project is licensed under the [MIT License](LICENSE).
