"""Centralized user-facing error translation for the desktop assistant.

Maps low-level exceptions from LLM, voice, memory, vision, tools, and planning
into concise, helpful user-facing notifications without exposing tracebacks or secrets.
"""

from __future__ import annotations

import asyncio
from typing import Any


def format_user_error(exc: BaseException | str | None) -> str:
    """Format any exception or error string into a user-friendly message."""
    if exc is None:
        return "An unexpected error occurred. Please try again."

    exc_type = type(exc).__name__ if isinstance(exc, BaseException) else ""
    exc_str = str(exc)

    # 1. Permission & Security Errors
    if "ConfirmationDeniedError" in exc_type or "permission denied" in exc_str.lower():
        return "The action was cancelled because permission was denied."
    if "SecretDetectedError" in exc_type or "secret detected" in exc_str.lower():
        return "Memory storage blocked: sensitive information or credentials cannot be saved."
    if "blocked by security policy" in exc_str.lower() or "Prohibited" in exc_str:
        return "This action is blocked by application safety policy."

    # 2. LLM & Connectivity Errors
    if "AuthenticationError" in exc_type or "API key" in exc_str:
        return "Authentication failed. Please verify your API key in Settings."
    if "RateLimitError" in exc_type or "rate limit" in exc_str.lower():
        return "The AI service is experiencing high traffic. Please wait a moment."
    if "Timeout" in exc_type or isinstance(exc, asyncio.TimeoutError):
        return "The request timed out. Please check your network connection."
    if "LLMProviderUnavailableError" in exc_type or "LLM" in exc_type:
        return "I couldn't reach the AI provider. Please verify your internet connection."

    # 3. Audio & Voice Errors
    if "AudioDeviceError" in exc_type or "audio device" in exc_str.lower():
        return "I couldn't access your microphone or speaker. Please check your audio settings."
    if "EmptyAudioError" in exc_type:
        return "I didn't hear anything. Please try speaking again."
    if "STTError" in exc_type or "speech-to-text" in exc_str.lower():
        return "I couldn't transcribe the speech. Please try again."
    if "TTSError" in exc_type or "text-to-speech" in exc_str.lower():
        return "Voice output is currently unavailable."
    if "WakeWordError" in exc_type:
        return "Wake-word engine encountered an issue."

    # 4. Vision Errors
    if "ScreenCaptureError" in exc_type:
        return "I couldn't capture your screen display."
    if "VisionError" in exc_type or "vision" in exc_str.lower():
        return "Screen analysis is currently unavailable."

    # 5. Planning Errors
    if "DependencyCycleError" in exc_type or "circular" in exc_str.lower():
        return "The planned task contained a circular dependency and could not be run."
    if "LoopProtectionError" in exc_type:
        return "The task exceeded safe execution limits and was stopped."
    if "PlanCancelledError" in exc_type:
        return "The multi-step plan was cancelled."
    if "PlanTimeoutError" in exc_type:
        return "The multi-step plan took too long and was stopped."
    if "PlanningError" in exc_type:
        return "I couldn't complete the planned multi-step task."

    # 6. Memory Errors
    if "MemoryNotFoundError" in exc_type:
        return "Requested memory was not found."
    if "MemoryError" in exc_type:
        return "Memory storage service encountered an error."

    # 7. Generic Fallback
    return f"I encountered an issue: {exc_str or 'Unknown error'}"
