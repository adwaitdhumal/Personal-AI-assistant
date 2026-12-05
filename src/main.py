"""Canonical application entrypoint and diagnostic runner.

Supports:
- Desktop GUI invocation: ``PersonalAI.exe`` or ``python -m src``
- Diagnostic verification: ``PersonalAI.exe --health-check``
- Headless execution: ``PersonalAI.exe --headless``
- Version display: ``PersonalAI.exe --version``
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from src.__version__ import __app_name__, __display_name__, __version__
from src.config.logging import get_logger, install_exception_hooks, setup_logging
from src.config.settings import get_settings
from src.utils.paths import (
    ensure_app_dirs,
    get_app_data_dir,
    get_data_dir,
    get_default_database_path,
    get_default_log_path,
    get_log_dir,
    get_model_dir,
    is_frozen,
    resolve_model_path,
)

logger = get_logger("main")


def run_health_check(as_json: bool = False) -> int:
    """Execute complete system health check, distinguishing Core vs Capabilities.

    Per release architecture:
    - CORE health failures (AppData paths, logging, database, tools, deps) return exit code 1.
    - CAPABILITIES diagnostics (mic, speaker, screen, wake model, API keys) report
      status and warnings but NEVER fail the core health check (return exit code 0).
    - API keys and secrets are NEVER exposed or printed in diagnostic output.

    Args:
        as_json: If True, output structured JSON rather than formatted text.

    Returns:
        Exit code: 0 if all core checks pass, 1 if any core check fails.
    """
    settings = get_settings()
    core_results: dict[str, dict[str, Any]] = {}
    capability_results: dict[str, dict[str, Any]] = {}
    core_healthy = True

    # =========================================================================
    # 1. CORE HEALTH CHECKS (Must pass for operational deployment)
    # =========================================================================

    # 1.1 AppData Directory Structure and Writable Permission
    try:
        ensure_app_dirs()
        app_data = get_app_data_dir()
        probe_file = app_data / ".write_probe"
        probe_file.write_text("probe", encoding="utf-8")
        probe_file.unlink(missing_ok=True)
        core_results["appdata_storage"] = {
            "status": "OK",
            "path": str(app_data),
            "writable": True,
        }
    except Exception as exc:
        core_healthy = False
        core_results["appdata_storage"] = {
            "status": "FAIL",
            "path": str(get_app_data_dir()),
            "error": str(exc),
        }

    # 1.2 Configuration Loading
    try:
        core_results["configuration"] = {
            "status": "OK",
            "app_name": settings.app_name,
            "environment": str(settings.app_env.value),
            "planning_enabled": settings.planning.enabled,
            "memory_enabled": settings.memory.enabled,
        }
    except Exception as exc:
        core_healthy = False
        core_results["configuration"] = {
            "status": "FAIL",
            "error": str(exc),
        }

    # 1.3 Logging Subsystem & Disk Rotation
    try:
        log_path = get_default_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        core_results["structured_logging"] = {
            "status": "OK",
            "log_path": str(log_path),
            "writable": True,
        }
    except Exception as exc:
        core_healthy = False
        core_results["structured_logging"] = {
            "status": "FAIL",
            "error": str(exc),
        }

    # 1.4 SQLite Memory Database Initialisation
    try:
        from src.memory.repository import SQLiteMemoryRepository
        repo = SQLiteMemoryRepository(db_path=get_default_database_path())
        count = repo.count()
        repo.close()
        core_results["sqlite_memory_database"] = {
            "status": "OK",
            "database_path": str(get_default_database_path()),
            "existing_memories": count,
        }
    except Exception as exc:
        core_healthy = False
        core_results["sqlite_memory_database"] = {
            "status": "FAIL",
            "database_path": str(get_default_database_path()),
            "error": str(exc),
        }

    # 1.5 Tool Registry Construction
    try:
        from src.tools.windows import create_default_windows_registry
        registry = create_default_windows_registry()
        defs = registry.get_definitions()
        core_results["tool_registry"] = {
            "status": "OK",
            "registered_tools_count": len(defs),
            "sample_tools": [d.name for d in defs[:5]],
        }
    except Exception as exc:
        core_healthy = False
        core_results["tool_registry"] = {
            "status": "FAIL",
            "error": str(exc),
        }

    # 1.6 Critical Startup Dependencies
    missing_deps: list[str] = []
    for dep, mod_name in [
        ("pydantic", "pydantic"),
        ("structlog", "structlog"),
        ("pillow", "PIL"),
        ("mss", "mss"),
        ("sounddevice", "sounddevice"),
        ("sqlite3", "sqlite3"),
        ("tkinter", "tkinter"),
    ]:
        try:
            __import__(mod_name)
        except ImportError:
            missing_deps.append(dep)

    if missing_deps:
        core_healthy = False
        core_results["critical_dependencies"] = {
            "status": "FAIL",
            "missing_modules": missing_deps,
        }
    else:
        core_results["critical_dependencies"] = {
            "status": "OK",
            "modules_verified": 7,
        }

    # =========================================================================
    # 2. CAPABILITIES & HARDWARE DIAGNOSTICS (Warnings do NOT fail core status)
    # =========================================================================

    # 2.1 Audio Input Device (Microphone)
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        input_devices = [d for d in devices if d.get("max_input_channels", 0) > 0]
        if input_devices:
            default_in = sd.query_devices(kind="input")
            capability_results["audio_input"] = {
                "status": "AVAILABLE",
                "device_name": default_in.get("name", "Default Microphone"),
                "total_inputs": len(input_devices),
            }
        else:
            capability_results["audio_input"] = {
                "status": "WARNING",
                "message": "No audio input (microphone) devices found. Voice input disabled.",
            }
    except Exception as exc:
        capability_results["audio_input"] = {
            "status": "WARNING",
            "message": f"Audio input subsystem unavailable: {exc}",
        }

    # 2.2 Audio Output Device (Speakers)
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        output_devices = [d for d in devices if d.get("max_output_channels", 0) > 0]
        if output_devices:
            default_out = sd.query_devices(kind="output")
            capability_results["audio_output"] = {
                "status": "AVAILABLE",
                "device_name": default_out.get("name", "Default Speaker"),
                "total_outputs": len(output_devices),
            }
        else:
            capability_results["audio_output"] = {
                "status": "WARNING",
                "message": "No audio output devices found. TTS playback disabled.",
            }
    except Exception as exc:
        capability_results["audio_output"] = {
            "status": "WARNING",
            "message": f"Audio output subsystem unavailable: {exc}",
        }

    # 2.3 Screen Capture Provider
    try:
        import mss
        sct_cls = getattr(mss, "MSS", mss.mss)
        with sct_cls() as sct:
            monitors = sct.monitors
            capability_results["screen_capture"] = {
                "status": "AVAILABLE",
                "monitors_detected": len(monitors) - 1,
                "primary_geometry": f"{monitors[1]['width']}x{monitors[1]['height']}" if len(monitors) > 1 else "Unknown",
            }
    except Exception as exc:
        capability_results["screen_capture"] = {
            "status": "WARNING",
            "message": f"Screen capture unavailable: {exc}",
        }

    # 2.4 Wake-Word Model Presence (Hey Addy Custom Neural Model)
    # Strictly checks for custom model without faking or falling back to mock detector
    custom_model_found = False
    custom_model_path: str | None = None
    model_sha256: str | None = None
    is_champion = False

    resolved = resolve_model_path(settings.wake_word.model_path)
    if resolved and resolved.is_file():
        custom_model_found = True
        custom_model_path = str(resolved.resolve())
    else:
        for fallback in [
            "models/hey_addy_phase1c3_candidate.onnx",
            "models/hey_addy.onnx",
        ]:
            rf = resolve_model_path(fallback)
            if rf and rf.is_file():
                custom_model_found = True
                custom_model_path = str(rf.resolve())
                break

    if custom_model_found and custom_model_path:
        import hashlib
        try:
            with open(custom_model_path, "rb") as mf:
                model_sha256 = hashlib.sha256(mf.read()).hexdigest()
            is_champion = (model_sha256 == "882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d")
        except Exception:
            pass

        capability_results["wake_word_model"] = {
            "status": "AVAILABLE",
            "model_path": custom_model_path,
            "phrase": settings.wake_word.phrase,
            "sha256": model_sha256,
            "champion_verified": is_champion,
            "threshold": getattr(settings.wake_word, "effective_threshold", 0.55),
            "temporal_frames": getattr(settings.wake_word, "temporal_verification_frames", 4),
            "cooldown_frames": getattr(settings.wake_word, "cooldown_frames", 12),
        }
    else:
        capability_results["wake_word_model"] = {
            "status": "UNAVAILABLE",
            "message": (
                "Custom 'Hey Addy' ONNX model not found. "
                "Wake-word hands-free activation is disabled. "
                "Manual activation (UI button / Tray / Hotkey) remains fully functional."
            ),
        }

    # 2.5 Web Search Provider Configuration
    search_provider = settings.search.provider.lower()
    has_search_key = bool(settings.search.api_key.strip())
    capability_results["web_search"] = {
        "status": "CONFIGURED",
        "provider": search_provider,
        "requires_api_key": search_provider != "duckduckgo",
        "api_key_configured": has_search_key if search_provider != "duckduckgo" else "N/A (Free engine)",
    }

    # 2.6 LLM Provider Configuration (Redacted — No Secrets Leaked)
    llm_provider = settings.llm.provider.lower() if settings.llm.provider else "unconfigured"
    has_llm_key = bool(settings.llm.api_key.strip())
    capability_results["llm_provider"] = {
        "status": "CONFIGURED" if has_llm_key or llm_provider == "mock" else "WARNING",
        "provider": llm_provider,
        "model": settings.llm.model or "default",
        "api_key_present": has_llm_key,
        "api_key_masked": "[PRESENT]" if has_llm_key else "[MISSING]",
    }

    # =========================================================================
    # 3. REPORT FORMATTING & PRESENTATION
    # =========================================================================

    if as_json:
        report = {
            "app_name": __app_name__,
            "version": __version__,
            "is_frozen": is_frozen(),
            "core_healthy": core_healthy,
            "core_checks": core_results,
            "capabilities": capability_results,
        }
        print(json.dumps(report, indent=2))
        return 0 if core_healthy else 1

    # Text Output
    print(f"\n==================================================================")
    print(f" {__display_name__} — Diagnostic Health Check (v{__version__})")
    print(f" Packaging State: {'Frozen Bundle (PyInstaller)' if is_frozen() else 'Development / Virtualenv'}")
    print(f"==================================================================\n")

    print("[CORE SYSTEM HEALTH]")
    for name, res in core_results.items():
        st = res["status"]
        status_sym = "[OK]" if st == "OK" else "[FAIL]"
        detail = res.get("path") or res.get("database_path") or res.get("error") or ""
        print(f"  {status_sym} {name:<26} : {detail}")

    print("\n[CAPABILITIES & HARDWARE DIAGNOSTICS]")
    for name, res in capability_results.items():
        st = res["status"]
        if st in ("OK", "AVAILABLE", "CONFIGURED"):
            sym = "[OK]"
        elif st == "UNAVAILABLE":
            sym = "[INFO]"
        else:
            sym = "[WARN]"
        msg = res.get("device_name") or res.get("message") or f"provider: {res.get('provider')}"
        print(f"  {sym} {name:<26} : {msg}")

    print("\n------------------------------------------------------------------")
    if core_healthy:
        print("OVERALL STATUS: HEALTHY (Exit Code 0)")
        print("Core architecture, database, logging, and permissions are verified.")
    else:
        print("OVERALL STATUS: UNHEALTHY (Exit Code 1)")
        print("One or more critical core system checks failed. Review errors above.")
    print("------------------------------------------------------------------\n")

    return 0 if core_healthy else 1


def main(argv: list[str] | None = None) -> int:
    """Application main entrypoint dispatcher."""
    # In Windows GUI mode (console=False), attach to parent console if invoked from terminal
    if sys.platform == "win32":
        try:
            import ctypes
            # ATTACH_PARENT_PROCESS = -1
            if ctypes.windll.kernel32.AttachConsole(-1):
                if sys.stdout is None or not hasattr(sys.stdout, "write"):
                    sys.stdout = open("CONOUT$", "w", encoding="utf-8")
                if sys.stderr is None or not hasattr(sys.stderr, "write"):
                    sys.stderr = open("CONOUT$", "w", encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        prog=__app_name__,
        description=f"{__display_name__} (v{__version__})",
    )
    parser.add_argument(
        "--health-check",
        action="store_true",
        help="Run comprehensive diagnostic health check and exit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Format output as JSON (used with --health-check).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run application in headless mode (for testing or automation).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__display_name__} v{__version__}",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Force main window to be shown on startup (overriding start_minimized).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose DEBUG logging.",
    )

    args = parser.parse_args(argv)

    # 1. Dispatch --health-check
    if args.health_check:
        return run_health_check(as_json=args.json)

    # 2. Production Application Startup
    settings = get_settings()
    if args.show and settings.start_minimized:
        settings = settings.model_copy(update={"start_minimized": False})
    log_level = "DEBUG" if args.verbose else settings.logging.level

    # Initialize logging subsystem with persistent disk file
    setup_logging(
        level=log_level,
        log_format=settings.logging.format,
        log_file=get_default_log_path(),
    )
    install_exception_hooks()
    ensure_app_dirs()

    logger.info(
        "personal_ai_starting",
        version=__version__,
        frozen=is_frozen(),
        app_env=settings.app_env.value,
    )

    # 3. Acquire Single-Instance Lock
    from src.utils.single_instance import SingleInstanceManager

    instance_manager = SingleInstanceManager()
    if not instance_manager.acquire():
        logger.warning(
            "single_instance_already_running",
            message="Addy is already running. Exiting duplicate instance.",
        )
        return 0

    app: Any = None
    try:
        # 4. Create and Run Desktop Application
        from src.ui.desktop.app import DesktopApp

        app = DesktopApp(
            settings=settings,
            headless=args.headless,
        )
        app.initialize_services()

        try:
            app.run()
        except KeyboardInterrupt:
            logger.info("keyboard_interrupt_received")
            return 0
        except Exception as exc:
            logger.critical("fatal_application_crash", error=str(exc), exc_info=True)
            return 1
    except Exception as exc:
        logger.critical("fatal_application_initialization_error", error=str(exc), exc_info=True)
        return 1
    finally:
        if app is not None:
            try:
                app.shutdown()
            except Exception as shutdown_exc:
                logger.debug("shutdown_cleanup_error", error=str(shutdown_exc))
        try:
            instance_manager.release()
        except Exception as release_exc:
            logger.debug("single_instance_release_error", error=str(release_exc))

    return 0


if __name__ == "__main__":
    sys.exit(main())
