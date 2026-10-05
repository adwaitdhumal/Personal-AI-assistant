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

---

## ADR-007: Domain Exception Hierarchy for the LLM Layer

### Status
Accepted

### Context
Directly exposing vendor-specific exceptions (such as `openai.AuthenticationError` or `openai.APITimeoutError`) to the orchestration, desktop UI, or voice layers creates tight coupling to external vendor libraries, violating Clean Architecture. When future providers (e.g., Anthropic, Gemini, local Ollama) are added, consumers would be forced to catch a fragmented web of vendor exceptions.

### Decision
We introduce a domain-level exception hierarchy rooted at `LLMError`:
- `LLMError`: Base exception for all model and provider failures.
- `LLMProviderError(LLMError)`: Base class for provider failures with optional `provider` and `status_code` metadata.
- `LLMAuthenticationError(LLMProviderError)`: Authentication or missing credentials.
- `LLMRateLimitError(LLMProviderError)`: Rate limit or quota exhaustion.
- `LLMTimeoutError(LLMProviderError)`: Request timeout exceeded.
- `LLMConnectionError(LLMProviderError)`: Network or transport reachability failure.

All concrete providers must catch SDK-specific exceptions and re-raise the corresponding domain exceptions.

### Consequences
- **Positive**: Complete provider isolation. Higher layers handle errors uniformly without vendor imports.
- **Negative**: Provider authors must implement exception mapping logic for each integrated SDK.

---

## ADR-008: AsyncOpenAI Integration Behind `LLMProvider` Protocol

### Status
Accepted

### Context
Milestone M1 requires the first concrete LLM implementation. OpenAI's REST API and client library are the industry standard for LLM integration and share wire compatibility with alternative backends (such as Groq, Together AI, and local engines like Ollama and vLLM).

### Decision
We implement `OpenAIProvider` wrapping `openai.AsyncOpenAI` behind the `LLMProvider` protocol. The provider supports configurable model defaults, `base_url` overrides (for OpenAI-compatible backends), request timeouts, and token usage translation.

### Consequences
- **Positive**: High performance, native async streaming, and immediate compatibility with a broad ecosystem of inference servers via `base_url`.
- **Negative**: Adds `openai>=1.30.0` dependency.

---

## ADR-009: Decoupled `ConversationContext` with Sliding-Window Pruning

### Status
Accepted

### Context
Managing conversational history requires tracking user messages, assistant responses, and system instructions. Unbounded histories risk context window overflow and escalating token costs. Tight coupling between context tracking and the LLM client makes state management difficult to test or serialize.

### Decision
We introduce `ConversationContext` as a standalone state manager in `src/agent/context/`. It operates solely on domain `Message` models, supports configurable system instructions, provides serialization methods (`to_dict` / `from_dict`), and enforces optional sliding-window pruning (`max_messages`) to safeguard against context overflow.

### Consequences
- **Positive**: Completely testable in memory without network calls or mocks. Can be persisted to SQLite or disk in future milestones.
- **Negative**: The application orchestrator must explicitly pass conversation messages between turns.

---

## ADR-010: Agent Orchestrator Application Layer

### Status
Accepted

### Context
A dedicated application layer is required to coordinate user text input, conversation history updates, model invocation, streaming token delivery, and observability logging.

### Decision
We implement `AgentOrchestrator` in `src/agent/orchestrator/orchestrator.py`. It accepts any object satisfying `LLMProvider` and an optional `ConversationContext`, validates user input, handles both unary (`handle_message`) and streaming (`handle_message_stream`) interactions, and emits structured logs via `structlog`.

### Consequences
- **Positive**: Clean separation between input/UI layers and model execution. Simplifies adding CLI, GUI, or voice interfaces later without rewriting orchestrator logic.
- **Negative**: All conversations route through the orchestrator's event methods.

---

## ADR-011: In-Memory Audio Data Abstraction (`AudioData`)

### Status
Accepted

### Context
Voice interfaces require processing audio between the microphone, speech-to-text models, text-to-speech synthesizers, and speakers. Writing raw microphone recordings to temporary files on disk creates security and privacy vulnerabilities, risks orphaned files, and introduces disk I/O latency.

### Decision
We introduce `AudioData` in `src/voice/interfaces/models.py`. It holds audio content as in-memory bytes with format, sample rate, and channel metadata, plus PCM duration estimators. No raw recordings are permanently written to disk or logged to observability channels.

### Consequences
- **Positive**: High privacy and security posture; zero disk footprint; fast in-memory transfers across STT and TTS services.
- **Negative**: Long recordings consume system RAM (mitigated by bounded recording durations).

---

## ADR-012: STT and TTS Provider Protocols (`STTProvider`, `TTSProvider`)

### Status
Accepted

### Context
Voice recognition and synthesis backends vary widely between cloud offerings (OpenAI, Google Cloud, Azure, ElevenLabs) and local offline engines (Whisper.cpp, Coqui, Faster-Whisper, Windows SAPI). Direct coupling to any single vendor's SDK would prevent swapping providers or running offline.

### Decision
We define `STTProvider` and `TTSProvider` via Python `typing.Protocol` with runtime checkability:
- `STTProvider.transcribe(audio: AudioData, **kwargs) -> STTResponse`
- `TTSProvider.synthesize(text: str, **kwargs) -> TTSResponse`
Both protocols are async-first and map provider-specific errors into domain `STTError` and `TTSError` hierarchies.

### Consequences
- **Positive**: Complete provider abstraction. Application services interact only with domain audio models and protocols.
- **Negative**: Each concrete provider must implement exception translation and parameter adaptation.

---

## ADR-013: Dual Cloud (OpenAI Whisper/TTS) and Offline Local (Windows SAPI) Provider Strategy

### Status
Accepted

### Context
Developers on Windows need to test voice synthesis locally without incurring API costs or requiring internet connectivity. In production, users desire high-quality neural voices.

### Decision
We implement:
1. `OpenAIWhisperSTTProvider` and `OpenAITTSProvider` utilizing the existing `openai` client (compatible with OpenAI and local OpenAI-compatible endpoints via `base_url`).
2. `WindowsSapiTTSProvider` leveraging Windows built-in `System.Speech.Synthesis.SpeechSynthesizer` via PowerShell for 100% offline, zero-dependency, local voice synthesis.
3. Deterministic `MockSTTProvider` and `MockTTSProvider` for zero-network automated unit testing.

### Consequences
- **Positive**: Out-of-the-box offline TTS on any Windows laptop without extra API keys; full access to cloud neural models when configured.
- **Negative**: Windows SAPI voice quality is robotic compared to modern neural TTS models.

---

## ADR-014: VoiceAssistant Adapter Pattern Around AgentOrchestrator

### Status
Accepted

### Context
The assistant was designed in M1 as a pure text-based reasoning agent. Introducing voice input and output could tempt developers to refactor `AgentOrchestrator` to accept audio streams directly, tightly coupling the core agent to audio hardware, sample rates, and device failures.

### Decision
We implement `VoiceAssistant` in `src/voice/service/voice_assistant.py` as an external adapter wrapping `AgentOrchestrator`:
`Audio -> STTProvider -> AgentOrchestrator.handle_message() -> TTSProvider -> Audio`
The `AgentOrchestrator` remains 100% audio-agnostic. If TTS fails, the adapter degrades gracefully by returning the text answer.

### Consequences
- **Positive**: Strict adherence to Clean Architecture. Text and voice interfaces share identical orchestration logic. Hardware or voice failures cannot corrupt conversation context.
- **Negative**: Adds an extra delegation hop in the call stack.

---

## ADR-015: Tool Abstraction & Structured Result Protocol (`Tool`, `ToolResult`)

### Status
Accepted

### Context
Milestone M3 enables the assistant to interact with the host Windows machine. In naïve implementations, models directly run shell strings or tools return raw strings without structured metadata. This leads to brittle parsing, security vulnerabilities, and difficulties capturing execution metrics or errors.

### Decision
We introduce:
1. `Tool` protocol (`@runtime_checkable`) and `BaseTool` class:
   - Properties: `name`, `description`, `parameters_schema` (JSON Schema), `permission_tier`.
   - Method: `async def execute(arguments: dict[str, Any]) -> ToolResult`.
2. `ToolResult` model:
   - Strongly typed fields: `success: bool`, `tool_name: str`, `result_data: Any`, `error: str | None`, `execution_metadata: dict[str, Any]` (measuring execution timing in milliseconds).
3. `ToolDefinition`: Declarative schema model convertible to OpenAI function-calling format.

### Consequences
- **Positive**: Uniform contract across all tools. Caller receives rich structured data and guaranteed error containment.
- **Negative**: Tools must declare explicit JSON schemas and return structured dictionaries or primitives rather than arbitrary strings.

---

## ADR-016: Centralized `ToolRegistry` for Discovery and Schema Generation

### Status
Accepted

### Context
The application needs a single source of truth for available capabilities to prevent unauthorized tool execution, handle duplicate registrations safely, and dynamically provide tool schemas to LLM providers during inference.

### Decision
We implement `ToolRegistry` in `src/tools/registry/registry.py`:
- Registration with duplicate name detection (requires explicit `overwrite=True` to replace).
- Lookup, listing, and unregistration methods.
- Dynamic export of OpenAI-compatible function schemas (`get_schemas()`) and domain definitions (`get_definitions()`).

### Consequences
- **Positive**: Explicit inventory of capabilities; easy extensibility; LLM prompt generation is completely decoupled from tool implementations.
- **Negative**: All tools must be explicitly registered prior to orchestrator execution.

---

## ADR-017: Independent Application-Enforced Permission Subsystem (`PermissionManager`, `PermissionPolicy`)

### Status
Accepted

### Context
LLMs can be tricked via jailbreaks, indirect prompt injections, or hallucinations into requesting dangerous system operations. A critical architectural requirement is that the permission policy must NEVER be evaluated or trusted based solely on LLM decisions; the application layer must independently enforce access control.

### Decision
We establish a multi-tier permission architecture in `src/tools/permissions/`:
1. `PermissionTier`: `SAFE`, `CONFIRMATION_REQUIRED`, and `BLOCKED`.
2. `PermissionPolicy`: Rules defining tool tier assignments, prohibited shell injection patterns (e.g. `;`, `|`, `&&`, `$()`, `cmd.exe`, `powershell`), and prohibited paths (`..`, `Windows\System32\config`, credentials).
3. `PermissionManager`: Independent policy engine. Before any tool executes, it evaluates tool permissions and validates argument safety. Violations are blocked immediately with `PermissionDecision(allowed=False, tier=BLOCKED)`.

### Consequences
- **Positive**: Strict defense-in-depth security. Malicious inputs or model hallucinations are intercepted before reaching OS boundaries.
- **Negative**: Requires maintaining and refining prohibited patterns and permission rules as new tools are introduced.

---

## ADR-018: Safe Windows PC Interaction with Zero-Shell Execution and Application Whitelisting

### Status
Accepted

### Context
Interacting with the user's laptop requires executing local operations (querying CPU/RAM, opening apps, searching files). Using arbitrary shell commands (`subprocess.run(command, shell=True)`) is fundamentally insecure.

### Decision
We implement concrete safe Windows tools in `src/tools/windows/`:
1. **Zero Shell Execution**: We never invoke shell interpreters (`shell=False`). Executables are spawned via `asyncio.create_subprocess_exec` with binary paths resolved by `shutil.which`.
2. **Strict Application Whitelist**: `AppLauncherTool` only permits pre-approved application keys (`chrome`, `notepad`, `calc`, `code`, `explorer`, `paint`, `terminal`). Arbitrary binaries or scripts are rejected.
3. **Bounded Read-Only Filesystem Operations**:
   - `FileSearchTool`: Capped result limits (max 50), skips high-volume system directories (`AppData`, `.git`, `Windows`), strictly read-only.
   - `FileMetadataTool`: Non-mutating stat inspection.
   - `FileReadTool`: Capped text reading (max 50 KB), rejects binary files with null bytes, rejects path traversal (`..`).
4. **Standard Metrics Library**: `psutil` is used for reliable CPU, RAM, disk, and process status inspection without scraping CLI commands.

### Consequences
- **Positive**: Laptop operations are guaranteed safe, non-destructive, and resilient to command injection.
- **Negative**: Tools cannot execute unsupported arbitrary software unless explicitly added to the approved whitelist.

---

## ADR-019: Safe URL Validation and Browser Navigation (`OpenUrlTool`)

### Status
Accepted

### Context
Allowing the assistant to navigate to web pages requires handling user-supplied and LLM-generated URLs. In Windows, invoking standard openers (e.g. `start <url>` or `rundll32 url.dll`) can execute local applications, scripts, or trigger arbitrary protocols (such as `file://C:/malicious.exe` or `javascript:...`).

### Decision
We implement `OpenUrlTool` with strict scheme validation:
1. Parse every URL via `urllib.parse.urlparse`.
2. Reject any URL lacking a valid host or containing schemes other than `http` and `https`.
3. Disallow dangerous pseudo-protocols (`file:`, `javascript:`, `data:`, `vbscript:`, `cmd:`, `powershell:`).
4. Launch using Python's standard `webbrowser.open(url, new=2)` to ensure browser dispatch without spawning raw command shells.

### Consequences
- **Positive**: Eliminates URL-based arbitrary code execution and local protocol abuse.
- **Negative**: Local file browsing must use dedicated file tools rather than URL schemes.

---

## ADR-020: Canonicalized Folder Navigation with Sandbox Restrictions (`OpenFolderTool`)

### Status
Accepted

### Context
Opening local folders in File Explorer is a common assistant task ("Open my Downloads folder"). However, accepting unvalidated folder paths could allow directory traversal, exploration of sensitive OS internals (`C:\Windows\System32`), or unauthorized navigation across other users' profiles.

### Decision
We implement `OpenFolderTool` with canonical path resolution and sandbox verification:
1. Canonicalize all incoming folder paths with `Path.resolve()`.
2. Verify that the target path is contained within explicitly approved root directories: user profile subfolders (Downloads, Documents, Desktop, Pictures, Music, Videos) and the active assistant workspace.
3. Explicitly reject root drive volumes (`C:\`), Windows system folders (`C:\Windows`, `C:\Program Files`), and paths containing traversal sequences (`..`).
4. Launch File Explorer safely via `os.startfile()` without invoking shell interpreters.

### Consequences
- **Positive**: Strict sandbox boundaries prevent exploration of sensitive system files.
- **Negative**: Users cannot request opening arbitrary system directories outside the approved user profile locations.

---

## ADR-021: Action-Aware Permission Evaluation for Audio Volume Management (`VolumeControlTool`)

### Status
Accepted

### Context
Querying audio metrics is safe and informative, but abruptly altering output volume to 100% can startle users or damage audio hardware. Treating all actions under a single permission tier would either overly restrict safe inspections or grant dangerous autonomy to volume modifications. Furthermore, volume changes must avoid invoking shell commands (e.g. nircmd).

### Decision
We implement:
1. Native Windows Core Audio integration via the `pycaw` COM interface (`IAudioEndpointVolume`).
2. Action-aware tier evaluation in `PermissionPolicy` and `PermissionManager`: `manage_volume` with action `"get"`, `"mute"`, or `"unmute"` evaluates as `SAFE`, whereas `action="set"` evaluates as `CONFIRMATION_REQUIRED`.
3. Strict range validation clamping volume percentages between 0 and 100.

### Consequences
- **Positive**: Safe information retrieval without friction; dangerous or loud volume jumps require explicit confirmation. Zero shell dependencies.
- **Negative**: `PermissionManager` requires action-aware rule evaluation rather than simple name-only lookups.

---

## ADR-022: In-Memory Bounded Screen Capture Without Vision Coupling (`ScreenshotTool`)

### Status
Accepted

### Context
Providing screen capture capability in M4 must not inadvertently trigger uncontrolled disk accumulation of image files or premature vision/multimodal LLM analysis, which is scheduled for M6.

### Decision
We implement `ScreenshotTool` with the following constraints:
1. Screen frames are grabbed via `mss` (with `PIL.ImageGrab` fallback) and kept in memory as bytes.
2. The tool returns structured capture metadata (dimensions, byte size, format, timestamp) to the agent context.
3. Permanent disk persistence is disabled by default; if an explicit path is requested, path traversal is verified and blocked.
4. Multimodal LLM analysis is explicitly deferred to M6 (Screen Vision).

### Consequences
- **Positive**: Lightweight, bounded resource consumption with no unprompted disk writes; maintains clear architectural boundaries between M4 (capture) and M6 (understanding).
- **Negative**: The agent cannot "see" or describe the screenshot content until M6.

---

## ADR-023: Controlled Web Intelligence via Pluggable `WebSearchProvider` and Explicit `WebSearchTool`

### Status
Accepted

### Context
To answer factual questions, retrieve current software release information, and research topics beyond model training cutoffs, the assistant requires web search capabilities. However, providing web access to an AI agent introduces significant security risks:
1. Direct arbitrary network access (e.g. allowing the LLM to emit raw HTTP requests or fetch arbitrary URLs) exposes the user's local network, enables SSRF (Server-Side Request Forgery), and can leak private data.
2. Full browser automation (e.g. Selenium, Playwright) is heavyweight, brittle, and introduces extensive attack surfaces (executing arbitrary clientside scripts, clicking unapproved elements, downloading unverified files).
3. Vendor lock-in: Hardcoding a single commercial search API (such as Google or Bing) complicates local development, testing, and future provider transitions.

### Decision
We introduce a structured web intelligence subsystem with strict boundaries:
1. **Provider Abstraction Protocol (`WebSearchProvider`)**:
   - Defined via `typing.Protocol` with `@runtime_checkable`.
   - Async-first method: `search(request: SearchRequest) -> WebSearchResponse`.
   - Decoupled from concrete search engines via factory (`create_web_search_provider`).
   - Supports zero-credential public search (`DuckDuckGoSearchProvider`), API-keyed search (`TavilySearchProvider`), and offline testing (`MockWebSearchProvider`).
2. **Explicit, Typed Tool Boundary (`WebSearchTool`)**:
   - The LLM interacts with the web solely through the explicit `web_search` tool registered in `ToolRegistry`.
   - The tool strictly validates the query (non-empty, capped at 500 characters) and bounds the result limit (1 to 10 results, default 5).
   - Returns structured metadata: title, canonical URL, concise informative snippet/summary, and source domain. Arbitrary webpage body crawling and clientside JavaScript rendering are intentionally deferred to prevent sandbox escape and heavy browser bloat.
3. **Security Boundary Enforcement**:
   - Zero arbitrary HTTP request capabilities are granted to the model.
   - Zero shell commands, subprocess networking, or curl/PowerShell invocations are permitted.
   - Browser automation and unrestricted web crawling are explicitly deferred to future milestones when proper sandboxing and user consent models are in place.
   - Permission tier is classified as `SAFE` (read-only, non-destructive), while exempting natural search query punctuation from command injection false positives.

### Consequences
- **Positive**: Provides safe, structured, source-grounded search capabilities; zero risk of arbitrary network exploration or SSRF; fully testable offline; painless replacement of search backends.
- **Negative**: The assistant cannot directly navigate interactive web apps, submit forms, or render complex JavaScript single-page applications.

---

## ADR-024: Deferral of Knowledge & RAG in Favor of Desktop Screen Vision (M6)

### Status
Accepted

### Context
The original roadmap included a Knowledge & Retrieval-Augmented Generation (RAG) milestone immediately following Web Intelligence. However, this project is fundamentally an agentic Windows desktop assistant (a Siri-like desktop agent), not an enterprise document question-answering tool. The highest-value next step for desktop integration is multimodal screen vision (interpreting active windows, desktop states, and screenshot context), followed by persistent memory and planning.

### Decision
We adjust the milestone sequence:
1. Milestone 6 is designated as **Screen Vision** (multimodal vision understanding of desktop screenshots, active window context, and visual ground truth).
2. Knowledge & Retrieval-Augmented Generation (RAG) over personal documents is deferred as an optional future capability.
3. The revised sequence is: M5 (Web Intelligence) → M6 (Screen Vision) → M7 (Persistent Memory) → M8 (Advanced Agent / Planning) → M9 (Desktop GUI) → M10 (Release Polish).

### Consequences
- **Positive**: Aligns immediate milestone development with core desktop assistant workflows; leverages M4's `capture_screenshot` and `get_active_window` tools directly; avoids building heavy vector database infrastructure premature to user needs.
- **Negative**: Personal document indexing is not available in the near term unless retrieved via local file search tools.





