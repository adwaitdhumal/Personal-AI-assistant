"""Siri-Style Ambient Activation UI Overlay for Windows.

Provides a fullscreen, borderless, click-through transparent overlay
with a soft, blurred, traveling ambient light effect along the screen perimeter.
The center remains 100% transparent and click-through, ensuring underlying
applications (such as Brave browser, VS Code, or terminal) remain visible
and fully interactive without window activation or focus theft.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import queue
import sys
import threading
import time
from typing import Protocol, runtime_checkable

import numpy as np

from src.config.logging import get_logger
from src.ui.models import OverlayConfig, OverlayVisualState

logger = get_logger("ui.overlay")

# Win32 Extended Window Styles
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

ULW_ALPHA = 0x02
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", wintypes.BYTE),
        ("BlendFlags", wintypes.BYTE),
        ("SourceConstantAlpha", wintypes.BYTE),
        ("AlphaFormat", wintypes.BYTE),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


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

    def set_state(
        self,
        state: OverlayVisualState,
        origin_x: int | None = None,
        origin_y: int | None = None,
    ) -> None:
        """Transition the overlay to a new visual animation state."""
        ...

    def activate(self, origin_x: int | None = None, origin_y: int | None = None) -> None:
        """Initiate button-origin activation animation."""
        ...

    def deactivate(self) -> None:
        """Initiate smooth contraction/fade-out deactivation."""
        ...


class AmbientActivationOverlay:
    """Windows-native Siri-style ambient glowing edge overlay.

    Renders a soft, blurred, multi-color traveling ambient light effect
    using Win32 Desktop Window Manager (DWM) 32-bit layered alpha compositing
    (UpdateLayeredWindow with ULW_ALPHA).

    Guarantees:
    - No hard rectangular borders (feathered, blurred gradient falloff).
    - 100% transparent center with full click-through to background apps.
    - Button-origin activation animation (energy expands from origin to perimeter).
    - Continuously traveling harmonic light waves along the display perimeter.
    - Seamless headless fallback for CI and test environments.
    """

    def __init__(self, config: OverlayConfig | None = None) -> None:
        self._config = config or OverlayConfig()
        self._current_state = OverlayVisualState.HIDDEN
        self._target_state = OverlayVisualState.HIDDEN
        self._is_visible = False
        self._is_running = False

        self._origin_x = self._config.origin_x
        self._origin_y = self._config.origin_y

        self._cmd_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._gui_thread: threading.Thread | None = None
        self._ready_event = threading.Event()

        # Headless toggle
        self._is_headless = self._config.headless or sys.platform != "win32"

    @property
    def current_state(self) -> OverlayVisualState:
        return self._current_state

    @property
    def is_visible(self) -> bool:
        return self._is_visible

    @property
    def origin(self) -> tuple[int | None, int | None]:
        return (self._origin_x, self._origin_y)

    def start(self) -> None:
        """Start the overlay background thread."""
        if self._is_running:
            return

        self._is_running = True
        self._ready_event.clear()

        if self._is_headless:
            self._ready_event.set()
            logger.info("overlay_started_headless", state=self._current_state.value)
            return

        self._gui_thread = threading.Thread(
            target=self._run_native_win32_loop,
            name="AddySiriOverlayThread",
            daemon=True,
        )
        self._gui_thread.start()

        # Wait briefly for native window initialization
        self._ready_event.wait(timeout=2.0)
        logger.info("overlay_started_native", state=self._current_state.value)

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

    def activate(self, origin_x: int | None = None, origin_y: int | None = None) -> None:
        """Trigger button-origin activation animation."""
        self.set_state(OverlayVisualState.ACTIVATING, origin_x=origin_x, origin_y=origin_y)

    def deactivate(self) -> None:
        """Trigger smooth deactivation animation."""
        self.set_state(OverlayVisualState.DEACTIVATING)

    def set_state(
        self,
        state: OverlayVisualState,
        origin_x: int | None = None,
        origin_y: int | None = None,
    ) -> None:
        """Transition overlay to the requested visual animation state."""
        self._target_state = state
        self._current_state = state

        if origin_x is not None:
            self._origin_x = origin_x
        if origin_y is not None:
            self._origin_y = origin_y

        self._is_visible = state != OverlayVisualState.HIDDEN

        if self._is_headless:
            return

        if self._is_running:
            self._cmd_queue.put(("SET_STATE", (state, self._origin_x, self._origin_y)))

    # -------------------------------------------------------------------------
    # Win32 Native Layered Alpha Rendering Loop
    # -------------------------------------------------------------------------

    def _run_native_win32_loop(self) -> None:
        """Dedicated background thread running the Win32 Layered Window loop."""
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        kernel32 = ctypes.windll.kernel32

        # Configure 64-bit safe DefWindowProcW
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        wndproc_t = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

        def _wnd_proc(hwnd: wintypes.HWND, msg: wintypes.UINT, wparam: WPARAM, lparam: LPARAM) -> LRESULT:
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_cb = wndproc_t(_wnd_proc)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", wndproc_t),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HICON),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"AddySiriGlow_{id(self)}"

        wclass = WNDCLASSEXW()
        wclass.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wclass.lpfnWndProc = wnd_proc_cb
        wclass.hInstance = hinstance
        wclass.lpszClassName = class_name

        atom = user32.RegisterClassExW(ctypes.byref(wclass))
        if not atom:
            logger.warning("register_wndclass_failed", error=ctypes.GetLastError())
            self._is_headless = True
            self._ready_event.set()
            return

        # Query primary screen metrics
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)

        # Default origin: bottom-right (e.g. Addy desktop button position)
        if self._origin_x is None:
            self._origin_x = int(screen_w * 0.85)
        if self._origin_y is None:
            self._origin_y = int(screen_h * 0.85)

        ex_style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        hwnd = user32.CreateWindowExW(
            ex_style,
            class_name,
            "Addy Ambient Glow",
            WS_POPUP,
            0,
            0,
            screen_w,
            screen_h,
            0,
            0,
            hinstance,
            0,
        )

        if not hwnd:
            logger.warning("create_window_failed", error=ctypes.GetLastError())
            user32.UnregisterClassW(class_name, hinstance)
            self._is_headless = True
            self._ready_event.set()
            return

        # Setup 32-bit DIB Section & Memory DC for per-pixel alpha
        hdc_screen = user32.GetDC(0)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = screen_w
        bmi.bmiHeader.biHeight = -screen_h  # Top-down orientation
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0

        p_bits = ctypes.c_void_p()
        hbitmap = gdi32.CreateDIBSection(hdc_screen, ctypes.byref(bmi), 0, ctypes.byref(p_bits), None, 0)
        gdi32.SelectObject(hdc_mem, hbitmap)

        # Map memory to NumPy array: shape (screen_h, screen_w, 4), dtype uint8 (BGRA)
        frame_buffer = np.ctypeslib.as_array(
            ctypes.cast(p_bits, ctypes.POINTER(ctypes.c_uint8)),
            shape=(screen_h, screen_w, 4),
        )

        blend = BLENDFUNCTION()
        blend.BlendOp = AC_SRC_OVER
        blend.BlendFlags = 0
        blend.SourceConstantAlpha = 255
        blend.AlphaFormat = AC_SRC_ALPHA

        pt_dest = POINT(0, 0)
        pt_src = POINT(0, 0)
        sz = SIZE(screen_w, screen_h)

        # Precompute gradient color LUT (Violet -> Purple -> Magenta -> Blue -> Cyan -> Violet)
        palette_hex = [
            self._config.color_violet,
            self._config.color_purple,
            self._config.color_magenta,
            self._config.color_blue,
            self._config.color_cyan,
            self._config.color_violet,
        ]
        palette_lut = self._build_palette_lut(palette_hex)

        error_hex = [self._config.color_error, "#FF9500", "#FF2D55", self._config.color_error]
        error_lut = self._build_palette_lut(error_hex)

        # Precompute perimeter metrics
        glow_depth = min(self._config.glow_depth, min(screen_w, screen_h) // 4)
        perimeter_len = 2.0 * (screen_w + screen_h)

        s_top = np.linspace(0, screen_w, screen_w, endpoint=False, dtype=np.float32)
        s_right = screen_w + np.linspace(0, screen_h, screen_h, endpoint=False, dtype=np.float32)
        s_bottom = screen_w + screen_h + (screen_w - np.linspace(0, screen_w, screen_w, endpoint=False, dtype=np.float32))
        s_left = 2.0 * screen_w + screen_h + (screen_h - np.linspace(0, screen_h, screen_h, endpoint=False, dtype=np.float32))

        # Soft feathered falloff profile: 1.0 at outer screen edge -> 0.0 at glow_depth
        falloff = ((1.0 - np.linspace(0, 1, glow_depth, dtype=np.float32)) ** 2.2).astype(np.float32)

        # Signal ready
        self._ready_event.set()

        # Loop state
        current_state = OverlayVisualState.HIDDEN
        state_start_time = time.time()
        active_origin_x = self._origin_x
        active_origin_y = self._origin_y
        is_window_visible = False

        target_interval = 1.0 / max(15, min(60, self._config.target_fps))

        try:
            while self._is_running:
                loop_start = time.time()

                # Process command queue
                while not self._cmd_queue.empty():
                    try:
                        cmd, payload = self._cmd_queue.get_nowait()
                        if cmd == "STOP":
                            return
                        elif cmd == "SET_STATE":
                            new_st, ox, oy = payload  # type: ignore
                            if ox is not None:
                                active_origin_x = ox
                            if oy is not None:
                                active_origin_y = oy

                            if new_st != current_state:
                                current_state = new_st
                                state_start_time = time.time()

                                if new_st != OverlayVisualState.HIDDEN and not is_window_visible:
                                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                                    is_window_visible = True
                    except queue.Empty:
                        break

                now = time.time()
                elapsed_in_state = now - state_start_time

                # State handling
                if current_state == OverlayVisualState.HIDDEN:
                    if is_window_visible:
                        frame_buffer.fill(0)
                        user32.UpdateLayeredWindow(
                            hwnd, hdc_screen, ctypes.byref(pt_dest), ctypes.byref(sz),
                            hdc_mem, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA
                        )
                        user32.ShowWindow(hwnd, SW_HIDE)
                        is_window_visible = False
                    time.sleep(0.03)
                    continue

                # Auto-transition: ACTIVATING completes into LISTENING after 0.65s
                if current_state == OverlayVisualState.ACTIVATING and elapsed_in_state >= 0.65:
                    current_state = OverlayVisualState.LISTENING
                    state_start_time = now
                    elapsed_in_state = 0.0

                # Auto-transition: DEACTIVATING completes into HIDDEN after 0.35s
                if current_state == OverlayVisualState.DEACTIVATING and elapsed_in_state >= 0.35:
                    current_state = OverlayVisualState.HIDDEN
                    self._current_state = OverlayVisualState.HIDDEN
                    self._is_visible = False
                    continue

                # Clear frame buffer (center remains completely transparent)
                frame_buffer.fill(0)

                # Render active state
                active_lut = error_lut if current_state == OverlayVisualState.ERROR else palette_lut
                self._render_ambient_frame(
                    frame_buffer=frame_buffer,
                    screen_w=screen_w,
                    screen_h=screen_h,
                    glow_depth=glow_depth,
                    perimeter_len=perimeter_len,
                    s_top=s_top,
                    s_right=s_right,
                    s_bottom=s_bottom,
                    s_left=s_left,
                    falloff=falloff,
                    palette_lut=active_lut,
                    state=current_state,
                    t=now,
                    state_elapsed=elapsed_in_state,
                    origin_x=active_origin_x,
                    origin_y=active_origin_y,
                )

                # Blit via UpdateLayeredWindow
                user32.UpdateLayeredWindow(
                    hwnd, hdc_screen, ctypes.byref(pt_dest), ctypes.byref(sz),
                    hdc_mem, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA
                )

                # Pump Win32 messages to keep window manager happy
                msg = wintypes.MSG()
                while user32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                # Frame rate limiter
                compute_dur = time.time() - loop_start
                sleep_dur = target_interval - compute_dur
                if sleep_dur > 0.001:
                    time.sleep(sleep_dur)

        except Exception as exc:
            logger.error("overlay_loop_exception", error=str(exc))
        finally:
            user32.DestroyWindow(hwnd)
            gdi32.DeleteObject(hbitmap)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(0, hdc_screen)
            user32.UnregisterClassW(class_name, hinstance)
            logger.debug("overlay_native_resources_released")

    # -------------------------------------------------------------------------
    # Frame Composition Engine
    # -------------------------------------------------------------------------

    def _render_ambient_frame(
        self,
        frame_buffer: np.ndarray,
        screen_w: int,
        screen_h: int,
        glow_depth: int,
        perimeter_len: float,
        s_top: np.ndarray,
        s_right: np.ndarray,
        s_bottom: np.ndarray,
        s_left: np.ndarray,
        falloff: np.ndarray,
        palette_lut: np.ndarray,
        state: OverlayVisualState,
        t: float,
        state_elapsed: float,
        origin_x: int,
        origin_y: int,
    ) -> None:
        """Render soft blurred ambient glow layers onto frame buffer."""
        # 1. State-specific animation dynamics
        if state == OverlayVisualState.ACTIVATING:
            # Rapid expansion wave from origin (~0.65s duration)
            progress = min(1.0, state_elapsed / 0.65)
            # Breathing / surge
            overall_alpha = min(1.0, progress * 1.5)
            # Speed of traveling light along perimeter during activation
            w1_speed = 0.55
            w2_speed = -0.35
            breath = 0.85 + 0.15 * math.sin(t * 8.0)
            wave_width1 = 600.0
            wave_width2 = 450.0

            # Render button-origin radial energy aura
            self._render_button_origin_aura(
                frame_buffer=frame_buffer,
                screen_w=screen_w,
                screen_h=screen_h,
                origin_x=origin_x,
                origin_y=origin_y,
                progress=progress,
            )

        elif state == OverlayVisualState.LISTENING:
            # Calm, atmospheric breathing glow with steady traveling light
            overall_alpha = 0.85
            w1_speed = 0.18
            w2_speed = -0.10
            breath = 0.70 + 0.30 * math.sin(t * 2.2)
            wave_width1 = 450.0
            wave_width2 = 320.0

        elif state == OverlayVisualState.PROCESSING:
            # Active flowing shimmer wave with shifting iridescent gradients
            overall_alpha = 0.95
            w1_speed = 0.38
            w2_speed = -0.25
            shimmer = 0.15 * math.sin(t * 12.0)
            breath = 0.80 + 0.20 * math.sin(t * 4.0) + shimmer
            wave_width1 = 380.0
            wave_width2 = 280.0

        elif state == OverlayVisualState.SPEAKING:
            # Rhythmic ambient pulse undulating with speech cadence
            overall_alpha = 0.90
            w1_speed = 0.25
            w2_speed = -0.18
            # Undulating rhythm simulating voice amplitude
            cadence = 0.25 * math.sin(t * 5.0) + 0.15 * math.sin(t * 9.5)
            breath = 0.75 + cadence
            wave_width1 = 420.0
            wave_width2 = 350.0

        elif state == OverlayVisualState.DEACTIVATING:
            # Smooth contraction and fade away (~0.35s)
            progress = min(1.0, state_elapsed / 0.35)
            overall_alpha = max(0.0, (1.0 - progress) ** 1.8)
            w1_speed = 0.15
            w2_speed = -0.10
            breath = 1.0 - 0.4 * progress
            wave_width1 = 400.0
            wave_width2 = 300.0

        elif state == OverlayVisualState.ERROR:
            # Warning amber-crimson pulse
            overall_alpha = 0.90
            w1_speed = 0.30
            w2_speed = -0.20
            breath = 0.60 + 0.40 * abs(math.sin(t * 4.0))
            wave_width1 = 400.0
            wave_width2 = 300.0
        else:
            return

        # 2. Traveling harmonic wave centers along perimeter loop
        w1_center = (t * w1_speed * perimeter_len) % perimeter_len
        w2_center = (t * w2_speed * perimeter_len + 0.5 * perimeter_len) % perimeter_len

        # Color drift phase
        color_phase = (t * 0.04) % 1.0

        # Helper to synthesize a border strip
        def _build_strip(
            s_coords: np.ndarray,
            invert_depth: bool,
        ) -> np.ndarray:
            # Periodic distance to wave centers
            d1 = np.abs(s_coords - w1_center)
            d1 = np.minimum(d1, perimeter_len - d1)
            wave1 = np.exp(-((d1 / wave_width1) ** 2))

            d2 = np.abs(s_coords - w2_center)
            d2 = np.minimum(d2, perimeter_len - d2)
            wave2 = 0.65 * np.exp(-((d2 / wave_width2) ** 2))

            intensity = (0.35 + 0.65 * (wave1 + wave2)) * breath * overall_alpha
            intensity = np.clip(intensity, 0.0, 1.0)

            # Sample color along perimeter
            color_indices = ((s_coords / perimeter_len + color_phase) % 1.0 * (len(palette_lut) - 1)).astype(np.int32)
            bgr_colors = palette_lut[color_indices]  # Shape (N, 3), float32 BGR

            # 2D alpha profile (glow_depth, N)
            cur_falloff = falloff[::-1] if invert_depth else falloff
            strip_alpha = np.outer(cur_falloff, intensity * 215.0).astype(np.float32)

            # Pre-multiplied BGR
            strip_bgr = np.empty((glow_depth, len(s_coords), 3), dtype=np.uint8)
            alpha_ratio = strip_alpha / 255.0
            for c in range(3):
                strip_bgr[:, :, c] = np.clip(alpha_ratio * bgr_colors[:, c], 0, 255).astype(np.uint8)

            strip_result = np.empty((glow_depth, len(s_coords), 4), dtype=np.uint8)
            strip_result[:, :, :3] = strip_bgr
            strip_result[:, :, 3] = np.clip(strip_alpha, 0, 255).astype(np.uint8)
            return strip_result

        # Top strip (glow_depth, screen_w, 4)
        top_strip = _build_strip(s_top, invert_depth=False)
        frame_buffer[:glow_depth, :, :] = np.maximum(frame_buffer[:glow_depth, :, :], top_strip)

        # Bottom strip (glow_depth, screen_w, 4)
        bot_strip = _build_strip(s_bottom, invert_depth=True)
        frame_buffer[screen_h - glow_depth:, :, :] = np.maximum(frame_buffer[screen_h - glow_depth:, :, :], bot_strip)

        # Left strip (screen_h, glow_depth, 4)
        left_strip = _build_strip(s_left, invert_depth=False)
        left_strip_t = np.transpose(left_strip, (1, 0, 2))
        frame_buffer[:, :glow_depth, :] = np.maximum(frame_buffer[:, :glow_depth, :], left_strip_t)

        # Right strip (screen_h, glow_depth, 4)
        right_strip = _build_strip(s_right, invert_depth=True)
        right_strip_t = np.transpose(right_strip, (1, 0, 2))
        frame_buffer[:, screen_w - glow_depth:, :] = np.maximum(frame_buffer[:, screen_w - glow_depth:, :], right_strip_t)

    def _render_button_origin_aura(
        self,
        frame_buffer: np.ndarray,
        screen_w: int,
        screen_h: int,
        origin_x: int,
        origin_y: int,
        progress: float,
    ) -> None:
        """Render expanding radial energy wave from the Addy button origin."""
        # Concentrated core expanding into a soft traveling aura
        max_rad = int(min(screen_w, screen_h) * 0.45)
        rad = max(10, int(25 + max_rad * min(1.0, progress / 0.55)))

        aura_fade = max(0.0, 1.0 - (progress / 0.85))
        if aura_fade <= 0.01:
            return

        x0 = max(0, origin_x - rad)
        x1 = min(screen_w, origin_x + rad)
        y0 = max(0, origin_y - rad)
        y1 = min(screen_h, origin_y + rad)

        if x1 <= x0 or y1 <= y0:
            return

        grid_y, grid_x = np.ogrid[y0:y1, x0:x1]
        dist = np.sqrt((grid_x - origin_x) ** 2 + (grid_y - origin_y) ** 2)

        # Soft feathered radial profile
        norm_dist = np.clip(dist / rad, 0.0, 1.0)
        halo_alpha = ((1.0 - norm_dist) ** 1.9) * aura_fade * 225.0

        # Luminous cyan-violet energy color (B: 240, G: 190, R: 130)
        core_bgr = [240.0, 190.0, 130.0]
        alpha_ratio = halo_alpha / 255.0

        for c, val in enumerate(core_bgr):
            comp = (alpha_ratio * val).astype(np.uint8)
            frame_buffer[y0:y1, x0:x1, c] = np.maximum(frame_buffer[y0:y1, x0:x1, c], comp)

        frame_buffer[y0:y1, x0:x1, 3] = np.maximum(
            frame_buffer[y0:y1, x0:x1, 3],
            halo_alpha.astype(np.uint8),
        )

    # -------------------------------------------------------------------------
    # Palette Utilities
    # -------------------------------------------------------------------------

    @staticmethod
    def _hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
        hex_clean = hex_str.lstrip("#")
        return tuple(int(hex_clean[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore

    @classmethod
    def _build_palette_lut(cls, hex_colors: list[str], n_samples: int = 1024) -> np.ndarray:
        """Build smooth cyclic BGR lookup table from list of hex color stops."""
        rgb_points = np.array([cls._hex_to_rgb(h) for h in hex_colors], dtype=np.float32)
        t_points = np.linspace(0, 1, len(rgb_points))
        t_eval = np.linspace(0, 1, n_samples)

        lut_bgr = np.zeros((n_samples, 3), dtype=np.float32)
        r = np.interp(t_eval, t_points, rgb_points[:, 0])
        g = np.interp(t_eval, t_points, rgb_points[:, 1])
        b = np.interp(t_eval, t_points, rgb_points[:, 2])

        lut_bgr[:, 0] = b  # Blue channel
        lut_bgr[:, 1] = g  # Green channel
        lut_bgr[:, 2] = r  # Red channel
        return lut_bgr
