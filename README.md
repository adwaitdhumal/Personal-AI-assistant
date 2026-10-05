# Personal AI Desktop Assistant

A production-quality, milestone-driven AI desktop assistant for Windows. Designed with clean architecture, provider abstraction, and security-first principles.

---

## Current Status

**M3 — Tool Execution & PC Control Foundation: Complete (✅)**

The core project supports:
- **Conversation & Orchestration (M1)**: Multi-turn dialogue, context sliding-window pruning, and OpenAI provider integration.
- **Voice Interface (M2)**: In-memory `AudioData` processing, STT (`OpenAIWhisperSTTProvider`), TTS (`WindowsSapiTTSProvider` offline, `OpenAITTSProvider` cloud), and hardware device management (`sounddevice`).
- **Tool Execution & Security (M3)**: Declarative `Tool` protocol, `ToolRegistry`, typed `ToolResult`, independent `PermissionManager` (Safe, Confirmation Required, Blocked), and safe Windows PC tools (CPU/RAM metrics, whitelisted app launcher, process status, bounded file search, file metadata, safe text reader).

---

## Features Implemented

- **Natural-Language Conversation**: Multi-turn dialogue with streaming token delivery and provider flexibility.
- **Voice I/O**: High-accuracy Speech-to-Text (STT) and low-latency Text-to-Speech (TTS) integration with local Windows SAPI fallback.
- **Safe Tool Execution & PC Control**:
  - `get_system_info`: Real-time CPU, RAM, disk, and Windows OS metrics.
  - `open_application`: Safe launching of approved desktop applications (Chrome, Notepad, VS Code, Calc, Explorer) via strict whitelist without shell execution.
  - `get_application_status`: Process inspection and active status checking.
  - `search_files`: Bounded, read-only pattern search within user directories.
  - `get_file_metadata`: Detailed file size, timestamps, and attributes.
  - `read_file_text`: Bounded read-only text file viewer with binary detection and size limits.
- **Security & Permissions**: Application-enforced security boundaries completely independent of LLM directives.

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

6. **Run the complete test suite**:
   ```powershell
   pytest
   ```

7. **Verify safe tools manually**:
   ```powershell
   python scripts/test_tools.py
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
├── scripts/                # Manual verification utilities
│   ├── run_assistant.py    # Interactive text assistant CLI (M1)
│   ├── test_voice_assistant.py # Microphone & speaker verification (M2)
│   └── test_tools.py       # Safe PC tools verification (M3)
├── src/                    # Application source code (src/ layout)
│   ├── agent/              # Orchestrator and conversation context
│   │   ├── context/        # ConversationContext with sliding window & tool history
│   │   └── orchestrator/   # AgentOrchestrator coordinating LLM & Tool execution
│   ├── config/             # Pydantic-settings & structlog logging
│   ├── llm/                # LLMProvider protocol, OpenAI implementation & factory
│   ├── tools/              # Tool execution, permissions, registry & Windows tools (M3)
│   │   ├── interfaces/     # Tool protocol, BaseTool, ToolResult, ToolDefinition
│   │   ├── permissions/    # PermissionManager, PermissionPolicy, PermissionTier
│   │   ├── registry/       # ToolRegistry for discovery and schema export
│   │   ├── executor/       # ToolExecutor with argument validation & timing
│   │   └── windows/        # Safe Windows tools (system info, app launcher, files)
│   └── voice/              # Audio capture, STT, TTS, and VoiceAssistant adapter (M2)
└── tests/                  # Test suite (215 unit & integration tests)
```

---

## Architecture

The project adheres to Clean Architecture and strict Separation of Concerns. Core interfaces are decoupled from specific vendors through Python protocols (`typing.Protocol`), and all external tool execution passes through an explicit permission validation boundary before touching the operating system.

For full architectural diagrams, component interactions, and security models, refer to [Architecture Overview](docs/architecture.md).

---

## License

This project is licensed under the [MIT License](LICENSE).
