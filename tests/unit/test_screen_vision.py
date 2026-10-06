"""Unit tests for Screen Vision and Understanding (M7).

Covers:
- Domain models (Screenshot, VisionRequest, VisionResponse)
- Protocols and protocol conformity
- Screen capture providers (MssScreenCaptureProvider, MockScreenCaptureProvider)
- Vision providers (MockVisionProvider, OpenAIVisionProvider, create_vision_provider)
- ScreenVisionService (coordination, validation, error mapping)
- ScreenVisionTool (tool interface, schema, execution, error handling)
- Permission policy integration (CONFIRMATION_REQUIRED, shell pattern skipping)
- Tool registry integration (create_default_windows_registry)
- Privacy & security guarantees (no pixel logging, in-memory only)
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from src.config.settings import AppSettings, VisionSettings
from src.tools.interfaces.models import ToolResult
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.screen_vision import ScreenVisionTool
from src.tools.windows import create_default_windows_registry
from src.vision.capture import (
    MockScreenCaptureProvider,
    MssScreenCaptureProvider,
)
from src.vision.exceptions import (
    InvalidMonitorError,
    ScreenCaptureError,
    VisionAnalysisError,
    VisionError,
    VisionProviderConfigurationError,
    VisionProviderError,
    VisionProviderRateLimitError,
    VisionProviderTimeoutError,
)
from src.vision.models import Screenshot, VisionRequest, VisionResponse
from src.vision.protocols import ScreenCaptureProvider, VisionProvider
from src.vision.providers.factory import create_vision_provider
from src.vision.providers.mock import MockVisionProvider
from src.vision.providers.openai import OpenAIVisionProvider
from src.vision.service import ScreenVisionService


def _create_sample_png(width: int = 100, height: int = 80, color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    """Helper creating raw PNG bytes in memory."""
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# =============================================================================
# 1. Domain Models & Privacy Guarantees
# =============================================================================


class TestVisionModels:
    """Tests for vision data models."""

    def test_screenshot_properties_and_helpers(self) -> None:
        png_bytes = _create_sample_png(200, 150)
        shot = Screenshot(
            image_bytes=png_bytes,
            width=200,
            height=150,
            monitor=1,
            format="PNG",
        )

        assert shot.width == 200
        assert shot.height == 150
        assert shot.monitor == 1
        assert shot.format == "PNG"
        assert shot.size_bytes == len(png_bytes)

        # Base64 and data URL
        b64 = shot.to_base64()
        assert isinstance(b64, str)
        assert len(b64) > 0

        data_url = shot.to_data_url()
        assert data_url.startswith("data:image/png;base64,")

        # PIL image conversion
        pil_img = shot.to_pil_image()
        assert pil_img.size == (200, 150)

    def test_screenshot_privacy_logging_suppression(self) -> None:
        """Verify that __repr__ and __str__ do NOT leak raw image bytes into logs."""
        png_bytes = _create_sample_png(64, 64)
        shot = Screenshot(image_bytes=png_bytes, width=64, height=64)

        rep = repr(shot)
        assert "image_bytes" not in rep
        assert str(png_bytes) not in rep
        assert "Screenshot(width=64, height=64" in rep

        st = str(shot)
        assert str(png_bytes) not in st

    def test_vision_request_validation(self) -> None:
        req = VisionRequest(instruction="Explain error", monitor=2, detail="high")
        assert req.instruction == "Explain error"
        assert req.monitor == 2
        assert req.detail == "high"

        # Instruction cannot be empty
        with pytest.raises(Exception):
            VisionRequest(instruction="")

        # Detail must be auto, low, or high
        with pytest.raises(Exception):
            VisionRequest(instruction="Valid", detail="ultra")

    def test_vision_response_helpers(self) -> None:
        resp = VisionResponse(
            answer="The modal shows error code 404.",
            detected_text=["Error 404: Not Found"],
            objects=["Error dialog", "Close button"],
            applications=["Browser"],
            confidence=0.97,
            metadata={"latency_ms": 350},
        )
        assert "error code 404" in resp.answer.lower()
        assert resp.confidence == 0.97
        summary = resp.summary_text()
        assert "Browser" in summary
        assert "404" in summary


# =============================================================================
# 2. Protocol Conformity
# =============================================================================


class TestVisionProtocols:
    """Verify runtime-checkable protocol conformity."""

    def test_capture_providers_conform_to_protocol(self) -> None:
        mock_capture = MockScreenCaptureProvider()
        assert isinstance(mock_capture, ScreenCaptureProvider)

        real_capture = MssScreenCaptureProvider()
        assert isinstance(real_capture, ScreenCaptureProvider)

    def test_vision_providers_conform_to_protocol(self) -> None:
        mock_provider = MockVisionProvider()
        assert isinstance(mock_provider, VisionProvider)
        assert mock_provider.provider_name == "mock"

        openai_provider = OpenAIVisionProvider(api_key="fake-key")
        assert isinstance(openai_provider, VisionProvider)
        assert openai_provider.provider_name == "openai"


# =============================================================================
# 3. Capture Providers
# =============================================================================


class TestScreenCaptureProviders:
    """Tests for MockScreenCaptureProvider and MssScreenCaptureProvider."""

    @pytest.mark.asyncio
    async def test_mock_capture_success(self) -> None:
        provider = MockScreenCaptureProvider(width=800, height=600)
        shot = await provider.capture(monitor=1)

        assert shot.width == 800
        assert shot.height == 600
        assert shot.monitor == 1
        assert shot.size_bytes > 0
        assert provider.captured_count == 1
        assert provider.last_requested_monitor == 1

    @pytest.mark.asyncio
    async def test_mock_capture_invalid_monitor(self) -> None:
        provider = MockScreenCaptureProvider(monitors=[1])
        with pytest.raises(InvalidMonitorError) as exc_info:
            await provider.capture(monitor=5)
        assert "Monitor 5 is not valid" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_mock_capture_simulated_failure(self) -> None:
        provider = MockScreenCaptureProvider(should_fail=True)
        with pytest.raises(ScreenCaptureError) as exc_info:
            await provider.capture()
        assert "Mock display capture failed" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_mss_capture_resizing(self) -> None:
        """Verify image thumbnail downsampling if dimensions exceed bounds."""
        provider = MssScreenCaptureProvider(max_width=500, max_height=400)

        # Mock mss to return a 1000x800 image
        mock_shot = MagicMock()
        mock_shot.size = (1000, 800)
        # raw BGRA bytes for 1000x800
        mock_shot.bgra = b"\x00\x00\x00\x00" * (1000 * 800)

        with patch("mss.mss") as mock_mss_cls:
            mock_sct = MagicMock()
            mock_sct.monitors = [{}, {"left": 0, "top": 0, "width": 1000, "height": 800}]
            mock_sct.grab.return_value = mock_shot
            mock_mss_cls.return_value.__enter__.return_value = mock_sct

            screenshot = await provider.capture(monitor=1)

            assert screenshot.width <= 500
            assert screenshot.height <= 400
            assert screenshot.size_bytes > 0

    @pytest.mark.asyncio
    async def test_mss_capture_failure_fallback_and_error(self) -> None:
        """Verify clean error when both mss and PIL ImageGrab fail."""
        provider = MssScreenCaptureProvider()

        with patch("mss.mss", side_effect=Exception("Driver unavailable")):
            with patch("PIL.ImageGrab.grab", side_effect=Exception("Display locked")):
                with pytest.raises(ScreenCaptureError) as exc_info:
                    await provider.capture(monitor=1)
                assert "Screen capture failed" in str(exc_info.value)


# =============================================================================
# 4. Vision Providers (Mock, OpenAI, Factory)
# =============================================================================


class TestVisionProviders:
    """Tests for vision understanding providers."""

    @pytest.fixture
    def sample_screenshot(self) -> Screenshot:
        return Screenshot(
            image_bytes=_create_sample_png(400, 300),
            width=400,
            height=300,
        )

    @pytest.mark.asyncio
    async def test_mock_vision_provider_error_prompt(self, sample_screenshot: Screenshot) -> None:
        provider = MockVisionProvider()
        resp = await provider.analyze(sample_screenshot, prompt="What error is showing on screen?")

        assert "error" in resp.answer.lower()
        assert len(resp.detected_text) > 0
        assert len(resp.applications) > 0
        assert resp.confidence > 0.9

    @pytest.mark.asyncio
    async def test_mock_vision_provider_app_prompt(self, sample_screenshot: Screenshot) -> None:
        provider = MockVisionProvider()
        resp = await provider.analyze(sample_screenshot, prompt="What application am I looking at?")

        assert "code" in resp.answer.lower() or "chrome" in resp.answer.lower()
        assert len(resp.applications) >= 1

    @pytest.mark.asyncio
    async def test_mock_vision_provider_timeout_simulation(self, sample_screenshot: Screenshot) -> None:
        provider = MockVisionProvider(should_timeout=True)
        with pytest.raises(VisionProviderTimeoutError) as exc_info:
            await provider.analyze(sample_screenshot, prompt="Inspect screen")
        assert "timed out" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_mock_vision_provider_failure_simulation(self, sample_screenshot: Screenshot) -> None:
        provider = MockVisionProvider(should_fail=True)
        with pytest.raises(VisionProviderError) as exc_info:
            await provider.analyze(sample_screenshot, prompt="Inspect screen")
        assert "simulated failure" in str(exc_info.value)

    def test_openai_provider_missing_key_raises_config_error(self) -> None:
        with pytest.raises(VisionProviderConfigurationError) as exc_info:
            OpenAIVisionProvider(api_key="")
        assert "API key is required" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_openai_provider_successful_analysis(self, sample_screenshot: Screenshot) -> None:
        mock_client = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = (
            '{"answer": "A Python syntax error is displayed.", '
            '"detected_text": ["SyntaxError: invalid syntax"], '
            '"objects": ["Terminal prompt"], '
            '"applications": ["PowerShell"], '
            '"confidence": 0.99}'
        )
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_response.usage.prompt_tokens = 250
        mock_response.usage.completion_tokens = 45

        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        provider = OpenAIVisionProvider(api_key="sk-test", client=mock_client)
        resp = await provider.analyze(sample_screenshot, prompt="Explain the error on screen")

        assert resp.answer == "A Python syntax error is displayed."
        assert resp.detected_text == ["SyntaxError: invalid syntax"]
        assert resp.applications == ["PowerShell"]
        assert resp.confidence == 0.99
        assert resp.metadata["provider"] == "openai"

    @pytest.mark.asyncio
    async def test_openai_provider_json_fallback(self, sample_screenshot: Screenshot) -> None:
        """Verify fallback to raw text answer when model output is not valid JSON."""
        mock_client = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = "I see a blue desktop background with no active windows."
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]

        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        provider = OpenAIVisionProvider(api_key="sk-test", client=mock_client)
        resp = await provider.analyze(sample_screenshot, prompt="What is on screen?")

        assert "blue desktop background" in resp.answer
        assert resp.metadata.get("fallback") is True

    def test_factory_creates_providers(self) -> None:
        mock_p = create_vision_provider(VisionSettings(provider="mock"))
        assert isinstance(mock_p, MockVisionProvider)

        openai_p = create_vision_provider(VisionSettings(provider="openai", api_key="sk-test-key"))
        assert isinstance(openai_p, OpenAIVisionProvider)

        with pytest.raises(VisionProviderConfigurationError):
            create_vision_provider(VisionSettings(provider="unsupported-engine"))


# =============================================================================
# 5. ScreenVisionService
# =============================================================================


class TestScreenVisionService:
    """Tests for ScreenVisionService coordination and validation."""

    @pytest.mark.asyncio
    async def test_inspect_screen_success(self) -> None:
        mock_capture = MockScreenCaptureProvider(width=640, height=480)
        mock_vision = MockVisionProvider()
        service = ScreenVisionService(capture_provider=mock_capture, vision_provider=mock_vision)

        resp = await service.inspect_screen("What app is open?", monitor=1)
        assert resp.confidence > 0.0
        assert mock_capture.captured_count == 1
        assert mock_vision.call_count == 1

    @pytest.mark.asyncio
    async def test_inspect_screen_empty_instruction_raises_value_error(self) -> None:
        service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(),
            vision_provider=MockVisionProvider(),
        )
        with pytest.raises(ValueError) as exc_info:
            await service.inspect_screen("   ")
        assert "cannot be empty" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_inspect_screen_capture_failure_propagation(self) -> None:
        service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(should_fail=True),
            vision_provider=MockVisionProvider(),
        )
        with pytest.raises(ScreenCaptureError):
            await service.inspect_screen("Explain screen")

    @pytest.mark.asyncio
    async def test_inspect_screen_vision_failure_propagation(self) -> None:
        service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(),
            vision_provider=MockVisionProvider(should_fail=True),
        )
        with pytest.raises(VisionProviderError):
            await service.inspect_screen("Explain screen")


# =============================================================================
# 6. ScreenVisionTool
# =============================================================================


class TestScreenVisionTool:
    """Tests for ScreenVisionTool execution, validation, and error reporting."""

    @pytest.mark.asyncio
    async def test_tool_properties_and_schema(self) -> None:
        tool = ScreenVisionTool()
        assert tool.name == "screen_vision"
        assert "screen" in tool.description.lower()
        assert tool.permission_tier == "confirmation_required"

        schema = tool.parameters_schema
        assert schema["type"] == "object"
        assert "instruction" in schema["properties"]
        assert "instruction" in schema["required"]
        assert "monitor" in schema["properties"]

    @pytest.mark.asyncio
    async def test_tool_execute_success(self) -> None:
        mock_service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(),
            vision_provider=MockVisionProvider(),
        )
        tool = ScreenVisionTool(service=mock_service)

        result = await tool.execute({"instruction": "What error is showing on screen?"})
        assert result.success is True
        assert result.tool_name == "screen_vision"
        assert isinstance(result.result_data, dict)
        assert "error" in result.result_data["answer"].lower()
        assert "detected_text" in result.result_data

    @pytest.mark.asyncio
    async def test_tool_execute_missing_instruction(self) -> None:
        tool = ScreenVisionTool(service=MagicMock())
        result = await tool.execute({})
        assert result.success is False
        assert "instruction" in result.error

    @pytest.mark.asyncio
    async def test_tool_execute_empty_instruction(self) -> None:
        tool = ScreenVisionTool(service=MagicMock())
        result = await tool.execute({"instruction": "   "})
        assert result.success is False
        assert "instruction" in result.error

    @pytest.mark.asyncio
    async def test_tool_execute_invalid_monitor(self) -> None:
        tool = ScreenVisionTool(service=MagicMock())
        result = await tool.execute({"instruction": "Look at screen", "monitor": -1})
        assert result.success is False
        assert "positive integer" in result.error

    @pytest.mark.asyncio
    async def test_tool_execute_capture_error(self) -> None:
        mock_service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(should_fail=True),
            vision_provider=MockVisionProvider(),
        )
        tool = ScreenVisionTool(service=mock_service)
        result = await tool.execute({"instruction": "Inspect screen"})
        assert result.success is False
        assert "Screen capture failed" in result.error

    @pytest.mark.asyncio
    async def test_tool_execute_timeout_error(self) -> None:
        mock_service = ScreenVisionService(
            capture_provider=MockScreenCaptureProvider(),
            vision_provider=MockVisionProvider(should_timeout=True),
        )
        tool = ScreenVisionTool(service=mock_service)
        result = await tool.execute({"instruction": "Inspect screen"})
        assert result.success is False
        assert "timed out" in result.error


# =============================================================================
# 7. Permission Policy & Tool Registry Integration
# =============================================================================


class TestScreenVisionPolicyAndRegistry:
    """Verify security boundaries and registry registration."""

    def test_permission_policy_tier_is_confirmation_required(self) -> None:
        policy = PermissionPolicy()
        tier = policy.get_tier("screen_vision")
        assert tier == PermissionTier.CONFIRMATION_REQUIRED

    def test_permission_policy_skips_shell_injection_on_code_questions(self) -> None:
        policy = PermissionPolicy()
        # Natural language question with $, &, <, >
        args = {"instruction": "What does while ($x < 10) & echo $x do in this code?"}
        is_safe, reason = policy.check_arguments_safety(args, tool_name="screen_vision")
        assert is_safe is True
        assert reason == ""

    def test_create_default_windows_registry_registers_screen_vision(self) -> None:
        registry = create_default_windows_registry()
        assert registry.has_tool("screen_vision")
        tool = registry.get_tool("screen_vision")
        assert isinstance(tool, ScreenVisionTool)
        assert tool.permission_tier == "confirmation_required"
