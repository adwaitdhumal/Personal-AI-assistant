"""Windows system tray integration for the Addy desktop assistant.

Provides tray menu actions (Open Addy, Start/Stop Listening, Settings, Quit)
and minimizes window to tray to avoid occupying the taskbar unnecessarily.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional
from PIL import Image, ImageDraw

from src.config.logging import get_logger

logger = get_logger("ui.desktop.tray")


def create_default_tray_image(
    size: int = 64,
    is_listening: bool = False,
    is_error: bool = False,
) -> Image.Image:
    """Generate a clean, high-resolution tray icon for Addy.

    Draws a glowing electric-cyan (idle), purple (listening), or red (error) circle ring.
    """
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Outer glow / background
    padding = 4
    bbox = [padding, padding, size - padding, size - padding]

    # Fill center with dark slate
    draw.ellipse(bbox, fill=(22, 24, 31, 255))

    # Outer ring
    if is_error:
        ring_color = (235, 87, 87, 255)
    elif is_listening:
        ring_color = (155, 81, 224, 255)
    else:
        ring_color = (0, 210, 255, 255)

    draw.ellipse(bbox, outline=ring_color, width=4)

    # Inner core dot
    inner_pad = size // 3
    inner_bbox = [inner_pad, inner_pad, size - inner_pad, size - inner_pad]
    draw.ellipse(inner_bbox, fill=ring_color)

    return image


class SystemTrayManager:
    """Manages the Windows system tray icon and context menu."""

    def __init__(
        self,
        on_open: Callable[[], None] | None = None,
        on_toggle_voice: Callable[[], None] | None = None,
        on_settings: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        headless: bool = False,
    ) -> None:
        self._on_open = on_open
        self._on_toggle_voice = on_toggle_voice
        self._on_settings = on_settings
        self._on_quit = on_quit
        self._headless = headless

        self._icon: Any = None
        self._is_listening = False
        self._is_audio_degraded = False
        self._degraded_message = ""
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_audio_degraded(self) -> bool:
        """Whether the system tray currently reflects an audio-degraded state."""
        return self._is_audio_degraded

    def set_audio_degraded(self, degraded: bool, message: str = "") -> None:
        """Update tray visual icon and title when audio capture is degraded or restored."""
        self._is_audio_degraded = degraded
        self._degraded_message = message
        if self._icon and not self._headless:
            try:
                self._icon.icon = create_default_tray_image(
                    is_listening=self._is_listening,
                    is_error=degraded,
                )
                if degraded:
                    self._icon.title = "Addy (Mic Unavailable)"
                else:
                    self._icon.title = "Addy (Listening)" if self._is_listening else "Addy (Idle)"
                self._icon.update_menu()
            except Exception as exc:
                logger.debug("tray_icon_update_failed", error=str(exc))

    def set_listening_state(self, is_listening: bool) -> None:
        """Update tray visual icon and menu labels based on active voice state."""
        self._is_listening = is_listening
        if self._icon and not self._headless:
            try:
                self._icon.icon = create_default_tray_image(
                    is_listening=is_listening,
                    is_error=self._is_audio_degraded,
                )
                if self._is_audio_degraded:
                    self._icon.title = "Addy (Mic Unavailable)"
                else:
                    self._icon.title = "Addy (Listening)" if is_listening else "Addy (Idle)"
                self._icon.update_menu()
            except Exception as exc:
                logger.debug("tray_icon_update_failed", error=str(exc))

    def start(self) -> None:
        """Start the system tray icon detached in the background."""
        if self._running or self._headless:
            return

        try:
            import pystray

            menu_items = [
                pystray.MenuItem("Open Addy", self._handle_open, default=True),
                pystray.MenuItem(
                    lambda item: "Stop Listening" if self._is_listening else "Start Listening",
                    self._handle_toggle_voice,
                ),
                pystray.MenuItem("Settings", self._handle_settings),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._handle_quit),
            ]

            menu = pystray.Menu(*menu_items)
            self._icon = pystray.Icon(
                "Addy",
                create_default_tray_image(is_listening=self._is_listening),
                "Addy Desktop Assistant",
                menu=menu,
            )

            self._icon.run_detached()
            self._running = True
            logger.info("system_tray_started")
        except Exception as exc:
            logger.warning("system_tray_start_failed", error=str(exc))
            self._running = False

    def stop(self) -> None:
        """Stop and remove the system tray icon."""
        if not self._running:
            return

        self._running = False
        if self._icon:
            try:
                self._icon.stop()
            except Exception as exc:
                logger.debug("tray_stop_error", error=str(exc))
            self._icon = None
        logger.info("system_tray_stopped")

    def _handle_open(self, icon: Any = None, item: Any = None) -> None:
        logger.info("tray_action", action="open")
        if self._on_open:
            self._on_open()

    def _handle_toggle_voice(self, icon: Any = None, item: Any = None) -> None:
        logger.info("tray_action", action="toggle_voice")
        if self._on_toggle_voice:
            self._on_toggle_voice()

    def _handle_settings(self, icon: Any = None, item: Any = None) -> None:
        logger.info("tray_action", action="settings")
        if self._on_settings:
            self._on_settings()

    def _handle_quit(self, icon: Any = None, item: Any = None) -> None:
        logger.info("tray_action", action="quit")
        if self._on_quit:
            self._on_quit()

