# M11 Production Packaging & Release — Repository Audit & Architecture Document

**Milestone**: M11 — Production Packaging & Release  
**Phase**: Phase 1 — Repository Audit & Release Architecture  
**Author**: Implementation Engineer  
**Reviewer / Gate**: Senior Architect & Technical Lead (ChatGPT)  
**Date**: October 2026  
**Status**: Ready for Architectural Review  

---

## 1. Executive Summary

Milestones M0 through M10 established a fully functional, safe, and robust personal AI assistant for Windows. The assistant architecture includes multi-turn conversation (M1), voice I/O with TTS and STT (M2), declarative tool execution with an independent permission model (M3), controlled Windows PC management (M4), web intelligence (M5), local wake-word infrastructure (M6, M6.1), Siri-style ambient activation overlay (M6.2), on-demand screen understanding (M7), persistent memory in local SQLite with prompt injection defenses (M8), bounded multi-step planning (M9), and a dark-themed Tkinter desktop GUI with system tray presence (M10).

The objective of **Milestone 11** is release engineering: transforming this developer repository into a reproducible, installable, secure, and maintainable Windows desktop distribution.

**Key Findings of Phase 1 Audit**:
1. **Packaging**: The project is currently run purely as developer source (`python -m ...` or `python scripts/...`). It requires a dedicated PyInstaller specification (`PersonalAI.spec`) targeting a directory-based bundle (`--onedir`), which prevents the slow startup, locking issues, and high antivirus false-positive rates of `--onefile`.
2. **Missing Dependencies**: `pystray` is installed in the local environment and used in M10, but was omitted from `pyproject.toml` dependencies.
3. **Canonical Entrypoint**: There is currently no `src/__main__.py` or `[project.scripts]` entrypoint defined in `pyproject.toml`. The application lacks a standard CLI/GUI launcher module.
4. **Data Separation**: Persistent data paths (SQLite database `data/memory.db`) currently default to working-directory relative paths. In production Windows environments (e.g. `Program Files`), relative paths lead to permission crashes or scattered databases. A centralized Windows AppData resolution layer (`%LOCALAPPDATA%\PersonalAI\`) must be established.
5. **Logging Safety**: Logging is currently bound exclusively to `sys.stderr`. In windowed GUI mode without a console (`pythonw.exe`), `sys.stderr` is `None`, which can cause runtime exceptions and silently discards all crash diagnostics. A rotating file handler writing to `%LOCALAPPDATA%\PersonalAI\logs\` is required.
6. **Wake Word Distinction**: Wake-word infrastructure and mock detectors are functional, but no custom `hey_addy.onnx` model exists in `models/`. The application must explicitly communicate this configuration state and fall back gracefully rather than faking detection.
7. **Security Intact**: The security audit confirmed zero instances of `eval`, `exec`, `os.system`, or `shell=True` in production code. All operations strictly flow through `ToolRegistry → PermissionPolicy → ToolExecutor`.

---

## 2. Current Repository State

- **Branch**: `master`
- **Latest Commit**: `775dcbf feat(ui): implement desktop assistant experience`
- **Working Tree**: Clean (`nothing to commit, working tree clean`)
- **Python Version**: `3.11.9` (64-bit, Windows)
- **Automated Tests**: 489 collected (488 passed, 1 skipped: `test_live_openai_provider` requiring live API key)
- **Manual Verification Suites**: 100% passing across tools, web search, wake word, screen vision, memory, planning, and desktop GUI (14/14 scenarios).

### Directory Layout Overview
```text
Personal AI assistant/
├── .env.example            # Template configuration with all settings documented
├── pyproject.toml          # Packaging metadata and dependencies (needs update for pystray)
├── README.md               # Repository documentation and quickstart
├── docs/                   # Milestone architecture, ADRs, status, and testing documentation
├── models/                 # Model directory (contains README.md; no custom .onnx yet)
├── scripts/                # Verification utilities (run_assistant.py, test_desktop_app.py, etc.)
├── src/                    # Clean architecture application source (10 subsystems)
└── tests/                  # 489 unit and integration tests
```

---

## 3. Current Entry Points

### Development Entrypoints
- `scripts/run_assistant.py`: Interactive text-based terminal CLI loop (M1).
- `scripts/test_desktop_app.py`: Headless/interactive verification harness exercising all 14 desktop GUI scenarios.
- `scripts/test_wake_word.py`: Audio and wake word test harness (supports `--ui-test` and `--live`).
- `scripts/test_planning.py`: 10-scenario planning verification script.

### Desktop GUI Entrypoint
- `src/ui/desktop/app.py`: Defines `DesktopApp` controller. However, it currently lacks an executable `if __name__ == "__main__":` entrypoint. Running `python -m src.ui.desktop.app` currently triggers a module naming warning and exits immediately without starting the event loop.

### Production Entrypoint Recommendation
We must introduce a unified, canonical entrypoint:
1. `src/__main__.py`: Standard Python package execution entrypoint (`python -m src`).
2. `src/main.py`: Top-level CLI/GUI dispatcher parsing flags (e.g. `--gui`, `--cli`, `--version`, `--headless`).
3. `[project.gui-scripts]` in `pyproject.toml`: Exposing `personal-ai = "src.main:main"` for standard pip installations.

---

## 4. Dependency Audit

### Runtime Dependencies in `pyproject.toml`
| Dependency | Specified Specifier | Installed in `.venv` | Status | Notes |
| :--- | :--- | :--- | :---: | :--- |
| `pydantic` | `>=2.5,<3` | 2.13.5 | ✅ Audited | Core data validation & models |
| `pydantic-settings` | `>=2.1,<3` | 2.15.0 | ✅ Audited | Configuration & `.env` parsing |
| `python-dotenv` | `>=1.0,<2` | 1.2.4 | ✅ Audited | Environment loading |
| `structlog` | `>=24.1,<26` | 25.5.0 | ✅ Audited | Structured logging |
| `openai` | `>=1.30.0,<3` | 2.54.0 | ✅ Audited | LLM & Vision provider SDK |
| `sounddevice` | `>=0.5.0,<1` | 0.5.6 | ✅ Audited | PortAudio C-binding for mic/speaker |
| `numpy` | `>=1.26.0,<3` | 2.4.6 | ✅ Audited | Audio buffer math |
| `psutil` | `>=5.9.0,<7` | 6.1.1 | ✅ Audited | Windows system metrics |
| `pycaw` | `>=20240210` | 20260927 | ✅ Audited | Core Audio COM interface |
| `pillow` | `>=10.0.0,<12` | 11.3.0 | ✅ Audited | Image downsampling & tray icons |
| `mss` | `>=10.0.0` | 10.2.0 | ✅ Audited | Fast screen capture |
| `httpx` | `>=0.27.0,<1` | 0.28.1 | ✅ Audited | HTTP client for Web Search |
| `openwakeword` | `>=0.6.0` | 0.6.0 | ✅ Audited | Neural wake-word engine |
| `onnxruntime` | `>=1.18.0` | 1.30.0 | ✅ Audited | ONNX model inference engine |

### Critical Missing Dependency in `pyproject.toml`
- **`pystray`** (`0.19.5` installed in `.venv`): Used in `src/ui/desktop/tray.py` for system tray integration. Must be added to `dependencies` in `pyproject.toml`.

### Native DLL & C-Extension Audit
The following packages bundle native Windows DLLs that must be collected by PyInstaller:
- `sounddevice` -> `libportaudio64bit.dll`
- `onnxruntime` -> `onnxruntime.dll`, `onnxruntime_providers_shared.dll`
- `pycaw` / `comtypes` -> Windows COM runtime types
- `pillow` -> C-extensions (`_imaging.cp311-win_amd64.pyd`, etc.)
- `mss` -> Windows GDI / User32 ctypes wrappers
- `tkinter` -> `tcl86t.dll`, `tk86t.dll`, `tcl/`, `tk/` library directories.

---

## 5. Packaging Options Evaluation

We evaluated three potential distribution approaches:

### Option A: Standalone Single Executable (`PyInstaller --onefile`)
- **Pros**: Single `.exe` file to distribute.
- **Cons**: 
  - On every startup, the bootloader extracts 150MB+ of DLLs and Python files into `%TEMP%/_MEIxxxxxx`. This adds 4–10 seconds of cold startup latency.
  - High probability of antivirus heuristic false positives (flagged as a self-extracting dropper).
  - Risk of file locks preventing cleanup if terminated unexpectedly.
  - Complicates model and resource loading relative to the binary.

### Option B: Standalone Directory Bundle (`PyInstaller --onedir`)
- **Pros**:
  - Instant cold startup (no runtime extraction to `%TEMP%`).
  - Native DLLs and ONNX runtimes load directly from application directory.
  - Dramatically lower AV false-positive rate.
  - Simple, predictable asset structure (`PersonalAI/PersonalAI.exe`, `PersonalAI/_internal/`).
  - Seamlessly packages into an Inno Setup installer.
- **Cons**: Requires a directory rather than a single portable binary (addressed by installer).

### Option C: Source Distribution (`pip install` / Wheel)
- **Pros**: Minimal developer build overhead.
- **Cons**: Requires end users to install Python 3.11+, configure Git, compile or download platform wheels, and configure environment variables manually. Unacceptable for a consumer desktop application.

---

## 6. Selected Packaging Strategy

**Decision**: **PyInstaller `--onedir` + Inno Setup Windows Installer**.

### Technical Rationale
1. **Startup Performance**: `--onedir` executes immediately without extraction overhead, which is critical for an ambient voice assistant that users expect to launch rapidly on Windows startup.
2. **Reliability**: Eliminates temporary folder extraction failures, disk space exhaustion in `%TEMP%`, and AV sandboxing issues.
3. **Clean Packaging**: Combines neatly into an Inno Setup installer executable (`PersonalAI-Setup-0.1.0.exe`) that installs to `%LOCALAPPDATA%\Programs\PersonalAI` or `C:\Program Files\PersonalAI`, creates Start Menu and Desktop shortcuts, registers an uninstaller, and manages updates.

A PyInstaller spec file (`packaging/PersonalAI.spec`) will explicitly configure:
- Hidden imports: `pystray._win32`, `openwakeword`, `sounddevice`, `comtypes.stream`.
- Data collection: `openwakeword/resources/models/*.onnx`, application icons.
- Binary excludes: Test frameworks (`pytest`, `unittest`), build tools (`setuptools`, `pip`).
- Windowed mode: Console suppressed for production (`console=False`), with debug logging redirected to disk.

---

## 7. Resource Strategy & Path Resolution

### The Frozen Path Problem
In development, paths are often resolved relative to repository files: `Path(__file__).parent.parent`. In a packaged PyInstaller application:
- `sys.frozen` is `True`.
- `sys._MEIPASS` points to the internal bundle directory (`_internal/`).
- `sys.executable` points to `PersonalAI.exe`.

### Resource Categorization & Placement
| Resource | Source in Dev | Packaged Location | Ownership |
| :--- | :--- | :--- | :--- |
| **Application Icons** (`app.ico`) | `assets/icons/` | `_internal/assets/icons/` | Read-only bundled asset |
| **OpenWakeWord Models** | `openwakeword/resources/` | `_internal/openwakeword/resources/` | Read-only bundled asset |
| **Custom Wake Model** (`hey_addy.onnx`) | `models/hey_addy.onnx` (if trained) | `%LOCALAPPDATA%\PersonalAI\models\` | User-provided optional asset |
| **SQLite Database** (`memory.db`) | `data/memory.db` | `%LOCALAPPDATA%\PersonalAI\data\memory.db` | User-owned persistent data |
| **Log Files** (`app.log`) | Stderr | `%LOCALAPPDATA%\PersonalAI\logs\app.log` | User-owned rotating log |
| **User Configuration** (`config.json`) | `.env` | `%APPDATA%\PersonalAI\config.json` | User-owned configuration |

### Path Resolution Utility (`src/utils/paths.py`)
A path utility must be introduced to cleanly distinguish between **bundled read-only resources** and **user-owned persistent data**:
```python
def get_resource_path(relative_path: str) -> Path:
    """Return absolute path to a read-only bundled resource (works in dev and PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).resolve().parent.parent.parent / relative_path

def get_app_data_dir() -> Path:
    """Return %LOCALAPPDATA%\PersonalAI\ for persistent runtime data (database, logs)."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = base / "PersonalAI"
    path.mkdir(parents=True, exist_ok=True)
    return path
```

---

## 8. Configuration Strategy

### Separation of Secrets, User Settings, and Application Defaults
1. **Secrets (`LLM_API_KEY`, `VISION_API_KEY`, `SEARCH_API_KEY`)**:
   - Must NEVER be committed, hardcoded, or bundled into the installer.
   - In production, keys can be set via standard Windows environment variables or entered securely in the GUI **SettingsDialog**.
   - Keys entered via SettingsDialog are saved locally to the user's private configuration file in `%APPDATA%\PersonalAI\settings.json` with restricted user-only file permissions (`0o600`), masked in the UI, and never exported in logs.
2. **User Preferences (`sensitivity`, `device_index`, `theme`, `voice`)**:
   - Stored in `%APPDATA%\PersonalAI\settings.json`.
   - Overridden by environment variables if present.
3. **Application Defaults (`MAX_PLAN_STEPS=10`, timeouts, loop ceilings)**:
   - Hardcoded safe defaults in `src/config/settings.py`.
   - Immutable at runtime.

---

## 9. User Data / Data Directory Strategy

To comply with Windows standards and prevent permissions failures in `Program Files`:
- **Local Application Data**: `%LOCALAPPDATA%\PersonalAI\`
  - `data/memory.db`: SQLite database and WAL journal files.
  - `logs/app.log`: Application rotating log files.
  - `models/`: Optional user-provided custom wake-word ONNX models.
- **Roaming Application Data**: `%APPDATA%\PersonalAI\`
  - `settings.json`: User configuration and provider keys.
- **Zero In-Repo Persistence**: Packaged applications must never write to their installation directory.

---

## 10. Database Audit (Memory Subsystem)

### SQLite Persistence & Path Resolution
- **Current Default**: `database_path = "data/memory.db"` in `MemorySettings`.
- **Finding**: If started from a working directory without write permissions (e.g. system root or read-only installer folder), SQLite fails on startup.
- **Fix Required**: Update `MemorySettings` or `SQLiteMemoryRepository` to resolve relative database paths against `get_app_data_dir()`:
  ```python
  if not Path(db_path).is_absolute() and db_path != ":memory:":
      resolved_path = get_app_data_dir() / db_path
  ```
- **Concurrency & WAL Mode**: WAL journal mode is already enabled in `_init_db()`. WAL produces `-wal` and `-shm` sidecar files; locating them in `%LOCALAPPDATA%` ensures uninterrupted read/write access.
- **Schema Migrations**: Currently version 1 with `CREATE TABLE IF NOT EXISTS memories`. For M11, we record a `schema_version` pragma to support future automated migrations.

---

## 11. Logging & Crash Handling Audit

### Findings & Vulnerabilities
1. **`sys.stderr` in GUI Executable**: Running under `pythonw.exe` or PyInstaller `console=False` results in `sys.stderr` being `None`. Any write to `sys.stderr` raises `AttributeError`.
2. **No Persistent Diagnostics**: When an unexpected error occurs in a packaged application, the error is lost because logs are not written to disk.
3. **Uncaught Thread Exceptions**: Uncaught exceptions in background threads (`AsyncBridge`, `pystray`) do not trigger the main thread's exception handler.

### Production Logging Strategy
1. **Rotating File Handler**:
   - Destination: `%LOCALAPPDATA%\PersonalAI\logs\app.log`.
   - Rotation: 10 MB per file, max 3 backup files (30 MB ceiling).
   - Format: JSON Lines in production, pretty text in development.
2. **Crash Interceptor**:
   - Attach `sys.excepthook` to log unhandled main-thread exceptions to `app.log`.
   - Attach `threading.excepthook` to log unhandled worker-thread exceptions.
   - Display a sanitized error prompt to the user via Tkinter `messagebox.showerror` without leaking internal paths or secrets.
3. **Privacy Filter**:
   - Preserves existing log sanitization: `Memory.__repr__` hides content, `Screenshot.__repr__` hides image bytes, and API keys are masked.

---

## 12. Windows Compatibility & Prerequisites

### Supported Platforms
- **Windows 10** (Build 1903 / Version 19H1 or newer, 64-bit).
- **Windows 11** (All versions, 64-bit).
- Architecture: `x86_64` (AMD64).

### Hardware & Driver Requirements
- **Audio Input**: Microphone device with working Windows Core Audio drivers.
- **Audio Output**: Speaker / headphones.
- **Display**: Any display resolution (DPI scaling handled automatically via `SetProcessDpiAwareness`).

### System Dependencies to Bundle
- **Visual C++ Redistributable (2015–2022)**: Required by ONNX Runtime, SoundDevice (PortAudio), and Pillow. Inno Setup will check for the VC++ runtime registry key and prompt/install if missing.

### Windows Permissions Required
- **Microphone Access**: Windows Settings > Privacy & Security > Microphone must permit desktop apps to access the microphone.
- **Standard User Privileges**: The application requires only standard user rights. No administrator elevation (`runas`) is required for execution or user-level installation.

---

## 13. Security Release Audit

### Static Security Analysis Results
A scan of `src/` for dangerous execution patterns returned zero violations:
- `eval()`: **0 occurrences**
- `exec()`: **0 occurrences**
- `os.system()`: **0 occurrences**
- `subprocess` with `shell=True`: **0 occurrences**
- Raw SQL string formatting: **0 occurrences** (all SQLite queries use parameterized `?` placeholders)
- Hardcoded API keys / secrets: **0 occurrences** (all secrets loaded from environment or settings)

### Core Architectural Security Invariant
```text
User Request
     ↓
AgentOrchestrator
     ↓
ToolRegistry (Explicit Whitelist)
     ↓
PermissionPolicy (Safe vs Confirmation Required vs Blocked)
     ↓
PermissionDialog (Human Approval Modal for Privileged Operations)
     ↓
ToolExecutor
     ↓
Explicit Tool Implementation (shell=False)
```
Packaging does not alter or bypass this pipeline in any way.

---

## 14. Versioning Strategy

### Single Source of Truth
- **`pyproject.toml`**: `version = "0.1.0"`.
- We will establish `src/__version__.py`:
  ```python
  __version__ = "0.1.0"
  __app_name__ = "Personal AI Assistant"
  ```
- All components (GUI header, settings dialog, CLI help, logs, Inno Setup script) will import `__version__` from this canonical module.

---

## 15. Build Reproducibility & Strategy

### Build Environment
- Clean virtual environment (`.venv`).
- Locked build dependencies: `pyinstaller>=6.5`, `wheel>=0.42`, `setuptools>=68.0`.

### Reproducible Build Pipeline
```powershell
# 1. Clean build directories
Remove-Item -Recurse -Force dist, build -ErrorAction SilentlyContinue

# 2. Run full regression test suite
.venv\Scripts\pytest

# 3. Compile standalone application bundle via PyInstaller
.venv\Scripts\pyinstaller packaging/PersonalAI.spec --clean --noconfirm

# 4. Verify standalone executable launch & health
.\dist\PersonalAI\PersonalAI.exe --health-check

# 5. Build Inno Setup installer (if ISCC compiler is present)
iscc /DAppVersion=0.1.0 packaging/installer.iss
```

---

## 16. Installer Strategy

### Selection: Inno Setup 6
Inno Setup is selected for generating the Windows installer (`PersonalAI-Setup-0.1.0.exe`):
- **User-Level Installation Default**: Installs to `{localappdata}\Programs\PersonalAI` without requiring UAC administrator elevation.
- **Optional Admin Installation**: Can also install to `{autopf}\Personal AI Assistant` if run as administrator.
- **Shortcuts**: Creates Start Menu shortcut and optional Desktop shortcut.
- **Uninstaller**: Cleanly removes executable and library files from `Programs\PersonalAI`. Prompts the user before deleting persistent databases in `%LOCALAPPDATA%\PersonalAI\data\`.
- **Upgrade Support**: Overwrites application binaries cleanly while preserving the user's SQLite database and configuration settings.

---

## 17. Code Signing Status

### Assessment
- **Status**: Code signing certificate is **not available** in the local development environment.
- **Constraint Compliance**:
  - We do NOT fake a digital signature.
  - We do NOT generate self-signed certificates that would fail Windows root trust.
  - The build output will be documented as an unsigned release.
- **Production Guidance**: In a formal production CI/CD environment, the executable and installer should be signed using Microsoft `signtool.exe` with a trusted EV / standard Authenticode certificate:
  ```powershell
  signtool sign /tr http://timestamp.digicert.com /td sha256 /fd sha256 /a "dist\PersonalAI\PersonalAI.exe"
  signtool sign /tr http://timestamp.digicert.com /td sha256 /fd sha256 /a "dist\installer\PersonalAI-Setup.exe"
  ```

---

## 18. Release Artifact Definition

The final build outputs will consist of:

```text
dist/
├── PersonalAI/                     # Standalone directory distribution
│   ├── PersonalAI.exe              # Main application binary (windowed GUI)
│   ├── _internal/                  # Bundled Python runtime, DLLs, dependencies
│   │   ├── onnxruntime/
│   │   ├── sounddevice/
│   │   ├── openwakeword/
│   │   │   └── resources/
│   │   │       └── models/
│   │   └── ...
│   └── README.txt                  # User instructions & offline notes
│
└── installer/                      # Windows Setup Installer (when Inno Setup is available)
    └── PersonalAI-Setup-0.1.0.exe  # Standard Windows Installer
```

---

## 19. Test Strategy for M11

### Phase 1: Source Code Regression Test
- Execute full test suite: all 489 tests must pass (1 skipped).
- Execute all manual scripts: `test_desktop_app.py`, `test_planning.py`, `test_memory.py`, etc.

### Phase 2: Build Verification Test
- PyInstaller compiles `dist/PersonalAI/` with exit code 0.
- Verify absence of forbidden developer paths or sensitive `.env` files in `dist/PersonalAI/`.
- Verify presence of required binary DLLs (`onnxruntime.dll`, `libportaudio64bit.dll`, `tcl86t.dll`).

### Phase 3: Packaged Executable Smoke Test (`--health-check`)
- Add a `--health-check` CLI flag to `PersonalAI.exe`:
  - Validates SQLite connection in `%LOCALAPPDATA%\PersonalAI\data\`.
  - Validates logging initialization to `%LOCALAPPDATA%\PersonalAI\logs\app.log`.
  - Validates loading of registered tools.
  - Validates sounddevice library loading.
  - Exits with code 0 upon successful health verification.

### Phase 4: Packaged GUI Interaction Test
- Launch `PersonalAI.exe` interactively:
  - Main window renders with dark theme.
  - System tray icon appears.
  - Settings dialog opens and validates configurations.
  - Chat interface accepts text input and renders responses.
  - Permission dialog triggers and resolves for sensitive tools.
  - Close button minimizes to tray or exits cleanly without zombie background processes.

---

## 20. Performance Baseline Plan

| Metric | Target | Measurement Method |
| :--- | :--- | :--- |
| **Cold Startup Time** | < 2.5 seconds | Time from `PersonalAI.exe` launch to `MainWindow` render |
| **Warm Startup Time** | < 1.0 second | Second launch with OS cache |
| **Idle Memory (GUI Only)** | < 90 MB RAM | `psutil.Process().memory_info().rss` |
| **Active Memory (GUI + Audio + ONNX)** | < 250 MB RAM | Memory during active wake-word listening |
| **Packaged Folder Size** | < 350 MB | Total size of `dist/PersonalAI/` directory |
| **Shutdown Latency** | < 1.0 second | Time from exit trigger to all threads terminating |

---

## 21. Risks & Mitigations

| Risk | Impact | Mitigation Strategy |
| :--- | :--- | :--- |
| **Antivirus False Positives** | High | Use `--onedir` instead of `--onefile`; avoid packing tools like UPX; document SmartScreen bypass instructions for unsigned binaries. |
| **Missing Hidden Imports** | High | Audit dynamic imports (`pystray._win32`, `comtypes`, `sounddevice`); test packaged binary thoroughly in clean environment. |
| **Path Traversal in User Folders** | Medium | `OpenFolderTool` already verifies canonical paths within approved directories; maintain path normalization. |
| **Missing Custom Wake Model** | Low | Application explicitly reports "Mock detector active" or "Custom model not found in models/"; never fails silently or fakes detection. |
| **SQLite DB Corruption on Sudden Kill** | Medium | SQLite WAL mode (`PRAGMA synchronous = NORMAL;`) ensures durability across unexpected process kills. |

---

## 22. Known Limitations

1. **Unsigned Executables**: Without a commercial Authenticode code-signing certificate, Windows SmartScreen will display an "Unknown Publisher" warning on first launch.
2. **Custom Wake Word "Hey Addy"**: A pre-trained `hey_addy.onnx` is not yet bundled in the repository. The application runs with `WAKE_WORD_DETECTOR=mock` by default, or with openWakeWord's standard benchmark phrases (Alexa, Hey Jarvis) if configured.
3. **OpenAI API Requirement for Live Mode**: Live multi-turn conversation and screen understanding require the user to configure a valid `LLM_API_KEY`. Offline fallback SAPI TTS and local system inspection tools remain fully operational without an API key.

---

## 23. Implementation Plan (Phases 2–4)

### Phase 2: Packaging Preparation & Core Plumbing
1. Update `pyproject.toml` to add `pystray>=0.19.5` and build scripts.
2. Create `src/__version__.py` with canonical version metadata.
3. Create `src/utils/paths.py` with AppData and PyInstaller frozen path resolution.
4. Update `src/config/logging.py` to add `RotatingFileHandler` writing to `%LOCALAPPDATA%\PersonalAI\logs\app.log` and safe `sys.stderr` handling.
5. Update `src/config/settings.py` to resolve default database paths to `%LOCALAPPDATA%\PersonalAI\data\memory.db`.
6. Create `src/__main__.py` and `src/main.py` entrypoint dispatcher with `--health-check` flag.

### Phase 3: PyInstaller Specification & Bundle Creation
1. Create `packaging/PersonalAI.spec` configuring `--onedir`, hidden imports, and data files.
2. Generate application icon `assets/icons/app.ico`.
3. Build the packaged distribution: `pyinstaller packaging/PersonalAI.spec`.
4. Validate standalone executable with automated health-check tests.

### Phase 4: Installer & Release Documentation
1. Create `packaging/installer.iss` for Inno Setup.
2. Compile and test the Windows installer.
3. Update `docs/decisions.md` (ADR-034: Production Packaging Architecture).
4. Update `docs/project_status.md` and `README.md`.
5. Produce final M11 release completion report.

---

## 24. Release Acceptance Criteria

1. **Clean Packaging**: `PersonalAI.spec` compiles `dist/PersonalAI/` with zero missing module errors.
2. **Zero Regressions**: All 489 existing unit and integration tests pass with zero failures.
3. **Zero Secrets Bundled**: No API keys, credentials, `.env` files, or test caches exist inside `dist/`.
4. **Data Isolation**: Application writes all runtime data (SQLite database, logs) to `%LOCALAPPDATA%\PersonalAI\` and never to the executable directory.
5. **Robust Diagnostics**: Application writes rotating JSON/text logs to disk and traps unhandled exceptions without crashing silently.
6. **Clean Startup & Shutdown**: Application starts in < 2.5s, displays system tray and main window, and shuts down cleanly with zero orphaned background threads.
7. **Transparent Wake Word**: Application clearly reports wake-word configuration and handles missing custom models gracefully.
8. **Security Enforcement**: The security pipeline (`ToolRegistry → PermissionPolicy → ToolExecutor`) remains 100% active and unbypassed in the packaged build.
