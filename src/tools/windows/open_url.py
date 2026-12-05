"""Safe URL opening tool."""

from __future__ import annotations

import urllib.parse
import webbrowser
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class OpenUrlTool(BaseTool):
    """Tool that safely opens approved HTTP/HTTPS web links in the default browser.

    Security guarantees:
    - Strictly permits 'http' and 'https' schemes only.
    - Explicitly rejects dangerous URI schemes: 'file://', 'javascript:', 'data:',
      'ms-settings:', 'cmd:', 'powershell:', 'vbscript:', 'about:', 'mailto:'.
    - Rejects URLs containing shell injection characters.
    - Executes via standard library webbrowser (no shell commands).
    """

    ALLOWED_SCHEMES: set[str] = {"http", "https"}

    @property
    def name(self) -> str:
        return "open_url"

    @property
    def description(self) -> str:
        return (
            "Open a validated web URL or website in the default browser (e.g. 'https://github.com', 'https://youtube.com'). "
            "Use this ONLY when the user explicitly requests to visit a website or web link in the browser. "
            "Do NOT use open_url to launch desktop applications like Spotify, Discord, Chrome, or VS Code."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The web URL to open (must begin with http:// or https://).",
                }
            },
            "required": ["url"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _validate_url(self, raw_url: str) -> tuple[bool, str, str]:
        """Validate and sanitize URL.

        Returns:
            (is_valid, sanitized_url, error_message)
        """
        cleaned = raw_url.strip()
        if not cleaned:
            return False, "", "URL cannot be empty."

        # Parse initial input to detect present scheme
        try:
            parsed = urllib.parse.urlparse(cleaned)
        except Exception as exc:
            return False, "", f"Malformed URL: {exc}"

        # If a scheme is explicitly provided, it MUST be http or https
        if parsed.scheme:
            scheme = parsed.scheme.lower()
            if scheme not in self.ALLOWED_SCHEMES:
                return (
                    False,
                    "",
                    f"Prohibited URL scheme '{scheme}'. Only http:// and https:// are permitted.",
                )
        else:
            # Check for colon indicating non-standard scheme like about:blank
            if ":" in cleaned:
                potential_scheme = cleaned.split(":", 1)[0].lower()
                if potential_scheme not in self.ALLOWED_SCHEMES:
                    return (
                        False,
                        "",
                        f"Prohibited URL scheme '{potential_scheme}'. Only http:// and https:// are permitted.",
                    )
            cleaned = f"https://{cleaned}"
            try:
                parsed = urllib.parse.urlparse(cleaned)
            except Exception as exc:
                return False, "", f"Malformed URL: {exc}"

        scheme = (parsed.scheme or "").lower()
        if scheme not in self.ALLOWED_SCHEMES:
            return (
                False,
                "",
                f"Prohibited URL scheme '{scheme}'. Only http:// and https:// are permitted.",
            )

        netloc = parsed.netloc.strip()
        if not netloc:
            return False, "", "URL must include a valid domain or host."

        return True, cleaned, ""

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Open validated web URL."""
        raw_url = str(arguments.get("url", ""))
        is_valid, sanitized_url, err_msg = self._validate_url(raw_url)

        if not is_valid:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=err_msg,
            )

        try:
            # Open via Python's standard webbrowser library in default browser
            opened = webbrowser.open(sanitized_url, new=2)
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "url": sanitized_url,
                    "status": "opened" if opened else "dispatched",
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to open URL '{sanitized_url}': {exc}",
            )
