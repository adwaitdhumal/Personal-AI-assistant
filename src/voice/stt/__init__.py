"""Speech-to-Text providers."""

from src.voice.stt.factory import create_stt_provider
from src.voice.stt.whisper_provider import OpenAIWhisperSTTProvider

__all__ = ["OpenAIWhisperSTTProvider", "create_stt_provider"]
