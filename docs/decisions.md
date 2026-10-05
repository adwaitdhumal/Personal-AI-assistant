# Architecture Decision Records (ADRs)

This document records the architectural and engineering decisions made for the Personal AI Desktop Assistant project.

---

## ADR-001: Adoption of `src/` Layout over Flat Layout

### Status
Accepted

### Context
When organizing a Python codebase, projects typically choose between a flat layout (where package directories reside directly in the repository root) or a `src/` layout (where code is isolated inside a `src/` subdirectory). Flat layouts frequently introduce import anomalies during testing: tests may inadvertently import against the local uninstalled working directory rather than the installed package, masking packaging defects, missing package data, or build errors.

### Decision
We adopt the `src/` layout (`src/personal_ai_assistant` / `src/*`) for all application source code, configured via `pyproject.toml` and `setuptools`.

### Consequences
- **Positive**: Prevents accidental imports from the local working directory during test runs; ensures tests execute against the correctly installed package. Enforces clean packaging discipline.
- **Negative**: Requires installing the package in editable mode (`pip install -e .`) before running tests or development scripts locally.

---

## ADR-002: Configuration Management via `pydantic-settings`

### Status
Accepted

### Context
The assistant requires robust configuration management across varied environments (local development, production, and automated testing). The system must read settings from environment variables, `.env` files, and hardcoded defaults with strict type safety, constraint validation (e.g., valid log levels, temperature bounds, port ranges), and protection against accidental runtime mutations.

### Decision
We use `pydantic-settings` (`BaseSettings`) with frozen models (`frozen=True`) to implement a layered configuration hierarchy:
1. Environment variables (highest priority)
2. `.env` file values
3. Default values defined in code (lowest priority)

### Consequences
- **Positive**: Provides compile-time and runtime type validation, automatic environment variable parsing with prefixes (e.g., `LOG_`, `LLM_`), and guarantees immutability to prevent configuration drift during execution.
- **Negative**: Adds a dependency on `pydantic` and `pydantic-settings`. Model definitions require explicit schema declarations.

---

## ADR-003: Structured Logging with `structlog`

### Status
Accepted

### Context
Traditional text loggers produce unstructured string lines that are difficult to parse, search, and aggregate in production. Concurrently, human developers require clean, color-coded terminal output during local development. The assistant also needs context-bound metadata (such as conversation IDs, component tags, and execution latency) attached to logs without repetitive string concatenation.

### Decision
We standardize on `structlog` as the primary logging subsystem, bridging to Python's standard library `logging`. We configure an environment-aware renderer:
- Human-readable, colored output via `structlog.dev.ConsoleRenderer` for local console sessions.
- Machine-parsable JSON lines via `structlog.processors.JSONRenderer` for production environments.

### Consequences
- **Positive**: Uniform structured key-value log entries, unified context propagation via contextvars, easy transition between console readability and machine JSON aggregation.
- **Negative**: Slightly steeper learning curve than standard library `logging.getLogger(__name__)`.

---

## ADR-004: Provider Interfaces via `typing.Protocol` over Abstract Base Classes

### Status
Accepted

### Context
The application needs pluggable implementations for key external dependencies (LLM providers, Speech-to-Text engines, Text-to-Speech engines). Traditionally, Python architectures employ Abstract Base Classes (`abc.ABC`). However, ABCs enforce nominal subtyping requiring explicit inheritance, which increases coupling and complicates testing, third-party adapters, and lightweight mock implementations.

### Decision
We use `typing.Protocol` with `@runtime_checkable` to define provider interfaces (e.g., `LLMProvider`). Any class providing conforming method signatures fulfills the contract via structural subtyping (duck typing).

### Consequences
- **Positive**: Completely decouples provider implementations from assistant core packages; enables simple mocking in test suites without subclassing; more idiomatic in modern Python; fully verified by static analysis tools (`mypy`).
- **Negative**: Runtime `isinstance` checks on protocols inspect only method presence and names, not signature types (though static type checking catches signature mismatches).

---

## ADR-005: Async-First LLM Provider Interface

### Status
Accepted

### Context
Interacting with Large Language Models involves network I/O and streaming token generation that can block worker threads for seconds. Designing a synchronous API and retrofitting asynchronous streaming later causes widespread breaking changes across orchestration, GUI, and audio pipelines.

### Decision
All provider interfaces are declared asynchronous from day one (`async def complete()`, `async def complete_stream() -> AsyncIterator[LLMResponseChunk]`).

### Consequences
- **Positive**: Native support for non-blocking token streaming to the desktop UI and audio pipeline. High responsiveness without thread starvation or premature blocking.
- **Negative**: Callers must operate within an asynchronous runtime event loop (`asyncio`), requiring `pytest-asyncio` for test execution.

---

## ADR-006: Cached Settings via `get_settings()` Function

### Status
Accepted

### Context
Application components need convenient access to the configuration singleton without re-reading environment variables and parsing files on every lookup. Conversely, using a static global instance makes testing difficult because modifying environment variables in one test would not take effect or would leak into subsequent tests.

### Decision
We expose settings access through a `get_settings()` function backed by an internal `@lru_cache(maxsize=1)` constructor, paired with an explicit `clear_settings_cache()` helper used in pytest fixtures.

### Consequences
- **Positive**: Simple, zero-overhead access without heavyweight dependency injection frameworks. Test isolation is straightforward: clearing the cache before and after test cases provides deterministic configuration states.
- **Negative**: Developers must call `get_settings()` rather than importing an instantiated global object, and test authors must rely on cache clearing when mocking environment variables.
