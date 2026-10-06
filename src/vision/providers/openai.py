"""OpenAI Vision Provider implementation (M7).

Implements the VisionProvider protocol using the official AsyncOpenAI client.
Supports GPT-4o, GPT-4o-mini, and compatible multimodal vision endpoints.
Translates vendor-specific exceptions into domain VisionError exceptions.
Never leaks image pixels or API credentials in log events.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import openai
from openai import AsyncOpenAI

from src.config.logging import get_logger
from src.vision.exceptions import (
    VisionAnalysisError,
    VisionProviderConfigurationError,
    VisionProviderError,
    VisionProviderRateLimitError,
    VisionProviderTimeoutError,
)
from src.vision.models import Screenshot, VisionResponse

logger = get_logger("vision.providers.openai")

_SYSTEM_PROMPT = """You are an expert desktop computer vision assistant for the Personal AI Assistant Addy.
Your role is to inspect the user's computer screen and provide clear, precise, and actionable answers to their question or instruction.

Analyze the provided screenshot carefully:
1. Directly answer the user's specific prompt (e.g. explain an error dialog, identify open applications, read text, or locate buttons).
2. Extract any key relevant text displayed on the screen.
3. Identify notable active application windows or UI elements.

Return your analysis as a valid JSON object with the following schema:
{
  "answer": "Direct, helpful natural language answer to the user's prompt.",
  "detected_text": ["Key line or message from the screen 1", "Key message 2"],
  "objects": ["Relevant UI element or window 1", "Relevant UI element 2"],
  "applications": ["App 1", "App 2"],
  "confidence": 0.95
}
"""


class OpenAIVisionProvider:
    """Multimodal vision provider powered by OpenAI's GPT-4o family."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "gpt-4o",
        base_url: str | None = None,
        timeout: float = 30.0,
        detail: str = "auto",
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._model = model or "gpt-4o"
        self._timeout = timeout
        self._base_url = base_url
        self._detail = detail if detail in ("low", "high", "auto") else "auto"

        if client is not None:
            self._client = client
        else:
            if not api_key or not api_key.strip():
                raise VisionProviderConfigurationError(
                    "OpenAI API key is required but was not provided.",
                    provider=self.provider_name,
                )
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
            )

    @property
    def provider_name(self) -> str:
        return "openai"

    async def analyze(
        self,
        screenshot: Screenshot,
        prompt: str,
        **kwargs: Any,
    ) -> VisionResponse:
        """Send screenshot and prompt to OpenAI Vision API and return structured response."""
        detail = kwargs.get("detail", self._detail)
        max_tokens = kwargs.get("max_tokens", 1024)

        logger.info(
            "vision_analysis_started",
            provider=self.provider_name,
            model=self._model,
            prompt_length=len(prompt),
            image_width=screenshot.width,
            image_height=screenshot.height,
        )

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": screenshot.to_data_url(),
                            "detail": detail,
                        },
                    },
                ],
            },
        ]

        try:
            call = self._client.chat.completions.create(
                model=self._model,
                messages=messages,  # type: ignore[arg-type]
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
            )
            raw_response = await asyncio.wait_for(call, timeout=self._timeout)

        except asyncio.TimeoutError as exc:
            logger.error("vision_analysis_timeout", provider=self.provider_name, timeout=self._timeout)
            raise VisionProviderTimeoutError(
                f"Vision request to {self.provider_name} timed out after {self._timeout}s.",
                provider=self.provider_name,
            ) from exc

        except openai.AuthenticationError as exc:
            logger.error("vision_analysis_auth_failed", provider=self.provider_name)
            raise VisionProviderConfigurationError(
                f"OpenAI authentication failed: {exc}",
                provider=self.provider_name,
                status_code=401,
            ) from exc

        except openai.RateLimitError as exc:
            logger.error("vision_analysis_rate_limited", provider=self.provider_name)
            raise VisionProviderRateLimitError(
                f"OpenAI rate limit exceeded: {exc}",
                provider=self.provider_name,
                status_code=429,
            ) from exc

        except openai.APIConnectionError as exc:
            logger.error("vision_analysis_connection_error", provider=self.provider_name)
            raise VisionProviderError(
                f"Failed to connect to OpenAI API: {exc}",
                provider=self.provider_name,
            ) from exc

        except openai.APIError as exc:
            logger.error("vision_analysis_api_error", provider=self.provider_name, status_code=getattr(exc, "status_code", None))
            raise VisionProviderError(
                f"OpenAI API error: {exc}",
                provider=self.provider_name,
                status_code=getattr(exc, "status_code", None),
            ) from exc

        except Exception as exc:
            logger.error("vision_analysis_unexpected_error", provider=self.provider_name, error=str(exc))
            raise VisionProviderError(
                f"Unexpected error during vision analysis: {exc}",
                provider=self.provider_name,
            ) from exc

        # Parse structured output from response choice
        try:
            choice = raw_response.choices[0]
            raw_content = choice.message.content or "{}"
            parsed = json.loads(raw_content)

            answer = parsed.get("answer") or raw_content
            detected_text = parsed.get("detected_text") or []
            objects = parsed.get("objects") or []
            applications = parsed.get("applications") or []
            confidence = float(parsed.get("confidence", 0.95))

            response = VisionResponse(
                answer=answer,
                detected_text=detected_text if isinstance(detected_text, list) else [str(detected_text)],
                objects=objects if isinstance(objects, list) else [str(objects)],
                applications=applications if isinstance(applications, list) else [str(applications)],
                confidence=min(1.0, max(0.0, confidence)),
                metadata={
                    "provider": self.provider_name,
                    "model": self._model,
                    "prompt_tokens": getattr(raw_response.usage, "prompt_tokens", None),
                    "completion_tokens": getattr(raw_response.usage, "completion_tokens", None),
                },
            )
            logger.info(
                "vision_analysis_completed",
                provider=self.provider_name,
                model=self._model,
                detected_apps=len(response.applications),
                detected_text_lines=len(response.detected_text),
            )
            return response

        except (json.JSONDecodeError, KeyError, IndexError) as exc:
            logger.warning("vision_analysis_json_parse_fallback", error=str(exc))
            # Fallback gracefully with raw text answer
            raw_fallback = raw_response.choices[0].message.content or "No response returned by vision model."
            return VisionResponse(
                answer=raw_fallback,
                detected_text=[],
                objects=[],
                applications=[],
                confidence=0.8,
                metadata={"provider": self.provider_name, "model": self._model, "fallback": True},
            )

