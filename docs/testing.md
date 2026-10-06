# Testing Strategy

This document details the testing architecture, directory conventions, execution procedures, and quality standards for the Personal AI Desktop Assistant.

---

## Testing Framework & Tooling

The testing suite is built on modern Python testing utilities:

- **Test Runner**: [pytest](https://docs.pytest.org/) (>= 8.0)
- **Async Support**: [pytest-asyncio](https://pytest-asyncio.readthedocs.io/) (>= 0.23)
- **Configuration**: Managed centrally in `pyproject.toml` under `[tool.pytest.ini_options]`:
  ```toml
  [tool.pytest.ini_options]
  testpaths = ["tests"]
  asyncio_mode = "auto"
  python_files = ["test_*.py"]
  python_classes = ["Test*"]
  python_functions = ["test_*"]
  addopts = "-v --tb=short"
  ```

---

## Test Directory Structure

```text
tests/
├── conftest.py                      # Global fixtures (clean environment, cache resets)
├── unit/                            # Fast, isolated unit tests with zero live network calls
│   ├── test_config.py               # Settings loading, validation, and immutability
│   ├── test_logging.py              # Structured logger configuration and handler tests
│   ├── test_llm_interfaces.py       # Message, LLMResponse, ToolCall, and protocol tests
│   ├── test_openai_provider.py      # OpenAI provider and exception translation tests
│   ├── test_orchestrator.py         # Agent orchestrator multi-turn conversation tests
│   ├── test_audio_models.py         # In-memory AudioData buffer and validation tests
│   ├── test_audio_device_manager.py # sounddevice hardware querying tests
│   ├── test_whisper_provider.py     # Speech-to-text provider tests
│   ├── test_openai_tts_provider.py  # Cloud TTS provider tests
│   ├── test_sapi_tts_provider.py    # Windows SAPI offline TTS tests
│   ├── test_tool_interfaces.py      # Tool Protocol, BaseTool, ToolResult models (M3)
│   ├── test_tool_registry.py        # ToolRegistry registration, lookup & schemas (M3)
│   ├── test_permission_manager.py   # PermissionPolicy & PermissionManager tests (M3)
│   ├── test_tool_executor.py        # ToolExecutor validation, timing & containment (M3)
│   ├── test_system_info_tool.py     # SystemInfoTool CPU, RAM, Disk, OS tests (M3)
│   ├── test_app_launcher_tool.py    # AppLauncherTool whitelist & zero-shell tests (M3)
│   ├── test_app_status_tool.py      # AppStatusTool running process lookup tests (M3)
│   ├── test_file_search_tool.py     # FileSearchTool bounded read-only search tests (M3)
│   ├── test_file_metadata_tool.py   # FileMetadataTool attributes & timestamps tests (M3)
│   ├── test_file_read_tool.py       # FileReadTool bounded text viewer & binary check (M3)
│   ├── test_open_url_tool.py        # OpenUrlTool strict URL validation tests (M4)
│   ├── test_open_folder_tool.py     # OpenFolderTool canonicalized folder sandbox tests (M4)
│   ├── test_media_control_tool.py   # MediaControlTool virtual keys & actions tests (M4)
│   ├── test_volume_control_tool.py  # VolumeControlTool Core Audio COM API tests (M4)
│   ├── test_screenshot_tool.py      # ScreenshotTool in-memory capture & metadata tests (M4)
│   ├── test_active_window_tool.py   # ActiveWindowTool foreground window inspection tests (M4)
│   ├── test_search_models_and_exceptions.py # SearchRequest, models & error hierarchy tests (M5)
│   ├── test_search_providers.py     # DuckDuckGo, Tavily, Mock, and factory tests (M5)
│   ├── test_web_search_tool.py      # WebSearchTool execution, validation & permission tests (M5)
│   ├── test_screen_vision.py        # Screen capture, downsampling, vision providers & tools (M7)
│   ├── test_memory.py               # Memory models, secret detection, SQLite CRUD & tools (M8)
│   ├── test_planning.py             # Plan models, DAG validation, loops, retries & execution (M9)
│   ├── test_desktop_app.py          # Desktop theme, error sanitization, bridge & widgets (M10)
│   └── test_release_infrastructure.py # AppData, frozen paths, rotating logs, wake guard, health check (M11)
└── integration/                     # End-to-end integration tests
    ├── test_assistant_e2e.py        # Multi-turn text conversation e2e tests
    ├── test_voice_e2e.py            # STT -> Orchestrator -> TTS e2e tests
    ├── test_tools_orchestration_e2e.py # Tool execution, voice, and web search e2e (M3–M5)
    ├── test_screen_vision_e2e.py    # Screen vision tool execution e2e (M7)
    ├── test_memory_e2e.py           # Persistent memory tool execution & context injection e2e (M8)
    ├── test_planning_e2e.py         # Multi-step plan execution, confirmation & orchestration e2e (M9)
    └── test_desktop_app_e2e.py      # Desktop app lifecycle, chat flow & confirmation e2e (M10)
```

---

## Test Suite Progress by Milestone

| Milestone | Passing Tests | Skipped | Status |
| :--- | :---: | :---: | :--- |
| **M0** (Architecture & Foundation) | 30 | 0 | ✅ Baseline passed |
| **M1** (Basic AI Assistant) | 90 | 1 | ✅ 90 passed, 1 skipped, 0 failed |
| **M2** (Voice Interface) | 148 | 1 | ✅ 148 passed, 1 skipped, 0 failed |
| **M3** (Tool Execution & PC Control) | 215 | 1 | ✅ 215 passed, 1 skipped, 0 failed |
| **M4** (Controlled Actions & Windows) | 262 | 1 | ✅ 262 passed, 1 skipped, 0 failed |
| **M5** (Web Intelligence) | 304 | 1 | ✅ 304 passed, 1 skipped, 0 failed |
| **M6** (Hands-Free Voice & Wake Word) | 344 | 1 | ✅ 344 passed, 1 skipped, 0 failed |
| **M6.1 + M6.2** (Local Wake & Ambient UI) | 364 | 1 | ✅ 364 passed, 1 skipped, 0 failed |
| **M7** (Screen Vision & Understanding) | 399 | 1 | ✅ 399 passed, 1 skipped, 0 failed |
| **M8** (Persistent Memory) | 433 | 1 | ✅ 433 passed, 1 skipped, 0 failed |
| **M9** (Advanced Agent / Planning) | 467 | 1 | ✅ 467 passed, 1 skipped, 0 failed |
| **M10** (Desktop GUI / Systems Polish) | 488 | 1 | ✅ 488 passed, 1 skipped, 0 failed |
| **M11** (Production Packaging & Release) | 504 | 1 | 🔵 504 passed, 1 skipped, 0 failed |

*(Note: The 1 skipped test is `tests/integration/test_assistant_e2e.py::test_live_openai_provider`, which conditionally executes only when a live `LLM_API_KEY` is present in the environment)*

---

## Running Tests

Execute the full test suite from the repository root:
```powershell
pytest
```

Run M10 desktop application tests:
```powershell
pytest tests/unit/test_desktop_app.py tests/integration/test_desktop_app_e2e.py
```

Run M9 planning tests:
```powershell
pytest tests/unit/test_planning.py tests/integration/test_planning_e2e.py
```

Run M8 memory tests:
```powershell
pytest tests/unit/test_memory.py tests/integration/test_memory_e2e.py
```

Run M7 screen vision tests:
```powershell
pytest tests/unit/test_screen_vision.py tests/integration/test_screen_vision_e2e.py
```

Run integration tests:
```powershell
pytest tests/integration/
```

Run manual verification scripts:
```powershell
python scripts/test_desktop_app.py
python scripts/test_planning.py
python scripts/test_memory.py
python scripts/test_screen_vision.py
python scripts/test_wake_word.py
python scripts/test_web_search.py
python scripts/test_tools.py
```

