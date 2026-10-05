"""Ambient Activation UI Overlay for Windows.

Provides a fullscreen, borderless, click-through transparent overlay
with glowing, animated screen edges. The center remains 100% transparent
and click-through so underlying applications (e.g. Brave browser, code editors)
remain visible and fully interactive.
"""

from __future__ import annotations

import ctypes
import math
import queue
import sys
import threading
import time
from typing import Protocol, runtime_checkable

from src.config.logging import get_logger
from src.ui.models import OverlayConfig, OverlayVisualState

logger = get_logger("ui.overlay")

# Win32 Extended Window Styles
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000


@runtime_checkable
class OverlayRendererProtocol(Protocol):
    """Protocol defining the interface for ambient overlay renderers."""

    @property
    def current_state(self) -> OverlayVisualState:
        """Current visual state of the overlay."""
        ...

    @property
    def is_visible(self) -> bool:
        """True if the overlay is currently displayed on screen."""
        ...

    def start(self) -> None:
        """Initialize and start the overlay window thread."""
        ...

    def stop(self) -> None:
        """Stop and tear down the overlay window."""
        ...

    def set_state(self, state: OverlayVisualState) -> None:
        """Transition the overlay to a new visual animation state."""
        ...


class AmbientActivationOverlay:
    """Windows-native ambient glowing edge overlay.

    Runs in a dedicated thread using Tkinter with Windows Extended Layered Styles
    (WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) and transparency color keying.
    """

    def __init__(self, config: OverlayConfig | None = None) -> None:
        self._config = config or OverlayConfig()
        self._current_state = OverlayVisualState.HIDDEN
        self._target_state = OverlayVisualState.HIDDEN
        self._is_visible = False
        self._is_running = False

        self._cmd_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._gui_thread: threading.Thread | None = None
        self._ready_event = threading.Event()

        # Animation state
        self._anim_frame = 0
        self._pulse_phase = 0.0
        self._glow_intensity = 0.0
        self._current_edge_width = 0.0

        # Tkinter references
        self._root: object = None
        self._canvas: object = None
        self._screen_w = 0
        self._screen_h = 0
        self._is_headless = self._config.headless

    @property
    def current_state(self) -> OverlayVisualState:
        return self._current_state

    @property
    def is_visible(self) -> bool:
        return self._is_visible

    def start(self) -> None:
        """Start the overlay background thread."""
        if self._is_running:
            return

        self._is_running = True
        self._ready_event.clear()

        if self._is_headless or sys.platform != "win32":
            # Running in headless mode or non-windows test environment
            self._ready_event.set()
            logger.info("overlay_started_headless", state=self._current_state.value)
            return

        self._gui_thread = threading.Thread(
            target=self._run_gui_loop,
            name="AddyOverlayThread",
            daemon=True,
        )
        self._gui_thread.start()

        # Wait briefly for GUI initialization
        self._ready_event.wait(timeout=2.0)
        logger.info("overlay_started", state=self._current_state.value)

    def stop(self) -> None:
        """Stop the overlay and destroy resources."""
        if not self._is_running:
            return

        self._is_running = False
        if not self._is_headless and self._gui_thread and self._gui_thread.is_alive():
            self._cmd_queue.put(("STOP", None))
            self._gui_thread.join(timeout=1.5)

        self._current_state = OverlayVisualState.HIDDEN
        self._is_visible = False
        logger.info("overlay_stopped")

    def set_state(self, state: OverlayVisualState) -> None:
        """Thread-safe transition to a new visual state."""
        self._target_state = state
        if self._is_headless:
            self._current_state = state
            self._is_visible = (state != OverlayVisualState.HIDDEN)
            logger.debug("overlay_state_changed_headless", state=state.value)
            return

        self._cmd_queue.put(("SET_STATE", state))

    # -------------------------------------------------------------------------
    # Internal GUI Thread Implementation
    # -------------------------------------------------------------------------

    def _run_gui_loop(self) -> None:
        """Entry point for the GUI daemon thread."""
        try:
            import tkinter as tk

            root = tk.Tk()
            self._root = root

            # Remove window decorations (borderless fullscreen)
            root.overrideredirect(True)

            self._screen_w = root.winfo_screenwidth()
            self._screen_h = root.winfo_screenheight()
            root.geometry(f"{self._screen_w}x{self._screen_h}+0+0")

            # Always stay on top of normal windows
            root.attributes("-topmost", True)

            # Transparency color keying for Windows DWM
            tkey = self._config.transparency_key
            root.attributes("-transparentcolor", tkey)
            root.config(bg=tkey)

            # Create full-screen canvas
            canvas = tk.Canvas(
                root,
                width=self._screen_w,
                height=self._screen_h,
                bg=tkey,
                highlightthickness=0,
                bd=0,
            )
            canvas.pack(fill="both", expand=True)
            self._canvas = canvas

            # Hide initially until activated
            root.withdraw()
            root.update()

            # Apply Win32 extended styles (Click-through, No-activate, Tool-window)
            self._apply_win32_clickthrough(root)

            self._ready_event.set()

            # Start event pump
            interval_ms = max(16, int(1000 / self._config.target_fps))
            root.after(interval_ms, self._gui_tick)

            root.mainloop()

        except Exception as exc:
            logger.warning("overlay_gui_failed_falling_back_to_headless", error=str(exc))
            self._is_headless = True
            self._ready_event.set()

    def _apply_win32_clickthrough(self, root: object) -> None:
        """Configure Windows DWM layered attributes so clicks pass through completely."""
        try:
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_style = (
                style
                | WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE
            )
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
        except Exception as exc:
            logger.warning("failed_to_apply_win32_extended_style", error=str(exc))

    def _gui_tick(self) -> None:
        """Main periodic animation and command pump on the Tkinter thread."""
        if not self._is_running:
            return

        # 1. Process queued commands
        while not self._cmd_queue.empty():
            try:
                cmd, arg = self._cmd_queue.get_nowait()
                if cmd == "STOP":
                    if self._root:
                        self._root.destroy()
                    return
                elif cmd == "SET_STATE":
                    new_state = OverlayVisualState(arg)
                    self._handle_state_transition(new_state)
            except Exception as e:
                logger.error("overlay_cmd_error", error=str(e))

        # 2. Advance visual animation
        if self._is_visible and self._root and self._canvas:
            self._render_frame()

        # 3. Schedule next frame
        interval_ms = max(16, int(1000 / self._config.target_fps))
        if self._root and self._is_running:
            self._root.after(interval_ms, self._gui_tick)

    def _handle_state_transition(self, new_state: OverlayVisualState) -> None:
        """Handle state change inside the Tkinter thread."""
        old_state = self._current_state
        self._current_state = new_state

        if new_state == OverlayVisualState.HIDDEN:
            self._is_visible = False
            if self._canvas:
                self._canvas.delete("all")
            if self._root:
                self._root.withdraw()
            self._glow_intensity = 0.0
            self._current_edge_width = 0.0
        else:
            if not self._is_visible:
                self._is_visible = True
                if self._root:
                    self._root.deiconify()
                    self._root.lift()
                    self._root.attributes("-topmost", True)

            if new_state == OverlayVisualState.ACTIVATING:
                # Fast expansion trigger
                self._glow_intensity = 1.0
                self._current_edge_width = float(self._config.max_edge_width)
                self._pulse_phase = 0.0

        logger.debug(
            "overlay_transitioned",
            old_state=old_state.value,
            new_state=new_state.value,
        )

    def _render_frame(self) -> None:
        """Render a single animation frame on the Tk canvas."""
        canvas = self._canvas
        if not canvas:
            return

        canvas.delete("all")
        self._anim_frame += 1

        state = self._current_state
        cfg = self._config
        w = self._screen_w
        h = self._screen_h

        # Compute dynamic parameters per visual state
        if state == OverlayVisualState.ACTIVATING:
            # Quick flash and bloom
            self._glow_intensity = max(0.6, self._glow_intensity * 0.95)
            edge_w = int(cfg.max_edge_width * self._glow_intensity)
            color = self._interpolate_color(cfg.color_secondary, cfg.color_primary, 0.4)

        elif state == OverlayVisualState.LISTENING:
            # Calm rhythmic breathing pulse
            self._pulse_phase += 0.08
            pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
            edge_w = int(cfg.min_edge_width + (cfg.max_edge_width - cfg.min_edge_width) * pulse)
            color = cfg.color_primary

        elif state == OverlayVisualState.PROCESSING:
            # Flowing shimmer / moving wave
            self._pulse_phase += 0.15
            shimmer = 0.6 + 0.4 * math.sin(self._pulse_phase)
            edge_w = int(cfg.min_edge_width + 6 * shimmer)
            color = cfg.color_processing

        elif state == OverlayVisualState.SPEAKING:
            # Dynamic lively pulse
            self._pulse_phase += 0.22
            pulse = 0.4 + 0.6 * abs(math.sin(self._pulse_phase * 1.5))
            edge_w = int(cfg.min_edge_width + (cfg.max_edge_width - cfg.min_edge_width) * pulse)
            color = cfg.color_speaking

        elif state == OverlayVisualState.ERROR:
            # Pulsing warning glow
            self._pulse_phase += 0.12
            pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
            edge_w = int(cfg.min_edge_width + 8 * pulse)
            color = cfg.color_error

        else:
            return

        if edge_w <= 0:
            return

        # Render soft multi-layer glowing bands along the 4 borders
        # Outermost bands are bright; inner bands fade softly into transparency
        layers = 4
        for layer in range(layers):
            layer_offset = int((layer / layers) * edge_w)
            layer_thickness = max(1, int(edge_w / layers))

            # Fade opacity inwards towards transparency key
            factor = 1.0 - (layer / layers) * 0.75
            layer_color = self._tint_towards_black(color, factor)

            # Top edge
            canvas.create_rectangle(
                0, layer_offset,
                w, layer_offset + layer_thickness,
                fill=layer_color, outline="",
            )
            # Bottom edge
            canvas.create_rectangle(
                0, h - layer_offset - layer_thickness,
                w, h - layer_offset,
                fill=layer_color, outline="",
            )
            # Left edge
            canvas.create_rectangle(
                layer_offset, 0,
                layer_offset + layer_thickness, h,
                fill=layer_color, outline="",
            )
            # Right edge
            canvas.create_rectangle(
                w - layer_offset - layer_thickness, 0,
                w - layer_offset, h,
                fill=layer_color, outline="",
            )

    @staticmethod
    def _interpolate_color(hex1: str, hex2: str, t: float) -> str:
        """Linearly interpolate between two hex colors."""
        r1, g1, b1 = int(hex1[1:3], 16), int(hex1[3:5], 16), int(hex1[5:7], 16)
        r2, g2, b2 = int(hex2[1:3], 16), int(hex2[3:5], 16), int(hex2[5:7], 16)
        r = int(r1 + (r2 - r1) * t)
        g = int(g1 + (g2 - g1) * t)
        b = int(b1 + (b2 - b1) * t)
        return f"#{r:02x}{g:02x}{b:02x}"

    @staticmethod
    def _tint_towards_black(hex_color: str, factor: float) -> str:
        """Attenuate color intensity towards black (transparent key)."""
        r = max(1, int(int(hex_color[1:3], 16) * factor))
        g = max(1, int(int(hex_color[3:5], 16) * factor))
        b = max(1, int(int(hex_color[5:7], 16) * factor))
        return f"#{r:02x}{g:02x}{b:02x}"
