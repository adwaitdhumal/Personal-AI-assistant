"""Application launcher tool with dynamic secure resolution and whitelisting."""

from __future__ import annotations

import asyncio
import os
import shutil
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.windows.app_resolver import WindowsAppResolver


class AppLauncherTool(BaseTool):
    """Tool that launches verified Windows desktop applications.

    Security guarantees:
    - Resolves applications via WindowsAppResolver (Registry App Paths, Start Menu, Execution Aliases, Canonical built-ins).
    - Executables are resolved to verified, defensible locations.
    - Never executes via shell (shell=False).
    - Rejects arbitrary paths, arguments, scripts, or shell chaining.
    """

    # Approved applications whitelist: canonical name -> executable aliases (retained for backward compatibility)
    DEFAULT_APPROVED_APPS: dict[str, list[str]] = {
        "notepad": ["notepad.exe", "notepad"],
        "calculator": ["calc.exe", "calc"],
        "calc": ["calc.exe", "calc"],
        "chrome": ["chrome.exe", "chrome"],
        "google chrome": ["chrome.exe", "chrome"],
        "edge": ["msedge.exe", "msedge"],
        "microsoft edge": ["msedge.exe", "msedge"],
        "code": ["code.cmd", "code.exe", "code"],
        "vscode": ["code.cmd", "code.exe", "code"],
        "vs code": ["code.cmd", "code.exe", "code"],
        "explorer": ["explorer.exe", "explorer"],
        "file explorer": ["explorer.exe", "explorer"],
        "paint": ["mspaint.exe", "mspaint"],
        "terminal": ["wt.exe", "wt"],
        "spotify": [
            "spotify.exe",
            "spotify",
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe"),
            os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"),
            os.path.expandvars(r"%ProgramFiles%\Spotify\Spotify.exe"),
        ],
        "spotify music": [
            "spotify.exe",
            "spotify",
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe"),
            os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"),
            os.path.expandvars(r"%ProgramFiles%\Spotify\Spotify.exe"),
        ],
    }

    # Constrained URI protocols strictly mapped to approved application keys
    APPROVED_APP_URIS: dict[str, str] = {
        "spotify": "spotify:",
        "spotify music": "spotify:",
        "settings": "ms-settings:",
        "windows settings": "ms-settings:",
        "calculator": "calculator:",
    }

    SYSTEM_UTILITIES: set[str] = {
        "notepad.exe",
        "calc.exe",
        "explorer.exe",
        "mspaint.exe",
    }

    def __init__(
        self,
        approved_apps: dict[str, list[str]] | None = None,
        resolver: WindowsAppResolver | None = None,
    ) -> None:
        self._approved_apps = approved_apps
        self._resolver = resolver or WindowsAppResolver()

    @property
    def resolver(self) -> WindowsAppResolver:
        """The underlying WindowsAppResolver instance."""
        return self._resolver

    @property
    def name(self) -> str:
        return "open_application"

    @property
    def description(self) -> str:
        return (
            "Launch an installed desktop application on Windows (e.g. Spotify, Chrome, Brave, "
            "Discord, WhatsApp, VS Code, Excel, Notepad, Calculator, File Explorer, Settings). "
            "Arbitrary scripts or unverified paths are strictly rejected."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "application": {
                    "type": "string",
                    "description": "Name of the installed application to open (e.g. 'Spotify', 'Brave', 'Discord', 'Chrome', 'Excel', 'VS Code', 'Notepad', 'Settings').",
                }
            },
            "required": ["application"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _resolve_executable(self, app_key: str) -> str | None:
        """Find executable path for an approved app key (used when legacy approved_apps is supplied)."""
        app_dict = self._approved_apps or self.DEFAULT_APPROVED_APPS
        candidates = app_dict.get(app_key.lower().strip())
        if not candidates:
            return None

        for candidate in candidates:
            if os.path.isabs(candidate) and os.path.isfile(candidate):
                return candidate
            path = shutil.which(candidate)
            if path:
                return path

        # For core Windows system utilities like notepad/calc/explorer, candidate name is directly executable
        first = candidates[0]
        if first in self.SYSTEM_UTILITIES:
            return first
        return None

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Launch the requested approved application."""
        raw_app_name = str(arguments.get("application", "")).strip()

        if not raw_app_name:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Application name cannot be empty.",
            )

        # Legacy explicit whitelist branch if approved_apps was explicitly injected
        if self._approved_apps is not None:
            app_key = raw_app_name.lower()
            if app_key not in self._approved_apps:
                allowed = ", ".join(sorted(set(self._approved_apps.keys())))
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error=f"Application '{app_key}' is not in the approved whitelist. Approved applications: {allowed}.",
                )

            executable = self._resolve_executable(app_key)
            if executable:
                try:
                    process = await asyncio.create_subprocess_exec(
                        executable,
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.DEVNULL,
                    )
                    return ToolResult(
                        success=True,
                        tool_name=self.name,
                        result_data={
                            "application": app_key,
                            "executable": executable,
                            "pid": process.pid,
                            "status": "launched",
                        },
                    )
                except Exception as exc:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Failed to launch '{app_key}': {exc}",
                    )

            # Fallback to URI mechanism if registered
            uri = self.APPROVED_APP_URIS.get(app_key)
            if uri and hasattr(os, "startfile"):
                try:
                    os.startfile(uri)
                    return ToolResult(
                        success=True,
                        tool_name=self.name,
                        result_data={
                            "application": app_key,
                            "uri": uri,
                            "status": "launched_via_uri",
                        },
                    )
                except Exception as uri_exc:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Failed to launch '{app_key}' via protocol '{uri}': {uri_exc}",
                    )

            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Could not locate executable for '{app_key}' on this system.",
            )

        # Dynamic resolver branch (default production behavior)
        resolution = self._resolver.resolve(raw_app_name)

        if resolution.status == "unsafe":
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=resolution.message,
            )

        if resolution.status == "ambiguous":
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=resolution.message,
                result_data={"candidates": resolution.candidates},
            )

        if resolution.status == "not_found":
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=resolution.message,
            )

        if resolution.status == "executable":
            target_exe = resolution.target
            # If executable is a bootstrapper and a shortcut is available, prefer launching the shortcut
            if os.path.basename(target_exe).lower() in {"update.exe", "updater.exe", "launcher.exe"}:
                query_norm = self._resolver.normalize_query(raw_app_name)
                canonical = self._resolver.NATURAL_ALIASES.get(query_norm, query_norm)
                shortcut = (
                    self._resolver._start_menu_shortcuts.get(canonical)
                    or self._resolver._start_menu_shortcuts.get(query_norm)
                )
                if shortcut and hasattr(os, "startfile"):
                    try:
                        os.startfile(shortcut)
                        return ToolResult(
                            success=True,
                            tool_name=self.name,
                            result_data={
                                "application": resolution.display_name,
                                "shortcut": shortcut,
                                "status": "launched_via_shortcut",
                            },
                        )
                    except Exception as exc:
                        logger.warning("bootstrapper_shortcut_fallback_failed", error=str(exc))

            try:
                process = await asyncio.create_subprocess_exec(
                    resolution.target,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={
                        "application": resolution.display_name,
                        "executable": resolution.target,
                        "pid": process.pid,
                        "status": "launched",
                    },
                )
            except Exception as exc:
                # If executable launch fails, check if protocol fallback is available
                proto = self._resolver.APPROVED_PROTOCOLS.get(self._resolver.normalize_query(raw_app_name))
                if proto and hasattr(os, "startfile"):
                    try:
                        os.startfile(proto)
                        return ToolResult(
                            success=True,
                            tool_name=self.name,
                            result_data={
                                "application": resolution.display_name,
                                "uri": proto,
                                "status": "launched_via_uri",
                            },
                        )
                    except Exception:
                        pass
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error=f"Failed to launch '{raw_app_name}': {exc}",
                )

        if resolution.status == "uri":
            if hasattr(os, "startfile"):
                try:
                    os.startfile(resolution.target)
                    return ToolResult(
                        success=True,
                        tool_name=self.name,
                        result_data={
                            "application": resolution.display_name,
                            "uri": resolution.target,
                            "status": "launched_via_uri",
                        },
                    )
                except Exception as exc:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Failed to launch '{raw_app_name}' via protocol '{resolution.target}': {exc}",
                    )
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Protocol launch is not supported on this platform.",
            )

        if resolution.status == "shortcut":
            if hasattr(os, "startfile"):
                try:
                    os.startfile(resolution.target)
                    return ToolResult(
                        success=True,
                        tool_name=self.name,
                        result_data={
                            "application": resolution.display_name,
                            "shortcut": resolution.target,
                            "status": "launched_via_shortcut",
                        },
                    )
                except Exception as exc:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Failed to launch shortcut for '{raw_app_name}': {exc}",
                    )

        return ToolResult(
            success=False,
            tool_name=self.name,
            error=f"Could not launch application '{raw_app_name}'.",
        )
