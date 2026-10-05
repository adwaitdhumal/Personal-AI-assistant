# Personal AI Desktop Assistant

A production-quality, milestone-driven AI desktop assistant for Windows. Designed with clean architecture, provider abstraction, and security-first principles.

---

## Current Status

**M1 — Basic AI Assistant: Complete (✅)**

The core project scaffolding, layered configuration, structured logging, decoupled conversation context, first concrete provider (`OpenAIProvider` wrapping `AsyncOpenAI`), and `AgentOrchestrator` are fully implemented and verified with an automated 91-test suite.

---

## Planned Features

- **Natural-Language Conversation**: Multi-turn dialogue with streaming token delivery and provider flexibility (✅ M1).
- **Voice I/O**: High-accuracy Speech-to-Text (STT) and low-latency Text-to-Speech (TTS) integration.
- **Tool Calling**: Extensible function-calling framework allowing the assistant to inspect and interact with system tools.
- **PC Automation**: Native Windows automation for desktop apps, window management, and file system tasks.
- **RAG Over Personal Documents**: Local vector search and semantic retrieval across personal notes and documents.
- **Screen Understanding**: Multimodal desktop screen capture and visual reasoning.
- **Persistent Memory**: Short-term conversational context and long-term memory across sessions.
- **Desktop GUI**: Clean, responsive desktop user interface with system tray integration and status indicators.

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
   Edit `.env` to configure your LLM provider and API key:
   ```env
   LLM_PROVIDER=openai
   LLM_MODEL=gpt-4o-mini
   LLM_API_KEY=sk-...
   ```

6. **Run test suite**:
   ```powershell
   pytest
   ```

7. **Launch the interactive text assistant**:
   ```powershell
   python scripts/run_assistant.py
   ```

---

## Project Structure

```text
Personal AI assistant/
├── .env.example            # Sample configuration with documented variables
├── .gitignore              # Git ignore rules for Python, virtual environments, and secrets
├── pyproject.toml          # PEP 621 packaging metadata, dependencies, and test tool configuration
├── README.md               # Repository overview and quick start guide
├── docs/                   # Milestone and architectural documentation
│   ├── architecture.md     # Clean architecture overview and system design
│   ├── decisions.md        # Architecture Decision Records (ADRs)
│   ├── project_status.md   # Milestone tracker and deliverables checklist
│   └── testing.md          # Test hierarchy, test conventions, and execution guides
├── scripts/                # Development and manual validation scripts
│   └── run_assistant.py    # Interactive terminal assistant REPL (M1)
├── src/                    # Application source code (src/ layout)
│   ├── __init__.py
│   ├── agent/              # Application and conversation orchestration
│   │   ├── __init__.py
│   │   ├── context/        # ConversationContext & history management
│   │   │   ├── __init__.py
│   │   │   └── conversation.py
│   │   └── orchestrator/   # AgentOrchestrator application service
│   │       ├── __init__.py
│   │       └── orchestrator.py
│   ├── config/             # Configuration and logging subsystem
│   │   ├── __init__.py
│   │   ├── logging.py      # Structlog-based structured logger setup
│   │   └── settings.py     # Pydantic-settings typed configuration management
│   └── llm/                # LLM abstractions and integrations
│       ├── __init__.py
│       ├── interfaces/     # Protocols, domain exceptions, and data models
│       │   ├── __init__.py
│       │   ├── exceptions.py # LLMError, LLMAuthenticationError, LLMTimeoutError...
│       │   ├── models.py   # Message, LLMResponse, and token models
│       │   └── provider.py # LLMProvider Protocol definition
│       └── providers/      # Concrete provider implementations
│           ├── __init__.py
│           ├── factory.py  # create_llm_provider factory
│           └── openai_provider.py # OpenAIProvider (AsyncOpenAI client)
└── tests/                  # Test suite
    ├── __init__.py
    ├── conftest.py         # Pytest fixtures and settings cache resets
    ├── integration/        # Pipeline integration tests
    │   ├── __init__.py
    │   └── test_assistant_e2e.py
    └── unit/               # Fast, isolated unit tests (90 tests)
        ├── __init__.py
        ├── test_config.py
        ├── test_conversation_context.py
        ├── test_llm_exceptions.py
        ├── test_llm_interfaces.py
        ├── test_logging.py
        ├── test_openai_provider.py
        ├── test_orchestrator.py
        └── test_provider_factory.py
```

---

## Architecture

The project adheres to Clean Architecture and strict Separation of Concerns. Core interfaces are decoupled from specific vendors through Python protocols (`typing.Protocol`), and all external tool execution passes through an explicit permission validation boundary before touching the operating system.

For full architectural diagrams, component interactions, and security models, refer to [Architecture Overview](docs/architecture.md).

---

## License

This project is licensed under the [MIT License](LICENSE).
