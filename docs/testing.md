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

### Async Test Execution (`asyncio_mode = "auto"`)

Because `asyncio_mode` is set to `"auto"`, any test function defined with `async def test_*()` is automatically executed within an asynchronous event loop. Manual `@pytest.mark.asyncio` decorators are not required.

---

## Test Directory Structure

The test suite is organized into three distinct tiers:

```text
tests/
├── conftest.py                     # Global fixtures (environment sanitization, cache resets)
├── unit/                           # Fast, isolated unit tests with zero external dependencies
│   ├── test_config.py              # Settings loading, validation, and immutability tests
│   ├── test_logging.py             # Structured logger configuration and handler tests
│   ├── test_llm_interfaces.py      # LLM Models, serialization, and LLMProvider Protocol
│   ├── test_llm_exceptions.py      # LLM domain exception hierarchy tests
│   ├── test_conversation_context.py# Multi-turn history, pruning, and system prompts
│   ├── test_openai_provider.py     # OpenAIProvider with mocked AsyncOpenAI client
│   ├── test_provider_factory.py    # LLM provider factory tests
│   ├── test_orchestrator.py        # AgentOrchestrator conversation flow & streaming
│   ├── test_voice_exceptions.py    # Voice domain exceptions (AudioError, STTError, TTSError)
│   ├── test_audio_models.py        # AudioData, STTResponse, TTSResponse models
│   ├── test_stt_interfaces.py      # STTProvider Protocol validation
│   ├── test_tts_interfaces.py      # TTSProvider Protocol validation
│   ├── test_whisper_provider.py    # OpenAIWhisperSTTProvider with mocked AsyncOpenAI
│   ├── test_openai_tts_provider.py # OpenAITTSProvider with mocked AsyncOpenAI
│   ├── test_sapi_tts_provider.py   # WindowsSapiTTSProvider (offline Windows SAPI)
│   ├── test_stt_factory.py         # STT provider factory tests
│   ├── test_tts_factory.py         # TTS provider factory tests
│   ├── test_audio_device_manager.py# AudioDeviceManager device discovery tests
│   ├── test_audio_recorder.py      # AudioRecorder in-memory recording tests
│   ├── test_audio_player.py        # AudioPlayer playback tests
│   └── test_voice_assistant.py     # VoiceAssistant adapter unit tests
├── integration/                    # Multi-component and pipeline integration tests
│   ├── test_assistant_e2e.py       # Full conversational pipeline integration test
│   └── test_voice_e2e.py           # Full voice turn pipeline (Audio -> STT -> Orch -> TTS -> Audio)
└── manual/                         # Documented manual test procedures and scripts
    ├── run_assistant.py            # Manual interactive text REPL
    └── test_voice_assistant.py     # Manual audio device and voice pipeline validation
```

- **`tests/unit/`**: Verifies discrete functions, models, and classes in isolation. Unit tests must run in milliseconds and never execute live network requests or launch external processes.
- **`tests/integration/`**: Verifies interactions between multiple subsystems (e.g., orchestrator with mocked LLM providers, complete audio pipeline).
- **`tests/manual/`**: Holds instructions and verification protocols for scenarios where automation is unfeasible (e.g., physical microphone capture, desktop UI visual rendering).

---

## Naming Conventions

Strict naming conventions ensure automated discovery by pytest:

| Target | Convention | Example |
| :--- | :--- | :--- |
| **Test Files** | `test_<module>.py` | `test_config.py`, `test_logging.py` |
| **Test Classes** | `Test<Feature>` | `TestLoggingSettings`, `TestGetSettings` |
| **Test Functions** | `test_<behavior>` | `test_level_from_env()`, `test_frozen()` |

---

## Current Test Coverage (M2 Status)

- **M0**: 52 unit tests verifying configuration, logging, and protocols.
- **M1**: 90 unit tests passed, 1 skipped (live API test skipped when `LLM_API_KEY` is not set), 0 failed.
- **M2**: 148 unit and integration tests passed, 1 skipped, 0 failed.


### 1. Configuration System (`tests/unit/test_config.py`)
- **Default Loading**: Validates default values across `AppSettings`, `LoggingSettings`, and `LLMSettings`.
- **Environment Overrides**: Verifies environment variables override defaults (e.g., `LOG_LEVEL`, `APP_ENV`, `LLM_TEMPERATURE`).
- **Case Normalization**: Validates case-insensitivity on enum and string values (e.g., `"warning"` -> `"WARNING"`).
- **Schema Validation**: Confirms invalid values (out-of-range temperatures, unrecognized environments, invalid log levels) raise validation errors.
- **Immutability (Frozen Models)**: Verifies direct attribute mutation raises validation errors.
- **Cache Lifecycle**: Validates that `get_settings()` returns a cached singleton and `clear_settings_cache()` allows deterministic reloading across tests.

### 2. Logging Subsystem (`tests/unit/test_logging.py`)
- **Initialization**: Smoke tests verifying `setup_logging()` runs cleanly.
- **Formats**: Ensures switching between `"console"` and `"json"` formats configures correctly.
- **Log Level Setting**: Verifies root logger log levels match configured inputs.
- **Idempotence**: Confirms repeated invocations do not duplicate stream handlers.
- **Logger Emission**: Tests that context-bound loggers emit events without runtime errors.
- **Auto-Initialization**: Validates that calling `get_logger()` without prior `setup_logging()` initializes automatically.

---

## Shared Test Fixtures (`tests/conftest.py`)

To ensure complete test isolation and deterministic results, `tests/conftest.py` provides:

- **`_clean_settings_cache`** (`autouse=True`): Automatically clears the settings LRU cache before and after every test function so environment variables modified in one test do not leak into another.
- **`clean_env`**: Monkeypatch fixture that removes any existing host environment variables matching `APP_*`, `LOG_*`, or `LLM_*`, ensuring tests execute in a clean environment.

---

## Running Tests

Execute the full test suite from the repository root:

```powershell
pytest
```

Run only unit tests:
```powershell
pytest tests/unit
```

Run a specific test file with detailed output:
```powershell
pytest tests/unit/test_config.py -v
```

Run tests matching a specific expression:
```powershell
pytest -k "test_frozen"
```

---

## Quality Conventions & Milestone Gates

1. **Zero Failing Tests**: Every milestone must pass 100% of existing tests before being marked complete.
2. **No Suppressed Failures**: Tests must never silently pass on errors; assertions must be explicit.
3. **Pristine State**: Tests must not leave persistent files, environment variable changes, or lingering background processes.
4. **Manual Test Documentation**: If a feature cannot be tested via automation (e.g., physical audio hotkeys), step-by-step verification instructions must be documented in `tests/manual/` with expected outcomes.
