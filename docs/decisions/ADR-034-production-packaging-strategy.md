# ADR-034: Windows Desktop Packaging Strategy — PyInstaller Onedir with Inno Setup (M11)

## Status
Accepted

## Context
Transitioning the assistant from a developer repository to an installable Windows desktop application requires packaging Python 3.11, heavy native C-extensions (`sounddevice`/PortAudio, `onnxruntime`, `pillow`, `mss`, `pycaw`/`comtypes`), and runtime assets into an executable distribution.

We evaluated three packaging architectures:
1. **Single-file Executable (`PyInstaller --onefile`)**: Bundles everything into a single `.exe`. However, on every launch the bootloader extracts 150MB+ of binaries into a temporary directory (`%TEMP%/_MEIxxxxxx`), adding 5–10 seconds of cold startup latency, triggering aggressive antivirus false positives, and leaving orphan files on unexpected termination.
2. **Directory Bundle (`PyInstaller --onedir`)**: Pre-extracts all binaries and libraries into an application directory (`PersonalAI/PersonalAI.exe` and `_internal/`). Executes instantly, loads native DLLs without temporary extraction, drastically reduces AV false positives, and is the industry standard for Windows desktop software.
3. **Source Distribution (Wheel / pip)**: Requires end users to install Python 3.11, manage virtual environments, and configure environment variables, which is unacceptable for a consumer desktop assistant.

## Decision
We adopt **PyInstaller `--onedir` directory distribution paired with an Inno Setup Windows installer**:
1. **Packaging Specification (`PersonalAI.spec`)**:
   - Compiles a `--onedir` bundle containing `PersonalAI.exe` and dependency subfolder `_internal/`.
   - Windowed mode enabled (`console=False`) to suppress the console window during desktop use.
   - Collects critical hidden imports: `pystray._win32`, `openwakeword`, `sounddevice`, `comtypes.stream`.
   - Bundles required models and application icons while stripping test runners (`pytest`, `unittest`) and packaging tools.
2. **Path Resolution & Data Separation Layer (`src/utils/paths.py`)**:
   - Differentiates between read-only bundled assets (`sys._MEIPASS`) and user-owned mutable data.
   - User database, logs, and optional custom models are strictly stored in `%LOCALAPPDATA%\PersonalAI\`.
   - User settings and credentials are stored in `%APPDATA%\PersonalAI\`.
   - The application never attempts to write to `Program Files` or the installation directory.
3. **Rotating File Diagnostics**:
   - Adds a `RotatingFileHandler` writing structured logs to `%LOCALAPPDATA%\PersonalAI\logs\app.log` (10MB max, 3 backups), ensuring crash logs are preserved when running without a console.
4. **Inno Setup Windows Installer (`PersonalAI-Setup.exe`)**:
   - Packages the `--onedir` output into a standard Windows installer.
   - Default install target: `{localappdata}\Programs\PersonalAI` (per-user installation, zero UAC admin requirement).
   - Generates Start Menu shortcut, optional Desktop shortcut, and Windows Add/Remove Programs uninstaller.
   - Preserves user databases and settings during application upgrades.

## Consequences
- **Positive**: Instant application launch; zero temporary directory extraction lag; high native DLL stability; clean user-level installer; robust diagnostics written to AppData; zero external Python prerequisites for end users.
- **Negative**: Uncompressed installed footprint is ~250–350 MB; unsigned binary will trigger Windows SmartScreen warning on first launch until an Authenticode certificate is configured in production CI/CD.
