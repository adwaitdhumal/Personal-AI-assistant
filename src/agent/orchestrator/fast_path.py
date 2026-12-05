"""Fast-path deterministic command router.

Routes common local desktop commands (volume, app launching, date/time)
directly to typed local tools or immediate responses without incurring
cloud LLM latency, token usage, or rate limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any


@dataclass(frozen=True)
class FastPathRoute:
    """Represents a deterministic route for a user command."""

    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    direct_response: str | None = None


class FastPathRouter:
    """Deterministic pattern router for local assistant actions."""

    # Volume patterns
    _SET_VOLUME_RE = re.compile(
        r"^(?:turn|set|increase|raise|change|adjust|put)?\s*(?:the\s*)?(?:system\s*)?volume\s*(?:to\s*|at\s*)?(\d{1,3})%?$",
        re.IGNORECASE,
    )
    _GET_VOLUME_RE = re.compile(
        r"^(?:what\s+is|what\'s|check|get|query)\s+(?:the\s*)?(?:system\s*)?(?:current\s*)?volume(?:\s*level)?\??$",
        re.IGNORECASE,
    )
    _MUTE_RE = re.compile(
        r"^(?:mute|mute\s+(?:the\s*)?(?:system|volume|sound|audio)|turn\s+off\s+(?:the\s*)?(?:sound|audio|volume))$",
        re.IGNORECASE,
    )
    _UNMUTE_RE = re.compile(
        r"^(?:unmute|unmute\s+(?:the\s*)?(?:system|volume|sound|audio)|turn\s+on\s+(?:the\s*)?(?:sound|audio|volume))$",
        re.IGNORECASE,
    )
    _TOGGLE_MUTE_RE = re.compile(
        r"^(?:toggle\s+mute|toggle\s+(?:sound|audio|volume))$$",
        re.IGNORECASE,
    )

    # App launch patterns: open/launch/start <app>
    _APP_LAUNCH_RE = re.compile(
        r"^(?:open|launch|start|run)\s+(?:the\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+application|\s+app)?$",
        re.IGNORECASE,
    )

    # Date and Time queries
    _TIME_RE = re.compile(
        r"^(?:what\s+time\s+is\s+it|what\'s\s+the\s+time|tell\s+me\s+the\s+time|current\s+time)\??$",
        re.IGNORECASE,
    )
    _DATE_RE = re.compile(
        r"^(?:what\s+is\s+today\'s\s+date|what\'s\s+the\s+date|what\s+is\s+the\s+date|today\'s\s+date)\??$",
        re.IGNORECASE,
    )

    # File search patterns: find/search for/locate (file) <filename>
    _FILE_SEARCH_RE = re.compile(
        r"^(?:find|search\s+for|locate)\s+(?:(?:my|the)\s+)?(?:files?\s+named\s+|file\s+|document\s+)?([a-zA-Z0-9_\-\.\s]+?\.[a-zA-Z0-9]{1,5})\s*$",
        re.IGNORECASE,
    )
    _FILE_NAMED_RE = re.compile(
        r"^(?:find|search\s+for|locate)\s+(?:(?:my|the)\s+)?files?\s+named\s+([a-zA-Z0-9_\-\.\s]+?)\s*$",
        re.IGNORECASE,
    )

    def match(self, user_input: str) -> FastPathRoute | None:
        """Attempt to match a user utterance to a deterministic local route.

        Args:
            user_input: Raw transcribed or typed user text.

        Returns:
            FastPathRoute if a deterministic intent is matched, else None.
        """
        text = user_input.strip()
        if not text:
            return None

        # 1. Volume: Special full/max/half phrases
        lower = text.lower().rstrip(".!?")
        if lower in ("full volume", "max volume", "maximum volume", "100% volume"):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "set", "level_percent": 100},
            )
        if lower in ("half volume", "50% volume"):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "set", "level_percent": 50},
            )
        if lower in ("zero volume", "min volume", "minimum volume", "0% volume"):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "set", "level_percent": 0},
            )

        # 2. Volume: Numeric set
        m_set = self._SET_VOLUME_RE.match(lower)
        if m_set:
            try:
                level = int(m_set.group(1))
                if 0 <= level <= 100:
                    return FastPathRoute(
                        tool_name="manage_volume",
                        arguments={"action": "set", "level_percent": level},
                    )
            except ValueError:
                pass

        # 3. Volume: Mute / Unmute / Toggle
        if self._MUTE_RE.match(lower):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "mute"},
            )
        if self._UNMUTE_RE.match(lower):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "unmute"},
            )
        if self._TOGGLE_MUTE_RE.match(lower):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "toggle_mute"},
            )

        # 4. Volume: Query
        if self._GET_VOLUME_RE.match(lower) or lower in ("volume", "current volume"):
            return FastPathRoute(
                tool_name="manage_volume",
                arguments={"action": "get"},
            )

        # 5. System Clock: Time
        if self._TIME_RE.match(lower):
            now = datetime.now()
            time_str = now.strftime("%I:%M %p").lstrip("0")
            return FastPathRoute(
                direct_response=f"The current time is {time_str}.",
            )

        # 6. System Clock: Date
        if self._DATE_RE.match(lower):
            now = datetime.now()
            date_str = now.strftime("%A, %B %d, %Y")
            return FastPathRoute(
                direct_response=f"Today is {date_str}.",
            )

        # 7. Application Launch: open <app> or bare app names
        m_app = self._APP_LAUNCH_RE.match(lower)
        if m_app:
            target = m_app.group(1).strip()
            # Guard against multi-step or non-app commands
            forbidden_starts = ("the web", "file", "folder", "my ", "in ", "a ")
            if target and not any(target.startswith(p) for p in forbidden_starts):
                # Exclude websites, URLs, and web domains so they fall back to open_url
                if any(target.endswith(ext) for ext in ("website", "site", "webpage", "page", "url", ".com", ".org", ".net", ".io")):
                    return None
                # Exclude known system folders and directory paths so they fall back to open_folder
                if target in ("downloads", "documents", "desktop", "pictures", "music", "videos", "system32", "recycle bin", "trash"):
                    return None
                if target.startswith(("folder", "directory")) or ":\\" in target or ":/" in target:
                    return None
                # Ignore generic conversation
                if target not in ("up", "down", "left", "right", "door", "window"):
                    return FastPathRoute(
                        tool_name="open_application",
                        arguments={"application": target},
                    )

        # 7b. Bare application names spoken directly without 'open'
        _BARE_APP_NAMES = {
            "spotify", "notepad", "calculator", "calc", "brave", "chrome",
            "google chrome", "firefox", "edge", "terminal", "paint",
            "vscode", "vs code", "slack", "discord", "whatsapp", "excel", "word",
            "teams", "microsoft teams", "settings",
        }
        if lower in _BARE_APP_NAMES:
            return FastPathRoute(
                tool_name="open_application",
                arguments={"application": lower},
            )

        # 8. File Search: find file <query> / search for <file.ext>
        m_file = self._FILE_SEARCH_RE.match(lower) or self._FILE_NAMED_RE.match(lower)
        if m_file:
            query = m_file.group(1).strip()
            # Guard against philosophical / abstract queries
            if query and not query.lower().startswith(("out", "a way", "answer", "truth", "solution", "meaning")):
                return FastPathRoute(
                    tool_name="search_files",
                    arguments={"query": query},
                )

        return None


