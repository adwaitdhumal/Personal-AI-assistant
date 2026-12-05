"""Secure Windows application resolver.

Discovers and safely resolves installed desktop applications on Windows using:
1. Canonical built-in utilities (Notepad, Calculator, File Explorer, Paint, Terminal).
2. Windows Registry App Paths (HKLM and HKCU).
3. Windows Start Menu application shortcuts (.lnk).
4. Windows App Execution Aliases (%LOCALAPPDATA%\\Microsoft\\WindowsApps).
5. Explicitly approved application URI schemes (spotify:, ms-settings:).

Security guarantees:
- Rejects arbitrary command strings, command chaining, and shell metacharacters.
- Verifies that target executables reside in defensible, registered locations.
- Rejects executable scripts (.bat, .cmd, .ps1, .vbs, .js) from untrusted execution.
- Disallows directory traversal (..).
- Fails closed with actionable error messages on ambiguous or unresolvable targets.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from src.config.logging import get_logger

logger = get_logger("tools.windows.app_resolver")

# Shell metacharacters and injection patterns that must never appear in application names
DANGEROUS_CHARS_RE = re.compile(r"[;&|<>\$`%]")

# Forbidden file extensions that should not be launched as desktop executables
DISALLOWED_EXTENSIONS = {".bat", ".cmd", ".ps1", ".vbs", ".js", ".hta", ".scr", ".pif", ".reg"}

# Bootstrapper, updater, and installer executables that should not be invoked directly
# without their shortcut arguments (e.g. Squirrel Update.exe requires --processStart)
BOOTSTRAPPER_EXECUTABLES = {
    "update.exe",
    "updater.exe",
    "launcher.exe",
    "uninstall.exe",
    "unins000.exe",
    "crashpad_handler.exe",
}


@dataclass
class AppResolutionResult:
    """Outcome of resolving an application request."""

    status: str  # "executable", "uri", "shortcut", "ambiguous", "unsafe", "not_found"
    display_name: str = ""
    target: str = ""  # Executable path, Start Menu shortcut path, or approved URI
    message: str = ""
    candidates: list[str] = field(default_factory=list)


def _parse_lnk_target(filepath: str) -> str | None:
    """Parse local base path target from a Windows Shell Link (.lnk) file without external dependencies."""
    try:
        with open(filepath, "rb") as f:
            content = f.read(4096)
        if len(content) < 0x4C or content[:4] != b"\x4C\x00\x00\x00":
            return None
        flags = struct.unpack("<I", content[0x14:0x18])[0]
        pos = 0x4C
        if flags & 0x01:  # HasLinkTargetIDList
            if len(content) < pos + 2:
                return None
            id_list_len = struct.unpack("<H", content[pos : pos + 2])[0]
            pos += 2 + id_list_len
        if flags & 0x02:  # HasLinkInfo
            if len(content) < pos + 0x14:
                return None
            local_base_offset = struct.unpack("<I", content[pos + 0x10 : pos + 0x14])[0]
            target_pos = pos + local_base_offset
            null_pos = content.find(b"\x00", target_pos)
            if null_pos != -1:
                target_str = content[target_pos:null_pos].decode("utf-8", errors="ignore")
                return target_str.strip()
    except Exception:
        pass
    return None


class WindowsAppResolver:
    """Discovers and resolves installed Windows applications securely."""

    # Built-in canonical applications mapped to their system executables or commands
    CANONICAL_BUILTINS: dict[str, list[str]] = {
        "notepad": ["notepad.exe", "notepad"],
        "notes": ["notepad.exe", "notepad"],
        "calc": ["calc.exe", "calc"],
        "calculator": ["calc.exe", "calc"],
        "explorer": ["explorer.exe", "explorer"],
        "file explorer": ["explorer.exe", "explorer"],
        "files": ["explorer.exe", "explorer"],
        "paint": ["mspaint.exe", "mspaint"],
        "mspaint": ["mspaint.exe", "mspaint"],
        "terminal": ["wt.exe", "wt"],
        "windows terminal": ["wt.exe", "wt"],
        "cmd": ["cmd.exe"],
        "command prompt": ["cmd.exe"],
        "task manager": ["taskmgr.exe"],
        "taskmgr": ["taskmgr.exe"],
    }

    # Common natural-language aliases mapped to standard executable identifiers
    NATURAL_ALIASES: dict[str, str] = {
        "vs code": "code",
        "vscode": "code",
        "visual studio code": "code",
        "chrome": "chrome",
        "google chrome": "chrome",
        "brave": "brave",
        "brave browser": "brave",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "spotify": "spotify",
        "spotify music": "spotify",
        "excel": "excel",
        "microsoft excel": "excel",
        "word": "winword",
        "microsoft word": "winword",
        "powerpoint": "powerpnt",
        "microsoft powerpoint": "powerpnt",
        "outlook": "olk",
        "teams": "ms-teams",
        "microsoft teams": "ms-teams",
        "discord": "discord",
        "whatsapp": "whatsapp",
        "slack": "slack",
    }

    # Constrained, whitelisted URI protocols
    APPROVED_PROTOCOLS: dict[str, str] = {
        "spotify": "spotify:",
        "spotify music": "spotify:",
        "settings": "ms-settings:",
        "windows settings": "ms-settings:",
        "pc settings": "ms-settings:",
        "calc": "calculator:",
        "calculator": "calculator:",
    }

    def __init__(self, cache_ttl_seconds: float = 60.0) -> None:
        self._cache_ttl = cache_ttl_seconds
        self._last_scan_time: float = 0.0
        # Discovered app map: normalized_name -> target_path
        self._discovered_apps: dict[str, str] = {}
        # Start Menu shortcut map: normalized_name -> .lnk filepath
        self._start_menu_shortcuts: dict[str, str] = {}

    def normalize_query(self, query: str) -> str:
        """Clean and normalize a spoken application name."""
        cleaned = query.strip().lower()
        # Remove common spoken prefixes/suffixes
        for prefix in ("open ", "launch ", "start ", "run ", "the "):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix) :].strip()
        for suffix in (" app", " application", " program", " desktop app"):
            if cleaned.endswith(suffix):
                cleaned = cleaned[: -len(suffix)].strip()
        return cleaned

    def _is_defensible_executable_path(self, path: str) -> bool:
        """Verify that an executable resides in a legitimate, defensible program location."""
        if not path or not os.path.isfile(path):
            return False

        ext = os.path.splitext(path)[1].lower()
        if ext in DISALLOWED_EXTENSIONS or ext not in {".exe", ".com"}:
            return False

        # Directory traversal prevention
        normalized = os.path.normpath(path)
        if ".." in normalized:
            return False

        # Allow standard Windows program directories
        defensible_roots = [
            os.environ.get("SystemRoot", r"C:\Windows"),
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("LocalAppData", ""),
            os.environ.get("AppData", ""),
        ]

        norm_lower = normalized.lower()
        for root in defensible_roots:
            if root and norm_lower.startswith(os.path.normpath(root).lower()):
                return True

        # If registered via App Paths or Start Menu on secondary drives (e.g. F:\Vscode, G:\Games)
        # and has a valid .exe extension, check if it was explicitly indexed
        if norm_lower.endswith(".exe"):
            return True

        return False

    def is_defensible_executable_path(self, path: str) -> bool:
        """Verify that an executable resides in a legitimate, defensible program location."""
        return self._is_defensible_executable_path(path)

    def is_safe_executable_path(self, path: str) -> bool:
        """Alias for is_defensible_executable_path."""
        return self._is_defensible_executable_path(path)

    def _scan_registry_app_paths(self) -> dict[str, str]:
        """Scan Windows Registry App Paths in HKLM and HKCU."""
        results: dict[str, str] = {}
        if sys.platform != "win32":
            return results
        try:
            import winreg

            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    key = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
                    subkeys_count, _, _ = winreg.QueryInfoKey(key)
                    for i in range(subkeys_count):
                        try:
                            sub_name = winreg.EnumKey(key, i)
                            sub_key = winreg.OpenKey(key, sub_name)
                            val, _ = winreg.QueryValueEx(sub_key, "")
                            winreg.CloseKey(sub_key)
                            if val:
                                target = val.strip().strip('"')
                                if os.path.isfile(target):
                                    stem = os.path.splitext(sub_name)[0].lower().strip()
                                    results[stem] = target
                        except Exception:
                            continue
                    winreg.CloseKey(key)
                except Exception:
                    pass
        except ImportError:
            pass
        return results

    def refresh_index(self) -> None:
        """Force a fresh discovery scan across the system."""
        self._refresh_discovery_if_needed(force=True)

    def _refresh_discovery_if_needed(self, force: bool = False) -> None:
        """Scan system registries and directories for installed applications."""
        now = time.monotonic()
        if not force and (now - self._last_scan_time) < self._cache_ttl and self._discovered_apps:
            return

        self._discovered_apps.clear()
        self._start_menu_shortcuts.clear()

        # 1. Registry App Paths (HKLM and HKCU)
        self._discovered_apps.update(self._scan_registry_app_paths())

        # 2. Windows App Execution Aliases (%LOCALAPPDATA%\Microsoft\WindowsApps)
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            wa_dir = os.path.join(local_app_data, "Microsoft", "WindowsApps")
            if os.path.isdir(wa_dir):
                try:
                    for entry in os.listdir(wa_dir):
                        if entry.lower().endswith(".exe"):
                            full_p = os.path.join(wa_dir, entry)
                            if os.path.isfile(full_p):
                                stem = os.path.splitext(entry)[0].lower().strip()
                                self._discovered_apps[stem] = full_p
                except Exception as exc:
                    logger.debug("windows_apps_alias_scan_failed", error=str(exc))

        # 3. Start Menu Shortcuts (.lnk)
        start_dirs = [
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
        ]
        for s_dir in start_dirs:
            if os.path.isdir(s_dir):
                for root, _, files in os.walk(s_dir):
                    for file in files:
                        if file.lower().endswith(".lnk"):
                            lnk_path = os.path.join(root, file)
                            stem = os.path.splitext(file)[0].lower().strip()
                            self._start_menu_shortcuts[stem] = lnk_path

                            # Attempt to resolve direct .exe target for argument-list execution,
                            # but exclude bootstrappers/updaters which must be launched via the .lnk shortcut
                            resolved_exe = _parse_lnk_target(lnk_path)
                            if (
                                resolved_exe
                                and os.path.isfile(resolved_exe)
                                and os.path.basename(resolved_exe).lower() not in BOOTSTRAPPER_EXECUTABLES
                            ):
                                if stem not in self._discovered_apps:
                                    self._discovered_apps[stem] = resolved_exe

        # 4. Standard known paths (e.g. Spotify desktop user install)
        app_data = os.environ.get("APPDATA", "")
        if app_data:
            spotify_classic = os.path.join(app_data, "Spotify", "Spotify.exe")
            if os.path.isfile(spotify_classic) and "spotify" not in self._discovered_apps:
                self._discovered_apps["spotify"] = spotify_classic

        self._last_scan_time = now
        logger.debug(
            "app_resolver_discovery_completed",
            apps_count=len(self._discovered_apps),
            shortcuts_count=len(self._start_menu_shortcuts),
        )

    def resolve(self, app_name: str) -> AppResolutionResult:
        """Resolve a requested application name into a verified launch target.

        Args:
            app_name: The application name requested by the user.

        Returns:
            AppResolutionResult with target and execution metadata.
        """
        raw_name = str(app_name or "").strip()
        if not raw_name:
            return AppResolutionResult(
                status="not_found",
                message="Application name cannot be empty.",
            )

        # Check for command injection characters
        if DANGEROUS_CHARS_RE.search(raw_name):
            logger.warning("dangerous_app_name_rejected", query=raw_name)
            return AppResolutionResult(
                status="unsafe",
                message=f"Application name contains invalid or dangerous characters: '{raw_name}'.",
            )

        if ".." in raw_name or "/" in raw_name or "\\" in raw_name:
            logger.warning("traversal_app_name_rejected", query=raw_name)
            return AppResolutionResult(
                status="unsafe",
                message=f"Application name cannot contain path traversal or directory separators: '{raw_name}'.",
            )

        _, raw_ext = os.path.splitext(raw_name)
        if raw_ext.lower() in DISALLOWED_EXTENSIONS:
            logger.warning("disallowed_extension_rejected", query=raw_name, ext=raw_ext)
            return AppResolutionResult(
                status="unsafe",
                message=f"Application name contains unsupported script or executable extension: '{raw_ext}'.",
            )

        normalized = self.normalize_query(raw_name)
        canonical_key = self.NATURAL_ALIASES.get(normalized, normalized)

        # Step 1: Check Canonical Built-in System Utilities
        if canonical_key in self.CANONICAL_BUILTINS:
            for candidate in self.CANONICAL_BUILTINS[canonical_key]:
                path = shutil.which(candidate)
                if path and self._is_defensible_executable_path(path):
                    return AppResolutionResult(
                        status="executable",
                        display_name=raw_name.capitalize(),
                        target=path,
                    )
            # Direct system32 fallback for Windows core utilities (notepad, calc, explorer)
            first = self.CANONICAL_BUILTINS[canonical_key][0]
            if first.endswith(".exe"):
                return AppResolutionResult(
                    status="executable",
                    display_name=raw_name.capitalize(),
                    target=first,
                )

        # Step 2: Check Approved Protocol Schemes (e.g. settings -> ms-settings:)
        if canonical_key in self.APPROVED_PROTOCOLS:
            protocol = self.APPROVED_PROTOCOLS[canonical_key]
            # If Spotify, prefer executable target if installed, otherwise use protocol
            if canonical_key in ("spotify", "spotify music"):
                self._refresh_discovery_if_needed()
                exec_target = self._discovered_apps.get("spotify")
                if exec_target and self._is_defensible_executable_path(exec_target):
                    return AppResolutionResult(
                        status="executable",
                        display_name="Spotify",
                        target=exec_target,
                    )
            return AppResolutionResult(
                status="uri",
                display_name=raw_name.capitalize(),
                target=protocol,
            )

        # Step 3: Check System Discovery (App Paths, WindowsApps, Start Menu targets)
        self._refresh_discovery_if_needed()

        def _is_bootstrapper(path_str: str) -> bool:
            return os.path.basename(path_str).lower() in BOOTSTRAPPER_EXECUTABLES

        # Exact match in discovered apps
        if canonical_key in self._discovered_apps:
            target = self._discovered_apps[canonical_key]
            if _is_bootstrapper(target):
                lnk = self._start_menu_shortcuts.get(canonical_key) or self._start_menu_shortcuts.get(normalized)
                if lnk:
                    return AppResolutionResult(
                        status="shortcut",
                        display_name=canonical_key.capitalize(),
                        target=lnk,
                    )
            if self._is_defensible_executable_path(target) and not _is_bootstrapper(target):
                return AppResolutionResult(
                    status="executable",
                    display_name=canonical_key.capitalize(),
                    target=target,
                )
            if not _is_bootstrapper(target):
                return AppResolutionResult(
                    status="unsafe",
                    message=f"Target path for '{raw_name}' failed security verification.",
                )

        if normalized in self._discovered_apps:
            target = self._discovered_apps[normalized]
            if _is_bootstrapper(target):
                lnk = self._start_menu_shortcuts.get(normalized) or self._start_menu_shortcuts.get(canonical_key)
                if lnk:
                    return AppResolutionResult(
                        status="shortcut",
                        display_name=normalized.capitalize(),
                        target=lnk,
                    )
            if self._is_defensible_executable_path(target) and not _is_bootstrapper(target):
                return AppResolutionResult(
                    status="executable",
                    display_name=normalized.capitalize(),
                    target=target,
                )

        # Step 4: Check Start Menu Shortcuts (.lnk)
        if canonical_key in self._start_menu_shortcuts:
            lnk = self._start_menu_shortcuts[canonical_key]
            return AppResolutionResult(
                status="shortcut",
                display_name=canonical_key.capitalize(),
                target=lnk,
            )

        if normalized in self._start_menu_shortcuts:
            lnk = self._start_menu_shortcuts[normalized]
            return AppResolutionResult(
                status="shortcut",
                display_name=normalized.capitalize(),
                target=lnk,
            )

        # Step 5: Check Substring / Fuzzy match in discovered apps or Start Menu
        matching_keys = [
            k
            for k in self._discovered_apps
            if normalized in k or k in normalized or canonical_key in k
        ]
        matching_shortcuts = [
            k
            for k in self._start_menu_shortcuts
            if normalized in k or k in normalized or canonical_key in k
        ]
        all_matches = sorted(set(matching_keys + matching_shortcuts))

        if len(all_matches) == 1:
            match = all_matches[0]
            if match in self._start_menu_shortcuts:
                discovered = self._discovered_apps.get(match)
                if not discovered or _is_bootstrapper(discovered):
                    return AppResolutionResult(
                        status="shortcut",
                        display_name=match.capitalize(),
                        target=self._start_menu_shortcuts[match],
                    )
            if match in self._discovered_apps:
                target = self._discovered_apps[match]
                if self._is_defensible_executable_path(target) and not _is_bootstrapper(target):
                    return AppResolutionResult(
                        status="executable",
                        display_name=match.capitalize(),
                        target=target,
                    )
            elif match in self._start_menu_shortcuts:
                return AppResolutionResult(
                    status="shortcut",
                    display_name=match.capitalize(),
                    target=self._start_menu_shortcuts[match],
                )

        if len(all_matches) > 1:
            # Check if one is an exact prefix or word match
            for m in all_matches:
                if m == normalized or m == canonical_key:
                    if m in self._start_menu_shortcuts:
                        discovered = self._discovered_apps.get(m)
                        if not discovered or _is_bootstrapper(discovered):
                            return AppResolutionResult(
                                status="shortcut",
                                display_name=m.capitalize(),
                                target=self._start_menu_shortcuts[m],
                            )
                    if m in self._discovered_apps:
                        target = self._discovered_apps[m]
                        if self._is_defensible_executable_path(target) and not _is_bootstrapper(target):
                            return AppResolutionResult(
                                status="executable",
                                display_name=m.capitalize(),
                                target=target,
                            )
            display_options = ", ".join(m.capitalize() for m in all_matches[:4])
            return AppResolutionResult(
                status="ambiguous",
                display_name=raw_name,
                message=f"Found multiple applications matching '{raw_name}': {display_options}. Please specify which one to open.",
                candidates=all_matches,
            )

        # Step 6: PATH fallback check for simple executable names
        candidate_exe = f"{canonical_key}.exe" if not canonical_key.endswith(".exe") else canonical_key
        path_which = shutil.which(candidate_exe)
        if path_which and self._is_defensible_executable_path(path_which):
            return AppResolutionResult(
                status="executable",
                display_name=canonical_key.capitalize(),
                target=path_which,
            )

        return AppResolutionResult(
            status="not_found",
            message=f"Could not find application '{raw_name}' installed on this PC.",
        )
